import json
import tempfile
import unittest
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image
except ImportError as e:
    raise unittest.SkipTest(f"art label tests need numpy, Pillow and opencv: {e}")

from stickers import artlabels as A
from stickers import jarlabels as JL
from stickers import job as J
from stickers import layout as L
from stickers.layout import DPI, MM

ITEMS = A.DEFAULT_ITEMS
_CACHE = {}


def labels(style):
    """All ten labels of a style (built once for the whole module)."""
    if style not in _CACHE:
        _CACHE[style] = A.build(ITEMS, style)
    return _CACHE[style]


def raster(label):
    """The cut paths of a label filled in at drawing scale (outer filled, holes cleared)."""
    h, w = label.mask.shape
    m = np.zeros((h, w), np.uint8)
    paths = label.sticker.paths
    cv2.fillPoly(m, [(paths[0] * A.K).astype(np.int32)], 1)
    for hp in paths[1:]:
        cv2.fillPoly(m, [(hp * A.K).astype(np.int32)], 0)
    return m > 0


class StyleSet(unittest.TestCase):
    def test_ten_styles_ten_names(self):
        self.assertEqual(len(A.STYLES), 10)
        self.assertEqual(len(ITEMS), 10)
        self.assertEqual([JL.parse_item(t)[0] for t in ITEMS],
                         ["Lentils", "Chickpeas", "Black Beans", "White Rice", "Basmati Rice", "Quinoa",
                          "Oats", "Flour", "Sugar", "Pasta"])
        self.assertTrue(set(A.STYLES) <= set(JL.all_styles()))

    def test_pacifico_is_bundled(self):
        self.assertTrue(A.FONT_FILE.exists())
        self.assertTrue((A.FONT_FILE.parent / "OFL-Pacifico.txt").exists())


class Geometry(unittest.TestCase):
    def each(self):
        for style in A.STYLES:
            for lab in labels(style):
                yield f"{style}/{lab.sticker.label}", lab

    def test_cut_paths_are_closed_outlines_and_match_the_art(self):
        for tag, lab in self.each():
            paths = lab.sticker.paths
            self.assertGreaterEqual(len(paths[0]), 8, tag)
            for p in paths:
                self.assertGreaterEqual(len(p), 3, tag)
                self.assertTrue((p[0] != p[-1]).any(), f"{tag}: path repeats its first point")
            outer = raster(lab)
            inter = (outer & lab.mask).sum()
            union = (outer | lab.mask).sum()
            self.assertGreater(inter / union, 0.995, tag)
            im = lab.sticker.image
            self.assertEqual(im.size, (lab.mask.shape[1] // A.K, lab.mask.shape[0] // A.K), tag)
            # everything inside the cut is opaque paper, with bleed outside it
            a = np.array(im.getchannel("A")) > 200
            small = cv2.resize(outer.astype(np.uint8), (im.width, im.height), interpolation=cv2.INTER_AREA) > 0
            self.assertTrue(a[small].mean() > 0.999, tag)
            self.assertGreater(a.sum(), small.sum(), f"{tag}: no bleed")

    def test_nothing_finer_than_1p5_mm(self):
        r = 0.75 * A.MMK - 2           # a hair under the half width: raster and rounding slack
        for tag, lab in self.each():
            m = np.pad(raster(lab), 80)       # room for the disks at the border
            opened = A.dilate(A.erode(m, r), r)
            closed = A.erode(A.dilate(m, r), r)
            area = m.sum()
            self.assertLess((m & ~opened).sum() / area, 0.004, f"{tag}: material thinner than 1.5 mm")
            self.assertLess((closed & ~m).sum() / area, 0.004, f"{tag}: gap or bay thinner than 1.5 mm")
            # holes are real holes, at least 1.5 mm wide
            for hp in lab.sticker.paths[1:]:
                hm = np.zeros(m.shape, np.uint8)
                cv2.fillPoly(hm, [(hp * A.K).astype(np.int32)], 1)
                self.assertGreater(A._dt(hm > 0).max(), 0.75 * A.MMK - 2, tag)

    def test_printed_detail_is_a_millimetre_inside_every_cut_path(self):
        for tag, lab in self.each():
            d = A._dt(raster(lab))                # distance to the nearest cut line, px at drawing scale
            self.assertTrue(lab.detail.any(), tag)
            worst = d[lab.detail].min() / A.MMK
            self.assertGreaterEqual(worst + 0.05, 1.0, f"{tag}: detail {worst:.2f} mm from the cut")

    def test_names_fit_big_enough(self):
        for tag, lab in self.each():
            self.assertGreaterEqual(lab.text["em_in"], 0.2, tag)
            self.assertEqual(" ".join(lab.text["lines"]), lab.sticker.label)
        lab = labels("scallop")[4]
        self.assertEqual(lab.text["lines"], ["Basmati", "Rice"])

    def test_grain_bite_follows_the_ingredient(self):
        outs = {}
        for lab in labels("grainbite"):
            self.assertEqual(len(lab.sticker.paths), 1, "the bite opens to the outside")
            outs[lab.sticker.label] = lab.sticker.paths[0]
        # a plain rounded rectangle for scale: the bite takes area out of the corner
        for name, p in outs.items():
            self.assertLess(cv2.contourArea(p.astype(np.float32)), 3.0 * 1.25 * DPI * DPI * 0.99, name)
        # different grains, different bites
        self.assertGreater(len({round(cv2.contourArea(p.astype(np.float32))) for p in outs.values()}), 6)

    def test_holes_where_the_style_has_them(self):
        holes = {s: [len(l.sticker.paths) - 1 for l in labels(s)] for s in A.STYLES}
        self.assertEqual(set(holes["arch"]), {2})        # two star cut-outs
        self.assertEqual(set(holes["tag"]), {2})         # hang hole and string loop
        self.assertEqual(set(holes["hexagon"]), {0})     # notches open to the outside
        self.assertEqual(set(holes["deco"]), {2})        # two diamonds
        self.assertEqual(set(holes["scallop"]), {0})


class Sheets(unittest.TestCase):
    def test_every_style_is_a_full_sheet_that_passes_the_checks(self):
        for style in A.STYLES:
            pages = A.arrange([l.sticker for l in labels(style)])
            self.assertEqual(len(pages), 1, style)
            placed = pages[0]
            self.assertEqual(len(placed), 10, style)
            paths = J.page_paths_in(placed)
            self.assertEqual(L.check_paths(paths), [], style)
            # five on each half label, nothing within 0.3 in of the seam
            ys = [p.y / DPI for p in placed]
            self.assertEqual(sum(1 for p in placed if (p.y + p.sticker.height / 2) / DPI < L.SEAM_IN), 5, style)
            for path in paths:
                a = np.array(path)
                self.assertTrue(a[:, 1].max() < L.SEAM_IN - 0.3 or a[:, 1].min() > L.SEAM_IN + 0.3, style)
            # outlines (not just the bleed) stay apart
            boxes = []
            for p in placed:
                a = np.array(J.page_paths_in([p])[0])
                boxes.append((a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()))
            for i, b in enumerate(boxes):
                for c in boxes[i + 1:]:
                    gap = max(c[0] - b[2], b[0] - c[2], c[1] - b[3], b[1] - c[3])
                    self.assertGreaterEqual(gap, 0.1, f"{style}: labels too close ({gap:.2f} in)")

    def test_project_has_ten_pages_and_runs_through_the_cli_helper(self):
        with tempfile.TemporaryDirectory() as td:
            pages = []
            for style, st in A.STYLES.items():
                placed = A.arrange([l.sticker for l in labels(style)])[0]
                pages.append((style, st.title, placed, st.desc))
            job = J.write_project(Path(td) / "p", "Pantry jar labels", pages, blank_preview=True,
                                  steps=JL.JAR_STEPS)
            self.assertEqual(len(job["pages"]), 10)
            data = json.loads((Path(td) / "p" / "job.json").read_text())
            self.assertEqual(data["name"], "Pantry jar labels")
            for e in data["pages"]:
                self.assertEqual(e["stickers"], 10)
                for key in ("cut", "print", "preview"):
                    self.assertTrue((Path(td) / "p" / e[key]).exists(), e[key])

    def test_make_project_accepts_art_styles(self):
        with tempfile.TemporaryDirectory() as td:
            folder = JL.make_project(ITEMS[:3], ["classic", "scallop", "deco"], jobs_dir=td, date="2026-01-01",
                                     slug="x", blank_preview=True, log=lambda *_: None)
            data = json.loads((folder / "job.json").read_text())
            self.assertEqual([p["id"] for p in data["pages"]], ["classic", "scallop", "deco"])
            self.assertEqual(data["pages"][1]["title"], "Scalloped badge")
            with self.assertRaises(ValueError):
                JL.make_project(ITEMS[:1], ["blob"], jobs_dir=td, log=lambda *_: None)


if __name__ == "__main__":
    unittest.main()
