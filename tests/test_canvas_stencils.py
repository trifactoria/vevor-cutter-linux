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
        for pid in PAGES:
            g = self.groups(pid)
            self.assertEqual(g["sheet"], [[(0.0, 0.0), (11.0, 0.0), (11.0, 14.0), (0.0, 14.0)]])
            for name, paths in g.items():
                for p in paths:
                    for x, y in p:
                        self.assertTrue(-1e-6 <= x <= 11 + 1e-6 and -1e-6 <= y <= 14 + 1e-6, (pid, name, x, y))

    def test_windows_keep_off_the_border(self):
        for pid in PAGES:
            wins = self.groups(pid)["windows"]
            self.assertTrue(wins, pid)
            for p in wins:
                for x, y in p:
                    self.assertTrue(C.BORDER_IN <= x <= 11 - C.BORDER_IN and C.BORDER_IN <= y <= 14 - C.BORDER_IN,
                                    (pid, x, y))

    def test_no_thin_windows(self):
        """A 2.5 mm disc reaches every part of every window (the only misses
        allowed are the tiny corners a disc can't fill, < 1 mm2 each)."""
        for pid in PAGES:
            m = C.fill_paths(self.groups(pid)["windows"], (int(14 * C.RES), int(11 * C.RES)))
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
                    self.assertAlmostEqual(11 - x0, x1, places=3)
                    self.assertAlmostEqual(y0, y1, places=3)

    def test_foam_continues_across_the_canvases(self):
        top, bot = self.info["seam_in"]
        mid = C.edge_span(self.canvases["middle"].foam, 0)
        left = C.edge_span(self.canvases["left"].foam, self.canvases["left"].foam.shape[1] - 1)
        right = C.edge_span(self.canvases["right"].foam, 0)
        mid_r = C.edge_span(self.canvases["middle"].foam, self.canvases["middle"].foam.shape[1] - 1)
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
            self.assertAlmostEqual(w, 279.4, delta=0.5)
            self.assertAlmostEqual(h, 355.6, delta=0.5)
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
        mid = d.middle_bubbles()
        rs = [b.a for b in mid]
        self.assertLessEqual(max(rs) / min(rs), 1.1)
        side = d.left_bubbles()
        self.assertEqual(len({(b.a, b.b, b.ang) for b in side}), 1)
        steps = [(side[i].cx - side[i + 1].cx, side[i + 1].cy - side[i].cy) for i in range(2)]
        self.assertAlmostEqual(steps[0][0], steps[1][0])
        self.assertAlmostEqual(steps[0][1], steps[1][1])
        top, bot = side[0].chord_at_x(d.page_w)
        self.assertAlmostEqual(top, d.seam()[0], places=4)
        self.assertAlmostEqual(bot, d.seam()[1], places=4)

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
