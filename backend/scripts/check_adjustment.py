#!/usr/bin/env python3
"""Check whether TSETMC daily history is adjusted around ex-dates, and fix market_history.

For each symbol it compares today's `priceYesterday` (ClosingPriceInfo) with yesterday's
raw `pClosing` (daily list). A mismatch larger than 0.5% means TSETMC returns an unadjusted
series; the scaling factor is applied to market_history rows before the ex-date and those
rows are flagged `adjusted = 1`.

Usage (single line):

    python backend/scripts/check_adjustment.py --db /data/bourse.db --codes 46348559193224090,35425587644337450 --save-fixture backend/tests/fixtures/tsetmc_adjustment_sample.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify/fix TSETMC price adjustment around ex-dates.")
    parser.add_argument("--db", default=os.getenv("DB_PATH", "./data/bourse.db"))
    parser.add_argument("--codes", default="", help="Comma-separated ins_codes (default: first 5 cached symbols)")
    parser.add_argument("--apply", action="store_true", help="Apply the computed factor to market_history")
    parser.add_argument(
        "--save-fixture",
        default="",
        help="Write raw TSETMC responses to this JSON path for documentation/tests",
    )
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> int:
    os.environ["DB_PATH"] = os.path.abspath(args.db)
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("ENABLE_SCHEDULER", "false")

    import httpx

    from app import db
    from app.adapters.tsetmc import TsetmcAdapter
    from app.config import get_settings
    from app.engines.adjustment import compute_adjustment_factor

    get_settings.cache_clear()
    db.init_db()

    codes = [c.strip() for c in args.codes.split(",") if c.strip()]
    if not codes:
        codes = db.list_all_instrument_codes()[:5]
    if not codes:
        print("No symbols provided and instruments_cache is empty. Pass --codes.")
        return 2

    fixture: Dict[str, Any] = {}
    applied_total = 0
    async with httpx.AsyncClient(
        timeout=get_settings().http_timeout_sec,
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
        follow_redirects=True,
    ) as client:
        adapter = TsetmcAdapter(client=client)
        for code in codes:
            info = await adapter._get_json(  # noqa: SLF001 - diagnostics script
                f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceInfo/{code}", "tsetmc"
            )
            daily = await adapter._get_json(  # noqa: SLF001 - diagnostics script
                f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{code}/5", "tsetmc"
            )
            fixture[code] = {"closingPriceInfo": info, "closingPriceDaily": daily}

            info_obj = (info or {}).get("closingPriceInfo") if isinstance(info, dict) else None
            daily_rows = (daily or {}).get("closingPriceDaily") if isinstance(daily, dict) else None
            if not isinstance(info_obj, dict) or not isinstance(daily_rows, list) or len(daily_rows) < 2:
                print(f"{code}: insufficient TSETMC data (skipped)")
                continue

            today_d_even = int(info_obj.get("dEven") or 0)
            price_yesterday = info_obj.get("priceYesterday")
            # Daily list arrives newest first; the row after the latest one is the previous session.
            ordered = sorted(daily_rows, key=lambda r: int(r.get("dEven") or 0))
            prev_candidates = [r for r in ordered if int(r.get("dEven") or 0) < today_d_even]
            prev_close = float(prev_candidates[-1].get("pClosing") or 0.0) if prev_candidates else None
            factor = compute_adjustment_factor(
                prev_close,
                float(price_yesterday) if price_yesterday not in (None, "") else None,
            )
            if factor is None:
                print(
                    f"{code}: adjusted/consistent (prev_close={prev_close}, priceYesterday={price_yesterday})"
                )
                continue
            if args.apply and today_d_even > 0:
                count = db.apply_history_adjustment(code, today_d_even, factor)
                applied_total += count
                print(f"{code}: factor={factor:.6f} applied to {count} history rows (adjusted=1)")
            else:
                print(f"{code}: MISMATCH prev_close={prev_close} priceYesterday={price_yesterday} factor={factor:.6f} (dry run)")

    if args.save_fixture:
        target = Path(args.save_fixture)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(fixture, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Raw TSETMC sample saved to {target}")
    if args.apply:
        print(f"Total history rows adjusted: {applied_total}")
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(_run(_parse_args())))


if __name__ == "__main__":
    main()
