#!/usr/bin/env python3
"""One-time backfill of `market_history` (default: last 1250 candles per symbol).

Run once (not part of the production server loop):

    python backend/scripts/backfill_history.py --db /data/bourse.db --days 1250

Properties:
  - Resumable: every completed symbol is recorded in `backfill_progress` and skipped on the
    next run (use --reset-progress to start over).
  - Polite: TsetmcAdapter enforces at least 0.5 s between requests to cdn.tsetmc.com.
  - Symbol list comes from `instruments_cache`; if empty, the live market watch is fetched
    first to populate it.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill market_history from TSETMC.")
    parser.add_argument("--db", default=os.getenv("DB_PATH", "./data/bourse.db"))
    parser.add_argument("--days", type=int, default=1250, help="Number of daily candles per symbol")
    parser.add_argument("--limit", type=int, default=0, help="Process at most N pending symbols (0 = all)")
    parser.add_argument("--reset-progress", action="store_true", help="Clear backfill_progress first")
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> int:
    os.environ["DB_PATH"] = os.path.abspath(args.db)
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("ENABLE_SCHEDULER", "false")

    import httpx

    from app import db
    from app.adapters.tsetmc import TsetmcAdapter
    from app.config import get_settings
    from app.engines.hot_picks import INDEX_INS_CODE

    get_settings.cache_clear()
    db.init_db()
    if args.reset_progress:
        with db.db_conn() as conn:
            conn.execute("DELETE FROM backfill_progress")

    days = max(5, int(args.days))
    async with httpx.AsyncClient(
        timeout=get_settings().http_timeout_sec,
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
        follow_redirects=True,
    ) as client:
        adapter = TsetmcAdapter(client=client)
        if not db.list_all_instrument_codes():
            print("instruments_cache is empty; fetching market watch to discover symbols...", flush=True)
            watch = await adapter.fetch_market_watch(force=True)
            print(f"Discovered {len(watch)} symbols from the live watch.", flush=True)

        all_codes = db.list_all_instrument_codes()
        done = db.list_completed_backfill_codes()
        pending = [code for code in all_codes if code not in done]
        if args.limit > 0:
            pending = pending[: args.limit]

        print(
            f"DB: {args.db} | symbols: {len(all_codes)} | already done: {len(done)} | "
            f"pending this run: {len(pending)} | days: {days}",
            flush=True,
        )
        written = 0
        failed = 0
        for idx, code in enumerate(pending, start=1):
            bars = await adapter.fetch_daily_history(code, days=days, force=True)
            if not bars:
                # Leave the symbol pending so a resume retries it.
                failed += 1
                continue
            rows = [
                {
                    "date_int": b.date_int,
                    "open": b.open,
                    "high": b.high,
                    "low": b.low,
                    "close": b.close,
                    "volume": b.volume,
                }
                for b in bars
            ]
            saved = db.upsert_market_history_rows(code, rows)
            db.mark_backfill_progress(code, bars[-1].date_int, saved)
            written += saved
            if idx % 10 == 0 or idx == len(pending):
                print(f"[{idx}/{len(pending)}] symbols processed, {written} candles written, {failed} failed", flush=True)

        print(f"Backfill finished: {written} candles written, {failed} symbols failed (will retry on resume).")
        # Always refresh the TEDPIX index history for the two-condition regime EMA50.
        index_bars = await adapter.fetch_daily_history(INDEX_INS_CODE, days=days, force=True)
        if index_bars:
            index_rows = [
                {
                    "date_int": b.date_int,
                    "open": b.open,
                    "high": b.high,
                    "low": b.low,
                    "close": b.close,
                    "volume": b.volume,
                }
                for b in index_bars
            ]
            index_written = db.upsert_market_history_rows(INDEX_INS_CODE, index_rows)
            print(f"Index history refreshed: {index_written} candles.", flush=True)
        else:
            print("Index history refresh failed (no data); regime will fall back to breadth only.", flush=True)
        return 0 if failed < len(pending) else 1


def main() -> None:
    raise SystemExit(asyncio.run(_run(_parse_args())))


if __name__ == "__main__":
    main()
