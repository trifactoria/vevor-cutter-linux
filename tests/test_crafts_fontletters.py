"""3D paper letters from a font file: outlines read with fontTools, the word at true proportions,
thin-feature treatment, tight curves and the wall, glyph parts, papers and the project.  Shrikhand
(bundled, SIL OFL) with the neutral word "Hay".  Nothing touches the cutter, USB or a printer."""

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
    from crafts import fontglyphs as fg
    from crafts import letterparts as lp
    from crafts import letters
    from crafts import thinfeat
    from crafts.__main__ import main as crafts_main

MM = 1 / 25.4
FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
NEEDS = unittest.skipUnless(HAVE_IMAGING and HAVE_FONTTOOLS, "needs Pillow, numpy, OpenCV and fontTools")


def bounds(polys):
    xs = [p[0] for c in polys for p in c]
    ys = [p[1] for c in polys for p in c]
    return min(xs), min(ys), max(xs), max(ys)


@NEEDS
class FontSourceTests(unittest.TestCase):
    def test_font_is_bundled_with_its_licence(self):
        self.assertTrue(FONT.exists())
        self.assertIn("SIL OPEN FONT LICENSE", (ROOT / "crafts" / "fonts" / "OFL-Shrikhand.txt").read_text().upper())

    def test_outlines_keep_case_and_sit_on_the_baseline(self):
        src = fg.FontGlyphs(FONT)
        H, h = src.contours("H"), src.contours("h")
        self.assertNotEqual(bounds(H), bounds(h))
        self.assertAlmostEqual(bounds(H)[1], 0, delta=15)                 # font units: on the baseline
        self.assertLess(bounds(src.contours("y"))[1], -100)               # a descender
        self.assertLess(bounds(src.contours("a"))[3], bounds(H)[3] * 0.85)  # x-height below cap height
        self.assertGreater(src.advance("H"), 0)
        self.assertEqual(len(src.contours("o")), 2)                       # outer + counter

    def test_missing_glyphs_and_files_are_errors(self):
        src = fg.FontGlyphs(FONT)
        self.assertFalse(src.has("\u4e00"))
        with self.assertRaises(fg.GlyphError):
            src.contours("\u4e00")
        with self.assertRaises(fg.GlyphError):
            fg.FontGlyphs(ROOT / "no-such-font.ttf")
        with self.assertRaises(ValueError):
            letters.letter_names("H\u4e00", src)

    def test_letter_names_keep_case_with_a_font_and_fold_it_without(self):
        self.assertEqual(letters.letter_names("Hay hay", fg.FontGlyphs(FONT)), ["H", "a", "y", "h"])
        self.assertEqual(letters.letter_names("Hay hay"), ["H", "A", "Y"])
        chars = ["A", "a", "&"]
        self.assertEqual([letters.page_tag(c, chars) for c in chars], ["a", "a-small", "u0026"])
        self.assertEqual(letters.piece_tag("&"), "u0026")


@NEEDS
class ThinFeatureTests(unittest.TestCase):
    """A 2 in square with a 1 in long, 3 mm wide hairline sticking out of its right side."""

    SQUARE = [(0, 0), (2, 0), (2, 2), (0, 2)]
    HAIR = [(0, 0), (2, 0), (2, 0.95), (3, 0.95), (3, 0.95 + 3 * MM), (2, 0.95 + 3 * MM), (2, 2), (0, 2)]

    def area(self, polys):
        return sum(lp.signed_area(p) for p in polys)

    def test_square_corners_are_not_thin(self):
        r = thinfeat.treat([self.SQUARE], 7 * MM)
        self.assertFalse(r.changed)
        self.assertEqual(r.changes, [])

    def test_trim_drops_the_hairline(self):
        r = thinfeat.treat([self.HAIR], 7 * MM, "trim")
        self.assertTrue(r.changed)
        self.assertEqual([c.kind for c in r.changes], ["trimmed"])
        self.assertAlmostEqual(r.changes[0].width_in / MM, 3.0, delta=0.6)
        self.assertLess(bounds(r.polys)[2], 2.05)                       # nothing left past the square
        self.assertAlmostEqual(abs(self.area(r.polys)), 4.0, delta=0.05)

    def test_thicken_makes_the_hairline_as_wide_as_the_limit_with_a_round_tip(self):
        r = thinfeat.treat([self.HAIR], 7 * MM, "thicken")
        self.assertEqual([c.kind for c in r.changes], ["thickened"])
        self.assertGreater(bounds(r.polys)[2], 2.95)                    # the hairline is kept
        # nothing below the limit is left
        lab, comps, _ = thinfeat.thin_parts(r.after, 7 * MM / 2 / r.res * 0.97)
        self.assertEqual(comps, [])
        # its width near the middle is about the limit
        mask = r.after
        col = int(round((2.5 - r.origin[0]) / r.res))
        width = mask[:, col].sum() * r.res
        self.assertAlmostEqual(width / MM, 7.0, delta=0.8)
        self.assertGreater(abs(self.area(r.polys)), abs(self.area([self.HAIR])))

    def test_none_only_warns(self):
        r = thinfeat.treat([self.HAIR], 7 * MM, "none")
        self.assertFalse(r.changed)
        self.assertEqual([c.kind for c in r.changes], ["below limit"])
        self.assertEqual(r.polys, [self.HAIR])

    def test_narrow_gaps_are_reported_not_changed(self):
        u = [(0, 0), (2, 0), (2, 2), (1.05, 2), (1.05, 0.5), (0.95, 0.5), (0.95, 2), (0, 2)]   # 2.5 mm slot
        r = thinfeat.treat([u], 7 * MM)
        self.assertIn("narrow gap", [c.kind for c in r.changes])
        self.assertFalse(r.changed)

    def test_overlapping_contours_are_united(self):
        a = [(0, 0), (1, 0), (1, 1), (0, 1)]
        b = [(0.5, 0), (1.5, 0), (1.5, 1), (0.5, 1)]
        mask, _ = thinfeat.rasterise([a, b], 0.01, 0.1)
        n, _ = __import__("cv2").connectedComponents((~mask).astype("uint8"))
        self.assertEqual(n, 2)                                            # no hole where they overlap


@NEEDS
class PartsTests(unittest.TestCase):
    def test_group_parts(self):
        sq = lambda x, y, s: [(x, y), (x + s, y), (x + s, y + s), (x, y + s)]
        parts = letters.group_parts([sq(0, 0, 1), sq(0, 2, 0.3)])              # an i: stem and dot
        self.assertEqual(len(parts), 2)
        parts = letters.group_parts([sq(0, 0, 3), sq(1, 1, 1)])                # an O
        self.assertEqual([len(p) for p in parts], [2])
        parts = letters.group_parts([sq(0, 0, 5), sq(1, 1, 3), sq(2, 2, 1)])   # a ring with a dot inside
        self.assertEqual(sorted(len(p) for p in parts), [1, 2])


@NEEDS
class WordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.word = letters.Word("Hay", font=FONT, height=8.5)
        cls.src = fg.FontGlyphs(FONT)

    def test_one_scale_for_the_whole_word(self):
        w = self.word
        self.assertLessEqual(w.scale, 1.0)
        fb = {g.ch: bounds(g.font_polys) for g in w.glyphs}
        top = max(b[3] for b in fb.values())
        bot = min(b[1] for b in fb.values())
        self.assertAlmostEqual(top - bot, 8.5 * w.scale, places=3)        # descender to cap top
        for g in w.glyphs:                                                 # every letter by the same factor
            u = bounds(self.src.contours(g.ch))
            self.assertAlmostEqual((fb[g.ch][3] - fb[g.ch][1]) / (u[3] - u[1]), w.k, places=6)
        self.assertLess(fb["a"][3], fb["H"][3] * 0.85)                    # x-height under the cap height
        self.assertLess(fb["y"][1], -0.5)                                 # descender below the baseline

    def test_treated_letters_keep_their_baseline_position(self):
        H = next(g for g in self.word.glyphs if g.ch == "H")
        self.assertAlmostEqual(H.bounds()[1], 0.0, delta=0.05)
        y = next(g for g in self.word.glyphs if g.ch == "y")
        self.assertLess(y.bounds()[1], -0.5)

    def test_every_face_fits_a_sheet_and_verifies(self):
        for g in self.word.glyphs:
            for L in g.parts:
                self.assertTrue(L.verify())
                self.assertTrue(letters.fits_alone(lp.face_polys(L.outline)[0]))

    def test_sequence_follows_the_text(self):
        seq = [g.ch for g, _ in self.word.sequence if g]
        self.assertEqual(seq, ["H", "a", "y"])
        xs = [x for _, x in self.word.sequence]
        self.assertEqual(xs, sorted(xs))

    def test_no_wall_runs_through_itself_and_no_tab_reaches_across_at_1p5_in(self):
        for g in self.word.glyphs:
            for L in g.parts:
                self.assertEqual(L.depth, 1.5)
                self.assertEqual(lp.contour_crossings(L.outline), [], g.ch)
                self.assertEqual(lp.wall_problems(L.outline, 1.5), [], g.ch)
                for ring in L.outline.rings:
                    for b0, b1, f0, f1 in lp.tab_spans(ring, lp.plan_breaks(ring), lp.TAB_IN, L.outline):
                        for k in range(9):
                            (x, y), d = ring.at(f0 + (f1 - f0) * k / 8)
                            q = (x - d[1] * lp.TAB_IN, y + d[0] * lp.TAB_IN)
                            self.assertTrue(L.outline.inside(q), (g.ch, ring.name, f0))

    def test_tight_inside_curves_have_no_tab_and_a_fold(self):
        found = 0
        for g in self.word.glyphs:
            for L in g.parts:
                for ring in L.outline.rings:
                    zones = lp.tight_zones(ring)
                    spans = lp.tab_spans(ring, lp.plan_breaks(ring), lp.TAB_IN, L.outline)
                    creases = [b.s for b in lp.plan_breaks(ring) if b.kind == "crease"]
                    for z0, z1, st, rad, v in zones:
                        found += 1
                        self.assertLess(rad, lp.TIGHT_CONCAVE_IN)
                        for b0, b1, f0, f1 in spans:
                            self.assertFalse(f0 < st < f1, (g.ch, st))
                        self.assertTrue(any(abs(c - st) < 1e-6 for c in creases), (g.ch, st))
        self.assertGreater(found, 0)                       # Shrikhand's spurs meet the stems in tight curves
        self.assertTrue(any("tight inside curve" in w for w in self.word.warnings()))

    def test_synthetic_tight_fillet(self):
        # an L whose inside corner is a 0.1 in radius fillet
        pts = [(0, 0), (4, 0), (4, 1)]
        r = 0.1
        cx, cy = 1 + r, 1 + r
        pts += [(cx + r * math.cos(a), cy + r * math.sin(a))
                for a in [math.pi * 1.5 - math.pi / 2 * k / 12 for k in range(13)]]
        pts += [(1, 5), (0, 5)]
        ring = lp.Ring(pts)
        zones = lp.tight_zones(ring)
        self.assertEqual(len(zones), 1)
        self.assertAlmostEqual(zones[0][3], 0.1, delta=0.03)
        o = lp.Outline("L", polys=[pts], simplify_in=0.0005)   # keep the arc (coarser, it becomes creases)
        L = lp.Letter("L", 5, 1.5, 2, outline=o, tag="L")
        self.assertTrue(L.verify())
        self.assertEqual(len(L.tight_spots()), 1)
        valleys = [f for p in L.wall for f in p.folds if f[1] == "valley"]
        self.assertEqual(len(valleys), 1)                   # the fillet is folded, the corners are creases
        sharp = lp.Ring([(0, 0), (4, 0), (4, 1), (1, 1), (1, 5), (0, 5)])
        self.assertEqual(lp.tight_zones(sharp), [])          # a sharp corner is a crease, not a tight curve

    def test_crossing_contours_are_found(self):
        bow = lp.Outline("X", polys=[[(0, 0), (2, 2), (2, 0), (0, 2)]])
        self.assertTrue(lp.contour_crossings(bow))
        self.assertTrue(lp.wall_problems(bow, 1.5))


@NEEDS
class FontProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder, cls.parts = letters.build_project("Hay", out_dir=cls.tmp.name, date="2026-12-28", font=FONT)
        cls.word = letters.build_project.word
        cls.job = json.loads((cls.folder / "job.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_groups_pages_and_papers(self):
        j = self.job
        self.assertEqual(self.folder.name, "2026-12-28-paper-letters-hay")
        self.assertEqual([g for g in dict.fromkeys(p["group"] for p in j["pages"])], ["H", "a", "y"])
        self.assertEqual(j["name"], "3D paper letters: H, a, y")
        self.assertEqual(j["depth_in"], 1.5)
        for p in j["pages"]:
            self.assertTrue(p["id"].startswith(p["group"].lower() + "-sheet-"))
            faces = "front" in p["title"] or "back" in p["title"]
            self.assertEqual(p["paper"], "cardstock-80lb" if faces else "cardstock-100lb", p["title"])
            for key in ("cut", "print", "preview"):
                self.assertTrue((self.folder / p[key]).exists())
        for ch, n in j["sheets"].items():
            self.assertEqual(n["total"], sum(1 for p in j["pages"] if p["group"] == ch))
            self.assertGreaterEqual(n["faces"], 1)
            self.assertGreaterEqual(n["structure"], 1)

    def test_word_pictures_and_warnings(self):
        from PIL import Image
        for name in ("word-preview.png", "word-assembled.png", "thin-features.png"):
            with Image.open(self.folder / name) as im:
                self.assertGreater(im.width, im.height)                   # one line
        self.assertEqual(self.job["word_preview"], "word-preview.png")
        self.assertEqual(self.job["warnings"], self.word.warnings())
        self.assertTrue(all(isinstance(w, str) and w[0] in "Hay" for w in self.job["warnings"]))
        self.assertGreater((self.folder / "instructions.pdf").stat().st_size, 1000)

    def test_every_sheet_passes_the_hard_checks(self):
        from stickers import layout
        for g in self.word.glyphs:
            for sh, kind in letters.layout_glyph(g.parts):
                self.assertEqual(letters.check_sheet(sh), [])
                self.assertEqual(layout.check_paths([pl.cuts()[0] for pl in sh.placed], seam=False), [])
                kinds = {pl.piece.kind for pl in sh.placed}
                self.assertTrue(kinds <= ({"front", "back"} if kind == "faces" else {"wall", "rib"}), kinds)

    def test_pnc_lists_the_pages(self):
        from pnc import library, papers
        (card,) = library.list_jobs(self.folder.parent)
        self.assertEqual({p["group"] for p in card["pages"]}, {"H", "a", "y"})
        self.assertIn("cardstock-100lb", papers.PAPERS)
        self.assertEqual({p["paper"] for p in card["pages"]}, {"cardstock-80lb", "cardstock-100lb"})


@NEEDS
class FontCliTests(unittest.TestCase):
    def test_font_trim_and_slug(self):
        with tempfile.TemporaryDirectory() as d:
            rc = crafts_main(["letters", "ay", "--font", str(FONT), "--out", d, "--date", "2026-12-28",
                              "--height", "6", "--thin", "trim", "--min-feature", "8", "--slug", "font-test",
                              "--name", "3D paper letters: test"])
            self.assertEqual(rc, 0)
            (f,) = list(Path(d).iterdir())
            self.assertEqual(f.name, "2026-12-28-font-test")
            j = json.loads((f / "job.json").read_text())
            self.assertEqual(j["thin"], "trim")
            self.assertEqual(j["name"], "3D paper letters: test")
            self.assertEqual({p["group"] for p in j["pages"]}, {"a", "y"})

    def test_bad_font_or_glyph_is_refused_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(crafts_main(["letters", "a", "--font", str(Path(d) / "none.ttf"), "--out", d]), 2)
            self.assertEqual(crafts_main(["letters", "a\u4e00", "--font", str(FONT), "--out", d]), 2)
            self.assertEqual(crafts_main(["letters", "a", "--font", str(FONT), "--slug", "Bad Slug", "--out", d]), 2)
            self.assertEqual(list(Path(d).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
