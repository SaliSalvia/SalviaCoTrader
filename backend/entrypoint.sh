#!/bin/sh
set -eu

PORT="${PORT:-8000}"
DB_FILE="${DB_PATH:-/data/bourse.db}"
DB_DIR="$(dirname "$DB_FILE")"

mkdir -p "$DB_DIR"

# Runflare persistent volumes are often mounted owned by root:root.
# Fix ownership once at boot and drop privileges cleanly to appuser.
if [ "$(id -u)" -eq 0 ] && id appuser >/dev/null 2>&1; then
    chown -R appuser:appuser "$DB_DIR" 2>/dev/null || true
    exec su -s /bin/sh appuser -c "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*' --timeout-keep-alive 75"
fi

exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${PORT}" \
    --workers 1 \
    --proxy-headers \
    --forwarded-allow-ips='*' \
    --timeout-keep-alive 75
