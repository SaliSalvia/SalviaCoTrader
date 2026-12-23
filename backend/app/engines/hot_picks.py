"""3-Horizon Live Hot Picks Funnel (800 -> 18 -> 12) with real SSE events."""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator, List, Optional, Tuple

from ..adapters.codal import CodalAdapter
from ..adapters.commodities import CommoditiesAdapter
from ..adapters.llm import DualPathLLMAdapter
from ..adapters.news import NewsAdapter
from ..adapters.tsetmc import MarketSnapshot, TsetmcAdapter
from ..config import get_settings
from ..db import get_cached_analysis, insert_ledger_entry, set_cached_analysis
from ..schemas import (
    HotPickCardDto,
    HotPicksFinalResultDto,
    HotPicksHorizonsDto,
    MarketRegimeDto,
)
from ..utils import net_expected_profit_pct, stable_hash, utc_now_iso
from .decision import build_evidence_bundle, calculate_confluence_score, compute_orderbook_flow_score, compute_risk_reward_score
from .fundamental import evaluate_fundamentals
from .rumor_verifier import verify_and_cluster_news
from .technical import analyze_technicals


def _sse_event(event_name: str, data: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def detect_market_regime(snapshots: List[MarketSnapshot]) -> MarketRegimeDto:
    active = [s for s in snapshots if not s.is_halted and s.value_rial > 0]
    if not active:
        return MarketRegimeDto(
            state="CAUTIOUS_SIDEWAYS",
            title_fa="رژیم بازار: خنثی متمایل به احتیاط",
            summary_fa="داده تابلوی لحظه‌ای محدود است؛ ورود تنها با رعایت پله و حد ضرر توصیه می‌شود.",
            breadth_green_pct=50.0,
        )
    green_count = sum(1 for s in active if s.daily_change_pct > 0)
    breadth = round((green_count / float(len(active))) * 100.0, 1)
    avg_chg = sum(s.daily_change_pct for s in active) / float(len(active))

    if breadth >= 62.0 and avg_chg >= 0.8:
        return MarketRegimeDto(
            state="BULLISH_EXPANSION",
            title_fa="رژیم بازار: صعودی و هم‌راستا",
            summary_fa=f"حدود {breadth:.0f}٪ نمادهای فعال مثبت هستند؛ همچنان ورود پله‌ای و رعایت حد ضرر ATR الزامی است.",
            breadth_green_pct=breadth,
        )
    if breadth <= 35.0 or avg_chg <= -0.9:
        return MarketRegimeDto(
            state="BEARISH_DEFENSIVE",
            title_fa="رژیم بازار: منفی و تدافعی (هشدار)",
            summary_fa=f"تنها {breadth:.0f}٪ نمادها مثبت هستند؛ کل کارت‌ها با نشان احتیاط نمایش داده می‌شوند. پیش‌فرض: صبر.",
            breadth_green_pct=breadth,
        )
    return MarketRegimeDto(
        state="CAUTIOUS_SIDEWAYS",
        title_fa="رژیم بازار: خنثی متمایل به احتیاط",
        summary_fa=f"توازن بازار ({breadth:.0f}٪ مثبت) شکننده است؛ ورود فقط در نمادهای با هم‌گرایی بالا و حد ضرر مشخص.",
        breadth_green_pct=breadth,
    )


async def _select_horizon_candidates(
    tsetmc: TsetmcAdapter,
    snapshots: List[MarketSnapshot],
) -> Tuple[List[MarketSnapshot], List[MarketSnapshot], List[MarketSnapshot]]:
    """Filter ~800 symbols down to 6 candidates per horizon (18 total).

    Individual/legal (حقیقی/حقوقی) flow is enriched for every liquid candidate BEFORE
    selection and ranking, so the flow factors actually influence the funnel.
    """
    liquid = [
        s
        for s in snapshots
        if not s.is_halted
        and not s.is_sell_queue_locked
        and s.close_price_rial > 0
        and s.value_rial >= 2_000_000_000  # >= 200M Toman liquidity filter
    ]
    if not liquid:
        return [], [], []

    await asyncio.gather(*(tsetmc.enrich_client_type(s) for s in liquid))

    # Horizon 1: Intraday (OPEN, NOT buy-queue locked, momentum & value)
    intraday_pool = [s for s in liquid if not s.is_buy_queue_locked]
    intraday_pool.sort(key=lambda s: (s.daily_change_pct * 0.4 + s.buyer_power_ratio * 2.0 + s.value_rial / 1e11), reverse=True)
    c_intraday = intraday_pool[:6]

    # Horizon 2: Short-term (3-10 days — strong liquidity + positive trend bias)
    short_pool = [s for s in liquid if s.daily_change_pct >= -1.5]
    short_pool.sort(key=lambda s: (s.buyer_power_ratio * 1.8 + (s.real_money_flow_billion_toman * 0.15) + s.value_rial / 1.5e11), reverse=True)
    c_short = short_pool[:6]

    # Horizon 3: Medium-term (15-45 days — reasonable P/E, large-cap quality & liquidity)
    med_pool = sorted(
        liquid,
        key=lambda s: (
            (10.0 if (s.pe is not None and 0 < s.pe <= 8.5) else 0.0)
            + min(s.value_rial / 1e11, 20.0)
            + (2.5 if s.market_type == "BOURSE" else 0.0)
        ),
        reverse=True,
    )
    c_medium = med_pool[:6]
    return c_intraday, c_short, c_medium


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
        cache_key = "hot_picks:latest"
        if not force:
            cached = get_cached_analysis(cache_key)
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
        cache_key = "hot_picks:latest"

        # STAGE 1: MARKET_FILTER
        yield _sse_event(
            "stage",
            {
                "percent": 15,
                "step_id": "MARKET_FILTER",
                "status": "RUNNING",
                "message_fa": "در حال دریافت تابلو و فیلتر اولیه نمادهای نقدشونده...",
                "eta_seconds": 18,
            },
        )
        snapshots = await self._tsetmc.fetch_market_watch(force=True)
        regime = detect_market_regime(snapshots)
        c_intraday, c_short, c_medium = await _select_horizon_candidates(self._tsetmc, snapshots)
        unique_candidates = {s.ins_code: s for s in (c_intraday + c_short + c_medium)}
        yield _sse_event(
            "ai_thought",
            {
                "delta": (
                    f"از {len(snapshots)} نماد، {len(unique_candidates)} کاندیدای برتر برای ۳ افق انتخاب شد. "
                    f"{regime.title_fa}.\n"
                )
            },
        )

        # STAGE 2: CHARTS_TA
        yield _sse_event(
            "stage",
            {
                "percent": 40,
                "step_id": "CHARTS_TA",
                "status": "RUNNING",
                "message_fa": "در حال دریافت تاریخچه تعدیل‌شده و محاسبه RSI، MACD، ایچیموکو و ATR...",
                "eta_seconds": 14,
            },
        )
        macro = await self._commodities.get_macro_snapshot()
        tech_map = {}
        for ins_code, snap in unique_candidates.items():
            bars = await self._tsetmc.fetch_daily_history(ins_code, days=120)
            tech_map[ins_code] = analyze_technicals(bars, snap.close_price_rial, snap.volume_ratio)
        await asyncio.sleep(0.05)

        # STAGE 3: CODAL_SCAN (respects mandatory >= 2.6s rate limit)
        yield _sse_event(
            "stage",
            {
                "percent": 65,
                "step_id": "CODAL_SCAN",
                "status": "RUNNING",
                "message_fa": "در حال بررسی گزارش‌های کدال برای کاندیداهای منتخب (با وقفه ایمن ضدبلاک)...",
                "eta_seconds": 9,
            },
        )
        # Compute real sector-average P/E from live market watch for higher signal accuracy
        sector_pe_buckets: dict[str, list[float]] = {}
        for s in snapshots:
            if s.sector_name and s.pe is not None and 0.5 < s.pe < 60.0:
                sector_pe_buckets.setdefault(s.sector_name, []).append(s.pe)

        # Allocate fresh Codal calls evenly across all 3 horizons (top 2 each) while protecting IP
        codal_priority_codes = {
            s.ins_code for s in (c_intraday[:2] + c_short[:2] + c_medium[:2])
        }
        codal_map = {}
        fund_map = {}
        for ins_code, snap in unique_candidates.items():
            disclosures = (
                await self._codal.fetch_recent_disclosures(snap.ticker, limit=5)
                if ins_code in codal_priority_codes
                else []
            )
            codal_map[ins_code] = disclosures
            peers = sector_pe_buckets.get(snap.sector_name, [])
            # Fewer than 3 industry peers -> honest None (never a default 7.2)
            sector_pe = round(sum(peers) / float(len(peers)), 2) if len(peers) >= 3 else None
            fund_map[ins_code] = evaluate_fundamentals(snap.market_type, snap.pe, sector_pe, disclosures)

        # STAGE 4: WEB_NEWS
        yield _sse_event(
            "stage",
            {
                "percent": 80,
                "step_id": "WEB_NEWS",
                "status": "RUNNING",
                "message_fa": "در حال خوشه‌بندی اخبار و راستی‌آزمایی شایعات در برابر کدال...",
                "eta_seconds": 5,
            },
        )
        news_map = {}
        for ins_code, snap in unique_candidates.items():
            raw_news = await self._news.fetch_symbol_news(snap.ticker, snap.company_name)
            news_map[ins_code] = verify_and_cluster_news(raw_news, codal_map.get(ins_code, []))

        # Build ranked 4-card lists per horizon
        is_negative_regime = regime.state == "BEARISH_DEFENSIVE"
        intraday_cards = self._rank_horizon("INTRADAY", c_intraday, tech_map, fund_map, news_map, macro, is_negative_regime)
        short_cards = self._rank_horizon("SHORT", c_short, tech_map, fund_map, news_map, macro, is_negative_regime)
        medium_cards = self._rank_horizon("MEDIUM", c_medium, tech_map, fund_map, news_map, macro, is_negative_regime)

        # STAGE 5: AI_THINKING
        yield _sse_event(
            "stage",
            {
                "percent": 92,
                "step_id": "AI_THINKING",
                "status": "RUNNING",
                "message_fa": "در حال جمع‌بندی نهایی و تولید استدلال ضدضرر...",
                "eta_seconds": 2,
            },
        )
        top_names = ", ".join(c.ticker for c in (intraday_cards[:2] + short_cards[:2] + medium_cards[:2]))
        ai_prompt = (
            f"وضعیت بازار: {regime.title_fa} (درصد مثبت: {regime.breadth_green_pct}%). "
            f"نمادهای برتر انتخاب‌شده: {top_names}. "
            f"خلاصه منطق ضدضرر، ریسک اصلی و اهمیت رعایت کارمزد ۱.۲۵٪ و حد ضرر ATR را بگو."
        )
        async for chunk in self._llm.stream_hot_picks_reasoning(ai_prompt):
            yield _sse_event("ai_thought", {"delta": chunk})

        # STAGE 6: RISK_GUARD & Final Result
        final_dto = HotPicksFinalResultDto(
            percent=100,
            generated_at_utc=utc_now_iso(),
            market_regime=regime,
            horizons=HotPicksHorizonsDto(
                intraday_hours=intraday_cards,
                short_term_days=short_cards,
                medium_term_45d=medium_cards,
            ),
        )
        payload = final_dto.model_dump()
        set_cached_analysis(cache_key, payload, regime.state, ttl_seconds=1800)

        # Log top picks into honest 5/20/60-day evaluation ledger
        self._log_to_ledger("HOT_PICK_INTRADAY", intraday_cards)
        self._log_to_ledger("HOT_PICK_SHORT", short_cards)
        self._log_to_ledger("HOT_PICK_MEDIUM", medium_cards)

        yield _sse_event(
            "stage",
            {
                "percent": 100,
                "step_id": "RISK_GUARD",
                "status": "DONE",
                "message_fa": "اسکن زنده با موفقیت تکمیل شد.",
                "eta_seconds": 0,
            },
        )
        yield _sse_event("final_result", payload)

    def _rank_horizon(
        self,
        horizon_kind: str,
        candidates: List[MarketSnapshot],
        tech_map: dict,
        fund_map: dict,
        news_map: dict,
        macro,
        is_negative_regime: bool,
    ) -> List[HotPickCardDto]:
        settings = get_settings()
        scored: List[Tuple[int, HotPickCardDto]] = []

        for snap in candidates:
            price = max(snap.last_price_rial, snap.close_price_rial, 1)
            tech = tech_map[snap.ins_code]
            fund = fund_map[snap.ins_code]
            news = news_map[snap.ins_code]
            macro_score = macro.sector_score(snap.sector_name)
            flow_score = compute_orderbook_flow_score(snap)

            if horizon_kind == "INTRADAY":
                target = max(tech.resistance_rial, int(round(price * 1.042)))
                stop_loss = tech.intraday_stop_loss_rial
                action_label = "نوسان کنترل‌شده (پله‌ای)"
            elif horizon_kind == "SHORT":
                target = max(tech.resistance_rial, int(round(price * 1.095)))
                stop_loss = tech.atr_stop_loss_rial
                action_label = "خرید پله‌ای (۳ تا ۱۰ روز)"
            else:
                target = max(tech.resistance_rial, int(round(price * 1.20)))
                stop_loss = tech.atr_stop_loss_rial
                action_label = "خرید پله‌ای میان‌مدت"

            rr_ratio, rr_score = compute_risk_reward_score(price, target, stop_loss)
            score = calculate_confluence_score(
                tech.score, fund.score, news.score, macro_score, flow_score, rr_score
            )
            net_profit = net_expected_profit_pct(price, target, settings.round_trip_commission_rate)

            # Hard Guardrail #1: Never mark safe if < 75 or negative market regime
            is_strong = score >= settings.safe_confluence_threshold and not is_negative_regime
            badge = "STRONG_CONVERGENCE" if is_strong else "CAUTION_BEST_AVAILABLE"
            if not is_strong:
                action_label = "احتیاط — زیر حد نصاب ورود امن"

            evidence = build_evidence_bundle(snap, tech, fund, news)
            dto = HotPickCardDto(
                rank=1,
                ins_code=snap.ins_code,
                ticker=snap.ticker,
                company_name=snap.company_name,
                current_price_rial=price,
                data_date=snap.data_date,
                confluence_score=score,
                safety_badge=badge,
                entry_zone_rial=[int(round(price * 0.99)), int(round(price * 1.006))],
                target_rial=target,
                net_expected_profit_pct=net_profit,
                stop_loss_rial=stop_loss,
                risk_reward_ratio=rr_ratio,
                action_label_fa=action_label,
                short_reason_fa=tech.summary_fa.split("؛")[0],
                evidence=evidence,
            )
            scored.append((score, dto))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        final_cards: List[HotPickCardDto] = []
        for idx, (_, card) in enumerate(scored[:4], start=1):
            card.rank = idx
            final_cards.append(card)
        return final_cards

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
                    "action_code": card.safety_badge,
                    "confluence_score": card.confluence_score,
                    "price_at_rec_rial": card.current_price_rial,
                    "stop_loss_rial": card.stop_loss_rial,
                    "target_rial": card.target_rial,
                    "created_at": utc_now_iso(),
                }
            )
