"""Job folders and cut SVGs: files, job.json keys, colours, marks, and that
vevor-pnc cuts the red paths and skips the folds.  Synthetic images only."""

import json
import math
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from crafts_fixtures import HAVE_IMAGING

NS = "{http://www.w3.org/2000/svg}"
KEYS = {"name", "created", "page", "labels", "marks_in", "print", "cut", "preview", "stickers", "notes",
        "kind", "instructions"}


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class Jobs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from crafts import card, dodeca, flexagon
        from crafts.images import ImageSet
        cls.tmp = tempfile.TemporaryDirectory()
        out = cls.tmp.name
        imgs = ImageSet.synthetic_set()
        c, cv = card.build(imgs, out_dir=out, date="2026-12-25", dpi=120)
        f = flexagon.build(imgs, out_dir=out, date="2026-12-25", dpi=120)
        d = dodeca.build(imgs, out_dir=out, date="2026-12-25", dpi=120)
        cls.jobs = {"card": Path(c), "cover": Path(cv), "flexagon": Path(f), "dodeca": Path(d)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_folder_names(self):
        self.assertEqual(sorted(p.name for p in self.jobs.values()),
                         ["2026-12-25-dodeca-ornament", "2026-12-25-flexagon", "2026-12-25-xmas-card",
                          "2026-12-25-xmas-card-cover"])

    def test_files_and_job_json(self):
        from crafts.common import MARKS_IN
        for name, folder in self.jobs.items():
            for fn in ("job.json", "print.pdf", "cut.svg", "preview.png", "instructions.pdf"):
                self.assertTrue((folder / fn).is_file(), (name, fn))
            self.assertFalse((folder / "cut-red-only.svg").exists(), name)
            job = json.loads((folder / "job.json").read_text())
            self.assertLessEqual(KEYS, set(job), name)
            self.assertEqual(job["page"], "letter")
            self.assertEqual(job["marks_in"], [list(m) for m in MARKS_IN])
            self.assertIn(job["kind"], ("card", "craft"))
            self.assertEqual(job["stickers"], len(job["pieces"]))
            self.assertEqual(job["instructions"], "instructions.pdf")
        self.assertEqual(json.loads((self.jobs["card"] / "job.json").read_text())["labels"], "none")
        self.assertEqual(json.loads((self.jobs["cover"] / "job.json").read_text())["labels"], "2x-half-letter")
        paper = {n: json.loads((f / "job.json").read_text())["paper"] for n, f in self.jobs.items()}
        self.assertEqual(paper, {"card": "cardstock-80lb", "cover": "labels-2x-half-letter",
                                 "flexagon": "plain", "dodeca": "cardstock-65lb"})
        for name, folder in self.jobs.items():
            job = json.loads((folder / "job.json").read_text())
            self.assertTrue(job["description"], name)
            self.assertGreaterEqual(len(job["steps"]), 3, name)

    def test_pdfs_are_letter(self):
        for name, folder in self.jobs.items():
            for fn in ("print.pdf", "instructions.pdf"):
                data = (folder / fn).read_bytes()
                box = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", data)
                self.assertIsNotNone(box, (name, fn))
                self.assertAlmostEqual(float(box.group(1)), 612, delta=1)
                self.assertAlmostEqual(float(box.group(2)), 792, delta=1)

    def svg(self, name, fn="cut.svg"):
        text = (self.jobs[name] / fn).read_text()
        return text, ET.fromstring(text)

    def test_svg_colours_and_marks(self):
        for name in self.jobs:
            text, root = self.svg(name)
            self.assertEqual(root.get("width"), "8.5in")
            self.assertEqual(root.get("viewBox"), "0 0 8.5 11")
            self.assertNotIn("<text", text)
            self.assertNotIn("<image", text)
            m = re.search(r"registration crosshair centres \(in\): (.*?) -->", text)
            self.assertIsNotNone(m)
            self.assertEqual(len(re.findall(r"\(([\d.]+),([\d.]+)\)", m.group(1))), 4)
            paths = list(root.iter(NS + "path"))
            strokes = {p.get("stroke") for p in paths}
            self.assertLessEqual(strokes, {"red", "green", "blue"}, name)
            blue = [p for p in paths if p.get("stroke") == "blue"]
            self.assertEqual(len(blue), 4)
            self.assertEqual(sorted(p.get("data-pnc-mark") for p in blue), ["1", "2", "3", "4"])
            self.assertTrue(any(p.get("stroke") == "red" for p in paths))
            for p in paths:
                if p.get("stroke") == "green":
                    self.assertIn(p.get("data-fold"), ("valley", "mountain", "score"))

    def test_card_has_open_slits_and_figures(self):
        _, root = self.svg("card")
        red = [p for p in root.iter(NS + "path") if p.get("stroke") == "red"]
        self.assertEqual(len(red), 3 * 2 + 3)
        for p in red:
            self.assertFalse(p.get("d").rstrip().endswith("Z"), p.get("id"))
        green = [p for p in root.iter(NS + "path") if p.get("stroke") == "green"]
        self.assertEqual(sum(1 for p in green if p.get("data-fold") == "mountain"), 6)

    def test_cut_points_clear_of_marks_and_rollers(self):
        from crafts.common import MARKS_IN
        num = re.compile(r"[-\d.]+")
        for name in self.jobs:
            _, root = self.svg(name)
            for p in root.iter(NS + "path"):
                if p.get("stroke") != "red":
                    continue
                v = [float(x) for x in num.findall(p.get("d"))]
                for x, y in zip(v[0::2], v[1::2]):
                    self.assertTrue(0 < x < 8.5 and 0 < y <= 9.98 + 1e-6, (name, x, y))
                    for mx, my in MARKS_IN:
                        self.assertGreaterEqual(math.dist((x, y), (mx, my)), 0.4 - 1e-6, (name, x, y))

    def test_vevor_pnc_cuts_red_and_skips_folds(self):
        from crafts.common import MARKS_IN
        from pnc import library, svgjob
        for name, folder in self.jobs.items():
            ref = library.resolve(str(folder))
            self.assertEqual(Path(ref.svg).name, "cut.svg")
            labels = ref.meta.get("labels")
            job = svgjob.load_svg(ref.svg, labels=labels)
            self.assertEqual(job.marks_source, "data-pnc-mark")
            self.assertEqual(len(job.marks), 4)
            for (x, y), (ix, iy) in zip(job.marks, MARKS_IN):
                self.assertAlmostEqual(x, ix * 25.4, places=3)
                self.assertAlmostEqual(y, iy * 25.4, places=3)
            _, root = self.svg(name)
            red = [p for p in root.iter(NS + "path") if p.get("stroke") == "red"]
            green = [p for p in root.iter(NS + "path") if p.get("stroke") == "green"]
            self.assertEqual(len(job.paths), len(red), name)
            self.assertEqual(len(job.folds), len(green), name)
            self.assertTrue(job.is_letter)
            if labels == "none":                     # plain sheet: no label seam to warn about
                self.assertEqual(job.seam_warnings, [], name)
                self.assertIsNone(job.seam_y_mm)
            else:
                self.assertEqual(job.seam_warnings, [], name)   # the cover keeps clear of the seam
                self.assertIsNotNone(job.seam_y_mm)


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class CardSpecTexts(unittest.TestCase):
    """Texts come from the spec; the defaults are generic."""

    def test_defaults_are_generic(self):
        from crafts.spec import CardSpec
        s = CardSpec()
        self.assertEqual(s.title, "Merry Christmas!")
        self.assertEqual(s.signature, "")
        self.assertEqual(s.recipient, "")

    def test_spec_file(self):
        from crafts import spec
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "card.toml"
            p.write_text('title = "Happy holidays, Pat!"\nsignature = "From R"\n'
                         'figures = ["person_jump", "butterfly_owl", "person_reach"]\n'
                         '[flexagon]\nheading = "Flexagons for Pat"\n')
            s = spec.load(p)
            self.assertEqual(s.title, "Happy holidays, Pat!")
            self.assertEqual(s.figures[0], "person_jump")
            self.assertEqual(s.text("flexagon", "heading", "x"), "Flexagons for Pat")
            self.assertEqual(s.text("dodeca", "intro", "x"), "x")
            p.write_text('figures = ["person_jump"]\n')
            with self.assertRaises(ValueError):
                spec.load(p)
            p.write_text('titel = "typo"\n')
            with self.assertRaises(ValueError):
                spec.load(p)
            self.assertEqual(spec.load(Path(t) / "none.toml").title, "Merry Christmas!")

    def test_figures_follow_the_spec(self):
        from crafts import card
        from crafts.images import ImageSet
        from crafts.spec import CardSpec
        s = CardSpec(figures=["butterfly_owl", "butterfly_open", "person_jump"])
        lay = card.layout(ImageSet.synthetic_set(), dpi=100, spec=s)
        self.assertEqual([st.name for st in lay.steps], ["step1", "step2", "step3"])


if __name__ == "__main__":
    unittest.main()
