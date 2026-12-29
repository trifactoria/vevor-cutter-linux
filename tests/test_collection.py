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
    raise unittest.SkipTest(f"collection tests need numpy, Pillow and opencv: {e}")

from stickers import __main__ as cli
from stickers import collection as C
from stickers import trace as T
from stickers.layout import DPI, MM

REAL = Path(os.environ.get("VEVOR_COLLECTION_SHEET", "/home/andy/manager/share/images/nouveau-collection.png"))
GREEN, GOLD, CREAM = (30, 77, 58), (214, 178, 80), (250, 236, 205)


def synthetic_sheet():
    """Textured, graded cream paper with a faint halo round every piece: a tall lens label, a pill label
    and an ellipse label (the last two 3 px apart, halos touching), a round ornament, a thin divider."""
    rng = np.random.default_rng(1)
    W, H = 1200, 800
    base = np.array([252, 244, 232], float)
    grad = np.linspace(-4, 4, W)[None, :, None] * np.ones((H, 1, 3))
    paper = np.clip(base + grad + rng.normal(0, 2.0, (H, W, 3)), 0, 255).astype(np.uint8)
    im = Image.fromarray(paper)
    d = ImageDraw.Draw(im)

    # tall lens label (pointed top and bottom)
    for grow, col in ((6, (255, 250, 242)), (0, (20, 20, 10)), (-3, GREEN)):
        d.polygon(rot_pts(140, 250, 105 + grow, 215 + grow), fill=col)
    d.polygon(rot_pts(140, 250, 62, 125), fill=GOLD)
    d.polygon(rot_pts(140, 250, 58, 121), fill=CREAM)
    d.line([(120, 240), (160, 262)], fill=(130, 130, 130), width=3)       # a stray mark on the plate
    # pill label and ellipse label, 3 px apart
    for grow, col in ((6, (255, 250, 242)), (0, (20, 20, 10)), (-3, GREEN)):
        d.rounded_rectangle([300 - grow, 80 - grow, 600 + grow, 230 + grow], 75 + grow, fill=col)
    d.rounded_rectangle([330, 115, 570, 195], 40, fill=GOLD)
    d.rounded_rectangle([334, 119, 566, 191], 36, fill=CREAM)
    for grow, col in ((6, (255, 250, 242)), (0, (20, 20, 10)), (-3, GREEN)):
        d.ellipse([603 - grow, 60 - grow, 903 + grow, 250 + grow], fill=col)
    d.ellipse([650, 105, 856, 205], fill=GOLD)
    d.ellipse([654, 109, 852, 201], fill=CREAM)
    # round ornament without a plate
    d.ellipse([990, 130, 1090, 230], fill=(255, 250, 242))
    d.ellipse([995, 135, 1085, 225], fill=(20, 20, 10))
    d.ellipse([998, 138, 1082, 222], fill=GREEN)
    d.ellipse([1025, 165, 1055, 195], fill=GOLD)
    # thin divider
    d.rounded_rectangle([330, 600, 650, 655], 25, fill=(255, 250, 242))
    d.rounded_rectangle([335, 605, 645, 650], 22, fill=(20, 20, 10))
    d.rounded_rectangle([338, 608, 642, 647], 20, fill=GREEN)
    d.line([(350, 628), (630, 628)], fill=GOLD, width=4)
    return im


def rot_pts(cx, cy, a, b):
    t = np.linspace(-1, 1, 80)
    R = (a * a + b * b) / (2 * a)
    dd = R - a
    ang = np.arcsin(min(b / R, 1)) * t
    right = np.stack([R * np.cos(ang) - dd, R * np.sin(ang)], 1)
    pts = np.concatenate([right, right[::-1] * [-1, 1]])
    return [(cx + x, cy + y) for x, y in pts]


def spike_sheet():
    """A round label with a 1 mm wide, 7 mm long needle at its top (at 3.4 in = 300 dpi scale 1)."""
    im = Image.new("RGB", (400, 400), (252, 244, 232))
    d = ImageDraw.Draw(im)
    d.ellipse([100, 120, 300, 320], fill=GREEN)
    d.ellipse([140, 160, 260, 280], fill=CREAM)
    d.polygon([(200, 20), (203, 125), (197, 125)], fill=GREEN)
    return im


class Split(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pieces = C.classify(C.split_sheet(synthetic_sheet()), tall_in=3.0, wide_in=3.0)

    def test_five_pieces_touching_halos_split(self):
        self.assertEqual(len(self.pieces), 5)
        self.assertEqual(sorted(p.cls for p in self.pieces), ["divider", "label", "label", "label", "ornament"])

    def test_plates_and_shapes(self):
        labels = [p for p in self.pieces if p.cls == "label"]
        shapes = sorted(p.plate.shape for p in labels)
        self.assertIn("pill", shapes)
        self.assertIn("ellipse", shapes)
        for p in labels:
            self.assertGreaterEqual(p.plate.fit, 0.85)
            self.assertTrue(p.plate.mask[p.plate.bbox[1] + p.plate.bbox[3] // 2, p.plate.bbox[0] + p.plate.bbox[2] // 2])
        for p in self.pieces:
            if p.cls != "label":
                self.assertIsNone(p.plate)

    def test_table_lists_every_piece(self):
        t = C.table(self.pieces).splitlines()
        self.assertEqual(len(t), 6)
        self.assertIn("pill", C.table(self.pieces))


class Stickers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pieces = C.classify(C.split_sheet(synthetic_sheet()), tall_in=3.0, wide_in=3.0)

    def test_every_sticker_passes_the_quality_rules(self):
        for p in self.pieces:
            tr = C.make_sticker(p, "Black Beans" if p.plate else None)
            self.assertEqual(tr.problems, [], p.name())
            self.assertEqual(T.segments_cross(tr.paths), 0)
            self.assertGreaterEqual(tr.art_gap_mm, T.BORDER_MM - 0.4)
            self.assertLess(tr.tips["tip_loss"], 0.002)

    def test_name_ink_is_inside_the_plate_and_green(self):
        for p in (q for q in self.pieces if q.cls == "label"):
            im, mask, em, lines = C.render_piece(p, "Quinoa")
            blank = C.render_piece(p, None)[0]
            changed = np.abs(np.array(im).astype(int) - np.array(blank).astype(int)).max(axis=2) > 0
            self.assertGreater(changed.sum(), 500)
            pm = cv2.resize(p.plate.mask.astype(np.uint8), (im.width, im.height), interpolation=cv2.INTER_NEAREST) > 0
            self.assertFalse((changed & ~pm).any(), p.name())
            ink = np.abs(np.array(im).astype(int) - np.array(C.INK)).max(axis=2) <= 5
            self.assertGreater((ink & changed).sum(), 50)
            self.assertGreater(em, 0.1)

    def test_two_lines_for_a_long_name_on_a_small_plate(self):
        tall = next(p for p in self.pieces if p.cls == "label" and p.tall)
        self.assertEqual(len(C.render_piece(tall, "Basmati Rice")[3]), 2)

    def test_named_sticker_shares_the_cut_line(self):
        p = next(q for q in self.pieces if q.cls == "label")
        base = C.make_sticker(p, None)
        a = C.make_sticker(p, "Oats", base=base)
        b = C.make_sticker(p, "Oats")
        self.assertEqual(a.image.size, b.image.size)
        self.assertTrue(all((x == y).all() for x, y in zip(a.paths, b.paths)))
        self.assertLess(np.abs(np.array(a.image).astype(int) - np.array(b.image).astype(int)).mean(), 0.5)

    def test_needle_is_found_and_the_cut_is_round(self):
        pieces = C.split_sheet(spike_sheet())
        self.assertEqual(len(pieces), 1)
        pieces[0].cls, pieces[0].long_in = "ornament", 3.0
        pieces[0].plate = None
        tr = C.make_sticker(pieces[0])
        self.assertTrue(tr.tips["needles"])
        self.assertGreater(max(n[2] for n in tr.tips["needles"]), 3.0)
        self.assertLess(tr.tips["tip_loss"], 0.002)
        self.assertEqual(tr.problems, [])

    def test_quality_check_catches_a_cut_through_the_art(self):
        p = next(q for q in self.pieces if q.cls == "ornament")
        tr = C.make_sticker(p)
        tr.paths = [(tr.paths[0] * 0.6 + 0.4 * tr.paths[0].mean(axis=0)).astype(np.int64)]
        self.assertTrue(C.quality_check(tr))


class Projects(unittest.TestCase):
    def run_collection(self, sheet, jobs, names, **kw):
        logs = []
        folders = C.make_projects(sheet, names, jobs_dir=jobs, date="2030-01-02", log=logs.append, **kw)
        return folders, logs

    def test_synthetic_three_projects(self):
        with tempfile.TemporaryDirectory() as tmp:
            folders, logs = self.run_collection(synthetic_sheet(), tmp, ["Oats", "Flour", "Black Beans", "Coffee"])
            self.assertEqual(sorted(f.name for f in folders.values()),
                             ["2030-01-02-nouveau-labels-by-shape", "2030-01-02-nouveau-labels-mixed-set",
                              "2030-01-02-nouveau-lid-stickers"])
            by = json.loads((folders["by-shape"] / "job.json").read_text())
            self.assertEqual(by["name"], "Nouveau labels: one shape per page")
            self.assertGreaterEqual(len(by["pages"]), 3)
            self.assertTrue(all(p["paper"] == "labels-2x-half-letter" for p in by["pages"]))
            mixed = json.loads((folders["mixed"] / "job.json").read_text())
            self.assertEqual([p["id"] for p in mixed["pages"]], ["mixed-a", "mixed-b"])
            self.assertTrue(any("only 3 label shapes" in m for m in logs))      # 4 names, 3 shapes
            lids = json.loads((folders["lids"] / "job.json").read_text())
            self.assertEqual([p["id"] for p in lids["pages"]], ["ornament", "divider"])
            self.assertGreater(lids["pages"][0]["stickers"], 5)
            with self.assertRaises(FileExistsError):                          # nothing is overwritten
                self.run_collection(synthetic_sheet(), tmp, ["Oats"])

    def test_cardstock_has_no_seam_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            folders, _ = self.run_collection(synthetic_sheet(), tmp, ["Oats", "Flour"], paper="cardstock-65lb")
            job = json.loads((folders["mixed"] / "job.json").read_text())
            self.assertEqual(job["paper"], "cardstock-65lb")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            sheet = Path(tmp) / "sheet.png"
            synthetic_sheet().save(sheet)
            jobs = Path(tmp) / "jobs"
            rc = cli.main(["collection", str(sheet), "--names", "Oats,Flour", "--jobs-dir", str(jobs),
                           "--date", "2030-01-03", "--font", "fondamento"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(list(jobs.iterdir())), 3)
            self.assertEqual(cli.main(["collection", str(sheet), "--jobs-dir", str(jobs), "--date", "2030-01-03"]), 1)


@unittest.skipUnless(REAL.exists(), "the real collection sheet is not here")
class RealSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.logs = []
        cls.folders = C.make_projects(REAL, None, jobs_dir=cls.tmp.name, date="2030-01-04", log=cls.logs.append)
        cls.pieces = C.classify(C.split_sheet(REAL))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_split_and_classes(self):
        counts = {}
        for p in self.pieces:
            counts[p.cls] = counts.get(p.cls, 0) + 1
        self.assertEqual(counts, {"label": 13, "ornament": 5, "divider": 4, "medallion": 6})
        self.assertEqual([p.index for p in self.pieces], list(range(1, 29)))

    def test_mixed_set_one_page_each_eleven_different_shapes(self):
        job = json.loads((self.folders["mixed"] / "job.json").read_text())
        self.assertEqual(len(job["pages"]), 2)
        self.assertTrue(all(p["stickers"] == 11 for p in job["pages"]))
        shapes = []
        for pg in job["pages"]:
            ids = [int(x.rsplit("shape ", 1)[1]) for x in pg["description"].split("; ")]
            self.assertEqual(len(set(ids)), 11)
            shapes.append(dict(zip([x.split(":")[0] for x in pg["description"].split("; ")], ids)))
        self.assertTrue(all(shapes[0][n] != shapes[1][n] for n in shapes[0]))

    def test_projects_pass_the_hard_checks(self):
        for k in ("by-shape", "lids"):
            job = json.loads((self.folders[k] / "job.json").read_text())
            self.assertGreaterEqual(len(job["pages"]), 3)
            for pg in job["pages"]:
                self.assertTrue((self.folders[k] / pg["cut"]).exists())
        lids = json.loads((self.folders["lids"] / "job.json").read_text())
        self.assertEqual([p["id"] for p in lids["pages"]], ["ornament", "divider", "medallion"])
        self.assertGreaterEqual(lids["pages"][1]["stickers"], 11)

    def test_every_label_is_safe_to_cut(self):
        for p in C.labels_in(self.pieces):
            tr = C.make_sticker(p, "Oats")
            self.assertEqual(tr.problems, [])
            self.assertLess(tr.tips["tip_loss"], 0.002)

    def test_unusable_piece_reported(self):
        self.assertTrue(self.pieces[21].unusable)
        self.assertTrue(any("piece 22" in m for m in self.logs))


if __name__ == "__main__":
    unittest.main()
