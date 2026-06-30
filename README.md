# vevor-linux-cutter

> Making inexpensive HPGL vinyl cutters easy to use on Linux.

`vevor-linux-cutter` is an open source project focused on eliminating the common Linux pain points of inexpensive USB vinyl cutters.

The initial development target is the **VEVOR SK720T 28" USB cutter**, but the long-term goal is to support any HPGL-compatible cutter that benefits from a modern Linux workflow.

---

## Current Status

This project is **actively under development**.

Working today:

- ✅ Native USB communication (libusb)
- ✅ No serial adapter required
- ✅ Inkcut 2.1.7 development environment
- ✅ HPGL validation
- ✅ HPGL repair
- ✅ HPGL debugging
- ✅ Built-in cutter test mode
- ✅ Automatic return-to-origin handling
- ✅ Setup and verification scripts
- ✅ Calibration SVG generation

Work in progress:

- Inkcut transport integration
- Generic cutter calibration
- Automated installer
- AppImage packaging

---

# Repository Layout

```
config/
    udev configuration

inkcut-patches/
    patches and custom Inkcut components

scripts/
    build, install and verification scripts

test-svg/
    SVG calibration and blade-offset test files

vevor-cut/
    native C USB sender
```

---

# Project Components

## vevor-cut

`vevor-cut` is a native C application that sends HPGL directly to supported USB cutters using **libusb**.

Instead of relying on Linux printer devices (`/dev/usb/lp*`), it communicates directly with the cutter's USB Bulk OUT endpoint.

Current commands:

```
vevor-cut file.hpgl
vevor-cut --test
vevor-cut --dry-run file.hpgl
vevor-cut --debug file.hpgl
vevor-cut --fix file.hpgl
vevor-cut --info
vevor-cut --verbose file.hpgl
vevor-cut --force file.hpgl
```

Features include:

- HPGL validation
- HPGL repair
- startup safety commands
- automatic return-to-origin trailer
- USB diagnostics
- test cut generation

---

## Inkcut

The repository contains scripts for creating a dedicated Inkcut development environment.

Current target:

- Inkcut 2.1.7
- Python 3.12

The goal is to make Inkcut easy to patch without requiring users to manually manage Python environments.

---

## Calibration SVGs

The repository includes SVG files for testing:

- blade offset
- small lettering
- basic geometry

These files can be opened directly in Inkcut.

---

# Development Workflow

Current workflow:

```
SVG
   ↓

Inkcut

   ↓

HPGL

   ↓

vevor-cut

   ↓

USB

   ↓

Cutter
```

---

# Why This Exists

Most inexpensive vinyl cutters work well once configured correctly.

Unfortunately Linux users often run into problems including:

- Python dependency issues
- virtual environments
- USB printer drivers
- HPGL transports
- inconsistent setup instructions

This project attempts to provide a clean, documented workflow instead of requiring every user to rediscover the same solutions.

---

# Roadmap

## Near-term

- Patch Inkcut to send directly through `vevor-cut`
- Remove the "Save to File → Send" workflow
- Add calibration utilities directly into Inkcut
- Improve HPGL diagnostics
- Add automated USB detection

## Calibration

Add built-in calibration tools including:

- blade offset tests
- corner compensation
- X/Y scaling
- dimensional accuracy
- small text tests

The goal is to allow users to measure a calibration cut once and let Inkcut automatically compensate for cutter-specific dimensional error.

## Installation

Provide a one-command setup that:

- creates the required Python environment
- installs Inkcut
- builds `vevor-cut`
- installs required udev rules
- verifies the installation

## Packaging

Future packaging targets include:

- AppImage
- Docker build environment
- distribution packages where practical

---

# Current Hardware

Primary development hardware:

- VEVOR SK720T
- USB (libusb)
- HPGL

Linux:

- Ubuntu 26.04

---

# Contributing

Contributions are welcome.

Areas of particular interest include:

- Inkcut improvements
- HPGL generation
- Linux packaging
- USB compatibility
- calibration tooling
- documentation

---

# License

GPL v3
