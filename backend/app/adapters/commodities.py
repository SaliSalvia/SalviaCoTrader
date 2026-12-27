"""Macro & Commodity context adapter (BrsApi.ir domestic USD/Gold + yfinance global metals/oil)."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Dict, Optional

import httpx
from cachetools import TTLCache

from ..config import get_settings
from ..db import record_provider_health
from ..utils import normalize_persian, sanitize_error_text

logger = logging.getLogger(__name__)


@dataclass
class MacroSnapshot:
    usd_change_pct: float = 0.0
    gold_change_pct: float = 0.0
    copper_change_pct: float = 0.0
    brent_oil_change_pct: float = 0.0
    source: str = "neutral"

    def sector_score(self, sector_name: str) -> int:
        s = normalize_persian(sector_name)
        score = 62
        if any(k in s for k in ("فلز", "مس", "فولاد", "معدن", "روی")):
            score += int(self.copper_change_pct * 8 + self.usd_change_pct * 6)
        elif any(k in s for k in ("پالایش", "نفت", "پترو", "شیمی")):
            score += int(self.brent_oil_change_pct * 8 + self.usd_change_pct * 6)
        elif "طلا" in s:
            score += int(self.gold_change_pct * 10)
        elif "بانک" in s:
            score += int(self.usd_change_pct * 2)
        else:
            score += int(self.usd_change_pct * 3)
        return max(30, min(95, score))


class CommoditiesAdapter:
    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        settings = get_settings()
        self._cache: TTLCache = TTLCache(maxsize=2, ttl=settings.commodity_cache_ttl_sec)
        self._timeout = settings.http_timeout_sec
        self._client = client

    async def get_macro_snapshot(self) -> MacroSnapshot:
        if "macro" in self._cache:
            return self._cache["macro"]

        snap = MacroSnapshot()
        key = get_settings().brsapi_key
        if key:
            t0 = time.perf_counter()
            try:
                url = f"https://BrsApi.ir/Api/Market/Gold_Currency.php?key={key}"
                if self._client is not None:
                    resp = await self._client.get(url, timeout=self._timeout)
                else:
                    async with httpx.AsyncClient(timeout=self._timeout) as client:
                        resp = await client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    items: Dict[str, float] = {}
                    for group in ("currency", "gold"):
                        for row in (data.get(group) or []):
                            name = normalize_persian(str(row.get("name") or row.get("symbol") or ""))
                            pct = float(row.get("change_percent") or 0.0)
                            items[name] = pct
                    snap.usd_change_pct = next(
                        (v for k, v in items.items() if "دلار" in k), 0.0
                    )
                    snap.gold_change_pct = next(
                        (v for k, v in items.items() if "طلا" in k or "سکه" in k), 0.0
                    )
                    snap.source = "brsapi"
                    record_provider_health(
                        "commodities", "CONNECTED", int((time.perf_counter() - t0) * 1000), increment_quota=1
                    )
            except Exception as exc:
                safe_msg = sanitize_error_text(exc, 160)
                logger.warning("Commodities BrsApi fetch failed: %s", safe_msg)
                record_provider_health("commodities", "DELAYED", error=safe_msg)

        self._cache["macro"] = snap
        return snap
