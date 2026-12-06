# Build a standalone FocusQuote.exe with PyInstaller.
# Usage: powershell -ExecutionPolicy Bypass -File .\build.ps1

$ErrorActionPreference = "Stop"
$ProjectDir = $PSScriptRoot
Set-Location $ProjectDir

Write-Host "==> Installing build dependencies..." -ForegroundColor Cyan
python -m pip install --upgrade pip | Out-Null
python -m pip install -r requirements-dev.txt

Write-Host "==> Running tests..." -ForegroundColor Cyan
python -m pytest -q
if ($LASTEXITCODE -ne 0) {
    Write-Error "Tests failed. Aborting build."
    exit 1
}

Write-Host "==> Building executable with PyInstaller..." -ForegroundColor Cyan
python -m PyInstaller focusquote.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller build failed."
    exit 1
}

$ExePath = Join-Path $ProjectDir "dist\FocusQuote\FocusQuote.exe"
if (Test-Path $ExePath) {
    Write-Host "==> Build succeeded: $ExePath" -ForegroundColor Green
}
else {
    Write-Error "Expected executable not found at $ExePath"
    exit 1
}
