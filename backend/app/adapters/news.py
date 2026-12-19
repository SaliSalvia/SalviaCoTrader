"""Lightweight RSS + optional free web-search adapters (Gemini Search / Tavily / Brave).

No Playwright/Crawl4AI. RSS works with zero keys. When RSS misses a symbol,
free search providers are tried in order: Gemini (Google Search grounding) ->
Tavily -> Brave Search. Every provider accepts multiple comma-separated keys.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, List
from xml.etree import ElementTree

import httpx
from cachetools import TTLCache

from ..config import get_settings
from ..db import record_provider_health
from ..utils import normalize_persian

logger = logging.getLogger(__name__)

_TRUSTED_NEWS_DOMAINS = (
    "sena.ir",
    "codal.ir",
    "donya-e-eqtesad.com",
    "irna.ir",
    "boursenews.ir",
    "farsnews.ir",
    "tasnimnews.com",
    "isna.ir",
    "ilna.ir",
    "eghtesadnews.com",
    "tejaratonline.ir",
)


def _is_credible_url(url: str) -> bool:
    lowered = url.lower()
    return any(domain in lowered for domain in _TRUSTED_NEWS_DOMAINS)


@dataclass
class RawNewsItem:
    title: str
    summary: str = ""
    source_name: str = ""
    url: str = ""
    is_credible: bool = True


class NewsAdapter:
    def __init__(self) -> None:
        settings = get_settings()
        self._cache: TTLCache = TTLCache(maxsize=64, ttl=900)
        self._timeout = settings.http_timeout_sec

    async def fetch_rss_news(self, limit: int = 45) -> List[RawNewsItem]:
        if "rss_all" in self._cache:
            return self._cache["rss_all"][:limit]

        settings = get_settings()
        items: List[RawNewsItem] = []
        t0 = time.perf_counter()
        async with httpx.AsyncClient(
            timeout=self._timeout,
            follow_redirects=True,
            headers={"User-Agent": "BourseIntelligence/2.1 (+RSS Reader)"},
        ) as client:

            async def _fetch_one(feed_url: str) -> List[RawNewsItem]:
                try:
                    resp = await client.get(feed_url)
                    if resp.status_code != 200:
                        return []
                    return self._parse_rss_xml(resp.text, feed_url)
                except Exception as exc:
                    logger.debug("RSS feed %s skipped: %s", feed_url, exc)
                    return []

            results = await asyncio.gather(*(_fetch_one(u) for u in settings.rss_feeds), return_exceptions=False)
            for batch in results:
                items.extend(batch)

        latency = int((time.perf_counter() - t0) * 1000)
        if items:
            record_provider_health("news_search", "CONNECTED", latency, increment_quota=1)
            self._cache["rss_all"] = items
        else:
            record_provider_health("news_search", "DELAYED", latency, error="No RSS items retrieved")
        return items[:limit]

    async def fetch_symbol_news(self, ticker: str, company_name: str) -> List[RawNewsItem]:
        t_norm = normalize_persian(ticker)
        c_norm = normalize_persian(company_name)
        all_rss = await self.fetch_rss_news(limit=80)
        matched = [
            it
            for it in all_rss
            if (t_norm and t_norm in normalize_persian(it.title + " " + it.summary))
            or (len(c_norm) > 4 and c_norm[:10] in normalize_persian(it.title))
        ]

        settings = get_settings()
        query = f"سهم {ticker} ({company_name}) بورس ایران"
        if not matched and settings.gemini_api_keys:
            matched.extend(await self._search_gemini(query))
        if not matched and settings.tavily_api_keys:
            matched.extend(await self._search_tavily(query))
        if not matched and settings.brave_search_api_keys:
            matched.extend(await self._search_brave(query))
        return matched[:8]

    # ---------------- Free search provider 1: Gemini (Google Search grounding) ----------------

    async def _search_gemini(self, query: str) -> List[RawNewsItem]:
        settings = get_settings()
        model = settings.gemini_model or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        prompt = (
            "آخرین اخبار مهم و قابل استناد بورس ایران درباره این موضوع را با جستجوی وب پیدا کن: "
            f"{query}. فقط ۵ خبر تازه از منابع معتبر ایرانی برگردان. "
            'خروجی را دقیقاً به صورت آرایه JSON بده: [{"title":"...","url":"..."}]. بدون متن اضافه.'
        )
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 512},
        }
        for api_key in settings.gemini_api_keys:
            t0 = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=self._timeout + 6.0) as client:
                    resp = await client.post(
                        url,
                        json=body,
                        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    )
                    latency = int((time.perf_counter() - t0) * 1000)
                    if resp.status_code != 200:
                        status = "RATE_LIMITED" if resp.status_code == 429 else "DELAYED"
                        record_provider_health(
                            "gemini_search",
                            status,
                            latency,
                            error=f"Gemini search HTTP {resp.status_code}",
                        )
                        continue
                    data = resp.json()
                    candidates = data.get("candidates") or [{}]
                    candidate: dict[str, Any] = candidates[0] or {}
                    content = candidate.get("content") or {}
                    parts = content.get("parts") or []
                    text = "".join(str(p.get("text") or "") for p in parts)
                    items = self._parse_gemini_search_items(text, candidate)
                    if items:
                        record_provider_health(
                            "gemini_search", "CONNECTED", latency, increment_quota=1
                        )
                        return items
            except Exception as exc:
                logger.debug("Gemini search failed: %s", exc)
                record_provider_health("gemini_search", "DELAYED", error=str(exc)[:140])
        return []

    @staticmethod
    def _parse_gemini_search_items(text: str, candidate: dict[str, Any]) -> List[RawNewsItem]:
        items: List[RawNewsItem] = []
        raw = (text or "").strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        start = raw.find("[")
        end = raw.rfind("]")
        if start != -1 and end > start:
            try:
                parsed = json.loads(raw[start : end + 1])
                if isinstance(parsed, list):
                    for row in parsed:
                        if not isinstance(row, dict):
                            continue
                        title = str(row.get("title") or "").strip()
                        url = str(row.get("url") or "").strip()
                        if title:
                            items.append(
                                RawNewsItem(
                                    title=title,
                                    summary="",
                                    source_name="GeminiSearch",
                                    url=url or "https://codal.ir",
                                    is_credible=_is_credible_url(url),
                                )
                            )
            except (ValueError, TypeError):
                items = []

        if not items:
            # Fallback to Google Search grounding citations when the model returns prose.
            meta = candidate.get("groundingMetadata") or {}
            for chunk in meta.get("groundingChunks") or []:
                web = chunk.get("web") if isinstance(chunk, dict) else None
                if not isinstance(web, dict):
                    continue
                title = str(web.get("title") or "").strip()
                url = str(web.get("uri") or "").strip()
                if title:
                    items.append(
                        RawNewsItem(
                            title=title,
                            summary="",
                            source_name="GeminiSearch",
                            url=url or "https://codal.ir",
                            is_credible=_is_credible_url(url),
                        )
                    )
        return items[:5]

    # ---------------- Free search provider 2: Tavily ----------------

    async def _search_tavily(self, query: str) -> List[RawNewsItem]:
        settings = get_settings()
        for api_key in settings.tavily_api_keys:
            t0 = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": api_key,
                            "query": query,
                            "search_depth": "basic",
                            "max_results": 5,
                        },
                    )
                    latency = int((time.perf_counter() - t0) * 1000)
                    if resp.status_code != 200:
                        status = "RATE_LIMITED" if resp.status_code == 429 else "DELAYED"
                        record_provider_health(
                            "tavily_search",
                            status,
                            latency,
                            error=f"Tavily HTTP {resp.status_code}",
                        )
                        continue
                    results = resp.json().get("results") or []
                    items = [
                        RawNewsItem(
                            title=str(r.get("title") or "").strip(),
                            summary=str(r.get("content") or "")[:240],
                            source_name="TavilySearch",
                            url=str(r.get("url") or "https://codal.ir"),
                            is_credible=_is_credible_url(str(r.get("url") or "")),
                        )
                        for r in results
                        if r.get("title")
                    ]
                    if items:
                        record_provider_health(
                            "tavily_search", "CONNECTED", latency, increment_quota=1
                        )
                        return items[:5]
            except Exception as exc:
                logger.debug("Tavily search failed: %s", exc)
                record_provider_health("tavily_search", "DELAYED", error=str(exc)[:140])
        return []

    # ---------------- Free search provider 3: Brave Search ----------------

    async def _search_brave(self, query: str) -> List[RawNewsItem]:
        settings = get_settings()
        for api_key in settings.brave_search_api_keys:
            t0 = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.get(
                        "https://api.search.brave.com/res/v1/web/search",
                        params={"q": query, "count": 5, "search_lang": "fa"},
                        headers={
                            "X-Subscription-Token": api_key,
                            "Accept": "application/json",
                        },
                    )
                    latency = int((time.perf_counter() - t0) * 1000)
                    if resp.status_code != 200:
                        status = (
                            "RATE_LIMITED"
                            if resp.status_code == 429
                            else ("FAILED" if resp.status_code in (401, 403) else "DELAYED")
                        )
                        record_provider_health(
                            "brave_search",
                            status,
                            latency,
                            error=f"Brave HTTP {resp.status_code}",
                        )
                        continue
                    rows = (resp.json().get("web") or {}).get("results") or []
                    items = [
                        RawNewsItem(
                            title=str(r.get("title") or "").strip(),
                            summary=str(r.get("description") or "")[:240],
                            source_name="BraveSearch",
                            url=str(r.get("url") or "https://codal.ir"),
                            is_credible=_is_credible_url(str(r.get("url") or "")),
                        )
                        for r in rows
                        if r.get("title")
                    ]
                    if items:
                        record_provider_health(
                            "brave_search", "CONNECTED", latency, increment_quota=1
                        )
                        return items[:5]
            except Exception as exc:
                logger.debug("Brave search failed: %s", exc)
                record_provider_health("brave_search", "DELAYED", error=str(exc)[:140])
        return []

    @staticmethod
    def _parse_rss_xml(xml_text: str, source_url: str) -> List[RawNewsItem]:
        parsed: List[RawNewsItem] = []
        try:
            root = ElementTree.fromstring(xml_text)
        except ElementTree.ParseError:
            return []
        source_name = source_url.split("/")[2] if "://" in source_url else "RSS"
        for item in root.findall(".//item")[:20]:
            title = re.sub(r"<[^>]+>", " ", (item.findtext("title") or "")).strip()
            raw_desc = re.sub(r"<[^>]+>", " ", (item.findtext("description") or ""))
            desc = re.sub(r"\s+", " ", raw_desc).strip()
            link = (item.findtext("link") or source_url).strip()
            if title:
                parsed.append(
                    RawNewsItem(
                        title=title,
                        summary=desc[:260],
                        source_name=source_name,
                        url=link,
                        is_credible=True,
                    )
                )
        return parsed
