"""Large 3D paper letters: outlines, the wall strip and ribs (the test-fit), the sheets, the project
folder, the page-group picker data and a simulated cut.  Nothing touches the cutter, USB or a printer."""

import json
import math
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from crafts_fixtures import HAVE_IMAGING, ROOT

if HAVE_IMAGING:
    from crafts import letterparts as lp
    from crafts import letters
    from crafts.__main__ import main as crafts_main

MM = 1 / 25.4


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class GlyphTests(unittest.TestCase):
    def test_every_character_has_an_outline(self):
        counters = {"A": 1, "O": 1, "B": 2, "8": 2, "L": 0, "D": 1, "0": 1, "4": 1, "P": 1, "Q": 1, "R": 1,
                    "6": 1, "9": 1, "E": 0, "M": 0}
        for ch in lp.CHARS:
            o = lp.Outline(ch, 8.5)
            self.assertGreater(o.width, 1.0, ch)
            self.assertAlmostEqual(min(p[0] for r in o.rings for p in r.pts), 0.0, places=6)
            self.assertAlmostEqual(min(p[1] for r in o.rings for p in r.pts), 0.0, places=6)
            if ch in counters:
                self.assertEqual(len(o.rings) - 1, counters[ch], ch)
            # the material is on the left: outer ccw, counters cw
            self.assertGreater(lp.signed_area(o.outer.pts), 0)
            for r in o.rings[1:]:
                self.assertLess(lp.signed_area(r.pts), 0)

    def test_cap_height_is_the_requested_height(self):
        self.assertAlmostEqual(lp.Outline("L", 8.5).height, 8.5, places=2)
        self.assertAlmostEqual(lp.Outline("H", 4.0).height, 4.0, places=2)

    def test_font_is_bundled_with_its_licence(self):
        d = ROOT / "crafts" / "fonts"
        self.assertTrue((d / "Poppins-Bold.ttf").exists())
        self.assertIn("SIL OPEN FONT LICENSE", (d / "OFL-Poppins.txt").read_text().upper())

    def test_unknown_characters_are_errors(self):
        with self.assertRaises(lp.GeometryError):
            lp.load_glyph("#")
        with self.assertRaises(ValueError):
            letters.letter_names("a!")


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class LetterFitTests(unittest.TestCase):
    """The test fit: the strips add up to the outline, the ribs sit inside it, tabs are wide enough."""

    @classmethod
    def setUpClass(cls):
        cls.letters = {ch: lp.Letter(ch, 7.5, 1.25) for ch in "LAO"}

    def test_verify_passes(self):
        for L in self.letters.values():
            self.assertTrue(L.verify())

    def test_wall_segments_sum_to_the_perimeter_plus_overlaps(self):
        for ch, L in self.letters.items():
            self.assertEqual(len(L.wall_plan), len(L.outline.rings))
            for info, ring in zip(L.wall_plan, L.outline.rings):
                segs = info["segments"]
                self.assertAlmostEqual(sum(s["body"] for s in segs), ring.perimeter, places=6)
                self.assertAlmostEqual(sum(s["total"] for s in segs),
                                       ring.perimeter + len(segs) * lp.OVERLAP_IN, places=6)
                self.assertTrue(all(s["total"] <= 10.0 for s in segs), ch)

    def test_wall_pieces_match_the_plan_and_the_depth(self):
        for L in self.letters.values():
            for p in L.wall:
                w, h = p.size()
                self.assertAlmostEqual(h, 2 * lp.TAB_IN + L.depth, places=6)
                self.assertAlmostEqual(w, p.meta["body"] + lp.OVERLAP_IN, places=6)

    def test_ribs_lie_inside_the_outline_offset_by_the_wall_thickness(self):
        for L in self.letters.values():
            self.assertGreaterEqual(len(L.rib_pieces), 2, L.ch)
            for rp in L.rib_pieces:
                r = rp.meta["rib"]
                n = 60
                for i in range(n + 1):
                    p = (r["x0"] + (r["x1"] - r["x0"]) * i / n, r["y"])
                    self.assertTrue(L.outline.inside(p, margin=lp.WALL_T_IN - 1e-9), (rp.id, p))
                    inner = L.outline.clearance(p)
                    self.assertGreaterEqual(inner, lp.WALL_T_IN - 1e-9)
                # a rib spans the depth between the faces and fits a sheet
                self.assertAlmostEqual(rp.meta["height"], L.depth - 0.02)
                self.assertLess(max(rp.size()), 9.6)

    def test_ribs_do_not_cross_a_counter(self):
        L = self.letters["O"]
        hole = L.outline.rings[1].pts
        for rp in L.rib_pieces:
            r = rp.meta["rib"]
            for i in range(41):
                p = (r["x0"] + (r["x1"] - r["x0"]) * i / 40, r["y"])
                self.assertFalse(lp.point_in_poly(p, hole))

    def test_tabs_are_at_least_8_mm(self):
        self.assertGreaterEqual(lp.TAB_IN, 8 * MM)
        self.assertGreaterEqual(lp.RIB_TAB_IN, 8 * MM)
        self.assertGreaterEqual(lp.RIB_END_IN, 8 * MM)
        for L in self.letters.values():
            for p in L.wall + L.rib_pieces:
                for t in p.tabs:
                    xs = [q[0] for q in t]
                    ys = [q[1] for q in t]
                    depth, length = max(ys) - min(ys), max(xs) - min(xs)
                    if p.kind == "wall" and length > lp.OVERLAP_IN - 1e-6 and depth < lp.TAB_IN - 1e-6:
                        self.fail((p.id, "wall tab shallower than 8 mm"))
                    self.assertGreaterEqual(max(depth, length), 8 * MM - 1e-9, (p.id, t))
                    if p.kind == "wall" and depth > lp.TAB_IN - 1e-6:       # glue tabs, not the joint tab
                        free = [q for q in t if abs(q[1] - min(ys)) < 1e-9 or abs(q[1] - max(ys)) < 1e-9]
                        self.assertGreaterEqual(depth, lp.TAB_IN - 1e-6)
                        self.assertGreaterEqual(length, 8 * MM - 1e-9)

    def test_nothing_finer_than_1p5_mm_in_any_cut(self):
        for L in self.letters.values():
            for p in L.pieces:
                self.assertEqual(lp.thin_features(p.cuts), [], p.id)

    def test_thin_feature_check_catches_a_sliver(self):
        sliver = [(0, 0), (6, 0), (6, 0.04), (0, 0.04)]          # 1 mm wide strip, 6 in long
        self.assertTrue(lp.thin_features([sliver]))
        ok = [(0, 0), (6, 0), (6, 0.5), (0, 0.5)]
        self.assertEqual(lp.thin_features([ok]), [])

    def test_back_is_the_mirror_of_the_front(self):
        for L in self.letters.values():
            for f, b in zip(L.front.cuts, L.back.cuts):
                self.assertEqual(len(f), len(b))
                for (x, y), (bx, by) in zip(f, b):
                    self.assertAlmostEqual(bx, L.width - x, places=9)
                    self.assertAlmostEqual(by, y, places=9)

    def test_corners_are_creases_and_curves_are_notched(self):
        L = self.letters["L"]            # 6 corners, all creases: 5 on the wall (the ring starts mid edge)
        creases = [f for p in L.wall for f in p.folds if len(f[0]) == 2 and f[0][0][0] == f[0][1][0]]
        self.assertEqual(len(creases), 6)
        kinds = sorted(k for _, k in creases)
        self.assertEqual(kinds, ["mountain"] * 5 + ["valley"])     # 5 convex corners, 1 concave
        O = self.letters["O"]
        creases = [f for p in O.wall for f in p.folds if len(f[0]) == 2 and f[0][0][0] == f[0][1][0]]
        self.assertEqual(creases, [], "a smooth curve has no creases")
        notched = [b for r in O.outline.rings for b in lp.plan_breaks(r)]
        self.assertGreater(len(notched), 8)

    def test_depth_is_a_parameter(self):
        for depth in (1.0, 1.5):
            L = lp.Letter("L", 6.0, depth)
            L.verify()
            self.assertTrue(all(abs(p.size()[1] - (2 * lp.TAB_IN + depth)) < 1e-9 for p in L.wall))

    def test_a_ring_that_cannot_be_split_is_an_error_not_a_bad_piece(self):
        ring = lp.Ring([(0, 0), (0.8, 0), (0.8, 0.2), (0, 0.2)])      # no straight run long enough for a joint
        with self.assertRaises(lp.GeometryError):
            lp.choose_splits(ring, lp.plan_breaks(ring))


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class SheetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.made = {ch: letters.make_letter(ch) for ch in "LAOW"}

    def test_wide_letters_shrink_to_fit_and_narrow_ones_do_not(self):
        self.assertEqual(self.made["L"].scale, 1.0)
        self.assertAlmostEqual(self.made["L"].height, 8.5, places=2)
        self.assertLess(self.made["W"].scale, 0.8)
        self.assertLess(self.made["A"].scale, 1.0)
        for L in self.made.values():
            self.assertLessEqual(L.width, 7.9)

    def test_every_sheet_passes_the_hard_checks(self):
        from stickers import layout
        for ch in "LAO":
            sheets = letters.layout(self.made[ch])
            self.assertGreaterEqual(len(sheets), 3)
            self.assertLessEqual(len(sheets), 5)
            placed = 0
            for sh in sheets:
                self.assertEqual(letters.check_sheet(sh), [])
                paths = [pl.cuts()[0] for pl in sh.placed]
                self.assertEqual(layout.check_paths(paths, seam=False), [], ch)     # margins + marks
                for pl in sh.placed:
                    for c in pl.cuts():
                        self.assertLessEqual(max(p[1] for p in c), 9.98 + 1e-9)     # rollers lose the paper
                placed += len(sh.placed)
            self.assertEqual(placed, len(self.made[ch].pieces))

    def test_no_two_pieces_closer_than_1p5_mm(self):
        sheets = letters.layout(self.made["A"])
        for sh in sheets:
            polys = [(pl.piece.id, __import__("numpy").array(pl.cuts()[0])) for pl in sh.placed]
            for i in range(len(polys)):
                for j in range(i + 1, len(polys)):
                    self.assertGreaterEqual(letters._min_dist(polys[i][1], polys[j][1]), 1.5 * MM, polys[i][0] + polys[j][0])

    def test_check_sheet_catches_bad_layouts(self):
        sh = letters.layout(self.made["L"])[0]
        pl = sh.placed[0]
        pl.tx = 0.1                                                   # past the margin
        self.assertTrue(any("margins" in p for p in letters.check_sheet(sh)))
        pl.tx = 0.5
        pl.ty = 0.1
        self.assertTrue(letters.check_sheet(sh))

    def test_sheet_titles_name_the_content(self):
        sheets = letters.layout(self.made["L"])
        titles = [letters.sheet_contents(s) for s in sheets]
        self.assertIn("front", titles[0])
        self.assertTrue(any("back" in t for t in titles))
        self.assertTrue(any("wall" in t for t in titles))


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tpl = Path(cls.tmp.name) / "tpl"
        cls.folder, cls.letters = letters.build_project("LAO", out_dir=cls.tmp.name, date="2026-12-28",
                                                        template_dir=cls.tpl)
        cls.job = json.loads((cls.folder / "job.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_job_json_is_a_multi_page_project_with_groups(self):
        j = self.job
        self.assertEqual(j["name"], "3D paper letters: L, A, O")
        self.assertEqual(j["paper"], "cardstock-80lb")
        self.assertTrue((self.folder / "instructions.pdf").exists())
        ids = [p["id"] for p in j["pages"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([g for g in dict.fromkeys(p["group"] for p in j["pages"])], ["L", "A", "O"])
        for p in j["pages"]:
            self.assertRegex(p["title"], rf"^{p['group']}: sheet \d of \d \(.+\)$")
            for key in ("cut", "print", "preview"):
                self.assertTrue((self.folder / p[key]).exists(), p[key])
            want = "cardstock-80lb" if re.search(r"\((front|back)", p["title"]) else "cardstock-100lb"
            self.assertEqual(p["paper"], want, p["title"])
            self.assertEqual(len(p["marks_in"]), 4)
        for ch in "LAO":
            n = sum(1 for p in j["pages"] if p["group"] == ch)
            self.assertTrue(all(f"sheet" in p["title"] and f"of {n}" in p["title"]
                                for p in j["pages"] if p["group"] == ch))

    def test_cut_svg_has_red_cuts_green_folds_and_four_marks(self):
        ns = {"s": "http://www.w3.org/2000/svg"}
        for p in self.job["pages"]:
            root = ET.parse(self.folder / p["cut"]).getroot()
            cuts = root.findall(".//s:g[@id='cut']/s:path", ns)
            folds = root.findall(".//s:g[@id='fold']/s:path", ns)
            marks = root.findall(".//s:path[@data-pnc-mark]", ns)
            self.assertTrue(cuts, p["id"])
            if "wall" in p["title"] or "ribs" in p["title"]:
                self.assertTrue(folds, p["id"])
            # closed outlines, or (unbacked paper: the default) open cut segments between tiny bridges
            self.assertTrue(all(c.get("stroke") == "red" and (c.get("d").endswith("Z") or p.get("perforated"))
                                for c in cuts))
            self.assertTrue(all(f.get("stroke") == "green" and f.get("data-fold") in
                                ("mountain", "valley", "score") for f in folds))
            self.assertEqual(len(marks), 4)

    def test_print_and_preview_files(self):
        from PIL import Image
        for p in self.job["pages"]:
            self.assertTrue((self.folder / p["print"]).read_bytes().startswith(b"%PDF"))
            with Image.open(self.folder / p["preview"]) as prev:
                self.assertAlmostEqual(prev.size[0] / prev.size[1], 8.5 / 11, places=2)

    def test_template_export_pairs_svg_and_pdf(self):
        pages = self.job["pages"]
        for p in pages:
            svg, pdf = self.tpl / f"{p['id']}.svg", self.tpl / f"{p['id']}.pdf"
            self.assertTrue(svg.exists() and pdf.exists(), p["id"])
            ET.parse(svg)                                   # well-formed
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
            self.assertEqual(svg.read_text(), (self.folder / p["cut"]).read_text())

    def test_pnc_lists_the_pages_with_their_groups(self):
        from pnc import library
        (card,) = library.list_jobs(self.folder.parent)
        self.assertEqual(card["page_count"], len(self.job["pages"]))
        self.assertEqual({p["group"] for p in card["pages"]}, {"L", "A", "O"})
        self.assertEqual(card["pages"][0]["group_title"], "Letter L")
        ref = library.resolve(self.folder, "a-sheet-2")
        self.assertTrue(ref.svg.endswith("pages/a-sheet-2/cut.svg"))

    def test_html_has_the_group_picker(self):
        html = (ROOT / "pnc" / "static" / "index.html").read_text()
        self.assertIn('id="pGroups"', html)
        self.assertIn("p.group", html)

    def test_instructions_page_exists(self):
        self.assertGreater((self.folder / "instructions.pdf").stat().st_size, 1000)


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class PncCutTests(unittest.TestCase):
    """A letter sheet loaded in vevor-pnc with the simulated cutter: red outlines are cut, green folds are not."""

    def test_simulated_cut_of_a_sheet(self):
        import sys
        sys.path.insert(0, str(ROOT / "tests"))
        from test_pnc_phone import register
        from test_pnc_v2 import Env
        env = Env(fake="rot=1.5,dx=20,dy=15")
        try:
            folder, _ = letters.build_project("L", out_dir=env.jobs, date="2026-12-28")
            env.cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
            s = env.session(str(folder))
            s.connect("sim")
            s.confirm_directions()
            s.set_mode("quick")
            job = json.loads((folder / "job.json").read_text())
            first = job["pages"][0]["id"]
            s.load(str(folder), job_id=folder.name, page=first)
            root = ET.parse(folder / "pages" / first / "cut.svg").getroot()
            n_red = len(root.findall(".//{http://www.w3.org/2000/svg}g[@id='cut']/{http://www.w3.org/2000/svg}path"))
            self.assertEqual(s.state()["job"]["paths"], n_red)
            self.assertTrue(s.state()["cut_key"].endswith(f"|cardstock-80lb|{first}"))
            s.set_mode("quick")
            register(s, [1, 4])
            s.cut(confirm=True, wait=True, expect=s.state()["cut_key"])
            self.assertEqual(s.last_cut["status"], "done")
            self.assertIn("PD", s.cutter.text())
            s.close()
        finally:
            env.close()


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class CliTests(unittest.TestCase):
    def test_letters_command_makes_one_project(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(crafts_main(["letters", "o o 7", "--out", d, "--date", "2026-12-28",
                                          "--height", "6", "--depth", "1"]), 0)
            (f,) = list(Path(d).iterdir())
            self.assertEqual(f.name, "2026-12-28-paper-letters-o7")
            j = json.loads((f / "job.json").read_text())
            self.assertEqual({p["group"] for p in j["pages"]}, {"O", "7"})

    def test_bad_input_is_refused_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(crafts_main(["letters", "a#", "--out", d]), 2)
            self.assertEqual(list(Path(d).iterdir()), [])


class NoPersonalNamesTest(unittest.TestCase):
    def test_sources_and_glyph_data_are_generic(self):
        text = "".join((ROOT / "crafts" / n).read_text()
                       for n in ("letters.py", "letterparts.py", "fontglyphs.py", "thinfeat.py"))
        for word in ("andy", "/home/"):
            self.assertNotIn(word, text.lower())


if __name__ == "__main__":
    unittest.main()
