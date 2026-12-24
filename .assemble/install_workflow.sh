#!/usr/bin/env bash
# One-shot installer: copies the assembly workflow into .github/workflows/,
# commits and pushes it — that push itself triggers the assembly run which
# builds the upgrade/phase2-3 integration branch (payload is already staged
# on this branch under .assemble/).
set -euo pipefail
BRANCH="automation/assemble-phase23"
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
git fetch origin "$BRANCH"
git checkout -B "$BRANCH" "origin/$BRANCH"
mkdir -p .github/workflows
cp .assemble/assemble-phase23.yml .github/workflows/assemble-phase23.yml
if git diff --cached --quiet && git diff --quiet; then
  echo "workflow already in place — nothing to do"
  exit 0
fi
git add .github/workflows/assemble-phase23.yml
git -c user.name="Salar Farzaneh" -c user.email="salar.farzaneh420@gmail.com" \
  commit -m "ci: assembly workflow (merges phase2 + applies phase3 payload, tests, pushes upgrade/phase2-3)"
git push origin "$BRANCH"
echo
echo "DONE — GitHub Actions is now assembling upgrade/phase2-3 (takes ~2-3 min)."
