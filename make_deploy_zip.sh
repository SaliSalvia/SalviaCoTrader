#!/usr/bin/env bash
# Phase 3.4 — build salvia-deploy.zip for the Runflare panel upload.
#
# Zip layout (repo rules): Dockerfile + .dockerignore + backend/ at the zip
# ROOT. Never includes: .env files, databases, WAL/SHM files, caches, tests,
# Android sources, VCS data. Prints and stores the sha256 checksum.
#
# One line (Termux):  bash make_deploy_zip.sh
set -eu

OUT_NAME="salvia-deploy.zip"
STAGING="$(mktemp -d)"
trap 'rm -rf "$STAGING"' EXIT

# ---- sanity checks before packing anything ----
[ -f Dockerfile ] || { echo "ERROR: Dockerfile not found (run from repo root)"; exit 1; }
[ -f .dockerignore ] || { echo "ERROR: .dockerignore not found"; exit 1; }
[ -f backend/requirements.txt ] || { echo "ERROR: backend/requirements.txt missing"; exit 1; }
[ -f backend/entrypoint.sh ] || { echo "ERROR: backend/entrypoint.sh missing"; exit 1; }
[ -f backend/app/main.py ] || { echo "ERROR: backend/app/main.py missing"; exit 1; }

if git ls-files --error-unmatch backend/.env >/dev/null 2>&1 || [ -f backend/.env ]; then
  echo "ERROR: backend/.env exists — secrets must never enter the deploy zip"; exit 1
fi

# ---- stage: Dockerfile, .dockerignore, backend/ ----
mkdir -p "$STAGING/backend"
cp Dockerfile .dockerignore "$STAGING/"
cp backend/requirements.txt backend/entrypoint.sh "$STAGING/backend/"
cp -r backend/app "$STAGING/backend/app"
# scripts stay useful on the server for backfill/smoke tests; tests and data never ship
mkdir -p "$STAGING/backend/scripts"
for f in backend/scripts/*.py backend/scripts/*.sh; do
  [ -f "$f" ] && cp "$f" "$STAGING/backend/scripts/" || true
done

# ---- strip anything that must never ship ----
find "$STAGING" -type d -name "__pycache__" -prune -exec rm -rf {} + 2>/dev/null || true
find "$STAGING" -type f \( -name "*.pyc" -o -name "*.db" -o -name "*.db-wal" -o -name "*.db-shm" \
  -o -name "*.gz" -o -name ".env" -o -name ".env.*" -o -name "*.log" \) -delete

# ---- pack ----
rm -f "$OUT_NAME"
( cd "$STAGING" && zip -qr "$OLDPWD/$OUT_NAME" Dockerfile .dockerignore backend )

if command -v sha256sum >/dev/null 2>&1; then
  CHECKSUM="$(sha256sum "$OUT_NAME" | awk '{print $1}')"
elif command -v shasum >/dev/null 2>&1; then
  CHECKSUM="$(shasum -a 256 "$OUT_NAME" | awk '{print $1}')"
else
  CHECKSUM="(sha256 tool not found — compare manually)"
fi
echo "$CHECKSUM  $OUT_NAME" > "${OUT_NAME}.sha256"

SIZE="$(du -h "$OUT_NAME" | awk '{print $1}')"
echo "deploy zip ready: $OUT_NAME ($SIZE)"
echo "sha256: $CHECKSUM"
echo "verify after download:  sha256sum -c ${OUT_NAME}.sha256"
