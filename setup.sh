#!/usr/bin/env bash
# One-shot dev setup for Linux / macOS.
#   ./setup.sh          -> create .venv and install everything
#   ./setup.sh --build  -> also build the standalone binary into dist/
set -euo pipefail

cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "error: $PYTHON not found. Install Python 3.10+ and retry." >&2
  exit 1
fi

echo "==> Using $("$PYTHON" --version)"

if [ ! -d .venv ]; then
  echo "==> Creating .venv"
  "$PYTHON" -m venv .venv
else
  echo "==> Reusing existing .venv"
fi

VENV_PY=".venv/bin/python"

echo "==> Installing dependencies"
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r requirements-dev.txt
"$VENV_PY" -m pip install -e .

if [ "${1:-}" = "--build" ]; then
  echo "==> Building standalone binary"
  "$VENV_PY" -m PyInstaller --onefile --name JARVIS --clean --noconfirm --collect-submodules jarvis.plugins main.py
  echo "==> Built dist/JARVIS"
fi

echo
echo "Done. Start JARVIS with:"
echo "    .venv/bin/jarvis"
echo "or activate the venv first:"
echo "    source .venv/bin/activate && jarvis"
