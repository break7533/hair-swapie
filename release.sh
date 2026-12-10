#!/usr/bin/env bash
# Builds the self-contained Hair Swap.app (Python runtime + engine + models inside) and zips it for GitHub Releases.
# Output: dist/Hair-Swap-mac-arm64.zip. Needs Node.js; downloads a standalone Python and the pip packages.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"

# python-build-standalone (https://github.com/astral-sh/python-build-standalone), pinned + checksummed
PBS_TAG=20261110
PBS_FILE="cpython-3.12.16+${PBS_TAG}-aarch64-apple-darwin-install_only.tar.gz"
PBS_SHA=e956e60bc9465d577ef8062059aa05cd3a2665b4b8678a2ed24e432368330b8f
RT="$ROOT/build/runtime"
PY="$RT/python/bin/python3.12"

[ "$(uname -m)" = arm64 ] || { echo "release builds are Apple Silicon only"; exit 1; }

if [ ! -x "$PY" ] || [ "${FRESH:-0}" = 1 ]; then
  echo "== Python runtime"
  mkdir -p build/download
  T="build/download/$PBS_FILE"
  [ -f "$T" ] || curl -fL --retry 3 --progress-bar -o "$T" \
    "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/${PBS_FILE/+/%2B}"
  [ "$(shasum -a 256 "$T" | cut -d' ' -f1)" = "$PBS_SHA" ] || { echo "checksum mismatch: $T" >&2; exit 1; }
  rm -rf "$RT" && mkdir -p "$RT"
  tar -xzf "$T" -C "$RT"
  "$PY" -m pip install -q --no-warn-script-location --no-compile -r requirements.txt
fi

if [ ! -f "$RT/.clean" ]; then
  echo "== Trim runtime"
  P="$RT/python"
  SP="$P/lib/python3.12/site-packages"
  "$PY" -m pip uninstall -q -y pip 2>/dev/null || true
  # only the interpreter binary is needed; symlinks/scripts would carry absolute build paths into the app
  find "$P/bin" -mindepth 1 ! -name python3.12 -exec rm -rf {} +
  find "$P" -type l -delete
  rm -rf "$P"/lib/python3.12/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3} "$P"/lib/{tcl,tk,itcl,thread}* \
         "$P"/lib/libtcl* "$P"/lib/libtk* "$P"/lib/pkgconfig "$P"/share "$P"/include
  find "$SP" -type d -name tests -prune -exec rm -rf {} +
  find "$P" -name '__pycache__' -type d -prune -exec rm -rf {} +
  # unchecked-hash: valid even though copying into the app resets source mtimes; -s/-p: no local paths inside
  "$PY" -B -m compileall -f -q -j 0 --invalidation-mode unchecked-hash -s "$P" -p /HairSwap/python "$P/lib/python3.12" >/dev/null || true
  touch "$RT/.clean"
fi

echo "== Models"
./scripts/fetch_models.sh models

echo "== Engine check with the bundled runtime"
NUMBA_CACHE_DIR="$ROOT/build/numba-check" MPLBACKEND=Agg \
  "$PY" -I -B -c "import sys; sys.path.insert(0, 'engine'); import core, pipeline; m = core.Models(); m.warmup(); print('engine ok')"
# JIT caches are tied to the build path; the app keeps its own in ~/Library/Application Support/Hair Swap
find "$RT/python" \( -name '*.nbi' -o -name '*.nbc' \) -delete

echo "== App"
cd app
[ -d node_modules ] || npm ci --no-audit --no-fund
node tools/package.mjs --bundle
cd "$ROOT"
APP="dist/release/Hair Swap-darwin-arm64/Hair Swap.app"
rm -f dist/Hair-Swap-mac-arm64.zip
ditto -c -k --sequesterRsrc --keepParent "$APP" dist/Hair-Swap-mac-arm64.zip
du -sh "$APP" dist/Hair-Swap-mac-arm64.zip
echo "Upload dist/Hair-Swap-mac-arm64.zip to a GitHub release."
