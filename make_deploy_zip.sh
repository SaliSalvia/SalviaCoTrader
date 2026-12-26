#!/usr/bin/env bash
# Phase 3.4 — build salvia-deploy.zip for Runflare drag & drop deploy.
#
# Zip root layout (required by Dockerfile / Runflare):
#   Dockerfile
#   .dockerignore
#   backend/...
# (backend contains app/, scripts/ for backfill, requirements.txt, entrypoint.sh;
#  tests, .env files, databases, caches and backtest results are excluded.)
#
# One line (Termux, from the repo root):
#   bash make_deploy_zip.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

OUT_NAME="salvia-deploy.zip"
OUT_PATH="$ROOT_DIR/$OUT_NAME"
SHA_PATH="$ROOT_DIR/$OUT_NAME.sha256"

for required in Dockerfile .dockerignore backend/requirements.txt backend/entrypoint.sh backend/app/main.py; do
  [ -f "$required" ] || { echo "ERROR: missing $required" >&2; exit 1; }
done

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

mkdir -p "$STAGE_DIR/backend"
cp Dockerfile .dockerignore "$STAGE_DIR/"
cp -R backend/. "$STAGE_DIR/backend/"

# Deploy-only content: never ship tests, caches, local data, secrets or results.
rm -rf \
  "$STAGE_DIR/backend/tests" \
  "$STAGE_DIR/backend/scripts/backtest_results" \
  "$STAGE_DIR/backend/.env" \
  "$STAGE_DIR/backend/.env.local"
find "$STAGE_DIR" -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name ".mypy_cache" \) -prune -exec rm -rf {} +
find "$STAGE_DIR" -type f \( \
  -name "*.pyc" -o -name "*.pyo" -o -name "*.db" -o -name "*.db-wal" -o -name "*.db-shm" \
  -o -name "*.db.gz" -o -name "*.sqlite" -o -name "*.sqlite3" -o -name ".env" -o -name ".env.*" \
  -o -name "*.log" -o -name "*.zip" -o -name "*.jks" -o -name "*.keystore" \
\) -delete

# Last line of defence: fail loudly if a secret / database / keystore slipped through.
if find "$STAGE_DIR" -type f \( -name ".env" -o -name "*.db" -o -name "*.jks" -o -name "*.keystore" \) | grep -q .; then
  echo "ERROR: forbidden file (.env / database / keystore) found in deploy staging." >&2
  exit 1
fi

rm -f "$OUT_PATH" "$SHA_PATH"
( cd "$STAGE_DIR" && zip -qr "$OUT_PATH" Dockerfile .dockerignore backend )

if command -v sha256sum >/dev/null 2>&1; then
  HASH="$(sha256sum "$OUT_PATH" | awk '{print $1}')"
else
  HASH="$(shasum -a 256 "$OUT_PATH" | awk '{print $1}')"
fi
printf '%s  %s\n' "$HASH" "$OUT_NAME" > "$SHA_PATH"

echo "Created: $OUT_PATH"
echo "SHA256 : $HASH"
echo "Checksum file: $SHA_PATH"
echo "Top-level entries:"
unzip -Z1 "$OUT_PATH" | awk -F/ '{print $1}' | sort -u | sed '/^$/d'
echo "Files: $(unzip -Z1 "$OUT_PATH" | wc -l | tr -d ' ')"
