import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError as e:
    raise unittest.SkipTest(f"jar label tests need numpy and Pillow: {e}")

from pnc import library
from stickers import jarlabels as JL
from stickers import layout
from stickers.layout import DPI

ITEMS = ["Lentils:lentil", "Chickpeas:chickpea", "Black Beans:bean", "White Rice:rice",
         "Basmati Rice:rice", "Quinoa:quinoa", "Oats:oat", "Flour:flour", "Sugar:sugar", "Pasta:pasta"]


class LabelTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(JL.parse_item("Black Beans:bean"), ("Black Beans", "bean"))
        self.assertEqual(JL.parse_item("Spelt"), ("Spelt", "grain"))
        with self.assertRaises(ValueError):
            JL.parse_item("Tea:teapot")
        with self.assertRaises(ValueError):
            JL.parse_item(":rice")

    def test_cut_outline_is_rounded_rect(self):
        p = JL.cut_outline()
        W, H = round(3.25 * DPI), round(1.75 * DPI)
        self.assertEqual((p.min(axis=0).tolist(), p.max(axis=0).tolist()), ([0, 0], [W, H]))
        # the corner is cut off: no point at the bounding box corner, radius ~0.12 in
        self.assertFalse(any(x == 0 and y == 0 for x, y in p.tolist()))
        r = 0.12 * DPI
        self.assertTrue(any(abs(x - 0) <= 1 and abs(y - r) <= 1 for x, y in p.tolist()))
        self.assertTrue(any(abs(x - r) <= 1 and abs(y - 0) <= 1 for x, y in p.tolist()))

    def test_frame_sits_inside_the_cut(self):
        st = JL.label_sticker("Oats", "oat")
        self.assertEqual(st.image.size, (round(3.25 * DPI), round(1.75 * DPI)))
        a = np.array(st.image)
        mid = a.shape[0] // 2
        row = a[mid, :, :3].astype(int)
        dark = np.where((abs(row - np.array(JL.PLUM)).sum(axis=1) < 40))[0]
        ins = round(JL.INSET_IN * DPI)
        self.assertGreaterEqual(dark.min(), ins - 1)           # frame starts inside the cut line
        self.assertLess(dark.min(), ins + 3)
        self.assertGreater(a[mid, 0, 3], 250)                  # paper colour right to the cut edge
        self.assertEqual(a[0, 0, 3], 0)                        # rounded corner is transparent

    def test_default_font_missing_is_ok(self):
        JL.label_sticker("X", "sugar", font="/nonexistent.ttf")


class JobTest(unittest.TestCase):
    def test_ten_labels_two_sheets_and_library_card(self):
        with tempfile.TemporaryDirectory() as td:
            folders = JL.make_jobs(ITEMS, jobs_dir=td, date="2026-12-28", log=lambda *_: None)
            self.assertEqual([f.name for f in folders], ["2026-12-28-jar-labels-1", "2026-12-28-jar-labels-2"])
            counts = [json.loads((f / "job.json").read_text())["stickers"] for f in folders]
            self.assertEqual(counts, [8, 2])
            for f in folders:
                for n in ("print.pdf", "cut.svg", "preview.png", "job.json"):
                    self.assertTrue((f / n).exists(), n)
            cards = {c["name"]: c for c in library.list_jobs(td)}
            c = cards["Jar labels 1"]
            self.assertEqual(c["paper"], "labels-2x-half-letter")
            self.assertEqual(c["marks"], 4)
            self.assertTrue(c["has_preview"])
            self.assertIn("10 designs", c["description"])
            self.assertTrue(c["steps"])

    def test_grid_passes_hard_checks_and_nothing_crosses_the_seam(self):
        sts = JL.build(ITEMS[:8])
        (page,) = JL.grid_pages(sts)
        paths = [[((x + p.x) / DPI, (y + p.y) / DPI) for x, y in p.sticker.paths[0].tolist()] for p in page]
        self.assertEqual(layout.check_paths(paths), [])
        for ps in paths:
            ys = [y for _, y in ps]
            self.assertTrue(max(ys) < 5.5 or min(ys) > 5.5)
        self.assertEqual(sum(max(y for _, y in ps) < 5.5 for ps in paths), 4)    # 4 per half

    def test_existing_folder_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            JL.make_jobs(ITEMS[:2], jobs_dir=td, date="2026-12-28", log=lambda *_: None)
            with self.assertRaises(FileExistsError):
                JL.make_jobs(ITEMS[:2], jobs_dir=td, date="2026-12-28", log=lambda *_: None)
            JL.make_jobs(ITEMS[:2], jobs_dir=td, date="2026-12-28", overwrite=True, log=lambda *_: None)


if __name__ == "__main__":
    unittest.main()
