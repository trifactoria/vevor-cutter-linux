"""Flat bottoms for standing paper letters (crafts/flatbase.py, `letters --flat-base`): where the outline
is cut, the BASE plate in the wall, the FOOT plate, the 2D standing check (centre of mass of the face over
the contact span) for the Shrikhand capitals of "CURLY" and a lowercase y that needs a foot, the project, the
instructions and the CLI.  Nothing touches the cutter, USB or a printer."""

import json
import math
import tempfile
import unittest
from pathlib import Path

from crafts_fixtures import HAVE_IMAGING, ROOT

try:
    import fontTools  # noqa: F401
    HAVE_FONTTOOLS = True
except ImportError:
    HAVE_FONTTOOLS = False

if HAVE_IMAGING:
    from crafts import assembly
    from crafts import flatbase as fb
    from crafts import letterparts as lp
    from crafts import letters
    from crafts import pattern as pat
    from crafts.__main__ import main as crafts_main

FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
NEEDS = unittest.skipUnless(HAVE_IMAGING and HAVE_FONTTOOLS, "needs Pillow, numpy, OpenCV and fontTools")
NEEDS_IMG = unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")


def circle(cx, cy, r, n=200, cw=False):
    pts = [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    return pts[::-1] if cw else pts


def leaning():
    """A slanted stroke (a / leaning right) on a narrow rounded toe: its centre of mass is far to the
    right of anything it could stand on."""
    toe = [(0.5 + 0.5 * math.cos(math.pi + math.pi * k / 20), 0.5 + 0.5 * math.sin(math.pi + math.pi * k / 20))
           for k in range(21)]                       # half circle, lowest point (0.5, 0)
    return [toe + [(5.0, 5.0), (4.0, 5.0)]]


def build(polys, flat_in=fb.DEFAULT_FLAT_IN, tabs="v", foot="auto", ribs=0):
    part, flats, cut = fb.cut_part(polys, flat_in)
    o = lp.Outline("T", polys=part, flats=flats)
    o.cut_plan = cut
    return lp.Letter("T", depth=1.5, ribs=ribs, outline=o, tag="T", tabs=tabs, foot=foot)


@NEEDS_IMG
class Cut(unittest.TestCase):
    def test_disk_is_cut_at_the_height_with_the_right_chord(self):
        polys, flats, plan = fb.cut_part([circle(3, 3, 3)], 0.35)
        self.assertEqual(plan.kind, "trimmed")
        self.assertAlmostEqual(plan.trim_in, 0.35)
        self.assertEqual(len(flats), 1)
        want = 2 * math.sqrt(9 - (3 - 0.35) ** 2)
        self.assertAlmostEqual(flats[0][1] - flats[0][0], want, delta=0.02)
        self.assertAlmostEqual(min(p[1] for p in polys[0]), 0.35, places=9)

    def test_a_flat_bar_is_only_trued_up(self):
        polys, flats, plan = fb.cut_part([[(0, 0), (4, 0.02), (4, 5), (0, 5)]], 0.35)
        self.assertEqual(plan.kind, "flat bar")
        self.assertAlmostEqual(plan.trim_in, fb.FLAT_TOL_IN)
        self.assertGreater(flats[0][1] - flats[0][0], 3.9)

    def test_a_narrow_bottom_is_trimmed_deeper_to_one_inch(self):
        vee = [[(2.0, 0.0), (4.0, 4.0), (0.0, 4.0)]]           # width at y is y: 0.35 in at 0.35 in
        _, flats, plan = fb.cut_part(vee, 0.35)
        self.assertEqual(plan.kind, "trimmed deeper")
        self.assertAlmostEqual(plan.trim_in, 1.0, places=6)
        self.assertGreaterEqual(flats[0][1] - flats[0][0], fb.MIN_BASE_IN - 1e-6)
        spike = [[(2.0, 0.0), (2.2, 3.0), (4.0, 3.0), (4.0, 5.0), (0.0, 5.0), (0.0, 3.0), (1.8, 3.0)]]
        _, _, plan = fb.cut_part(spike, 0.35)
        self.assertLessEqual(plan.trim_in, fb.MAX_DEEP_IN + 1e-9)    # never deeper than 1 in

    def test_two_feet_give_two_flat_edges(self):
        arch = [[(0, 0), (1.5, -0.1), (1.6, 2), (3.4, 2), (3.5, -0.1), (5, 0), (5, 4), (0, 4)]]
        _, flats, plan = fb.cut_part(arch, 0.35)
        self.assertEqual(len(flats), 2)
        self.assertLess(flats[0][1], flats[1][0])

    def test_counters_below_the_line_are_errors_or_dropped(self):
        ring = circle(3, 3, 3)
        with self.assertRaises(fb.FlatBaseError):
            fb.cut_part([ring, circle(3, 0.6, 0.4, cw=True)], 0.35)
        polys, _, _ = fb.cut_part([ring, circle(3, 3, 1, cw=True)], 0.35)
        self.assertEqual(len(polys), 2)


@NEEDS_IMG
class BasePlate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.disk = {t: build([circle(3, 3, 3)], tabs=t, ribs=2) for t in ("v", "classic")}

    def test_verifies_in_both_layouts(self):
        for L in self.disk.values():
            self.assertTrue(L.verify())

    def test_the_flat_run_is_its_own_segment(self):
        for L in self.disk.values():
            o = L.outline
            self.assertEqual(o.outer.pts[0], (o.flats[0][0], 0.0))
            bases = L.base_pieces
            self.assertEqual(len(bases), 1)
            b = bases[0]
            self.assertEqual((b.meta["s0"], b.id), (0.0, "T-W1"))
            self.assertAlmostEqual(b.meta["body"], o.flats[0][1] - o.flats[0][0], places=6)
            self.assertIn("BASE", b.meta["title"][0])
            self.assertEqual(sum(1 for p in L.wall if p.meta.get("base")), 1)

    def test_base_has_its_own_tabs_and_no_face_flap(self):
        L = self.disk["v"]
        b = L.base_pieces[0]
        self.assertEqual(b.meta["glue"]["flap_in"], 0.0)
        self.assertGreaterEqual(b.meta["glue"]["long"], 1)
        s0, s1 = L.outline.bases[0][0]
        for f in L.v_plan[0].flaps:
            self.assertLessEqual(min(f["s1"], s1) - max(f["s0"], s0), 1e-6)
        long_tabs = [t for t in b.tabs if max(p[0] for p in t) <= b.meta["body"] + 1e-9]
        self.assertEqual(len(long_tabs), 2)                     # one to each face

    def test_corner_joints_fold(self):
        """The J tabs at both base corners fold up along the joint: a fold line at the end of the base and at
        the end of the strip before it."""
        for L in self.disk.values():
            b = L.base_pieces[0]
            last = L.wall[-1]
            for p in (b, last):
                xs = [pts[0][0] for pts, kind in p.folds if len(pts) == 2 and abs(pts[0][0] - pts[1][0]) < 1e-9]
                self.assertTrue(any(abs(x - p.meta["body"]) < 1e-9 for x in xs), p.id)

    def test_strip_lengths_still_match(self):
        for L in self.disk.values():
            for row in L.strip_lengths():
                self.assertAlmostEqual(row["strip_in"], row["outline_in"], delta=0.5 / 25.4)

    def test_no_flat_base_no_change(self):
        a = lp.Letter("T", depth=1.5, ribs=0, outline=lp.Outline("T", polys=[circle(3, 3, 3)]), tag="T", tabs="v")
        self.assertEqual((a.outline.flats, a.outline.bases, a.foot, a.standing), ([], {}, None, None))
        self.assertFalse(a.base_pieces)


@NEEDS_IMG
class Standing(unittest.TestCase):
    def test_the_leaning_stroke_falls_over_without_a_foot(self):
        L = build(leaning(), foot=False)
        st = fb.stability(L.outline)
        self.assertFalse(st["inside"])
        self.assertIsNone(L.foot)

    def test_the_foot_brings_the_centre_of_mass_inside(self):
        L = build(leaning())
        self.assertIsNotNone(L.foot)
        wf = L.standing["with_foot"]
        self.assertTrue(wf["inside"])
        self.assertGreaterEqual(wf["margin"], fb.FOOT_REACH_IN - 1e-6)
        own = L.standing["own"]["width"]
        self.assertGreaterEqual(L.foot.meta["width"], max(fb.FOOT_FACTOR * own, fb.MIN_BASE_IN) - 1e-6)
        self.assertEqual(L.foot.kind, "foot")
        self.assertIn(L.foot, L.pieces)
        self.assertTrue(L.verify())

    def test_silhouette_centroid(self):
        A, cx, cy = fb.silhouette([[(0, 0), (4, 0), (4, 2), (0, 2)], [(1, 0.5), (1, 1.5), (2, 1.5), (2, 0.5)]])
        self.assertAlmostEqual(A, 7.0)
        self.assertAlmostEqual(cx, (8 * 2 - 1 * 1.5) / 7)
        self.assertAlmostEqual(cy, 1.0)


@NEEDS
class Capitals(unittest.TestCase):
    """CURLY in Shrikhand capitals stands on its flat bottoms (R on two legs); a lowercase Shrikhand y
    does not without a foot (its tail puts the centre of mass outside the base)."""

    @classmethod
    def setUpClass(cls):
        cls.word = letters.Word("CURLY", font=str(FONT), height=8.5, tabs="v", flat_base=0.35)
        cls.rows = {r["ch"]: r for r in cls.word.standing()}

    def test_every_letter_stands_on_its_own(self):
        self.assertEqual(sorted(self.rows), ["C", "L", "R", "U", "Y"])
        for ch, r in self.rows.items():
            self.assertTrue(r["inside"], ch)
            self.assertGreaterEqual(r["margin_in"], fb.STABLE_MARGIN_IN, ch)
            self.assertGreaterEqual(r["contact_in"], fb.MIN_BASE_IN, ch)
            self.assertFalse(r["foot"], ch)

    def test_flat_bars_keep_their_shape_and_round_bottoms_are_cut(self):
        self.assertEqual(self.rows["L"]["cut"], "flat bar")
        self.assertAlmostEqual(self.rows["L"]["trim_in"], round(fb.FLAT_TOL_IN, 3))
        for ch in "UC":
            self.assertEqual(self.rows[ch]["cut"], "trimmed")
            self.assertAlmostEqual(self.rows[ch]["trim_in"], 0.35)

    def test_base_plates_and_verify(self):
        for g in self.word.glyphs:
            for L in g.parts:
                self.assertEqual(len(L.base_pieces), 2 if g.ch == "R" else 1, g.ch)   # R stands on two legs
                self.assertEqual(len(L.base_pieces), len(L.outline.flats))
                self.assertTrue(L.verify())

    def test_classic_tabs_too(self):
        w = letters.Word("UC", font=str(FONT), height=8.5, tabs="classic", flat_base=0.35)
        for g in w.glyphs:
            self.assertEqual(len(g.parts[0].base_pieces), 1)

    def test_lowercase_y_needs_a_foot(self):
        w = letters.Word("y", font=str(FONT), height=8.5, flat_base=0.35)
        L = w.glyphs[0].parts[0]
        self.assertFalse(L.standing["own"]["inside"])            # it would fall over on its base alone
        self.assertIsNotNone(L.foot)
        self.assertTrue(L.standing["with_foot"]["inside"])
        self.assertTrue(any("FOOT" in x for x in w.warnings()))


@NEEDS
class Project(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder, cls.parts = letters.build_project(
            "UY", out_dir=cls.tmp.name, date="2026-12-29", font=str(FONT), height=6.0, flat_base=0.35,
            pattern=pat.demo_pattern(256), guides="back", slug="caps")
        cls.word = letters.build_project.word

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_job_records_the_flat_base_and_the_standing_check(self):
        job = json.loads((self.folder / "job.json").read_text())
        self.assertEqual(job["flat_base_in"], 0.35)
        self.assertEqual([r["ch"] for r in job["standing"]], ["U", "Y"])
        self.assertIn("BASE plate", job["notes"])
        self.assertTrue(any("base W1" in p["title"] for p in job["pages"]))

    def test_instructions_name_the_base(self):
        L = self.parts[0]
        b = L.base_pieces[0]
        self.assertIn("BASE plate", assembly.describe(L, b))
        rows = assembly.checklist_rows(L, {})
        self.assertIn(("base plate"), [r[2] for r in rows])
        pages = assembly.glyph_pages(self.word.glyphs[0])
        self.assertGreaterEqual(len(pages), 4)

    def test_rewrite_keeps_the_cut_files(self):
        before = {p: p.read_text() for p in self.folder.glob("pages/*/cut.svg")}
        letters.rewrite_instructions(self.folder, "UY", font=str(FONT), height=6.0)
        self.assertEqual(before, {p: p.read_text() for p in self.folder.glob("pages/*/cut.svg")})


@NEEDS_IMG
class Cli(unittest.TestCase):
    def test_flat_base_option(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(crafts_main(["letters", "o", "--out", d, "--date", "2026-12-29", "--height", "4",
                                          "--depth", "1", "--flat-base", "--slug", "fb"]), 0)
            self.assertEqual(crafts_main(["letters", "o", "--out", d, "--date", "2026-12-29", "--height", "4",
                                          "--depth", "1", "--slug", "plain"]), 0)
            fbj = json.loads((Path(d) / "2026-12-29-fb" / "job.json").read_text())
            plain = json.loads((Path(d) / "2026-12-29-plain" / "job.json").read_text())
            self.assertEqual(fbj["flat_base_in"], 0.35)
            self.assertNotIn("flat_base_in", plain)
            self.assertNotEqual([p.read_text() for p in sorted((Path(d) / "2026-12-29-fb").glob("pages/*/cut.svg"))],
                                [p.read_text() for p in sorted((Path(d) / "2026-12-29-plain").glob("pages/*/cut.svg"))])
            self.assertEqual(crafts_main(["letters", "o", "--out", d, "--height", "4", "--flat-base", "3"]), 2)


if __name__ == "__main__":
    unittest.main()
