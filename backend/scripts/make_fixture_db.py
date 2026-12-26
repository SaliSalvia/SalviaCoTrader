#!/usr/bin/env python3
"""Build a SYNTHETIC SQLite fixture database for backtest pipeline checks.

This script exists only to prove that `backend/scripts/backtest.py` runs end to end
without real market access. Every price, volume and index value produced here is
made-up and MUST NOT be presented as real market data.

One line (Termux):

    python backend/scripts/make_fixture_db.py --out /tmp/synth_bourse.db --symbols 6 --years 6
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path
from typing import List, Sequence

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.engines.hot_picks import INDEX_INS_CODE  # noqa: E402
from app.utils import date_to_jalali_int, jalali_int_to_date  # noqa: E402

SYNTHETIC_DISCLAIMER_FA = (
    "این پایگاه داده کاملاً ساختگی است و فقط برای آزمون خط لولهٔ بک‌تست ساخته شده؛ "
    "هیچ عدد آن دادهٔ واقعی بازار نیست."
)
# 37-day repeating cycle: rise 10d, drop 4d, base 8d, rally 15d -> real pivots,
# targets above price and stops below structure (passes the Phase 2 R/R filters).
CYCLE = [1.019] * 10 + [0.965] * 4 + [1.004, 0.992, 1.006, 0.996, 1.002, 0.994, 1.004, 1.002] + [1.016] * 15
assert len(CYCLE) == 37


def trading_dates(start_jalali: int, years: int, step: int = 2) -> List[int]:
    dates: List[int] = []
    first_year = start_jalali // 10000
    end_jalali = (first_year + int(years)) * 10000 + 101
    day = jalali_int_to_date(start_jalali)
    count = 0
    while True:
        d_int = date_to_jalali_int(day)
        if d_int >= end_jalali:
            break
        if day.weekday() != 4:  # Friday
            count += 1
            if count % max(1, int(step)) == 0:
                dates.append(d_int)
        day += timedelta(days=1)
    return dates


def synthetic_closes(n: int, phase: int = 0, base: float = 1000.0) -> List[float]:
    closes: List[float] = []
    price = float(base)
    for i in range(n):
        price *= CYCLE[(i + phase) % len(CYCLE)]
        closes.append(round(price, 2))
    return closes


def build_fixture_db(
    out_path: str,
    symbols: int = 6,
    years: int = 6,
    start_jalali: int = 13990105,
) -> dict:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    dates = trading_dates(start_jalali, years)
    conn = sqlite3.connect(str(out))
    conn.execute(
        """
        CREATE TABLE market_history (
            ins_code TEXT NOT NULL,
            d_even INTEGER NOT NULL,
            open REAL, high REAL, low REAL, close REAL, volume REAL,
            adjusted INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (ins_code, d_even)
        )
        """
    )
    # Marker read by backtest.py so any report built from this DB is labeled synthetic.
    conn.execute("CREATE TABLE fixture_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute(
        "INSERT INTO fixture_meta (key, value) VALUES ('synthetic_disclaimer_fa', ?)",
        (SYNTHETIC_DISCLAIMER_FA,),
    )
    symbol_codes: List[str] = []
    for k in range(max(1, int(symbols))):
        code = f"99{k + 1:04d}"
        symbol_codes.append(code)
        closes = synthetic_closes(len(dates), phase=k * 7, base=700.0 + k * 170.0)
        rows = []
        for i, (d, close) in enumerate(zip(dates, closes)):
            prev = closes[i - 1] if i else close
            open_p = prev * 1.001
            high = max(open_p, close) * 1.004
            low = min(open_p, close) * 0.996
            rows.append((code, d, open_p, high, low, close, 12_000_000.0, 0))
        conn.executemany("INSERT INTO market_history VALUES (?,?,?,?,?,?,?,?)", rows)
    index_rows = []
    idx_price = 1500.0
    for d in dates:
        idx_price *= 1.0012
        index_rows.append((INDEX_INS_CODE, d, idx_price, idx_price * 1.002, idx_price * 0.998, idx_price, 1.0, 0))
    conn.executemany("INSERT INTO market_history VALUES (?,?,?,?,?,?,?,?)", index_rows)
    conn.commit()
    conn.close()
    return {
        "db": str(out),
        "symbols": len(symbol_codes),
        "dates": len(dates),
        "rows": len(dates) * (len(symbol_codes) + 1),
        "first_date": dates[0] if dates else None,
        "last_date": dates[-1] if dates else None,
        "disclaimer": SYNTHETIC_DISCLAIMER_FA,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a synthetic market_history DB for backtest checks.")
    parser.add_argument("--out", default="/tmp/synth_bourse.db")
    parser.add_argument("--symbols", type=int, default=6)
    parser.add_argument("--years", type=int, default=6)
    parser.add_argument("--start-jalali", type=int, default=13990105)
    args = parser.parse_args(argv)
    info = build_fixture_db(args.out, symbols=args.symbols, years=args.years, start_jalali=args.start_jalali)
    print(info["disclaimer"])
    print(f"db={info['db']} symbols={info['symbols']} dates={info['dates']} rows={info['rows']} range={info['first_date']}..{info['last_date']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
