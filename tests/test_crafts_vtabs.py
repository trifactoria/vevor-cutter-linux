"""3D paper letters with tabs="v": flaps on the faces along the straight runs, V-cut teeth on the wall
strip along the curves (letterparts.plan_v).  Strip length against the outline, teeth that do not
overlap when folded, sizes, every stretch glued once, the project, the CLI, the instructions and a
simulated cut.  Shrikhand (bundled) and Poppins with neutral words.  Nothing touches the cutter, USB or
a printer."""

import json
import math
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from crafts_fixtures import HAVE_IMAGING, ROOT

try:
    import fontTools  # noqa: F401
    HAVE_FONTTOOLS = True
except ImportError:
    HAVE_FONTTOOLS = False

if HAVE_IMAGING:
    from crafts import assembly
    from crafts import letterparts as lp
    from crafts import letters
    from crafts import tabviews
    from crafts.__main__ import main as crafts_main

MM = 1 / 25.4
FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
POPPINS = ROOT / "crafts" / "fonts" / "Poppins-Bold.ttf"
NEEDS = unittest.skipUnless(HAVE_IMAGING and HAVE_FONTTOOLS, "needs Pillow, numpy, OpenCV and fontTools")


def circle(cx, cy, r, n=160, cw=False):
    pts = [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    return pts[::-1] if cw else pts


def square_with_hole():
    """5 x 5 in square (four straight sides) with a round counter of radius 1.2 in."""
    outer = [(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]
    return lp.Outline("T", polys=[outer, circle(2.5, 2.5, 1.2, cw=True)])


def wall_tabs(piece):
    """The glue tabs of a wall piece (the joint's overlap tab left out), as polygons in strip coordinates."""
    L = piece.meta["body"]
    return [t for t in piece.tabs if min(p[0] for p in t) < L - 1e-9]


@NEEDS
class SyntheticShapes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sq = lp.Letter("T", depth=1.5, ribs=0, outline=square_with_hole(), tag="T", tabs="v")
        cls.disk = lp.Letter("D", depth=1.5, ribs=0, outline=lp.Outline("D", polys=[circle(2.5, 2.5, 2.5, 200)]),
                             tag="D", tabs="v")

    def test_both_verify(self):
        self.assertTrue(self.sq.verify())
        self.assertTrue(self.disk.verify())

    def test_straight_sides_get_face_flaps_and_no_strip_tab(self):
        outer = self.sq.v_plan[0]
        self.assertEqual(len(outer.flaps), 4)
        for f in outer.flaps:
            self.assertGreaterEqual(f["s1"] - f["s0"], lp.FLAP_MIN_IN)
        self.assertEqual([sp for sp in outer.spans if sp[5] == "tooth"], [])
        share, problems = lp.coverage(self.sq.outline.outer, outer)
        self.assertEqual(problems, [])
        self.assertGreater(share, 0.9)
        # the face carries the flaps: cut outline outside the square, a fold along each side
        cut = self.sq.front.cuts[0]
        self.assertLess(min(p[0] for p in cut), -lp.FLAP_IN + 1e-6)
        self.assertEqual(len(self.sq.front.folds), 4)
        self.assertEqual(len(self.sq.front.tabs), 4)
        self.assertEqual(lp.thin_features(self.sq.front.cuts), [])

    def test_round_contours_get_teeth_sized_from_the_radius(self):
        for L, R in ((self.disk, 2.5), (self.sq, 1.2)):
            ri = 0 if L is self.disk else 1
            plan = L.v_plan[ri]
            self.assertEqual(plan.flaps, [])
            teeth = [sp for sp in plan.spans if sp[5] == "tooth"]
            p = lp.tooth_pitch(R if L is self.disk else -R)
            want = 2 * math.pi * R / p
            self.assertLessEqual(abs(len(teeth) - want), 3, (len(teeth), want))
            for sp in teeth:
                self.assertGreaterEqual(sp[1] - sp[0], lp.TOOTH_MIN_BASE_IN - 1e-9)
                self.assertLessEqual(sp[1] - sp[0], lp.TOOTH_MAX_IN + 1e-9)

    def test_pitch_follows_the_radius(self):
        self.assertLess(lp.tooth_pitch(0.3), lp.tooth_pitch(1.0))
        self.assertLess(lp.tooth_pitch(1.0), lp.tooth_pitch(4.0))
        self.assertGreaterEqual(lp.tooth_pitch(0.05), lp.TOOTH_MIN_IN)
        self.assertLessEqual(lp.tooth_pitch(100.0), lp.TOOTH_MAX_IN)
        self.assertLess(lp.tooth_pitch(-0.5), lp.tooth_pitch(0.5))        # inside curves: smaller turn per tooth

    def test_outside_curve_teeth_close_up_without_overlap(self):
        ring, plan = self.disk.outline.outer, self.disk.v_plan[0]
        self.assertEqual(lp.bent_overlaps(ring, plan.spans), [])
        gaps = [g for g in lp.bent_gaps(ring, plan.spans)]
        self.assertTrue(gaps)
        for s, gap, rad in gaps:
            self.assertGreater(rad, 0)
            self.assertGreater(gap, 0.4 * MM)
            self.assertLess(gap, 2.0 * MM)                 # the V cuts close to about 1 mm

    def test_inside_curve_teeth_fan_without_overlap(self):
        ring, plan = self.sq.outline.rings[1], self.sq.v_plan[1]
        self.assertEqual(lp.bent_overlaps(ring, plan.spans), [])
        for s, gap, rad in lp.bent_gaps(ring, plan.spans):
            self.assertLess(rad, 0)
            self.assertLess(gap, 7 * MM)                   # fanned open a few mm, the base stays closed

    def test_wall_pieces_carry_the_teeth(self):
        n = 0
        for p in self.disk.wall:
            for t in wall_tabs(p):
                ys = [q[1] for q in t]
                base = [q[0] for q in t if abs(q[1] - lp.TAB_IN) < 1e-9 or abs(q[1] - lp.TAB_IN - 1.5) < 1e-9]
                self.assertGreaterEqual(max(base) - min(base), 3 * MM - 1e-9)
                h = max(ys) - min(ys)
                self.assertLessEqual(h, lp.TAB_IN + 1e-9)
                self.assertGreaterEqual(h, lp.TOOTH_MIN_H_IN - 1e-9)
                n += 1
        self.assertGreater(n, 40)
        for p in self.disk.wall + self.sq.wall:
            self.assertEqual(lp.thin_features(p.cuts), [], p.id)


@NEEDS
class Words(unittest.TestCase):
    """Strip length = outline length per segment, for several fonts and words, in both layouts."""

    @classmethod
    def setUpClass(cls):
        cls.words = {(w, f.name, t): letters.Word(w, font=str(f), height=8.5, tabs=t)
                     for w, f, t in (("Hay", FONT, "v"), ("Lucky", FONT, "v"), ("Bog", POPPINS, "v"),
                                     ("Hay", FONT, "classic"))}
        cls.words[("SQ8", "bundled", "v")] = letters.Word("SQ8", height=7.0, tabs="v")

    def letters_(self, tabs=None):
        for key, w in self.words.items():
            if tabs and key[2] != tabs:
                continue
            for g in w.glyphs:
                for L in g.parts:
                    yield key, g, L

    def test_strip_length_equals_outline_length_per_segment(self):
        for key, g, L in self.letters_():
            rows = L.strip_lengths()
            self.assertEqual(len(rows), len(L.wall))
            for r in rows:
                self.assertLess(abs(r["strip_in"] - r["outline_in"]), 0.5 * MM, (key, r))
            for ri, ring in enumerate(L.outline.rings):
                tot = sum(r["strip_in"] for r in rows if r["ring"] == ri)
                self.assertAlmostEqual(tot, ring.perimeter, places=6)

    def test_segments_between_numbered_points_match(self):
        """The numbers printed on the strip sit at the same arc length as on the face."""
        for key, g, L in self.letters_("v"):
            for p in L.wall:
                for x, y, text, *_ in p.labels:
                    if str(text).isdigit():
                        num = int(text)
                        s = next(s for n, ri, s in L.anchors if n == num)
                        self.assertAlmostEqual(p.meta["s0"] + x - 0.04, s, places=6)

    def test_teeth_never_overlap_and_meet_the_sizes(self):
        for key, g, L in self.letters_("v"):
            for ring, plan in zip(L.outline.rings, L.v_plan):
                self.assertEqual(lp.bent_overlaps(ring, plan.spans), [], (key, g.ch))
                for sp in plan.spans:
                    self.assertGreaterEqual(sp[1] - sp[0], lp.TOOTH_MIN_BASE_IN - 1e-9)
                    self.assertLessEqual(sp[4], lp.TAB_IN + 1e-9)
                    self.assertGreaterEqual(sp[4], lp.TOOTH_MIN_H_IN * 0.6 - 1e-9)
                    self.assertGreaterEqual(sp[3] - sp[2], lp.TOOTH_TIP_IN * 0.6 - 1e-9)

    def test_outside_curves_close_to_a_few_mm(self):
        for key, g, L in self.letters_("v"):
            for ring, plan in zip(L.outline.rings, L.v_plan):
                creases = [ring.s[i] for i in range(ring.n) if abs(ring.turn[i]) > math.radians(lp.CORNER_DEG)]
                byb = {sp[0]: sp for sp in plan.spans}
                bye = {sp[1]: sp for sp in plan.spans}
                for s, gap, rad in lp.bent_gaps(ring, plan.spans):
                    if rad <= 0 or math.isinf(rad) or any(abs(s - c) < 0.15 for c in creases):
                        continue
                    nxt, prv = byb.get(s), bye.get(s)
                    if nxt is None or prv is None or min(nxt[4], prv[4]) < lp.TAB_IN - 1e-9:
                        continue                         # a shortened tooth: its corner sits lower
                    phi = lp._chord_angle(ring, nxt[0], nxt[1]) - lp._chord_angle(ring, prv[0], prv[1])
                    if (phi + math.pi) % (2 * math.pi) - math.pi <= 0:
                        continue                         # the chords turn inward here (an S bend)
                    self.assertLess(gap, 3 * MM, (key, g.ch, s))

    def test_every_stretch_is_glued_once(self):
        for key, g, L in self.letters_("v"):
            for ring, plan in zip(L.outline.rings, L.v_plan):
                share, problems = lp.coverage(ring, plan)
                self.assertEqual(problems, [], (key, g.ch))
                self.assertGreater(share, lp.MIN_TAB_COVER, (key, g.ch, ring.name))

    def test_flaps_stay_clear_of_the_letter_and_each_other(self):
        for key, g, L in self.letters_("v"):
            polys = [f["poly"] for plan in L.v_plan for f in plan.flaps]
            for poly in polys:
                for t in (0.25, 0.5, 0.75):
                    q = (poly[1][0] + (poly[2][0] - poly[1][0]) * t, poly[1][1] + (poly[2][1] - poly[1][1]) * t)
                    self.assertFalse(L.outline.inside(q), (key, g.ch))
            for i in range(len(polys)):
                for j in range(i + 1, len(polys)):
                    self.assertEqual(lp.overlap_area(polys[i], polys[j]), 0.0)
            self.assertEqual(lp.thin_features(L.front.cuts), [], (key, g.ch))

    def test_classic_is_the_old_layout(self):
        for key, g, L in self.letters_("classic"):
            self.assertIsNone(L.v_plan)
            self.assertEqual(L.front.tabs, [])
            for ring, info in zip(L.outline.rings, L.wall_plan):
                spans = lp.tab_spans(ring, lp.plan_breaks(ring), lp.TAB_IN, L.outline)
                self.assertAlmostEqual(info["tab_length"], sum(b1 - b0 for b0, b1, _, _ in spans))

    def test_curve_spots_and_pictures(self):
        w = self.words[("Hay", FONT.name, "v")]
        L = w.glyphs[-1].parts[0]                       # the y: outside and inside curves
        vex, cave = tabviews.curve_spots(L)
        self.assertIsNotNone(vex)
        self.assertIsNotNone(cave)
        im = tabviews.closeup_pair(L, vex, ppi=40, title="outside curve", width=220, height=300)
        self.assertEqual(im.size, (220, 300))


@NEEDS
class ProjectAndInstructions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder, cls.parts = letters.build_project("Ly", out_dir=cls.tmp.name, date="2026-12-29", font=str(FONT),
                                                      height=6.0)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_job_records_the_layout_and_faces_have_flaps(self):
        job = json.loads((self.folder / "job.json").read_text())
        self.assertEqual(job["tabs"], "v")
        L = self.parts[0]
        self.assertTrue(L.front.tabs)
        root = ET.parse(self.folder / "pages" / "l-sheet-1" / "cut.svg").getroot()
        folds = root.findall(".//{http://www.w3.org/2000/svg}g[@id='fold']/{http://www.w3.org/2000/svg}path")
        self.assertEqual(len(folds), len(L.front.folds))

    def test_map_shows_flaps_and_teeth(self):
        L = self.parts[0]
        img, _ = assembly.draw_map(L, k=60)
        px = img.load()
        cols = {px[x, y] for x in range(0, img.width, 2) for y in range(0, img.height, 2)}
        self.assertIn(assembly.FLAP_COL, cols)
        self.assertIn(assembly.TOOTH_COL, cols)
        g = letters.build_project.word.glyphs[0]
        self.assertIn("V tabs", assembly.describe(L, L.wall[0]) + "".join(assembly.describe(L, p) for p in L.wall))
        pages = assembly.glyph_pages(g)
        self.assertGreaterEqual(len(pages), 4)

    def test_rewrite_keeps_the_cut_files(self):
        before = {p: p.read_text() for p in self.folder.glob("pages/*/cut.svg")}
        letters.rewrite_instructions(self.folder, "Ly", font=str(FONT), height=6.0)
        self.assertEqual(before, {p: p.read_text() for p in self.folder.glob("pages/*/cut.svg")})


@NEEDS
class Cli(unittest.TestCase):
    def test_tabs_option(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(crafts_main(["letters", "o", "--out", d, "--date", "2026-12-29", "--height", "4",
                                          "--depth", "1", "--tabs", "classic", "--slug", "c"]), 0)
            self.assertEqual(crafts_main(["letters", "o", "--out", d, "--date", "2026-12-29", "--height", "4",
                                          "--depth", "1", "--slug", "v"]), 0)
            c = json.loads((Path(d) / "2026-12-29-c" / "job.json").read_text())
            v = json.loads((Path(d) / "2026-12-29-v" / "job.json").read_text())
            self.assertEqual((c["tabs"], v["tabs"]), ("classic", "v"))
            cut_c = [p.read_text() for p in sorted((Path(d) / "2026-12-29-c").glob("pages/*/cut.svg"))]
            cut_v = [p.read_text() for p in sorted((Path(d) / "2026-12-29-v").glob("pages/*/cut.svg"))]
            self.assertNotEqual(cut_c, cut_v)
            # an old job (no "tabs" in job.json) is rewritten as classic
            del c["tabs"]
            (Path(d) / "2026-12-29-c" / "job.json").write_text(json.dumps(c))
            self.assertEqual(crafts_main(["letters", "o", "--height", "4", "--depth", "1",
                                          "--instructions-only", str(Path(d) / "2026-12-29-c")]), 0)


@NEEDS
class PncCut(unittest.TestCase):
    """A V-tab face sheet and wall sheet loaded in vevor-pnc with the simulated cutter."""

    def test_simulated_cut_of_face_and_wall_sheets(self):
        import sys
        sys.path.insert(0, str(ROOT / "tests"))
        from test_pnc_phone import register
        from test_pnc_v2 import Env
        env = Env(fake="rot=1.5,dx=20,dy=15")
        try:
            folder, _ = letters.build_project("L", out_dir=env.jobs, date="2026-12-29", font=str(FONT), height=6.0)
            env.cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
            job = json.loads((folder / "job.json").read_text())
            for page in (job["pages"][0], job["pages"][2]):
                s = env.session(str(folder))
                s.connect("sim")
                s.confirm_directions()
                s.set_mode("quick")
                pid = page["id"]
                s.load(str(folder), job_id=folder.name, page=pid)
                root = ET.parse(folder / "pages" / pid / "cut.svg").getroot()
                n_red = len(root.findall(".//{http://www.w3.org/2000/svg}g[@id='cut']/"
                                         "{http://www.w3.org/2000/svg}path"))
                self.assertEqual(s.state()["job"]["paths"], n_red)
                s.set_mode("quick")
                register(s, [1, 4])
                s.cut(confirm=True, wait=True, expect=s.state()["cut_key"])
                self.assertEqual(s.last_cut["status"], "done")
                self.assertIn("PD", s.cutter.text())
                s.close()
        finally:
            env.close()


if __name__ == "__main__":
    unittest.main()
