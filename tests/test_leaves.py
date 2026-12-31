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
    raise unittest.SkipTest(f"leaves tests need numpy, Pillow and opencv: {e}")

from stickers import __main__ as cli
from stickers import leaves as LV
from stickers import trace as T
from stickers.layout import DPI, MM

PICTURES = Path(os.environ.get("VEVOR_TRACE_PICTURES", "/home/andy/manager/share/images"))
CREAM = (254, 248, 231)


def leaf_sheet(hole_r=4, colors=((60, 140, 50), (210, 90, 30), (240, 180, 30))):
    """Three blobs in a row, each with a dark outline, a cream ellipse plate (with a stray mark in it)
    and a stem knob with a small hole at the top."""
    im = Image.new("RGB", (900, 420), (253, 254, 255))
    d = ImageDraw.Draw(im)
    for i, col in enumerate(colors):
        cx = 150 + i * 300
        d.ellipse([cx - 110, 70, cx + 110, 390], fill=(20, 20, 20))
        d.ellipse([cx - 105, 75, cx + 105, 385], fill=col)
        kr = hole_r + 8
        d.ellipse([cx - kr, 40 - kr, cx + kr, 80], fill=(20, 20, 20))
        d.ellipse([cx - kr + 4, 40 - kr + 4, cx + kr - 4, 80], fill=col)
        d.ellipse([cx - hole_r, 40 - hole_r, cx + hole_r, 40 + hole_r], fill=(253, 254, 255))
        d.ellipse([cx - 80, 160, cx + 80, 300], fill=(20, 20, 20))
        d.ellipse([cx - 77, 163, cx + 77, 297], fill=CREAM)
        d.line([cx - 20, 220, cx + 30, 240], fill=(120, 120, 120), width=3)     # a stray mark on the plate
    return im


class SplitAndPlate(unittest.TestCase):
    def test_split_row_major_and_plate(self):
        leaves = LV.split_sheet(leaf_sheet(), names=["a", "b", "c"])
        self.assertEqual([l.name for l in leaves], ["a", "b", "c"])
        for l in leaves:
            cx, cy, a, b = l.plate
            self.assertAlmostEqual(a, 77, delta=3)
            self.assertAlmostEqual(b, 67, delta=3)
            # plate centre in the crop = the drawn centre (230) less the crop's top
            self.assertAlmostEqual(cx, l.image.width / 2, delta=3)
            self.assertTrue(l.plate_mask[int(cy), int(cx)])
        self.assertEqual(leaves[1].plate_color, CREAM)

    def test_two_rows(self):
        im = Image.new("RGB", (400, 600), "white")
        d = ImageDraw.Draw(im)
        for r, y in enumerate((60, 360)):
            for c, x in enumerate((40, 230)):
                d.ellipse([x, y, x + 140, y + 200], fill=(30 + 40 * (2 * r + c), 120, 40))
                d.ellipse([x + 30, y + 70, x + 110, y + 130], fill=CREAM)
        leaves = LV.split_sheet(im, cols=2, names=list("wxyz"))
        self.assertEqual([l.name for l in leaves], list("wxyz"))
        self.assertLess(leaves[0].image.getpixel((70, 100))[0], leaves[3].image.getpixel((70, 100))[0] + 200)
        reds = [np.array(l.image)[l.image.height // 2 - 60, l.image.width // 2][0] for l in leaves]
        self.assertEqual(reds, sorted(reds))                  # row-major: the red channel grows with the index

    def test_default_names_table(self):
        self.assertEqual(LV.default_leaf_names("/x/leaves-a.png", 6)[:2], ["oak", "maple"])
        self.assertEqual(LV.default_leaf_names("leaves-b.png", 6)[3], "bay-laurel")
        self.assertEqual(LV.default_leaf_names("other.png", 2), ["other-1", "other-2"])

    def test_wrong_leaf_name_count(self):
        with self.assertRaises(ValueError):
            LV.split_sheet(leaf_sheet(), names=["a", "b"])


class Text(unittest.TestCase):
    def test_fit_inside_ellipse_and_wrap(self):
        a, b = 77 * 2.25, 67 * 2.25
        em1, lines1, *_ = LV.fit_name("Oats", a, b, margin_px=1.6 * MM)
        self.assertEqual(lines1, ["Oats"])
        em2, lines2, *_ = LV.fit_name("Black Beans", a, b, margin_px=1.6 * MM)
        self.assertEqual(lines2, ["Black", "Beans"])
        self.assertLess(em2, em1)

    def test_too_long_name_raises(self):
        with self.assertRaises(ValueError):
            LV.fit_name("Extraordinarily long single word name", 40, 30)

    def test_text_inside_painted_plate(self):
        lf = LV.split_sheet(leaf_sheet(), names=list("abc"))[0]
        im, w_in, em = LV.render_leaf(lf, "Black Beans")
        self.assertAlmostEqual(w_in, 1.8)
        k = im.width / lf.image.width
        cx, cy, a, b = lf.plate
        arr = np.array(im).astype(int)
        yy, xx = np.mgrid[0:im.height, 0:im.width]
        ell = ((xx - (cx + .5) * k) / (a * k)) ** 2 + ((yy - (cy + .5) * k) / (b * k)) ** 2
        dark = arr.max(axis=2) < 110
        self.assertTrue((dark & (ell < 0.8)).sum() > 200, "no text drawn")

    def test_stray_mark_painted_over(self):
        from unittest import mock
        lf = LV.split_sheet(leaf_sheet(), names=list("abc"))[0]
        with mock.patch.object(LV, "fit_name", return_value=(12, [" "], 0, 0)):     # no text at all
            im, _, _ = LV.render_leaf(lf, "x")
        k = im.width / lf.image.width
        cx, cy, a, b = lf.plate
        arr = np.array(im).astype(int)
        yy, xx = np.mgrid[0:im.height, 0:im.width]
        ell = ((xx - (cx + .5) * k) / (a * k)) ** 2 + ((yy - (cy + .5) * k) / (b * k)) ** 2
        self.assertLessEqual(np.abs(arr[ell < 0.8] - np.array(CREAM)).max(), 3)

    def test_narrow_leaf_is_capped_in_height(self):
        lf = LV.split_sheet(leaf_sheet(), names=list("abc"))[0]
        w = LV.scale_for(lf, 1.8, 0.5)
        self.assertLess(w, 1.8)
        self.assertAlmostEqual(w * lf.image.height / lf.image.width, 0.5, places=6)


class Hole(unittest.TestCase):
    def test_trace_keeps_top_hole_only_when_asked(self):
        im = leaf_sheet().crop((20, 0, 280, 420))
        plain = T.trace_image(im, 1.8, bg_tol=10)
        self.assertIsNone(plain.top_hole)
        tr = T.trace_image(im, 1.8, bg_tol=10, keep_holes_near_top=True)
        self.assertEqual(len(tr.paths), 2)
        self.assertEqual(tr.n_outer, 1)
        self.assertEqual(T.segments_cross(tr.paths), 0)

    def test_small_hole_enlarged_to_4mm(self):
        tr = T.trace_image(leaf_sheet(hole_r=4).crop((20, 0, 280, 420)), 1.8, bg_tol=10, keep_holes_near_top=True)
        x, y, d = tr.top_hole
        self.assertEqual(d, T.TOP_HOLE_MM)
        hole = tr.paths[-1]
        w = (hole[:, 0].max() - hole[:, 0].min()) / MM
        self.assertAlmostEqual(w, 4.0, delta=0.2)
        # paper round the hole: the outer cut line is at least 2 mm from the hole's edge
        outer = np.zeros((tr.height, tr.width), np.uint8)
        cv2.polylines(outer, [tr.paths[0].astype(np.int32)], True, 1, 1)
        dist = cv2.distanceTransform((outer == 0).astype(np.uint8), cv2.DIST_L2, 5)
        self.assertGreaterEqual(dist[int(round(y)), int(round(x))] / MM - d / 2, T.TOP_HOLE_RING_MM - 0.15)
        # the hole is transparent in the print
        self.assertEqual(tr.image.getpixel((int(round(x)), int(round(y))))[3], 0)

    def test_big_hole_keeps_its_size(self):
        tr = T.trace_image(leaf_sheet(hole_r=12).crop((20, 0, 280, 420)), 1.8, bg_tol=10, keep_holes_near_top=True)
        self.assertGreaterEqual(tr.top_hole[2], T.TOP_HOLE_MIN_MM)
        self.assertAlmostEqual(tr.top_hole[2], 2 * 12 * 540 / 260 / MM, delta=0.5)

    def test_no_hole_is_a_warning_in_trace_and_an_error_for_leaves(self):
        im = Image.new("RGB", (200, 300), "white")
        ImageDraw.Draw(im).ellipse([30, 30, 170, 270], fill=(30, 120, 40))
        tr = T.trace_image(im, 1.8, bg_tol=10, keep_holes_near_top=True)
        self.assertIsNone(tr.top_hole)
        self.assertTrue(any("no hole" in w for w in tr.warnings))

    def test_leaf_tag_hole_at_final_size(self):
        lf = LV.split_sheet(leaf_sheet(), names=list("abc"))[2]
        st = LV.make_sticker(lf, "Flour")
        self.assertGreaterEqual(st.top_hole[2], 3.5)
        self.assertEqual(st.style, "c")
        self.assertEqual(len(st.paths), 2)
        self.assertAlmostEqual(st.width / DPI, 1.8 + 2 * T.BORDER_MM / 25.4, delta=0.15)   # clean mode trims ~0.5 mm of rim each side


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sheet = str(Path(self.tmp.name) / "leaves-x.png")
        leaf_sheet().save(self.sheet)

    def test_project(self):
        log = []
        folder = LV.make_project([self.sheet], ["Lentils", "Black Beans", "Oats"], ["one", "two", "three"],
                                 jobs_dir=self.tmp.name, date="2026-01-02", log=log.append)
        job = json.loads((folder / "job.json").read_text())
        self.assertEqual(job["name"], "Leaf tags (AI sheets)")
        self.assertEqual(job["paper"], "cardstock-65lb")
        self.assertEqual([p["id"] for p in job["pages"]], ["one", "two", "three"])
        for p in job["pages"]:
            self.assertEqual(p["stickers"], 3)
            self.assertEqual(len(p["marks_in"]), 4)
            svg = (folder / p["cut"]).read_text()
            # cardstock is perforated: each leaf outline (no straight run) is two cut segments, plus 3 closed stem holes
            self.assertEqual(svg.count('stroke="red"'), 9)
            self.assertEqual(svg.count('Z"/>'), 3)
            self.assertTrue((folder / p["print"]).exists())
        with self.assertRaises(FileExistsError):
            LV.make_project([self.sheet], ["A"], ["one", "two", "three"], jobs_dir=self.tmp.name, date="2026-01-02")

    def test_many_names_make_more_pages(self):
        names = [f"Tag {i}" for i in range(40)]
        folder = LV.make_project([self.sheet], names, ["one", "two", "three"], jobs_dir=self.tmp.name,
                                 date="2026-01-03", log=lambda *_: None)
        job = json.loads((folder / "job.json").read_text())
        self.assertGreater(len(job["pages"]), 3)
        self.assertEqual(sum(p["stickers"] for p in job["pages"]), 120)

    def test_unknown_paper(self):
        with self.assertRaises(ValueError):
            LV.make_project([self.sheet], ["A"], paper="gold-leaf", jobs_dir=self.tmp.name)

    def test_cli_with_names_file(self):
        nf = Path(self.tmp.name) / "names.txt"
        nf.write_text("# pantry\nLentils\nSugar\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(["leaves", self.sheet, "--names-file", str(nf), "--names", "Oats", "--leaf-names",
                           "a,b,c", "--jobs-dir", self.tmp.name, "--date", "2026-01-04", "--slug", "t"])
        self.assertEqual(rc, 0)
        job = json.loads((Path(self.tmp.name) / "2026-01-04-t" / "job.json").read_text())
        self.assertEqual(job["pages"][0]["stickers"], 3)

def single_leaf(hole_r=8, narrow=False):
    """One leaf: a pointed ellipse with a knob and hole at the top, a cream round plate, and a faint
    coloured halo ring (must be ignored)."""
    w = 260 if narrow else 440
    im = Image.new("RGB", (w + 40, 900), (255, 255, 255))
    d = ImageDraw.Draw(im)
    cx = (w + 40) // 2
    d.ellipse([cx - w // 2, 150, cx + w // 2, 880], fill=(150, 190, 140))
    d.ellipse([cx - 30, 60, cx + 30, 130], fill=(150, 190, 140))
    d.rectangle([cx - 8, 120, cx + 8, 170], fill=(150, 190, 140))
    d.ellipse([cx - hole_r, 95 - hole_r, cx + hole_r, 95 + hole_r], fill=(255, 255, 255))
    d.ellipse([cx - 110, 400, cx + 110, 620], fill=(230, 120, 60))
    d.ellipse([cx - 106, 404, cx + 106, 616], fill=CREAM)
    return im


class SingleLeaf(unittest.TestCase):
    def test_single_file_is_one_leaf_named_by_file(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "baylaurel.png"
            single_leaf().save(f)
            leaves = LV.split_sheet(f)
            self.assertEqual([l.name for l in leaves], ["bay-laurel"])
            self.assertAlmostEqual(leaves[0].plate[2], 106, delta=3)
            self.assertAlmostEqual(leaves[0].plate[3], 106, delta=3)

    def test_single_flag_drops_loose_pieces(self):
        im = single_leaf()
        ImageDraw.Draw(im).ellipse([5, 5, 120, 120], fill=(0, 0, 200))     # a separate blob
        ImageDraw.Draw(im).ellipse([30, 30, 95, 95], fill=CREAM)           # with a plate of its own
        self.assertEqual(len(LV.split_sheet(im, names=["a", "b"])), 2)
        self.assertEqual(len(LV.split_sheet(im, names=["a"], single=True)), 1)

    def test_small_hole_enlarged_and_ring_kept(self):
        lf = LV.split_sheet(single_leaf(hole_r=7), names=["x"])[0]
        st = LV.make_sticker(lf, "Flour", max_height_in=3.08)
        self.assertEqual(st.top_hole[2], T.TOP_HOLE_MM)
        self.assertEqual(T.segments_cross(st.paths), 0)
        # 2 mm of cardstock between the hole and the cut line
        hx, hy, hd = st.top_hole
        outer = max(st.paths, key=lambda p: np.ptp(p[:, 0]) * np.ptp(p[:, 1]))
        gap = min(np.hypot(outer[:, 0] - hx, outer[:, 1] - hy)) / MM - hd / 2
        self.assertGreaterEqual(gap, 1.9)

    def test_narrow_leaf_height_capped_and_plate_warning(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "willow.png"
            single_leaf(narrow=True).save(f)
            log = []
            folder = LV.make_project([f], ["Lentils", "Oats"], jobs_dir=t, date="2026-01-05",
                                     overrides={"willow": ["Willow"] * 3}, log=log.append)
            job = json.loads((folder / "job.json").read_text())
            self.assertEqual(job["pages"][0]["stickers"], 3)
            h = float(job["pages"][0]["description"].split(" x ")[1].split(" in")[0])
            self.assertLessEqual(h, 3.2)

    def test_plate_warning(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "tiny.png"
            # a plate 212 px wide on a leaf 440 wide is ~0.87 in at 1.8 in: under the 0.9 in limit
            single_leaf().save(f)
            log = []
            LV.make_project([f], ["A"], single=True, jobs_dir=t, date="2026-01-06", log=log.append)
            self.assertTrue(any("plate is only" in l for l in log), log)

    def test_eleven_names_on_every_ordinary_leaf_one_page_each(self):
        with tempfile.TemporaryDirectory() as t:
            for n in ("oak", "willow"):
                single_leaf(narrow=n == "willow").save(Path(t) / f"{n}.png")
            names = "Lentils,Chickpeas,Black Beans,White Rice,Basmati Rice,Quinoa,Oats,Flour,Sugar,Pasta,Coffee"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli.main(["leaves", str(Path(t) / "oak.png"), str(Path(t) / "willow.png"), "--names", names,
                               "--jobs-dir", t, "--date", "2026-01-08", "--slug", "e", "--name", "Eleven"])
            self.assertEqual(rc, 0)
            job = json.loads((Path(t) / "2026-01-08-e" / "job.json").read_text())
            self.assertEqual([(p["id"], p["stickers"]) for p in job["pages"]], [("oak", 11), ("willow", 11)])

    def test_parse_only(self):
        self.assertEqual(LV.parse_only(["coffee=Coffee*3", "x=A, B"]), {"coffee": ["Coffee"] * 3, "x": ["A", "B"]})

    def test_cli_single(self):
        with tempfile.TemporaryDirectory() as t:
            for n in ("oak", "coffee"):
                single_leaf().save(Path(t) / f"{n}.png")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli.main(["leaves", str(Path(t) / "oak.png"), str(Path(t) / "coffee.png"), "--names",
                               "Lentils,Oats", "--only", "coffee=Coffee*4", "--jobs-dir", t, "--date",
                               "2026-01-07", "--slug", "s", "--name", "Leaf tags (single leaves)"])
            self.assertEqual(rc, 0)
            job = json.loads((Path(t) / "2026-01-07-s" / "job.json").read_text())
            self.assertEqual([(p["id"], p["stickers"]) for p in job["pages"]], [("oak", 2), ("coffee", 4)])


SINGLES = PICTURES / "leaf"
LEAF_FILES = "oak maple birch holly coffee aspen beech willow magnolia eucalyptus baylaurel ginkgo olive".split()


@unittest.skipUnless(all((SINGLES / f"{n}.png").exists() for n in LEAF_FILES), "the single leaf pictures are not here")
class RealSingles(unittest.TestCase):
    def test_thirteen_leaves(self):
        for n in LEAF_FILES:
            lf = LV.split_sheet(SINGLES / f"{n}.png")[0]
            self.assertEqual(lf.warnings, [], n)
            st = LV.make_sticker(lf, "Basmati Rice", max_height_in=3.2 - 2 * T.BORDER_MM / 25.4)
            self.assertGreaterEqual(st.top_hole[2], 3.5, n)
            self.assertEqual(T.segments_cross(st.paths), 0, n)
            self.assertEqual(st.n_outer, 1, n)
            self.assertLessEqual(st.height / DPI, 3.2 + 0.01, n)


@unittest.skipUnless((PICTURES / "leaves-a.png").exists() and (PICTURES / "leaves-b.png").exists(),
                     "the two leaf sheets are not here")
class RealSheets(unittest.TestCase):
    def test_twelve_leaves_with_plate_and_hole(self):
        leaves = []
        for f in ("leaves-a.png", "leaves-b.png"):
            leaves += LV.split_sheet(PICTURES / f)
        self.assertEqual([l.name for l in leaves][:2] + [l.name for l in leaves][-1:], ["oak", "maple", "olive"])
        self.assertEqual(len(leaves), 12)
        for l in leaves:
            cx, cy, a, b = l.plate
            self.assertGreater(a, 55)
            self.assertEqual(l.warnings, [])
            st = LV.make_sticker(l, "Basmati Rice")
            self.assertGreaterEqual(st.top_hole[2], 3.5, l.name)
            self.assertEqual(T.segments_cross(st.paths), 0, l.name)
            self.assertEqual(st.n_outer, 1, l.name)
            self.assertLessEqual(st.height / DPI, LV.MAX_HEIGHT_IN + 0.2, l.name)


if __name__ == "__main__":
    unittest.main()
