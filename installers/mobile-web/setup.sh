#!/usr/bin/env bash
# Ra.ai Ultra-Lightweight Mobile / Cloud Web Bootstrap (0-GPU optimized)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
echo "=== Ra.ai Mobile/Web Cloud Setup (0-GPU Lean Mode) ==="

python3 --version
python3 "${REPO_ROOT}/scripts/ra_sync_ides.py"
python3 "${REPO_ROOT}/scripts/ra_router.py" --list-providers
python3 "${REPO_ROOT}/scripts/ra_doctor.py"
echo "[DONE] Ra.ai Mobile/Web setup complete (zero GPU/GUI packages installed)."
