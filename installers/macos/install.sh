#!/usr/bin/env bash
# Ra.ai macOS / Apple Silicon Installer
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
echo "=== Ra.ai macOS Setup ==="

for cmd in python3 git; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "[ERROR] Required tool missing: $cmd" >&2
    exit 1
  fi
done

if command -v brew >/dev/null 2>&1; then
  echo "[OK] Homebrew detected."
else
  echo "[NOTE] Homebrew not detected (optional). Install via https://brew.sh if needed."
fi

if [[ "$(uname -m)" == "arm64" ]]; then
  echo "[INFO] Apple Silicon detected — optional local Ollama supports Metal acceleration."
fi

python3 "${REPO_ROOT}/scripts/ra_sync_ides.py"
python3 "${REPO_ROOT}/scripts/ra_doctor.py"
echo "[DONE] Ra.ai macOS setup complete."
