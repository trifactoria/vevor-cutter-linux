"""Cutter transport for vevor-pnc.

One connection for the whole session; the position is tracked in software
(the SK720T has no position readback: OA;/OS; fail, OI; returns junk).
Never sends IN; and never returns to the origin unless asked.

Hardware facts (2026-12-25, tested SK720T):
- /dev/usb/lp* (usblp) gives EIO on every write: not used.
- Raw libusb works: interface 0, class 7 protocol 2; bulk OUT 0x02,
  bulk IN 0x82, interrupt IN 0x81.  Detach the kernel driver from
  interface 0, claim it, write to 0x02.
- The position survives separate USB connections.

`UsbCutter` needs pyusb (the `vevor-pnc` launcher runs with
`uv run --with pyusb`).  Tests use `SimulatedCutter`.
"""

import os
import re
import threading
import time

VID, PID = 0x0483, 0x5750
INTERFACE = 0
EP_OUT = 0x02
CHUNK = 16            # same framing as vevor-cut (known to work)
CHUNK_DELAY_S = 0.010
TIMEOUT_MS = 120000

UDEV_HINT = (
    "The cutter's USB device is not writable by you. Install the udev rule once "
    "(it needs sudo):\n\n    ./scripts/setup-udev.sh\n\n"
    "then unplug and replug the cutter (or power-cycle it) and connect again."
)

_CMD_RE = re.compile(r"(PU|PD|PA)\s*([-+\d,.\s]*)")


SYSFS_USB = "/sys/bus/usb/devices"


def device_present(vid=VID, pid=PID, sysfs=None):
    """True when a device with this USB id is plugged in, from the sysfs
    idVendor/idProduct files only: nothing is opened or claimed, so it is safe
    to call while another program holds the cutter.  None when sysfs cannot be
    read (not Linux, or a sandbox without /sys).  $VEVOR_PNC_SYSFS overrides
    the folder (tests point it at a fake tree)."""
    root = sysfs or os.environ.get("VEVOR_PNC_SYSFS") or SYSFS_USB
    try:
        names = os.listdir(root)
    except OSError:
        return None
    want = (f"{vid:04x}", f"{pid:04x}")
    for name in names:
        d = os.path.join(root, name)
        try:
            with open(os.path.join(d, "idVendor")) as fv, open(os.path.join(d, "idProduct")) as fp:
                if (fv.read().strip().lower(), fp.read().strip().lower()) == want:
                    return True
        except OSError:
            continue
    return False


class CutterError(RuntimeError):
    pass


class CutterPermissionError(CutterError):
    pass


class CutterNotFound(CutterError):
    pass


class Cutter:
    """Interface.  Subclasses implement _open, _write and _close.

    send() takes one HPGL command (or several) as text and tracks the
    position from the absolute PU/PD/PA coordinates it contains.
    """

    name = "cutter"

    def __init__(self):
        self.position = (0, 0)   # units, relative to the session origin
        self.pen_down = False
        self.connected = False
        self.listeners = []      # callables(text) told about every send
        self._lock = threading.Lock()

    # -- subclass hooks
    def _open(self):
        raise NotImplementedError

    def _write(self, data: bytes):
        raise NotImplementedError

    def _close(self):
        pass

    # -- public
    def open(self):
        if not self.connected:
            self._open()
            self.connected = True
        return self

    def close(self):
        if self.connected:
            try:
                self._close()
            finally:
                self.connected = False

    def send(self, text):
        if not self.connected:
            raise CutterError("not connected")
        with self._lock:
            self._write(text.encode("ascii"))
            self._track(text)
        for fn in self.listeners:
            fn(text)

    def move_to(self, x, y):
        """Pen-up absolute move, in units."""
        self.send(f"PU{int(x)},{int(y)};")

    def _track(self, text):
        for cmd in text.split(";"):
            cmd = cmd.strip()
            m = _CMD_RE.fullmatch(cmd)
            if not m:
                continue
            if m.group(1) in ("PU", "PD"):
                self.pen_down = m.group(1) == "PD"
            nums = [int(round(float(v))) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", m.group(2))]
            if len(nums) >= 2:
                self.position = (nums[-2], nums[-1])


class SimulatedCutter(Cutter):
    """No hardware.  Records everything sent.

    `true_affine` is the simulated sheet's real page->cutter placement, so a
    UI can show where the head is on the page before registration.
    """

    name = "sim"

    def __init__(self, true_affine=None, delay_s=0.0):
        super().__init__()
        self.true_affine = true_affine
        self.sent = []
        self.delay_s = delay_s

    def _open(self):
        pass

    def _write(self, data):
        self.sent.append(data.decode("ascii"))
        if self.delay_s:
            time.sleep(self.delay_s)

    def text(self):
        return "".join(self.sent)


class UsbCutter(Cutter):
    """Raw libusb via pyusb.  Opens the device once per session."""

    name = "usb"

    def __init__(self, vid=VID, pid=PID, chunk=CHUNK, chunk_delay_s=CHUNK_DELAY_S):
        super().__init__()
        self.vid, self.pid = vid, pid
        self.chunk = chunk
        self.chunk_delay_s = chunk_delay_s
        self.dev = None

    def _open(self):
        try:
            import usb.core
            import usb.util
        except ImportError:
            raise CutterError("pyusb is not available: start the tool with the vevor-pnc "
                              "launcher (it runs `uv run --with pyusb`)")
        try:
            dev = usb.core.find(idVendor=self.vid, idProduct=self.pid)
        except usb.core.NoBackendError:
            raise CutterError("libusb-1.0 is not installed (sudo apt install libusb-1.0-0)")
        if dev is None:
            raise CutterNotFound(f"no cutter with USB id {self.vid:04x}:{self.pid:04x}: is it plugged in and on?")
        node = f"/dev/bus/usb/{dev.bus:03d}/{dev.address:03d}"
        if os.path.exists(node) and not os.access(node, os.R_OK | os.W_OK):
            raise CutterPermissionError(f"{node}: permission denied.\n" + UDEV_HINT)
        try:
            if dev.is_kernel_driver_active(INTERFACE):
                dev.detach_kernel_driver(INTERFACE)
            usb.util.claim_interface(dev, INTERFACE)
        except usb.core.USBError as e:
            if getattr(e, "errno", None) == 13:
                raise CutterPermissionError(f"{node}: {e}.\n" + UDEV_HINT)
            raise CutterError(f"could not claim the cutter's USB interface: {e}")
        self.dev = dev

    def _write(self, data):
        import usb.core
        for i in range(0, len(data), self.chunk):
            part = data[i:i + self.chunk]
            try:
                n = self.dev.write(EP_OUT, part, TIMEOUT_MS)
            except usb.core.USBError as e:
                if getattr(e, "errno", None) == 13:
                    raise CutterPermissionError(str(e) + "\n" + UDEV_HINT)
                raise CutterError(f"USB write failed: {e}. The tracked position may now be wrong: "
                                  "register the marks again.")
            if n != len(part):
                raise CutterError(f"USB short write ({n}/{len(part)} bytes)")
            if self.chunk_delay_s:
                time.sleep(self.chunk_delay_s)

    def _close(self):
        import usb.util
        if self.dev is not None:
            try:
                usb.util.release_interface(self.dev, INTERFACE)
            finally:
                usb.util.dispose_resources(self.dev)
                self.dev = None
