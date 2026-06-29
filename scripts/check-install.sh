#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "== Repo =="
test -d "$ROOT/vevor-cut/src"
test -d "$ROOT/scripts"
test -d "$ROOT/test-svg"
test -d "$ROOT/calibration"
echo "OK repo folders"

echo
echo "== Inkcut =="
test -x "$ROOT/.venv-inkcut/bin/inkcut"
"$ROOT/.venv-inkcut/bin/python" -c "import inkcut; print('OK inkcut:', inkcut.__file__)"

echo
echo "== vevor-cut source =="
test -f "$ROOT/vevor-cut/src/vevor-cut.c"
echo "OK source exists"

echo
echo "== Build vevor-cut =="
"$ROOT/scripts/build-vevor-cut.sh"
test -x "$HOME/.local/bin/vevor-cut"
"$HOME/.local/bin/vevor-cut" || true

echo
echo "== udev config =="
test -f "$ROOT/config/cutters.conf"
test -x "$ROOT/scripts/setup-udev.sh"
echo "OK udev files exist"

echo
echo "== USB cutter info =="
if lsusb | grep -qi '0483:5750'; then
  "$HOME/.local/bin/vevor-cut" --info || true
else
  echo "Cutter not plugged in or not powered on."
fi

echo
echo "All basic checks completed."
