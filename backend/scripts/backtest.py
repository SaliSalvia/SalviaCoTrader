#!/usr/bin/env python3
"""Phase 3 walk-forward backtest — separate from the production server.

Run from Termux (one line):

    python backend/scripts/backtest.py --db /path/bourse.db --out backend/scripts/backtest_results/

Mandatory rules (instruction doc, sections 8.1 and 8.2):
  - stdlib only (no pandas/numpy); reads a SQLite copy or the DB file in READ-ONLY mode.
  - Walk-forward split: rolling train (default 3 Jalali years) then test (default 1
    Jalali year). For EACH window, parameters are selected on that window's TRAIN only;
    that window's TEST is evaluated exactly once with the selected parameters.
  - Every tested configuration (even a failing one) is recorded per window in the report.
  - Realistic execution:
      * signal on day t -> entry at the OPEN of day t+1 (never the signal day close);
      * a flat limit-up entry candle (open == high == low == close and gap >= +4.5%)
        is approximated as a locked buy queue -> trade recorded as NOT EXECUTED
        (neither win nor loss; counted separately);
      * round-trip fee from config.py (buy + sell + tax = 1.25%) plus configurable
        slippage (default 0.5%, applied against the trade on entry and exit);
      * if target and stop are both touched inside one candle -> STOP is assumed
        (conservative rule);
      * exit at the horizon: if neither target nor stop is hit, exit at the close of the
        last trading day of the horizon;
      * trades whose exit day falls after the window boundary are excluded and counted
        as incomplete / crossing the boundary;
      * delisted/halted symbols stay in the data (no survivorship filtering); the
        coverage limitation is written into every report.
  - Random baseline: >= 100 samples (default 200) of random entry on the SAME symbols and
    SAME test days with the SAME exit rules (pivot target/stop, fee + slippage).
  - Honesty: bad results are never hidden; reports include per-horizon (SHORT/MEDIUM),
    per-window, per-blocker counts, index comparison and the random-baseline percentile.
  - Runtime control: parameter selection on train scans an evenly spaced sample of train
    days (`--train-stride`, default 5; set 1 for every day). TEST always uses every day.
    This is documented in the report rules and never touches the test window.

Assumptions that the database cannot answer are written into the report:
  - daily pMin/pMax in history is approximated as +/-5% of the previous close (the
    database stores only OHLCV); this affects only the daily-band filter and the
    "price outside daily range" blocker;
  - fundamental score is neutral 50 (no point-in-time P/E history exists);
  - real-money flow is neutral 55 (flow history exists only from Phase 2 onward);
  - macro score is neutral 50; Codal is treated as "verified, no fresh negative" because
    point-in-time Codal disclosures are not stored historically.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sqlite3
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional, Sequence, Tuple

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.adapters.codal import CodalFetchResult  # noqa: E402
from app.adapters.tsetmc import CandleBar, MarketSnapshot  # noqa: E402
from app.config import Settings  # noqa: E402
from app.engines.fundamental import FundamentalReport  # noqa: E402
from app.engines.hot_picks import INDEX_INS_CODE  # noqa: E402
from app.schemas import ENGINE_VERSION  # noqa: E402
from app.engines.rumor_verifier import VerifiedNewsReport  # noqa: E402
from app.engines.signal_engine import (  # noqa: E402
    evaluate_signal,
    index_above_ema50,
    index_return_20d_pct,
)

HORIZONS = ("SHORT", "MEDIUM")
# Fixed holding windows (trading days) tied to the Phase 2 horizon definitions:
# SHORT = 3-10 trading days -> 5 ; MEDIUM = 15-45 trading days -> 30.
DEFAULT_HORIZON_DAYS = {"SHORT": 5, "MEDIUM": 30}
# Documented grid, fixed before any test evaluation. Selection happens on TRAIN only.
CANDIDATE_CONFIGS: List[Dict[str, Any]] = [
    {"name": "phase2-default", "min_rr_after_fees": 1.5, "max_stop_dist_pct": 8.0, "top_n": 3},
    {"name": "rr2.0-stop8-top3", "min_rr_after_fees": 2.0, "max_stop_dist_pct": 8.0, "top_n": 3},
    {"name": "rr1.5-stop6-top3", "min_rr_after_fees": 1.5, "max_stop_dist_pct": 6.0, "top_n": 3},
]
LABEL_THRESHOLDS = {
    "min_test_trades": 100,
    "min_expectancy_pct": 0.0,
    "min_profit_factor": 1.3,
    "baseline_percentile": 90,
}
NEUTRAL_FUND = FundamentalReport(
    score=50,
    is_codal_negative=False,
    has_positive_catalyst=False,
    summary_fa="بک‌تست: داده بنیادی نقطه‌ای در دسترس نیست؛ امتیاز خنثی ۵۰.",
    codal_url="https://codal.ir",
)
EMPTY_CODAL = CodalFetchResult(disclosures=[], verified=True)
EMPTY_NEWS = VerifiedNewsReport(items=[], has_unverified_only=False)
INPUT_ASSUMPTIONS_FA = [
    "بازهٔ مجاز روزانه (pMin/pMax) در بک‌تست از ±۵٪ قیمت پایانی روز قبل تقریب زده می‌شود؛ چون جدول تاریخچه فقط OHLCV دارد.",
    "امتیاز بنیادی خنثی ۵۰ فرض شده است (تاریخچهٔ P/E نقطه‌ای در دیتابیس نیست).",
    "جریان پول حقیقی خنثی ۵۵ فرض شده است (تاریخچهٔ حقیقی/حقوقی فقط از فاز ۲ به بعد ذخیره می‌شود).",
    "امتیاز کلان خنثی ۵۰ و کدال «تأییدشده بدون منفی تازه» فرض شده است (کدال تاریخی نقطه‌ای ذخیره نمی‌شود).",
    "قفل صف خرید روز ورود با تقریب «کندل تخت با گپ ≥ ۴٫۵٪» تشخیص داده می‌شود؛ دادهٔ صف تاریخی موجود نیست.",
    "افق نگه‌داری: SHORT پنج روز معاملاتی و MEDIUM سی روز معاملاتی (میانهٔ بازهٔ ۳–۱۰ و ۱۵–۴۵ روز).",
    "نمادهای متوقف/حذف‌شده از داده حذف نشده‌اند؛ اما دیتابیس فقط نمادهایی را دارد که در backfill_history پوشش داده شده‌اند (محدودیت پوشش داده).",
]


# ---------------------------------------------------------------------------
# Data access (read-only)
# ---------------------------------------------------------------------------


def read_synthetic_disclaimer(db_path: str) -> Optional[str]:
    """Return the synthetic-data disclaimer if the DB was built by make_fixture_db.py."""
    conn = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT value FROM fixture_meta WHERE key = 'synthetic_disclaimer_fa'"
        ).fetchone()
        return str(row[0]) if row else None
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def load_history(db_path: str) -> Tuple[Dict[str, List[Dict[str, float]]], List[Dict[str, float]]]:
    """Read market_history in read-only mode. Returns (bars_by_symbol, index_bars)."""
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    uri = f"file:{path.resolve()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT ins_code, d_even, open, high, low, close, volume
            FROM market_history
            WHERE close IS NOT NULL AND close > 0
            ORDER BY ins_code ASC, d_even ASC
            """
        ).fetchall()
    finally:
        conn.close()

    index_bars: List[Dict[str, float]] = []
    bars_by_symbol: Dict[str, List[Dict[str, float]]] = {}
    for r in rows:
        bar = {
            "d": int(r["d_even"]),
            "open": float(r["open"] if r["open"] is not None else r["close"]),
            "high": float(r["high"] if r["high"] is not None else r["close"]),
            "low": float(r["low"] if r["low"] is not None else r["close"]),
            "close": float(r["close"]),
            "volume": float(r["volume"] or 0.0),
        }
        if str(r["ins_code"]) == INDEX_INS_CODE:
            index_bars.append(bar)
        else:
            bars_by_symbol.setdefault(str(r["ins_code"]), []).append(bar)
    return bars_by_symbol, index_bars


# ---------------------------------------------------------------------------
# Walk-forward windows (Jalali years = date_int // 10000)
# ---------------------------------------------------------------------------


def build_walk_forward_windows(
    trading_dates: Sequence[int],
    train_years: int = 3,
    test_years: int = 1,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Rolling train/test windows. Returns (windows, warnings)."""
    warnings: List[str] = []
    dates = sorted(set(int(d) for d in trading_dates))
    if not dates:
        return [], ["داده‌ای برای ساخت پنجره وجود ندارد."]
    years = sorted({d // 10000 for d in dates})
    train_years = max(1, int(train_years))
    test_years = max(1, int(test_years))
    windows: List[Dict[str, Any]] = []
    start_year = years[0]
    while True:
        train_start = start_year * 10000 + 101
        test_start = (start_year + train_years) * 10000 + 101
        test_end = (start_year + train_years + test_years) * 10000 + 101
        train_dates = [d for d in dates if train_start <= d < test_start]
        test_dates = [d for d in dates if test_start <= d < test_end]
        if test_dates:
            windows.append(
                {
                    "train_start_date": train_dates[0] if train_dates else train_start,
                    "train_end_date": train_dates[-1] if train_dates else test_start,
                    "test_start_date": test_dates[0],
                    "test_end_date": test_dates[-1],
                    "train_dates": train_dates,
                    "test_dates": test_dates,
                }
            )
        if test_end > years[-1] * 10000 + 1000:
            break
        start_year += test_years
    if len(windows) < 3:
        warnings.append(
            f"داده برای ۳ پنجرهٔ کامل کافی نیست؛ {len(windows)} پنجره اجرا شد "
            f"(train={train_years} سال، test={test_years} سال)."
        )
    return windows, warnings


def subsample_dates(dates: Sequence[int], stride: int) -> List[int]:
    """Evenly spaced deterministic sample of dates for train scanning (stride=1 -> all)."""
    ordered = sorted(set(int(d) for d in dates))
    step = max(1, int(stride))
    if step == 1:
        return ordered
    return ordered[::step]


# ---------------------------------------------------------------------------
# Trade simulation and metrics
# ---------------------------------------------------------------------------


def _bar_index_on_or_before(bars: Sequence[Dict[str, float]], date_int: int) -> Optional[int]:
    lo, hi = 0, len(bars) - 1
    ans: Optional[int] = None
    while lo <= hi:
        mid = (lo + hi) // 2
        if bars[mid]["d"] <= date_int:
            ans = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return ans


def simulate_trade(
    bars: Sequence[Dict[str, float]],
    signal_index: int,
    target: float,
    stop: float,
    horizon_days: int,
    settings: Settings,
    slippage_pct: float = 0.5,
    max_exit_date: Optional[int] = None,
) -> Dict[str, Any]:
    """Simulate one trade: signal at close of signal_index -> entry next day open.

    Conservative rules: stop wins if a candle touches both levels; gaps fill at the worse
    price; slippage is paid on entry and exit; fee rates come from Settings (1.25% total).
    """
    entry_idx = signal_index + 1
    if entry_idx >= len(bars):
        return {"executed": False, "reason": "no_next_bar"}
    signal_bar = bars[signal_index]
    entry_bar = bars[entry_idx]

    # Locked buy-queue approximation: flat candle gapping up near the daily limit.
    flat = entry_bar["open"] == entry_bar["high"] == entry_bar["low"] == entry_bar["close"]
    if flat and signal_bar["close"] > 0 and entry_bar["open"] >= signal_bar["close"] * 1.045:
        return {"executed": False, "reason": "buy_queue_locked_approx"}

    slip = max(0.0, float(slippage_pct)) / 100.0
    entry_price = entry_bar["open"] * (1.0 + slip)
    if entry_price <= 0 or stop <= 0 or target <= 0:
        return {"executed": False, "reason": "invalid_price"}

    horizon = max(1, int(horizon_days))
    last_idx = min(len(bars) - 1, entry_idx + horizon - 1)
    horizon_complete = len(bars) - 1 >= entry_idx + horizon - 1

    exit_price: Optional[float] = None
    exit_idx: Optional[int] = None
    exit_reason = ""

    # Entry already below stop or above target at the open (gap): conservative handling.
    if entry_bar["open"] <= stop:
        exit_price = entry_bar["open"] * (1.0 - slip)
        exit_idx = entry_idx
        exit_reason = "stop_hit_gap"
    elif entry_bar["open"] >= target:
        exit_price = target
        exit_idx = entry_idx
        exit_reason = "target_hit_gap"

    if exit_price is None:
        for i in range(entry_idx, last_idx + 1):
            bar = bars[i]
            if bar["low"] <= stop:
                # Stop wins even when the same candle also touches the target.
                fill_base = min(bar["open"], stop)
                exit_price = fill_base * (1.0 - slip)
                exit_idx = i
                exit_reason = "stop_hit"
                break
            if bar["high"] >= target:
                # Target fills at the target price, never better (no favorable slippage).
                exit_price = target
                exit_idx = i
                exit_reason = "target_hit"
                break

    if exit_price is None:
        if not horizon_complete:
            return {"executed": False, "reason": "incomplete_horizon"}
        exit_price = bars[last_idx]["close"] * (1.0 - slip)
        exit_idx = last_idx
        exit_reason = "horizon_close"

    assert exit_idx is not None
    exit_date = int(bars[exit_idx]["d"])
    if max_exit_date is not None and exit_date > int(max_exit_date):
        return {"executed": False, "reason": "crosses_window_boundary"}

    buy_cost = entry_price * (1.0 + settings.buy_commission_rate)
    sell_net = exit_price * (1.0 - settings.sell_commission_and_tax_rate)
    net_pct = ((sell_net / buy_cost) - 1.0) * 100.0
    return {
        "executed": True,
        "signal_date": int(signal_bar["d"]),
        "entry_date": int(entry_bar["d"]),
        "exit_date": exit_date,
        "entry_price": round(entry_price, 2),
        "exit_price": round(exit_price, 2),
        "exit_reason": exit_reason,
        "holding_days": int(exit_idx - entry_idx + 1),
        "net_return_pct": round(net_pct, 2),
    }


def compute_metrics(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate metrics over executed trades (equal weight, compounded in exit order)."""
    executed = [t for t in trades if t.get("executed")]
    returns = [float(t["net_return_pct"]) for t in executed]
    wins = [r for r in returns if r > 0]
    losses = [r for r in returns if r < 0]
    n = len(returns)
    avg = round(mean(returns), 3) if returns else 0.0
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    if gross_loss > 0:
        profit_factor: Optional[float] = round(gross_profit / gross_loss, 3)
    else:
        profit_factor = None  # no losing trade in this sample; mark honestly as undefined
    ordered = sorted(executed, key=lambda t: (int(t["exit_date"]), str(t.get("ins_code", ""))))
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for t in ordered:
        equity *= 1.0 + float(t["net_return_pct"]) / 100.0
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, ((peak - equity) / peak) * 100.0)
    reasons: Dict[str, int] = {}
    for t in trades:
        if not t.get("executed"):
            r = str(t.get("reason") or "unknown")
            reasons[r] = reasons.get(r, 0) + 1
    return {
        "trades_executed": n,
        "trades_not_executed": sum(1 for t in trades if not t.get("executed")),
        "not_executed_reasons": reasons,
        "hit_rate_pct": round((len(wins) / float(n)) * 100.0, 1) if n else 0.0,
        "avg_net_return_pct": avg,
        "expectancy_pct": avg,
        "profit_factor": profit_factor,
        "max_drawdown_pct": round(max_dd, 2),
        "total_return_pct": round((equity - 1.0) * 100.0, 2),
        "best_trade_pct": round(max(returns), 2) if returns else 0.0,
        "worst_trade_pct": round(min(returns), 2) if returns else 0.0,
    }


def _percentile(sorted_values: Sequence[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    rank = (min(100.0, max(0.0, pct)) / 100.0) * (len(sorted_values) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return float(sorted_values[lo])
    frac = rank - lo
    return float(sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac)


def evaluate_experimental_label(overall: Dict[str, Any], engine_percentile: float) -> Dict[str, Any]:
    """Step 3.3 decision report. The label is removed ONLY by the project owner; this
    function just reports whether the four objective criteria are met on TEST data."""
    pf = overall.get("profit_factor")
    exp = float(overall.get("expectancy_pct", 0.0))
    trades = int(overall.get("trades_executed", 0))
    checks = {
        "min_test_trades": trades >= LABEL_THRESHOLDS["min_test_trades"],
        "positive_expectancy": exp > LABEL_THRESHOLDS["min_expectancy_pct"],
        "profit_factor_ge_1_3": (pf is not None and float(pf) >= LABEL_THRESHOLDS["min_profit_factor"]),
        "beats_random_p90": float(engine_percentile) >= LABEL_THRESHOLDS["baseline_percentile"],
    }
    met = all(checks.values())
    return {
        "thresholds": LABEL_THRESHOLDS,
        "actual": {
            "test_trades": trades,
            "expectancy_pct": exp,
            "profit_factor": pf,
            "engine_expectancy_percentile_vs_random": engine_percentile,
        },
        "checks": checks,
        "criteria_met": met,
        "decision_fa": (
            "همهٔ شرط‌های گام ۳.۳ روی دادهٔ test برقرار است؛ برداشتن برچسب «آزمایشی» نیازمند تأیید مالک است."
            if met
            else "برچسب «آزمایشی» باقی می‌ماند؛ حداقل یکی از شرط‌های گام ۳.۳ روی دادهٔ test برقرار نیست (اعداد در همین گزارش)."
        ),
    }


# ---------------------------------------------------------------------------
# Signal scan (train/test dates) using the real Phase 2 engine
# ---------------------------------------------------------------------------


def _make_snapshot(ins_code: str, bar: Dict[str, float], prev_close: float, day_index: int) -> MarketSnapshot:
    close = float(bar["close"])
    prev = float(prev_close) if prev_close > 0 else close
    pct = ((close / prev) - 1.0) * 100.0 if prev > 0 else 0.0
    # Daily band approximation (+/-5% of previous close); documented in the report.
    pmin = int(round(prev * 0.95))
    pmax = int(round(prev * 1.05))
    price = int(round(close))
    return MarketSnapshot(
        ins_code=ins_code,
        ticker=ins_code,
        company_name=ins_code,
        market_type="BOURSE",
        sector_name="",
        last_price_rial=price,
        close_price_rial=price,
        yesterday_price_rial=int(round(prev)),
        daily_change_pct=round(pct, 2),
        volume=int(bar["volume"]),
        value_rial=int(close * bar["volume"]),
        pe=0.0,
        price_min_limit=pmin,
        price_max_limit=pmax,
        is_halted=False,
        is_buy_queue_locked=False,
        is_sell_queue_locked=False,
        queue_status_known=True,
        buyer_power_ratio=0.0,
        real_money_flow_billion_toman=None,
        source_used="backtest",
        data_date=int(day_index),
    )


def _breadth_pct(bars_by_symbol: Dict[str, List[Dict[str, float]]], date_int: int) -> float:
    green = 0
    active = 0
    for bars in bars_by_symbol.values():
        idx = _bar_index_on_or_before(bars, date_int)
        if idx is None or bars[idx]["d"] != date_int or idx < 1:
            continue
        if bars[idx]["volume"] <= 0:
            continue
        active += 1
        if bars[idx]["close"] > bars[idx - 1]["close"]:
            green += 1
    return round((green / float(active)) * 100.0, 1) if active else 0.0


def _index_state(index_bars: Sequence[Dict[str, float]], date_int: int) -> Tuple[Optional[bool], Optional[float]]:
    idx = _bar_index_on_or_before(index_bars, date_int)
    if idx is None:
        return None, None
    usable = index_bars[: idx + 1]
    return index_above_ema50(usable), index_return_20d_pct(usable)


def scan_signals(
    bars_by_symbol: Dict[str, List[Dict[str, float]]],
    index_bars: Sequence[Dict[str, float]],
    dates: Sequence[int],
    settings: Settings,
    horizon: str,
    top_n: int,
    max_history_bars: int = 260,
) -> Dict[str, Any]:
    """Evaluate the real Phase 2 engine on every symbol/day of `dates`.

    Returns {"by_date": {date: {"intents": [...], "levels": [...]}},
             "blockers": {code: count}, "evaluated": int}.
    `intents` are the top_n BUY_CANDIDATE signals per day; `levels` are every evaluated
    (symbol, day) with a real pivot target & stop (used by the random-entry baseline).
    """
    blockers: Dict[str, int] = {}
    by_date: Dict[int, Dict[str, List[Dict[str, Any]]]] = {}
    date_positions: Dict[str, Dict[int, int]] = {
        code: {int(b["d"]): i for i, b in enumerate(bars)} for code, bars in bars_by_symbol.items()
    }
    weekdays = list(settings.market_weekdays)
    evaluated = 0
    for d in sorted(int(x) for x in dates):
        idx_flag, idx_ret20 = _index_state(index_bars, d)
        breath = _breadth_pct(bars_by_symbol, d)
        if idx_flag is None:
            defensive = breath <= 35.0
        else:
            defensive = (not idx_flag) or breath <= 35.0
        day_candidates: List[Tuple[int, Dict[str, Any]]] = []
        day_levels: List[Dict[str, Any]] = []
        for code, bars in bars_by_symbol.items():
            pos = date_positions[code].get(d)
            if pos is None or pos < 1:
                continue
            if pos + 1 < settings.min_history_candles:
                blockers["insufficient_history"] = blockers.get("insufficient_history", 0) + 1
                continue
            bar = bars[pos]
            start = max(0, pos + 1 - max_history_bars)
            history = bars[start : pos + 1]
            candle_bars = [
                CandleBar(
                    date_int=int(b["d"]),
                    open=float(b["open"]),
                    high=float(b["high"]),
                    low=float(b["low"]),
                    close=float(b["close"]),
                    volume=float(b["volume"]),
                    last_price=float(b["close"]),
                )
                for b in history
            ]
            snapshot = _make_snapshot(code, bar, bars[pos - 1]["close"], d)
            ev = evaluate_signal(
                snapshot,
                candle_bars,
                horizon=horizon,  # type: ignore[arg-type]
                codal=EMPTY_CODAL,
                news=EMPTY_NEWS,
                fund=NEUTRAL_FUND,
                macro_score=50,
                regime_defensive=defensive,
                index_return_20d_pct=idx_ret20,
                flow_history=(),
                recent_trading_dates=(),
                today_jalali=d,
                market_weekdays=weekdays,
                settings=settings,
            )
            evaluated += 1
            sig = ev.signal
            if sig.target_rial is not None and sig.stop_loss_rial is not None:
                day_levels.append(
                    {
                        "ins_code": code,
                        "signal_index": pos,
                        "signal_date": d,
                        "target": float(sig.target_rial),
                        "stop": float(sig.stop_loss_rial),
                        "horizon": horizon,
                    }
                )
            if sig.action == "BUY_CANDIDATE":
                day_candidates.append(
                    (
                        int(ev.confluence_score),
                        {
                            "ins_code": code,
                            "signal_index": pos,
                            "signal_date": d,
                            "horizon": horizon,
                            "confluence_score": int(ev.confluence_score),
                            "target": float(sig.target_rial or 0),
                            "stop": float(sig.stop_loss_rial or 0),
                            "signal_price": float(bar["close"]),
                            "signal_close": float(bar["close"]),
                            "data_date": d,
                        },
                    )
                )
            else:
                for b in sig.blockers:
                    blockers[b.code] = blockers.get(b.code, 0) + 1
        day_candidates.sort(key=lambda pair: (-pair[0], pair[1]["ins_code"]))
        by_date[d] = {
            "intents": [intent for _, intent in day_candidates[: max(1, int(top_n))]],
            "levels": day_levels,
        }
    blockers["evaluated_candidates"] = evaluated
    return {"by_date": by_date, "blockers": blockers, "evaluated": evaluated}


# ---------------------------------------------------------------------------
# Trade generation for one config & date set (train or test)
# ---------------------------------------------------------------------------


def generate_trades(
    intents: Sequence[Dict[str, Any]],
    bars_by_symbol: Dict[str, List[Dict[str, float]]],
    settings: Settings,
    horizon_days: Dict[str, int],
    slippage_pct: float,
    max_exit_date: Optional[int],
) -> List[Dict[str, Any]]:
    trades: List[Dict[str, Any]] = []
    for intent in intents:
        bars = bars_by_symbol.get(intent["ins_code"])
        if not bars:
            continue
        sim = simulate_trade(
            bars,
            int(intent["signal_index"]),
            float(intent["target"]),
            float(intent["stop"]),
            int(horizon_days[intent["horizon"]]),
            settings,
            slippage_pct=slippage_pct,
            max_exit_date=max_exit_date,
        )
        trades.append({**intent, **sim})
    return trades


def _settings_for_config(base: Settings, cfg: Dict[str, Any]) -> Settings:
    return replace(
        base,
        min_rr_after_fees=float(cfg.get("min_rr_after_fees", base.min_rr_after_fees)),
        max_stop_dist_pct=float(cfg.get("max_stop_dist_pct", base.max_stop_dist_pct)),
    )


def _index_return_pct(index_bars: Sequence[Dict[str, float]], start_date: int, end_date: int) -> Optional[float]:
    start_idx = _bar_index_on_or_before(index_bars, start_date)
    end_idx = _bar_index_on_or_before(index_bars, end_date)
    if start_idx is None or end_idx is None or start_idx >= end_idx:
        return None
    base = float(index_bars[start_idx]["close"])
    if base <= 0:
        return None
    return round(((float(index_bars[end_idx]["close"]) / base) - 1.0) * 100.0, 2)


def _baseline_sample_means(
    level_pool: Sequence[Dict[str, Any]],
    bars_by_symbol: Dict[str, List[Dict[str, float]]],
    trades_per_sample: int,
    samples: int,
    settings: Settings,
    horizon_days: Dict[str, int],
    slippage_pct: float,
    max_exit_date: Optional[int],
    rng: random.Random,
) -> Tuple[List[float], int]:
    """Draw `samples` random-entry samples; each sample mean is the mean net return of
    `trades_per_sample` randomly chosen (symbol, day) entries with the engine's pivot
    target/stop and identical exit rules. Returns (sample_means, skipped_samples)."""
    n_per_sample = max(1, int(trades_per_sample))
    sample_means: List[float] = []
    skipped_samples = 0
    if not level_pool:
        return [], max(1, int(samples))
    for _ in range(max(1, int(samples))):
        returns: List[float] = []
        attempts = 0
        max_attempts = n_per_sample * 30
        while len(returns) < n_per_sample and attempts < max_attempts:
            attempts += 1
            pick = level_pool[rng.randrange(len(level_pool))]
            bars = bars_by_symbol.get(pick["ins_code"])
            if not bars:
                continue
            sim = simulate_trade(
                bars,
                int(pick["signal_index"]),
                float(pick["target"]),
                float(pick["stop"]),
                int(horizon_days[pick["horizon"]]),
                settings,
                slippage_pct=slippage_pct,
                max_exit_date=max_exit_date,
            )
            if sim.get("executed"):
                returns.append(float(sim["net_return_pct"]))
        if returns:
            sample_means.append(mean(returns))
        else:
            skipped_samples += 1
    return sample_means, skipped_samples


def run_random_baseline(
    level_pool: Sequence[Dict[str, Any]],
    bars_by_symbol: Dict[str, List[Dict[str, float]]],
    trades_per_sample: int,
    samples: int,
    settings: Settings,
    horizon_days: Dict[str, int],
    slippage_pct: float,
    max_exit_date: Optional[int],
    seed: int = 42,
) -> Dict[str, Any]:
    """Random-entry baseline summary for one pool (same symbols/days & exit rules)."""
    rng = random.Random(int(seed))
    means, skipped = _baseline_sample_means(
        level_pool,
        bars_by_symbol,
        trades_per_sample,
        samples,
        settings,
        horizon_days,
        slippage_pct,
        max_exit_date,
        rng,
    )
    ordered = sorted(means)
    return {
        "samples": len(means),
        "trades_per_sample": max(1, int(trades_per_sample)),
        "mean_expectancy_pct": round(mean(means), 3) if means else 0.0,
        "std_expectancy_pct": round(
            (sum((x - mean(means)) ** 2 for x in means) / len(means)) ** 0.5, 3
        )
        if len(means) > 1
        else 0.0,
        "p90_expectancy_pct": round(_percentile(ordered, 90.0), 3),
        "skipped_samples": skipped,
        "seed": int(seed),
    }


# ---------------------------------------------------------------------------
# Full backtest orchestration (walk-forward, per-window selection on train)
# ---------------------------------------------------------------------------


def _aggregate_by_horizon(trades: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for h in HORIZONS:
        out[h] = compute_metrics([t for t in trades if t.get("horizon") == h])
    return out


def run_backtest(
    db_path: str,
    out_dir: str,
    train_years: int = 3,
    test_years: int = 1,
    slippage_pct: float = 0.5,
    baseline_samples: int = 200,
    short_days: int = DEFAULT_HORIZON_DAYS["SHORT"],
    medium_days: int = DEFAULT_HORIZON_DAYS["MEDIUM"],
    seed: int = 42,
    max_symbols: int = 0,
    min_train_trades: int = 10,
    train_stride: int = 5,
    configs: Optional[Sequence[Dict[str, Any]]] = None,
    progress: bool = True,
) -> Dict[str, Any]:
    """Run the full walk-forward backtest and return the report dict (also written to disk)."""
    base_settings = Settings()
    horizon_days = {"SHORT": int(short_days), "MEDIUM": int(medium_days)}
    synthetic_disclaimer = read_synthetic_disclaimer(db_path)
    bars_by_symbol, index_bars = load_history(db_path)
    symbols = sorted(bars_by_symbol)
    if max_symbols and max_symbols > 0:
        symbols = symbols[: int(max_symbols)]
        bars_by_symbol = {code: bars_by_symbol[code] for code in symbols}
    all_symbol_dates = sorted({int(b["d"]) for bars in bars_by_symbol.values() for b in bars})
    warnings: List[str] = []
    if not index_bars:
        warnings.append("تاریخچهٔ شاخص کل در market_history نیست؛ رژیم فقط با وسعت بازار محاسبه شد.")
    if not symbols:
        raise RuntimeError("market_history خالی است؛ ابتدا backfill_history.py را اجرا کنید.")
    windows, window_warnings = build_walk_forward_windows(all_symbol_dates, train_years, test_years)
    warnings.extend(window_warnings)
    if not windows:
        raise RuntimeError("هیچ پنجرهٔ walk-forward با دادهٔ موجود ساخته نشد.")

    grid = [dict(c) for c in (configs if configs is not None else CANDIDATE_CONFIGS)]
    stride = max(1, int(train_stride))
    scan_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def get_scan(settings: Settings, cfg_name: str, dates: Sequence[int], horizon: str, top_n: int, tag: str) -> Dict[str, Any]:
        key = (tag, cfg_name, int(top_n), horizon, len(dates), dates[0] if dates else 0, dates[-1] if dates else 0)
        if key not in scan_cache:
            scan_cache[key] = scan_signals(bars_by_symbol, index_bars, dates, settings, horizon, int(top_n))
        return scan_cache[key]

    # ---- 1) Train-only scans (subsampled by train_stride) for every config -----
    train_dates_all = sorted({d for w in windows for d in w["train_dates"]})
    train_scan_dates = subsample_dates(train_dates_all, stride)
    cfg_settings = {c["name"]: _settings_for_config(base_settings, c) for c in grid}
    train_scans: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for cfg in grid:
        for horizon in HORIZONS:
            tag = f"train:{cfg['name']}:{horizon}"
            train_scans[(cfg["name"], horizon, tag)] = get_scan(
                cfg_settings[cfg["name"]], cfg["name"], train_scan_dates, horizon, int(cfg.get("top_n", 3)), tag
            )
    if progress:
        print(f"[train] scanned {len(train_scan_dates)} of {len(train_dates_all)} train days (stride={stride})", flush=True)

    # ---- 2) Per-window train metrics for ALL configs, select on train ----------
    per_window_config_results: List[Dict[str, Any]] = []
    selected_by_window: List[Dict[str, Any]] = []
    fallback_needed = False
    for w_idx, w in enumerate(windows):
        w_train_dates = set(w["train_dates"])
        train_end = int(w["train_end_date"])
        cfg_rows: List[Dict[str, Any]] = []
        best_cfg: Optional[Dict[str, Any]] = None
        best_key: Optional[Tuple[float, int]] = None
        for cfg in grid:
            train_trades: List[Dict[str, Any]] = []
            blockers: Dict[str, int] = {}
            for horizon in HORIZONS:
                tag = f"train:{cfg['name']}:{horizon}"
                scan = train_scans[(cfg["name"], horizon, tag)]
                intents: List[Dict[str, Any]] = []
                for d in sorted(w_train_dates):
                    day = scan["by_date"].get(d)
                    if day:
                        intents.extend(day["intents"])
                train_trades.extend(
                    generate_trades(intents, bars_by_symbol, cfg_settings[cfg["name"]], horizon_days, slippage_pct, train_end)
                )
                for code, cnt in scan["blockers"].items():
                    if code != "evaluated_candidates":
                        blockers[code] = blockers.get(code, 0) + cnt
            metrics = compute_metrics(train_trades)
            row = {
                "window_index": w_idx + 1,
                "train_start_date": int(w["train_start_date"]),
                "train_end_date": train_end,
                "config": cfg,
                "train_metrics": metrics,
                "train_per_horizon": _aggregate_by_horizon(train_trades),
                "train_blockers": blockers,
            }
            cfg_rows.append(row)
            if progress:
                print(
                    f"[train] window {w_idx + 1} {cfg['name']}: executed={metrics['trades_executed']} "
                    f"expectancy={metrics['expectancy_pct']}% PF={metrics['profit_factor']}",
                    flush=True,
                )
            n = metrics["trades_executed"]
            # Qualified configs (>= min_train_trades) are ranked by train expectancy;
            # if none qualifies, fall back to the highest-expectancy config with trades.
            if n >= int(min_train_trades):
                key: Optional[Tuple[float, int]] = (float(metrics["expectancy_pct"]), n)
            elif n > 0:
                key = (float(metrics["expectancy_pct"]) - 1e9, n)
            else:
                key = None
            if key is not None and (best_key is None or key > best_key):
                best_key = key
                best_cfg = cfg
        if best_cfg is None:
            best_cfg = grid[0]
            fallback_needed = True
        per_window_config_results.extend(cfg_rows)
        selected_by_window.append(
            {
                "window_index": w_idx + 1,
                "selected_config": best_cfg,
                "train_start_date": int(w["train_start_date"]),
                "train_end_date": train_end,
                "test_start_date": int(w["test_start_date"]),
                "test_end_date": int(w["test_end_date"]),
            }
        )
        w["selected_config"] = best_cfg

    selection_rule = (
        "در هر پنجره، پیکربندی با بیشترین expectancy روی دادهٔ train همان پنجره انتخاب شد، "
        f"به شرط داشتن حداقل {min_train_trades} معامله؛ اگر هیچ پیکربندی واجد شرایط نبود، "
        "پیکربندی با بیشترین expectancy و حداقل یک معامله و در غیر این صورت پیکربندی پیش‌فرض "
        "phase2-default انتخاب شد. دادهٔ test هر پنجره فقط یک بار با پیکربندی منتخب همان پنجره ارزیابی شد."
    )
    if fallback_needed:
        warnings.append("در برخی پنجره‌ها هیچ پیکربندی روی train به حداقل تعداد معامله نرسید و قاعدهٔ پیش‌فرض اعمال شد.")

    # ---- 3) Single evaluation of each window's TEST with its selected config ---
    test_trades: List[Dict[str, Any]] = []
    test_blockers: Dict[str, int] = {}
    per_window: List[Dict[str, Any]] = []
    window_pools: List[Tuple[Dict[str, Any], List[Dict[str, Any]], int]] = []
    test_index_total = 1.0
    index_windows_ok = True
    for w in windows:
        sel_cfg = w["selected_config"]
        sel_settings = cfg_settings[sel_cfg["name"]]
        max_exit = int(w["test_end_date"])
        window_trades: List[Dict[str, Any]] = []
        window_pool: List[Dict[str, Any]] = []
        for horizon in HORIZONS:
            tag = f"test:{w['test_start_date']}:{sel_cfg['name']}:{horizon}"
            key = (tag, sel_cfg["name"], int(sel_cfg.get("top_n", 3)), horizon, len(w["test_dates"]), w["test_dates"][0], w["test_dates"][-1])
            if key not in scan_cache:
                scan_cache[key] = scan_signals(
                    bars_by_symbol, index_bars, w["test_dates"], sel_settings, horizon, int(sel_cfg.get("top_n", 3))
                )
            scan = scan_cache[key]
            intents: List[Dict[str, Any]] = []
            for d in w["test_dates"]:
                day = scan["by_date"].get(d)
                if day:
                    intents.extend(day["intents"])
                    window_pool.extend(day["levels"])
            window_trades.extend(
                generate_trades(intents, bars_by_symbol, sel_settings, horizon_days, slippage_pct, max_exit)
            )
            for code, cnt in scan["blockers"].items():
                if code != "evaluated_candidates":
                    test_blockers[code] = test_blockers.get(code, 0) + cnt
            if progress:
                print(
                    f"[test] window {w['test_start_date']}..{w['test_end_date']} {horizon} "
                    f"({sel_cfg['name']}): intents={len(intents)} evaluated={scan['evaluated']}",
                    flush=True,
                )
        wm = compute_metrics(window_trades)
        idx_ret = _index_return_pct(index_bars, int(w["test_start_date"]), int(w["test_end_date"]))
        if idx_ret is None:
            index_windows_ok = False
        else:
            test_index_total *= 1.0 + idx_ret / 100.0
        per_window.append(
            {
                "window_index": int(w.get("window_index", len(per_window) + 1)),
                "test_start_date": int(w["test_start_date"]),
                "test_end_date": int(w["test_end_date"]),
                "selected_config": sel_cfg["name"],
                "metrics": wm,
                "per_horizon": _aggregate_by_horizon(window_trades),
                "index_return_pct": idx_ret,
            }
        )
        window_pools.append((w, window_pool, wm["trades_executed"]))
        test_trades.extend(window_trades)

    overall = compute_metrics(test_trades)
    per_horizon = _aggregate_by_horizon(test_trades)
    test_index_return = round((test_index_total - 1.0) * 100.0, 2) if index_windows_ok else None

    # ---- 4) Random baseline: same symbols/days/exit rules, window by window ----
    rng = random.Random(int(seed))
    trades_needed = max(0, overall["trades_executed"])
    samples_n = max(100, int(baseline_samples))
    baseline_means: List[float] = []
    skipped = 0
    assigned_samples = 0
    for w_idx, (w, pool, w_executed) in enumerate(window_pools):
        if not pool:
            continue
        w_trades = max(1, int(w_executed))
        if w_idx == len(window_pools) - 1:
            w_samples = max(1, samples_n - assigned_samples)
        else:
            w_samples = max(1, int(round(samples_n * (w_trades / float(max(1, trades_needed)))))) if trades_needed else 0
        if w_samples <= 0:
            continue
        assigned_samples += w_samples
        means, w_skipped = _baseline_sample_means(
            pool,
            bars_by_symbol,
            w_trades,
            w_samples,
            cfg_settings[w["selected_config"]["name"]],
            horizon_days,
            slippage_pct,
            int(w["test_end_date"]),
            rng,
        )
        baseline_means.extend(means)
        skipped += w_skipped
    # Guarantee at least 100 samples when a pool exists: top up from the largest pool.
    if len(baseline_means) < samples_n and any(p for _, p, _ in window_pools):
        need = samples_n - len(baseline_means)
        w, pool, w_executed = max(window_pools, key=lambda item: len(item[1]))
        extra, extra_skipped = _baseline_sample_means(
            pool,
            bars_by_symbol,
            max(1, int(w_executed)),
            need,
            cfg_settings[w["selected_config"]["name"]],
            horizon_days,
            slippage_pct,
            int(w["test_end_date"]),
            rng,
        )
        baseline_means.extend(extra)
        skipped += extra_skipped

    engine_exp = float(overall["expectancy_pct"])
    ordered_means = sorted(baseline_means)
    if ordered_means:
        below = sum(1 for x in ordered_means if x <= engine_exp)
        engine_percentile = round((below / float(len(ordered_means))) * 100.0, 1)
    else:
        engine_percentile = 0.0
    baseline: Dict[str, Any] = {
        "samples": len(ordered_means),
        "trades_per_sample_total": trades_needed,
        "mean_expectancy_pct": round(mean(ordered_means), 3) if ordered_means else 0.0,
        "p90_expectancy_pct": round(_percentile(ordered_means, 90.0), 3),
        "engine_expectancy_percentile": engine_percentile,
        "skipped_samples": skipped,
        "seed": int(seed),
        "note": "نمونه‌گیری پنجره‌به‌پنجره با همان سقف تاریخ خروج؛ هر نمونه به تعداد معاملات اجراشدهٔ موتور در همان پنجره ورود تصادفی دارد.",
    }
    if not ordered_means:
        baseline["note"] = (
            "هیچ روز/نماد معتبری با هدف و حد ضرر واقعی برای نمونه‌گیری تصادفی وجود نداشت؛ "
            + str(baseline["note"])
        )

    # ---- 5) Experimental-label decision (step 3.3) -----------------------------
    label_report = evaluate_experimental_label(overall, engine_percentile)

    selected_names = sorted({s["selected_config"]["name"] for s in selected_by_window})
    report: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "db_path": str(Path(db_path).resolve()),
        "engine_version": ENGINE_VERSION,
        "read_only": True,
        "synthetic_disclaimer_fa": synthetic_disclaimer,
        "rules": {
            "entry": "open of day t+1 after signal on day t",
            "fee_buy_rate": base_settings.buy_commission_rate,
            "fee_sell_and_tax_rate": base_settings.sell_commission_and_tax_rate,
            "round_trip_fee_rate": round(
                base_settings.buy_commission_rate + base_settings.sell_commission_and_tax_rate, 6
            ),
            "slippage_pct": slippage_pct,
            "horizon_days": horizon_days,
            "both_hit_same_candle": "stop assumed (conservative)",
            "train_years": train_years,
            "test_years": test_years,
            "train_stride": stride,
            "baseline_samples_requested": samples_n,
            "seed": seed,
            "max_symbols": max_symbols,
            "max_history_bars_per_eval": 260,
        },
        "input_assumptions_fa": INPUT_ASSUMPTIONS_FA,
        "data_summary": {
            "symbols": len(symbols),
            "symbol_ins_codes_sample": symbols[:10],
            "trading_dates": len(all_symbol_dates),
            "first_date": all_symbol_dates[0],
            "last_date": all_symbol_dates[-1],
            "index_bars": len(index_bars),
            "windows": len(windows),
            "window_ranges": [
                {
                    "train": [int(w["train_start_date"]), int(w["train_end_date"])],
                    "test": [int(w["test_start_date"]), int(w["test_end_date"])],
                    "selected_config": w["selected_config"]["name"],
                }
                for w in windows
            ],
        },
        "warnings": warnings,
        "configs": {
            "grid": grid,
            "train_results": per_window_config_results,
            "selected_per_window": selected_by_window,
            "selected_config_names": selected_names,
            "selection_rule_fa": selection_rule,
        },
        "test_results": {
            "selected_config_names": selected_names,
            "overall": overall,
            "per_horizon": per_horizon,
            "per_window": per_window,
            "per_blocker": dict(sorted(test_blockers.items(), key=lambda kv: (-kv[1], kv[0]))),
            "index_comparison": {
                "index_total_return_pct": test_index_return,
                "engine_total_return_pct": overall["total_return_pct"],
                "engine_avg_net_per_trade_pct": overall["avg_net_return_pct"],
                "engine_expectancy_percentile_vs_random": engine_percentile,
                "note_fa": "مقایسهٔ شاخص: بازده شاخص کل از اولین تا آخرین روز پنجره‌های test؛ بازده موتور: مرکب‌سازی معاملات اجراشده.",
            },
            "random_baseline": baseline,
            "trades": test_trades,
        },
        "experimental_label": label_report,
        "limitations_fa": INPUT_ASSUMPTIONS_FA + warnings,
    }

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    json_path = out_path / f"backtest_{stamp}.json"
    md_path = out_path / f"backtest_{stamp}.md"
    json_text = json.dumps(report, ensure_ascii=False, indent=2)
    md_text = render_markdown(report)
    json_path.write_text(json_text, encoding="utf-8")
    md_path.write_text(md_text, encoding="utf-8")
    (out_path / "latest_backtest.json").write_text(json_text, encoding="utf-8")
    (out_path / "latest_backtest.md").write_text(md_text, encoding="utf-8")
    report["_output_files"] = {"json": str(json_path), "markdown": str(md_path)}
    return report


def _fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "بله" if value else "خیر"
    if isinstance(value, float):
        if abs(value) >= 1e6:
            return f"{value:.2e}"
        return f"{value:.{digits}f}"
    return str(value)


def render_markdown(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("# گزارش بک‌تست Walk-Forward — SalviaCoTrader")
    lines.append("")
    lines.append(f"- زمان تولید (UTC): `{report['generated_at_utc']}`")
    lines.append(f"- پایگاه داده (فقط‌خواندنی): `{report['db_path']}`")
    lines.append(f"- نسخهٔ موتور: `{report['engine_version']}`")
    lines.append("- وضعیت: خروجی آزمایشی؛ برچسب «آزمایشی» تا تأیید مالک باقی است.")
    if report.get("synthetic_disclaimer_fa"):
        lines.append(f"- **هشدار داده:** {report['synthetic_disclaimer_fa']}")
    lines.append("")
    ds = report["data_summary"]
    lines.append("## ۱) داده و پنجره‌ها")
    lines.append("")
    lines.append(f"- تعداد نمادها: {ds['symbols']} • تعداد روز معاملاتی: {ds['trading_dates']} • بازه: {ds['first_date']} تا {ds['last_date']}")
    lines.append(f"- تعداد کندل شاخص: {ds['index_bars']} • تعداد پنجره‌ها: {ds['windows']}")
    for i, w in enumerate(ds["window_ranges"], 1):
        lines.append(
            f"  - پنجره {i}: train {w['train'][0]}..{w['train'][1]} / test {w['test'][0]}..{w['test'][1]} "
            f"• پیکربندی منتخب train: `{w['selected_config']}`"
        )
    lines.append(f"- نمونه‌برداری train: هر {report['rules']['train_stride']} روز؛ test کامل و دست‌نخورده.")
    if report["warnings"]:
        lines.append("")
        lines.append("**هشدارها:**")
        for w in report["warnings"]:
            lines.append(f"- {w}")
    lines.append("")
    lines.append("**مفروضات و محدودیت‌ها:**")
    for item in report["input_assumptions_fa"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## ۲) انتخاب پیکربندی روی train (همهٔ پیکربندی‌ها ثبت شد)")
    lines.append("")
    lines.append("| پنجره | پیکربندی | min_rr | max_stop_dist | top_n | معامله | نرخ برد | expectancy | profit factor | حداکثر افت | منتخب؟ |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    selected_pairs = {
        (s["window_index"], s["selected_config"]["name"]) for s in report["configs"]["selected_per_window"]
    }
    for tr in report["configs"]["train_results"]:
        c = tr["config"]
        m = tr["train_metrics"]
        chosen = "بله" if (tr["window_index"], c["name"]) in selected_pairs else "خیر"
        lines.append(
            f"| {tr['window_index']} ({tr['train_start_date']}..{tr['train_end_date']}) | {c['name']} | "
            f"{c['min_rr_after_fees']} | {c['max_stop_dist_pct']} | {c.get('top_n', 3)} | "
            f"{m['trades_executed']} | {_fmt(m['hit_rate_pct'])}٪ | {_fmt(m['expectancy_pct'], 3)}٪ | "
            f"{_fmt(m['profit_factor'], 3)} | {_fmt(m['max_drawdown_pct'])}٪ | {chosen} |"
        )
    lines.append("")
    lines.append(f"- قاعدهٔ انتخاب: {report['configs']['selection_rule_fa']}")
    lines.append("")
    tr = report["test_results"]
    ov = tr["overall"]
    lines.append("## ۳) نتیجهٔ test (هر پنجره یک بار ارزیابی، دست‌نخورده)")
    lines.append("")
    lines.append(f"- معاملات اجراشده: **{ov['trades_executed']}** • انجام‌نشده: {ov['trades_not_executed']} ({ov['not_executed_reasons']})")
    lines.append(f"- نرخ برد: **{_fmt(ov['hit_rate_pct'])}٪** • expectancy خالص: **{_fmt(ov['expectancy_pct'], 3)}٪**")
    lines.append(f"- profit factor: **{_fmt(ov['profit_factor'], 3)}** • حداکثر افت سرمایه: **{_fmt(ov['max_drawdown_pct'])}٪** • بازده کل مرکب: {_fmt(ov['total_return_pct'])}٪")
    lines.append(f"- بهترین/بدترین معامله: {_fmt(ov['best_trade_pct'])}٪ / {_fmt(ov['worst_trade_pct'])}٪")
    lines.append("")
    lines.append("### تفکیک per horizon")
    lines.append("")
    lines.append("| افق | معامله | انجام‌نشده | نرخ برد | expectancy | profit factor | حداکثر افت |")
    lines.append("|---|---|---|---|---|---|---|")
    for h in HORIZONS:
        m = tr["per_horizon"][h]
        lines.append(
            f"| {h} | {m['trades_executed']} | {m['trades_not_executed']} | {_fmt(m['hit_rate_pct'])}٪ | "
            f"{_fmt(m['expectancy_pct'], 3)}٪ | {_fmt(m['profit_factor'], 3)} | {_fmt(m['max_drawdown_pct'])}٪ |"
        )
    lines.append("")
    lines.append("### تفکیک per window")
    lines.append("")
    lines.append("| پنجره test | پیکربندی | معامله | نرخ برد | expectancy | profit factor | بازده شاخص همان بازه |")
    lines.append("|---|---|---|---|---|---|---|")
    for w in tr["per_window"]:
        m = w["metrics"]
        lines.append(
            f"| {w['test_start_date']}..{w['test_end_date']} | {w['selected_config']} | {m['trades_executed']} | "
            f"{_fmt(m['hit_rate_pct'])}٪ | {_fmt(m['expectancy_pct'], 3)}٪ | {_fmt(m['profit_factor'], 3)} | "
            f"{_fmt(w['index_return_pct'])}٪ |"
        )
    lines.append("")
    lines.append("## ۴) مقایسه با شاخص کل و baseline تصادفی")
    lines.append("")
    ic = tr["index_comparison"]
    rb = tr["random_baseline"]
    lines.append(f"- بازده شاخص کل در بازهٔ test: **{_fmt(ic['index_total_return_pct'])}٪** • بازده کل مرکب موتور: **{_fmt(ic['engine_total_return_pct'])}٪**")
    lines.append(f"- baseline تصادفی: {rb.get('samples', 0)} نمونه؛ هر نمونه به تعداد معاملات موتور در همان پنجره ({rb.get('trades_per_sample_total', 0)} در کل) ورود تصادفی دارد.")
    lines.append(f"  - میانگین expectancy تصادفی: {_fmt(rb.get('mean_expectancy_pct'), 3)}٪ • صدک ۹۰: {_fmt(rb.get('p90_expectancy_pct'), 3)}٪")
    lines.append(f"  - صدک expectancy موتور نسبت به نمونه‌های تصادفی: **{_fmt(ic.get('engine_expectancy_percentile_vs_random'), 1)}٪**")
    lines.append("")
    lines.append("## ۵) تفکیک per blocker (تعداد دفعات رد در test)")
    lines.append("")
    lines.append("| blocker | تعداد |")
    lines.append("|---|---|")
    for code, cnt in tr["per_blocker"].items():
        lines.append(f"| {code} | {cnt} |")
    lines.append("")
    lines.append("## ۶) وضعیت برچسب «آزمایشی» (گام ۳.۳)")
    lines.append("")
    lb = report["experimental_label"]
    th = lb["thresholds"]
    ac = lb["actual"]
    lines.append("| شرط | حد لازم | مقدار واقعی test | برقرار؟ |")
    lines.append("|---|---|---|---|")
    lines.append(f"| تعداد معاملهٔ test | ≥ {th['min_test_trades']} | {ac['test_trades']} | {_fmt(lb['checks']['min_test_trades'])} |")
    lines.append(f"| expectancy خالص | > {th['min_expectancy_pct']}٪ | {_fmt(ac['expectancy_pct'], 3)}٪ | {_fmt(lb['checks']['positive_expectancy'])} |")
    lines.append(f"| profit factor | ≥ {th['min_profit_factor']} | {_fmt(ac['profit_factor'], 3)} | {_fmt(lb['checks']['profit_factor_ge_1_3'])} |")
    lines.append(f"| بهتر از baseline تصادفی | صدک ≥ {th['baseline_percentile']} | صدک {_fmt(ac['engine_expectancy_percentile_vs_random'], 1)} | {_fmt(lb['checks']['beats_random_p90'])} |")
    lines.append("")
    lines.append(f"**نتیجه:** {lb['decision_fa']}")
    lines.append("")
    return "\n".join(lines)


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Phase 3 walk-forward backtest (read-only, stdlib only).")
    parser.add_argument("--db", default=os.getenv("DB_PATH", "./data/bourse.db"), help="SQLite database path (read-only)")
    parser.add_argument("--out", default=str(BACKEND_DIR / "scripts" / "backtest_results"), help="Output folder")
    parser.add_argument("--train-years", type=int, default=3, help="Train window length in Jalali years")
    parser.add_argument("--test-years", type=int, default=1, help="Test window length in Jalali years")
    parser.add_argument("--slippage-pct", type=float, default=0.5, help="Slippage per side in percent")
    parser.add_argument("--baseline-samples", type=int, default=200, help="Random baseline samples (>=100)")
    parser.add_argument("--short-days", type=int, default=DEFAULT_HORIZON_DAYS["SHORT"])
    parser.add_argument("--medium-days", type=int, default=DEFAULT_HORIZON_DAYS["MEDIUM"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-symbols", type=int, default=0, help="Limit symbols for a quick run (0 = all)")
    parser.add_argument("--min-train-trades", type=int, default=10)
    parser.add_argument("--train-stride", type=int, default=5, help="Scan every Nth train day for selection (1 = all days)")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    report = run_backtest(
        db_path=args.db,
        out_dir=args.out,
        train_years=args.train_years,
        test_years=args.test_years,
        slippage_pct=args.slippage_pct,
        baseline_samples=max(100, int(args.baseline_samples)),
        short_days=args.short_days,
        medium_days=args.medium_days,
        seed=args.seed,
        max_symbols=args.max_symbols,
        min_train_trades=args.min_train_trades,
        train_stride=args.train_stride,
    )
    files = report["_output_files"]
    print(json.dumps({"ok": True, "json": files["json"], "markdown": files["markdown"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
