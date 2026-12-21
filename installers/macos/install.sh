#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
NON_INTERACTIVE=0
for arg in "$@"; do
  if [ "$arg" = "--non-interactive" ]; then
    NON_INTERACTIVE=1
  fi
done

ARCH="$(uname -m 2>/dev/null || echo unknown)"
echo "[Ra.ai v2.0 macOS] Arch=$ARCH | Brew=$(command -v brew >/dev/null 2>&1 && echo yes || echo no)"
if [ "$ARCH" = "arm64" ]; then
  echo "[Ra.ai v2.0 macOS] Apple Silicon detected (Metal acceleration available for optional local engines)."
fi

python3 "$ROOT_DIR/scripts/ra_sync_ides.py" --root "$ROOT_DIR"
python3 "$ROOT_DIR/scripts/ra_doctor.py" --root "$ROOT_DIR"

if [ "$NON_INTERACTIVE" -eq 0 ] && [ -t 0 ] && [ -t 1 ]; then
  python3 "$ROOT_DIR/scripts/ra_setup.py" --root "$ROOT_DIR"
else
  python3 "$ROOT_DIR/scripts/ra_setup.py" --root "$ROOT_DIR" --non-interactive
fi
