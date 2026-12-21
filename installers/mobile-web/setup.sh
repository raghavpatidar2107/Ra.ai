#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
echo "[Ra.ai v2.0 Mobile/Cloud Web] Running 0-GPU non-interactive bootstrap..."
python3 "$ROOT_DIR/scripts/ra_sync_ides.py" --root "$ROOT_DIR"
python3 "$ROOT_DIR/scripts/ra_doctor.py" --root "$ROOT_DIR"
python3 "$ROOT_DIR/scripts/ra_setup.py" --root "$ROOT_DIR" --non-interactive
