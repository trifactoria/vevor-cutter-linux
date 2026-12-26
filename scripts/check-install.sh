#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# --no-hardware: skip building/installing vevor-cut into ~/.local/bin and
# skip the USB scan (which opens the cutter's USB device). Used by
# scripts/check-inkcut-patch.sh and by anyone checking without a cutter.
SKIP_HARDWARE=0
for arg in "$@"; do
  case "$arg" in
    --no-hardware) SKIP_HARDWARE=1 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

echo "== Repo =="
test -d "$ROOT/vevor-cut/src"
test -d "$ROOT/scripts"
test -d "$ROOT/test-svg"
echo "OK repo folders"

echo
echo "== Inkcut =="
test -x "$ROOT/.venv-inkcut/bin/inkcut"
"$ROOT/.venv-inkcut/bin/python" -c "import inkcut; print('OK inkcut:', inkcut.__file__)"

echo
echo "== Calibration =="
test -x "$ROOT/scripts/generate-calibration-sheets.py"
test -x "$ROOT/scripts/patch-inkcut-calibration.sh"
mapfile -t calibration_files < <(
  find "$ROOT/calibration-svg" -maxdepth 1 -type f -name '*.svg' -printf '%f\n' | sort
)
for calibration_file in "${calibration_files[@]}"; do
  [[ "$calibration_file" == "calibrate-cut1.svg" ]] \
    || [[ "$calibration_file" == "calibrate-cut2.svg" ]] \
    || [[ "$calibration_file" == "calibrate-cut3.svg" ]]
done
[[ " ${calibration_files[*]} " == *" calibrate-cut1.svg "* ]]
for calibration_svg in "$ROOT"/calibration-svg/*.svg; do
  ! grep -Eq '<(text|tspan)([[:space:]]|>)' "$calibration_svg"
done
test -f "$ROOT/calibration-hpgl/calibrate-cut1.hpgl"
for module in \
  calibration.py \
  calibration_controller.py \
  calibration_geometry.py \
  calibration_math.py \
  calibration_settings.py \
  calibration_state.py \
  calibration_wizard.py
do
  test -f \
    "$ROOT/.venv-inkcut/lib/python3.12/site-packages/inkcut/device/$module"
done
grep -q "id = 'inkcut.device.calibrate'" \
  "$ROOT/.venv-inkcut/lib/python3.12/site-packages/inkcut/device/manifest.enaml"
grep -q "command = 'inkcut.device.calibrate'" \
  "$ROOT/.venv-inkcut/lib/python3.12/site-packages/inkcut/device/manifest.enaml"
grep -q "vevor-linux-cutter active calibration profile scale" \
  "$ROOT/.venv-inkcut/lib/python3.12/site-packages/inkcut/device/plugin.py"
QT_QPA_PLATFORM=offscreen "$ROOT/.venv-inkcut/bin/python" - "$ROOT" <<'PY'
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

from enaml.qt import QtWidgets
from enaml.qt.QtGui import QPainterPath, QTransform
from inkcut.core.svg import QtSvgDoc
from inkcut.device.calibration import (
    BLADE_OFFSETS_MM,
    COARSE_OVERCUTS_MM,
    CONSERVATIVE_OVERCUT_MM,
    generate_calibration_cut,
)
from inkcut.device.calibration_math import (
    calculate_scale,
    combine_scale,
    linear_sweep_values,
    refined_values,
    resolve_cell,
    sweep_cells,
)
from inkcut.device.calibration_controller import apply_profile_scale_to_device
from inkcut.device.calibration_settings import (
    CalibrationProfile,
    CalibrationSettings,
)
from inkcut.device.calibration_state import CalibrationPass, CalibrationSession
from inkcut.device.calibration_wizard import (
    CalibrationWizard,
    qt_parent_from_workbench_window,
)
from inkcut.device.plugin import Device, DeviceConfig, DevicePlugin

root = Path(sys.argv[1])
path = root / "calibration-svg" / "calibrate-cut1.svg"
bounds = QtSvgDoc(str(path)).boundingRect()
mm_per_px = 1 / 3.5433070866
width_mm = bounds.width() * mm_per_px
height_mm = bounds.height() * mm_per_px
if abs(width_mm - 100) > 1e-6 or abs(height_mm - 100) > 1e-6:
    raise SystemExit(
        f"Calibration SVG parsed at {width_mm:.6f} mm x {height_mm:.6f} mm"
    )

xml = ET.parse(path).getroot()
ns = {"svg": "http://www.w3.org/2000/svg"}
cells = xml.findall(".//svg:path[@data-blade-offset-mm]", ns)
if len(cells) != 25:
    raise SystemExit(f"Expected 25 calibration cells, found {len(cells)}")
if (
    len(BLADE_OFFSETS_MM) != 25
    or BLADE_OFFSETS_MM[0] != 0.0
    or BLADE_OFFSETS_MM[-1] != 0.5
    or len(set(BLADE_OFFSETS_MM)) != 25
):
    raise SystemExit("Unexpected blade-offset row mapping")
if (
    len(COARSE_OVERCUTS_MM) != 25
    or COARSE_OVERCUTS_MM[0] != 0.0
    or COARSE_OVERCUTS_MM[-1] != 1.0
    or len(set(COARSE_OVERCUTS_MM)) != 25
):
    raise SystemExit("Unexpected overcut column mapping")
if len({
    float(cell.get("data-blade-offset-mm"))
    for cell in cells
}) != 25:
    raise SystemExit("Cut 1 must use 25 unique blade-offset values")
if {
    float(cell.get("data-overcut-mm"))
    for cell in cells
} != {CONSERVATIVE_OVERCUT_MM}:
    raise SystemExit("Cut 1 must keep overcut fixed")
for index, expected in enumerate((23, 41, 59, 77), start=1):
    if xml.find(f".//svg:path[@id='grid-column-{index}']", ns) is None:
        raise SystemExit(f"Missing grid column at {expected} mm")
    if xml.find(f".//svg:path[@id='grid-row-{index}']", ns) is None:
        raise SystemExit(f"Missing grid row at {expected} mm")

outer = xml.find(".//svg:path[@id='outer-100mm-box']", ns)
if outer.get("d") != "M 0 0 L 100 0 L 100 100 L 0 100 L 0 0":
    raise SystemExit("Cut 1 outer box is not exactly 100 mm x 100 mm")
if (
    xml.find(".//svg:path[@id='x-axis-marker']", ns) is not None
    or xml.find(".//svg:path[@id='y-axis-marker']", ns) is not None
):
    raise SystemExit("Calibration artwork must not contain machine-axis labels")

hpgl = (root / "calibration-hpgl" / "calibrate-cut1.hpgl").read_text()
if not hpgl.startswith("IN;") or "PU0,0;" not in hpgl:
    raise SystemExit("Cut 1 HPGL is incomplete")

if round(calculate_scale(101.5) * 100, 2) != 98.52:
    raise SystemExit("Calibration scale calculation failed")
selection = resolve_cell(
    2,
    2,
    (0.15, 0.20, 0.25, 0.30, 0.35),
    (0.00, 0.10, 0.20, 0.30, 0.40),
)
if selection.blade_offset != 0.25 or selection.overcut != 0.20:
    raise SystemExit("Calibration cell resolution failed")
if linear_sweep_values(0.0, 0.5) != BLADE_OFFSETS_MM:
    raise SystemExit("Blade-offset linear sweep calculation failed")
if linear_sweep_values(0.0, 1.0) != COARSE_OVERCUTS_MM:
    raise SystemExit("Overcut linear sweep calculation failed")
if refined_values(0.25, 0.01) != (0.23, 0.24, 0.25, 0.26, 0.27):
    raise SystemExit("Blade-offset refinement calculation failed")
if refined_values(0.20, 0.02) != (0.16, 0.18, 0.20, 0.22, 0.24):
    raise SystemExit("Overcut refinement calculation failed")
if round(combine_scale(100 / 101.5, 100.4), 8) != round(
    (100 / 101.5) * (100 / 100.4), 8
):
    raise SystemExit("Combined scale calculation failed")
required_pass_fields = {
    "pass_number", "offset_values", "overcut_values",
    "applied_x_scale", "applied_y_scale", "measured_x", "measured_y",
    "selected_row", "selected_col", "cell_values",
}
if not required_pass_fields <= CalibrationPass.__dataclass_fields__.keys():
    raise SystemExit("Calibration pass state is incomplete")
session = CalibrationSession(
    cuts={
        number: CalibrationPass(
            pass_number=number,
            offset_values=(0.25,) * 5,
            overcut_values=(0.20,) * 5,
            measured_x=100,
            measured_y=100,
            selected_row=2,
            selected_col=2,
        )
        for number in (1, 2, 3)
    }
)
if not session.complete:
    raise SystemExit("Three-cut calibration session did not complete")
if not DevicePlugin.members()["calibration"].metadata.get("config"):
    raise SystemExit("Calibration settings are not persisted by Inkcut")
settings = CalibrationSettings()
profile = settings.ensure_active_profile("Test Cutter")
required_profile_fields = {
    "name", "machine_model", "tool_type", "material",
    "blade_type_or_notes", "blade_offset_enabled", "blade_offset_mm",
    "overcut_enabled", "overcut_mm", "x_scale", "y_scale", "notes",
    "created_at", "updated_at", "last_calibrated_at",
}
if not required_profile_fields <= CalibrationProfile.members().keys():
    raise SystemExit("Calibration profile model is incomplete")
if settings.active_profile() is not profile:
    raise SystemExit("Active calibration profile was not retained")
if CalibrationWizard is None:
    raise SystemExit("Calibration wizard could not be imported")

device = Device(config=DeviceConfig())
scale_plugin = SimpleNamespace(device=device)
filters_before = device.filters[:]
if not apply_profile_scale_to_device(
    scale_plugin,
    0.98969,
    0.98765,
    profile_name="Acceptance Test",
):
    raise SystemExit("Normal-job calibration scale was not applied")
if list(device.config.scale) != [0.98969, 0.98765]:
    raise SystemExit("Profile scale was not stored on the Inkcut device")
if device.filters != filters_before:
    raise SystemExit("Applying X/Y scale changed device filters")

class ScaleTestJob:
    info = SimpleNamespace(speed=0)
    feed_to_end = False

    def create(self, swap_xy=False, scale=None):
        path = QPainterPath()
        path.addRect(0, -540, 540, 540)  # 6 inches at Inkcut's 90 px/in.
        return QTransform.fromScale(*scale).map(path)

scaled_job = device.init(ScaleTestJob())
if abs(scaled_job.boundingRect().width() - 540 * 0.98969) > 1e-6:
    raise SystemExit("x_scale did not apply to ordinary-job width")
if abs(scaled_job.boundingRect().height() - 540 * 0.98765) > 1e-6:
    raise SystemExit("y_scale did not apply to ordinary-job height")

from tempfile import TemporaryDirectory
with TemporaryDirectory() as temporary:
    standard_svg, _ = generate_calibration_cut(
        Path(temporary),
        pass_number=2,
        offset_values=(0.25,),
        overcut_values=COARSE_OVERCUTS_MM,
        cell_values=sweep_cells(
            COARSE_OVERCUTS_MM,
            sweep="overcut",
            fixed_value=0.25,
        ),
        applied_x_scale=0.9,
        applied_y_scale=0.8,
        shape_kind="closure",
    )
    standard_xml = ET.parse(standard_svg).getroot()
    standard_outer = standard_xml.find(
        ".//svg:path[@id='outer-100mm-box']",
        ns,
    )
    if standard_outer.get("d") != (
        "M 0 0 L 90 0 L 90 80 L 0 80 L 0 0"
    ):
        raise SystemExit("X/width and Y/height scale were swapped")
    standard_cells = standard_xml.findall(
        ".//svg:path[@data-overcut-mm]",
        ns,
    )
    if len({cell.get("data-overcut-mm") for cell in standard_cells}) != 25:
        raise SystemExit("Cut 2 must use 25 unique overcut values")

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
qt_widget = QtWidgets.QWidget()

class Proxy:
    widget = qt_widget

class WorkbenchWindow:
    proxy = Proxy()

class UnresolvedWorkbenchWindow:
    proxy = None

if qt_parent_from_workbench_window(WorkbenchWindow()) is not qt_widget:
    raise SystemExit("Calibration wizard did not resolve the Qt parent")
if qt_parent_from_workbench_window(UnresolvedWorkbenchWindow()) is not None:
    raise SystemExit("Calibration wizard parent fallback is not None")

print(
    "OK calibration: profiles, ordinary-job X/Y scale, three-cut state, "
    "5x5 SVG, preprocessed HPGL"
)
PY

echo
echo "== vevor-cut source =="
test -f "$ROOT/vevor-cut/src/vevor-cut.c"
echo "OK source exists"

if [[ "$SKIP_HARDWARE" == 1 ]]; then
  echo
  echo "Skipped vevor-cut build/install and USB scan (--no-hardware)."
  echo
  echo "All basic checks completed."
  exit 0
fi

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
