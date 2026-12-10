#!/usr/bin/env bash
# Builds Hair Swap.app on this Mac from source: Python venv + models + Electron shell.
# Needs Python 3.12 and Node.js. Result: dist/Hair Swap-darwin-arm64/Hair Swap.app (keep this folder in place).
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3.12 python3; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' 2>/dev/null; then
      PY="$(command -v "$c")"
      break
    fi
  done
fi
[ -n "$PY" ] || { echo "Python 3.12 not found. Install it (brew install python@3.12) or run: PYTHON=/path/to/python3.12 ./setup.sh"; exit 1; }
command -v npm >/dev/null || { echo "Node.js not found. Install it (brew install node)."; exit 1; }
[ "$(uname -m)" = arm64 ] || echo "warning: only tested on Apple Silicon Macs"

echo "== Python environment ($PY)"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements.txt

echo "== Models"
./scripts/fetch_models.sh models

echo "== App"
cd app
npm ci --no-audit --no-fund
npm run package
echo
echo "Done. Open: dist/Hair Swap-darwin-arm64/Hair Swap.app (drag it to the Dock for a shortcut)"
