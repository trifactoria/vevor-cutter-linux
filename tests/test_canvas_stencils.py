"""Painting stencils for three canvases traced from a pencil drawing (stickers/canvas.py, canvastrace.py), on the
drawn stand-in photo (canvas.demo_drawing, whose true shapes are known); the real photo too when
$VEVOR_CANVAS_DRAWING points at it ($VEVOR_CANVAS_MOCKUP: its colour mockup).  The cutter is the
SimulatedCutter."""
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
    from stickers import canvastrace as T
except ImportError:          # pragma: no cover
    C = None

PAGES = [f"{c}-{n}-{l}" for c in ("left", "middle", "right") for n, l in ((1, "water"), (2, "stars"), (3, "foam"))]


def build(drawing, mockup=None):
    tmp = tempfile.TemporaryDirectory()
    folder, canvases, info, report = C.write_project(drawing, Path(tmp.name) / "job", name="Test canvases",
                                                     mockup=mockup, log=lambda *a: None)
    return tmp, folder, canvases, info, report


def dense(Q, step=0.005, closed=True):
    Q = np.asarray(Q, float)
    pairs = zip(Q, np.roll(Q, -1, 0)) if closed else zip(Q[:-1], Q[1:])
    out = []
    for a, b in pairs:
        n = max(int(np.hypot(*(b - a)) / step), 1)
        out.append(a + (b - a) * np.linspace(0, 1, n, endpoint=False)[:, None])
    return np.concatenate(out)


def dist_to(P, Q):
    """Each point of P to the nearest point of Q (inches)."""
    out = []
    for i in range(0, len(P), 500):
        out.append(np.sqrt(((P[i:i + 500, None, :] - Q[None, :, :]) ** 2).sum(-1)).min(1))
    return np.concatenate(out)


class StencilChecks:
    """Checks shared by the stand-in and the real drawing."""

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
        for f in ("instructions.pdf", "report.json", "canvas-foam-continuity.png") + tuple(
                f"canvas-{k}{n}.png" for k in ("", "overlay-") for n in ("left", "middle", "right")):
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
            if pid.endswith("water"):         # the water runs off the bottom of the canvas
                self.assertGreater(max(y for _, y in pts), m + 14 + 0.8 * b, pid)
            if pid.endswith("foam"):          # the foam and the lines run off both sides and the bottom
                self.assertLess(min(x for x, _ in pts), m - 0.8 * b, pid)
                self.assertGreater(max(x for x, _ in pts), m + 11 + 0.8 * b, pid)
                self.assertGreater(max(y for _, y in pts), m + 14 + 0.8 * b, pid)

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
        tops = {}
        for name, cv in self.canvases.items():
            rows = np.nonzero(C.crop_canvas(cv.foam).any(axis=1))[0]
            tops[name] = rows[0] / C.RES
            self.assertGreaterEqual(tops[name], 0.58 * 14, name)          # foam + water: the lower ~40%
        self.assertAlmostEqual(tops["middle"], C.FOAM_TOP_IN, delta=0.03)

    def test_no_thin_windows(self):
        """A 2.5 mm disc reaches every part of every window (the only misses allowed are the tiny corners a
        disc can't fill, < 1 mm2 each)."""
        for pid in PAGES:
            m = C.fill_paths(self.groups(pid)["windows"], C.raster_shape())
            for area, at in C.thin_area_mm2(m, C.MIN_WINDOW_MM):
                self.assertLess(area, 1.0, (pid, at))

    def test_water_lines_at_least_4mm(self):
        """Along the middle of every white line in the water, the white cut window is MIN_LINE_MM wide (the
        distance to its edge is half that), away from the raster edges and the line ends."""
        for name in ("left", "middle"):
            cv = self.canvases[name]
            white = cv.win[3]
            d = cv2.distanceTransform(white.astype(np.uint8), cv2.DIST_L2, 5) / C.PX_MM
            mid = cv.white_lines & C.canvas_rect(white.shape)
            ends = cv2.dilate((cv.roles != C.WATER).astype(np.uint8) * (cv.roles != C.ACCENT),
                              C.disc_kernel(2 * C.MIN_LINE_MM * C.PX_MM)) > 0     # near foam: wider anyway
            vals = d[mid & ~ends]
            self.assertTrue(len(vals), name)
            self.assertGreaterEqual(np.percentile(vals, 1), C.MIN_LINE_MM / 2 - 0.35, name)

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

    def test_mirror_is_exact(self):
        side, other = self.info["side"], self.info["mirror"]
        self.assertEqual({side, other}, {"left", "right"})
        a, b = self.canvases[side], self.canvases[other]
        self.assertTrue(np.array_equal(a.lab[:, ::-1], b.lab))
        self.assertTrue(np.array_equal(a.star[:, ::-1], b.star))
        for n, l in ((1, "water"), (2, "stars"), (3, "foam")):
            s = self.groups(f"{side}-{n}-{l}")["windows"]
            o = self.groups(f"{other}-{n}-{l}")["windows"]
            self.assertEqual(len(s), len(o))
            for p, q in zip(s, o):
                self.assertEqual(len(p), len(q))
                for (x0, y0), (x1, y1) in zip(p[::-1], q):
                    self.assertAlmostEqual(C.SHEET_W_IN - x0, x1, places=3)
                    self.assertAlmostEqual(y0, y1, places=3)
        for (r0, p), (r1, q) in zip(a.outlines, b.outlines):
            self.assertEqual(r0, r1)
            self.assertTrue(np.allclose(np.c_[11 - p[:, 0], p[:, 1]], q))

    def test_foam_meets_at_the_seams(self):
        """The side canvas's window is nudged so its foam meets the middle's at both seams; what is left over
        is reported, and the painted canvases show the same heights at their edges."""
        s = self.info["seams"]
        self.assertEqual(len(s["residual_in"]), 4)
        self.assertLessEqual(max(abs(r) for r in s["residual_in"]), self.seam_tol)
        self.assertLess(abs(self.info["nudge_in"]), 3.0)
        mid, side = self.canvases["middle"], self.canvases[self.info["side"]]
        e = C.SEAM_EDGE_IN

        def span(cv, x):
            ys = np.nonzero(cv.foam[:, C.px(x)])[0]
            return ys[0] / C.RES - C.RM, (ys[-1] + 1) / C.RES - C.RM

        inner = 11 - e if self.info["side"] == "left" else e
        for got, want in ((span(mid, e), s["middle_left_edge_in"]), (span(mid, 11 - e), s["middle_right_edge_in"]),
                          (span(side, inner), s["side_inner_edge_in"])):
            self.assertAlmostEqual(got[0], want[0], delta=0.06)
            self.assertAlmostEqual(got[1], want[1], delta=0.06)

    def test_traced_outlines_on_the_pencil(self):
        """The smoothed outlines run along the middle of the pencil lines (within the canvas windows)."""
        for name, d in self.info["deviation_on_canvas_mm"].items():
            self.assertLessEqual(d["p99"], self.dev_p99, name)
            self.assertLessEqual(d["max_away"], self.dev_max, name)

    def test_stars_kept_as_drawn(self):
        for name, cv in self.canvases.items():
            self.assertTrue(cv.star.any(), name)
            self.assertFalse((cv.star & cv.foam).any(), name)
            self.assertGreaterEqual(cv.star_box[1], 0.5, name)              # whole, under the top edge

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
    seam_tol = 0.12
    dev_p99 = 1.3
    dev_max = 1.6

    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.folder, cls.canvases, cls.info, cls.report = build(C.demo_drawing(), C.demo_mockup())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def frame(self, name):
        return dict(zip(C.CANVASES, self.info["frames"]))[name]

    def test_cleaner_side_traced(self):
        # the stand-in's right frame is drawn with a wobble and stray marks: the left one is traced
        self.assertEqual(self.info["side"], "left")
        self.assertEqual(self.info["mirror"], "right")
        dv = self.info["deviation_mm"]
        self.assertLessEqual(dv["left"]["p99"], dv["right"]["p99"])

    def test_roles(self):
        for name, want in (("left", {"star": 1}), ("middle", {"star": 1, "foam": 5})):
            got = self.info["roles"][name]
            for k, v in want.items():
                self.assertEqual(got[k], v, (name, k, got))
            self.assertEqual(got["sky"], 1)
            self.assertGreater(got["water"], 0)

    def test_star_traced_within_1mm(self):
        """The traced star against the true one (stand-in shapes, frame inches, the frame's own height scaled):
        every traced point within ~1.3 mm, every true point within 1.5 mm except at the sharp points (a pencil
        line rounds a sharp point by about its width)."""
        for name in ("left", "middle"):
            f = self.frame(name)
            k = C.DEMO_H / f.h_in
            star = C._star_pts(*C.demo_shapes()[name]["star"])
            sid = [i for i, r in f.roles.items() if r == T.STAR][0]
            P = f.polys[sid][0] * [1, k]
            d = dist_to(P, dense(star)) * 25.4
            self.assertLess(np.percentile(d, 99), 1.3, name)
            self.assertLess(d.max(), 1.5, name)
            Q = dense(star, 0.02)
            far = dist_to(Q, star) > 0.16                       # 4 mm from the points
            d2 = dist_to(Q[far], P) * 25.4
            self.assertLess(d2.max(), 1.5, name)

    def test_bubbles_keep_their_size(self):
        """Each whole bubble of the middle keeps the size and place it is drawn with (within 2 mm)."""
        f = self.frame("middle")
        k = C.DEMO_H / f.h_in
        for cx, cy, a, b in C.demo_shapes()["middle"]["bubbles"][2:]:
            best = None
            for i, ps in f.polys.items():
                if f.roles[i] == T.WHITE:
                    P = max(ps, key=C.poly_area) * [1, k]
                    c = C.poly_centroid(P)
                    if best is None or math.dist(c, (cx, cy)) < math.dist(best[0], (cx, cy)):
                        best = (c, P)
            c, P = best
            self.assertLess(math.dist(c, (cx, cy)), 0.15)
            top, bot = P[:, 1].min(), P[:, 1].max()
            self.assertAlmostEqual(top, cy - b, delta=0.08)
            if (cx, cy) == (5.5, 11.6):                           # the front (centre) bubble is whole
                self.assertAlmostEqual(bot, cy + b, delta=0.08)
                self.assertAlmostEqual(P[:, 0].max() - P[:, 0].min(), 2 * a, delta=0.08)

    def test_smoothing_keeps_corners_and_tolerance(self):
        # a noisy circle and a square: the wobble goes, the circle keeps its radius, the corners stay
        t = np.linspace(0, 2 * np.pi, 800, endpoint=False)
        ppm = T.R / 25.4
        r = 40 * ppm
        noisy = np.c_[r * np.cos(t), r * np.sin(t)] * (1 + 0.012 * np.sin(23 * t))[:, None] + 500
        sm = T.smooth_outline(noisy, px_per_mm=ppm)
        rad = np.hypot(*(sm - 500).T) / ppm
        self.assertLess(rad.std(), 0.2)                       # wobble (0.34 mm rms) mostly gone
        self.assertAlmostEqual(rad.mean(), 40, delta=0.25)
        self.assertLessEqual(np.abs(rad - 40).max(), T.TOL_MM + 0.5)
        sq = dense(np.array([[100, 100], [400, 100], [400, 400], [100, 400]], float), 1.0)
        sm = T.smooth_outline(sq, px_per_mm=ppm)
        for c in ((100, 100), (400, 100), (400, 400), (100, 400)):
            self.assertLess(np.hypot(*(sm - c).T).min() / ppm, 0.6)

    def test_mockup_palette(self):
        roles = self.info["mockup"]["roles"]
        for k in (C.SKY, C.WATER, C.STAR, C.WHITE):
            a, b = np.array(C.hexrgb(roles[C.NAMES[k]])), np.array(C.hexrgb(C.REF[k]))
            self.assertLess(np.abs(a - b).max(), 12, C.NAMES[k])


@unittest.skipIf(C is None or not os.environ.get("VEVOR_CANVAS_DRAWING"),
                 "set $VEVOR_CANVAS_DRAWING to the photo of the drawing")
class RealCanvasTest(StencilChecks, unittest.TestCase):
    seam_tol = 0.35
    dev_p99 = 1.6
    dev_max = 2.5

    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.folder, cls.canvases, cls.info, cls.report = build(
            os.environ["VEVOR_CANVAS_DRAWING"], os.environ.get("VEVOR_CANVAS_MOCKUP"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
