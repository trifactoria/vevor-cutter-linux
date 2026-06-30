# VEVOR Linux Cutter

> **Making inexpensive HPGL vinyl cutters plug-and-play on Linux.**

`vevor-linux-cutter` is an open-source toolkit for running inexpensive HPGL-compatible USB vinyl cutters on Linux without fighting Python dependency issues, USB printer drivers, or confusing cutter setup.

The project currently targets the **VEVOR SK720T** but is being designed so the calibration tools and Inkcut improvements can be used with **any HPGL-compatible cutter**.

---

# Current Status

**This project is actively under development.**

Current working features:

- ✅ Native USB communication using libusb
- ✅ No `/dev/usb/lp*` printer device required
- ✅ Inkcut 2.1.7 development environment
- ✅ HPGL validation
- ✅ HPGL repair
- ✅ HPGL debugging
- ✅ Built-in cutter test mode
- ✅ Automatic return-to-origin handling
- ✅ USB diagnostics
- ✅ Setup and verification scripts
- ✅ SVG calibration files

Current work in progress:

- Inkcut transport integration
- Generic cutter calibration wizard
- Automatic X/Y scaling calibration
- AppImage packaging
- Simplified installer

---

# Screenshots

| Blade Offset Test | Device Connection |
|-------------------|-------------------|
| ![](screenshots/02-blade-offset-basic-test-svg.png) | ![](screenshots/configure-device-connection.png) |

| Device Settings | Protocol Settings |
|-----------------|-------------------|
| ![](screenshots/configure-device-general.png) | ![](screenshots/configure-device-protocol.png) |

---

# Quick Start

Clone the repository:

```bash
git clone https://github.com/YOUR_USERNAME/vevor-linux-cutter.git

cd vevor-linux-cutter
```

Install the dependencies and patches for inkcut (this is a simple script that calls other scripts, it's somewhat ubuntu 26.04 specific):
```bash
./scripts/install.sh
```

Verify the installation:

```bash
./scripts/check-install.sh
```

You should see:

```
All basic checks completed.
```

Launch Inkcut:

```bash
source .venv-inkcut/bin/activate

inkcut
```

---

# Repository Layout

```
config/
    udev configuration

inkcut-patches/
    Inkcut modifications

scripts/
    installation, build and verification scripts

test-svg/
    SVG calibration and blade-offset tests

vevor-cut/
    Native USB HPGL sender written in C

screenshots/
    Images used in this README
```

---

# How It Works

Current workflow:

```
Inkscape

      ↓

Inkcut

      ↓

Save HPGL

      ↓

vevor-cut

      ↓

USB

      ↓

Cutter
```

Currently Inkcut saves HPGL to disk.

`vevor-cut` then validates, repairs if necessary, and sends the job directly to the cutter over USB.

The long-term goal is to eliminate the "Save to File" step and have Inkcut send directly through `vevor-cut`.

---

# Using vevor-cut

## Test USB Communication

Draw a 1/4" square at the machine origin.

```bash
vevor-cut --test
```

---

## Send an HPGL File

```bash
vevor-cut my-job.hpgl
```

---

## Preview Without Sending

```bash
vevor-cut --dry-run my-job.hpgl
```

---

## Show HPGL Repairs

```bash
vevor-cut --debug my-job.hpgl
```

Displays:

- startup commands added
- repaired commands
- shutdown commands added
- final payload size

---

## Repair a File

```bash
vevor-cut --fix broken.hpgl
```

Creates:

```
broken-fixed.hpgl
```

---

## Display USB Information

```bash
vevor-cut --info
```

Displays:

- USB VID/PID
- endpoint information
- kernel driver state
- interface information

---

## Verbose Mode

```bash
vevor-cut --verbose my-job.hpgl
```

Prints every HPGL command as it is transmitted.

---

# Included Test Files

The repository currently contains SVG calibration files for:

- blade offset
- small lettering
- tiny details
- basic geometry

Open these directly in Inkcut and send them to the cutter to verify calibration.

---

# Troubleshooting

## Cutter Not Found

Run:

```bash
vevor-cut --info
```

Verify:

- Cutter is powered on
- USB cable is connected
- Correct USB VID/PID is detected

---

## Permission Denied

If

```
sudo vevor-cut --test
```

works but

```
vevor-cut --test
```

does not, your udev rules are not installed correctly.

Run the setup script again or reload the rules.

---

## Inkcut Will Not Start

Activate the environment:

```bash
source .venv-inkcut/bin/activate
```

Then run:

```bash
inkcut
```

If Qt is missing:

```bash
./scripts/setup-inkcut.sh
```

---

## Cutter Does Not Return to Origin

Run:

```bash
vevor-cut --debug file.hpgl
```

Verify that the output shows a return-to-origin trailer being appended.

---

## Blade Cuts Are Uneven

Things to check:

- Blade offset
- Blade depth
- Cutting speed
- Blade holder play
- Blade quality

The included blade-offset SVG is intended for dialing these settings in.

---

# Development Roadmap

## Inkcut Integration

- Replace "Save to File" with direct `vevor-cut` transport
- Native VEVOR USB transport
- Automatic USB detection

---

## Calibration

Generic calibration tools for **all HPGL cutters**, including:

- One-click calibration cut
- Automatic X/Y scaling correction
- Blade-offset wizard
- Dimensional accuracy tests
- Material profiles

The goal is for a user to measure one calibration sheet and have Inkcut automatically compensate for dimensional error without manually resizing jobs.

---

## Packaging

Planned distribution methods:

- AppImage
- Docker development environment
- One-command installer
- Pre-built releases

---

# Contributing

Contributions are welcome.

Useful contributions include:

- Additional cutter support
- Inkcut improvements
- Calibration tooling
- HPGL protocol improvements
- Documentation
- Linux packaging

If reporting a bug, please include:

- Linux distribution
- Cutter model
- USB VID/PID
- `vevor-cut --info` output
- Sample HPGL if applicable

---

# License

GPL v3
