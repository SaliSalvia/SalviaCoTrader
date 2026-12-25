#!/usr/bin/env python3
"""Build a small SYNTHETIC bourse.db fixture for backtest pipeline testing.

The data is clearly synthetic (deterministic pseudo-random walks with trends);
it exists only to exercise the walk-forward pipeline end-to-end — never to be
presented as market results. Dates are Jalali-style d_even ints 14000101..14060101
(~6 years: enough for 3 walk-forward windows of 3y train / 1y test).
"""
from __future__ import annotations

import os
import random
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else "/tmp/fixture_bourse.db"
INDEX_CODE = "32097828799138957"

SCHEMA = """
CREATE TABLE IF NOT EXISTS market_history (
    ins_code TEXT NOT NULL,
    d_even INTEGER NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    adjusted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (ins_code, d_even)
);
CREATE TABLE IF NOT EXISTS instruments_cache (
    ins_code TEXT PRIMARY KEY,
    isin TEXT,
    ticker TEXT NOT NULL,
    ticker_norm TEXT NOT NULL,
    company_name TEXT NOT NULL,
    market_type TEXT NOT NULL,
    sector_name TEXT,
    sector_pe REAL,
    base_volume INTEGER,
    updated_at TEXT NOT NULL
);
"""

SYMBOLS = [
    ("1001", "SYNPULL", "رالی و پول‌بک (ستاپ واقعی)", "pullback"),
    ("1002", "SYNSWING", "نوسان با پیوت", "swing"),
    ("1003", "SYNDOWN", "روند نزولی", "down"),
    ("1004", "SYNFLAT", "خفت قیمت", "flat"),
    ("1005", "SYNVOL", "پرنوسان", "volatile"),
    ("1006", "SYNLIQ", "نقدشوندگی پایین", "illiquid"),
]


def jalali_dates(start: int, end: int):
    """Yield valid YYYYMMDD ints from start to end (skip month-day overflow)."""
    y, m, d = start // 10000, (start // 100) % 100, start % 100
    cur = start
    while cur <= end:
        yield cur
        d += 1
        if d > 30:
            d = 1
            m += 1
        if m > 12:
            m = 1
            y += 1
        cur = y * 10000 + m * 100 + d


def make_series(kind: str, n: int, rng: random.Random):
    """Deterministic daily close series by archetype."""
    closes = []
    price = 10_000.0
    for i in range(n):
        if kind == "pullback":
            # 10-day rally (+0.6%), 3-day pullback (-0.8%), 4-day flat base:
            # while price bases just above the fresh pivot low (stop stays close)
            # the prior peak is ~2.5% above and EMA20 still supports — the
            # geometry the real engine filters actually accept.
            phase = i % 17
            drift = 0.006 if phase < 10 else (-0.008 if phase < 13 else 0.0002)
            price *= 1.0 + drift + (rng.random() - 0.5) * 0.0003
        elif kind == "swing":
            phase = (i // 40) % 2
            price *= 1.0 + (0.0028 if phase else -0.0024) + rng.random() * 0.002
        elif kind == "down":
            price *= 1.0 - 0.0012 + rng.random() * 0.0026 - 0.0013
        elif kind == "flat":
            price *= 1.0 + (rng.random() - 0.5) * 0.003
        elif kind == "volatile":
            price *= 1.0 + (rng.random() - 0.5) * 0.06
        elif kind == "illiquid":
            price *= 1.0 + (rng.random() - 0.5) * 0.004
        price = max(price, 500.0)
        closes.append(round(price, 2))
    return closes


def main() -> int:
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    rng = random.Random(42)
    dates = list(jalali_dates(14000101, 14060101))

    # index: gentle uptrend, mostly above its EMA50
    idx_price = 100_000.0
    idx_rows = []
    for d in dates:
        idx_price *= 1.0 + 0.0006 + (rng.random() - 0.5) * 0.004
        idx_price = max(idx_price, 50_000.0)
        c = round(idx_price, 2)
        idx_rows.append((INDEX_CODE, d, c, c * 1.001, c * 0.999, c, 1.0))
    conn.executemany("INSERT INTO market_history VALUES (?,?,?,?,?,?,?,0)", idx_rows)

    for code, ticker, name, kind in SYMBOLS:
        closes = make_series(kind, len(dates), rng)
        rows = []
        for i, d in enumerate(dates):
            c = closes[i]
            wick = 0.0015 if kind == "pullback" else 0.012
            hi = round(c * (1.0 + rng.random() * wick), 2)
            lo = round(c * (1.0 - rng.random() * wick), 2)
            op = round(c * (1.0 + (rng.random() - 0.5) * 0.008), 2)
            vol = rng.uniform(3e5, 2e6) if kind == "illiquid" else rng.uniform(3e6, 5e6)
            rows.append((code, d, op, max(hi, op, c), min(lo, op, c), c, vol))
        conn.executemany("INSERT INTO market_history VALUES (?,?,?,?,?,?,?,0)", rows)
        conn.execute(
            "INSERT INTO instruments_cache VALUES (?,?,?,?,?,?,?,?,?,?)",
            (code, "", ticker, ticker.lower(), name, "BOURSE", "سنتز", None, None, "2026-01-01T00:00:00Z"),
        )
    conn.commit()
    conn.close()
    print(f"fixture written: {DB_PATH} ({len(dates)} days x {len(SYMBOLS)} symbols + index)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
