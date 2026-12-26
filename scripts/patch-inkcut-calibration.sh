#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv-inkcut"
MANIFEST="$VENV/lib/python3.12/site-packages/inkcut/device/manifest.enaml"
DEVICE_PLUGIN="$VENV/lib/python3.12/site-packages/inkcut/device/plugin.py"
MODULE_SOURCE_DIR="$ROOT/inkcut-patches/device"
MODULE_DEST_DIR="$VENV/lib/python3.12/site-packages/inkcut/device"
MODULES=(
  calibration.py
  calibration_controller.py
  calibration_geometry.py
  calibration_math.py
  calibration_settings.py
  calibration_state.py
  calibration_wizard.py
)

test -f "$MANIFEST" || {
  echo "Inkcut device manifest not found: $MANIFEST"
  echo "Run scripts/setup-inkcut.sh first."
  exit 1
}

test -f "$DEVICE_PLUGIN" || {
  echo "Inkcut device plugin not found: $DEVICE_PLUGIN"
  exit 1
}

for module in "${MODULES[@]}"; do
  test -f "$MODULE_SOURCE_DIR/$module" || {
    echo "Calibration module source not found: $MODULE_SOURCE_DIR/$module"
    exit 1
  }
done

if [[ ! -f "$MANIFEST.calibration.bak" ]]; then
  cp "$MANIFEST" "$MANIFEST.calibration.bak"
fi

if [[ ! -f "$DEVICE_PLUGIN.calibration.bak" ]]; then
  cp "$DEVICE_PLUGIN" "$DEVICE_PLUGIN.calibration.bak"
fi

for module in "${MODULES[@]}"; do
  install -m 0644 "$MODULE_SOURCE_DIR/$module" "$MODULE_DEST_DIR/$module"
done

"$VENV/bin/python" - "$ROOT" "$MANIFEST" "$DEVICE_PLUGIN" <<'PY'
from pathlib import Path
import re
import sys

repo_root = Path(sys.argv[1]).resolve()
manifest = Path(sys.argv[2])
device_plugin = Path(sys.argv[3])
source = manifest.read_text(encoding="utf-8")

handler_marker = "# vevor-linux-cutter calibration command"
handler = f'''

{handler_marker}
CALIBRATION_REPO_ROOT = Path({str(repo_root)!r})


def device_calibrate(event):
    try:
        from .calibration_wizard import show_calibration_wizard
        show_calibration_wizard(event.workbench, CALIBRATION_REPO_ROOT)
    except Exception as error:
        event.workbench.message_critical(
            QApplication.translate("device", "Calibration wizard failed"),
            QApplication.translate(
                "device",
                "Could not open the calibration wizard.\\n\\n{{}}".format(error),
            ),
        )
'''
anchor = "\ndef device_setup(event):\n"
if anchor not in source:
    raise SystemExit("Could not find device_setup() in Inkcut device manifest")
if handler_marker in source:
    source, replacements = re.subn(
        r"\n\n# vevor-linux-cutter calibration command.*?(?=\ndef device_setup)",
        lambda match: handler.rstrip() + "\n",
        source,
        count=1,
        flags=re.DOTALL,
    )
    if replacements != 1:
        raise SystemExit("Could not update existing calibration command")
else:
    source = source.replace(anchor, handler + anchor, 1)

# Refresh the baked-in absolute path whenever the patch is rerun, so moving or
# recloning the repository does not leave Inkcut pointing at the old checkout.
root_assignment = f"CALIBRATION_REPO_ROOT = Path({str(repo_root)!r})"
source, replacements = re.subn(
    r"^CALIBRATION_REPO_ROOT = Path\(.*\)$",
    root_assignment,
    source,
    count=1,
    flags=re.MULTILINE,
)
if replacements != 1:
    raise SystemExit("Could not set the calibration repository path")

if "from pathlib import Path" not in source:
    import_anchor = "import traceback\n"
    if import_anchor not in source:
        raise SystemExit("Could not find import block in Inkcut device manifest")
    source = source.replace(import_anchor, import_anchor + "from pathlib import Path\n", 1)

command_id = "id = 'inkcut.device.calibrate'"
if command_id not in source:
    anchor = """        Command:
            id = 'inkcut.device.submit'
            handler = job_start
"""
    replacement = anchor + """        Command:
            id = 'inkcut.device.calibrate'
            handler = device_calibrate
"""
    if anchor not in source:
        raise SystemExit("Could not find device command extension in Inkcut manifest")
    source = source.replace(anchor, replacement, 1)

action_command = "command = 'inkcut.device.calibrate'"
if action_command not in source:
    anchor = """        ActionItem:
            path = '/device/send'
"""
    action = """        ActionItem:
            path = '/device/calibrate'
            label = QApplication.translate("device", "Calibrate...")
            after = 'setup'
            before = 'send'
            command = 'inkcut.device.calibrate'
            icon = menu_icon('chart_curve')

"""
    if anchor not in source:
        raise SystemExit("Could not find Device menu actions in Inkcut manifest")
    source = source.replace(anchor, action + anchor, 1)

source = source.replace(
    """            after = 'setup'
            command = 'inkcut.device.calibrate'
""",
    """            after = 'setup'
            before = 'send'
            command = 'inkcut.device.calibrate'
""",
    1,
)

manifest.write_text(source, encoding="utf-8")

plugin_source = device_plugin.read_text(encoding="utf-8")
settings_import = "from .calibration_settings import CalibrationSettings\n"
if settings_import not in plugin_source:
    import_anchor = "from . import extensions\n"
    if import_anchor not in plugin_source:
        raise SystemExit("Could not find Inkcut device plugin import block")
    plugin_source = plugin_source.replace(
        import_anchor,
        import_anchor + settings_import,
        1,
    )

settings_member = (
    "    #: Calibration wizard values persisted by Inkcut\n"
    "    calibration = Instance(CalibrationSettings, ()).tag(config=True)\n\n"
)
if "calibration = Instance(CalibrationSettings" not in plugin_source:
    member_anchor = "    #: Protocols registered in the system\n"
    if member_anchor not in plugin_source:
        raise SystemExit("Could not find DevicePlugin member block")
    plugin_source = plugin_source.replace(
        member_anchor,
        settings_member + member_anchor,
        1,
    )

startup_marker = "# vevor-linux-cutter active calibration profile scale"
if startup_marker not in plugin_source:
    startup_anchor = """        #: Restore state after plugins are loaded
        super(DevicePlugin, self).start()
"""
    startup_replacement = startup_anchor + f"""

        {startup_marker}
        try:
            from .calibration_controller import restore_active_profile_scale
            restore_active_profile_scale(self)
        except Exception:
            log.warning(
                "Could not restore active calibration profile scale: {{}}"
                .format(traceback.format_exc())
            )
"""
    if startup_anchor not in plugin_source:
        raise SystemExit("Could not find DevicePlugin.start() restore block")
    plugin_source = plugin_source.replace(
        startup_anchor,
        startup_replacement,
        1,
    )

device_plugin.write_text(plugin_source, encoding="utf-8")
PY

echo "Installed Inkcut calibration wizard."
echo "Restart Inkcut, then choose Device -> Calibrate..."
