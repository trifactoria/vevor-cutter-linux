"""Phone access and cut-safety rules for vevor-pnc, on the SimulatedCutter
only (no USB device is opened; the USB presence check reads a fake sysfs).

Rules under test:
- a cut starts only after the registration was done in the same session
  (every required mark set with Set mark since the job was loaded);
- the cut names what was confirmed (job + paper), and a cut for anything
  else is refused;
- Stop works while the cutter is busy, and the page has a stop bar outside
  every view, fixed on screen;
- the server answers localhost and the --allow-host names only.
"""

import json
import os
import re
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import pnc_fixtures as fx
from pnc import server, usbcutter
from pnc.session import SessionError
from test_pnc_v2 import Env, put

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "pnc" / "static" / "index.html").read_text()


def register(s, marks):
    for n in marks:
        put(s, n)
        s.set_mark(n)


class GatedSend:
    """Wraps Session._send: the first line blocks until released, so the cut
    stays busy while the test presses Stop."""

    def __init__(self, sess):
        self.real = sess._send
        self.gate = threading.Event()
        self.started = threading.Event()

    def __call__(self, text):
        self.started.set()
        self.gate.wait(5)
        return self.real(text)


# ---------------------------------------------------------------- USB presence

class DevicePresentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def dev(self, name, vid, pid):
        d = self.root / name
        d.mkdir()
        (d / "idVendor").write_text(vid + "\n")
        (d / "idProduct").write_text(pid + "\n")

    def test_present_absent_unreadable(self):
        self.dev("1-1", "046d", "c52b")
        (self.root / "usb1").mkdir()                     # a hub folder with no id files
        self.assertFalse(usbcutter.device_present(sysfs=str(self.root)))
        self.dev("1-2", "0483", "5750")
        self.assertTrue(usbcutter.device_present(sysfs=str(self.root)))
        self.assertIsNone(usbcutter.device_present(sysfs=str(self.root / "missing")))

    def test_env_override(self):
        self.dev("3-1", "0483", "5750")
        old = os.environ.get("VEVOR_PNC_SYSFS")
        os.environ["VEVOR_PNC_SYSFS"] = str(self.root)
        try:
            self.assertTrue(usbcutter.device_present())
        finally:
            if old is None:
                os.environ.pop("VEVOR_PNC_SYSFS", None)
            else:
                os.environ["VEVOR_PNC_SYSFS"] = old

    def test_state_reports_presence(self):
        env = Env()
        try:
            for value in (True, False, None):
                s = env.session(presence=lambda v=value: v)
                self.assertIs(s.state()["usb_present"], value)
                s.close()
        finally:
            env.close()


# ---------------------------------------------------------------- safety rules

class CutSafetyTest(unittest.TestCase):
    def setUp(self):
        self.env = Env(fake="rot=1.5,dx=20,dy=15")
        # a saved calibration and a saved head position from an earlier session
        self.env.cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
        self.s = self.env.session(presence=lambda: False)
        self.s.connect("sim")
        self.s.confirm_directions()

    def tearDown(self):
        self.s.close()
        self.env.close()

    def assertRefused(self, pattern="register first"):
        with self.assertRaisesRegex(SessionError, pattern):
            self.s.cut(confirm=True, wait=True)
        self.assertNotIn("PD", self.s.cutter.text())
        self.assertFalse(self.s.state()["registered"])

    def test_no_cut_without_registration(self):
        self.assertRefused()
        self.s.set_mode("quick")                 # saved calibration alone is not a registration
        self.assertRefused()
        register(self.s, [1])
        self.assertRefused()                     # half registered

    def test_cut_after_registration_in_this_session(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        self.assertTrue(self.s.state()["registered"])
        self.s.cut(confirm=True, wait=True)
        self.assertEqual(self.s.last_cut["status"], "done")
        self.assertIn("PD", self.s.cutter.text())

    def test_cut_needs_confirm(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        with self.assertRaisesRegex(SessionError, "confirm"):
            self.s.cut(confirm=False, wait=True)

    def test_switching_to_full_needs_the_other_marks(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        self.s.set_mode("full")
        self.assertRefused()
        register(self.s, [2, 3])
        self.s.cut(confirm=True, wait=True)
        self.assertEqual(self.s.last_cut["status"], "done")

    def test_clearing_a_mark_undoes_the_registration(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        self.s.clear_mark(4)
        self.assertRefused()

    def test_loading_another_job_resets_the_registration(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        other = fx.write_job(self.env.jobs, "2026-12-26-other", fx.letter4_svg(), pdf=True)
        self.s.load(str(other), job_id=other.name)
        self.assertRefused()
        self.s.set_mode("quick")
        self.assertRefused()

    def test_a_new_session_starts_unregistered(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        self.s.close()
        self.s = self.env.session(presence=lambda: False)     # restart: saved position, same job
        self.s.connect("sim")
        if self.s.resume_position:
            self.s.resume()
        self.s.set_mode("quick")
        self.assertRefused()

    def test_cut_key_names_job_and_paper(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        key = self.s.state()["cut_key"]
        self.assertIn("|", key)
        with self.assertRaisesRegex(SessionError, "changed since you confirmed"):
            self.s.cut(confirm=True, wait=True, expect="some-other-job|vinyl")
        self.assertNotIn("PD", self.s.cutter.text())
        self.s.cut(confirm=True, wait=True, expect=key)
        self.assertEqual(self.s.last_cut["status"], "done")

    def test_vinyl_has_no_registration_step(self):
        svg = self.env.dir / "design.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="50mm" viewBox="0 0 50 50">'
                       '<path d="M5,5 L45,5 L45,45 Z" fill="none" stroke="black"/></svg>')
        self.s.load(str(svg), vinyl=True)
        self.assertTrue(self.s.state()["registered"])
        self.s.cut(confirm=True, wait=True)
        self.assertEqual(self.s.last_cut["status"], "done")

    def test_stop_while_cutting(self):
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        gated = GatedSend(self.s)
        self.s._send = gated
        self.s.cut(confirm=True)
        self.assertTrue(gated.started.wait(5))
        self.assertEqual(self.s.state()["busy"], "cut")
        self.s.stop()
        gated.gate.set()
        self.s.wait(5)
        self.assertEqual(self.s.last_cut["status"], "stopped")
        self.assertIsNone(self.s.busy)


# ---------------------------------------------------------------- HTTP

class PhoneServerTest(unittest.TestCase):
    TS = "laptop.example-tailnet.ts.net"

    def setUp(self):
        self.env = Env(fake="rot=1.5,dx=20,dy=15")
        self.s = self.env.session(presence=lambda: False)
        self.httpd = server.make_server(self.s, 0, allowed_hosts=[self.TS])
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.s.close()
        self.env.close()

    def req(self, path, body=None, headers=None):
        h = dict(headers or {})
        data = None
        if body is not None:
            h.setdefault("Content-Type", "application/json")
            data = json.dumps(body).encode()
        r = urllib.request.Request(self.base + path, data, h)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read() or b"null") if "json" in resp.headers["Content-Type"] else None
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def test_hosts(self):
        self.assertEqual(self.req("/api/state")[0], 200)
        self.assertEqual(self.req("/api/state", headers={"Host": f"{self.TS}:8460"})[0], 200)
        self.assertEqual(self.req("/api/state", headers={"Host": self.TS.upper()})[0], 200)
        self.assertEqual(self.req("/api/state", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.req("/api/state", headers={"Host": "laptop.example-tailnet.ts.net.evil"})[0], 403)

    def test_tailnet_name_refused_without_allow_host(self):
        httpd = server.make_server(self.s, 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            r = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/state",
                                       headers={"Host": self.TS})
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(r)
            cm.exception.close()
            self.assertEqual(cm.exception.code, 403)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_post_origin(self):
        ok = {"Host": self.TS, "Origin": f"https://{self.TS}:8460"}
        self.assertEqual(self.req("/api/connect", {"backend": "sim"}, ok)[0], 200)
        bad = {"Host": self.TS, "Origin": "https://evil.example"}
        self.assertEqual(self.req("/api/disconnect", {}, bad)[0], 403)
        self.assertTrue(self.s.cutter.connected)

    def test_cut_over_http_needs_registration_and_matching_job(self):
        self.req("/api/connect", {"backend": "sim"})
        self.req("/api/confirm-directions", {})
        code, st = self.req("/api/cut", {"confirm": True})
        self.assertEqual(code, 400)
        self.assertIn("register first", st["error"])
        self.req("/api/mode", {"mode": "full"})
        register(self.s, [1, 2, 3, 4])
        code, st = self.req("/api/cut", {"confirm": True, "expect": "another|plain"})
        self.assertEqual(code, 400)
        self.assertIn("changed since you confirmed", st["error"])
        code, st = self.req("/api/state")
        self.assertTrue(st["registered"])
        self.assertFalse(st["usb_present"])
        code, st = self.req("/api/cut", {"confirm": True, "expect": st["cut_key"]})
        self.assertEqual(code, 200)
        self.s.wait(5)
        self.assertEqual(self.s.last_cut["status"], "done")

    def test_stop_over_http_while_busy(self):
        self.req("/api/connect", {"backend": "sim"})
        self.s.confirm_directions()
        self.s.set_mode("full")
        register(self.s, [1, 2, 3, 4])
        gated = GatedSend(self.s)
        self.s._send = gated
        code, _ = self.req("/api/cut", {"confirm": True, "expect": self.s.cut_key()})
        self.assertEqual(code, 200)
        self.assertTrue(gated.started.wait(5))
        code, st = self.req("/api/stop", {}, {"Host": self.TS})
        self.assertEqual(code, 200)
        gated.gate.set()
        self.s.wait(5)
        self.assertEqual(self.s.last_cut["status"], "stopped")


# ---------------------------------------------------------------- page

class PageTest(unittest.TestCase):
    def test_stop_bar_is_outside_every_view_and_fixed(self):
        m = re.search(r'<div id="stopbar"[^>]*>.*?id="btnStopBar"', HTML, re.S)
        self.assertIsNotNone(m, "the stop button is not in the stop bar")
        self.assertNotIn("<section", m.group(0))
        before = HTML[:m.start()]
        self.assertEqual(before.count("<section"), before.count("</section>"), "stop bar sits inside a view")
        self.assertRegex(HTML, r"#stopbar \{[^}]*position:fixed")
        # shown whenever the cutter is busy, from render() before any view check
        render = HTML[HTML.index("function render()"):]
        self.assertLess(render.index("renderStopbar(busy)"), render.index('if (view !== "flow"'))
        self.assertIn('$("btnStopBar").onclick', HTML)

    def test_cut_confirm_names_job_and_paper_and_sends_the_key(self):
        cf = HTML[HTML.index("async function cutFlow"):]
        cf = cf[:cf.index("\n}\n")]
        self.assertIn("esc(j.name)", cf)
        self.assertIn("paperName(j)", cf)
        self.assertIn("expect: key", cf)
        self.assertIn("S.registered", cf)
        self.assertIn("S.registered", HTML[HTML.index("const canCut"):][:200])

    def test_banner_and_phone_layout(self):
        self.assertIn('id="cutterBanner"', HTML)
        self.assertIn("Cutter not connected", HTML)
        self.assertIn("USB device not found", HTML)
        self.assertIn("@media (max-width: 600px)", HTML)


# ---------------------------------------------------------------- install script

class InstallScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.bin = d / "bin"
        self.bin.mkdir()
        self.home = d / "home"
        (self.home / ".local" / "bin").mkdir(parents=True)
        launcher = self.home / ".local" / "bin" / "vevor-pnc"
        launcher.write_text("#!/bin/sh\n")
        launcher.chmod(0o755)
        self.serve_json = d / "serve.json"
        self.serve_json.write_text("{}")
        ts = self.bin / "tailscale"
        # a fake tailscale: status prints our name, serve status prints the file, anything else fails
        ts.write_text("#!/bin/sh\n"
                      'if [ "$1" = status ]; then echo \'{"Self": {"DNSName": "laptop.example-tailnet.ts.net."}}\'; exit 0; fi\n'
                      f'if [ "$1" = serve ] && [ "$2" = status ]; then cat {self.serve_json}; exit 0; fi\n'
                      "echo unexpected tailscale call >&2; exit 9\n")
        ts.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args):
        env = dict(os.environ, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
                   XDG_CONFIG_HOME=str(self.home / ".config"))
        return subprocess.run([str(ROOT / "scripts" / "install-pnc-phone.sh"), *args], env=env,
                              capture_output=True, text=True, timeout=30)

    def test_dry_run(self):
        r = self.run_script("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("serve --no-open --port 3170 --allow-host laptop.example-tailnet.ts.net", out)
        self.assertIn("would run: tailscale serve --bg --https=8460 http://127.0.0.1:3170", out)
        self.assertIn("WantedBy=default.target", out)
        self.assertNotIn("funnel", out)
        self.assertNotIn("0.0.0.0", out)
        self.assertFalse((self.home / ".config" / "systemd").exists())     # dry run writes nothing

    def test_refuses_a_port_shared_to_something_else(self):
        self.serve_json.write_text(json.dumps({"Web": {"laptop.example-tailnet.ts.net:8460": {
            "Handlers": {"/": {"Proxy": "http://127.0.0.1:3140"}}}}}))
        r = self.run_script("--dry-run")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already goes to http://127.0.0.1:3140", r.stderr)

    def test_already_shared_to_us_is_not_shared_again(self):
        self.serve_json.write_text(json.dumps({"Web": {"laptop.example-tailnet.ts.net:8460": {
            "Handlers": {"/": {"Proxy": "http://127.0.0.1:3170"}}}}}))
        r = self.run_script("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("tailscale serve --bg", r.stdout)


if __name__ == "__main__":
    unittest.main()
