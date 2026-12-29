import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError as e:
    raise unittest.SkipTest(f"trace tests need numpy, Pillow and opencv: {e}")

from stickers import job as J
from stickers import layout as L
from stickers import nest
from stickers import trace as T
from stickers.layout import DPI, MM

PICTURES = Path(os.environ.get("VEVOR_TRACE_PICTURES", "/home/andy/manager/share/images"))


def synthetic(kind, size=400):
    im = Image.new("RGB", (size, size), "white")
    d = ImageDraw.Draw(im)
    if kind == "circle":
        d.ellipse([100, 100, 300, 300], fill=(200, 30, 30))
    elif kind == "ring":             # a wide hole: a real cut-out
        d.ellipse([60, 60, 340, 340], fill=(30, 30, 200))
        d.ellipse([140, 140, 260, 260], fill="white")
    elif kind == "gapring":          # black disk, thin white gap, black ring: the gap is not a cut-out
        d.ellipse([60, 60, 340, 340], fill="black")
        d.ellipse([75, 75, 325, 325], fill="white")
        d.ellipse([90, 90, 310, 310], fill="black")
    elif kind == "blobs":
        d.ellipse([30, 120, 150, 260], fill=(20, 140, 40))
        d.ellipse([240, 150, 370, 290], fill=(240, 160, 0))
    return im


def check_rules(tc, tr, border_mm=T.BORDER_MM):
    """The quality rules: encloses the art with the border, no crossings, closed paths."""
    outers = tr.paths[:tr.n_outer]
    inside = np.zeros(tr.art.shape, np.uint8)
    for p in outers:
        cv2.fillPoly(inside, [p.astype(np.int32)], 1)
    for p in tr.paths[tr.n_outer:]:
        cv2.fillPoly(inside, [p.astype(np.int32)], 0)
    tc.assertFalse((tr.art & (inside == 0)).any(), "art outside the cut line")
    # distance from every art px to the cut line is at least the border (less a pixel of rounding)
    line = np.zeros_like(inside)
    for p in tr.paths:
        cv2.polylines(line, [p.astype(np.int32)], True, 1, 1)
    dist = cv2.distanceTransform((line == 0).astype(np.uint8), cv2.DIST_L2, 5)
    tc.assertGreaterEqual(dist[tr.art].min(), border_mm * MM - 2.0)
    tc.assertEqual(T.segments_cross(tr.paths), 0)
    for p in tr.paths:
        tc.assertGreaterEqual(len(p), 3)
    tc.assertEqual(tr.image.getchannel("A").size, tr.art.shape[::-1])


class Synthetic(unittest.TestCase):
    def tr(self, kind, **kw):
        return T.trace_image(synthetic(kind), label=kind, **kw)

    def test_circle(self):
        tr = self.tr("circle")
        check_rules(self, tr)
        self.assertEqual(len(tr.paths), 1)
        # 2.5 in wide picture: the circle is half of it, plus the border all round
        w = (tr.paths[0][:, 0].max() - tr.paths[0][:, 0].min()) / DPI
        self.assertAlmostEqual(w, 1.25 + 2 * 1.5 / 25.4, delta=0.03)
        self.assertLess(len(tr.paths[0]), 200)         # simplified, not a pixel staircase

    def test_ring_keeps_its_wide_hole(self):
        tr = self.tr("ring")
        check_rules(self, tr)
        self.assertEqual((tr.n_outer, len(tr.paths)), (1, 2))

    def test_thin_white_gap_is_not_cut(self):
        tr = self.tr("gapring")
        check_rules(self, tr)
        self.assertEqual(len(tr.paths), 1)

    def test_two_blobs_two_closed_paths(self):
        tr = self.tr("blobs")
        check_rules(self, tr)
        self.assertEqual((tr.n_outer, len(tr.paths)), (2, 2))
        self.assertTrue(any("2 separate" in w for w in tr.warnings))

    def test_border_option(self):
        for mm in (0.0, 3.0):
            check_rules(self, self.tr("circle", border_mm=mm), border_mm=mm)

    def test_width_option(self):
        tr = self.tr("circle", width_in=4)
        w = (tr.paths[0][:, 0].max() - tr.paths[0][:, 0].min()) / DPI
        self.assertAlmostEqual(w, 2.0 + 2 * 1.5 / 25.4, delta=0.03)

    def test_off_white_background_and_alpha(self):
        im = Image.new("RGB", (300, 300), (244, 240, 230))
        ImageDraw.Draw(im).ellipse([100, 100, 200, 200], fill=(0, 80, 160))
        check_rules(self, T.trace_image(im))
        rgba = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
        ImageDraw.Draw(rgba).ellipse([100, 100, 200, 200], fill=(0, 80, 160, 255))
        self.assertEqual(len(T.trace_image(rgba).paths), 1)

    def test_all_background_is_an_error(self):
        with self.assertRaises(ValueError):
            T.trace_image(Image.new("RGB", (100, 100), "white"))

    def test_no_detail_finer_than_1_5_mm(self):
        tr = self.tr("blobs")
        m = np.zeros(tr.art.shape, np.uint8)
        for p in tr.paths[:tr.n_outer]:
            cv2.fillPoly(m, [p.astype(np.int32)], 1)
        opened = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (int(1.5 * MM), int(1.5 * MM))))
        self.assertLess(int((m ^ opened).sum()), 0.01 * int(m.sum()))

    def test_crossing_detector(self):
        bow = [np.array([[0, 0], [10, 10], [10, 0], [0, 10]])]
        self.assertGreater(T.segments_cross(bow), 0)
        sq = [np.array([[0, 0], [10, 0], [10, 10], [0, 10]])]
        self.assertEqual(T.segments_cross(sq), 0)


def seg_dist(a, b):
    """Smallest distance between the vertices of closed path a and the segments of b."""
    best = 1e9
    q = np.roll(b, -1, axis=0)
    d = q - b
    L2 = (d ** 2).sum(axis=1)
    L2[L2 == 0] = 1e-18
    for px, py in a:
        t = np.clip(((px - b[:, 0]) * d[:, 0] + (py - b[:, 1]) * d[:, 1]) / L2, 0, 1)
        best = min(best, float(np.hypot(b[:, 0] + t * d[:, 0] - px, b[:, 1] + t * d[:, 1] - py).min()))
    return best


class Project(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.pics = []
        for kind in ("circle", "blobs"):
            p = cls.dir / f"{kind}.png"
            synthetic(kind).save(p)
            cls.pics.append(str(p))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def make(self, paper, copies=3, slug=None, **kw):
        folder = T.make_project(self.pics, copies=copies, paper=paper, name="Test",
                                slug=slug or f"t-{self.id().rsplit('.', 1)[-1]}",
                                jobs_dir=self.dir / "jobs", date="2026-01-01", log=lambda *a: None, **kw)
        return folder, json.loads((folder / "job.json").read_text())

    def test_labels_project(self):
        folder, job = self.make("labels")
        self.assertEqual(job["paper"], "labels-2x-half-letter")
        self.assertEqual([p["id"] for p in job["pages"]], ["circle", "blobs"])
        for p in job["pages"]:
            self.assertEqual(p["stickers"], 3)
            self.assertEqual(len(p["marks_in"]), 4)
            for k in ("print", "cut", "preview"):
                self.assertTrue((folder / p[k]).exists())
        # the page is a letter PDF at true size
        pdf = (folder / job["pages"][0]["print"]).read_bytes()
        self.assertTrue(pdf.startswith(b"%PDF"))
        svg = (folder / "pages/circle/cut.svg").read_text()
        self.assertEqual(svg.count("stroke=\"red\""), 3)
        self.assertEqual(svg.count("stroke=\"blue\""), 4)

    def test_cardstock_has_no_seam_rule(self):
        folder, job = self.make("cardstock", copies=6)
        self.assertEqual(job["paper"], "cardstock-65lb")
        self.assertEqual(job["labels"], "none")

    def test_vinyl_has_no_marks_and_no_print(self):
        folder, job = self.make("vinyl")
        self.assertEqual(job["paper"], "vinyl")
        p = job["pages"][0]
        self.assertNotIn("print", p)
        self.assertFalse((folder / "pages/circle/print.pdf").exists())
        self.assertNotIn("blue", (folder / p["cut"]).read_text())

    def test_many_copies_make_more_sheets(self):
        folder, job = self.make("labels", copies=30, width_in=2.5)
        self.assertGreater(len(job["pages"]), 2)

    def test_too_big_is_an_error(self):
        with self.assertRaises(ValueError):
            self.make("labels", width_in=9)

    def test_copies_keep_the_gaps_and_the_seam_rule(self):
        tr = T.trace_image(self.pics[1], label="blobs")
        (page,) = nest.pack([tr] * 6, seam=True)
        self.assertEqual(L.check_paths(J.page_paths_in(page)), [])
        outs = [[(np.array(p.sticker.paths[i]) + [p.x, p.y]) / DPI for i in range(tr.n_outer)] for p in page]
        flat = [(n, o) for n, group in enumerate(outs) for o in group]
        for i, (ni, a) in enumerate(flat):
            for nj, b in flat[i + 1:]:
                if ni != nj:
                    self.assertGreaterEqual(seg_dist(a, b), 0.05)

    def test_overwrite_and_clash(self):
        self.make("labels", slug="again")
        with self.assertRaises(FileExistsError):
            self.make("labels", slug="again")
        self.make("labels", slug="again", overwrite=True)

    def test_cli(self):
        from stickers.__main__ import main
        with contextlib.redirect_stdout(io.StringIO()):
            rc = main(["trace", self.pics[0], "--copies", "2", "--paper", "cardstock",
                       "--width-in", "2", "--border", "2", "--jobs-dir", str(self.dir / "cli"),
                       "--date", "2026-01-02"])
        self.assertEqual(rc, 0)
        job = json.loads(next((self.dir / "cli").glob("*/job.json")).read_text())
        self.assertEqual(job["pages"][0]["stickers"], 2)


@unittest.skipUnless(PICTURES.is_dir() and any(PICTURES.glob("t[0-9]-[0-9].png")),
                     "test pictures not present")
class Pictures(unittest.TestCase):
    def test_each_picture(self):
        for f in sorted(PICTURES.glob("t[0-9]-[0-9].png")):
            with self.subTest(f.name):
                tr = T.trace_image(str(f))
                check_rules(self, tr)
                # the real art (not dust) is one piece for these pictures
                self.assertGreaterEqual(tr.n_outer, 1)
                # nothing finer than ~0.25 mm in the path
                self.assertLess(len(tr.paths[0]), 400)

    def test_project_of_all_pictures(self):
        files = [str(f) for f in sorted(PICTURES.glob("t[0-9]-[0-9].png"))]
        with tempfile.TemporaryDirectory() as d:
            folder = T.make_project(files, copies=3, jobs_dir=d, date="2026-01-01", log=lambda *a: None)
            job = json.loads((folder / "job.json").read_text())
            self.assertEqual(len(job["pages"]), len(files))


if __name__ == "__main__":
    unittest.main()
