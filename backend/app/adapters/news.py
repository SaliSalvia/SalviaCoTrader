"""Lightweight RSS + optional Exa/Tavily news adapter (NO Playwright/Crawl4AI)."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from typing import List, Optional
from xml.etree import ElementTree

import httpx
from cachetools import TTLCache

from ..config import get_settings
from ..db import record_provider_health
from ..utils import normalize_persian

logger = logging.getLogger(__name__)


@dataclass
class RawNewsItem:
    title: str
    summary: str
    source_name: str
    url: str
    is_credible_media: bool = True


class NewsAdapter:
    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        settings = get_settings()
        self._cache: TTLCache = TTLCache(maxsize=64, ttl=900)
        self._timeout = settings.http_timeout_sec
        self._client = client

    async def fetch_rss_news(self, limit: int = 45) -> List[RawNewsItem]:
        if "rss_all" in self._cache:
            return self._cache["rss_all"][:limit]

        settings = get_settings()
        items: List[RawNewsItem] = []
        t0 = time.perf_counter()
        rss_headers = {"User-Agent": "BourseIntelligence/2.2 (+RSS Reader)"}

        async def _collect(client: httpx.AsyncClient) -> None:
            async def _fetch_one(feed_url: str) -> List[RawNewsItem]:
                try:
                    resp = await client.get(feed_url, headers=rss_headers, timeout=self._timeout)
                    if resp.status_code != 200:
                        return []
                    return self._parse_rss_xml(resp.text, feed_url)
                except Exception as exc:
                    logger.debug("RSS feed %s skipped: %s", feed_url, exc)
                    return []

            results = await asyncio.gather(*(_fetch_one(u) for u in settings.rss_feeds), return_exceptions=False)
            for batch in results:
                items.extend(batch)

        if self._client is not None:
            await _collect(self._client)
        else:
            async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
                await _collect(client)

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
        # Optional Tavily search via direct key or Worker
        settings = get_settings()
        if not matched and settings.tavily_api_key:
            matched.extend(await self._search_tavily(f"سهم {ticker} بورس ایران"))
        return matched[:8]

    async def _search_tavily(self, query: str) -> List[RawNewsItem]:
        settings = get_settings()
        body = {
            "api_key": settings.tavily_api_key,
            "query": query,
            "search_depth": "basic",
            "max_results": 5,
        }
        try:
            if self._client is not None:
                resp = await self._client.post("https://api.tavily.com/search", json=body, timeout=self._timeout)
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post("https://api.tavily.com/search", json=body)
            if resp.status_code != 200:
                return []
            results = resp.json().get("results") or []
            return [
                RawNewsItem(
                    title=str(r.get("title") or "").strip(),
                    summary=str(r.get("content") or "")[:240],
                    source_name="WebSearch",
                    url=str(r.get("url") or "https://codal.ir"),
                    is_credible_media=any(
                        d in str(r.get("url") or "")
                        for d in ("sena.ir", "codal.ir", "donya-e-eqtesad.com", "irna.ir", "boursenews.ir")
                    ),
                )
                for r in results
                if r.get("title")
            ]
        except Exception as exc:
            logger.debug("Tavily search failed: %s", exc)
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
                        is_credible_media=True,
                    )
                )
        return parsed
