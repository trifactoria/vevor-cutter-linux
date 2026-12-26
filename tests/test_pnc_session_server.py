"""Session, HTTP API and simulate tests, all on the SimulatedCutter."""

import json
import math
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import pnc_fixtures as fx
from pnc import config, hpgl, server, simulate, svgjob
from pnc.session import Session, SessionError, find_pdf


class Env:
    def __init__(self, svg_text=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.svg = self.dir / "job-cutlines.svg"
        self.svg.write_text(svg_text or fx.letter_svg())
        self.cfg = config.load(self.dir / "cfg" / "config.json")

    def session(self, **kw):
        return Session(self.cfg, str(self.svg), state_dir=self.dir / "state", **kw)

    def close(self):
        self.tmp.cleanup()


def register(s, order=(1, 2, 3)):
    """Jog the simulated head onto each crosshair (exactly) and set the marks."""
    true = s.cutter.true_affine
    for n in order:
        s.goto(*true.apply(*s.job.marks[n - 1]))
        s.set_mark(n)


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.s = self.env.session()

    def tearDown(self):
        self.s.close()
        self.env.close()

    def test_defaults_from_hardware(self):
        cfg = self.env.cfg
        self.assertEqual(cfg["jog_right"], [0, 1])     # screen right = page +x = machine +Y
        self.assertEqual(cfg["jog_up"], [-1, 0])       # screen up = page -y = machine -X
        self.assertEqual(config.page_vectors(cfg), ((0, 1), (1, 0)))
        self.assertTrue(Path(cfg["_path"]).exists())

    def test_requires_connection(self):
        with self.assertRaises(SessionError):
            self.s.jog(1, 0)

    def test_jog_steps_and_tracking(self):
        self.s.connect("sim")
        self.s.jog(right_mm=10)
        self.assertEqual(self.s.position, (0, 400))
        self.s.jog(up_mm=-1)                          # screen down = page down = machine +X
        self.assertEqual(self.s.position, (40, 400))
        self.s.jog(right_mm=0.1)
        self.assertEqual(self.s.position, (40, 404))
        self.assertEqual(self.s.cutter.text(), "PU0,400;PU40,400;PU40,404;")
        self.assertNotIn("IN", self.s.cutter.text())

    def test_bounds_refused(self):
        self.s.connect("sim")
        with self.assertRaisesRegex(SessionError, "outside"):
            self.s.jog(right_mm=-60)
        self.assertEqual(self.s.position, (0, 0))
        self.assertEqual(self.s.cutter.text(), "")

    def test_position_survives_reconnect(self):
        self.s.connect("sim")
        self.s.jog(right_mm=10)
        self.s.connect("sim")
        self.assertEqual(self.s.position, (0, 400))
        self.s.jog(right_mm=1)
        self.assertEqual(self.s.cutter.text(), "PU0,440;")

    def test_resume_saved_position(self):
        self.s.connect("sim")
        self.s.jog(right_mm=10)
        s2 = self.env.session()
        try:
            self.assertEqual(s2.resume_position, (0, 400))
            s2.resume()
            self.assertEqual(s2.position, (0, 400))
        finally:
            s2.close()

    def test_full_flow_and_cut(self):
        self.s.connect("sim")
        self.s.confirm_directions()
        register(self.s)
        m = self.s.metrics()
        self.assertEqual(m["refusals"], [])
        self.assertTrue(m["mirrored"])
        self.assertAlmostEqual(m["rotation_deg"], 1.5, places=1)
        head = self.s.head_on_page()
        self.assertLess(math.dist(head, fx.CENTRES_MM[2]), 0.05)
        before = len(self.s.cutter.sent)
        self.s.cut(confirm=True, wait=True)
        self.assertEqual(self.s.last_cut["status"], "done")
        sent = "".join(self.s.cutter.sent[before:])
        self.assertTrue(sent.startswith("PU"))
        self.assertTrue(sent.endswith("PU;PU0,0;"))
        self.assertNotIn("IN", sent)
        # the cut lands on the page where intended (exact picks): map back through the true placement
        strokes, _ = hpgl.parse(sent, start=self.s.cutter.true_affine.apply(*fx.CENTRES_MM[2]))
        inv = self.s.cutter.true_affine.inverse()
        down = [inv.apply(*p) for d, pts in strokes if d for p in pts]
        for path in self.s.job.paths:
            for pt in path.points:
                self.assertLess(min(math.dist(pt, q) for q in down), 0.3)   # within blade offset + rounding

    def test_pen_test_has_no_offset(self):
        self.s.connect("sim")
        register(self.s)
        pen = self.s.plan(pen_test=True)
        blade = self.s.plan(pen_test=False)
        self.assertLess(len(pen), len(blade))      # no corner arcs or overcut
        t = self.s.transform()
        inv = t.inverse()
        strokes, _ = hpgl.parse("".join(pen))
        down = [inv.apply(*p) for d, pts in strokes if d for p in pts]
        corners = [(25.4, 25.4), (101.6, 25.4), (101.6, 101.6), (25.4, 101.6)]   # first sticker
        for c in corners:
            self.assertLess(min(math.dist(c, q) for q in down), 0.03)

    def test_cut_needs_confirm_and_marks(self):
        self.s.connect("sim")
        with self.assertRaises(SessionError):
            self.s.cut(confirm=True)
        register(self.s)
        with self.assertRaises(SessionError):
            self.s.cut(confirm=False)

    def test_wrong_order_refused(self):
        self.s.connect("sim")
        self.s.confirm_directions()
        true = self.s.cutter.true_affine
        for n, src in ((1, 1), (2, 3), (3, 2)):
            self.s.goto(*true.apply(*self.s.job.marks[src - 1]))
            self.s.set_mark(n)
        self.assertTrue(self.s.metrics()["refusals"])
        with self.assertRaisesRegex(SessionError, "refusing"):
            self.s.cut(confirm=True)

    def test_go_near(self):
        self.s.connect("sim")
        true = self.s.cutter.true_affine
        self.s.goto(*true.apply(*self.s.job.marks[0]))
        self.s.set_mark(1)
        self.assertIsNone(self.s.near_target(2))       # not before the arrows are confirmed
        self.s.confirm_directions()
        self.s.go_near(2)
        target = true.apply(*self.s.job.marks[1])
        d_mm = math.dist(self.s.position, target) / 40
        self.assertLess(d_mm, 8)                       # nominal: off by the 1.5 deg sheet rotation
        self.s.goto(*target)
        self.s.set_mark(2)
        self.s.go_near(3)                              # uses marks 1+2: corrects rotation
        d_mm = math.dist(self.s.position, true.apply(*self.s.job.marks[2])) / 40
        self.assertAlmostEqual(d_mm, 2.0, delta=0.1)

    def test_flip_and_swap_unconfirm_and_persist(self):
        self.s.confirm_directions()
        self.s.flip("right")
        self.assertFalse(self.s.orientation_confirmed)
        self.assertEqual(self.env.cfg["jog_right"], [0, -1])
        saved = json.loads(Path(self.env.cfg["_path"]).read_text())
        self.assertEqual(saved["jog_right"], [0, -1])
        self.s.flip("right")
        self.s.swap_axes()
        self.assertEqual(self.env.cfg["jog_right"], [1, 0])
        self.assertEqual(self.env.cfg["jog_up"], [0, -1])

    def test_stop(self):
        self.s.connect("sim")
        register(self.s)
        self.s.cutter.delay_s = 0.002
        self.s.cut(confirm=True)
        self.s.stop()
        self.s.wait(10)
        self.assertEqual(self.s.last_cut["status"], "stopped")
        self.assertTrue(self.s.cutter.text().endswith("PU;PU0,0;"))
        self.assertLess(self.s.last_cut["sent"], self.s.last_cut["total"])
        self.assertIsNone(self.s.busy)

    def test_poke_needs_first_confirm(self):
        self.s.connect("sim")
        self.s.goto(100, 200)
        with self.assertRaises(SessionError):
            self.s.poke()
        self.s.poke(confirm=True)
        self.s.poke()
        self.assertTrue(self.s.cutter.text().endswith("PD100,200;PU100,200;"))

    def test_log_replays_in_simulate(self):
        self.s.connect("sim")
        register(self.s)
        picked = simulate.picked_from_log(self.s.log_path)
        self.assertEqual(picked, self.s.marks_units)


class FindPdfTest(unittest.TestCase):
    def test_cutlines_name(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a-cutlines.svg").write_text("x")
            self.assertIsNone(find_pdf(Path(d) / "a-cutlines.svg"))
            (Path(d) / "a.pdf").write_text("x")
            self.assertEqual(find_pdf(Path(d) / "a-cutlines.svg"), str(Path(d) / "a.pdf"))


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.s = self.env.session()
        self.httpd = server.make_server(self.s, 0)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.s.close()
        self.env.close()

    def post(self, path, body, headers=None):
        h = {"Content-Type": "application/json"}
        h.update(headers or {})
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(), h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.status, r.read()

    def test_page_and_state(self):
        st, body = self.get("/")
        self.assertIn(b"vevor-pnc", body)
        st, body = self.get("/api/state")
        state = json.loads(body)
        self.assertEqual(state["job"]["paths"], len(fx.STICKERS))
        st, body = self.get("/api/job")
        self.assertEqual(len(json.loads(body)["marks"]), 3)

    def test_flow_over_http(self):
        self.assertEqual(self.post("/api/connect", {"backend": "sim"})[0], 200)
        code, st = self.post("/api/jog", {"right_mm": 10, "up_mm": 0})
        self.assertEqual(st["position"]["y"], 400)
        self.post("/api/confirm-directions", {})
        true = self.s.cutter.true_affine
        for n in (1, 2, 3):
            x, y = true.apply(*fx.CENTRES_MM[n - 1])
            self.post("/api/goto", {"x": x, "y": y})
            code, st = self.post("/api/mark", {"n": n})
        self.assertEqual(code, 200)
        self.assertEqual(st["metrics"]["refusals"], [])
        self.assertIsNone(st["next_mark"])
        code, st = self.post("/api/cut", {"confirm": False})
        self.assertEqual(code, 400)
        self.assertIn("confirm", st["error"])
        code, st = self.post("/api/cut", {"confirm": True, "pen_test": True})
        self.assertEqual(code, 200)
        self.s.wait(10)
        self.assertEqual(self.s.last_cut["kind"], "pen-test")
        self.assertEqual(self.s.last_cut["status"], "done")

    def test_errors_are_400_with_message(self):
        code, st = self.post("/api/jog", {"right_mm": 1})
        self.assertEqual(code, 400)
        self.assertIn("not connected", st["error"])

    def test_rejects_non_json_and_foreign_host(self):
        req = urllib.request.Request(self.base + "/api/connect", b"backend=sim",
                                     {"Content-Type": "application/x-www-form-urlencoded"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        cm.exception.close()
        self.assertEqual(cm.exception.code, 415)
        code, _ = self.post("/api/connect", {"backend": "sim"}, {"Host": "evil.example:80"})
        self.assertEqual(code, 403)
        self.assertIsNone(self.s.cutter)


class SimulateTest(unittest.TestCase):
    def test_outputs(self):
        cfg = dict(config.DEFAULTS)
        job = svgjob.load_svg(fx.letter_svg(extra_paths=["M1,5 L2,5 L2,6 L1,6 Z"]))
        with tempfile.TemporaryDirectory() as d:
            rep = simulate.run(job, cfg, d, fake="rot=1.5,dx=20,dy=15,sx=1.005,sy=0.995")
            self.assertTrue((Path(d) / "preview.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            text = (Path(d) / "job.hpgl").read_text()
            self.assertNotIn("IN", text)
            self.assertLess(rep["max_registration_error_mm"], 0.05)   # exact picks: rounding only
            self.assertEqual(rep["errors"], [])
            self.assertTrue(any("crosses the seam" in w for w in rep["warnings"]))
            rep = simulate.run(job, cfg, d, fake="rot=1.5,dx=20,dy=15,noise=0.5")
            self.assertGreater(rep["max_registration_error_mm"], 0.05)
            saved = json.loads((Path(d) / "report.json").read_text())
            self.assertEqual(saved["paths"], len(job.paths))


if __name__ == "__main__":
    unittest.main()
