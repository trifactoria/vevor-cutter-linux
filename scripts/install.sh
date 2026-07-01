#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "== Installing system dependencies =="
sudo apt update
sudo apt install -y build-essential libusb-1.0-0-dev git usbutils

echo
echo "== Setting up Inkcut =="
./scripts/setup-inkcut.sh

echo
echo "== Building vevor-cut =="
./scripts/build-vevor-cut.sh

echo
echo "== Installing udev rules =="
./scripts/setup-udev.sh

echo
echo "== Patching Inkcut VEVOR transport =="
./scripts/patch-inkcut-vevor-transport.sh

echo
echo "== Patching Inkcut calibration command =="
./scripts/patch-inkcut-calibration.sh

echo
echo "== Generating coarse calibration job =="
./scripts/generate-calibration-sheets.py

echo
echo "== Generating test SVGs =="
./scripts/generate-test-svgs.py

echo
echo "== Checking install =="
./scripts/check-install.sh

echo
echo "Install complete."
echo "Power-cycle/replug the cutter if needed."
echo "Run Inkcut with:"
echo "  $ROOT/.venv-inkcut/bin/inkcut"
echo
echo "Recommended first calibration:"
echo "  Inkcut blade offset: 0.28 mm"
echo "  Cutoff angle: 5.00"
