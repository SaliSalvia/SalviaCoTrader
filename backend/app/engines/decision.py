"""Dual-role (Buyer + Holder) decision presentation built on the Phase 2 signal engine.

Phase 2 changes (steps 4.3-4.5):
  - Confluence formula (fixed weights, sum = 1.00):
        Score = 0.30*Tech + 0.25*Fund + 0.20*RiskReward + 0.15*Flow + 0.10*Macro
    `news.score` is removed completely — news and rumors are evidence and veto only.
  - Codal is removed from the fundamental score (it used to be counted twice).
  - Numeric example: Tech=80, Fund=70, RR=60, Flow=90, Macro=50
        => 0.30*80 + 0.25*70 + 0.20*60 + 0.15*90 + 0.10*50 = 72.0 -> 72.
  - Buyer actions come from the deterministic filters in `signal_engine.evaluate_signal`
    (`BUY_CANDIDATE`, `WAIT`, `NO_DATA`); holder actions are `HOLD` / `EXIT_ALERT`.
  - Holder trailing stop is a ratchet that only moves UP, based on the stored
    `high_water_mark_rial` (phase 1) + current ATR(14):
        trailing = max(previous_stop, high_water_mark - 2.0*ATR)
    Numeric example: previous_stop=900, hwm=1200, ATR=50 -> 1100; if price drops to
    1100 the high-water mark stays 1200 and the trailing stop stays 1100 (never 900).
  - The canonical `SignalContract` in the response is the buyer signal; for symbols in
    the portfolio its `action` is switched to HOLD/EXIT_ALERT and its stop field shows
    the active trailing stop.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from ..adapters.tsetmc import MarketSnapshot
from ..config import get_settings
from ..schemas import (
    BuyerCard,
    CodalEvidence,
    EvidenceBundle,
    HolderCard,
    Metrics3D,
    SignalContract,
    SymbolAnalysisResponse,
)
from ..utils import (
    break_even_price_rial,
    format_rial_fa,
    net_expected_profit_pct,
    net_pnl_pct,
    net_pnl_rial,
    safe_div,
    utc_now_iso,
)
from .fundamental import FundamentalReport
from .rumor_verifier import VerifiedNewsReport
from .signal_engine import (
    SignalEvaluation,
    calculate_confluence_score,
    compute_risk_reward_score,
    compute_rr_after_fees,
    compute_trailing_stop,
    suggest_position_size_pct,
)
from .technical import TechnicalReport

__all__ = [
    "calculate_confluence_score",
    "compute_orderbook_flow_score",
    "compute_risk_reward_score",
    "compute_rr_after_fees",
    "suggest_position_size_pct",
    "compute_trailing_stop",
    "build_evidence_bundle",
    "evaluate_dual_role_analysis",
]


def compute_orderbook_flow_score(snapshot: MarketSnapshot) -> int:
    """Orderbook-only flow helper kept for evidence display.

    NOTE: This function is NOT part of the confluence score in Phase 2. The `Flow`
    weight (0.15) is computed from real net money flow in `signal_engine.compute_flow_score`.
    """
    score = 55
    if snapshot.is_sell_queue_locked:
        return 15
    if snapshot.buyer_power_ratio is not None:
        if snapshot.buyer_power_ratio >= 2.0:
            score += 22
        elif snapshot.buyer_power_ratio >= 1.5:
            score += 14
        elif snapshot.buyer_power_ratio < 0.85:
            score -= 16
    if snapshot.real_money_flow_billion_toman is not None:
        if snapshot.real_money_flow_billion_toman >= 15:
            score += 16
        elif snapshot.real_money_flow_billion_toman >= 3:
            score += 9
        elif snapshot.real_money_flow_billion_toman <= -10:
            score -= 16
    if snapshot.is_buy_queue_locked:
        score -= 5
    return max(10, min(96, score))


def build_evidence_bundle(
    snapshot: MarketSnapshot,
    tech: TechnicalReport,
    fund: FundamentalReport,
    news: VerifiedNewsReport,
    stop_loss_rial: Optional[int] = None,
) -> EvidenceBundle:
    flow_bits = [
        (
            f"قدرت خریدار حقیقی {snapshot.buyer_power_ratio:.2f}"
            if snapshot.buyer_power_ratio is not None
            else "قدرت خریدار حقیقی: داده در دسترس نیست"
        ),
        (
            f"تراز پول حقیقی {snapshot.real_money_flow_billion_toman:+.1f} میلیارد تومان"
            if snapshot.real_money_flow_billion_toman is not None
            else "تراز پول حقیقی: داده در دسترس نیست"
        ),
    ]
    if not snapshot.queue_status_known:
        flow_bits.append("وضعیت صف خرید/فروش از منبع BrsApi قابل تشخیص نیست (محدودیت صریح)")
    elif snapshot.is_buy_queue_locked:
        flow_bits.append("قفل در صف خرید")
    elif snapshot.is_sell_queue_locked:
        flow_bits.append("هشدار: قفل در صف فروش")
    else:
        flow_bits.append("بدون قفل صف")

    stop_level = stop_loss_rial if stop_loss_rial and stop_loss_rial > 0 else tech.atr_stop_loss_rial
    invalidation = (
        f"در صورت شکست حد ضرر {format_rial_fa(stop_level)} ریال با حجم بالا "
        f"یا خروج سنگین پول حقیقی، سناریوی خرید باطل است."
    )
    if tech.is_downtrend or fund.is_codal_negative:
        invalidation = (
            f"هشدار ضدضرر: میانگین‌کم‌کردن در این وضعیت قفل است. تنها تثبیت بالای "
            f"{format_rial_fa(int(round(tech.ema_20)))} ریال همراه با بهبود وضعیت ریسک را کاهش می‌دهد."
        )

    return EvidenceBundle(
        technical_summary=tech.summary_fa,
        orderbook_flow_summary="؛ ".join(flow_bits) + ".",
        fundamental_codal=CodalEvidence(summary=fund.summary_fa, codal_url=fund.codal_url),
        news_and_rumors=news.items,
        invalidation_and_risk=invalidation,
    )


def evaluate_dual_role_analysis(
    snapshot: MarketSnapshot,
    tech: TechnicalReport,
    fund: FundamentalReport,
    news: VerifiedNewsReport,
    macro_score: int,
    owned_lots: List[Dict],
    signal_eval: SignalEvaluation,
) -> SymbolAnalysisResponse:
    """Build the dual-role cards and canonical signal contract from a SignalEvaluation."""
    settings = get_settings()
    price = int(signal_eval.price)
    buyer_signal = signal_eval.signal
    confluence = signal_eval.confluence_score
    codal_negative = signal_eval.codal_negative_fresh

    if buyer_signal.action == "NO_DATA":
        risk_level = "HIGH"
    elif (
        snapshot.is_halted
        or snapshot.is_sell_queue_locked
        or tech.is_downtrend
        or (confluence > 0 and confluence < 60)
    ):
        risk_level = "HIGH"
    elif buyer_signal.action == "BUY_CANDIDATE" and confluence >= 80 and not codal_negative:
        risk_level = "LOW"
    else:
        risk_level = "MEDIUM"

    evidence = build_evidence_bundle(snapshot, tech, fund, news, buyer_signal.stop_loss_rial)

    # ---------------- Buyer Role (deterministic-filter outcome) ----------------
    blockers_text = "؛ ".join(b.message_fa for b in buyer_signal.blockers)
    if buyer_signal.action == "BUY_CANDIDATE":
        buyer_rationale = "کاندیدای خرید: هر ۷ فیلتر قطعی عبور کرد. " + "؛ ".join(buyer_signal.reasons[:2])
        guardrail_note: Optional[str] = None
    elif buyer_signal.action == "NO_DATA":
        buyer_rationale = "داده کافی یا تازه برای ساخت سیگنال وجود ندارد؛ هیچ عدد قیمتی حدس زده نمی‌شود."
        guardrail_note = blockers_text or None
    else:
        buyer_rationale = (
            "دست نگه دار (صبر): شرایط ورود امن فراهم نیست؛ "
            "لیست خرید به‌زور پر نمی‌شود."
        )
        guardrail_note = blockers_text or None

    target_rial = int(buyer_signal.target_rial or 0)
    stop_rial = int(buyer_signal.stop_loss_rial or 0)
    rr_after = float(buyer_signal.rr_after_fees or 0.0)
    net_upside = (
        net_expected_profit_pct(price, target_rial, settings.round_trip_commission_rate)
        if target_rial > price
        else 0.0
    )
    entry_zone = list(buyer_signal.entry_zone_rial) if len(buyer_signal.entry_zone_rial) == 2 else [0, 0]

    buyer_card = BuyerCard(
        action_code=buyer_signal.action,
        entry_zone_rial=entry_zone,
        step1_pct=60 if buyer_signal.action == "BUY_CANDIDATE" else 40,
        step2_pct=40 if buyer_signal.action == "BUY_CANDIDATE" else 60,
        stop_loss_rial=stop_rial,
        target_rial=target_rial,
        net_expected_profit_pct=net_upside,
        risk_reward_ratio=rr_after,
        suggested_position_pct=float(buyer_signal.position_pct),
        rationale_fa=buyer_rationale,
        guardrail_note_fa=guardrail_note,
        evidence=evidence,
    )

    # ---------------- Holder Role (per-lot hard guardrails + ratchet trailing) ----------------
    total_qty = sum(int(lot["quantity"]) for lot in owned_lots)
    is_owned = total_qty > 0
    avg_buy = (
        int(round(sum(int(l["quantity"]) * int(l["buy_price_rial"]) for l in owned_lots) / total_qty))
        if is_owned
        else price
    )
    b_even = break_even_price_rial(avg_buy, settings.round_trip_commission_rate)
    pnl_r = (
        net_pnl_rial(
            total_qty, avg_buy, price, settings.buy_commission_rate, settings.sell_commission_and_tax_rate
        )
        if is_owned
        else 0
    )
    pnl_p = (
        round(
            net_pnl_pct(
                avg_buy, price, settings.buy_commission_rate, settings.sell_commission_and_tax_rate
            ),
            2,
        )
        if is_owned
        else 0.0
    )

    stored_stops = [
        int(lot["stop_loss_rial"]) for lot in owned_lots if lot.get("stop_loss_rial") is not None
    ]
    stored_hwms = [
        int(lot["high_water_mark_rial"])
        for lot in owned_lots
        if lot.get("high_water_mark_rial") is not None
    ]
    previous_stop = max(stored_stops) if stored_stops else (None if is_owned else tech.atr_stop_loss_rial)
    high_water = max(stored_hwms + [price]) if stored_hwms else (price if is_owned else None)
    trailing_stop = compute_trailing_stop(
        previous_stop_rial=previous_stop,
        high_water_mark_rial=high_water,
        current_price_rial=price,
        atr_14=float(tech.atr_14),
        atr_multiple=float(settings.trailing_atr_multiple),
    )

    avg_down_locked = pnl_p < -1.0 and (tech.is_downtrend or codal_negative)
    avg_down_warning = (
        "⛔ قفل ضدضرر فعال: به دلیل روند نزولی یا گزارش ضعیف کدال، میانگین‌کم‌کردن در ضرر قفل شده است. "
        "فقط در پولبک به فکر سبک‌سازی یا خروج منضبط باشید."
        if avg_down_locked
        else None
    )

    hit_stored_stop = any(int(stop) >= price for stop in stored_stops)
    should_exit = (
        hit_stored_stop
        or price <= trailing_stop
        or avg_down_locked
        or (tech.is_downtrend and codal_negative)
        or snapshot.is_sell_queue_locked
    )
    holder_action = "EXIT_ALERT" if should_exit else "HOLD"
    holder_rationale_map = {
        "HOLD": "با رعایت حد ضرر متحرک (ratchet فقط رو به بالا) و بدون میانگین‌کم‌کردن در ضرر، نگهداری کنید.",
        "EXIT_ALERT": "قیمت به حد ضرر رسیده یا ساختار تکنیکال/بنیادی تضعیف شده؛ خروج منضبط اولویت دارد.",
    }

    holder_card = HolderCard(
        is_owned=is_owned,
        quantity=total_qty,
        avg_buy_price_rial=avg_buy,
        break_even_price_rial=b_even,
        net_pnl_rial=pnl_r,
        net_pnl_pct=pnl_p,
        action_code=holder_action,
        trailing_stop_rial=trailing_stop,
        averaging_down_locked=avg_down_locked,
        averaging_down_warning_fa=avg_down_warning,
        rationale_fa=holder_rationale_map[holder_action],
        evidence=evidence,
    )

    # Canonical signal: buyer-side by default; for owned symbols it reflects the
    # holder role (HOLD / EXIT_ALERT) with the active trailing stop.
    final_signal: SignalContract = buyer_signal
    if is_owned:
        holder_reasons = [holder_rationale_map[holder_action]] + [
            r for r in buyer_signal.reasons if r != holder_rationale_map[holder_action]
        ][:2]
        final_signal = buyer_signal.model_copy(
            update={
                "action": holder_action,
                "stop_loss_rial": trailing_stop,
                "position_pct": 0.0,
                "reasons": holder_reasons[:3],
            }
        )

    codal_source = "codal" if signal_eval.codal_verified else "codal_unverified"
    data_sources = [snapshot.source_used, codal_source, "rss_cluster"]
    if not snapshot.queue_status_known:
        data_sources.append("queue_status_unknown:brsapi_limitation")

    return SymbolAnalysisResponse(
        ins_code=snapshot.ins_code,
        ticker=snapshot.ticker,
        company_name=snapshot.company_name,
        market_type=(
            snapshot.market_type if snapshot.market_type in ("BOURSE", "FARABOURSE", "ETF", "FUND") else "BOURSE"
        ),
        current_price_rial=price,
        last_price_rial=snapshot.last_price_rial,
        close_price_rial=snapshot.close_price_rial,
        data_date=snapshot.data_date,
        daily_change_pct=snapshot.daily_change_pct,
        metrics_3d=Metrics3D(
            data_quality_pct=tech.data_quality_pct,
            confluence_score=confluence,
            risk_level=risk_level,
            risk_per_trade_pct=settings.max_risk_per_trade_pct,
        ),
        buyer_card=buyer_card,
        holder_card=holder_card,
        signal=final_signal,
        score_breakdown={
            "technical_30": signal_eval.tech_score,
            "fundamental_25": signal_eval.fund_score,
            "risk_reward_20": signal_eval.rr_score,
            "flow_15": signal_eval.flow_score,
            "macro_10": signal_eval.macro_score,
        },
        technical_indicators={
            "rsi_14": tech.rsi_14,
            "rsi_bullish_divergence": tech.rsi_bullish_divergence,
            "ema_9": tech.ema_9,
            "ema_20": tech.ema_20,
            "ema_50": tech.ema_50,
            "macd_hist": tech.macd_hist,
            "ichimoku_kijun": tech.ichimoku_kijun,
            "atr_14": tech.atr_14,
            "volume_ratio_20d": tech.volume_ratio_20d,
            "support_rial": tech.support_rial,
            "resistance_rial": tech.resistance_rial,
            "atr_stop_loss_rial": tech.atr_stop_loss_rial,
            "high_20d": tech.high_20d,
            "breakout_20d": tech.breakout_20d,
            "is_squeeze": tech.is_squeeze,
            "return_20d_pct": tech.return_20d_pct,
        },
        generated_at_utc=utc_now_iso(),
        data_sources=data_sources,
    )
