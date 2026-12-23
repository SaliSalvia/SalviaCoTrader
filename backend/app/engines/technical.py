"""Deterministic Technical Analysis Engine (Wilder RSI, Divergence, EMA, MACD, Ichimoku, ATR, S/R).

Pure-Python implementation optimized for low memory (<5 MB) and millisecond speed
on Runflare 1.2 GHz CPU containers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from ..adapters.tsetmc import CandleBar
from ..utils import format_rial_fa, safe_div


@dataclass
class TechnicalReport:
    score: int  # 0..100
    rsi_14: float
    rsi_bullish_divergence: bool
    rsi_bearish_divergence: bool
    ema_9: float
    ema_20: float
    ema_50: float
    macd_hist: float
    macd_hist_rising: bool
    ichimoku_kijun: float
    above_ichimoku_base: bool
    atr_14: float
    atr_stop_loss_rial: int
    support_rial: int
    resistance_rial: int
    volume_ratio_20d: float
    is_uptrend_short: bool
    is_uptrend_medium: bool
    is_downtrend: bool
    is_squeeze_breakout: bool
    summary_fa: str
    data_quality_pct: int
    # Phase 2 real-factor fields (all computed from the same closing series)
    close_price: float = 0.0
    high_20d: float = 0.0
    breakout_20d: bool = False
    is_squeeze: bool = False
    return_20d_pct: float = 0.0
    swing_highs: List[Tuple[int, float]] = field(default_factory=list)
    swing_lows: List[Tuple[int, float]] = field(default_factory=list)


def ema_series(values: Sequence[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def wilder_rsi_series(closes: Sequence[float], period: int = 14) -> List[float]:
    if len(closes) < period + 1:
        return [50.0] * len(closes)
    gains: List[float] = []
    losses: List[float] = []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    rsis: List[float] = [50.0] * period
    first_rsi = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    rsis.append(first_rsi)

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        val = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
        rsis.append(val)
    return rsis


def compute_atr(bars: Sequence[CandleBar], period: int = 14) -> float:
    if len(bars) < 2:
        return bars[0].close * 0.03 if bars else 0.0
    trs: List[float] = []
    for i in range(1, len(bars)):
        prev_close = bars[i - 1].close
        tr = max(
            bars[i].high - bars[i].low,
            abs(bars[i].high - prev_close),
            abs(bars[i].low - prev_close),
        )
        trs.append(tr)
    if len(trs) < period:
        return sum(trs) / len(trs)
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def detect_rsi_divergence(closes: Sequence[float], rsis: Sequence[float], lookback: int = 25) -> tuple[bool, bool]:
    """Detect clean bullish or bearish RSI divergence across recent swing halves."""
    if len(closes) < max(lookback, 16) or len(rsis) != len(closes):
        return False, False
    window_c = closes[-lookback:]
    window_r = rsis[-lookback:]
    mid = len(window_c) // 2

    first_low_idx = min(range(mid), key=lambda i: window_c[i])
    second_low_idx = mid + min(range(len(window_c) - mid), key=lambda i: window_c[mid + i])
    bullish = (
        window_c[second_low_idx] < window_c[first_low_idx] * 0.995
        and window_r[second_low_idx] > window_r[first_low_idx] + 3.0
        and window_r[second_low_idx] < 52.0
    )

    first_high_idx = max(range(mid), key=lambda i: window_c[i])
    second_high_idx = mid + max(range(len(window_c) - mid), key=lambda i: window_c[mid + i])
    bearish = (
        window_c[second_high_idx] > window_c[first_high_idx] * 1.005
        and window_r[second_high_idx] < window_r[first_high_idx] - 3.0
        and window_r[second_high_idx] > 58.0
    )
    return bullish, bearish


def find_swing_pivots(
    bars: Sequence[CandleBar],
    left: int = 2,
    right: int = 2,
) -> tuple[List[Tuple[int, float]], List[Tuple[int, float]]]:
    """Find swing pivots with a strict fractal definition (default 2-2).

    A bar at index `i` is a **swing high** when its high is strictly greater than the
    highs of the `left` bars before it and greater than or equal to the highs of the
    `right` bars after it (left-strict/right-lenient so a flat double top is reported
    once, at its first bar). A **swing low** is the mirror image: strictly lower than
    the `left` prior lows and lower than or equal to the `right` following lows.

    Returns ``(swing_highs, swing_lows)`` as chronological ``(index, price)`` lists.
    Bars near either edge with fewer than `left`/`right` neighbours produce no pivot.

    Numeric example (left=2, right=2) on highs [10, 11, 15, 12, 10, 13, 17, 14, 11]:
      index 2 (15) is a swing high: 15 > 11, 10 and 15 >= 12, 10.
      index 6 (17) is a swing high: 17 > 13, 10 and 17 >= 14, 11.
    Double bottom lows [10, 9, 8, 9, 10, 9, 8, 9, 10] at indexes 2 and 6 both qualify
    because each 8 is strictly lower than its two left neighbours and <= two right ones.
    """
    highs: List[Tuple[int, float]] = []
    lows: List[Tuple[int, float]] = []
    n = len(bars)
    if n < left + right + 1 or left < 1 or right < 1:
        return highs, lows
    for i in range(left, n - right):
        hi = float(bars[i].high)
        lo = float(bars[i].low)
        left_highs = [float(bars[j].high) for j in range(i - left, i)]
        right_highs = [float(bars[j].high) for j in range(i + 1, i + right + 1)]
        left_lows = [float(bars[j].low) for j in range(i - left, i)]
        right_lows = [float(bars[j].low) for j in range(i + 1, i + right + 1)]
        if hi > 0 and all(hi > h for h in left_highs) and all(hi >= h for h in right_highs):
            highs.append((i, hi))
        if lo > 0 and all(lo < l for l in left_lows) and all(lo <= l for l in right_lows):
            lows.append((i, lo))
    return highs, lows


def nearest_swing_high_above(swing_highs: Sequence[Tuple[int, float]], price: float) -> Optional[int]:
    """Nearest real swing-high pivot strictly above `price` (None when none exists)."""
    above = [float(p) for _, p in swing_highs if float(p) > float(price)]
    if not above:
        return None
    return int(round(min(above)))


def nearest_swing_low_below(swing_lows: Sequence[Tuple[int, float]], price: float) -> Optional[int]:
    """Nearest real swing-low pivot strictly below `price` (None when none exists)."""
    below = [float(p) for _, p in swing_lows if float(p) < float(price)]
    if not below:
        return None
    return int(round(max(below)))


def find_support_resistance(bars: Sequence[CandleBar], current_price: float) -> tuple[int, int]:
    """Find nearest meaningful swing support below and resistance above current price."""
    window = bars[-60:] if len(bars) >= 60 else bars
    lows = sorted(b.low for b in window if b.low > 0)
    highs = sorted(b.high for b in window if b.high > 0)

    supports = [p for p in lows if p < current_price * 0.985]
    resistances = [p for p in highs if p > current_price * 1.015]

    support = supports[-1] if supports else current_price * 0.94
    # Pick a meaningful upper cluster (avoid tiny noise wick right above price)
    if len(resistances) >= 3:
        resistance = resistances[min(len(resistances) - 1, max(1, len(resistances) // 3))]
    elif resistances:
        resistance = resistances[-1]
    else:
        resistance = current_price * 1.12

    return max(1, int(round(support))), max(int(round(current_price * 1.01)), int(round(resistance)))


def analyze_technicals(
    bars: Sequence[CandleBar],
    fallback_price_rial: Optional[int] = None,
    snapshot_volume_ratio: Optional[float] = None,
) -> TechnicalReport:
    """Compute full deterministic TechnicalReport from chronological OHLCV bars.

    Technical indicators are computed strictly on the daily closing price (pClosing) of
    the supplied bars. `fallback_price_rial` is used only when fewer than 5 candles exist;
    the live last-traded price is never mixed into the closing series.
    """
    if not bars or len(bars) < 5:
        price = float(fallback_price_rial or (bars[-1].close if bars else 0.0) or 1000.0)
        return TechnicalReport(
            score=52,
            rsi_14=50.0,
            rsi_bullish_divergence=False,
            rsi_bearish_divergence=False,
            ema_9=price,
            ema_20=price,
            ema_50=price,
            macd_hist=0.0,
            macd_hist_rising=False,
            ichimoku_kijun=price,
            above_ichimoku_base=False,
            atr_14=price * 0.03,
            atr_stop_loss_rial=int(round(price * 0.94)),
            support_rial=int(round(price * 0.94)),
            resistance_rial=int(round(price * 1.08)),
            volume_ratio_20d=round(snapshot_volume_ratio, 2) if snapshot_volume_ratio is not None else 0.0,
            is_uptrend_short=False,
            is_uptrend_medium=False,
            is_downtrend=False,
            is_squeeze_breakout=False,
            summary_fa="سابقه کندل کافی برای تحلیل تکنیکال عمیق در دسترس نیست؛ صرفاً از داده‌های تابلوی روز استفاده شد.",
            data_quality_pct=45,
            close_price=price,
            high_20d=0.0,
            breakout_20d=False,
            is_squeeze=False,
            return_20d_pct=0.0,
            swing_highs=[],
            swing_lows=[],
        )

    closes = [b.close for b in bars]
    price = float(closes[-1])

    ema9_s = ema_series(closes, 9)
    ema20_s = ema_series(closes, 20)
    ema50_s = ema_series(closes, 50)
    e9, e20, e50 = ema9_s[-1], ema20_s[-1], ema50_s[-1]

    # MACD(12, 26, 9)
    ema12_s = ema_series(closes, 12)
    ema26_s = ema_series(closes, 26)
    macd_line = [a - b for a, b in zip(ema12_s, ema26_s)]
    signal_line = ema_series(macd_line, 9)
    hist_series = [m - s for m, s in zip(macd_line, signal_line)]
    macd_hist = hist_series[-1]
    macd_rising = len(hist_series) >= 2 and hist_series[-1] > hist_series[-2]

    # RSI + Divergence
    rsis = wilder_rsi_series(closes, 14)
    rsi14 = round(rsis[-1], 1)
    bull_div, bear_div = detect_rsi_divergence(closes, rsis)

    # Ichimoku Kijun-sen (26)
    ichi_win = bars[-26:] if len(bars) >= 26 else bars
    kijun = (max(b.high for b in ichi_win) + min(b.low for b in ichi_win)) / 2.0
    above_ichi = price >= kijun

    # ATR Volatility Stop Loss
    atr = compute_atr(bars, 14)
    support_rial, resistance_rial = find_support_resistance(bars, price)
    raw_atr_stop = max(price - (1.8 * atr), price * 0.88)
    # Never place stop loss far above strong nearby support if close
    atr_stop_loss = int(round(min(raw_atr_stop, price * 0.975)))

    # Volume Ratio vs the previous 20 trading days (never a fabricated 1.0)
    prev_vols = [b.volume for b in bars[-21:-1] if b.volume > 0]
    bars_vol_ratio = (
        round(bars[-1].volume / (sum(prev_vols) / len(prev_vols)), 2)
        if prev_vols and bars[-1].volume > 0
        else 0.0
    )
    snap_ratio = float(snapshot_volume_ratio) if snapshot_volume_ratio is not None else 0.0
    vol_ratio = max(snap_ratio, bars_vol_ratio)

    # Squeeze & 20-day breakout (separate from volume: volume is its own factor)
    recent_20 = bars[-20:] if len(bars) >= 20 else bars
    prev_15 = recent_20[:-1] if len(recent_20) > 5 else recent_20
    prev_high = max(b.high for b in prev_15)
    prior_20 = bars[-21:-1] if len(bars) >= 21 else bars[:-1]
    high_20d = max((float(b.high) for b in prior_20), default=price)
    breakout_20d = bool(prior_20) and price > high_20d
    tightness = safe_div(max(b.high for b in prev_15) - min(b.low for b in prev_15), price, 1.0)
    is_squeeze = tightness <= 0.14
    is_breakout = price > prev_high and vol_ratio >= 1.4
    is_squeeze_breakout = is_squeeze and breakout_20d

    # 20-day return and swing pivots (fractal 2-2) for real target/stop levels
    return_20d_pct = (
        round(((price / closes[-21]) - 1.0) * 100.0, 2) if len(closes) >= 21 and closes[-21] > 0 else 0.0
    )
    swing_highs, swing_lows = find_swing_pivots(bars, left=2, right=2)

    # Trend Definitions
    is_uptrend_short = price >= e20 and e9 >= e20 * 0.995
    is_uptrend_medium = price >= e50 and e20 >= e50 * 0.99 and above_ichi
    is_downtrend = price < e20 * 0.985 and price < e50 * 0.985 and e20 < e50

    # Deterministic Score (0..100)
    score = 50
    if is_uptrend_short:
        score += 12
    if is_uptrend_medium:
        score += 14
    if is_downtrend:
        score -= 22
    if 46 <= rsi14 <= 66:
        score += 10
    elif rsi14 >= 75:
        score -= 8  # Overbought caution
    elif rsi14 <= 28:
        score += 3  # Oversold watch only
    if bull_div:
        score += 10
    if bear_div:
        score -= 10
    if macd_rising:
        score += 6
    if macd_hist > 0:
        score += 5
    if is_breakout:
        score += 8
    if vol_ratio >= 1.8 and price >= closes[-2]:
        score += 7
    elif vol_ratio < 0.6:
        score -= 5
    score = max(15, min(96, score))

    # Build Crisp Persian Evidence Summary
    parts: List[str] = []
    if is_squeeze_breakout:
        parts.append("خروج از فشردگی قیمتی و شکست سقف ۲۰ روزه")
    elif is_breakout:
        parts.append("شکست مقاومت کوتاه‌مدت")
    elif is_uptrend_medium:
        parts.append("روند صعودی میان‌مدت بالای EMA50 و خط پایه ایچیموکو")
    elif is_uptrend_short:
        parts.append("تثبیت کوتاه‌مدت بالای میانگین ۲۰ روزه")
    elif is_downtrend:
        parts.append("روند نزولی زیر میانگین‌های ۲۰ و ۵۰ روزه")
    else:
        parts.append("نوسان خنثی و نیازمند تایید شکست")

    parts.append(f"RSI روی {int(round(rsi14))}")
    if bull_div:
        parts.append("واگرایی مثبت RSI تایید شده")
    elif bear_div:
        parts.append("هشدار واگرایی منفی RSI")
    if vol_ratio > 0:
        parts.append(f"حجم {vol_ratio:.1f} برابر میانگین ۲۰ روزه")
    else:
        parts.append("داده حجم معاملات کافی برای مقایسه ۲۰ روزه در دسترس نیست")
    parts.append(f"حمایت {format_rial_fa(support_rial)} و مقاومت {format_rial_fa(resistance_rial)} ریال")

    data_quality = 94 if len(bars) >= 45 else (82 if len(bars) >= 20 else 65)

    return TechnicalReport(
        score=score,
        rsi_14=rsi14,
        rsi_bullish_divergence=bull_div,
        rsi_bearish_divergence=bear_div,
        ema_9=round(e9, 1),
        ema_20=round(e20, 1),
        ema_50=round(e50, 1),
        macd_hist=round(macd_hist, 2),
        macd_hist_rising=macd_rising,
        ichimoku_kijun=round(kijun, 1),
        above_ichimoku_base=above_ichi,
        atr_14=round(atr, 1),
        atr_stop_loss_rial=max(1, atr_stop_loss),
        support_rial=support_rial,
        resistance_rial=resistance_rial,
        volume_ratio_20d=vol_ratio,
        is_uptrend_short=is_uptrend_short,
        is_uptrend_medium=is_uptrend_medium,
        is_downtrend=is_downtrend,
        is_squeeze_breakout=is_squeeze_breakout,
        summary_fa="؛ ".join(parts) + ".",
        data_quality_pct=data_quality,
        close_price=round(price, 4),
        high_20d=round(high_20d, 4),
        breakout_20d=breakout_20d,
        is_squeeze=is_squeeze,
        return_20d_pct=return_20d_pct,
        swing_highs=swing_highs,
        swing_lows=swing_lows,
    )


def compute_stop_loss_from_bars_before(
    bars: Sequence[CandleBar],
    purchase_date_int: Optional[int],
    min_bars: int = 5,
) -> Optional[int]:
    """ATR stop-loss computed only from candles dated strictly before the purchase date.

    Returns None (never a fabricated number) when history is missing or too short.
    """
    if not bars:
        return None
    if purchase_date_int is None:
        eligible = list(bars[:-1])
    else:
        eligible = [b for b in bars if int(b.date_int) < int(purchase_date_int)]
    if len(eligible) < min_bars:
        return None
    report = analyze_technicals(eligible, snapshot_volume_ratio=None)
    stop = int(report.atr_stop_loss_rial)
    return stop if stop > 0 else None
