#!/usr/bin/env bash
# Fresh-install test for the release zip: unzips it to work/install_test, hides the local runtime + venv so the app
# can only use what it ships with, then runs one swap through the real UI with a Finder-like environment.
# Usage: scripts/bundle_install_test.sh PHOTO_A PHOTO_B
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
A="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
B="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
T="$ROOT/work/install_test"
rm -rf "$T" && mkdir -p "$T"
ditto -x -k "$ROOT/dist/Hair-Swap-mac-arm64.zip" "$T"

restore() {
  [ -e "$ROOT/build/runtime.hidden" ] && mv "$ROOT/build/runtime.hidden" "$ROOT/build/runtime"
  [ -e "$ROOT/.venv.hidden" ] && mv "$ROOT/.venv.hidden" "$ROOT/.venv"
  return 0
}
trap restore EXIT
[ -e "$ROOT/build/runtime" ] && mv "$ROOT/build/runtime" "$ROOT/build/runtime.hidden"
[ -e "$ROOT/.venv" ] && mv "$ROOT/.venv" "$ROOT/.venv.hidden"

cd /
/usr/bin/env -i HOME="$HOME" USER="$USER" TMPDIR="$TMPDIR" PATH=/usr/bin:/bin:/usr/sbin:/sbin \
  HAIRSWAP_DATA="$T/data" HAIRSWAP_SELFTEST="$A|$B|$T/shot.png" \
  "$T/Hair Swap.app/Contents/MacOS/Hair Swap" 2>&1 | grep SELFTEST || true
echo "engine log tail:"
tail -3 "$T/data/engine.log" 2>/dev/null || true
ls "$T/data/results" 2>/dev/null
