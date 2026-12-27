#!/usr/bin/env python3
"""Capture REAL external API responses as fixtures (stdlib only; run in Termux or any host).

One-line usage (from repository root):
    python3 backend/scripts/capture_fixtures.py

Optional arguments:
    --out DIR            Output folder (default: backend/tests/fixtures)
    --codes A,B,C        ins_codes to fetch (default: فولاد، فملی، خساپا)
    --codal-tickers T1,T2  tickers to query on Codal (default: فولاد)

Output files are raw response snapshots with metadata:
    {"captured_at_utc": ..., "request_url": ..., "http_status": ..., "payload": ...}

No value is invented: if a request fails, the error is recorded and the script
exits with a non-zero status so the failure is visible.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Tuple

_SECRET_QUERY_RE = re.compile(r"([?&](?:key|api_key|apikey|token|access_token)=)[^&\s'\"]+", re.IGNORECASE)

DEFAULT_CODES = [
    "46348559193224090",  # فولاد
    "35425587644337450",  # فملی
    "44891482026867833",  # خساپا
]

MARKET_WATCH_URL = (
    "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"
    "?market=0&industrialGroup=&paperTypes%5B0%5D=1&paperTypes%5B1%5D=2"
    "&paperTypes%5B2%5D=8&showTraded=false&withBestLimits=true&hEven=0&RefID=0"
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) SalviaCoTrader-fixture/1.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.tsetmc.com/",
    "Origin": "https://www.tsetmc.com",
}

CODAL_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) SalviaCoTrader-fixture/1.0",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://codal.ir",
    "Referer": "https://codal.ir/",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch(url: str, headers: Dict[str, str], timeout: float = 20.0) -> Tuple[int, Any, str]:
    """Returns (http_status, payload, error_text). payload is parsed JSON when possible."""
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            status = getattr(resp, "status", 200)
            try:
                return status, json.loads(raw), ""
            except json.JSONDecodeError:
                return status, raw[:20000], "response was not valid JSON"
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:2000]
        except Exception:
            pass
        return int(exc.code), body, f"HTTP {exc.code}"
    except Exception as exc:  # network / DNS / TLS / timeout
        # Never persist API keys embedded in URLs (BrsApi ?key=...) into fixture files.
        safe_exc = _SECRET_QUERY_RE.sub(r"\1[redacted]", f"{type(exc).__name__}: {exc}")
        return 0, None, safe_exc


def _save(out_dir: Path, filename: str, url: str, status: int, payload: Any, error: str) -> bool:
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_url = _SECRET_QUERY_RE.sub(r"\1[redacted]", url)
    safe_error = _SECRET_QUERY_RE.sub(r"\1[redacted]", error) if error else error
    record = {
        "captured_at_utc": _utc_now(),
        "request_url": safe_url,
        "http_status": status,
        "error": safe_error or None,
        "payload": payload,
    }
    (out_dir / filename).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = status == 200 and not error
    print(f"[{'OK' if ok else 'FAIL'}] {filename} (HTTP {status}){' ' + safe_error if safe_error else ''}")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture real TSETMC/Codal/BrsApi fixtures.")
    parser.add_argument("--out", default="backend/tests/fixtures")
    parser.add_argument("--codes", default=",".join(DEFAULT_CODES))
    parser.add_argument("--codal-tickers", default="فولاد")
    args = parser.parse_args()

    out_dir = Path(args.out)
    codes = [c.strip() for c in args.codes.split(",") if c.strip()]
    codal_tickers = [t.strip() for t in args.codal_tickers.split(",") if t.strip()]
    results = []

    print("== TSETMC market watch ==")
    status, payload, err = _fetch(MARKET_WATCH_URL, HEADERS)
    results.append(_save(out_dir, "tsetmc_market_watch.json", MARKET_WATCH_URL, status, payload, err))

    print("== TSETMC daily history + closing info ==")
    for code in codes:
        time.sleep(0.6)  # respect cdn.tsetmc.com >= 0.5s spacing
        url_hist = f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{code}/1250"
        status, payload, err = _fetch(url_hist, HEADERS)
        results.append(_save(out_dir, f"tsetmc_daily_{code}.json", url_hist, status, payload, err))

        time.sleep(0.6)
        url_info = f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceInfo/{code}"
        status, payload, err = _fetch(url_info, HEADERS)
        results.append(_save(out_dir, f"tsetmc_closing_info_{code}.json", url_info, status, payload, err))

        time.sleep(0.6)
        url_client = f"https://cdn.tsetmc.com/api/ClientType/GetClientType/{code}/1/0"
        status, payload, err = _fetch(url_client, HEADERS)
        results.append(_save(out_dir, f"tsetmc_client_type_{code}.json", url_client, status, payload, err))

    print("== Codal search (>= 2.6s spacing) ==")
    for ticker in codal_tickers:
        time.sleep(2.7)
        params = {
            "Audited": "true", "AuditorRef": "-1", "Category": "-1", "Childs": "true",
            "CompanyState": "-1", "CompanyType": "-1", "Consolidatable": "true",
            "IsNotAudited": "false", "Length": "-1", "LetterType": "-1", "Mains": "true",
            "NotAudited": "true", "NotConsolidatable": "true", "PageNumber": "1",
            "Publisher": "false", "Symbol": ticker, "TracingNo": "-1", "search": "true",
        }
        url_codal = "https://search.codal.ir/api/search/v2/q?" + urllib.parse.urlencode(params)
        status, payload, err = _fetch(url_codal, CODAL_HEADERS)
        results.append(_save(out_dir, f"codal_search_{ticker}.json", url_codal, status, payload, err))

    brs_key = os.getenv("BRSAPI_KEY", "").strip()
    if brs_key:
        print("== BrsApi AllSymbols ==")
        url_brs = f"https://BrsApi.ir/Api/Tsetmc/AllSymbols.php?key={urllib.parse.quote(brs_key)}"
        status, payload, err = _fetch(url_brs, {"User-Agent": HEADERS["User-Agent"], "Accept": "application/json"})
        results.append(_save(out_dir, "brsapi_allsymbols.json", url_brs.replace(brs_key, "***"), status, payload, err))
    else:
        print("[SKIP] brsapi_allsymbols.json — BRSAPI_KEY is not set in this shell")

    failed = sum(1 for ok in results if not ok)
    print(f"\nCaptured {len(results)} files in {out_dir} — OK: {len(results) - failed}, FAILED: {failed}")
    if failed:
        print("Some requests failed (network/VPN/blocked). Re-run when the host can reach the endpoints.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
