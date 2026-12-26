---
id: 2026-12-25-pnc-pyusb-transport
status: implemented
topic: print-and-cut transport
prs: [2]
---

# vevor-pnc talks to the cutter through pyusb, not vevor-cut

## Decision

`vevor-pnc` has its own Python transport (`pnc/usbcutter.py`, pyusb). It
detaches the kernel driver from interface 0, claims the interface, and writes
HPGL to bulk OUT 0x02 in 16-byte chunks. It keeps one connection for the
session and tracks the head position in software. It never sends `IN;`.
The transport sits behind a `Cutter` interface with a `SimulatedCutter` for
tests and `--sim`. The launcher gets pyusb with `uv run --with pyusb`.
`vevor-cut` stays as it is for the Inkcut route.

## Why

- The hardware tests on 2026-12-25 showed that usblp (`/dev/usb/lp*`) fails
  with EIO, and that raw libusb through pyusb worked first time.
- The design's `vevor-cut --raw`/`--session` needed `libusb-1.0-0-dev` to
  build, which needs sudo on machines without the dev packages. pyusb needs only the libusb runtime,
  which is already installed.
- The position survives reconnects, and there's no position readback, so a
  long-lived connection plus software tracking is all that is needed.

## Rejected

- `vevor-cut --session` child process (docs/print-and-cut.md section 7): it
  needs a rebuild with sudo-installed headers, and pyusb gives the same thing
  in-process.
- Writing to `/dev/usb/lp*`: EIO on every write.
