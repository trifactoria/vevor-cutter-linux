"""Transport tests.  UsbCutter runs against a fake `usb` module: nothing here
touches a real USB device."""

import sys
import types
import unittest
from unittest import mock

import pnc_fixtures  # noqa: F401
from pnc import usbcutter
from pnc.usbcutter import CutterPermissionError, SimulatedCutter, UsbCutter


class SimulatedCutterTest(unittest.TestCase):
    def test_tracks_position(self):
        c = SimulatedCutter().open()
        c.move_to(400, -40)
        self.assertEqual(c.position, (400, -40))
        c.send("PD500,0;PD600,10;")
        self.assertEqual(c.position, (600, 10))
        self.assertTrue(c.pen_down)
        c.send("PU;")
        self.assertEqual(c.position, (600, 10))
        self.assertFalse(c.pen_down)
        self.assertEqual(c.text(), "PU400,-40;PD500,0;PD600,10;PU;")

    def test_not_connected(self):
        with self.assertRaises(usbcutter.CutterError):
            SimulatedCutter().send("PU0,0;")


class FakeUSBError(Exception):
    def __init__(self, msg, errno=None):
        super().__init__(msg)
        self.errno = errno


class FakeDevice:
    bus, address = 3, 7

    def __init__(self):
        self.calls = []
        self.writes = []
        self.kernel = True

    def is_kernel_driver_active(self, i):
        return self.kernel

    def detach_kernel_driver(self, i):
        self.calls.append(("detach", i))
        self.kernel = False

    def set_configuration(self, *a):
        self.calls.append(("set_configuration",))

    def reset(self):
        self.calls.append(("reset",))

    def write(self, ep, data, timeout):
        self.writes.append((ep, bytes(data)))
        return len(data)


def fake_usb(dev, claim_error=None):
    core = types.ModuleType("usb.core")
    core.USBError = FakeUSBError
    core.NoBackendError = type("NoBackendError", (Exception,), {})
    core.find = lambda idVendor, idProduct: dev
    util = types.ModuleType("usb.util")

    def claim(d, i):
        if claim_error:
            raise claim_error
        d.calls.append(("claim", i))

    util.claim_interface = claim
    util.release_interface = lambda d, i: d.calls.append(("release", i))
    util.dispose_resources = lambda d: d.calls.append(("dispose",))
    pkg = types.ModuleType("usb")
    pkg.core, pkg.util = core, util
    return {"usb": pkg, "usb.core": core, "usb.util": util}


class UsbCutterTest(unittest.TestCase):
    def test_open_write_close(self):
        dev = FakeDevice()
        with mock.patch.dict(sys.modules, fake_usb(dev)), mock.patch("os.access", return_value=True):
            c = UsbCutter(chunk_delay_s=0).open()
            self.assertEqual(dev.calls, [("detach", 0), ("claim", 0)])
            self.assertEqual(dev.writes, [])          # nothing sent on connect: no IN;
            c.send("PU4000,0;PU4000,4000;")
            self.assertEqual(c.position, (4000, 4000))
            self.assertTrue(all(ep == 0x02 for ep, _ in dev.writes))
            self.assertTrue(all(len(d) <= 16 for _, d in dev.writes))
            self.assertEqual(b"".join(d for _, d in dev.writes), b"PU4000,0;PU4000,4000;")
            c.close()
            self.assertIn(("release", 0), dev.calls)
            self.assertNotIn(("set_configuration",), dev.calls)
            self.assertNotIn(("reset",), dev.calls)

    def test_not_writable_names_setup_udev(self):
        dev = FakeDevice()
        with mock.patch.dict(sys.modules, fake_usb(dev)), mock.patch("os.path.exists", return_value=True), \
                mock.patch("os.access", return_value=False):
            with self.assertRaises(CutterPermissionError) as cm:
                UsbCutter().open()
        self.assertIn("scripts/setup-udev.sh", str(cm.exception))
        self.assertIn("/dev/bus/usb/003/007", str(cm.exception))
        self.assertEqual(dev.calls, [])   # never touched the device

    def test_access_denied_on_claim(self):
        dev = FakeDevice()
        dev.kernel = False
        with mock.patch.dict(sys.modules, fake_usb(dev, FakeUSBError("Access denied", 13))), \
                mock.patch("os.access", return_value=True):
            with self.assertRaises(CutterPermissionError) as cm:
                UsbCutter().open()
        self.assertIn("setup-udev.sh", str(cm.exception))

    def test_not_found(self):
        with mock.patch.dict(sys.modules, fake_usb(None)):
            with self.assertRaises(usbcutter.CutterNotFound):
                UsbCutter().open()


if __name__ == "__main__":
    unittest.main()
