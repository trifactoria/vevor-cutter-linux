"""vevor-pnc v3: paper types, project cards, vinyl jobs and the true-size
calibration.  SimulatedCutter and injected runners only: no cutter, no lp."""

import json
import math
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import pnc_fixtures as fx
from pnc import affine, calsheet, config, hpgl, library, papers, server, svgjob
from pnc.session import Session, SessionError

PR, PD = (0, 1), (1, 0)
# the fake machine of the task: X 1.01, Y 0.985, 0.4 deg skew
MX, MY = 1.01, 0.985
MSKEW = MY * math.tan(math.radians(0.4))
FAKE = f"rot=1.2,dx=20,dy=15,mx={MX},my={MY},mskew={MSKEW}"


def machine_true(upm=40.0):
    """Real mm on the bed (design axes) -> units, for the fake machine."""
    return affine.from_params(0, 0, 0, 1, 1, upm, PR, PD, MX, MSKEW, MY)


def drawn_mm(sent_text, start=(0, 0)):
    """The pen-down strokes of an HPGL text, in real mm on the bed."""
    strokes, _ = hpgl.parse(sent_text, start=start)
    inv = machine_true().inverse()
    return [[inv.apply(*p) for p in pts] for down, pts in strokes if down]


class Env:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = config.load(self.dir / "cfg" / "config.json")
        self.cfg["sim_fake"] = FAKE
        self.jobs = self.dir / "jobs"
        self.jobs.mkdir()
        self.old_env = os.environ.get("VEVOR_JOBS_DIR")
        os.environ["VEVOR_JOBS_DIR"] = str(self.jobs)

    def session(self, svg=None, **kw):
        return Session(self.cfg, svg, state_dir=self.dir / "state", **kw)

    def close(self):
        if self.old_env is None:
            os.environ.pop("VEVOR_JOBS_DIR", None)
        else:
            os.environ["VEVOR_JOBS_DIR"] = self.old_env
        self.tmp.cleanup()


def register_all(s):
    true = s.cutter.true_affine
    for n in range(1, s.n_marks + 1):
        s.goto(*true.apply(*s.job.marks[n - 1]))
        s.set_mark(n)


# ---------------------------------------------------------------- papers

class PaperTest(unittest.TestCase):
    def test_paper_and_legacy_labels(self):
        self.assertEqual(papers.paper_of({"paper": "cardstock-80lb"}), "cardstock-80lb")
        self.assertEqual(papers.paper_of({"labels": "2x-half-letter"}), "labels-2x-half-letter")
        self.assertEqual(papers.paper_of({"labels": "none"}), "plain")
        self.assertIsNone(papers.paper_of({}))
        self.assertEqual(papers.paper_of({"paper": "bogus", "labels": "none"}), "plain")
        self.assertEqual(papers.PAPERS["vinyl"]["cut"], "kiss")
        self.assertEqual(papers.PAPERS["labels-2x-half-letter"]["cut"], "kiss")
        self.assertEqual(papers.PAPERS["cardstock-65lb"]["cut"], "through")
        self.assertEqual(papers.PAPERS["plain"]["cut"], "through")

    def test_seam_check_only_on_label_sheets(self):
        svg = fx.letter4_svg()
        # a path across the seam
        svg = svg.replace("</svg>", '<path stroke="red" fill="none" d="M1,5 L2,5 L2,6 L1,6 Z"/></svg>')
        for paper, seam in (("labels-2x-half-letter", True), ("cardstock-80lb", False),
                            ("plain", False), (None, True)):
            job = svgjob.load_svg(svg, labels=papers.labels_arg(paper))
            self.assertEqual(bool(job.seam_warnings), seam, paper)


# ---------------------------------------------------------------- library

class LibraryCardsTest(unittest.TestCase):
    def setUp(self):
        self.env = Env()

    def tearDown(self):
        self.env.close()

    def test_entry_has_paper_description_steps(self):
        d = fx.write_job(self.env.jobs, "2026-12-25-card", fx.letter4_svg())
        meta = json.loads((d / "job.json").read_text())
        meta.update(paper="cardstock-80lb", description="A card.", steps=["Print", "Cut", "Fold"])
        (d / "job.json").write_text(json.dumps(meta))
        (d / "instructions.pdf").write_bytes(b"%PDF-1.4 fake\n")
        e = library.list_jobs()[0]
        self.assertEqual((e["paper"], e["paper_label"]), ("cardstock-80lb", "Cardstock 80 lb"))
        self.assertEqual(e["description"], "A card.")
        self.assertEqual(e["steps"], ["Print", "Cut", "Fold"])
        self.assertTrue(e["has_instructions"])
        self.assertFalse(e["builtin"])

    def test_old_job_maps_labels_and_notes(self):
        fx.write_job(self.env.jobs, "2026-12-25-old", fx.letter4_svg())
        e = library.list_jobs()[0]
        self.assertEqual(e["paper"], "labels-2x-half-letter")
        self.assertEqual(e["steps"], [])

    def test_builtin_projects(self):
        b = {e["id"]: e for e in library.list_builtin()}
        self.assertEqual(set(b), {"builtin-calibrate-size", "builtin-test-square-100mm"})
        self.assertEqual(b["builtin-calibrate-size"]["kind"], "calibrate-size")
        self.assertTrue(b["builtin-calibrate-size"]["has_print"])
        self.assertEqual(b["builtin-test-square-100mm"]["paper"], "vinyl")
        self.assertEqual(library.job_folder("builtin-calibrate-size"), library.BUILTIN_DIR / "calibrate-size")
        with self.assertRaises(library.LibraryError):
            library.job_folder("builtin-nope")

    def test_builtin_files_are_current(self):
        with tempfile.TemporaryDirectory() as t:
            calsheet.write(t)
            for name in ("calibrate-size/cut.svg", "calibrate-size/job.json", "calibrate-size/print.pdf",
                         "test-square-100mm/cut.svg", "test-square-100mm/job.json"):
                self.assertEqual((Path(t) / name).read_bytes(), (library.BUILTIN_DIR / name).read_bytes(), name)

    def test_calibration_sheet_geometry(self):
        job = svgjob.load_svg(str(library.BUILTIN_DIR / "calibrate-size" / "cut.svg"), labels="none")
        self.assertEqual(job.marks, calsheet.MARKS_MM)
        self.assertEqual(len(job.paths), 1)
        x0, y0, x1, y1 = job.paths[0].bbox()
        self.assertAlmostEqual(x1 - x0, 100.0, places=6)
        self.assertAlmostEqual(y1 - y0, 100.0, places=6)
        pdf = (library.BUILTIN_DIR / "calibrate-size" / "print.pdf").read_bytes()
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"/MediaBox [0 0 612 792]", pdf)


# ---------------------------------------------------------------- SVG units

class SvgUnitsTest(unittest.TestCase):
    SQ = '<path fill="none" stroke="black" d="M{0},{0} H{1} V{1} H{0} Z"/>'

    def size(self, head, a, b):
        job = svgjob.load_svg(head + self.SQ.format(a, b) + "</svg>", labels="none", require_marks=False)
        x0, y0, x1, y1 = job.paths[0].bbox()
        return x1 - x0, y1 - y0

    def test_px_without_size_is_96_per_inch(self):
        w, h = self.size('<svg xmlns="http://www.w3.org/2000/svg">', 0, 96)
        self.assertAlmostEqual(w, 25.4, places=6)
        self.assertAlmostEqual(h, 25.4, places=6)

    def test_viewbox_only(self):
        job = svgjob.load_svg('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 96">'
                              + self.SQ.format(0, 96) + "</svg>", labels="none", require_marks=False)
        self.assertAlmostEqual(job.width_mm, 50.8, places=6)
        self.assertAlmostEqual(job.height_mm, 25.4, places=6)

    def test_inkscape_mm_document_with_px_user_units(self):
        # Inkscape: width in mm, viewBox in px user units (96 per inch)
        w, h = self.size('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" '
                         'viewBox="0 0 377.95276 377.95276">', 0, 377.95276)
        self.assertAlmostEqual(w, 100.0, places=4)

    def test_mm_viewbox_and_inches(self):
        self.assertAlmostEqual(self.size('<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="100mm" '
                                         'viewBox="0 0 200 100">', 10, 60)[0], 50.0, places=6)
        self.assertAlmostEqual(self.size('<svg xmlns="http://www.w3.org/2000/svg" width="4in" height="4in" '
                                         'viewBox="0 0 4 4">', 0, 1)[0], 25.4, places=6)
        # scaled viewBox: 2 user units per mm
        self.assertAlmostEqual(self.size('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" '
                                         'viewBox="0 0 200 200">', 0, 100)[0], 50.0, places=6)

    def test_vinyl_keeps_crosshair_shapes(self):
        job = svgjob.load_svg(fx.letter4_svg(), require_marks=False, labels="none")
        self.assertEqual(job.marks, [])
        self.assertEqual(len(job.paths), len(fx.STICKERS) + 8)   # 4 crosshairs = 2 strokes each


# ---------------------------------------------------------------- true size math

class TrueSizeMathTest(unittest.TestCase):
    def test_from_fit_recovers_the_machine(self):
        t = affine.from_params(1.5, 20, 15, 1, 1, 40.0, PR, PD, MX, MSKEW, MY)
        ts = affine.true_size_from_fit(t, PR, PD, 40.0)
        self.assertAlmostEqual(ts["x_upm"], 40 * MX, places=6)
        self.assertAlmostEqual(ts["y_upm"], 40 * MY, places=6)
        self.assertAlmostEqual(ts["skew_deg"], 0.4, places=6)
        # the vinyl transform undoes the machine: real mm in = real mm out
        m = affine.true_size_affine(ts, PR, PD, 40.0)
        back = machine_true().inverse().compose(m)
        for k, v in (("a", 1), ("b", 0), ("c", 0), ("d", 1)):
            self.assertAlmostEqual(getattr(back, k), v, places=9)

    def test_implausible_refused(self):
        t = affine.from_params(0, 0, 0, 1, 1, 40.0, PR, PD, 1.2, 0, 1.0)
        with self.assertRaises(affine.RegistrationError):
            affine.true_size_from_fit(t, PR, PD, 40.0)

    def test_refine_from_ruler_measures(self):
        """No calibration: draw a nominal square on the fake machine, measure
        it, refine: the result is the machine."""
        used = None
        g = machine_true().inverse().compose(affine.true_size_affine(used, PR, PD, 40.0))
        tl, tr, bl, br = (g.apply(*p) for p in ((0, 0), (100, 0), (0, 100), (100, 100)))
        w, h = math.dist(tl, tr), math.dist(tl, bl)
        d1, d2 = math.dist(tl, br), math.dist(tr, bl)
        ts = affine.refine_true_size(used, w, h, d1, d2, PR, PD, 40.0)
        self.assertAlmostEqual(ts["x_upm"], 40 * MX, places=6)
        self.assertAlmostEqual(ts["y_upm"], 40 * MY, places=6)
        self.assertAlmostEqual(ts["skew_deg"], 0.4, places=5)
        # sides only: the scales are fixed, the skew is kept as it was (0)
        ts2 = affine.refine_true_size(used, 100.5, 99.0, None, None, PR, PD, 40.0)
        self.assertAlmostEqual(ts2["skew_deg"], 0.0, places=9)
        with self.assertRaises(affine.RegistrationError):
            affine.refine_true_size(used, 150, 100, None, None, PR, PD, 40.0)


# ---------------------------------------------------------------- the acceptance test

class VinylTrueSizeTest(unittest.TestCase):
    def setUp(self):
        self.env = Env()

    def tearDown(self):
        self.env.close()

    def calibrate(self, s):
        s.load(str(library.job_folder("builtin-calibrate-size")), job_id="builtin-calibrate-size")
        s.connect("sim")
        s.confirm_directions()
        s.set_mode("full")
        register_all(s)
        return s.cfg["true_size_calibration"]

    def measure_square(self, s):
        before = len(s.cutter.sent)
        start = s.position
        s.cut(confirm=True, pen_test=True, wait=True)
        self.assertEqual(s.last_cut["status"], "done")
        pts = [p for stroke in drawn_mm("".join(s.cutter.sent[before:]), start) for p in stroke]
        xs = sorted({round(p[0], 3) for p in pts})
        corners = {}
        for name, key in (("tl", lambda p: p[0] + p[1]), ("br", lambda p: -p[0] - p[1]),
                          ("tr", lambda p: -p[0] + p[1]), ("bl", lambda p: p[0] - p[1])):
            corners[name] = min(pts, key=key)
        self.assertTrue(xs)
        return corners

    def test_100mm_square_true_size_after_calibration(self):
        s = self.env.session()
        try:
            ts = self.calibrate(s)
            self.assertIsNotNone(ts, s.true_size_note)
            self.assertAlmostEqual(ts["x_scale"], MX, delta=1e-3)
            self.assertAlmostEqual(ts["y_scale"], MY, delta=1e-3)
            self.assertAlmostEqual(ts["skew_deg"], 0.4, delta=0.02)
            self.assertIn("true-size", s.true_size_note)
            s.load(str(library.job_folder("builtin-test-square-100mm")), job_id="builtin-test-square-100mm")
            self.assertTrue(s.vinyl)
            self.assertEqual(s.metrics()["warnings"], [])
            c = self.measure_square(s)
            w = math.dist(c["tl"], c["tr"])
            h = math.dist(c["tl"], c["bl"])
            d1, d2 = math.dist(c["tl"], c["br"]), math.dist(c["tr"], c["bl"])
            self.assertAlmostEqual(w, 100.0, delta=0.1)
            self.assertAlmostEqual(h, 100.0, delta=0.1)
            self.assertAlmostEqual(d1, d2, delta=0.1)                 # square
            self.assertAlmostEqual(d1, 100 * math.sqrt(2), delta=0.15)
            # placed at the offset from the origin
            self.assertAlmostEqual(c["tl"][0], 10.0, delta=0.1)
            self.assertAlmostEqual(c["tl"][1], 10.0, delta=0.1)
        finally:
            s.close()

    def test_uncalibrated_square_is_off(self):
        s = self.env.session()
        try:
            s.load(str(library.job_folder("builtin-test-square-100mm")))
            s.connect("sim")
            self.assertIn("no true-size calibration", s.metrics()["warnings"][0])
            c = self.measure_square(s)
            self.assertGreater(abs(math.dist(c["tl"], c["bl"]) - 100.0), 0.5)   # the X axis is 1 % long
        finally:
            s.close()

    def test_refine_after_drawing(self):
        s = self.env.session()
        try:
            s.load(str(library.job_folder("builtin-test-square-100mm")))
            s.connect("sim")
            c = self.measure_square(s)
            s.refine_true_size(math.dist(c["tl"], c["tr"]), math.dist(c["tl"], c["bl"]),
                               math.dist(c["tl"], c["br"]), math.dist(c["tr"], c["bl"]))
            self.assertIn("Refined", s.true_size_note)
            c = self.measure_square(s)
            self.assertAlmostEqual(math.dist(c["tl"], c["tr"]), 100.0, delta=0.1)
            self.assertAlmostEqual(math.dist(c["tl"], c["bl"]), 100.0, delta=0.1)
            self.assertAlmostEqual(math.dist(c["tl"], c["br"]), math.dist(c["tr"], c["bl"]), delta=0.1)
        finally:
            s.close()


class VinylJobTest(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.svg = self.env.dir / "design.svg"
        # 2 x 1 in design in px units, at (96, 96) px
        self.svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
                            '<path fill="none" stroke="black" d="M96,96 H288 V192 H96 Z"/>'
                            '<circle cx="150" cy="140" r="20"/></svg>')
        self.s = self.env.session(str(self.svg), vinyl=True)

    def tearDown(self):
        self.s.close()
        self.env.close()

    def test_size_scale_offset_weed_box(self):
        v = self.s.vinyl_state()
        self.assertAlmostEqual(v["design_w_mm"], 50.8, places=3)
        self.assertAlmostEqual(v["design_h_mm"], 25.4, places=3)
        self.s.set_vinyl(width_mm=101.6, offset_mm=[20, 5], weed_box=True, weed_margin_mm=4)
        v = self.s.vinyl_state()
        self.assertAlmostEqual(v["scale"], 2.0)
        self.assertAlmostEqual(v["h_mm"], 50.8, places=3)
        paths = self.s.cut_paths()
        self.assertEqual(paths[-1].source, "weed box")
        for got, want in zip(paths[-1].bbox(), (16.0, 1.0, 20 + 101.6 + 4, 5 + 50.8 + 4)):
            self.assertAlmostEqual(got, want, places=6)
        self.assertAlmostEqual(min(p[0] for p in paths[0].points), 20.0)
        # the weed box is cut last (it holds everything)
        self.s.connect("sim")
        lines = self.s.plan()
        self.assertTrue(lines[-1].startswith("PU"))
        self.s.set_vinyl(mirror=True)
        circle = self.s.cut_paths()[1]
        self.assertGreater(min(p[0] for p in circle.points), 20 + 101.6 / 2)   # moved to the right half

    def test_no_registration_and_cut_uses_blade_offset(self):
        self.assertEqual(self.s.mode, "vinyl")
        self.assertEqual(self.s.required_marks(), [])
        with self.assertRaises(SessionError):
            self.s.set_mode("full")
        self.s.connect("sim")
        self.s.cut(confirm=True, wait=True)
        self.assertEqual(self.s.last_cut["status"], "done")
        pen = self.s.plan(pen_test=True)
        cut = self.s.plan()
        self.assertGreater(len(cut), len(pen))      # blade offset arcs at the corners
        st = self.s.state()
        self.assertTrue(st["job"]["vinyl"])
        self.assertEqual(st["job"]["paper"]["key"], "vinyl")
        self.assertIsNone(st["job"]["pdf"])

    def test_bad_scale(self):
        with self.assertRaises(SessionError):
            self.s.set_vinyl(scale=0)


# ---------------------------------------------------------------- HTTP

class ServerV3Test(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        d = fx.write_job(self.env.jobs, "2026-12-25-demo", fx.letter4_svg(), pdf=True)
        meta = json.loads((d / "job.json").read_text())
        meta.update(paper="labels-2x-half-letter", description="Demo.", steps=["one", "two"])
        (d / "job.json").write_text(json.dumps(meta))
        self.s = self.env.session()
        self.printed = []
        runner = lambda cmd: (self.printed.append(cmd), (0, "request id is P-1 (1 file(s))\n", ""))[1] \
            if cmd[0] == "lp" else (0, "", "")
        self.httpd = server.make_server(self.s, 0, printer=server.Printer(self.env.cfg, runner=runner,
                                                                          spawner=lambda c: None))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.s.close()
        self.env.close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return json.load(r)

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_library_and_project_entry(self):
        lib = self.get("/api/library")
        self.assertEqual(lib["jobs"][0]["description"], "Demo.")
        self.assertIn("vinyl", lib["papers"])
        self.assertEqual([b["id"] for b in lib["builtin"]], ["builtin-calibrate-size", "builtin-test-square-100mm"])
        e = self.get("/api/library/2026-12-25-demo")
        self.assertEqual(e["steps"], ["one", "two"])
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/api/library/2026-12-25-demo/instructions.pdf")
        code, st = self.post("/api/print", {"id": "builtin-calibrate-size", "quality": "High",
                                            "media": "Stationery", "copies": 1})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(self.printed[-1][-1].endswith("calibrate-size/print.pdf"))

    def test_vinyl_upload_place_and_refine(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="20mm" viewBox="0 0 50 20">' \
              '<rect x="0" y="0" width="50" height="20" fill="none" stroke="black"/></svg>'
        code, st = self.post("/api/vinyl-open", {"name": "../my logo.svg", "svg": svg})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(st["job"]["vinyl"])
        self.assertTrue(st["job"]["svg"].endswith("vinyl/my-logo.svg"))
        self.assertAlmostEqual(st["vinyl"]["w_mm"], 50.0)
        code, st = self.post("/api/vinyl", {"width_mm": 100, "weed_box": True, "offset_mm": [5, 5]})
        self.assertEqual(code, 200, st.get("error"))
        self.assertAlmostEqual(st["vinyl"]["h_mm"], 40.0)
        geo = self.get("/api/job")
        self.assertTrue(geo["vinyl"])
        self.assertTrue(geo["paths"][-1]["weed"])
        code, st = self.post("/api/true-size-refine", {"width_mm": 100.4, "height_mm": 99.2,
                                                       "diag_tlbr_mm": "", "diag_trbl_mm": ""})
        self.assertEqual(code, 200, st.get("error"))
        self.assertAlmostEqual(st["true_size"]["y_scale"], 100 / 100.4, places=4)
        code, st = self.post("/api/true-size-refine", {"width_mm": 150, "height_mm": 100})
        self.assertEqual(code, 400)

    def test_load_job_keeps_id(self):
        code, st = self.post("/api/load-job", {"id": "2026-12-25-demo"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertEqual(st["job"]["id"], "2026-12-25-demo")
        self.assertEqual(st["job"]["paper"]["key"], "labels-2x-half-letter")
        self.s.connect("sim")
        self.s.last_cut = {"kind": "cut", "status": "done", "sent": 1, "total": 1}
        code, st = self.post("/api/load-job", {"id": "builtin-test-square-100mm"})
        self.assertTrue(st["job"]["vinyl"])
        self.assertIsNone(st["last_cut"])          # a new job starts with no cut done


if __name__ == "__main__":
    unittest.main()
