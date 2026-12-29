"""Painting stencils for three canvases (stickers/canvas.py), on the drawn
stand-in picture (canvas.demo_mockup); the real picture too when
$VEVOR_CANVAS_MOCKUP points at it.  The cutter is the SimulatedCutter."""
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import cv2  # noqa: F401
    import numpy as np
    import PIL  # noqa: F401
    from stickers import canvas as C
except ImportError:          # pragma: no cover
    C = None

PAGES = [f"{c}-{n}-{l}" for c in ("left", "middle", "right") for n, l in ((1, "water"), (2, "stars"), (3, "foam"))]


def build(mockup):
    tmp = tempfile.TemporaryDirectory()
    folder, canvases, info, report = C.write_project(mockup, Path(tmp.name) / "job", name="Test canvases",
                                                     log=lambda *a: None)
    return tmp, folder, canvases, info, report


class StencilChecks:
    """Checks shared by the stand-in and the real picture."""

    def groups(self, pid):
        return C.svg_groups((self.folder / "pages" / pid / "cut.svg").read_text())

    def test_pages_and_job(self):
        job = json.loads((self.folder / "job.json").read_text())
        self.assertEqual([p["id"] for p in job["pages"]], PAGES)
        self.assertEqual(job["paper"], "vinyl")
        for p in job["pages"]:
            self.assertEqual(p["paper"], "vinyl")
            self.assertNotIn("print", p)
            self.assertNotIn("marks_in", p)
            self.assertTrue((self.folder / p["cut"]).exists())
            self.assertTrue((self.folder / p["preview"]).exists())
        for f in ("instructions.pdf", "canvas-left.png", "canvas-middle.png", "canvas-right.png",
                  "canvas-foam-continuity.png"):
            self.assertTrue((self.folder / f).exists(), f)

    def test_cut_paths_within_the_sheet(self):
        W, H = C.SHEET_W_IN, C.SHEET_H_IN
        self.assertEqual((W, H), (12.0, 15.0))
        for pid in PAGES:
            g = self.groups(pid)
            self.assertEqual(g["sheet"], [[(0.0, 0.0), (W, 0.0), (W, H), (0.0, H)]])
            for name, paths in g.items():
                for p in paths:
                    for x, y in p:
                        self.assertTrue(-1e-6 <= x <= W + 1e-6 and -1e-6 <= y <= H + 1e-6, (pid, name, x, y))

    def test_windows_run_past_the_canvas_edge_into_the_bleed_only(self):
        m, b = C.SHEET_MARGIN_IN, C.BLEED_IN
        lo_x, hi_x, lo_y, hi_y = m - b, m + 11 + b, m - b, m + 14 + b
        for pid in PAGES:
            wins = self.groups(pid)["windows"]
            self.assertTrue(wins, pid)
            pts = [q for p in wins for q in p]
            for x, y in pts:
                self.assertTrue(lo_x - 1e-3 <= x <= hi_x + 1e-3 and lo_y - 1e-3 <= y <= hi_y + 1e-3, (pid, x, y))
            if pid.endswith("water"):         # the water runs off the bottom and both sides of the canvas
                self.assertGreater(max(y for _, y in pts), m + 14 + 0.8 * b, pid)
                self.assertLess(min(x for x, _ in pts), m - 0.8 * b, pid)
                self.assertGreater(max(x for x, _ in pts), m + 11 + 0.8 * b, pid)
            if pid.endswith("foam"):          # the foam row runs off both sides
                self.assertLess(min(x for x, _ in pts), m - 0.8 * b, pid)
                self.assertGreater(max(x for x, _ in pts), m + 11 + 0.8 * b, pid)

    def test_corner_ticks(self):
        ref = self.groups(PAGES[0])["ticks"]
        self.assertEqual(len(ref), 8)
        m = C.SHEET_MARGIN_IN
        corners = [(m, m), (m + 11, m), (m, m + 14), (m + 11, m + 14)]
        for t in ref:
            self.assertEqual(len(t), 2)
            (x0, y0), (x1, y1) = t
            self.assertTrue(abs(x0 - x1) < 1e-9 or abs(y0 - y1) < 1e-9)   # along an edge line
            c = min(corners, key=lambda c: math.dist(c, t[0]))
            self.assertTrue(x0 in (c[0],) or y0 in (c[1],))                # on the canvas edge line
            for q in t:                                                    # in the margin, past the bleed
                d = max(abs(q[0] - c[0]), abs(q[1] - c[1]))
                self.assertGreater(d, C.BLEED_IN)
                self.assertLess(d, m)
        for pid in PAGES:
            self.assertEqual(self.groups(pid)["ticks"], ref, pid)
        text = (self.folder / "pages" / PAGES[0] / "cut.svg").read_text()
        self.assertEqual(text.count(' Z"/>'), sum(len(v) for k, v in self.groups(PAGES[0]).items() if k != "ticks"))

    def test_foam_is_the_lower_part(self):
        for name, cv in self.canvases.items():
            rows = np.nonzero(C.crop_canvas(cv.foam).any(axis=1))[0]
            self.assertGreaterEqual(rows[0] / C.RES, 0.58 * 14, name)     # foam + water: the lower ~40%

    def test_no_thin_windows(self):
        """A 2.5 mm disc reaches every part of every window (the only misses
        allowed are the tiny corners a disc can't fill, < 1 mm2 each)."""
        for pid in PAGES:
            m = C.fill_paths(self.groups(pid)["windows"], C.raster_shape())
            for area, at in C.thin_area_mm2(m, C.MIN_WINDOW_MM):
                self.assertLess(area, 1.0, (pid, at))

    def test_water_lines_at_least_4mm(self):
        for name in ("left", "middle"):
            cv = self.canvases[name]
            # all the white (a line running along a bubble is as wide as both together)
            white = (cv.lab == C.WHITE) & C.inner_rect(cv.lab.shape)
            thin, _ = C.thin_lines(white, C.MIN_LINE_MM - 0.3)
            thin &= ~C.dilate(cv.foam, 1.0)          # the lines, not the bubbles' rims and tips
            n, comp, stats, cen = cv2.connectedComponentsWithStats(thin.astype(np.uint8), 8)
            long_ = [(cen[i] / C.RES).round(2).tolist() for i in range(1, n)
                     if stats[i, cv2.CC_STAT_AREA] / C.PX_MM > 10]
            self.assertEqual(long_, [], name)

    def test_registration_windows_identical_and_clear(self):
        ref = self.groups(PAGES[0])["registration"]
        self.assertEqual(len(ref), 2)
        for pid in PAGES:
            g = self.groups(pid)
            self.assertEqual(g["registration"], ref, pid)
            for (cx, cy), circ in zip(C.REG_IN, ref):
                cx, cy = cx + C.SHEET_MARGIN_IN, cy + C.SHEET_MARGIN_IN
                self.assertTrue(C.SHEET_MARGIN_IN < cx < C.SHEET_MARGIN_IN + 11)    # inside the canvas
                r = max(math.dist((cx, cy), q) for q in circ)
                self.assertAlmostEqual(2 * r, C.REG_D_IN, places=3)
                for p in g["windows"]:     # outside the shapes, with room for a pencil
                    self.assertFalse(C.point_in(p, cx, cy), pid)
                    self.assertGreater(min(math.dist((cx, cy), q) for q in p), r + 0.15, pid)

    def test_right_is_the_mirrored_left(self):
        for n, l in ((1, "water"), (2, "stars"), (3, "foam")):
            left = self.groups(f"left-{n}-{l}")["windows"]
            right = self.groups(f"right-{n}-{l}")["windows"]
            self.assertEqual(len(left), len(right))
            for a, b in zip(left, right):
                for (x0, y0), (x1, y1) in zip(a[::-1], b):
                    self.assertAlmostEqual(C.SHEET_W_IN - x0, x1, places=3)
                    self.assertAlmostEqual(y0, y1, places=3)

    def test_foam_continues_across_the_canvases(self):
        top, bot = self.info["seam_in"]
        mid = C.edge_span(self.canvases["middle"].foam, 0)
        left = C.edge_span(self.canvases["left"].foam, 11)
        right = C.edge_span(self.canvases["right"].foam, 0)
        mid_r = C.edge_span(self.canvases["middle"].foam, 11)
        for span in (mid, left, right, mid_r):
            self.assertAlmostEqual(span[0], top, delta=0.03)
            self.assertAlmostEqual(span[1], bot, delta=0.03)

    def test_stars_clear_of_the_foam(self):
        for name, cv in self.canvases.items():
            near = C.dilate(cv.foam, (C.STAR_CLEAR_IN - 0.05) * 25.4)
            self.assertFalse((cv.star & near).any(), name)
            self.assertGreaterEqual(cv.star_box[1], C.MIN_STAR_TOP_IN - 0.01, name)

    def test_cuts_on_the_simulated_cutter(self):
        from pnc import config
        from pnc.session import Session
        with tempfile.TemporaryDirectory() as d:
            cfg = config.load(Path(d) / "cfg" / "config.json")
            s = Session(cfg, None, state_dir=Path(d) / "state", log=False)
            s.load(str(self.folder), page="middle-3-foam")
            self.assertTrue(s.vinyl)          # job.json says paper: vinyl
            w, h = s.design_size()
            self.assertAlmostEqual(w, 304.8, delta=0.5)
            self.assertAlmostEqual(h, 381.0, delta=0.5)
            s.connect("sim")
            s.cut(confirm=True, wait=True)
            self.assertEqual(s.last_cut["status"], "done")
            self.assertIn("PD", s.cutter.text())


@unittest.skipIf(C is None, "needs numpy, Pillow and opencv")
class DemoCanvasTest(StencilChecks, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.folder, cls.canvases, cls.info, cls.report = build(C.demo_mockup())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_colour_roles(self):
        roles = self.info["roles"]
        for k in (C.SKY, C.WATER, C.STAR, C.WHITE):
            a, b = np.array(C.hexrgb(roles[C.NAMES[k]])), np.array(C.hexrgb(C.REF[k]))
            self.assertLess(np.abs(a - b).max(), 12, C.NAMES[k])

    def test_bubbles_uniform(self):
        d = C.Design()
        allb = [b for _, _, b in d.all_bubbles()]
        self.assertEqual(len({(b.a, b.b) for b in allb}), 1)              # one size everywhere
        self.assertAlmostEqual(allb[0].a, 1.5, delta=0.15)
        xs = [b.cx for b in allb]
        for i in range(len(xs) - 1):
            self.assertAlmostEqual(xs[i + 1] - xs[i], d.pitch)             # evenly spaced
        self.assertTrue(all(abs(b.ang) <= 8 for b in allb if 0 <= b.cx <= d.span))   # tilted only slightly
        for name in ("left", "middle"):
            full = [b for b in d.bubbles(name) if b.a <= b.cx <= d.page_w - b.a]
            self.assertIn(len(full), (3, 4), name)                         # about 3 whole bubbles
        # the same bubble on both sides of a seam
        left = {(round(b.cx - 11, 6), round(b.cy, 6)) for b in d.bubbles("left")}
        mid = {(round(b.cx, 6), round(b.cy, 6)) for b in d.bubbles("middle")}
        self.assertTrue(left & mid)

    def test_thin_lines_widened_and_reported(self):
        # the stand-in's lines are about 2.5 mm wide: every canvas but the mirror reports them
        self.assertTrue(self.report["canvases"]["middle"]["thin_lines"])
        self.assertTrue(any("widened to 4 mm" in n for n in self.report["canvases"]["middle"]["notes"]))


@unittest.skipIf(C is None or not os.environ.get("VEVOR_CANVAS_MOCKUP"), "set $VEVOR_CANVAS_MOCKUP to the picture")
class RealCanvasTest(StencilChecks, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.folder, cls.canvases, cls.info, cls.report = build(os.environ["VEVOR_CANVAS_MOCKUP"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
