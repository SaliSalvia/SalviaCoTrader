"""Confluence scoring, 5 Hard Guardrails, and Dual-Role Buyer/Holder decision engine.

Exact formula (System Design Document v2.1 Section 7.2):
  Score = 0.25*Tech + 0.25*Fund + 0.15*News + 0.10*Macro + 0.10*Flow + 0.15*RiskReward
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
from .technical import TechnicalReport


def compute_orderbook_flow_score(snapshot: MarketSnapshot) -> int:
    score = 55
    if snapshot.is_sell_queue_locked:
        return 15
    # Missing client-type data stays neutral — no fabricated 1.0 buyer power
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
        score -= 5  # Locked buy queue reduces execution probability
    return max(10, min(96, score))


def compute_risk_reward_score(entry: int, target: int, stop_loss: int) -> tuple[float, int]:
    risk = max(entry - stop_loss, 1)
    reward = max(target - entry, 0)
    rr = round(safe_div(float(reward), float(risk), 0.0), 2)
    if rr >= 3.0:
        return rr, 94
    if rr >= 2.2:
        return rr, 84
    if rr >= 1.6:
        return rr, 72
    if rr >= 1.2:
        return rr, 56
    return rr, 34


def calculate_confluence_score(
    tech_score: int,
    fund_score: int,
    news_score: int,
    macro_score: int,
    flow_score: int,
    rr_score: int,
) -> int:
    weighted = (
        0.25 * tech_score
        + 0.25 * fund_score
        + 0.15 * news_score
        + 0.10 * macro_score
        + 0.10 * flow_score
        + 0.15 * rr_score
    )
    return max(0, min(100, int(round(weighted))))


def suggest_position_size_pct(entry: int, stop_loss: int, max_risk_pct: float = 1.0) -> float:
    """Volatility-based position sizing so a single stop-loss costs at most `max_risk_pct` of capital."""
    if entry <= 0 or stop_loss >= entry:
        return 0.0
    stop_dist_pct = ((entry - stop_loss) / float(entry)) * 100.0
    if stop_dist_pct <= 0.5:
        return 10.0
    raw = (max_risk_pct / stop_dist_pct) * 100.0
    return round(min(25.0, max(3.0, raw)), 1)


def build_evidence_bundle(
    snapshot: MarketSnapshot,
    tech: TechnicalReport,
    fund: FundamentalReport,
    news: VerifiedNewsReport,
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
        flow_bits.append("وضعیت صف خرید/فروش از این منبع قابل تشخیص نیست")
    elif snapshot.is_buy_queue_locked:
        flow_bits.append("قفل در صف خرید")
    elif snapshot.is_sell_queue_locked:
        flow_bits.append("هشدار: قفل در صف فروش")
    else:
        flow_bits.append("بدون قفل صف")

    invalidation = (
        f"در صورت شکست حد ضرر {format_rial_fa(tech.atr_stop_loss_rial)} ریال با حجم بالا "
        f"یا خروج سنگین پول حقیقی، سناریوی خرید باطل است."
    )
    if tech.is_downtrend or fund.is_codal_negative:
        invalidation = (
            f"هشدار ضدضرر: میانگین‌کم‌کردن در این وضعیت قفل است. تنها تثبیت بالای "
            f"{format_rial_fa(int(round(tech.ema_20)))} ریال همراه با بهبود گزارش کدال ریسک را کاهش می‌دهد."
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
) -> SymbolAnalysisResponse:
    settings = get_settings()
    # Live entry/alert price is the last trade; daily technical levels use closing bars.
    price = snapshot.last_price_rial if snapshot.last_price_rial > 0 else max(snapshot.close_price_rial, 1)
    volume_ratio = snapshot.volume_ratio if snapshot.volume_ratio is not None else tech.volume_ratio_20d
    flow_score = compute_orderbook_flow_score(snapshot)
    rr_ratio, rr_score = compute_risk_reward_score(price, tech.resistance_rial, tech.atr_stop_loss_rial)
    confluence = calculate_confluence_score(
        tech.score, fund.score, news.score, macro_score, flow_score, rr_score
    )

    risk_level = (
        "HIGH"
        if (snapshot.is_halted or snapshot.is_sell_queue_locked or tech.is_downtrend or confluence < 60)
        else ("LOW" if (confluence >= 80 and not fund.is_codal_negative) else "MEDIUM")
    )
    evidence = build_evidence_bundle(snapshot, tech, fund, news)

    # ---------------- Buyer Role with 5 Hard Guardrails ----------------
    gross_upside_pct = safe_div((tech.resistance_rial - price) * 100.0, float(price), 0.0)
    net_upside = net_expected_profit_pct(price, tech.resistance_rial, settings.round_trip_commission_rate)
    guardrail_note: Optional[str] = None

    if snapshot.is_halted or snapshot.is_sell_queue_locked:
        buyer_action = "AVOID"
        guardrail_note = "قانون ایمنی نقدشوندگی: نماد متوقف یا قفل در صف فروش است؛ ورود ممنوع."
    elif tech.is_downtrend and fund.is_codal_negative:
        buyer_action = "AVOID"
        guardrail_note = "قانون ضدضرر: روند نزولی همزمان با گزارش منفی کدال؛ ورود مسدود شد."
    elif gross_upside_pct < settings.min_safe_gross_upside_pct:
        buyer_action = "WAIT"
        guardrail_note = (
            f"قانون کارمزد و سربه‌سر: فاصله تا مقاومت ({gross_upside_pct:.1f}٪) کمتر از ۲.۸٪ است؛ "
            "پس از کسر ۱.۲۵٪ کارمزد سود امن باقی نمی‌ماند."
        )
    elif news.has_unverified_only and confluence < 82:
        buyer_action = "WAIT"
        guardrail_note = "قانون اعتبارسنجی خبر: شایعه تاییدنشده به‌تنهایی مجوز خرید نمی‌دهد."
    elif confluence >= 84 and volume_ratio >= 1.7 and not snapshot.is_buy_queue_locked and rr_ratio >= 1.8:
        buyer_action = "BUY_NOW"
    elif confluence >= settings.safe_confluence_threshold and rr_ratio >= 1.5:
        buyer_action = "SCALE_IN"
    elif confluence >= 68:
        buyer_action = "BUY_PULLBACK"
    else:
        buyer_action = "WAIT"
        guardrail_note = "امتیاز هم‌گرایی زیر حد نصاب امن ۷۵ است؛ پیش‌فرض سیستم «صبر» است."

    pos_size = 0.0 if buyer_action in ("WAIT", "AVOID") else suggest_position_size_pct(
        price, tech.atr_stop_loss_rial, settings.max_risk_per_trade_pct
    )
    entry_low = int(round(price * 0.985))
    entry_high = int(round(price * 1.007))

    buyer_rationale_map = {
        "BUY_NOW": "هم‌گرایی قوی تکنیکال، بنیادی کدال و جریان پول حقیقی با نسبت ریسک/ریوارد مناسب.",
        "SCALE_IN": "شرایط ورود تایید شده؛ خرید در دو پله ریسک نوسانات روزانه را کاهش می‌دهد.",
        "BUY_PULLBACK": "سهم ارزنده است اما در نقطه فعلی بهتر است روی اصلاح قیمتی کمین کنید.",
        "WAIT": "در قیمت فعلی حاشیه امن پس از کارمزد ۱.۲۵٪ کافی نیست؛ صبر تا تایید شواهد توصیه می‌شود.",
        "AVOID": "ریسک افت یا عدم نقدشوندگی بالاست؛ حفظ اصل سرمایه اولویت مطلق دارد.",
    }

    buyer_card = BuyerCard(
        action_code=buyer_action,
        entry_zone_rial=[entry_low, entry_high],
        step1_pct=60 if buyer_action == "BUY_NOW" else 40,
        step2_pct=40 if buyer_action == "BUY_NOW" else 60,
        stop_loss_rial=tech.atr_stop_loss_rial,
        target_rial=tech.resistance_rial,
        net_expected_profit_pct=net_upside,
        risk_reward_ratio=rr_ratio,
        suggested_position_pct=pos_size,
        rationale_fa=buyer_rationale_map[buyer_action],
        guardrail_note_fa=guardrail_note,
        evidence=evidence,
    )

    # ---------------- Holder Role (with Hard Averaging-Down Lock) ----------------
    total_qty = sum(int(lot["quantity"]) for lot in owned_lots)
    is_owned = total_qty > 0
    avg_buy = (
        int(round(sum(int(l["quantity"]) * int(l["buy_price_rial"]) for l in owned_lots) / total_qty))
        if is_owned
        else price
    )
    b_even = break_even_price_rial(avg_buy, settings.round_trip_commission_rate)
    pnl_r = net_pnl_rial(total_qty, avg_buy, price, settings.buy_commission_rate, settings.sell_commission_and_tax_rate) if is_owned else 0
    pnl_p = round(net_pnl_pct(avg_buy, price, settings.buy_commission_rate, settings.sell_commission_and_tax_rate), 2) if is_owned else 0.0

    # Hard Guardrail #3
    avg_down_locked = pnl_p < -1.0 and (tech.is_downtrend or fund.is_codal_negative)
    avg_down_warning = (
        "⛔ قفل ضدضرر فعال: به دلیل روند نزولی یا گزارش ضعیف کدال، میانگین‌کم‌کردن در ضرر قفل شده است. "
        "فقط در پولبک به فکر سبک‌سازی یا خروج منضبط باشید."
        if avg_down_locked
        else None
    )

    if price <= tech.atr_stop_loss_rial or (tech.is_downtrend and fund.is_codal_negative) or avg_down_locked:
        holder_action = "EXIT_FAST"
    elif pnl_p >= 10.0 and gross_upside_pct < 4.5:
        holder_action = "PARTIAL_SELL"
    elif confluence >= 82 and not tech.is_downtrend and pnl_p >= 2.0:
        holder_action = "HOLD_MEDIUM"
    elif confluence >= settings.safe_confluence_threshold and not tech.is_downtrend:
        holder_action = "HOLD_SHORT"
    else:
        holder_action = "PARTIAL_SELL"

    trailing_stop = max(tech.atr_stop_loss_rial, b_even if pnl_p > 6.0 else tech.atr_stop_loss_rial)
    holder_rationale_map = {
        "HOLD_MEDIUM": "روند صعودی و بنیادی کدال حامی سهم است؛ با رعایت حد ضرر متحرک نگهداری کنید.",
        "HOLD_SHORT": "جریان پول مثبت است؛ تا زمانی که حمایت حفظ شود نگهداری بلامانع است.",
        "SCALE_IN_SAFE": "موقعیت در سود و روند تاییدشده است؛ افزودن پله‌ای مجاز است.",
        "PARTIAL_SELL": "قیمت نزدیک مقاومت است؛ سیو سود پله‌ای (۳۰ تا ۵۰٪) توصیه می‌شود.",
        "EXIT_FAST": "ساختار تکنیکال یا بنیادی تضعیف شده؛ برای جلوگیری از ضرر بیشتر خروج سریع اولویت دارد.",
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

    return SymbolAnalysisResponse(
        ins_code=snapshot.ins_code,
        ticker=snapshot.ticker,
        company_name=snapshot.company_name,
        market_type=snapshot.market_type if snapshot.market_type in ("BOURSE", "FARABOURSE", "ETF", "FUND") else "BOURSE",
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
        score_breakdown={
            "technical_25": tech.score,
            "fundamental_codal_25": fund.score,
            "verified_news_15": news.score,
            "macro_commodity_10": macro_score,
            "orderbook_flow_10": flow_score,
            "risk_reward_15": rr_score,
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
        },
        generated_at_utc=utc_now_iso(),
        data_sources=[snapshot.source_used, "codal", "rss_cluster"],
    )
