"""Codal.ir Search v2 adapter with mandatory >= 2.5s rate limit and 30m TTL cache.

Protects the Runflare server IP from temporary blocks while fetching official disclosures,
monthly sales reports, and clarification notices.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import List, Optional

import httpx
from cachetools import TTLCache

from ..config import get_settings
from ..db import record_provider_health
from ..utils import normalize_persian, sanitize_error_text

logger = logging.getLogger(__name__)

_CODAL_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://codal.ir",
    "Referer": "https://codal.ir/",
}


@dataclass
class CodalDisclosure:
    title: str
    publish_date_fa: str
    url: str
    category: str  # MONTHLY_SALES | FINANCIAL | DISCLOSURE_A | CLARIFICATION | DENIAL | OTHER
    sentiment: str  # POSITIVE | NEGATIVE | NEUTRAL


@dataclass
class CodalFetchResult:
    """Result of one Codal lookup.

    `verified` is True only when the Codal API returned HTTP 200 and a valid response.
    A failure returns verified=False with an empty list so callers can apply the
    deterministic `codal_unverified` veto instead of treating "not read" as "no news".
    """

    disclosures: List[CodalDisclosure]
    verified: bool


def classify_codal_letter(title: str) -> tuple[str, str]:
    """Deterministically categorize a Codal report title and estimate sentiment."""
    t = normalize_persian(title)
    if any(k in t for k in ("تکذیب", "شایعه", "عدم تغییر با اهمیت", "لغو")):
        return "DENIAL", "NEGATIVE"
    if "گزارش فعالیت ماهانه" in t:
        if any(k in t for k in ("رشد", "افزایش", "رکورد")):
            return "MONTHLY_SALES", "POSITIVE"
        if any(k in t for k in ("کاهش", "افت", "زیان")):
            return "MONTHLY_SALES", "NEGATIVE"
        return "MONTHLY_SALES", "NEUTRAL"
    if "افشای اطلاعات با اهمیت" in t and ("گروه الف" in t or "افزایش" in t or "قرارداد" in t):
        return "DISCLOSURE_A", "POSITIVE"
    if any(k in t for k in ("زیان", "توقف", "تعلیق", "عدم تایید")):
        return "CLARIFICATION", "NEGATIVE"
    if "صورتهای مالی" in t or "صورت مالی" in t:
        return "FINANCIAL", "NEUTRAL"
    if "شفاف سازی" in t or "شفافسازی" in t:
        return "CLARIFICATION", "NEUTRAL"
    return "OTHER", "NEUTRAL"


class CodalAdapter:
    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        settings = get_settings()
        self._min_interval = max(2.5, settings.codal_min_interval_sec)
        self._timeout = settings.http_timeout_sec
        self._client = client
        self._cache: TTLCache = TTLCache(maxsize=250, ttl=settings.codal_cache_ttl_sec)
        self._rate_lock = asyncio.Lock()
        self._last_request_ts: float = 0.0

    async def fetch_recent_disclosures_checked(self, ticker: str, limit: int = 6) -> CodalFetchResult:
        """Fetch disclosures with an explicit verified flag (failures are not cached)."""
        key = f"codal:{normalize_persian(ticker)}"
        cached = self._cache.get(key)
        if cached is not None:
            return CodalFetchResult(disclosures=cached.disclosures[:limit], verified=cached.verified)

        async with self._rate_lock:
            # Double-check cache after acquiring lock
            cached = self._cache.get(key)
            if cached is not None:
                return CodalFetchResult(disclosures=cached.disclosures[:limit], verified=cached.verified)

            # Enforce mandatory >= 2.5s delay between Codal requests
            elapsed = time.monotonic() - self._last_request_ts
            if elapsed < self._min_interval:
                await asyncio.sleep(self._min_interval - elapsed)
            self._last_request_ts = time.monotonic()

            result = await self._query_codal_api(ticker)
            # Cache successful reads (including empty lists) so quiet symbols don't hammer Codal.
            # Failures are not cached so the next scan can retry.
            if result.verified:
                self._cache[key] = result
            return CodalFetchResult(disclosures=result.disclosures[:limit], verified=result.verified)

    async def fetch_recent_disclosures(self, ticker: str, limit: int = 6) -> List[CodalDisclosure]:
        result = await self.fetch_recent_disclosures_checked(ticker, limit=limit)
        return result.disclosures

    async def _query_codal_api(self, ticker: str) -> CodalFetchResult:
        t0 = time.perf_counter()
        url = "https://search.codal.ir/api/search/v2/q"
        params = {
            "Audited": "true",
            "AuditorRef": "-1",
            "Category": "-1",
            "Childs": "true",
            "CompanyState": "-1",
            "CompanyType": "-1",
            "Consolidatable": "true",
            "IsNotAudited": "false",
            "Length": "-1",
            "LetterType": "-1",
            "Mains": "true",
            "NotAudited": "true",
            "NotConsolidatable": "true",
            "PageNumber": "1",
            "Publisher": "false",
            "Symbol": ticker,
            "TracingNo": "-1",
            "search": "true",
        }
        try:
            if self._client is not None:
                resp = await self._client.get(url, params=params, headers=_CODAL_HEADERS, timeout=self._timeout)
            else:
                async with httpx.AsyncClient(
                    timeout=self._timeout, headers=_CODAL_HEADERS, follow_redirects=True
                ) as client:
                    resp = await client.get(url, params=params)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code != 200:
                status = "RATE_LIMITED" if resp.status_code in (403, 429) else "DELAYED"
                record_provider_health("codal", status, latency_ms, error=f"HTTP {resp.status_code}")
                return CodalFetchResult(disclosures=[], verified=False)
            payload = resp.json()
            if not isinstance(payload, dict):
                record_provider_health("codal", "FAILED", latency_ms, error="Unexpected Codal payload")
                return CodalFetchResult(disclosures=[], verified=False)
            letters = payload.get("Letters") or []
            record_provider_health("codal", "CONNECTED", latency_ms, increment_quota=1)

            results: List[CodalDisclosure] = []
            for letter in (letters or [])[:12]:
                title = str(letter.get("Title") or "").strip()
                if not title:
                    continue
                rel_url = str(letter.get("Url") or "").strip()
                full_url = (
                    rel_url if rel_url.startswith("http") else f"https://codal.ir/{rel_url.lstrip('/')}"
                ) if rel_url else "https://codal.ir"
                cat, sent = classify_codal_letter(title)
                results.append(
                    CodalDisclosure(
                        title=title,
                        publish_date_fa=str(letter.get("PublishDateTime") or ""),
                        url=full_url,
                        category=cat,
                        sentiment=sent,
                    )
                )
            return CodalFetchResult(disclosures=results, verified=True)
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            safe_error = sanitize_error_text(exc)
            logger.warning("Codal query failed for %s: %s", ticker, safe_error)
            record_provider_health("codal", "FAILED", latency_ms, error=safe_error)
            return CodalFetchResult(disclosures=[], verified=False)
