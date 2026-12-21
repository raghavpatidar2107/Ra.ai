#!/usr/bin/env bash
# Ra.ai Smart Auto-Detecting Entry Installer
# Routes to the appropriate OS/device installer without unreviewed remote scripts.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${RA_MOBILE_WEB:-0}" == "1" ]] || [[ -n "${CODESPACES:-}" ]] || [[ -n "${GITPOD_WORKSPACE_ID:-}" ]]; then
  echo "[Ra.ai] Detected cloud/mobile-web environment -> installers/mobile-web/setup.sh"
  exec bash "${REPO_ROOT}/installers/mobile-web/setup.sh" "$@"
fi

UNAME_S="$(uname -s 2>/dev/null || echo unknown)"
case "${UNAME_S}" in
  Linux*)
    echo "[Ra.ai] Detected Linux/WSL -> installers/linux/install.sh"
    exec bash "${REPO_ROOT}/installers/linux/install.sh" "$@"
    ;;
  Darwin*)
    echo "[Ra.ai] Detected macOS -> installers/macos/install.sh"
    exec bash "${REPO_ROOT}/installers/macos/install.sh" "$@"
    ;;
  MINGW*|MSYS*|CYGWIN*)
    echo "[Ra.ai] Detected Windows shell. Run PowerShell 7+:"
    echo "  pwsh -File installers/windows/install.ps1"
    exit 0
    ;;
  *)
    echo "[Ra.ai] Unsupported OS '${UNAME_S}'. See README.md for manual setup." >&2
    exit 1
    ;;
esac
