#!/usr/bin/env bash
# Check that the Inkcut patches still apply to a fresh pip install of
# Inkcut 2.1.7, without touching this checkout's .venv-inkcut, ~/.local/bin
# or the cutter.
#
# It copies the repo into a temporary folder, makes a throwaway
# .venv-inkcut there, applies both patch scripts twice (to check they are
# safe to rerun), imports every patched module, generates Cut 1 and runs
# check-install.sh --no-hardware. The temporary folder is removed at the
# end unless KEEP=1 is set.
#
# Needs: uv, network access to PyPI. No sudo. Never opens the USB device.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/vevor-inkcut-check.XXXXXX")"
cleanup() {
  if [[ "${KEEP:-0}" == 1 ]]; then
    echo "Kept: $WORK"
  else
    rm -rf "$WORK"
  fi
}
trap cleanup EXIT

command -v uv >/dev/null || { echo "uv required"; exit 1; }

echo "== Copy repo to $WORK/repo =="
mkdir -p "$WORK/repo"
tar -C "$ROOT" \
  --exclude=./.git --exclude=./.venv-inkcut --exclude=./output \
  --exclude='__pycache__' -cf - . | tar -C "$WORK/repo" -xf -
REPO="$WORK/repo"
VENV="$REPO/.venv-inkcut"

echo "== Throwaway Inkcut 2.1.7 venv =="
uv venv "$VENV" --python 3.12 -q
# Same pins as scripts/setup-inkcut.sh (PyQt5 5.15.12 crashes on start).
PYQT5_SPEC="$(grep -o 'PyQt5==[0-9.]*' "$ROOT/scripts/setup-inkcut.sh")"
uv pip install -q --python "$VENV/bin/python" inkcut==2.1.7 "$PYQT5_SPEC"
uv pip list --python "$VENV/bin/python" 2>/dev/null \
  | grep -Ei '^(inkcut|enaml|atom|pyqt5|twisted|numpy) ' || true

echo "== Apply patches (twice) =="
for _ in 1 2; do
  bash "$REPO/scripts/patch-inkcut-vevor-transport.sh"
  bash "$REPO/scripts/patch-inkcut-calibration.sh"
done
test "$(grep -c 'plugins.append(VevorManifest)' \
  "$VENV/lib/python3.12/site-packages/inkcut/device/plugin.py")" = 1
test "$(grep -c 'calibration = Instance(CalibrationSettings' \
  "$VENV/lib/python3.12/site-packages/inkcut/device/plugin.py")" = 1
echo "OK patches applied once each after two runs"

echo "== Import patched modules =="
QT_QPA_PLATFORM=offscreen "$VENV/bin/python" - <<'PY'
import enaml
with enaml.imports():
    import inkcut.device.manifest  # noqa: F401  (patched Calibrate command)
    import inkcut.device.transports.vevor.manifest  # noqa: F401
import inkcut.device.plugin  # noqa: F401  (patched DevicePlugin)
from inkcut.device import (  # noqa: F401
    calibration,
    calibration_controller,
    calibration_geometry,
    calibration_math,
    calibration_settings,
    calibration_state,
    calibration_wizard,
)
from inkcut.device.transports.vevor.plugin import VevorTransport  # noqa: F401
print("OK imports")
PY

echo "== Generate Cut 1 in the copy =="
QT_QPA_PLATFORM=offscreen "$REPO/scripts/generate-calibration-sheets.py" | tail -2
cmp "$REPO/calibration-hpgl/calibrate-cut1.hpgl" \
  "$ROOT/calibration-hpgl/calibrate-cut1.hpgl"
echo "OK generated Cut 1 HPGL matches the committed file"

echo "== check-install.sh --no-hardware =="
QT_QPA_PLATFORM=offscreen bash "$REPO/scripts/check-install.sh" --no-hardware

echo
echo "== Start patched Inkcut headless for 15 s (temporary HOME) =="
# A fresh HOME means no saved device, so nothing tries to connect to the
# cutter; the user's real ~/.config/inkcut is not read or written.
mkdir -p "$WORK/home"
set +e
HOME="$WORK/home" QT_QPA_PLATFORM=offscreen \
  timeout 15 "$VENV/bin/inkcut" > "$WORK/inkcut-start.log" 2>&1
rc=$?
set -e
if [[ $rc == 124 ]]; then
  echo "OK Inkcut was still running after 15 s"
else
  echo "Inkcut exited early (rc=$rc):"
  tail -20 "$WORK/inkcut-start.log"
  exit 1
fi
