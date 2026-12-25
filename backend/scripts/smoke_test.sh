#!/usr/bin/env bash
# Phase 3.4 — post-deploy smoke test against the LIVE Runflare service.
#
# One line (Termux):
#   bash backend/scripts/smoke_test.sh https://api.yourdomain.ir YOUR_TOKEN
#
# Restart-persistence check (two steps):
#   bash backend/scripts/smoke_test.sh https://api.yourdomain.ir YOUR_TOKEN persist-mark
#   (restart the service from the Runflare panel)
#   bash backend/scripts/smoke_test.sh https://api.yourdomain.ir YOUR_TOKEN persist-check
set -u

BASE="${1:-}"
TOKEN="${2:-}"
MODE="${3:-all}"

PASS=0
FAIL=0

ok()   { PASS=$((PASS+1)); echo "  [PASS] $1"; }
bad()  { FAIL=$((FAIL+1)); echo "  [FAIL] $1"; }

if [ -z "$BASE" ] || [ -z "$TOKEN" ]; then
  echo "usage: bash backend/scripts/smoke_test.sh <base_url> <api_token> [all|persist-mark|persist-check]"
  exit 2
fi
BASE="${BASE%/}"

command -v curl >/dev/null 2>&1 || { echo "ERROR: curl is required"; exit 2; }

echo "== smoke test: $BASE (mode: $MODE) =="

# ---------- 1) 401 without token ----------
if [ "$MODE" = "all" ]; then
  CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$BASE/api/v1/system/health")
  if [ "$CODE" = "401" ]; then ok "بدون توکن -> 401 (احراز هویت فعال است)"; else bad "بدون توکن کد $CODE برگشت (انتظار 401)"; fi

  # ---------- 2) health with token + disk report ----------
  HEALTH=$(curl -s --max-time 20 -H "Authorization: Bearer $TOKEN" "$BASE/api/v1/system/health")
  if echo "$HEALTH" | grep -q '"status": *"ok"'; then ok "health endpoint سبز است"; else bad "health پاسخ نامعتبر: $(echo "$HEALTH" | head -c 200)"; fi
  for FIELD in disk_free_gb db_size_mb backups_size_mb; do
    if echo "$HEALTH" | grep -q "\"$FIELD\""; then ok "گزارش دیسک شامل $FIELD است"; else bad "در health فیلد $FIELD پیدا نشد"; fi
  done

  # ---------- 3) real TSETMC / Codal reachability FROM THE SERVER ----------
  # provider_health is refreshed by the server's own outbound probes; FAILED
  # means the container cannot reach the source at all.
  for PID in tsetmc codal; do
    if echo "$HEALTH" | grep -q '"provider_id": *"$PID", *"status": *"\(FAILED\)"'; then
      bad "$PID از سرور در دسترس نیست (FAILED)"
    else
      ok "$PID از سرور در دسترس است یا در حال تاخیر (DELAYED/CONNECTED)"
    fi
  done

  # ---------- 4) ledger endpoint (Phase 3 per-action stats) ----------
  LEDGER=$(curl -s --max-time 20 -H "Authorization: Bearer $TOKEN" "$BASE/api/v1/ledger/performance")
  if echo "$LEDGER" | grep -q '"per_action"'; then ok "کارنامه با تفکیک per_action_code برمی‌گردد"; else bad "پاسخ کارنامه فاقد per_action است"; fi
  if echo "$LEDGER" | grep -q '"experimental"'; then ok "وضعیت برچسب آزمایشی گزارش می‌شود"; else bad "برچسب آزمایشی در پاسخ نیست"; fi
fi

# ---------- 5) persistence across restart ----------
if [ "$MODE" = "persist-mark" ]; then
  NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  BODY=$(printf '{"ins_code":"smoke-test","ticker":"SMOKE","company_name":"smoke persistence check","quantity":1,"buy_price_rial":1000,"fee_paid_rial":0,"notes":"%s"}' "$NOW")
  RESP=$(curl -s --max-time 20 -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    -d "$BODY" "$BASE/api/v1/portfolio/lots")
  LOT_ID=$(echo "$RESP" | sed -n 's/.*"id": *\([0-9]*\).*/\1/p' | head -1)
  if [ -n "$LOT_ID" ]; then
    echo "$LOT_ID" > /tmp/salvia_smoke_lot_id
    ok "لات نشانگر ثبت شد (id=$LOT_ID). الان سرویس را از پنل ری‌استارت کن و بعد persist-check را اجرا کن."
  else
    bad "ثبت لات نشانگر ناموفق: $(echo "$RESP" | head -c 200)"
  fi
fi

if [ "$MODE" = "persist-check" ]; then
  LOT_ID=$(cat /tmp/salvia_smoke_lot_id 2>/dev/null || echo "")
  if [ -z "$LOT_ID" ]; then bad "فایل نشانگر پیدا نشد — اول persist-mark را اجرا کن"; else
    RESP=$(curl -s --max-time 20 -H "Authorization: Bearer $TOKEN" "$BASE/api/v1/portfolio")
    if echo "$RESP" | grep -q "\"id\": *$LOT_ID"; then
      # cleanup: remove the marker lot so the portfolio stays real
      curl -s -o /dev/null --max-time 20 -X DELETE -H "Authorization: Bearer $TOKEN" \
        "$BASE/api/v1/portfolio/lots/$LOT_ID"
      ok "دیتا بعد از restart ماندگار بود (لات $LOT_ID موجود بود و پاک شد)"
    else
      bad "لات $LOT_ID بعد از restart پیدا نشد — /data mount دائمی نیست"
    fi
  fi
fi

echo "== result: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
