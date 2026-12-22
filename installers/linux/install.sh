#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
NON_INTERACTIVE=0
for arg in "$@"; do
  if [ "$arg" = "--non-interactive" ]; then
    NON_INTERACTIVE=1
  fi
done

echo "[Ra.ai Linux/WSL] Syncing 4-IDE native adapters..."
python3 "$ROOT_DIR/scripts/ra_sync_ides.py" --root "$ROOT_DIR"
python3 "$ROOT_DIR/scripts/ra_doctor.py" --root "$ROOT_DIR"

if [ "$NON_INTERACTIVE" -eq 0 ] && [ -t 0 ] && [ -t 1 ]; then
  python3 "$ROOT_DIR/scripts/ra_setup.py" --root "$ROOT_DIR"
else
  python3 "$ROOT_DIR/scripts/ra_setup.py" --root "$ROOT_DIR" --non-interactive
fi
