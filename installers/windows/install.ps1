param(
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$RootDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

python "$RootDir\scripts\ra_sync_ides.py" --root "$RootDir" | Out-Null
python "$RootDir\scripts\ra_doctor.py" --root "$RootDir" | Out-Null

if (-not $NonInteractive -and [Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
    python "$RootDir\scripts\ra_setup.py" --root "$RootDir"
} else {
    python "$RootDir\scripts\ra_setup.py" --root "$RootDir" --non-interactive
}
