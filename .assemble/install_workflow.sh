#!/usr/bin/env bash
# One-shot installer (run INSIDE the SalviaCoTrader git clone):
#   1. pushes the phase-3 history from the local upgrade-phase3.bundle
#      to GitHub as branch automation/phase3-raw (exact git objects),
#   2. copies the assembly workflow into .github/workflows/ and pushes it —
#      that push triggers the assembly run which builds upgrade/phase2-3
#      (merge phase2 + phase3 + verified patches + tests + tree check).
# Usage in Termux:
#   cd ~/SalviaCoTrader && git fetch -q origin && git show origin/automation/assemble-phase23:.assemble/install_workflow.sh | bash
# Or with an explicit bundle path:
#   ... | BUNDLE=/sdcard/Download/upgrade-phase3.bundle bash
set -euo pipefail
BRANCH="automation/assemble-phase23"
cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
git fetch origin

# ---- 1) locate the phase-3 git bundle ----
BUNDLE="${BUNDLE:-}"
if [ -z "$BUNDLE" ]; then
  for c in ./upgrade-phase3.bundle \
           ~/upgrade-phase3.bundle \
           ~/downloads/upgrade-phase3.bundle \
           ~/storage/downloads/upgrade-phase3.bundle \
           ~/storage/shared/Download/upgrade-phase3.bundle \
           ~/storage/shared/Download/upgrade-phase3.bundle \
           /sdcard/Download/upgrade-phase3.bundle \
           /storage/emulated/0/Download/upgrade-phase3.bundle; do
    [ -f "$c" ] && BUNDLE="$c" && break
  done
fi
if [ -z "$BUNDLE" ]; then
  echo "ERROR: upgrade-phase3.bundle not found in common paths."
  echo "Re-run with the full path, e.g.:"
  echo "  git show origin/${BRANCH}:.assemble/install_workflow.sh | BUNDLE=/full/path/upgrade-phase3.bundle bash"
  exit 1
fi
echo "Using bundle: $BUNDLE"

# ---- 2) push phase-3 branch from the bundle (exact history) ----
git fetch "$BUNDLE" upgrade/phase3
PHASE3_SHA=$(git rev-parse FETCH_HEAD)
echo "Phase-3 head from bundle: $PHASE3_SHA"
if [ "$PHASE3_SHA" != "5ad08139a0eff4df011469fe89cfe7a6ffaf6bef" ]; then
  echo "::warning::Unexpected phase-3 head ($PHASE3_SHA). Continuing anyway."
fi
git push --force origin FETCH_HEAD:refs/heads/automation/phase3-raw
echo "Pushed automation/phase3-raw"

# ---- 3) install the assembly workflow and push (this triggers assembly) ----
git checkout -B "$BRANCH" "origin/$BRANCH"
mkdir -p .github/workflows
cp .assemble/assemble-phase23.yml .github/workflows/assemble-phase23.yml
if git diff --cached --quiet && git diff --quiet; then
  echo "workflow already in place — nothing to commit"
else
  git add .github/workflows/assemble-phase23.yml
  git -c user.name="Salar Farzaneh" -c user.email="salar.farzaneh420@gmail.com" \
    commit -m "ci: assembly workflow (merges phase2+phase3, applies verified patches, tests, pushes upgrade/phase2-3)"
  git push origin "$BRANCH"
fi
echo
echo "DONE — GitHub Actions is now assembling upgrade/phase2-3 (~2-3 minutes)."
echo "Watch: https://github.com/SaliSalvia/SalviaCoTrader/actions/workflows/assemble-phase23.yml"
