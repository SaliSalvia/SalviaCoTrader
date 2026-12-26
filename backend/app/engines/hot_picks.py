"""Phase 2 live Hot Picks engine — two horizons (SHORT / MEDIUM) with hard filters.

Changes from Phase 1:
  - The hourly horizon is REMOVED (no real hourly data exists). Only SHORT (3-10
    trading days) and MEDIUM (15-45 trading days) remain.
  - Artificial fixed-percentage targets are REMOVED. Target and stop-loss are real
    swing pivots (fractal 2-2) evaluated in `signal_engine`.
  - Every candidate passes the 7 deterministic filters (fresh data, tradability, median
    20-day value >= MIN_VALUE_RIAL, non-defensive regime, Codal veto, R/R after fees >= 1.5,
    real pMin/pMax compatibility). Any failure -> WAIT with blockers, never a buy card.
  - Codal is checked for ALL pool candidates (not only the top 2 per horizon); the
    adapter enforces >= 2.6 s spacing and caches results.
  - News/rumors have NO score weight (veto/evidence only).
  - Ranking uses only backtestable factors (see `signal_engine` docstring for weights
    and numeric examples). The buy list is NOT force-filled: 0..4 cards per horizon.

Two-condition market regime (step 4.6) — `detect_market_regime`:
  - BULLISH (buying allowed) requires BOTH:
      1) TEDPIX index (ins_code 32097828799138957) close > EMA50 of its own stored
         closes in `market_history`, AND
      2) breadth: share of positive active symbols > 35%.
  - BEARISH_DEFENSIVE when either condition fails: index below EMA50 OR breadth <= 35%.
  - If index history is missing (< 50 rows), only breadth is used and the response says
    explicitly that index data is unavailable (`index_data_available=False`).
  - Numeric example: index closes 100..200 rising -> last close above EMA50 = True.
      breadth = 48% (> 35%) -> BULLISH (buying allowed).
      breadth = 30% (<= 35%) -> BEARISH_DEFENSIVE (zero buy picks), even if index is above.
      index falling below its EMA50 with breadth 60% -> BEARISH_DEFENSIVE.
  - Defensive regime output: ZERO buy cards + honest message
    «رژیم بازار تدافعی است؛ پیش‌فرض سیستم صبر است.» (no showcase/caution cards either).
"""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator, Dict, List, Optional, Sequence, Tuple

from ..adapters.codal import CodalAdapter, CodalFetchResult
from ..adapters.commodities import CommoditiesAdapter
from ..adapters.llm import DualPathLLMAdapter
from ..adapters.news import NewsAdapter
from ..adapters.tsetmc import CandleBar, MarketSnapshot, TsetmcAdapter
from ..config import Settings, get_settings
from ..db import (
    get_cached_analysis,
    get_recent_trading_dates,
    insert_ledger_entry,
    list_flow_history,
    list_market_history,
    set_cached_analysis,
)
from ..schemas import (
    ENGINE_VERSION,
    HotPickCardDto,
    HotPicksFinalResultDto,
    HotPicksHorizonsDto,
    MarketRegimeDto,
    SignalContract,
)
from ..utils import (
    jalali_date_int_for,
    net_expected_profit_pct,
    stable_hash,
    tehran_now,
    utc_now_iso,
)
from .decision import build_evidence_bundle
from .fundamental import FundamentalReport, evaluate_fundamentals
from .rumor_verifier import VerifiedNewsReport, verify_and_cluster_news
from .signal_engine import (
    MAX_CARDS_PER_HORIZON,
    SignalEvaluation,
    evaluate_signal,
    index_above_ema50,
    index_return_20d_pct,
)

# TEDPIX overall index ins_code (same constant used by the ledger benchmark in main.py)
INDEX_INS_CODE = "32097828799138957"
DEFENSIVE_MESSAGE_FA = "رژیم بازار تدافعی است؛ پیش‌فرض سیستم صبر است."
HOT_PICKS_CACHE_KEY = "hot_picks:v2:latest"


def _sse_event(event_name: str, data: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def detect_market_regime(
    snapshots: Sequence[MarketSnapshot],
    index_bars: Optional[Sequence[dict]] = None,
) -> MarketRegimeDto:
    """Two-condition regime: TEDPIX > its EMA50 AND breadth > 35% (see module docstring)."""
    active = [s for s in snapshots if not s.is_halted and s.value_rial > 0]
    if active:
        green = sum(1 for s in active if s.daily_change_pct > 0)
        breadth = round((green / float(len(active))) * 100.0, 1)
    else:
        breadth = 0.0

    idx_flag = index_above_ema50(index_bars or [])
    index_available = idx_flag is not None
    if index_available:
        allowed = bool(idx_flag) and breadth > 35.0
        idx_text = "شاخص کل بالای EMA50 خود است" if idx_flag else "شاخص کل زیر EMA50 خود است"
        basis = f"{idx_text} و {breadth:.1f}٪ نمادهای فعال مثبت هستند"
    else:
        allowed = breadth > 35.0
        basis = (
            f"داده شاخص کل برای محاسبه EMA50 در دسترس نیست؛ فقط breadth ({breadth:.1f}٪ مثبت) ملاک است"
        )

    if allowed:
        return MarketRegimeDto(
            state="BULLISH",
            title_fa="رژیم بازار: صعودی/مجاز",
            summary_fa=f"{basis}. ورود فقط پس از عبور از هر ۷ فیلتر قطعی مجاز است.",
            breadth_green_pct=breadth,
            index_above_ema50=idx_flag,
            index_data_available=index_available,
        )
    return MarketRegimeDto(
        state="BEARISH_DEFENSIVE",
        title_fa="رژیم بازار: تدافعی/غیرمجاز",
        summary_fa=f"{basis}. {DEFENSIVE_MESSAGE_FA}",
        breadth_green_pct=breadth,
        index_above_ema50=idx_flag,
        index_data_available=index_available,
    )


async def _select_horizon_candidates(
    tsetmc: TsetmcAdapter,
    snapshots: List[MarketSnapshot],
    settings: Settings,
) -> Tuple[List[MarketSnapshot], List[MarketSnapshot]]:
    """Bounded candidate pools for SHORT and MEDIUM (6 each, deduplicated by ins_code).

    Pools are built from the top 24 symbols by today's traded value; real individual/legal
    flow is enriched BEFORE selection. Deterministic filters and ranking then apply
    equally to every pool candidate — this step only limits network calls.
    """
    liquid = [
        s
        for s in snapshots
        if not s.is_halted and s.close_price_rial > 0 and s.value_rial > 0
    ]
    if not liquid:
        return [], []
    pool = sorted(liquid, key=lambda s: s.value_rial, reverse=True)[:24]
    await asyncio.gather(*(tsetmc.enrich_client_type(s) for s in pool))

    def flow(s: MarketSnapshot) -> float:
        return float(s.real_money_flow_billion_toman) if s.real_money_flow_billion_toman is not None else 0.0

    short_pool = sorted(
        pool,
        key=lambda s: (s.daily_change_pct, flow(s), s.value_rial),
        reverse=True,
    )[:6]
    medium_pool = sorted(
        pool,
        key=lambda s: (
            float(s.buyer_power_ratio) if s.buyer_power_ratio is not None else 0.0,
            flow(s),
            s.value_rial,
        ),
        reverse=True,
    )[:6]
    return short_pool, medium_pool


def _bars_from_history_rows(rows: Sequence[dict]) -> List[CandleBar]:
    return [
        CandleBar(
            date_int=int(r["d_even"]),
            open=float(r["open"] or 0.0),
            high=float(r["high"] or 0.0),
            low=float(r["low"] or 0.0),
            close=float(r["close"] or 0.0),
            volume=float(r["volume"] or 0.0),
        )
        for r in rows
        if r.get("close") is not None
    ]


def _horizon_label_fa(horizon: str) -> str:
    if horizon == "SHORT":
        return "کاندیدای خرید کوتاه‌مدت (۳ تا ۱۰ روز)"
    return "کاندیدای خرید میان‌مدت (۱۵ تا ۴۵ روز)"


class HotPicksEngine:
    def __init__(
        self,
        tsetmc: TsetmcAdapter,
        codal: CodalAdapter,
        commodities: CommoditiesAdapter,
        news: NewsAdapter,
        llm: DualPathLLMAdapter,
        scan_lock: Optional[asyncio.Lock] = None,
    ) -> None:
        self._tsetmc = tsetmc
        self._codal = codal
        self._commodities = commodities
        self._news = news
        self._llm = llm
        self._scan_lock = scan_lock

    async def _emit_cached(self, cached: dict) -> AsyncIterator[str]:
        yield _sse_event(
            "stage",
            {
                "percent": 100,
                "step_id": "RISK_GUARD",
                "status": "DONE",
                "message_fa": "نتیجه کش‌شده تازه (کمتر از ۳۰ دقیقه پیش) بارگذاری شد.",
                "eta_seconds": 0,
            },
        )
        yield _sse_event("ai_thought", {"delta": "نمایش آخرین اسکن زنده کش‌شده برای جلوگیری از فشار روی کدال."})
        yield _sse_event("final_result", cached)

    async def stream_hot_picks(self, force: bool = False) -> AsyncIterator[str]:
        if not force:
            cached = get_cached_analysis(HOT_PICKS_CACHE_KEY)
            if cached:
                async for ev in self._emit_cached(cached):
                    yield ev
                return

        # Single-flight: never run two live scans at the same time
        if self._scan_lock is None:
            async for ev in self._stream_live_scan():
                yield ev
            return
        async with self._scan_lock:
            async for ev in self._stream_live_scan():
                yield ev

    async def _stream_live_scan(self) -> AsyncIterator[str]:
        settings = get_settings()

        # STAGE 1: MARKET_FILTER + two-condition regime
        yield _sse_event(
            "stage",
            {
                "percent": 15,
                "step_id": "MARKET_FILTER",
                "status": "RUNNING",
                "message_fa": "در حال دریافت تابلو، محاسبه رژیم دوشرطی (شاخص/EMA50 و breadth) و فیلتر اولیه...",
                "eta_seconds": 20,
            },
        )
        snapshots = await self._tsetmc.fetch_market_watch(force=True)
        index_bars = list_market_history(INDEX_INS_CODE, limit=400)
        regime = detect_market_regime(snapshots, index_bars)

        # Defensive regime -> zero buy cards, honest message, no showcase cards.
        if regime.state == "BEARISH_DEFENSIVE":
            async for ev in self._stream_defensive_result(regime, snapshots):
                yield ev
            return

        short_pool, medium_pool = await _select_horizon_candidates(self._tsetmc, snapshots, settings)
        unique_candidates: Dict[str, MarketSnapshot] = {}
        for snap in short_pool + medium_pool:
            unique_candidates.setdefault(snap.ins_code, snap)
        yield _sse_event(
            "ai_thought",
            {
                "delta": (
                    f"از {len(snapshots)} نماد، {len(unique_candidates)} کاندیدا برای دو افق کوتاه‌مدت و میان‌مدت "
                    f"انتخاب شد. {regime.title_fa} — {regime.breadth_green_pct:.1f}٪ نمادها مثبت هستند.\n"
                )
            },
        )

        # STAGE 2: CHARTS_TA — >= 160 daily candles per candidate (need >= 120 for filters)
        yield _sse_event(
            "stage",
            {
                "percent": 40,
                "step_id": "CHARTS_TA",
                "status": "RUNNING",
                "message_fa": "در حال دریافت تاریخچه تعدیل‌شده و محاسبه EMA، RSI وایلدر، ATR و پیوت‌های سویینگ...",
                "eta_seconds": 14,
            },
        )
        macro = await self._commodities.get_macro_snapshot()
        bars_map: Dict[str, List[CandleBar]] = {}
        for ins_code in unique_candidates:
            bars = await self._tsetmc.fetch_daily_history(ins_code, days=160)
            if not bars:
                bars = _bars_from_history_rows(list_market_history(ins_code, limit=160))
            bars_map[ins_code] = bars
        await asyncio.sleep(0.05)

        # STAGE 3: CODAL_SCAN — every pool candidate is checked (2.6s spacing + cache)
        yield _sse_event(
            "stage",
            {
                "percent": 65,
                "step_id": "CODAL_SCAN",
                "status": "RUNNING",
                "message_fa": "در حال بررسی کدال برای همهٔ کاندیداهای نهایی (پوشش کامل، وقفه ایمن ضدبلاک)...",
                "eta_seconds": 30,
            },
        )
        sector_pe_buckets: Dict[str, List[float]] = {}
        for s in snapshots:
            if s.sector_name and s.pe is not None and 0.5 < s.pe < 60.0:
                sector_pe_buckets.setdefault(s.sector_name, []).append(s.pe)

        codal_map: Dict[str, CodalFetchResult] = {}
        fund_map: Dict[str, FundamentalReport] = {}
        for ins_code, snap in unique_candidates.items():
            codal_result = await self._codal.fetch_recent_disclosures_checked(snap.ticker, limit=8)
            codal_map[ins_code] = codal_result
            peers = sector_pe_buckets.get(snap.sector_name, [])
            sector_pe = round(sum(peers) / float(len(peers)), 2) if len(peers) >= 3 else None
            fund_map[ins_code] = evaluate_fundamentals(
                snap.market_type, snap.pe, sector_pe, codal_result.disclosures
            )

        # STAGE 4: WEB_NEWS — news is evidence/veto only, never a score component
        yield _sse_event(
            "stage",
            {
                "percent": 80,
                "step_id": "WEB_NEWS",
                "status": "RUNNING",
                "message_fa": "در حال خوشه‌بندی اخبار و راستی‌آزمایی شایعات در برابر کدال (فقط شاهد و وتو)...",
                "eta_seconds": 5,
            },
        )
        news_map: Dict[str, VerifiedNewsReport] = {}
        for ins_code, snap in unique_candidates.items():
            raw_news = await self._news.fetch_symbol_news(snap.ticker, snap.company_name)
            news_map[ins_code] = verify_and_cluster_news(raw_news, codal_map[ins_code].disclosures)

        # Deterministic filters + backtestable ranking for both horizons
        recent_dates = get_recent_trading_dates(limit=7)
        index_return = index_return_20d_pct(index_bars)
        today_jalali = jalali_date_int_for(tehran_now(settings.tehran_tz), settings.tehran_tz)

        def evaluate_for(snap: MarketSnapshot, horizon: str) -> SignalEvaluation:
            return evaluate_signal(
                snap,
                bars_map.get(snap.ins_code, []),
                horizon=horizon,  # type: ignore[arg-type]
                codal=codal_map[snap.ins_code],
                news=news_map[snap.ins_code],
                fund=fund_map[snap.ins_code],
                macro_score=macro.sector_score(snap.sector_name),
                regime_defensive=False,
                index_return_20d_pct=index_return,
                flow_history=list_flow_history(snap.ins_code, limit=6),
                recent_trading_dates=recent_dates,
                today_jalali=today_jalali,
                market_weekdays=settings.market_weekdays,
                settings=settings,
            )

        short_cards, short_blocked = self._build_horizon(
            "SHORT", short_pool, evaluate_for, fund_map, news_map, settings
        )
        medium_cards, medium_blocked = self._build_horizon(
            "MEDIUM", medium_pool, evaluate_for, fund_map, news_map, settings
        )
        blocked_signals: List[SignalContract] = []
        seen_blocked: set[tuple[str, str]] = set()
        for sig in short_blocked + medium_blocked:
            key = (sig.ins_code, sig.horizon)
            if key in seen_blocked:
                continue
            seen_blocked.add(key)
            blocked_signals.append(sig)
        blocked_signals = blocked_signals[:20]

        # STAGE 5: AI_THINKING — LLM explains the structured payload; numbers are validated
        yield _sse_event(
            "stage",
            {
                "percent": 92,
                "step_id": "AI_THINKING",
                "status": "RUNNING",
                "message_fa": "در حال تولید توضیح فارسی از داده ساختاریافته (LLM فقط توضیح‌دهنده است)...",
                "eta_seconds": 3,
            },
        )
        payload = self._build_explanation_payload(regime, short_cards, medium_cards, blocked_signals)
        async for chunk in self._llm.explain_stream(payload):
            yield _sse_event("ai_thought", {"delta": chunk})

        # STAGE 6: RISK_GUARD & Final Result (zero or more BUY_CANDIDATE cards per horizon)
        final_dto = HotPicksFinalResultDto(
            percent=100,
            generated_at_utc=utc_now_iso(),
            market_regime=regime,
            horizons=HotPicksHorizonsDto(
                short_term_days=short_cards,
                medium_term_45d=medium_cards,
            ),
            blocked_candidates=blocked_signals,
        )
        result_payload = final_dto.model_dump()
        set_cached_analysis(HOT_PICKS_CACHE_KEY, result_payload, regime.state, ttl_seconds=1800)

        self._log_to_ledger("HOT_PICK_SHORT", short_cards)
        self._log_to_ledger("HOT_PICK_MEDIUM", medium_cards)

        yield _sse_event(
            "stage",
            {
                "percent": 100,
                "step_id": "RISK_GUARD",
                "status": "DONE",
                "message_fa": "اسکن زنده با فیلترهای قطعی تکمیل شد.",
                "eta_seconds": 0,
            },
        )
        yield _sse_event("final_result", result_payload)

    async def _stream_defensive_result(
        self,
        regime: MarketRegimeDto,
        snapshots: Sequence[MarketSnapshot],
    ) -> AsyncIterator[str]:
        """Defensive regime: zero buy cards, no caution cards, honest patience message."""
        for percent, step_id, message in (
            (45, "CHARTS_TA", "رژیم تدافعی: تحلیل خرید انجام نمی‌شود."),
            (70, "CODAL_SCAN", "رژیم تدافعی: فیلتر کدال برای لیست خرید لازم نیست."),
            (85, "WEB_NEWS", "رژیم تدافعی: خبر و شایعه مجوز خرید نمی‌دهد."),
            (95, "AI_THINKING", "در حال ثبت پیام صادقانه رژیم تدافعی..."),
        ):
            yield _sse_event(
                "stage",
                {
                    "percent": percent,
                    "step_id": step_id,
                    "status": "RUNNING",
                    "message_fa": message,
                    "eta_seconds": 1,
                },
            )

        payload = self._build_explanation_payload(regime, [], [], [])
        async for chunk in self._llm.explain_stream(payload):
            yield _sse_event("ai_thought", {"delta": chunk})

        final_dto = HotPicksFinalResultDto(
            percent=100,
            generated_at_utc=utc_now_iso(),
            market_regime=regime,
            horizons=HotPicksHorizonsDto(short_term_days=[], medium_term_45d=[]),
            blocked_candidates=[],
        )
        result_payload = final_dto.model_dump()
        set_cached_analysis(HOT_PICKS_CACHE_KEY, result_payload, regime.state, ttl_seconds=1800)
        yield _sse_event(
            "stage",
            {
                "percent": 100,
                "step_id": "RISK_GUARD",
                "status": "DONE",
                "message_fa": DEFENSIVE_MESSAGE_FA,
                "eta_seconds": 0,
            },
        )
        yield _sse_event("final_result", result_payload)

    def _build_horizon(
        self,
        horizon: str,
        candidates: Sequence[MarketSnapshot],
        evaluate_for,
        fund_map: Dict[str, FundamentalReport],
        news_map: Dict[str, VerifiedNewsReport],
        settings: Settings,
    ) -> Tuple[List[HotPickCardDto], List[SignalContract]]:
        """Filter + rank a pool. Returns (buy cards, blocked signals). Never force-fills."""
        buy: List[Tuple[int, MarketSnapshot, SignalEvaluation]] = []
        blocked: List[SignalContract] = []
        for snap in candidates:
            ev = evaluate_for(snap, horizon)
            if ev.signal.action == "BUY_CANDIDATE":
                buy.append((ev.confluence_score, snap, ev))
            else:
                blocked.append(ev.signal)
        buy.sort(key=lambda item: item[0], reverse=True)

        cards: List[HotPickCardDto] = []
        for rank, (score, snap, ev) in enumerate(buy[:MAX_CARDS_PER_HORIZON], start=1):
            signal = ev.signal
            target = int(signal.target_rial or 0)
            stop = int(signal.stop_loss_rial or 0)
            price = int(ev.price)
            entry = signal.entry_zone_rial if len(signal.entry_zone_rial) == 2 else [price, price]
            evidence = build_evidence_bundle(
                snap, ev.technical, fund_map[snap.ins_code], news_map[snap.ins_code], signal.stop_loss_rial
            )
            cards.append(
                HotPickCardDto(
                    rank=rank,
                    ins_code=snap.ins_code,
                    ticker=snap.ticker,
                    company_name=snap.company_name,
                    current_price_rial=price,
                    data_date=signal.data_date,
                    confluence_score=score,
                    safety_badge=(
                        "STRONG_CONVERGENCE"
                        if score >= settings.safe_confluence_threshold
                        else "CAUTION_BEST_AVAILABLE"
                    ),
                    entry_zone_rial=entry,
                    target_rial=target,
                    net_expected_profit_pct=(
                        net_expected_profit_pct(price, target, settings.round_trip_commission_rate)
                        if target > price
                        else 0.0
                    ),
                    stop_loss_rial=stop,
                    risk_reward_ratio=float(signal.rr_after_fees or 0.0),
                    action_label_fa=_horizon_label_fa(horizon),
                    short_reason_fa=signal.reasons[0] if signal.reasons else "",
                    evidence=evidence,
                    signal=signal,
                )
            )
        return cards, blocked

    @staticmethod
    def _build_explanation_payload(
        regime: MarketRegimeDto,
        short_cards: Sequence[HotPickCardDto],
        medium_cards: Sequence[HotPickCardDto],
        blocked_signals: Sequence[SignalContract],
    ) -> dict:
        picks = []
        for horizon, cards in (("SHORT", short_cards), ("MEDIUM", medium_cards)):
            for card in cards:
                entry = card.entry_zone_rial if len(card.entry_zone_rial) == 2 else [0, 0]
                picks.append(
                    {
                        "ticker": card.ticker,
                        "horizon": horizon,
                        "score": card.confluence_score,
                        "entry_low_rial": entry[0],
                        "entry_high_rial": entry[1],
                        "stop_loss_rial": card.signal.stop_loss_rial or 0,
                        "target_rial": card.signal.target_rial or 0,
                        "rr_after_fees": card.signal.rr_after_fees or 0,
                        "reasons": card.signal.reasons[:3],
                    }
                )
        return {
            "engine_version": ENGINE_VERSION,
            "regime": {
                "state": regime.state,
                "title_fa": regime.title_fa,
                "summary_fa": regime.summary_fa,
                "breadth_green_pct": regime.breadth_green_pct,
                "index_above_ema50": regime.index_above_ema50,
                "index_data_available": regime.index_data_available,
            },
            "picks": picks,
            "picks_count": len(picks),
            "blocked_count": len(blocked_signals),
            "blocked_reasons": sorted({b.code for s in blocked_signals for b in s.blockers}),
        }

    @staticmethod
    def _log_to_ledger(source_type: str, cards: List[HotPickCardDto]) -> None:
        day_stamp = utc_now_iso()[:10]
        for card in cards:
            entry_id = stable_hash(f"{day_stamp}:{source_type}:{card.ins_code}", 20)
            insert_ledger_entry(
                {
                    "id": entry_id,
                    "source_type": source_type,
                    "ins_code": card.ins_code,
                    "ticker": card.ticker,
                    "role": "BUYER",
                    "action_code": card.signal.action,
                    "confluence_score": card.confluence_score,
                    "price_at_rec_rial": card.current_price_rial,
                    "stop_loss_rial": card.signal.stop_loss_rial,
                    "target_rial": card.signal.target_rial,
                    "horizon": card.signal.horizon,
                    "engine_version": card.signal.engine_version,
                    "created_at": utc_now_iso(),
                }
            )
