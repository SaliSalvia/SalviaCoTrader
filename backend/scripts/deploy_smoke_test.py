#!/usr/bin/env python3
"""Phase 3.4 deploy smoke test (stdlib only) — run against the deployed Runflare URL.

Modes:
  all (default)  public health (liveness only), authenticated health (storage,
                 providers, stop-loss), 401 without a token, wrong-token 401,
                 ledger with token, optional live POST analysis, and version check.
  persist-mark   create a marker portfolio lot on the server and save its id locally.
  persist-check  after restarting the service, verify the marker lot still exists,
                 then delete it so the real portfolio stays clean.

Security notes:
  - The bearer token is only sent over https:// (plain http is allowed only for
    localhost/127.0.0.1 development servers), so it is never exposed in clear text.
  - Anonymous /system/health must NOT contain storage or providers; detailed
    telemetry is checked with the token.

One-line usage (Termux):

    python3 backend/scripts/deploy_smoke_test.py --base-url https://api.example.ir --token "$API_TOKEN"

    python3 backend/scripts/deploy_smoke_test.py --base-url https://api.example.ir --token "$API_TOKEN" --mode persist-mark
    (restart the Runflare service)
    python3 backend/scripts/deploy_smoke_test.py --base-url https://api.example.ir --token "$API_TOKEN" --mode persist-check
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
_MARKER_INS_CODE = "99999999999999999"


def _request(
    url: str,
    token: Optional[str] = None,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 30.0,
) -> Tuple[int, str]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read().decode("utf-8", "replace")
    except Exception as exc:  # network error
        return 0, f"NETWORK_ERROR: {type(exc).__name__}: {exc}"


def _json_or_empty(code: int, body: str) -> Dict[str, Any]:
    if code != 200:
        return {}
    try:
        parsed = json.loads(body)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _check(name: str, ok: bool, detail: str) -> bool:
    print(f"{'PASS' if ok else 'FAIL'} | {name} | {detail}")
    return ok


def _default_state_path() -> str:
    return os.path.join(tempfile.gettempdir(), "salvia_smoke_lot.json")


def _is_safe_base_url(base: str) -> bool:
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme == "https" and parsed.hostname:
        return True
    return parsed.scheme == "http" and parsed.hostname in _LOOPBACK_HOSTS


def run_all(args: argparse.Namespace, base: str, prefix: str) -> int:
    results = []

    # 1) Public health (no token) must work and expose ONLY liveness fields.
    code, body = _request(f"{prefix}/system/health", token=None, timeout=args.timeout)
    health = _json_or_empty(code, body)
    results.append(_check("public health without token -> 200", code == 200, f"HTTP {code}"))
    results.append(_check("public health status is ok", health.get("status") == "ok", f"status={health.get('status')}"))
    started_at = health.get("process_started_at_utc", "")
    started_ok = False
    if isinstance(started_at, str) and started_at:
        try:
            datetime.fromisoformat(started_at.replace("Z", "+00:00"))
            started_ok = True
        except ValueError:
            started_ok = False
    results.append(
        _check(
            "health reports process_started_at_utc (process start time)",
            started_ok,
            f"process_started_at_utc={started_at}",
        )
    )
    health_version = health.get("version", "")
    results.append(_check("health reports backend version", isinstance(health_version, str) and bool(health_version), f"version={health_version}"))
    if getattr(args, "expected_version", ""):
        results.append(
            _check(
                "backend version matches release",
                health_version == args.expected_version,
                f"expected={args.expected_version} actual={health_version}",
            )
        )
    public_detail_visible = health.get("detail_visible")
    results.append(
        _check(
            "public health hides detailed telemetry",
            public_detail_visible is False and not health.get("storage") and not health.get("providers"),
            f"detail_visible={public_detail_visible} storage_keys={len(health.get('storage') or {})} providers={len(health.get('providers') or [])}",
        )
    )

    # 2) Protected endpoints must reject missing token with 401.
    if args.token:
        code_unauth, _ = _request(f"{prefix}/ledger/performance", token=None, timeout=args.timeout)
        results.append(_check("ledger without token -> 401", code_unauth == 401, f"HTTP {code_unauth}"))
        code_unauth_hot, _ = _request(f"{prefix}/hot-picks", token=None, timeout=args.timeout)
        results.append(_check("hot-picks without token -> 401", code_unauth_hot == 401, f"HTTP {code_unauth_hot}"))
        code_bad_health, _ = _request(f"{prefix}/system/health", token="wrong-smoke-token", timeout=args.timeout)
        results.append(_check("health with wrong token -> 401", code_bad_health == 401, f"HTTP {code_bad_health}"))
    else:
        print("SKIP | token not provided; authenticated health and 401 checks skipped (pass --token)")

    # 3) Authenticated health must expose the storage report and live providers.
    storage: Dict[str, Any] = {}
    if args.token:
        code_auth, body_auth = _request(f"{prefix}/system/health", token=args.token, timeout=args.timeout)
        auth_health = _json_or_empty(code_auth, body_auth)
        results.append(_check("authenticated health -> 200", code_auth == 200, f"HTTP {code_auth}"))
        results.append(
            _check(
                "authenticated health shows detailed telemetry",
                auth_health.get("detail_visible") is True,
                f"detail_visible={auth_health.get('detail_visible')}",
            )
        )
        storage = auth_health.get("storage", {}) if isinstance(auth_health.get("storage"), dict) else {}
        results.append(_check("health has storage report", bool(storage), json.dumps(storage, ensure_ascii=False)))
        for field in ("db_size_mb", "backups_size_mb", "local_backup_count"):
            results.append(_check(f"storage includes {field}", field in storage, f"value={storage.get(field)}"))
        providers = {p.get("provider_id"): p for p in (auth_health.get("providers") or []) if isinstance(p, dict)}
        for pid in ("tsetmc", "codal"):
            p = providers.get(pid, {})
            results.append(
                _check(
                    f"provider {pid} reachable from server",
                    bool(p) and p.get("status") in ("CONNECTED", "DELAYED"),
                    f"status={p.get('status')} last_error={p.get('last_error')}",
                )
            )

    # 4) Protected endpoints with the bearer token must return 200.
    if args.token:
        code_ledger, body_ledger = _request(f"{prefix}/ledger/performance", token=args.token, timeout=args.timeout)
        ledger = _json_or_empty(code_ledger, body_ledger)
        results.append(_check("ledger with token -> 200", code_ledger == 200, f"HTTP {code_ledger}"))
        results.append(
            _check(
                "ledger returns per-action breakdown",
                "by_action" in ledger,
                f"by_action={len(ledger.get('by_action', []))} all_records={ledger.get('all_records_count', 0)}",
            )
        )
        results.append(
            _check(
                "ledger reports experimental label status",
                "experimental_label" in ledger,
                f"experimental_label={ledger.get('experimental_label')}",
            )
        )
        if args.symbol:
            symbol = urllib.parse.quote(args.symbol.strip(), safe="")
            # POST (not GET): the analysis endpoint is POST /api/v1/analysis/{ins_code}.
            code_an, body_an = _request(
                f"{prefix}/analysis/{symbol}?force=true",
                token=args.token,
                method="POST",
                timeout=max(args.timeout, 120.0),
            )
            analysis = _json_or_empty(code_an, body_an)
            action = (analysis.get("signal") or {}).get("action", "?")
            results.append(
                _check(
                    "live analysis (real TSETMC/Codal) -> 200",
                    code_an == 200 and bool(analysis.get("signal")),
                    f"HTTP {code_an} action={action}",
                )
            )

    print("PERSISTENCE_MARKERS " + json.dumps({
        "symbols_with_history": storage.get("symbols_with_history"),
        "market_history_rows": storage.get("market_history_rows"),
        "ledger_rows": storage.get("ledger_rows"),
    }, ensure_ascii=False))
    return 0 if all(results) else 1


def run_persist_mark(args: argparse.Namespace, base: str, prefix: str) -> int:
    if not args.token:
        print("FAIL | token required for persist-mark")
        return 1
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "ins_code": _MARKER_INS_CODE,
        "ticker": "SMOKE",
        "company_name": "smoke persistence check",
        "quantity": 1,
        "buy_price_rial": 1000,
        "notes": f"smoke-persistence-{stamp}",
    }
    code, body = _request(f"{prefix}/portfolio/lots", token=args.token, method="POST", payload=payload, timeout=args.timeout)
    created = _json_or_empty(code, body)
    lot_id = created.get("id")
    ok = _check("marker lot created", code in (200, 201) and lot_id is not None, f"HTTP {code} id={lot_id}")
    if not ok:
        return 1
    state = {"base_url": base, "lot_id": lot_id, "notes": payload["notes"], "created_at_utc": stamp}
    with open(args.state_file, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    print(f"Saved marker to {args.state_file}. Restart the Runflare service, then run --mode persist-check.")
    return 0


def run_persist_check(args: argparse.Namespace, base: str, prefix: str) -> int:
    if not args.token:
        print("FAIL | token required for persist-check")
        return 1
    if not os.path.exists(args.state_file):
        print(f"FAIL | marker file not found ({args.state_file}); run --mode persist-mark first")
        return 1
    with open(args.state_file, "r", encoding="utf-8") as fh:
        state = json.load(fh)
    lot_id = state.get("lot_id")
    code, body = _request(f"{prefix}/portfolio", token=args.token, timeout=args.timeout)
    portfolio = _json_or_empty(code, body)
    ids = []
    for key in ("lots", "active_lots", "holdings"):
        for item in portfolio.get(key) or []:
            if isinstance(item, dict) and item.get("id") is not None:
                ids.append(item.get("id"))
    still_there = _check(
        "marker lot survived restart (SQLite on /data is persistent)",
        code == 200 and lot_id in ids,
        f"HTTP {code} marker_id={lot_id} found={lot_id in ids}",
    )
    del_code, del_body = _request(
        f"{prefix}/portfolio/lots/{lot_id}", token=args.token, method="DELETE", timeout=args.timeout
    )
    cleaned = _check("marker lot deleted (portfolio stayed clean)", del_code in (200, 204, 404), f"HTTP {del_code}")
    if cleaned:
        try:
            os.remove(args.state_file)
        except OSError:
            pass
    return 0 if (still_there and cleaned) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Runflare deploy smoke test (stdlib only).")
    parser.add_argument("--base-url", required=True, help="e.g. https://api.example.ir (no trailing slash)")
    parser.add_argument("--token", default="", help="API_ACCESS_TOKEN (bearer token)")
    parser.add_argument("--symbol", default="", help="Optional ins_code for a live POST analysis check")
    parser.add_argument("--expected-version", default="", help="Optional backend version expected from health.version")
    parser.add_argument("--mode", choices=("all", "persist-mark", "persist-check"), default="all")
    parser.add_argument("--state-file", default=_default_state_path())
    parser.add_argument("--timeout", type=float, default=45.0)
    args = parser.parse_args(argv)
    base = args.base_url.rstrip("/")
    if not _is_safe_base_url(base):
        print("FAIL | base URL must be https:// (http:// is allowed only for localhost/127.0.0.1); the bearer token is never sent in clear text.")
        return 2
    prefix = f"{base}/api/v1"
    if args.mode == "persist-mark":
        return run_persist_mark(args, base, prefix)
    if args.mode == "persist-check":
        return run_persist_check(args, base, prefix)
    return run_all(args, base, prefix)


if __name__ == "__main__":
    raise SystemExit(main())
