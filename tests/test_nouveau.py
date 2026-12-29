import json
import tempfile
import unittest
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image
except ImportError as e:
    raise unittest.SkipTest(f"nouveau tests need numpy, Pillow and opencv: {e}")

from pnc import papers
from stickers import artlabels as A
from stickers import job as J
from stickers import layout as L
from stickers import nouveau as N
from stickers.layout import DPI

_CACHE = {}


def labels(style):
    if style not in _CACHE:
        _CACHE[style] = N.build(N.DEFAULT_ITEMS, style)
    return _CACHE[style]


def raster(label):
    h, w = label.mask.shape
    m = np.zeros((h, w), np.uint8)
    paths = label.sticker.paths
    cv2.fillPoly(m, [(paths[0] * A.K).astype(np.int32)], 1)
    for hp in paths[1:]:
        cv2.fillPoly(m, [(hp * A.K).astype(np.int32)], 0)
    return m > 0


def each(styles):
    for style in styles:
        for lab in labels(style):
            yield f"{style}/{lab.sticker.label}", lab


class Assets(unittest.TestCase):
    def test_font_and_licence_bundled(self):
        self.assertTrue(N.FONT_FILE.exists())
        self.assertTrue((N.FONT_FILE.parent / "OFL-Fondamento.txt").exists())

    def test_style_counts_and_names(self):
        self.assertEqual(list(N.LABEL_STYLES), ["panel", "corners", "vine", "iris", "blobs", "badge"])
        self.assertEqual(list(N.TAG_STYLES), ["deco", "arch", "leaf", "notch", "ornate"])
        self.assertEqual(len(N.DEFAULT_ITEMS), 10)


class Geometry(unittest.TestCase):
    def test_rules_hold_for_every_style(self):
        r = 0.75 * A.MMK - 2
        for tag, lab in each(N.REGISTRY):
            outer = raster(lab)
            self.assertGreater((outer & lab.mask).sum() / (outer | lab.mask).sum(), 0.995, tag)
            # nothing finer than 1.5 mm, no gap or bay narrower than that
            m = np.pad(outer, 80)
            area = m.sum()
            self.assertLess((m & ~A.dilate(A.erode(m, r), r)).sum() / area, 0.004, f"{tag}: too thin")
            self.assertLess((A.erode(A.dilate(m, r), r) & ~m).sum() / area, 0.004, f"{tag}: gap too narrow")
            # printed detail at least 1 mm inside every cut path
            d = A._dt(outer)
            self.assertGreaterEqual(d[lab.detail].min() / A.MMK + 0.05, 1.0, tag)
            self.assertGreaterEqual(lab.text["em_in"], 0.17, tag)
            self.assertEqual(" ".join(lab.text["lines"]), lab.sticker.label)

    def test_label_sizes_fit_five_to_a_half_sheet(self):
        for style in N.LABEL_STYLES:
            pages = A.arrange([l.sticker for l in labels(style)])
            self.assertEqual(len(pages), 1, style)
            self.assertEqual(len(pages[0]), 10, style)
            self.assertEqual(L.check_paths(J.page_paths_in(pages[0])), [], style)

    def test_plants_follow_the_ingredient(self):
        areas = {l.sticker.label: cv2.contourArea(l.sticker.paths[0].astype(np.float32)) for l in labels("badge")}
        self.assertGreater(len(set(round(a, -2) for a in areas.values())), 6)
        # the plant breaks the circle: taller than wide
        for l in labels("badge"):
            self.assertGreater(l.sticker.height, l.sticker.width * 1.05, l.sticker.label)

    def test_corners_cut_follows_the_leaves(self):
        for l in labels("corners"):
            self.assertEqual(len(l.sticker.paths), 1)
            outer = l.sticker.paths[0]
            self.assertGreater(len(outer), 60)      # leaf outline, not a rectangle

    def test_blobs_differ_per_ingredient(self):
        self.assertGreater(len({round(cv2.contourArea(l.sticker.paths[0].astype(np.float32)), -3)
                                for l in labels("blobs")}), 5)


class Tags(unittest.TestCase):
    def test_slots_are_5_by_10_mm(self):
        for style in ("deco", "arch", "ornate"):
            for l in labels(style):
                self.assertEqual(len(l.sticker.paths), 3, f"{style}: outline and two slots")
                for hp in l.sticker.paths[1:]:
                    a = hp / DPI * 25.4
                    w, h = np.ptp(a[:, 0]), np.ptp(a[:, 1])
                    self.assertAlmostEqual(w, 5.0, delta=0.35, msg=style)
                    self.assertAlmostEqual(h, 10.0, delta=0.35, msg=style)

    def test_leaf_has_one_hole_and_notch_has_none(self):
        for l in labels("leaf"):
            self.assertEqual(len(l.sticker.paths), 2)
            a = l.sticker.paths[1] / DPI * 25.4
            self.assertGreater(np.ptp(a[:, 0]), 5.0)         # fits twine
        for l in labels("notch"):
            self.assertEqual(len(l.sticker.paths), 1)         # notches open to the edge

    def test_tags_are_about_3_by_2_inches(self):
        for tag, l in each(N.TAG_STYLES):
            self.assertAlmostEqual(l.sticker.width / DPI, 2.85, delta=0.1, msg=tag)
            self.assertAlmostEqual(l.sticker.height / DPI, 1.85, delta=0.1, msg=tag)

    def test_slots_sit_in_the_upper_half(self):
        for l in labels("deco"):
            top = l.sticker.paths[0][:, 1].min()
            bot = l.sticker.paths[0][:, 1].max()
            for hp in l.sticker.paths[1:]:
                self.assertLess(hp[:, 1].mean(), (top + bot) / 2)

    def test_ten_tags_on_a_sheet_clear_of_marks_and_edges(self):
        for style in N.TAG_STYLES:
            pages = N.arrange_tags([l.sticker for l in labels(style)])
            self.assertEqual(len(pages), 1)
            self.assertEqual(len(pages[0]), 10)
            paths = J.page_paths_in(pages[0])
            self.assertEqual(L.check_paths(paths, seam=False), [], style)
            boxes = [(np.array(p)[:, 0].min(), np.array(p)[:, 1].min(), np.array(p)[:, 0].max(),
                      np.array(p)[:, 1].max()) for p in [J.page_paths_in([q])[0] for q in pages[0]]]
            for i, b in enumerate(boxes):
                for c in boxes[i + 1:]:
                    self.assertGreaterEqual(max(c[0] - b[2], b[0] - c[2], c[1] - b[3], b[1] - c[3]), 0.08, style)


class Projects(unittest.TestCase):
    def test_both_projects_are_written_with_the_right_paper(self):
        with tempfile.TemporaryDirectory() as td:
            lab = N.make_project("labels", N.DEFAULT_ITEMS[:2], td, "2026-01-01", blank_preview=True, log=lambda *_: None)
            tag = N.make_project("tags", N.DEFAULT_ITEMS[:2], td, "2026-01-01", blank_preview=True, log=lambda *_: None)
            a = json.loads((lab / "job.json").read_text())
            b = json.loads((tag / "job.json").read_text())
            self.assertEqual(a["name"], "Pantry labels: Nouveau")
            self.assertEqual(len(a["pages"]), 6)
            self.assertEqual(a["paper"], "labels-2x-half-letter")
            self.assertEqual(b["name"], "Pantry hang tags (cardstock)")
            self.assertEqual(len(b["pages"]), 5)
            self.assertEqual(b["paper"], "cardstock-65lb")
            self.assertTrue(papers.PAPERS[b["paper"]]["print"])
            self.assertFalse(papers.PAPERS[b["paper"]]["seam"])
            self.assertIn("front only", b["description"])
            for e in b["pages"]:
                self.assertEqual(e["paper"], "cardstock-65lb")
                for key in ("cut", "print", "preview"):
                    self.assertTrue((tag / e[key]).exists())
            with self.assertRaises(FileExistsError):
                N.make_project("tags", N.DEFAULT_ITEMS[:2], td, "2026-01-01", log=lambda *_: None)
            with self.assertRaises(ValueError):
                N.make_project("cards", jobs_dir=td)

    def test_seam_band_is_not_enforced_on_cardstock(self):
        # a path straddling the seam is fine on cardstock, a problem on a label sheet
        p = [[(2, 5.0), (3, 5.0), (3, 6.0), (2, 6.0)]]
        self.assertTrue(L.check_paths(p))
        self.assertEqual(L.check_paths(p, seam=False), [])


if __name__ == "__main__":
    unittest.main()
