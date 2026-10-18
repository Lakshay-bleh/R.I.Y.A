# One-shot dev setup for Windows (PowerShell).
#   .\setup.ps1          -> create .venv and install everything
#   .\setup.ps1 -Build   -> also build riya.exe into dist\
param([switch]$Build)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# Windows ships a "python" stub that opens the Microsoft Store, so prefer the
# py launcher when it is available.
$python = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }

try {
    $version = & $python --version
} catch {
    Write-Error "Python not found. Install Python 3.10+ from python.org and retry."
    exit 1
}
Write-Host "==> Using $version"

if (-not (Test-Path ".venv")) {
    Write-Host "==> Creating .venv"
    & $python -m venv .venv
} else {
    Write-Host "==> Reusing existing .venv"
}

# Note: Windows venvs use Scripts\, not bin\ - this is why a committed Linux
# .venv could never work here.
$venvPy = ".\.venv\Scripts\python.exe"

Write-Host "==> Installing dependencies"
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r requirements-dev.txt
& $venvPy -m pip install -e .

if ($Build) {
    Write-Host "==> Building standalone binary"
    & $venvPy -m PyInstaller --onefile --name riya --clean --noconfirm --collect-submodules riya.plugins --collect-all llama_cpp --collect-all playwright main.py
    Write-Host "==> Built dist\riya.exe"
}

Write-Host ""
Write-Host "Done. Start riya with:"
Write-Host "    .\.venv\Scripts\riya.exe"
Write-Host "or activate the venv first:"
Write-Host "    .\.venv\Scripts\Activate.ps1; riya"
