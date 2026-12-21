# Ra.ai Native Windows PowerShell 7+ Installer (UTF-8 safe, no bash required)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Write-Host "=== Ra.ai Windows Setup ==="

foreach ($tool in @("python", "git")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Write-Error "Required tool missing: $tool (install via winget, e.g. winget install Python.Python.3.12)"
        exit 1
    }
}

if (Get-Command uv -ErrorAction SilentlyContinue) {
    Write-Host "[OK] uv detected."
} else {
    Write-Host "[NOTE] uv not detected (optional). Install via: winget install astral-sh.uv"
}

python (Join-Path $RepoRoot "scripts\ra_sync_ides.py")
python (Join-Path $RepoRoot "scripts\ra_doctor.py")
Write-Host "[DONE] Ra.ai Windows setup complete."
