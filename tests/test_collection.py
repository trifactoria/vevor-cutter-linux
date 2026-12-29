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
            self.assertGreaterEqual(tr.art_gap_mm, C.BORDER_MM - 0.4)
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
                             ["2030-01-02-nouveau-hang-tags", "2030-01-02-nouveau-labels-by-shape",
                              "2030-01-02-nouveau-labels-mixed-set", "2030-01-02-nouveau-lid-stickers"])
            by = json.loads((folders["by-shape"] / "job.json").read_text())
            self.assertEqual(by["name"], "Nouveau labels: one shape per page")
            self.assertGreaterEqual(len(by["pages"]), 3)
            self.assertTrue(all(p["paper"] == "labels-2x-half-letter" for p in by["pages"]))
            mixed = json.loads((folders["mixed"] / "job.json").read_text())
            self.assertEqual([p["id"] for p in mixed["pages"]],
                             ["mixed-a", "mixed-b", "mixed-a-holes", "mixed-b-holes"])
            self.assertIn("with twine holes", mixed["pages"][2]["title"])
            tags = json.loads((folders["tags"] / "job.json").read_text())
            self.assertEqual(tags["name"], "Nouveau hang tags (with twine holes)")
            self.assertEqual(tags["paper"], "cardstock-65lb")
            self.assertEqual([p["id"] for p in tags["pages"]], ["tags-a", "tags-b"])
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
            self.assertEqual([p["id"] for p in job["pages"]], ["mixed-a-holes", "mixed-b-holes"])   # holes by default
            self.assertEqual(json.loads((folders["tags"] / "job.json").read_text())["paper"], "cardstock-65lb")
            _, no_hole = self.run_collection(synthetic_sheet(), tmp, ["Oats"], paper="cardstock-65lb", hole=False,
                                             overwrite=True)
            job = json.loads((folders["mixed"] / "job.json").read_text())
            self.assertEqual([p["id"] for p in job["pages"]], ["mixed-a", "mixed-b", "mixed-a-holes", "mixed-b-holes"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            sheet = Path(tmp) / "sheet.png"
            synthetic_sheet().save(sheet)
            jobs = Path(tmp) / "jobs"
            rc = cli.main(["collection", str(sheet), "--names", "Oats,Flour", "--jobs-dir", str(jobs),
                           "--date", "2030-01-03", "--font", "fondamento"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(list(jobs.iterdir())), 4)
            self.assertEqual(cli.main(["collection", str(sheet), "--jobs-dir", str(jobs), "--date", "2030-01-03"]), 1)


def halo_sheet(noise=6.0):
    """One oval label (art 300 x 190 px, a 40 px green rim, cream plate) on textured paper, with a feathered
    shadow and a cream halo round it and noise on everything.  Returns (image, art ellipse (cx, cy, a, b))."""
    rng = np.random.default_rng(3)
    W, H = 500, 400
    paper = np.array([252, 244, 232], float)
    im = np.ones((H, W, 3)) * paper
    cx, cy, a, b = 250, 200, 150, 95
    yy, xx = np.mgrid[:H, :W]
    r = np.sqrt(((xx - cx) / a) ** 2 + ((yy - cy) / b) ** 2)          # 1 at the art's edge
    edge_px = (r - 1) * (a + b) / 2                                   # signed distance, about, in px
    halo = np.clip(1 - edge_px / 10, 0, 1) * (edge_px > 0)            # fades out over 10 px
    im = im * (1 - 0.5 * halo[..., None]) + np.array([225, 205, 170]) * 0.5 * halo[..., None]
    art = np.clip(0.5 - edge_px / 2, 0, 1)                            # 2 px feathered edge
    ink = np.where(r[..., None] < 0.72, np.array([250, 236, 205]), np.array([30, 77, 58]))
    im = im * (1 - art[..., None]) + ink * art[..., None]
    im += rng.normal(0, noise, im.shape)
    return Image.fromarray(np.clip(im, 0, 255).astype(np.uint8)), (cx, cy, a, b)


def turning(path, step_mm=1.0):
    """Absolute turning angle (degrees) at each point of a closed path resampled every step_mm."""
    P = np.asarray(path, float)
    P = T._resample_closed(P, step_mm * MM)
    a = P - np.roll(P, 1, axis=0)
    b = np.roll(P, -1, axis=0) - P
    return np.degrees(np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1))))


class CleanOutline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.im, cls.ell = halo_sheet()
        cls.piece = C.classify(C.split_sheet(cls.im), tall_in=3.0, wide_in=3.0)[0]

    def test_tight_mask_is_close_to_the_art_not_the_halo(self):
        p = self.piece
        cx, cy, a, b = self.ell
        k = p.scale_in() * DPI                       # final px per sheet px
        W, H = C.final_size_px(p)
        x0, y0 = p.bbox[:2]
        tight = C.tight_mask(p)
        loose = cv2.resize(p.mask.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST)
        true = np.zeros((H, W), np.uint8)
        cv2.ellipse(true, (int((cx - x0) * k), int((cy - y0) * k)), (int(a * k), int(b * k)), 0, 0, 360, 1, -1)
        # the tight mask's edge is within 0.5 mm of the real art edge, all round
        d_true = cv2.distanceTransform(1 - cv2.morphologyEx(true, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)),
                                       cv2.DIST_L2, 5)
        edge_t = cv2.morphologyEx(tight, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
        self.assertLess(d_true[edge_t].max() / MM, 0.5)
        self.assertLess(np.abs(int(tight.sum()) - int(true.sum())) / true.sum(), 0.02)
        self.assertGreater(loose.sum(), 1.02 * tight.sum())       # the loose mask has the halo in it

    def test_tight_mask_is_one_filled_piece(self):
        t = C.tight_mask(self.piece)
        n, _ = cv2.connectedComponents(t, connectivity=8)
        self.assertEqual(n, 2)
        self.assertEqual(int(T.fill_outer(t).sum()), int(t.sum()))

    def test_outline_is_smooth_and_tight(self):
        tr = C.make_sticker(self.piece, "Oats")
        self.assertEqual(tr.problems, [])
        self.assertGreaterEqual(tr.art_gap_mm, C.BORDER_MM - 0.4)
        self.assertLess(tr.art_gap_mm, C.BORDER_MM + 0.6)             # tight: not 2 mm and more of halo
        t = turning(tr.paths[0])
        self.assertLess(t.max(), 25)                                  # no kinks on an oval (degrees per mm)
        perim = len(t)                                                # mm
        self.assertLess(t.sum() / 360, 1.15)                          # total turning: 1 turn plus 15 %

    def test_smooth_closed_removes_noise_keeps_corners(self):
        rng = np.random.default_rng(5)
        s = np.linspace(0, 1, 400, endpoint=False)
        t = 2 * np.pi * s
        circle = np.stack([300 + 200 * np.cos(t), 300 + 200 * np.sin(t)], 1) + rng.normal(0, 1.5, (400, 2))
        out = T.smooth_closed(circle)
        self.assertGreater(turning(circle).sum(), 2 * turning(out).sum())
        self.assertLess(np.abs(np.hypot(out[:, 0] - 300, out[:, 1] - 300) - 200).max(), 3)
        sq = np.array([[100, 100], [500, 100], [500, 500], [100, 500]], float)
        sqd = np.concatenate([np.linspace(sq[i], sq[(i + 1) % 4], 400, endpoint=False) for i in range(4)])
        sqd += rng.normal(0, 0.8, sqd.shape)
        out = T.smooth_closed(sqd)
        for c in sq:                                                  # a real corner stays within 0.4 mm
            self.assertLess(np.hypot(*(out - c).T).min() / MM, 0.4)

    def test_leaf_style_clean_trace_keeps_a_hole(self):
        im, _ = halo_sheet()
        tr = T.trace_image(im, 2.5, 0.9, clean=True)
        self.assertEqual(T.segments_cross(tr.paths), 0)
        self.assertEqual(tr.n_outer, 1)


class Twine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pieces = C.classify(C.split_sheet(synthetic_sheet()), tall_in=3.0, wide_in=3.0)
        cls.labels = [p for p in cls.pieces if p.cls == "label"]

    def check(self, p, scale=1.0):
        tr = C.make_sticker(p, "Oats", scale, twine=True)
        plan = C.plan_twine(p, scale)
        self.assertEqual(tr.problems, [])
        self.assertEqual(T.segments_cross(tr.paths), 0)
        self.assertIsNotNone(tr.twine)
        self.assertEqual(tr.n_outer, 1)
        self.assertEqual(len(tr.paths), 2)                            # the cut line and the hole
        W, H = C.final_size_px(p, scale)
        r = C.TWINE_MM / 2 * MM
        # the hole is 4 mm wide and inside the cut line, 2.5 mm from its edge
        hole = tr.paths[-1]
        self.assertAlmostEqual((hole[:, 0].max() - hole[:, 0].min()) / MM, C.TWINE_MM, delta=0.15)
        cut = np.zeros((tr.height, tr.width), np.uint8)
        cv2.fillPoly(cut, [tr.paths[0].astype(np.int32)], 1)
        dt = cv2.distanceTransform(np.pad(cut, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        x, y, d = tr.twine
        self.assertGreaterEqual((dt[int(round(y)), int(round(x))] - r) / MM, C.TWINE_CLEAR_MM - 0.3)
        # away from the plate: the plate (shifted into the sticker's frame) is >= 2.5 mm from the hole
        if p.plate:
            ox, oy = tr.offset
            pm = cv2.resize(p.plate.mask.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST)
            dp = cv2.distanceTransform(1 - pm, cv2.DIST_L2, 5)
            self.assertGreaterEqual((dp[int(round(plan["y"])), int(round(plan["x"]))] - r) / MM, C.TWINE_CLEAR_MM - 0.15)
            a = np.array(C.render_piece(p, "Oats", scale, twine=plan)[0]).astype(int)
            b = np.array(C.render_piece(p, "Oats", scale)[0]).astype(int)
            self.assertFalse(((a != b).any(axis=2) & (pm > 0)).any())          # plate and name untouched
        return tr, plan

    def test_every_label_gets_a_valid_hole(self):
        for p in self.labels:
            tr, plan = self.check(p)
            self.assertFalse(tr.ear and plan["ear"] is None)

    def test_tall_label_hole_is_at_the_top_centre(self):
        p = next(q for q in self.labels if q.tall)
        plan = C.plan_twine(p)
        W, H = C.final_size_px(p)
        ys, xs = np.where(C.tight_mask(p) > 0)
        self.assertLess(abs(plan["x"] - (xs.min() + xs.max()) / 2), 0.1 * W)
        self.assertLess(plan["y"] - ys.min(), 0.3 * H)

    def test_smaller_scale_keeps_the_hole_4_mm(self):
        self.check(self.labels[0], 0.8)

    def test_ear_when_the_shape_has_no_room(self):
        # a round label whose plate fills it to a 1.5 mm frame: no room in the art, so an ear
        im = Image.new("RGB", (500, 500), (252, 244, 232))
        d = ImageDraw.Draw(im)
        d.ellipse([60, 100, 440, 480], fill=GREEN)
        d.ellipse([76, 116, 424, 464], fill=CREAM)
        p = C.classify(C.split_sheet(im), tall_in=3.0, wide_in=3.0)[0]
        self.assertIsNotNone(p.plate)
        plan = C.plan_twine(p)
        self.assertEqual(plan["ear"], C.EAR_MM)
        plain = C.make_sticker(p, "Oats")
        tr = C.make_sticker(p, "Oats", twine=True)
        self.assertEqual(tr.problems, [])
        self.assertTrue(tr.ear)
        self.assertEqual(T.segments_cross(tr.paths), 0)
        self.assertEqual(tr.n_outer, 1)                               # the ear is joined to the cut shape
        self.assertGreater(tr.height, plain.height + 3 * MM)          # it sticks out at the top
        x, y, d = tr.twine
        self.assertLess(y, tr.paths[0][:, 1].min() + C.EAR_MM * MM)   # the hole is inside the ear
        self.assertAlmostEqual(abs(x - tr.width / 2) / MM, 0, delta=1.0)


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
        self.assertEqual(len(job["pages"]), 4)
        self.assertTrue(all(p["stickers"] == 11 for p in job["pages"]))
        shapes = []
        for pg in job["pages"][:2]:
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
