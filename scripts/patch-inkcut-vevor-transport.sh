#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INK="$ROOT/.venv-inkcut/lib/python3.12/site-packages/inkcut"
TRANSPORT_DIR="$INK/device/transports/vevor"
DEVICE_PLUGIN="$INK/device/plugin.py"

test -d "$INK" || {
  echo "Inkcut package not found: $INK"
  exit 1
}

mkdir -p "$TRANSPORT_DIR"

cat > "$TRANSPORT_DIR/__init__.py" <<'PY'
PY

cat > "$TRANSPORT_DIR/plugin.py" <<'PY'
# Patched in by vevor-linux-cutter
import os
import tempfile
import subprocess

from atom.atom import set_default
from atom.api import Instance, Str, Bool
from inkcut.core.api import Model, log
from inkcut.device.plugin import DeviceTransport


class VevorConfig(Model):
    command = Str("vevor-cut").tag(config=True)
    extra_args = Str("--force").tag(config=True)
    keep_file = Bool(True).tag(config=True)
    directory = Str().tag(config=True)

    def _default_directory(self):
        return os.environ.get("INKCUT_OUTPUT_DIR", tempfile.gettempdir())


class VevorTransport(DeviceTransport):
    config = Instance(VevorConfig, ()).tag(config=True)
    always_spools = set_default(True)

    file = Instance(object)
    path = Str()

    def _default_path(self):
        protocol = str(self.protocol.declaration.id).lower()
        fd, path = tempfile.mkstemp(
            prefix="inkcut-vevor-",
            suffix="." + protocol,
            dir=self.config.directory or tempfile.gettempdir(),
        )
        os.close(fd)
        return path

    def connect(self):
        directory = self.config.directory or tempfile.gettempdir()
        os.makedirs(directory, exist_ok=True)

        self.path = self._default_path()
        log.debug("-- VEVOR USB | Spooling HPGL to '{}'".format(self.path))

        self.file = open(self.path, "wb")
        self.connected = True
        self.protocol.transport = self
        self.protocol.connection_made()

    def write(self, data):
        log.debug("-> VEVOR USB | {}".format(data))
        if hasattr(data, "encode"):
            data = data.encode()
        self.file.write(data)

    def read(self, size=None):
        return ""

    def disconnect(self):
        log.debug("-- VEVOR USB | Closing spool '{}'".format(self.path))
        self.connected = False
        self.protocol.connection_lost()

        if self.file:
            self.file.close()
            self.file = None

        cmd = self.config.command.strip() or "vevor-cut"
        args = [cmd]

        extra = self.config.extra_args.strip()
        if extra:
            args.extend(extra.split())

        args.append(self.path)

        log.info("-- VEVOR USB | Running: {}".format(" ".join(args)))

        try:
            subprocess.run(args, check=True)
            log.info("-- VEVOR USB | Send complete")
        except Exception as e:
            log.error("-- VEVOR USB | Send failed: {}".format(e))
            raise
        finally:
            if not self.config.keep_file:
                try:
                    os.remove(self.path)
                except OSError:
                    pass

    def __repr__(self):
        return "VEVOR USB"
PY

cat > "$TRANSPORT_DIR/settings.enaml" <<'PY'
# -*- coding: utf-8 -*-
from os.path import exists
from enaml.layout.api import hbox
from enaml.qt.QtWidgets import QApplication
from enaml.widgets.api import Container, Form, Label, Field, PushButton, FileDialogEx, CheckBox

enamldef VevorSettingsView(Container):
    attr model
    padding = 0

    Form:
        Label:
            text = QApplication.translate("vevor", "Command")
        Field:
            text := model.command

        Label:
            text = QApplication.translate("vevor", "Extra args")
        Field:
            text := model.extra_args

        Label:
            text = QApplication.translate("vevor", "Spool directory")
        Container:
            constraints = [hbox(field, browse)]
            Field: field:
                text := model.directory
            PushButton: browse:
                text = QApplication.translate("vevor", "Browse")
                clicked ::
                    path = FileDialogEx.get_existing_directory(
                        self, current_path=model.directory
                    )
                    if exists(path):
                        model.directory = path

        Label:
            text = QApplication.translate("vevor", "Keep HPGL file")
        CheckBox:
            checked := model.keep_file
PY

cat > "$TRANSPORT_DIR/manifest.enaml" <<'PY'
# -*- coding: utf-8 -*-
import enaml
from enaml.workbench.api import Extension
from enaml.workbench.plugin_manifest import PluginManifest
from inkcut.device.extensions import DeviceTransport, DEVICE_TRANSPORT_POINT

def transport_factory(driver, declaration, protocol):
    from .plugin import VevorTransport, VevorConfig
    config = VevorConfig(**driver.get_connection_config('vevor'))
    return VevorTransport(declaration=declaration, protocol=protocol, config=config)

def config_view_factory():
    with enaml.imports():
        from .settings import VevorSettingsView
    return VevorSettingsView

enamldef VevorManifest(PluginManifest):
    id = 'inkcut.device.transport.vevor'
    Extension:
        id = 'transports'
        point = DEVICE_TRANSPORT_POINT

        DeviceTransport:
            id = 'vevor'
            name = 'VEVOR USB'
            factory = transport_factory
            config_view = config_view_factory
PY

cp "$DEVICE_PLUGIN" "$DEVICE_PLUGIN.vevor.bak"

python3 - <<PY
from pathlib import Path

p = Path("$DEVICE_PLUGIN")
s = p.read_text()

import_line = "            from .transports.disk.manifest import FileManifest\\n"
new_import = import_line + "            from .transports.vevor.manifest import VevorManifest\\n"
if "VevorManifest" not in s:
    s = s.replace(import_line, new_import)

append_line = "            plugins.append(FileManifest)\\n"
new_append = append_line + "            plugins.append(VevorManifest)\\n"
if "plugins.append(VevorManifest)" not in s:
    s = s.replace(append_line, new_append)

p.write_text(s)
PY

echo "Installed Inkcut VEVOR USB transport."
echo "Restart Inkcut, then choose Connection -> VEVOR USB."
