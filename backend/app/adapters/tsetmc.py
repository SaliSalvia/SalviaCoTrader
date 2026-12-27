"""Multi-API Cascade adapter for Tehran Stock Exchange market data.

Cascade order:
  1. Primary:   cdn.tsetmc.com JSON API (marketwatch, closing price, client type, daily history)
  2. Fallback1: BrsApi.ir (when BRSAPI_KEY is configured — also supports margin/FX macro)

All responses are TTL-cached to stay friendly to TSETMC and fit comfortably in 2.5 GB RAM.
A single shared httpx.AsyncClient is injected by the app lifespan; a global >= 0.5s spacing
lock protects cdn.tsetmc.com from bursts. Missing data stays None (never a fake default).
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx
from cachetools import TTLCache

from ..config import get_settings
from ..db import get_recent_volume_rows, record_provider_health, upsert_flow_history, upsert_instruments
from ..utils import average_prior_volume, normalize_persian, safe_div, sanitize_error_text

logger = logging.getLogger(__name__)

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.7",
}


@dataclass
class CandleBar:
    date_int: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    # Last traded price (pDrCotVal). Daily technical analysis uses `close` (pClosing);
    # real-time alerts use the live last trade from MarketSnapshot.last_price_rial.
    last_price: float = 0.0


@dataclass
class MarketSnapshot:
    ins_code: str
    ticker: str
    company_name: str
    market_type: str = "BOURSE"  # BOURSE | FARABOURSE | ETF | FUND
    sector_name: str = ""
    isin: Optional[str] = None
    last_price_rial: int = 0
    close_price_rial: int = 0
    yesterday_price_rial: int = 0
    daily_change_pct: float = 0.0
    volume: int = 0
    value_rial: int = 0
    base_volume: int = 0
    trade_count: int = 0
    pe: Optional[float] = None
    eps: Optional[float] = None
    # Orderbook top-of-book & queue detection
    bid_price_1: int = 0
    bid_vol_1: int = 0
    ask_price_1: int = 0
    ask_vol_1: int = 0
    price_max_limit: int = 0
    price_min_limit: int = 0
    is_halted: bool = False
    is_buy_queue_locked: bool = False
    is_sell_queue_locked: bool = False
    # False when the upstream source cannot report queue state (e.g. BrsApi)
    queue_status_known: bool = True
    # Individual (حقیقی) vs Legal (حقوقی) flow — None until enriched from a real source
    buy_i_count: int = 0
    buy_i_vol: int = 0
    sell_i_count: int = 0
    sell_i_vol: int = 0
    buyer_power_ratio: Optional[float] = None
    real_money_flow_billion_toman: Optional[float] = None
    # Average volume of the 20 trading days before `data_date` (from market_history)
    avg_volume_20d: Optional[float] = None
    # Last trading day (TSETMC dEven) of the snapshot
    data_date: Optional[int] = None
    source_used: str = "tsetmc"
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def volume_ratio(self) -> Optional[float]:
        """Today's volume divided by the 20-day average volume (None when unknown).

        Never divides by `base_volume` and never returns a fabricated 1.0.
        """
        if self.avg_volume_20d is None or self.avg_volume_20d <= 0 or self.volume <= 0:
            return None
        return round(float(self.volume) / float(self.avg_volume_20d), 2)


def _infer_market_type(market_code: str, ticker: str, company_name: str) -> str:
    name_norm = normalize_persian(f"{ticker} {company_name}")
    if "صندوق" in name_norm or "etf" in name_norm or ticker in {"اهرم", "جهش", "شتاب", "موج", "دارا یکم"}:
        return "ETF"
    if market_code in {"IFB", "303", "309", "313", "315"} or "فرابورس" in name_norm:
        return "FARABOURSE"
    return "BOURSE"


class TsetmcAdapter:
    def __init__(self, client: Optional[httpx.AsyncClient] = None) -> None:
        settings = get_settings()
        self._timeout = settings.http_timeout_sec
        self._client = client
        self._min_interval = max(0.0, settings.tsetmc_min_interval_sec)
        self._rate_lock = asyncio.Lock()
        self._last_request_ts = 0.0
        self._market_cache: TTLCache = TTLCache(maxsize=2, ttl=settings.market_cache_ttl_sec)
        self._history_cache: TTLCache = TTLCache(maxsize=200, ttl=1800)
        self._client_type_cache: TTLCache = TTLCache(maxsize=200, ttl=settings.market_cache_ttl_sec)

    async def _get_json(self, url: str, provider_id: str) -> Optional[Any]:
        t0 = time.perf_counter()
        if "cdn.tsetmc.com" in url:
            # Global minimum spacing between requests to the TSETMC CDN host
            async with self._rate_lock:
                elapsed = time.monotonic() - self._last_request_ts
                if elapsed < self._min_interval:
                    await asyncio.sleep(self._min_interval - elapsed)
                self._last_request_ts = time.monotonic()
        try:
            if self._client is not None:
                resp = await self._client.get(url, headers=_DEFAULT_HEADERS, timeout=self._timeout)
            else:
                async with httpx.AsyncClient(
                    timeout=self._timeout, headers=_DEFAULT_HEADERS, follow_redirects=True
                ) as client:
                    resp = await client.get(url)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code == 200:
                record_provider_health(provider_id, "CONNECTED", latency_ms, increment_quota=1)
                return resp.json()
            status = "RATE_LIMITED" if resp.status_code == 429 else "DELAYED"
            record_provider_health(provider_id, status, latency_ms, error=f"HTTP {resp.status_code}")
            return None
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            safe_error = sanitize_error_text(exc)
            logger.warning("Provider %s failed for %s: %s", provider_id, url.split("?", 1)[0], safe_error)
            record_provider_health(provider_id, "FAILED", latency_ms, error=safe_error)
            return None

    async def fetch_market_watch(self, force: bool = False) -> List[MarketSnapshot]:
        """Fetch live market snapshot (~800 symbols) with multi-API fallback."""
        if not force and "watch" in self._market_cache:
            return self._market_cache["watch"]

        snapshots = await self._fetch_from_tsetmc_cdn()
        if not snapshots:
            snapshots = await self._fetch_from_brsapi_market()

        if snapshots:
            self._attach_volume_ratios(snapshots)
            self._market_cache["watch"] = snapshots
            upsert_instruments(
                [
                    {
                        "ins_code": s.ins_code,
                        "isin": s.isin,
                        "ticker": s.ticker,
                        "company_name": s.company_name,
                        "market_type": s.market_type,
                        "sector_name": s.sector_name,
                        "base_volume": s.base_volume,
                    }
                    for s in snapshots
                ]
            )
        return snapshots

    @staticmethod
    def _attach_volume_ratios(snapshots: List[MarketSnapshot]) -> None:
        """Attach avg_volume_20d from market_history (previous 20 trading days)."""
        try:
            volume_rows = get_recent_volume_rows(per_symbol_rows=21)
        except Exception as exc:  # DB enrichment must never break the live watch
            logger.warning("Volume history lookup failed: %s", exc)
            return
        for snap in snapshots:
            rows = volume_rows.get(snap.ins_code) or []
            avg_vol = average_prior_volume(rows, snap.data_date, lookback=20)
            snap.avg_volume_20d = avg_vol

    async def _fetch_from_tsetmc_cdn(self) -> List[MarketSnapshot]:
        url = "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch?market=0&industrialGroup=&paperTypes%5B0%5D=1&paperTypes%5B1%5D=2&paperTypes%5B2%5D=8&showTraded=false&withBestLimits=true&hEven=0&RefID=0"
        data = await self._get_json(url, "tsetmc")
        if not isinstance(data, dict):
            return []
        rows = data.get("marketwatch") or []
        results: List[MarketSnapshot] = []
        for row in rows:
            try:
                ins_code = str(row.get("insCode") or "").strip()
                ticker = str(row.get("lva") or "").strip()
                company = str(row.get("lvc") or ticker).strip()
                if not ins_code or not ticker:
                    continue
                last_p = int(row.get("pdv") or row.get("pcl") or 0)
                close_p = int(row.get("pcl") or last_p)
                prev_p = int(row.get("py") or close_p or 1)
                last_for_change = last_p or close_p
                change_pct = round(safe_div((last_for_change - prev_p) * 100.0, float(prev_p), 0.0), 2)
                max_lim = int(row.get("pMax") or 0)
                min_lim = int(row.get("pMin") or 0)
                best_limits = row.get("blDs") or []
                lvl1 = next((b for b in best_limits if b.get("n") == 1), best_limits[0] if best_limits else {})
                bid_p1 = int(lvl1.get("pMeDem") or 0)
                bid_v1 = int(lvl1.get("qTitMeDem") or 0)
                ask_p1 = int(lvl1.get("pMeOf") or 0)
                ask_v1 = int(lvl1.get("qTitMeOf") or 0)
                eps = float(row["eps"]) if row.get("eps") not in (None, "") else None
                pe = round(safe_div(float(close_p), eps, 0.0), 2) if eps and eps > 0 else None

                is_buy_q = max_lim > 0 and bid_p1 > 0 and bid_p1 >= max_lim and ask_v1 == 0
                is_sell_q = min_lim > 0 and ask_p1 > 0 and ask_p1 <= min_lim and bid_v1 == 0
                vol = int(row.get("qTotTran5J") or 0)
                val = int(row.get("qTotCap") or 0)
                d_even_raw = row.get("dEven")
                data_date = int(d_even_raw) if d_even_raw not in (None, "", 0, "0") else None

                results.append(
                    MarketSnapshot(
                        ins_code=ins_code,
                        ticker=ticker,
                        company_name=company,
                        market_type=_infer_market_type(str(row.get("cSecVal") or ""), ticker, company),
                        sector_name=str(row.get("lSecVal") or ""),
                        isin=str(row.get("cIsin") or "") or None,
                        last_price_rial=last_p,
                        close_price_rial=close_p,
                        yesterday_price_rial=prev_p,
                        daily_change_pct=change_pct,
                        volume=vol,
                        value_rial=val,
                        base_volume=int(row.get("bVol") or 0),
                        trade_count=int(row.get("zTotTran") or 0),
                        pe=pe,
                        eps=eps,
                        bid_price_1=bid_p1,
                        bid_vol_1=bid_v1,
                        ask_price_1=ask_p1,
                        ask_vol_1=ask_v1,
                        price_max_limit=max_lim,
                        price_min_limit=min_lim,
                        is_halted=vol == 0 and int(row.get("zTotTran") or 0) == 0,
                        is_buy_queue_locked=is_buy_q,
                        is_sell_queue_locked=is_sell_q,
                        queue_status_known=True,
                        data_date=data_date,
                        source_used="tsetmc",
                    )
                )
            except Exception:
                continue
        return results

    async def _fetch_from_brsapi_market(self) -> List[MarketSnapshot]:
        key = get_settings().brsapi_key
        if not key:
            return []
        url = f"https://BrsApi.ir/Api/Tsetmc/AllSymbols.php?key={key}"
        data = await self._get_json(url, "brsapi")
        if not isinstance(data, list):
            return []
        results: List[MarketSnapshot] = []
        for row in data:
            try:
                ins_code = str(row.get("insCode") or row.get("l18_id") or "").strip()
                ticker = str(row.get("l18") or "").strip()
                company = str(row.get("l30") or ticker).strip()
                if not ins_code or not ticker:
                    continue
                close_p = int(float(row.get("pc") or 0))
                last_p = int(float(row.get("pl") or close_p))
                prev_p = int(float(row.get("py") or close_p or 1))
                pe_raw = row.get("pe")
                pe = float(pe_raw) if pe_raw not in (None, "", "0") else None
                vol = int(float(row.get("tvol") or 0))
                val = int(float(row.get("tval") or 0))
                buy_i_c = int(float(row.get("Buy_CountI") or 0))
                buy_i_v = int(float(row.get("Buy_I_Volume") or 0))
                sell_i_c = int(float(row.get("Sell_CountI") or 0))
                sell_i_v = int(float(row.get("Sell_I_Volume") or 0))
                has_flow = (buy_i_c > 0 or sell_i_c > 0 or buy_i_v > 0 or sell_i_v > 0)
                buy_cap = safe_div(float(buy_i_v) * last_p, float(buy_i_c), 0.0)
                sell_cap = safe_div(float(sell_i_v) * last_p, float(sell_i_c), 0.0)
                power = (
                    round(safe_div(buy_cap, sell_cap, 1.0), 2)
                    if has_flow and sell_cap > 0
                    else None
                )
                flow_bt = round(((buy_i_v - sell_i_v) * last_p) / 1e10, 2) if has_flow else None

                results.append(
                    MarketSnapshot(
                        ins_code=ins_code,
                        ticker=ticker,
                        company_name=company,
                        market_type=_infer_market_type(str(row.get("cs_id") or ""), ticker, company),
                        sector_name=str(row.get("cs") or ""),
                        isin=str(row.get("isin") or "") or None,
                        last_price_rial=last_p,
                        close_price_rial=close_p,
                        yesterday_price_rial=prev_p,
                        daily_change_pct=round(safe_div(((last_p or close_p) - prev_p) * 100.0, float(prev_p), 0.0), 2),
                        volume=vol,
                        value_rial=val,
                        base_volume=int(float(row.get("bvol") or 0)),
                        trade_count=int(float(row.get("tno") or 0)),
                        pe=pe,
                        buy_i_count=buy_i_c,
                        buy_i_vol=buy_i_v,
                        sell_i_count=sell_i_c,
                        sell_i_vol=sell_i_v,
                        buyer_power_ratio=power,
                        real_money_flow_billion_toman=flow_bt,
                        queue_status_known=False,
                        source_used="brsapi",
                    )
                )
            except Exception:
                continue
        return results

    async def enrich_client_type(self, snapshot: MarketSnapshot) -> MarketSnapshot:
        """Fetch real individual vs legal client type flow from cdn.tsetmc.com."""
        if snapshot.buy_i_count > 0 and snapshot.sell_i_count > 0:
            return snapshot
        cache_key = f"ct:{snapshot.ins_code}"
        data = self._client_type_cache.get(cache_key)
        if data is None:
            url = f"https://cdn.tsetmc.com/api/ClientType/GetClientType/{snapshot.ins_code}/1/0"
            data = await self._get_json(url, "tsetmc")
            if data is not None:
                self._client_type_cache[cache_key] = data
        ct = data.get("clientType") if isinstance(data, dict) else None
        if isinstance(ct, dict):
            b_cnt = int(ct.get("buy_CountI") or 0)
            b_vol = int(ct.get("buy_I_Volume") or 0)
            s_cnt = int(ct.get("sell_CountI") or 0)
            s_vol = int(ct.get("sell_I_Volume") or 0)
            if b_cnt == 0 and s_cnt == 0 and b_vol == 0 and s_vol == 0:
                return snapshot
            price = max(snapshot.last_price_rial, snapshot.close_price_rial, 1)
            buy_cap = safe_div(b_vol * price, float(b_cnt), 0.0)
            sell_cap = safe_div(s_vol * price, float(s_cnt), 0.0)
            snapshot.buy_i_count = b_cnt
            snapshot.buy_i_vol = b_vol
            snapshot.sell_i_count = s_cnt
            snapshot.sell_i_vol = s_vol
            if sell_cap > 0:
                snapshot.buyer_power_ratio = round(buy_cap / sell_cap, 2)
            elif buy_cap > 0:
                snapshot.buyer_power_ratio = None  # no real sell side to compare against
            snapshot.real_money_flow_billion_toman = round(((b_vol - s_vol) * price) / 1e10, 2)
            # Persist today's real net flow so the 3-5 day flow trend factor can use history.
            if snapshot.data_date is not None:
                try:
                    upsert_flow_history(
                        snapshot.ins_code,
                        int(snapshot.data_date),
                        snapshot.real_money_flow_billion_toman,
                        snapshot.buyer_power_ratio,
                    )
                except Exception as exc:  # DB enrichment must never break the live watch
                    logger.warning("Flow history insert failed: %s", exc)
        return snapshot

    async def fetch_daily_history(
        self,
        ins_code: str,
        days: int = 120,
        force: bool = False,
    ) -> List[CandleBar]:
        """Fetch adjusted daily OHLCV history (chronological oldest -> newest).

        `close` is the official closing price (pClosing). The last traded price
        (pDrCotVal) is kept separately in `last_price` — the two are never mixed.
        """
        cache_key = f"hist:{ins_code}:{days}"
        if not force and cache_key in self._history_cache:
            return self._history_cache[cache_key]

        url = f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{ins_code}/{days}"
        data = await self._get_json(url, "tsetmc")
        rows = data.get("closingPriceDaily") if isinstance(data, dict) else None
        bars: List[CandleBar] = []
        if isinstance(rows, list):
            for r in reversed(rows):
                try:
                    close = float(r.get("pClosing") or r.get("pDrCotVal") or 0)
                    last = float(r.get("pDrCotVal") or close or 0)
                    o = float(r.get("priceFirst") or close)
                    h = float(r.get("priceMax") or max(o, close))
                    l = float(r.get("priceMin") or min(o, close))
                    v = float(r.get("qTotTran5J") or 0)
                    d = int(r.get("dEven") or 0)
                    if close > 0 and v >= 0:
                        bars.append(
                            CandleBar(date_int=d, open=o, high=h, low=l, close=close, volume=v, last_price=last)
                        )
                except Exception:
                    continue
        if bars:
            self._history_cache[cache_key] = bars
        return bars

    async def fetch_symbol_snapshot(self, ins_code: str) -> Optional[MarketSnapshot]:
        """Get a single symbol snapshot from live watch cache or direct endpoint."""
        watch = await self.fetch_market_watch()
        found = next((s for s in watch if s.ins_code == ins_code), None)
        if found:
            return await self.enrich_client_type(found)

        # Direct fallback call for a specific symbol
        url = f"https://cdn.tsetmc.com/api/Instrument/GetInstrumentInfo/{ins_code}"
        info_data = await self._get_json(url, "tsetmc")
        info = info_data.get("instrumentInfo") if isinstance(info_data, dict) else None
        if not isinstance(info, dict):
            return None
        ticker = str(info.get("lVal18AFC") or ins_code)
        company = str(info.get("lVal30") or ticker)
        price_data = await self._get_json(
            f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceInfo/{ins_code}", "tsetmc"
        )
        pi = price_data.get("closingPriceInfo") if isinstance(price_data, dict) else {}
        pi = pi or {}
        close_p = int(pi.get("pClosing") or 0)
        last_p = int(pi.get("pDrCotVal") or close_p)
        prev_p = int(pi.get("priceYesterday") or close_p or 1)
        vol = int(pi.get("qTotTran5J") or 0)
        trade_count = int(pi.get("zTotTran") or 0)
        d_even_raw = pi.get("dEven")
        data_date = int(d_even_raw) if d_even_raw not in (None, "", 0, "0") else None
        snap = MarketSnapshot(
            ins_code=ins_code,
            ticker=ticker,
            company_name=company,
            market_type=_infer_market_type(str(info.get("flow") or ""), ticker, company),
            sector_name=str((info.get("sector") or {}).get("lSecVal") or ""),
            isin=str(info.get("instrumentID") or "") or None,
            last_price_rial=last_p,
            close_price_rial=close_p,
            yesterday_price_rial=prev_p,
            daily_change_pct=round(((last_p or close_p) - prev_p) * 100.0 / float(prev_p), 2) if prev_p else 0.0,
            volume=vol,
            value_rial=int(pi.get("qTotCap") or 0),
            base_volume=int(info.get("baseVol") or 0),
            trade_count=trade_count,
            is_halted=vol == 0 and trade_count == 0,
            data_date=data_date,
            source_used="tsetmc",
        )
        return await self.enrich_client_type(snap)
