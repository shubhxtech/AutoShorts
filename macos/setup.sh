#!/bin/bash
# First-launch installer for the AutoShorts engine (called by the app).
#   setup.sh <bundled backend dir> <runtime dir>
set -euo pipefail
SRC="$1"
RUNTIME="$2"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/miniforge3/bin:$HOME/.local/bin:$PATH"

echo "→ Checking for Python 3.11 or 3.12"
PY=""
for c in python3.12 python3.11 python3; do      # not 3.13: some of the voice libraries don't install on it
  if command -v "$c" >/dev/null 2>&1; then
    v=$("$c" -c 'import sys;print(sys.version_info[0]*100+sys.version_info[1])')
    if [ "$v" -ge 311 ] && [ "$v" -le 312 ]; then PY=$(command -v "$c"); break; fi
  fi
done
if [ -z "$PY" ]; then
  if command -v brew >/dev/null 2>&1; then
    echo "→ Installing Python with Homebrew"; brew install python@3.12; PY=$(brew --prefix)/bin/python3.12
  else
    echo "✗ Python 3.12 is required. Install Homebrew (https://brew.sh) then run: brew install python@3.12 ffmpeg"; exit 1
  fi
fi
echo "  using $PY"

echo "→ Checking for ffmpeg"
if ! command -v ffmpeg >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then echo "→ Installing ffmpeg with Homebrew"; brew install ffmpeg
  else echo "✗ ffmpeg is required: brew install ffmpeg"; exit 1; fi
fi

mkdir -p "$RUNTIME"
if [ ! -x "$RUNTIME/venv/bin/python" ]; then
  echo "→ Creating the engine environment"
  "$PY" -m venv "$RUNTIME/venv"
fi
"$RUNTIME/venv/bin/python" -m pip install --upgrade pip >/dev/null
echo "→ Installing AutoShorts (this downloads the AI libraries once)"
rm -rf "$RUNTIME/src" && cp -R "$SRC" "$RUNTIME/src"
set +e
"$RUNTIME/venv/bin/pip" install --progress-bar off "$RUNTIME/src[faceless,mcp]" 2>&1 | grep -vE "^\s*(Requirement already|Using cached)"
status=${PIPESTATUS[0]}                 # pip's own result: grep's says nothing about whether the install worked
set -e
if [ "$status" -ne 0 ]; then
  echo "✗ Installing the AI libraries failed (details above). Check your internet connection and disk space, then open AutoShorts again."
  exit "$status"
fi
cp "$SRC/VERSION" "$RUNTIME/VERSION"
echo "✓ Engine installed"
