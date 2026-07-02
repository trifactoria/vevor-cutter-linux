# VEVOR Linux Cutter

Linux setup notes and helper tools for driving a VEVOR SK720T USB vinyl cutter from Inkcut/HPGL.

This repository is practical rather than polished: it contains a small native USB HPGL sender, setup scripts for an Inkcut virtual environment, udev rule generation for the cutter USB ID, and a patch script that adds a `VEVOR USB` transport to the local Inkcut install.

The code currently hard-codes the tested cutter USB ID:

```text
VID:PID 0483:5750
```

That ID is listed in [config/cutters.conf](config/cutters.conf). Other HPGL cutters may work conceptually, but this repository should not be treated as a generic cutter package yet.

## What Is Included

- `vevor-cut`: a C program that sends HPGL directly to the cutter with `libusb`.
- Inkcut setup: scripts that create `.venv-inkcut` and install `inkcut==2.1.7`.
- Inkcut patches: a `VEVOR USB` connection that spools HPGL to
  `vevor-cut`, plus a profile-aware three-cut `Device > Calibrate...` wizard.
- udev rule setup: installs permissions for the USB IDs in `config/cutters.conf`.
- Test SVGs: simple geometry and blade/detail test files under `test-svg/`.
- Calibration outputs: a generated preview under `calibration-svg/` and
  preprocessed cut data under `calibration-hpgl/`.

## Requirements

The scripts are written for apt-based Linux systems and were developed on Ubuntu. They assume:

- `bash`
- `sudo`
- `gcc`/build tools
- `libusb-1.0` development headers
- `usbutils` for `lsusb`
- `uv` for creating the Inkcut Python environment

Install the system packages:

```bash
sudo apt update
sudo apt install -y build-essential libusb-1.0-0-dev git usbutils
```

Install `uv` if it is not already available:

```bash
command -v uv || curl -LsSf https://astral.sh/uv/install.sh | sh
```

If the `uv` installer updates your shell startup files, open a new shell or source the file it prints before continuing.

## Quick Start

Clone the repository:

```bash
git clone https://github.com/trifactoria/vevor-cutter-linux.git
cd vevor-cutter-linux
```

Run the all-in-one setup script:

```bash
./scripts/install.sh
```

That script:

1. Installs apt dependencies.
2. Creates `.venv-inkcut` with Python 3.12.
3. Installs Inkcut 2.1.7 and PyQt5.
4. Builds and installs `vevor-cut` to `$HOME/.local/bin/vevor-cut`.
5. Installs udev rules from `config/cutters.conf`.
6. Patches the local Inkcut environment with the `VEVOR USB` transport.
7. Installs the calibration modules and `Device > Calibrate...` wizard.
8. Generates the coarse calibration SVG preview and preprocessed HPGL.
9. Regenerates the test SVGs.
10. Runs the install check script.

After udev rules are installed, unplug/replug or power-cycle the cutter.

Verify the setup:

```bash
./scripts/check-install.sh
```

The final line should be:

```text
All basic checks completed.
```

## Build Only

To build just the C sender:

```bash
./scripts/build-vevor-cut.sh
```

Equivalent manual command:

```bash
gcc -O2 -Wall vevor-cut/src/vevor-cut.c -o vevor-cut/vevor-cut -lusb-1.0
mkdir -p "$HOME/.local/bin"
cp vevor-cut/vevor-cut "$HOME/.local/bin/vevor-cut"
```

Make sure `$HOME/.local/bin` is in your `PATH` if you want to run `vevor-cut` without the full path.

## Inkcut Setup

To set up only Inkcut:

```bash
./scripts/setup-inkcut.sh
```

Run Inkcut with:

```bash
.venv-inkcut/bin/inkcut
```

To apply only the local VEVOR transport patch:

```bash
./scripts/patch-inkcut-vevor-transport.sh
```

Restart Inkcut after patching. In the device connection settings, choose `VEVOR USB`. The transport writes HPGL to a temporary spool file and then runs:

```bash
vevor-cut --force /path/to/spooled-file.hpgl
```

By default the patched transport keeps the spooled HPGL file. You can change the command, extra arguments, spool directory, and keep-file option in the transport settings.

To apply only the calibration menu patch:

```bash
./scripts/patch-inkcut-calibration.sh
```

This patches the Inkcut package installed under `.venv-inkcut/`. Restart
Inkcut, then choose `Device > Calibrate...`. The wizard generates/opens the
coarse and refined cuts, calculates scale from both measurements, accepts
clicked best cells, and stores/applies the final values. Sending uses Inkcut's
normal approval flow; the wizard never silently starts a cut.

## udev Setup

To install only the USB permission rules:

```bash
./scripts/setup-udev.sh
```

This writes:

```text
/etc/udev/rules.d/99-vevor-linux-cutter.rules
```

The generated rules are based on `config/cutters.conf`.

Check whether the cutter is visible on USB:

```bash
lsusb | grep -i '0483:5750'
```

## Using vevor-cut

Display USB information:

```bash
vevor-cut --info
```

This scans USB devices and reports the known supported cutter ID, plus any likely USB printer-class cutter devices. The output includes VID:PID, bus/address, manufacturer/product strings when available, interface, detected bulk OUT endpoint, kernel driver status, and whether the known device looks ready for libusb sending.

Cut a built-in 1/4 inch square at the current origin:

```bash
vevor-cut --test
```

Send an HPGL file:

```bash
vevor-cut file.hpgl
```

Preview validation and payload size without sending:

```bash
vevor-cut --dry-run file.hpgl
```

Show the startup/trailer commands that would be added:

```bash
vevor-cut --debug file.hpgl
```

Write a repaired HPGL payload to a new file:

```bash
vevor-cut --fix input.hpgl
```

That writes `input-fixed.hpgl`. You can also choose the output path:

```bash
vevor-cut --fix input.hpgl output.hpgl
```

Skip interactive safety prompts:

```bash
vevor-cut --force file.hpgl
```

Print transmitted bytes while sending:

```bash
vevor-cut --verbose file.hpgl
```

`vevor-cut` performs only simple HPGL checks and wrapping:

- warns if the file does not start with `IN;` or the program's known startup prelude
- warns if the file does not contain both `PU` and `PD`
- warns if no `PU0,0;` appears near the end
- strips trailing `IN;` and `SP0;` before appending its return-to-origin trailer
- sends the final payload over USB endpoint `0x02` in 16-byte chunks

It does not parse or fully validate all HPGL.

## Test SVGs

The `test-svg/` directory contains simple files for communication and cutter calibration checks:

- `01-quarter-inch-square.svg`
- `02-blade-offset-basic.svg`
- `03-tiny-detail-test.svg`

Regenerate them with:

```bash
./scripts/generate-test-svgs.py
```

Open these in Inkcut and use conservative cutter settings for the first cuts.

## Calibration

Generate the first calibration preview and HPGL:

```bash
./scripts/generate-calibration-sheets.py
```

The generated files are:

- `calibration-svg/calibrate-cut1.svg`: a text-free 100 mm × 100 mm preview
  containing a 5×5 grid of 18 mm cells and one bold outlined V per cell.
- `calibration-hpgl/calibrate-cut1.hpgl`: the corresponding HPGL with each
  V already preprocessed for its row's blade offset.

Rows use blade offsets `0.15`, `0.20`, `0.25`, `0.30`, and `0.35` mm.
Columns are repeated samples with overcut fixed at `0.05 mm`. The generator
prints the mapping every time it runs.

`Device > Calibrate...` opens a profile-aware three-cut wizard:

1. Cut 1 sweeps blade offset and calculates scale from the measured 100 mm
   box.
2. Cut 2 fixes the selected blade offset, sweeps overcut, and verifies scale.
3. Cut 3 fine-tunes both values and performs a final scale verification.

Calibration uses standard graphics coordinates: X is horizontal width and Y is
vertical height. The wizard asks for measured width and height and never swaps
them. Physical cutter motor mechanics remain a transport/driver concern.

Profiles associate calibration with a machine, tool, material, and blade/tool
notes. Pen profiles skip blade offset and overcut and calibrate only X/Y scale.
At completion, values can be saved to the active profile, saved as a new
profile, or applied for the current session only. Saved X/Y values update
Inkcut's normal device output scale, so they also correct ordinary SVG jobs
before HPGL is emitted.

The wizard does not cut automatically. Its send buttons invoke Inkcut's normal
send command and approval dialog. Calibration paths already contain per-cell
compensation, so the controller temporarily excludes ordinary Blade Offset and
Overcut filters for those sends and restores them afterward.

The exact generated HPGL can also be sent through the existing sender:

```bash
vevor-cut calibration-hpgl/calibrate-cut1.hpgl
vevor-cut calibration-hpgl/calibrate-cut2.hpgl
vevor-cut calibration-hpgl/calibrate-cut3.hpgl
```

See [docs/calibration.md](docs/calibration.md) for the workflow, profile
persistence, and residual scale calculations.

## Repository Layout

```text
config/
  USB cutter ID list used by setup-udev.sh

scripts/
  setup, build, patch, check, and test-SVG generation scripts

test-svg/
  generated SVG test files

calibration-svg/
  generated Cut 1, Cut 2, and Cut 3 Inkcut previews

calibration-hpgl/
  generated Cut 1, Cut 2, and Cut 3 preprocessed HPGL

docs/
  cutter calibration procedure

vevor-cut/src/
  C source for the native USB HPGL sender

screenshots/
  images used by this README

inkcut-patches/
  source modules copied into the local Inkcut installation
```

## Troubleshooting

The tested VEVOR SK720T appears as:

```text
0483:5750
```

Those numbers are the USB vendor ID and product ID, usually written as `VID:PID`. Other VEVOR models or hardware revisions may use different IDs.

If `vevor-cut --info` cannot find a known supported cutter, check that the cutter is powered on and connected directly by USB. Then collect USB diagnostics:

```bash
vevor-cut --info
lsusb
lsusb -v
```

If your cutter appears under `Likely USB printer/cutter devices`, it may be compatible even if its VID:PID is not supported by this project yet.

If `sudo vevor-cut --test` works but `vevor-cut --test` fails, reinstall the udev rules:

```bash
./scripts/setup-udev.sh
```

Then unplug/replug or power-cycle the cutter.

If Inkcut does not start, recreate the local Inkcut environment:

```bash
./scripts/setup-inkcut.sh
```

If Inkcut does not show `VEVOR USB`, rerun the patch script and restart Inkcut:

```bash
./scripts/patch-inkcut-vevor-transport.sh
```

If the cutter does not return to origin, inspect the generated payload:

```bash
vevor-cut --debug file.hpgl
```

## Adding Support for Another Cutter

Open an issue with:

- cutter model
- `vevor-cut --info` output
- `lsusb` output
- `lsusb -v` output for the device
- sample HPGL if available

## Status

This is an experimental project for one tested USB cutter model. The direct
USB sender, local Inkcut transport patch, and calibration wizard are usable,
but packaging and broader cutter support remain limited.

## License

GPL v3. See [LICENSE](LICENSE).
