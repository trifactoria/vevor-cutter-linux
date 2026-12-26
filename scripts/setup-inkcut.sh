#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv-inkcut"

cd "$ROOT"

command -v uv >/dev/null || {
  echo "uv required"
  exit 1
}

uv python install 3.12

rm -rf "$VENV"
uv venv "$VENV" --python 3.12

# PyQt5 is pinned: PyQt5 5.15.12 segfaults while creating the
# QApplication (in QLibraryInfo, before any window opens), so Inkcut
# never starts. 5.15.11 works. Found 2026-12-25 on Ubuntu, Python 3.12.
uv pip install --python "$VENV/bin/python" \
  inkcut==2.1.7 \
  PyQt5==5.15.11

echo
echo "Inkcut installed at:"
"$VENV/bin/python" -c "import inkcut; print(inkcut.__file__)"

echo
echo "Run with:"
echo "  $VENV/bin/inkcut"
