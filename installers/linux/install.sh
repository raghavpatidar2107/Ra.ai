#!/usr/bin/env bash
# Ra.ai Linux / WSL Installer (safe, idempotent, preserves existing fcc-server)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
echo "=== Ra.ai Linux/WSL Setup ==="

for cmd in python3 git; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "[ERROR] Required tool missing: $cmd" >&2
    exit 1
  fi
done

if command -v uv >/dev/null 2>&1; then
  echo "[OK] uv found: $(command -v uv)"
else
  echo "[NOTE] uv not found. Install from https://docs.astral.sh/uv/ if you want isolated module venvs."
fi

if curl -sf -o /dev/null http://127.0.0.1:8082/admin; then
  echo "[OK] Existing fcc-server detected on http://127.0.0.1:8082/admin (leaving untouched)."
else
  echo "[INFO] fcc-server not running on :8082 (optional; ra_router.py works standalone)."
fi

python3 "${REPO_ROOT}/scripts/ra_sync_ides.py"
python3 "${REPO_ROOT}/scripts/ra_doctor.py"
echo "[DONE] Ra.ai Linux/WSL setup complete."
