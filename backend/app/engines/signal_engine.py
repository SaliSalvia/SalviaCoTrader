"""Phase 2 deterministic signal engine: real levels, hard filters and transparent weights.

This module is the single place where a signal is produced. Both the single-symbol
analysis endpoint and the Hot Picks engine call `evaluate_signal`, so every signal
follows the same rules and returns the same `SignalContract`.

=====================================================================================
1) Confluence score (fixed weights — change only with explicit owner approval)
=====================================================================================

    Score = 0.30*Tech + 0.25*Fund + 0.20*RiskReward + 0.15*Flow + 0.10*Macro

    Sum = 1.00. News/rumor has NO weight (veto/evidence only, cannot be backtested).

    Numeric example:
      Tech=80, Fund=70, RiskReward=60, Flow=90, Macro=50
      => 0.30*80 + 0.25*70 + 0.20*60 + 0.15*90 + 0.10*50
       = 24.0 + 17.5 + 12.0 + 13.5 + 5.0 = 72.0 -> 72

`Tech` is built ONLY from backtestable price/volume factors with fixed weights:

    Tech = 0.30*Trend + 0.25*Momentum + 0.15*RelativeStrength + 0.15*Volume
           + 0.15*SqueezeBreakout

    Numeric example:
      Trend=100 (close>EMA20 and EMA20>EMA50)
      Momentum=75 (20-day return and Wilder RSI buckets)
      RelativeStrength=70 (20-day return minus TEDPIX 20-day return = +2pp)
      Volume=80 (today / 20-day average = 1.6)
      SqueezeBreakout=85 (20-day high breakout)
      => 0.30*100 + 0.25*75 + 0.15*70 + 0.15*80 + 0.15*85
       = 30.0 + 18.75 + 10.5 + 12.0 + 12.75 = 84.0 -> 84

Component rules (all deterministic):
  - Trend: 100 if close>EMA20 and EMA20>EMA50; 55 if close>EMA20 only; 40 if
    EMA20>EMA50 only; else 15.
  - Momentum = average of return bucket and RSI bucket:
      20-day return bucket: >10% -> 90, >3% -> 75, >0% -> 60, >-3% -> 45, else 25.
      RSI(14) Wilder bucket: 50..65 -> 90, 45..70 -> 75, 35..45 or 70..75 -> 55,
      >75 or <30 -> 30, else 50.
  - Relative strength (symbol 20-day return - index 20-day return): >+5pp -> 90,
    >0 -> 70, >-5 -> 45, else 25; when index data is unavailable -> neutral 50.
  - Volume ratio (today / 20-day average): >=2 -> 90, >=1.5 -> 80, >=1.0 -> 65,
    >=0.7 -> 50, else 35; unknown -> neutral 50.
  - Squeeze/breakout: squeeze+20-day breakout -> 100, 20-day breakout -> 85,
    squeeze only -> 60, else 40.

`Fund` is valuation only (P/E vs real sector peers, ETF/FUND). Codal is NOT scored
(phase 2 removes the double count): Codal is a deterministic veto + evidence only.

`RiskReward` maps net R/R after the round-trip fee (1.25%):
    >=3.0 -> 95, >=2.5 -> 85, >=2.0 -> 75, >=1.5 -> 60, >0 -> 35, else 30.

`Flow` uses the real (حقیقی) net money flow: today's net plus the 3-5 day stored trend
(0.6/0.4 when both exist, otherwise whichever exists; neutral 55 when neither exists).
Fields: >=15B toman -> 90, >=3B -> 75, >=0 -> 60, >=-10B -> 40, else 20.

`Macro` is the commodity/FX sector score from CommoditiesAdapter (0..100).

=====================================================================================
2) Real levels (step 4.4) — no artificial fixed-percentage targets, no hourly horizon
=====================================================================================

  - Swing pivot definition (fractal 2-2, implemented in `technical.find_swing_pivots`):
    a bar is a swing high when its high is strictly greater than the 2 left highs and
    >= the 2 right highs; a swing low is strictly lower than the 2 left lows and <= the
    2 right lows. Example: highs [10, 11, 15, 12, 10, 13, 17, 14, 11] -> pivots at
    indexes 2 (15) and 6 (17).
  - Target = nearest swing-high pivot strictly above the current price. If none exists
    the signal is rejected with blocker `no_real_target` (no fixed-percentage fallback).
  - Stop-loss = nearest swing-low pivot below the price minus 0.5*ATR(14).
    If none exists -> `no_real_stop`. If (price - stop)/price > MAX_STOP_DIST_PCT
    (default 8%, env) -> `stop_too_far`.
  - Only two horizons exist: SHORT (3-10 trading days) and MEDIUM (15-45 trading days).
  - R/R after fees (exact, conservative — the 1.25% round-trip fee is charged on both
    legs, expressed as a fraction of entry):
        net_reward = target - entry - entry*fee
        net_risk   = entry - stop + entry*fee
        rr_after_fees = net_reward / net_risk
    Numeric example: entry=1000, target=1080, stop=950, fee=0.0125
        net_reward = 1080-1000-12.5 = 67.5 ; net_risk = 50+12.5 = 62.5
        rr_after_fees = 67.5 / 62.5 = 1.08  (fails the >= 1.5 filter)
    A passing example: entry=1000, target=1120, stop=960, fee=0.0125
        net_reward = 107.5 ; net_risk = 52.5 ; rr_after_fees = 2.05 (passes).

=====================================================================================
3) Deterministic filter order (step 4.2) — any failure blocks BUY_CANDIDATE
=====================================================================================

  1. Fresh data: last trading day is today or the previous configured working day and
     at least 120 adjusted daily candles exist; otherwise action = NO_DATA.
  2. Tradability: not halted, not sell-queue locked, not buy-queue locked
     (`buy_queue_locked`), and queue state must be known (BrsApi -> `queue_status_unknown`).
  3. Liquidity: median traded value (close*volume) of the last 20 candles >= MIN_VALUE_RIAL
     (default 5,000,000,000 rial, env).
  4. Market regime is not defensive (two-condition regime in hot_picks.detect_market_regime).
  5. Codal veto: fresh negative notice/denial (within 5 trading days) -> `codal_negative`;
     Codal could not be read -> `codal_unverified` and the confluence score is reported
     as 0 (no positive score without verified Codal).
  6. R/R after fees >= 1.5 with real pivot target and real swing stop.
  7. Daily allowed range: entry/stop/target must respect the real pMin/pMax from the API
     (no fixed +/-5% assumption); entry zone is clamped to [pMin, pMax] and target/stop
     must fit inside horizon_days * (pMax - pMin).

News/rumor veto: if only unverified rumors exist (`has_unverified_only`) the signal is
WAIT with blocker `unverified_rumor_only` — rumors never authorize a buy.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..adapters.codal import CodalDisclosure, CodalFetchResult
from ..adapters.tsetmc import CandleBar, MarketSnapshot
from ..config import Settings, get_settings
from ..schemas import Blocker, ENGINE_VERSION, SignalContract, SignalHorizon
from ..utils import (
    format_rial_fa,
    jalali_date_int_for,
    jalali_int_plus_days,
    parse_date_to_jalali_int,
    previous_working_day_jalali,
    tehran_now,
)
from .fundamental import FundamentalReport, evaluate_fundamentals
from .rumor_verifier import VerifiedNewsReport
from .technical import (
    TechnicalReport,
    analyze_technicals,
    ema_series,
    nearest_swing_high_above,
    nearest_swing_low_below,
)

MIN_RR_AFTER_FEES = 1.5
MAX_CARDS_PER_HORIZON = 4
HORIZON_MAX_DAYS = {"SHORT": 10, "MEDIUM": 45}
TREND_WEIGHT = 0.30
MOMENTUM_WEIGHT = 0.25
RELATIVE_STRENGTH_WEIGHT = 0.15
VOLUME_WEIGHT = 0.15
BREAKOUT_WEIGHT = 0.15
CONFLUENCE_WEIGHTS = {
    "tech": 0.30,
    "fund": 0.25,
    "risk_reward": 0.20,
    "flow": 0.15,
    "macro": 0.10,
}

BLOCKER_MESSAGES_FA: Dict[str, str] = {
    "stale_data": "آخرین روز معاملاتی از امروز یا آخرین روز کاری عقب‌تر است (داده کهنه).",
    "insufficient_history": "تعداد کندل تعدیل‌شده کمتر از ۱۲۰ است؛ سیگنال ساخته نمی‌شود.",
    "symbol_halted": "نماد متوقف است.",
    "sell_queue_locked": "صف فروش قفل است؛ امکان فروش وجود ندارد.",
    "buy_queue_locked": "صف خرید قفل است؛ احتمال اجرای خرید تقریباً صفر است.",
    "queue_status_unknown": "وضعیت صف خرید/فروش از منبع فعلی (BrsApi) قابل تشخیص نیست؛ محتاطانه سیگنال خرید داده نمی‌شود.",
    "low_liquidity": "میانهٔ ارزش معاملات ۲۰ روز اخیر کمتر از حد مجاز است.",
    "defensive_regime": "رژیم بازار تدافعی است؛ پیش‌فرض سیستم صبر است.",
    "codal_unverified": "اطلاعیه‌های کدال خوانده نشد (خطا یا پایان مهلت)؛ هیچ امتیاز مثبتی داده نمی‌شود.",
    "codal_negative": "اطلاعیهٔ منفی یا تکذیب تازه (حداکثر ۵ روز معاملاتی اخیر) در کدال ثبت شده است.",
    "no_real_target": "پیوت سویینگ بالایی برای هدف واقعی وجود ندارد.",
    "no_real_stop": "پیوت سویینگ پایینی برای حد ضرر واقعی وجود ندارد.",
    "stop_too_far": "فاصلهٔ حد ضرر تا قیمت از سقف مجاز بیشتر است.",
    "rr_below_min": "نسبت ریسک به ریوارد پس از کارمزد کمتر از ۱٫۵ است.",
    "daily_range_unknown": "دامنهٔ مجاز روزانه (pMin/pMax) از منبع فعلی در دسترس نیست.",
    "price_outside_daily_range": "قیمت آخرین معامله خارج از دامنهٔ مجاز روزانه (pMin/pMax) است.",
    "target_beyond_horizon": "هدف فراتر از دامنهٔ حرکتی مجاز افق زمانی است.",
    "stop_beyond_horizon": "حد ضرر فراتر از دامنهٔ حرکتی مجاز افق زمانی است.",
    "unverified_rumor_only": "فقط شایعه/خبر تاییدنشده موجود است؛ مجوز خرید نمی‌دهد.",
}


def blocker(code: str) -> Blocker:
    return Blocker(code=code, message_fa=BLOCKER_MESSAGES_FA.get(code, code))


# ---------------------------------------------------------------------------
# Pure math helpers (also imported by decision.py)
# ---------------------------------------------------------------------------


def calculate_confluence_score(
    tech_score: int,
    fund_score: int,
    rr_score: int,
    flow_score: int,
    macro_score: int,
) -> int:
    """Score = 0.30*Tech + 0.25*Fund + 0.20*RR + 0.15*Flow + 0.10*Macro (sum = 1.00)."""
    weighted = (
        CONFLUENCE_WEIGHTS["tech"] * tech_score
        + CONFLUENCE_WEIGHTS["fund"] * fund_score
        + CONFLUENCE_WEIGHTS["risk_reward"] * rr_score
        + CONFLUENCE_WEIGHTS["flow"] * flow_score
        + CONFLUENCE_WEIGHTS["macro"] * macro_score
    )
    return max(0, min(100, int(round(weighted))))


def compute_rr_after_fees_raw(
    entry_rial: float,
    target_rial: float,
    stop_loss_rial: float,
    round_trip_rate: float = 0.0125,
) -> float:
    """Exact net R/R with the round-trip fee charged on both legs (see module docstring)."""
    if entry_rial <= 0:
        return 0.0
    fee = float(entry_rial) * float(round_trip_rate)
    net_reward = float(target_rial) - float(entry_rial) - fee
    net_risk = float(entry_rial) - float(stop_loss_rial) + fee
    if net_reward <= 0 or net_risk <= 0:
        return 0.0
    return net_reward / net_risk


def compute_rr_after_fees(
    entry_rial: int,
    target_rial: int,
    stop_loss_rial: int,
    round_trip_rate: float = 0.0125,
) -> float:
    """Net R/R rounded to 2 decimals. Example: 1000 -> 1080 (stop 950) gives 1.08."""
    return round(
        compute_rr_after_fees_raw(entry_rial, target_rial, stop_loss_rial, round_trip_rate),
        2,
    )


def compute_risk_reward_score(rr_after_fees: Optional[float]) -> int:
    rr = float(rr_after_fees or 0.0)
    if rr >= 3.0:
        return 95
    if rr >= 2.5:
        return 85
    if rr >= 2.0:
        return 75
    if rr >= 1.5:
        return 60
    if rr > 0:
        return 35
    return 30


def suggest_position_size_pct(entry: int, stop_loss: int, max_risk_pct: float = 1.0) -> float:
    """Volatility-based position sizing so a single stop-loss costs at most `max_risk_pct`."""
    if entry <= 0 or stop_loss >= entry:
        return 0.0
    stop_dist_pct = ((entry - stop_loss) / float(entry)) * 100.0
    if stop_dist_pct <= 0.5:
        return 10.0
    raw = (max_risk_pct / stop_dist_pct) * 100.0
    return round(min(25.0, max(3.0, raw)), 1)


def compute_trailing_stop(
    previous_stop_rial: Optional[int],
    high_water_mark_rial: Optional[int],
    current_price_rial: int,
    atr_14: float,
    atr_multiple: float = 2.0,
) -> int:
    """Holder trailing stop: ratchet UP only, based on high-water mark + current ATR.

        hwm = max(stored high_water_mark, current_price)
        candidate = hwm - atr_multiple * ATR(14)
        trailing = max(previous_stop, candidate)

    Because high_water_mark and previous_stop never decrease, the result can never fall.
    Numeric example: previous_stop=900, hwm=1200, current_price=1200, ATR=50
        candidate = 1200 - 2*50 = 1100 -> trailing = max(900, 1100) = 1100.
    Then price falls to 1100 (hwm stays 1200): candidate is still 1100 -> trailing
    stays 1100 (never drops back to 900).
    """
    hwm = max(int(high_water_mark_rial or 0), int(current_price_rial or 0))
    prev = int(previous_stop_rial or 0)
    if hwm <= 0:
        return max(1, prev)
    candidate = int(round(hwm - float(atr_multiple) * max(float(atr_14 or 0.0), 0.0)))
    return max(1, prev, candidate)


# ---------------------------------------------------------------------------
# Codal veto helpers
# ---------------------------------------------------------------------------


def codal_freshness_cutoff(
    recent_trading_dates: Sequence[int],
    today_jalali: Optional[int],
) -> Optional[int]:
    """Return the Jalali date of the 5th most recent trading day (inclusive cutoff)."""
    dates = sorted({int(d) for d in recent_trading_dates if d and int(d) > 0}, reverse=True)
    if len(dates) >= 5:
        return dates[4]
    if dates:
        return dates[-1]
    if today_jalali is not None:
        return jalali_int_plus_days(int(today_jalali), -7)
    return None


def is_fresh_negative_disclosure(disclosure: CodalDisclosure, cutoff: Optional[int]) -> bool:
    """True when a negative notice/denial is fresh (<= 5 trading days old).

    Conservative by design: an undated negative notice with an unknown cutoff still
    vetoes the buy rather than silently passing.
    """
    if disclosure.category != "DENIAL" and disclosure.sentiment != "NEGATIVE":
        return False
    if cutoff is None:
        return True
    parsed = parse_date_to_jalali_int(disclosure.publish_date_fa)
    if parsed is None:
        return True
    return int(parsed) >= int(cutoff)


def has_fresh_negative_codal(
    codal: CodalFetchResult,
    recent_trading_dates: Sequence[int],
    today_jalali: Optional[int],
) -> bool:
    if not codal.verified:
        return False
    cutoff = codal_freshness_cutoff(recent_trading_dates, today_jalali)
    return any(is_fresh_negative_disclosure(d, cutoff) for d in codal.disclosures)


# ---------------------------------------------------------------------------
# Factor scoring
# ---------------------------------------------------------------------------


def _score_trend(tech: TechnicalReport) -> int:
    close = float(tech.close_price or 0.0)
    above_20 = close > 0 and close > tech.ema_20
    above_50 = tech.ema_20 > 0 and tech.ema_20 > tech.ema_50
    if above_20 and above_50:
        return 100
    if above_20:
        return 55
    if above_50:
        return 40
    return 15


def _score_momentum(return_20d_pct: float, rsi_14: float) -> int:
    if return_20d_pct > 10.0:
        ret_bucket = 90
    elif return_20d_pct > 3.0:
        ret_bucket = 75
    elif return_20d_pct > 0.0:
        ret_bucket = 60
    elif return_20d_pct > -3.0:
        ret_bucket = 45
    else:
        ret_bucket = 25
    if 50.0 <= rsi_14 <= 65.0:
        rsi_bucket = 90
    elif 45.0 <= rsi_14 <= 70.0:
        rsi_bucket = 75
    elif 35.0 <= rsi_14 < 45.0 or 70.0 < rsi_14 <= 75.0:
        rsi_bucket = 55
    elif rsi_14 > 75.0 or rsi_14 < 30.0:
        rsi_bucket = 30
    else:
        rsi_bucket = 50
    return int(round(0.5 * ret_bucket + 0.5 * rsi_bucket))


def _score_relative_strength(relative_strength_pct: Optional[float]) -> int:
    if relative_strength_pct is None:
        return 50  # neutral: index data unavailable, never a fabricated positive
    if relative_strength_pct > 5.0:
        return 90
    if relative_strength_pct > 0.0:
        return 70
    if relative_strength_pct > -5.0:
        return 45
    return 25


def _score_volume(volume_ratio: Optional[float]) -> int:
    if volume_ratio is None:
        return 50
    if volume_ratio >= 2.0:
        return 90
    if volume_ratio >= 1.5:
        return 80
    if volume_ratio >= 1.0:
        return 65
    if volume_ratio >= 0.7:
        return 50
    return 35


def _score_breakout(tech: TechnicalReport) -> int:
    if tech.is_squeeze_breakout:
        return 100
    if tech.breakout_20d:
        return 85
    if tech.is_squeeze:
        return 60
    return 40


def compute_tech_factors(
    tech: TechnicalReport,
    relative_strength_pct: Optional[float],
    volume_ratio: Optional[float],
) -> Dict[str, int]:
    """Return the five technical factor buckets plus their weighted `total`."""
    trend = _score_trend(tech)
    momentum = _score_momentum(float(tech.return_20d_pct or 0.0), float(tech.rsi_14 or 0.0))
    rel = _score_relative_strength(relative_strength_pct)
    volume = _score_volume(volume_ratio)
    breakout = _score_breakout(tech)
    total = int(
        round(
            TREND_WEIGHT * trend
            + MOMENTUM_WEIGHT * momentum
            + RELATIVE_STRENGTH_WEIGHT * rel
            + VOLUME_WEIGHT * volume
            + BREAKOUT_WEIGHT * breakout
        )
    )
    return {
        "trend": trend,
        "momentum": momentum,
        "relative_strength": rel,
        "volume": volume,
        "squeeze_breakout": breakout,
        "total": max(0, min(100, total)),
    }


def _score_flow_value(value_billion_toman: float) -> int:
    if value_billion_toman >= 15.0:
        return 90
    if value_billion_toman >= 3.0:
        return 75
    if value_billion_toman >= 0.0:
        return 60
    if value_billion_toman >= -10.0:
        return 40
    return 20


def compute_flow_score(
    snapshot: MarketSnapshot,
    flow_history: Sequence[Mapping[str, Any]] = (),
    as_of_date: Optional[int] = None,
) -> int:
    """Real-money flow factor: today's net + 3-5 day stored trend.

    Rows dated on/after `as_of_date` are ignored for the trend so today's observation is
    never counted twice. Fewer than 3 prior days -> trend unknown (no fake trend).
    """
    today_raw = snapshot.real_money_flow_billion_toman
    prior_vals: List[float] = []
    for row in flow_history:
        try:
            d_even = int(row.get("d_even"))
            value = row.get("net_flow_billion_toman")
            if value is None:
                continue
            if as_of_date is not None and d_even >= int(as_of_date):
                continue
            prior_vals.append(float(value))
        except (TypeError, ValueError):
            continue
    prior_vals = prior_vals[-5:]
    today_score = _score_flow_value(float(today_raw)) if today_raw is not None else None
    trend_score = (
        _score_flow_value(sum(prior_vals) / float(len(prior_vals))) if len(prior_vals) >= 3 else None
    )
    if today_score is not None and trend_score is not None:
        return int(round(0.6 * today_score + 0.4 * trend_score))
    if today_score is not None:
        return today_score
    if trend_score is not None:
        return trend_score
    return 55


def build_reasons(
    snapshot: MarketSnapshot,
    tech: TechnicalReport,
    relative_strength_pct: Optional[float],
    volume_ratio: Optional[float],
    target: Optional[int],
    stop: Optional[int],
) -> List[str]:
    """Up to 3 short Persian reasons, every one derived from real computed data."""
    reasons: List[str] = []
    if tech.is_squeeze_breakout:
        reasons.append("خروج از فشردگی قیمتی همراه با شکست سقف ۲۰ روزه")
    elif tech.breakout_20d:
        reasons.append("شکست سقف ۲۰ روزه")
    elif tech.is_squeeze:
        reasons.append("فشردگی دامنه قیمتی در ۲۰ روز اخیر")
    close = float(tech.close_price or 0.0)
    if close > 0 and close > tech.ema_20 > tech.ema_50 > 0:
        reasons.append("روند صعودی: قیمت بالای EMA20 و EMA20 بالای EMA50")
    elif close > 0 and close > tech.ema_20 > 0:
        reasons.append("قیمت بالای EMA20")
    reasons.append(f"بازده ۲۰ روزه {tech.return_20d_pct:.1f}٪ و RSI وایلدر {tech.rsi_14:.1f}")
    if relative_strength_pct is not None:
        reasons.append(f"قدرت نسبی {relative_strength_pct:+.1f} واحد درصد نسبت به شاخص کل در ۲۰ روز")
    if volume_ratio is not None:
        reasons.append(f"حجم امروز {volume_ratio:.2f} برابر میانگین ۲۰ روزه")
    if snapshot.real_money_flow_billion_toman is not None:
        reasons.append(
            f"خالص پول حقیقی امروز {snapshot.real_money_flow_billion_toman:+.1f} میلیارد تومان"
        )
    if target is not None and stop is not None:
        reasons.append(
            f"هدف: نزدیک‌ترین پیوت سویینگ بالا {format_rial_fa(target)} ریال؛ "
            f"حد ضرر: پیوت پایین منهای ۰٫۵×ATR {format_rial_fa(stop)} ریال"
        )
    return reasons[:3]


# ---------------------------------------------------------------------------
# Index helpers (two-condition regime uses stored market_history index closes)
# ---------------------------------------------------------------------------


def index_above_ema50(index_bars: Sequence[Mapping[str, Any]]) -> Optional[bool]:
    """True when the last stored index close is above its EMA50 (needs >= 50 closes)."""
    closes = [float(r["close"]) for r in index_bars if r.get("close") is not None and float(r["close"]) > 0]
    if len(closes) < 50:
        return None
    ema = ema_series(closes, 50)[-1]
    return closes[-1] > ema


def index_return_20d_pct(index_bars: Sequence[Mapping[str, Any]]) -> Optional[float]:
    closes = [float(r["close"]) for r in index_bars if r.get("close") is not None and float(r["close"]) > 0]
    if len(closes) < 21 or closes[-21] <= 0:
        return None
    return round(((closes[-1] / closes[-21]) - 1.0) * 100.0, 2)


# ---------------------------------------------------------------------------
# Main signal evaluation
# ---------------------------------------------------------------------------


@dataclass
class SignalEvaluation:
    signal: SignalContract
    confluence_score: int
    tech_score: int
    fund_score: int
    rr_score: int
    flow_score: int
    macro_score: int
    technical: TechnicalReport
    factors: Dict[str, int]
    codal_verified: bool
    codal_negative_fresh: bool
    price: int


def evaluate_signal(
    snapshot: MarketSnapshot,
    bars: Sequence[CandleBar],
    *,
    horizon: SignalHorizon = "SHORT",
    codal: CodalFetchResult,
    news: VerifiedNewsReport,
    fund: Optional[FundamentalReport] = None,
    macro_score: int = 50,
    regime_defensive: bool = False,
    index_return_20d_pct: Optional[float] = None,
    flow_history: Sequence[Mapping[str, Any]] = (),
    recent_trading_dates: Sequence[int] = (),
    today_jalali: Optional[int] = None,
    market_weekdays: Sequence[str] = ("sat", "sun", "mon", "tue", "wed"),
    settings: Optional[Settings] = None,
) -> SignalEvaluation:
    """Evaluate one candidate through the 7 deterministic filters and rank it.

    No lookahead: candles dated after `snapshot.data_date` (the as-of date) are ignored,
    and all indicators/pivots are recomputed from the truncated series only.
    """
    settings = settings or get_settings()
    weekdays = list(market_weekdays or settings.market_weekdays)
    if today_jalali is None:
        today_jalali = jalali_date_int_for(tehran_now(settings.tehran_tz), settings.tehran_tz)

    positive_bars = [b for b in bars if b.close > 0]
    as_of = snapshot.data_date if snapshot.data_date is not None else (
        int(positive_bars[-1].date_int) if positive_bars else None
    )
    usable = [b for b in positive_bars if as_of is None or int(b.date_int) <= int(as_of)]
    price = int(snapshot.last_price_rial) if snapshot.last_price_rial > 0 else max(int(snapshot.close_price_rial), 1)
    tech = analyze_technicals(usable, price, snapshot.volume_ratio)
    if fund is None:
        fund = evaluate_fundamentals(snapshot.market_type, snapshot.pe, None, codal.disclosures)

    blockers: List[Blocker] = []
    data_date = int(usable[-1].date_int) if usable else None

    # ---- Filter 1: fresh data + >= 120 adjusted candles -> NO_DATA otherwise ----
    no_data = False
    if len(usable) < settings.min_history_candles:
        blockers.append(blocker("insufficient_history"))
        no_data = True
    prev_working = previous_working_day_jalali(int(today_jalali), weekdays)
    if data_date is None or int(data_date) < int(prev_working):
        blockers.append(blocker("stale_data"))
        no_data = True

    if no_data:
        signal = SignalContract(
            symbol=snapshot.ticker,
            ins_code=snapshot.ins_code,
            action="NO_DATA",
            horizon=horizon,
            data_date=data_date,
            entry_zone_rial=[0, 0],
            stop_loss_rial=None,
            target_rial=None,
            rr_after_fees=None,
            position_pct=0.0,
            reasons=[],
            blockers=blockers,
            status="EXPERIMENTAL",
            sample_size=None,
            hit_rate=None,
            expectancy=None,
            engine_version=ENGINE_VERSION,
            data_source=snapshot.source_used,
        )
        return SignalEvaluation(
            signal=signal,
            confluence_score=0,
            tech_score=0,
            fund_score=int(fund.score),
            rr_score=0,
            flow_score=0,
            macro_score=0,
            technical=tech,
            factors={},
            codal_verified=bool(codal.verified),
            codal_negative_fresh=False,
            price=price,
        )

    pmin = int(snapshot.price_min_limit or 0)
    pmax = int(snapshot.price_max_limit or 0)

    # ---- Filter 7a: real daily allowed range (pMin/pMax from API) ----
    entry_zone = [0, 0]
    if pmin <= 0 or pmax <= 0 or pmax <= pmin:
        blockers.append(blocker("daily_range_unknown"))
    elif not (pmin <= price <= pmax):
        blockers.append(blocker("price_outside_daily_range"))
    else:
        entry_low = max(pmin, int(round(price * 0.99)))
        entry_high = min(pmax, int(round(price * 1.006)))
        if entry_low > entry_high:
            entry_low = entry_high = price
        entry_zone = [entry_low, entry_high]

    # ---- Filter 2: tradability & queue state ----
    if snapshot.is_halted:
        blockers.append(blocker("symbol_halted"))
    if snapshot.is_sell_queue_locked:
        blockers.append(blocker("sell_queue_locked"))
    if snapshot.is_buy_queue_locked:
        blockers.append(blocker("buy_queue_locked"))
    if not snapshot.queue_status_known:
        blockers.append(blocker("queue_status_unknown"))

    # ---- Filter 4: market regime ----
    if regime_defensive:
        blockers.append(blocker("defensive_regime"))

    # ---- Filter 3: liquidity = median traded value of the last 20 candles ----
    last_20 = usable[-20:]
    traded_values = [float(b.close) * float(b.volume) for b in last_20]
    median_value = median(traded_values) if len(traded_values) >= 20 else 0.0
    if len(traded_values) < 20 or median_value < float(settings.min_value_rial):
        blockers.append(blocker("low_liquidity"))

    # ---- Filter 5: Codal veto (fresh negative/denial; unread -> unverified, score 0) ----
    codal_verified = bool(codal.verified)
    fresh_negative = False
    if not codal_verified:
        blockers.append(blocker("codal_unverified"))
    else:
        fresh_negative = has_fresh_negative_codal(codal, recent_trading_dates, int(today_jalali))
        if fresh_negative:
            blockers.append(blocker("codal_negative"))

    # ---- Filter 6: real target / real stop / R/R after fees ----
    target = nearest_swing_high_above(tech.swing_highs, price)
    swing_low = nearest_swing_low_below(tech.swing_lows, price)
    stop: Optional[int] = None
    if target is None:
        blockers.append(blocker("no_real_target"))
    if swing_low is None:
        blockers.append(blocker("no_real_stop"))
    else:
        candidate_stop = int(round(swing_low - 0.5 * float(tech.atr_14)))
        if candidate_stop <= 0 or candidate_stop >= price:
            blockers.append(blocker("no_real_stop"))
        else:
            stop = candidate_stop
            stop_dist_pct = ((price - stop) / float(price)) * 100.0
            if stop_dist_pct > float(settings.max_stop_dist_pct):
                blockers.append(blocker("stop_too_far"))

    rr_raw: Optional[float] = None
    rr_after: Optional[float] = None
    if target is not None and stop is not None:
        rr_raw = compute_rr_after_fees_raw(price, target, stop, settings.round_trip_commission_rate)
        rr_after = round(rr_raw, 2)
        if rr_raw < float(settings.min_rr_after_fees):
            blockers.append(blocker("rr_below_min"))
        # ---- Filter 7b: horizon compatibility with the real daily band ----
        if pmin > 0 and pmax > pmin:
            daily_band = float(pmax - pmin)
            max_days = HORIZON_MAX_DAYS[horizon]
            if (target - price) > max_days * daily_band:
                blockers.append(blocker("target_beyond_horizon"))
            if (price - stop) > max_days * daily_band:
                blockers.append(blocker("stop_beyond_horizon"))

    # ---- News/rumor veto (news never affects the score) ----
    if news.has_unverified_only:
        blockers.append(blocker("unverified_rumor_only"))

    # ---- Backtestable factor scores & fixed-weight confluence ----
    volume_ratio = snapshot.volume_ratio
    if volume_ratio is None and tech.volume_ratio_20d and tech.volume_ratio_20d > 0:
        volume_ratio = tech.volume_ratio_20d
    rel_strength = (
        float(tech.return_20d_pct) - float(index_return_20d_pct)
        if index_return_20d_pct is not None
        else None
    )
    factors = compute_tech_factors(tech, rel_strength, volume_ratio)
    tech_score = factors["total"]
    fund_score = int(fund.score)
    flow_score = compute_flow_score(snapshot, flow_history, data_date)
    rr_score = compute_risk_reward_score(rr_after)
    macro = max(0, min(100, int(macro_score)))
    confluence = calculate_confluence_score(tech_score, fund_score, rr_score, flow_score, macro)
    if not codal_verified:
        # "هیچ امتیاز مثبتی نده": without verified Codal we never report a positive score.
        confluence = 0

    action = "BUY_CANDIDATE" if not blockers else "WAIT"
    position_pct = (
        suggest_position_size_pct(price, stop, settings.max_risk_per_trade_pct)
        if action == "BUY_CANDIDATE" and stop is not None
        else 0.0
    )
    reasons = build_reasons(snapshot, tech, rel_strength, volume_ratio, target, stop)

    signal = SignalContract(
        symbol=snapshot.ticker,
        ins_code=snapshot.ins_code,
        action=action,
        horizon=horizon,
        data_date=data_date,
        entry_zone_rial=entry_zone,
        stop_loss_rial=stop,
        target_rial=target,
        rr_after_fees=rr_after,
        position_pct=position_pct,
        reasons=reasons,
        blockers=blockers,
        status="EXPERIMENTAL",
        sample_size=None,
        hit_rate=None,
        expectancy=None,
        engine_version=ENGINE_VERSION,
        data_source=snapshot.source_used,
    )
    return SignalEvaluation(
        signal=signal,
        confluence_score=confluence,
        tech_score=tech_score,
        fund_score=fund_score,
        rr_score=rr_score,
        flow_score=flow_score,
        macro_score=macro,
        technical=tech,
        factors=factors,
        codal_verified=codal_verified,
        codal_negative_fresh=fresh_negative,
        price=price,
    )
