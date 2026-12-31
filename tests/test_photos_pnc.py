"""A vevor-photos job folder is hosted by the vevor-pnc portal: listed in the library, loaded, registered
in corners mode, printed (dry run) and cut (simulated cutter) through the HTTP routes."""

import contextlib
import io
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

try:
    import numpy  # noqa: F401
    from PIL import Image
except ImportError as e:
    raise unittest.SkipTest(f"photos tests need numpy and Pillow: {e}")

from photos import cli
from pnc import config as cfgmod, server
from pnc.session import Session
from pnc.server import Printer

VARIANTS = {"plain": [], "tabs": ["--tabs"], "carrier": ["--carrier", "11x14", "--carrier-offset", "1,1"]}


class PhotosHostedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.jobs = t / "jobs"
        png = t / "a.png"
        Image.new("RGB", (1200, 1800), (200, 80, 80)).save(png)
        for name, extra in VARIANTS.items():
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli.main(["--jobs-dir", str(self.jobs), "--image", str(png), "--size", "4x6",
                                       "--name", name, "--slug", name, "--date", "2026-12-30", *extra])
            self.assertEqual(rc, 0)
        import os
        self.old = os.environ.get("VEVOR_JOBS_DIR")
        os.environ["VEVOR_JOBS_DIR"] = str(self.jobs)
        self.cfg = cfgmod.load(t / "cfg" / "config.json")
        self.cfg["sim_fake"] = "rot=1.5,dx=20,dy=15"
        self.sess = Session(self.cfg, None, state_dir=t / "state")
        self.httpd = server.make_server(self.sess, 0, printer=Printer(self.cfg, dry_run=True,
                                        runner=lambda cmd, timeout=30: (0, "PrintQuality: High *Normal\nMediaType/Media Type: *Plain Glossy\n", "")))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        import os
        self.httpd.shutdown()
        self.httpd.server_close()
        self.sess.close()
        if self.old is None:
            os.environ.pop("VEVOR_JOBS_DIR", None)
        else:
            os.environ["VEVOR_JOBS_DIR"] = self.old
        self.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.status, r.read()

    def post(self, path, body):
        r = urllib.request.Request(self.base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_listed_and_loaded(self):
        _, body = self.get("/api/library")
        jobs = {j["name"]: j for j in json.loads(body)["jobs"]}
        self.assertEqual(set(jobs), set(VARIANTS))
        for name, j in jobs.items():
            self.assertIsNone(j["error"], name)
            self.assertTrue(j["has_print"] and j["has_cut"] and j["has_preview"], name)
            self.assertEqual(j["marks"], 4)
            self.assertEqual(j["kind"], "photos")
            self.assertEqual(j["paper"], "photo-glossy-carrier" if name == "carrier" else "photo-glossy")
            self.assertEqual(self.get(f"/api/library/{j['id']}/preview.png")[0], 200)
            code, st = self.post("/api/load-job", {"id": j["id"]})
            self.assertEqual(code, 200, (name, st.get("error")))
            self.assertIsNone(st.get("job_error"))
            self.assertEqual(st["job"]["paper"]["key"], j["paper"])
            self.assertEqual(st["job"]["kind"], "photos")

    def test_print_dry_run(self):
        code, st = self.post("/api/print", {"id": "2026-12-30-plain", "media": "Glossy"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(st["print"]["dry_run"])

    def test_corners_registration_and_simulated_cut(self):
        for name in VARIANTS:
            jid = f"2026-12-30-{name}"
            self.assertEqual(self.post("/api/load-job", {"id": jid})[0], 200)
            s = self.sess
            s.connect("sim")
            s.confirm_directions()
            self.assertEqual(self.post("/api/mode", {"mode": "corners"})[0], 200)
            for n in (1, 4):
                x, y = s.cutter.true_affine.apply(*s.job.marks[n - 1])
                s.goto(x, y)
                s.set_mark(n)
            self.assertEqual(self.post("/api/skip-mark", {"n": 2})[0], 200)
            self.assertEqual(self.post("/api/skip-mark", {"n": 3})[0], 200)
            self.assertTrue(s.registration_complete(), name)
            code, st = self.post("/api/cut", {"confirm": True, "expect": s.cut_key()})
            self.assertEqual(code, 200, (name, st.get("error")))
            s.cut_thread.join(30)
            self.assertEqual(s.last_cut["status"], "done", name)
            self.assertIn("PD", "".join(s.cutter.sent), name)
            s.disconnect()


if __name__ == "__main__":
    unittest.main()
