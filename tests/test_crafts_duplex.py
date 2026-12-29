"""Duplex prints for the crafts: a clean printed front (pattern and registration marks only) and a back
page with every guide, placed where it lands behind its piece after the printer turns the sheet over.

- the flip transform (long edge: x -> W - x; short edge: y -> H - y; its own inverse) and its partners
  (text angle, fold sense, the CUPS sides value);
- on a real letter sheet: a point on a fold line of the back page maps back to the same piece's fold on
  the front page, numbers of the mirrored back face too; front mountains are drawn as valleys (solid)
  on the back; the front has no green, no text, no hatching;
- the project: print-duplex.pdf (2 pages) beside print.pdf (front only), job.json duplex keys, cut files
  byte-identical to --guides front; dodeca/card's write_job(duplex=).

Drawn stand-in pictures only; nothing touches the cutter, USB or a printer."""

import contextlib
import io
import json
import re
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
    import numpy as np
    from PIL import Image

    from crafts import duplex as dx
    from crafts import letterparts as lp
    from crafts import letters
    from crafts import pattern as pat
    from crafts.__main__ import main as crafts_main
    from crafts.common import DPI, MARKS_IN, PAGE_IN, CutSheet, new_page, write_job

FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
NEEDS_IMG = unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
NEEDS = unittest.skipUnless(HAVE_IMAGING and HAVE_FONTTOOLS, "needs Pillow, numpy, OpenCV and fontTools")
RED = (200, 0, 0)


def pdf_pages(path):
    return int(re.search(rb"/Count (\d+)", Path(path).read_bytes()).group(1))


def is_green(a):
    return (a[..., 1] > 120) & (a[..., 0] < 60) & (a[..., 2] < 60)


@NEEDS_IMG
class FlipTest(unittest.TestCase):
    def test_long_and_short_edge(self):
        self.assertEqual(dx.flip((1.0, 2.0), "long"), (7.5, 2.0))
        self.assertEqual(dx.flip((1.0, 2.0), "short"), (1.0, 9.0))
        self.assertEqual(dx.DEFAULT_EDGE, "long")

    def test_flip_is_its_own_inverse(self):
        for edge in dx.EDGES:
            for p in ((0.6, 0.45), (7.87, 9.98), (4.25, 5.5), (0.0, 11.0)):
                q = dx.flip(dx.flip(p, edge), edge)
                self.assertAlmostEqual(q[0], p[0])
                self.assertAlmostEqual(q[1], p[1])

    def test_marks_swap_corners(self):
        m1, m2, m3, m4 = MARKS_IN
        # long edge: mark 1 (top-left) is behind the top-right corner of the back page, on mark 2's spot
        self.assertAlmostEqual(dx.flip(m1, "long")[0], PAGE_IN[0] - m1[0])
        self.assertLess(abs(dx.flip(m1, "long")[0] - m2[0]), 0.05)
        self.assertAlmostEqual(dx.flip(m1, "short")[1], PAGE_IN[1] - m1[1])

    def test_partners(self):
        self.assertEqual(dx.flip_angle(-90), 90)
        self.assertEqual(dx.other_side("mountain"), "valley")
        self.assertEqual(dx.other_side("valley"), "mountain")
        self.assertEqual(dx.other_side("score"), "score")
        self.assertEqual(dx.lp_sides("long"), "two-sided-long-edge")
        self.assertEqual(dx.lp_sides("short"), "two-sided-short-edge")
        with self.assertRaises(ValueError):
            dx.flip((0, 0), "diagonal")

    def test_back_page_puts_a_fold_behind_itself(self):
        # a synthetic sheet: one horizontal mountain fold from (1, 3) to (3, 3) in front inches
        g = dx.Guides()
        g.folds.append(([(1.0, 3.0), (3.0, 3.0)], "mountain"))
        g.outlines.append([(1.0, 2.0), (3.0, 2.0), (3.0, 4.0), (1.0, 4.0)])
        for edge in dx.EDGES:
            back = np.asarray(g.back_page(edge, dpi=100)).astype(int)
            green = is_green(back)
            a, b = dx.flip((1.2, 3.0), edge), dx.flip((2.8, 3.0), edge)
            ys = int(round(a[1] * 100))
            xs = sorted((int(round(a[0] * 100)), int(round(b[0] * 100))))
            band = green[ys - 2:ys + 3, xs[0]:xs[1]].any(axis=0)
            self.assertGreater(band.mean(), 0.97, f"{edge}: the front mountain is a solid (valley) line on the back")
            # nothing green where the fold is on the front page (unless the flip leaves it there)
            if edge == "long":
                self.assertFalse(green[298:303, 120:280].any())


@NEEDS
class LetterSheetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.word = letters.Word("Hay", font=str(FONT), height=5.0)
        cls.by = {g.ch: g for g in cls.word.glyphs}
        cls.red = pat.Pattern(Image.new("RGB", (32, 32), RED), 3.0)
        cls.pages = {ch: letters.glyph_pages(cls.by[ch], cls.word.depth, pattern=cls.red) for ch in "Ha"}

    def sheet(self, ch, kind):
        return next(t for t in self.pages[ch] if t[6] == kind)

    def test_default_with_a_pattern_is_guides_on_the_back(self):
        for t in self.pages["H"]:
            self.assertIsNotNone(t[7])
            self.assertEqual(t[7].size, t[3].size)
        plain = letters.glyph_pages(self.by["a"], self.word.depth)
        self.assertTrue(all(t[7] is None for t in plain), "no pattern: the guides stay on the front")

    def test_front_has_only_the_pattern_and_the_marks(self):
        for ch in "Ha":
            for t in self.pages[ch]:
                a = np.asarray(t[3]).astype(int)
                self.assertEqual(int(is_green(a).sum()), 0, f"{t[0]}: a fold line on the front")
                red = (np.abs(a[..., 0] - 200) < 60) & (a[..., 1] < 70) & (a[..., 2] < 70)
                white = (a > 245).all(axis=2)
                other = ~red & ~white
                near_marks = np.zeros(other.shape, bool)
                for mx, my in MARKS_IN:
                    cx, cy, r = int(mx * DPI), int(my * DPI), int(0.3 * DPI)
                    near_marks[cy - r:cy + r, cx - r:cx + r] = True
                # anti-aliased pattern edges are a thin pink/grey rim; text or hatching would be thousands
                stray = other & ~near_marks
                self.assertLess(int(stray.sum()), 0.02 * int(red.sum()), f"{t[0]}: something besides the pattern")
                # the crosshairs are there
                for mx, my in MARKS_IN:
                    self.assertTrue((a[int(my * DPI), int(mx * DPI) - 20:int(mx * DPI) + 20] < 60).all(axis=1).any())

    def test_a_fold_point_on_the_back_maps_to_the_same_piece_on_the_front(self):
        _, _, _, front, cs, sh, kind, back = self.sheet("H", "structure")
        fa, ba = np.asarray(front).astype(int), np.asarray(back).astype(int)
        checked = 0
        for pl in (p for p in sh.placed if p.piece.kind == "wall"):
            for pts, fkind in pl.piece.folds:
                for f in (0.3, 0.5, 0.7):
                    lx = pts[0][0] + (pts[1][0] - pts[0][0]) * f
                    ly = pts[0][1] + (pts[1][1] - pts[0][1]) * f
                    q = pl.xf((lx, ly))                     # front page inches, on the fold
                    b = dx.flip(q, "long")                  # where the back page draws it
                    bx, by = int(b[0] * DPI), int(b[1] * DPI)
                    self.assertTrue(is_green(ba[by - 4:by + 5, bx - 4:bx + 5]).any(), (pl.piece.id, f))
                    # and back again: that back point is the same spot of the same piece on the front
                    r = dx.flip(b, "long")
                    self.assertAlmostEqual(r[0], q[0])
                    self.assertAlmostEqual(r[1], q[1])
                    outline = pl.cuts()[0]
                    self.assertTrue(lp.point_in_poly(r, outline) or
                                    min(lp.seg_dist(r, outline[i], outline[(i + 1) % len(outline)])[0]
                                        for i in range(len(outline))) < 0.02, (pl.piece.id, f))
                    fx_, fy_ = int(r[0] * DPI), int(r[1] * DPI)
                    win = fa[fy_ - 12:fy_ + 13, fx_ - 12:fx_ + 13]
                    self.assertTrue(((np.abs(win[..., 0] - 200) < 3) & (win[..., 1] < 3)).any(),
                                    "the pattern of that piece is on the front there")
                    checked += 1
        self.assertGreater(checked, 12)
        # the cut paths are the front's: cut.svg is unchanged by the duplex split
        plain = letters.glyph_pages(self.by["H"], self.word.depth, pattern=self.red, guides="front")
        for p, q in zip(plain, self.pages["H"]):
            self.assertEqual(p[4].svg(folds=True), q[4].svg(folds=True))

    def test_mountain_on_the_front_is_a_valley_on_the_back(self):
        _, _, _, _, _, sh, _, back = self.sheet("H", "structure")
        ba = np.asarray(back).astype(int)
        pl = next(p for p in sh.placed if p.piece.kind == "wall")
        pts, kind = pl.piece.folds[0]
        self.assertEqual(kind, "mountain")
        a, b = (dx.flip(pl.xf(p), "long") for p in pts)
        n = 200
        hits = 0
        for k in range(20, n - 20):
            x = (a[0] + (b[0] - a[0]) * k / n) * DPI
            y = (a[1] + (b[1] - a[1]) * k / n) * DPI
            hits += bool(is_green(ba[int(y) - 3:int(y) + 4, int(x) - 3:int(x) + 4]).any())
        self.assertGreater(hits / (n - 40), 0.95, "solid on the back (seen from the back it is a valley)")

    def test_numbers_of_the_mirrored_back_face_sit_behind_their_points(self):
        _, _, _, front, _, sh, _, back = self.sheet("a", "faces")
        ba = np.asarray(back).astype(int)
        pl = next(p for p in sh.placed if p.piece.kind == "back")
        nums = [lab for lab in pl.piece.labels if lab[2].isdigit()]
        self.assertGreater(len(nums), 2)
        for x, y, text, size, ang, col in nums:
            q = pl.xf((x, y))
            bx, by = (int(v * DPI) for v in dx.flip(q, "long"))
            win = ba[by - 20:by + 21, bx - 20:bx + 21]
            self.assertTrue((win < 110).all(axis=2).any(), f"number {text} behind its point")
            # the front page has no text there (pattern only)
            fa = np.asarray(front).astype(int)[int(q[1] * DPI) - 6:int(q[1] * DPI) + 7, int(q[0] * DPI) - 6:int(q[0] * DPI) + 7]
            self.assertFalse((fa < 110).all(axis=2).any(), f"number {text} printed on the front")

    def test_overlay_puts_the_back_over_the_front(self):
        _, _, _, front, _, sh, _, back = self.sheet("H", "structure")
        ov = np.asarray(dx.overlay(front, back)).astype(int)
        pl = next(p for p in sh.placed if p.piece.kind == "wall")
        pts, _ = pl.piece.folds[0]
        q = pl.xf(((pts[0][0] + pts[1][0]) / 2, pts[0][1]))
        x, y = int(q[0] * DPI), int(q[1] * DPI)
        win = ov[y - 4:y + 5, x - 4:x + 5]
        # green line (multiplied over red pattern or white tab) lands on the front fold position
        self.assertTrue(((win[..., 0] < 120) & (win[..., 2] < 60)).any())


@NEEDS
class ProjectTest(unittest.TestCase):
    def test_duplex_files_and_byte_identical_cuts(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            pic = t / "pic.png"
            pat.demo_pattern(256).save(pic)
            common = ["letters", "Ha", "--font", str(FONT), "--height", "4", "--out", str(t), "--date", "2026-01-01",
                      "--pattern", str(pic)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(crafts_main(common + ["--slug", "back"]), 0)
                self.assertEqual(crafts_main(common + ["--slug", "front", "--guides", "front"]), 0)
                self.assertEqual(crafts_main(common + ["--slug", "short", "--duplex", "short"]), 0)
            a, b, s = t / "2026-01-01-back", t / "2026-01-01-front", t / "2026-01-01-short"
            ja, jb, js = (json.loads((x / "job.json").read_text()) for x in (a, b, s))
            self.assertEqual((ja["duplex"], ja["guides"]), ("long", "back"))
            self.assertEqual(js["duplex"], "short")
            self.assertNotIn("duplex", jb)
            for pg in ja["pages"]:
                self.assertEqual(pg["print_duplex"], f"pages/{pg['id']}/print-duplex.pdf")
                self.assertEqual(pdf_pages(a / pg["print_duplex"]), 2)
                self.assertEqual(pdf_pages(a / pg["print"]), 1)
                self.assertIn("both sides", pg["steps"][0])
            for pg in jb["pages"]:
                self.assertNotIn("print_duplex", pg)
                self.assertFalse((b / "pages" / pg["id"] / "print-duplex.pdf").exists())
            cuts = sorted(p.relative_to(a) for p in a.rglob("cut.svg"))
            self.assertGreaterEqual(len(cuts), 4)
            for rel in cuts:
                self.assertEqual((a / rel).read_bytes(), (b / rel).read_bytes(), str(rel))
                self.assertEqual((a / rel).read_bytes(), (s / rel).read_bytes(), str(rel))
            # pnc reads it: the page prints its duplex PDF on the long edge
            from pnc import library
            ref = library.resolve(a, ja["pages"][0]["id"])
            self.assertTrue(ref.pdf_duplex.endswith("print-duplex.pdf"))
            self.assertEqual(ref.duplex, "long")
            (run,) = library.print_runs(a, [ja["pages"][0]["id"]])
            self.assertEqual(run["sides"], "two-sided-long-edge")

    def test_write_job_duplex_option(self):
        with tempfile.TemporaryDirectory() as t:
            cs = CutSheet()
            cs.cut([(2, 2), (4, 2), (4, 4), (2, 4)], True, "sq")
            cs.fold([(2, 3), (4, 3)], "mountain", "f1")
            page = new_page(dpi=60)
            kw = dict(kind="craft", labels="none", stickers=[], notes="", instructions=None, date="2026-01-01",
                      out_dir=t, dpi=60, paper="cardstock-65lb")
            d = write_job("plainjob", "Plain", page, cs, **kw)
            self.assertFalse((d / "print-duplex.pdf").exists())
            self.assertNotIn("duplex", json.loads((d / "job.json").read_text()))
            d = write_job("duplexjob", "Duplex", page, cs, duplex="long", **kw)
            self.assertEqual(pdf_pages(d / "print-duplex.pdf"), 2)
            job = json.loads((d / "job.json").read_text())
            self.assertEqual((job["print_duplex"], job["duplex"]), ("print-duplex.pdf", "long"))


if __name__ == "__main__":
    unittest.main()
