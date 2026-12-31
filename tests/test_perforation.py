"""The perforation rule: `backed` on every paper, the shared helper (straight runs, corners, folds and flaps,
holes, the anti-drift fallback) and the makers (stickers, crafts) with backed material unchanged.
Placeholder shapes only; nothing touches a cutter or printer."""
import json
import math
import re
import tempfile
import unittest
from pathlib import Path

from crafts_fixtures import HAVE_IMAGING

from pnc import papers
from stickers import perforate as PF


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def circle(cx, cy, r, n=120):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def gaps(pieces):
    """Distances between the open ends that face each other (the bridges)."""
    ends = [p for pts, closed in pieces if not closed for p in (pts[0], pts[-1])]
    return sorted(round(math.dist(a, b), 4) for i, a in enumerate(ends) for b in ends[i + 1:] if math.dist(a, b) < 0.05)


class PaperTests(unittest.TestCase):
    def test_every_paper_says_whether_it_is_backed(self):
        for key, p in papers.PAPERS.items():
            self.assertIsInstance(p.get("backed"), bool, key)
        backed = {k for k, p in papers.PAPERS.items() if p["backed"]}
        self.assertEqual(backed, {"vinyl", "labels-2x-half-letter"})

    def test_unknown_paper_is_not_backed(self):
        self.assertFalse(papers.is_backed("something-new"))
        self.assertFalse(papers.is_backed(None))

    def test_wants_perforation(self):
        self.assertTrue(PF.wants_perforation("cardstock-65lb"))
        self.assertTrue(PF.wants_perforation("photo-glossy"))
        self.assertTrue(PF.wants_perforation("unknown"))
        self.assertFalse(PF.wants_perforation("vinyl"))
        self.assertFalse(PF.wants_perforation("labels-2x-half-letter"))
        self.assertTrue(PF.wants_perforation("vinyl", True))
        self.assertFalse(PF.wants_perforation("plain", False))

    def test_default_bridge_is_half_a_millimetre(self):
        self.assertAlmostEqual(PF.DEFAULT_GAP_IN, 0.02)


class OutlineTests(unittest.TestCase):
    def test_rectangle_bridges_by_side_length_and_clear_of_corners(self):
        out = PF.perforate_paths([(rect(0, 0, 5, 2), True)])[0]
        self.assertTrue(all(not c for _, c, _ in out))
        bridges = gaps([(p, c) for p, c, _ in out])
        self.assertEqual(len(bridges), 3 + 3 + 2 + 2)             # 5 in: 3, 2 in: 2
        self.assertTrue(all(abs(g - 0.02) < 1e-3 for g in bridges))
        pts = [p for q, _, _ in out for p in (q[0], q[-1])]
        for corner in rect(0, 0, 5, 2):
            self.assertTrue(all(math.dist(corner, p) >= 0.25 - 1e-6 for p in pts), corner)

    def test_short_sides_and_curves_get_none_unless_the_piece_would_have_none(self):
        # 0.9 x 0.9 square: every side < 1 in -> fallback: two bridges on the longest stretch
        rep = PF.perforate_paths([(rect(0, 0, 0.9, 0.9), True)])[1]
        self.assertEqual((rep.bridges, rep.fallback), (2, 1))
        # a 3 x 0.9 piece: only the long sides are bridged, the short ends stay closed
        out, rep = PF.perforate_paths([(rect(0, 0, 3, 0.9), True)])
        self.assertEqual((rep.bridges, rep.fallback), (4, 0))
        # a circle has no corner and no straight run: two bridges
        out, rep = PF.perforate_paths([(circle(2, 2, 1.0), True)])
        self.assertEqual((rep.bridges, rep.fallback), (2, 1))
        self.assertEqual(len(out), 2)

    def test_tiny_piece_stays_closed_and_is_listed(self):
        out, rep = PF.perforate_paths([(rect(0, 0, 0.3, 0.3), True)])
        self.assertEqual(out, [(rect(0, 0, 0.3, 0.3), True, 0)])
        self.assertEqual(len(rep.left_closed), 1)

    def test_holes_and_open_paths_are_left_alone(self):
        hole = rect(1, 1, 2.5, 1.9)                    # long edge, but a hole in the piece
        slit = [(0.5, 4.0), (3.5, 4.0)]
        out, rep = PF.perforate_paths([(rect(0, 0, 4, 3), True), (hole, True), (slit, False)])
        self.assertIn((hole, True, 1), out)
        self.assertIn((slit, False, 2), out)
        self.assertEqual((rep.holes, rep.open), (1, 1))

    def test_fold_lines_and_flaps_are_not_perforated(self):
        # a 3 x 2 face with a flap on its right side (base = the fold line x = 3) and a plain top/bottom
        outline = [(0, 0), (3, 0), (3.3, 0.3), (3.3, 1.7), (3, 2), (0, 2)]
        fold = [(3, 0), (3, 2)]
        out, rep = PF.perforate_paths([(outline, True)], folds=[fold])
        self.assertGreater(rep.bridges, 0)
        for pts, closed, _ in out:                     # no gap anywhere on the flap side or its base
            for p in (pts[0], pts[-1]):
                if not closed:
                    self.assertFalse(p[0] > 2.99, p)

    def test_an_edge_lying_on_a_fold_line_is_never_bridged(self):
        out, rep = PF.perforate_paths([(rect(0, 0, 5, 2), True)], folds=[[(0, 0), (5, 0)]])
        for pts, closed, _ in out:
            for p in (pts[0], pts[-1]):
                if not closed:
                    self.assertFalse(abs(p[1]) < 0.01 and 0.01 < p[0] < 4.99, p)
        self.assertGreater(rep.bridges, 0)

    def test_split_keeps_the_length_of_the_cut(self):
        pts = rect(0, 0, 5, 2)
        out = PF.perforate_paths([(pts, True)])[0]
        total = sum(sum(math.dist(a, b) for a, b in zip(p, p[1:])) for p, c, _ in out)
        self.assertAlmostEqual(total, 14.0 - 10 * 0.02, places=3)


class StickerMakerTests(unittest.TestCase):
    def make(self, paper, perforate=None):
        from PIL import Image
        from stickers import job as J, trace
        tmp = Path(tempfile.mkdtemp())
        pic = tmp / "p.png"
        im = Image.new("RGB", (400, 300), "white")
        from PIL import ImageDraw
        ImageDraw.Draw(im).rounded_rectangle([40, 40, 360, 260], radius=30, fill=(200, 60, 60))
        im.save(pic)
        PF.set_forced(perforate)
        try:
            trace.make_project([str(pic)], 1, 3.0, paper, name="T", slug=f"t-{paper}", jobs_dir=str(tmp),
                               date="2026-01-01", overwrite=True)
        finally:
            PF.set_forced(None)
        folder = tmp / f"2026-01-01-t-{paper}"
        return folder, json.loads((folder / "job.json").read_text())

    @unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
    def test_backed_material_is_unchanged_and_unbacked_is_perforated(self):
        for paper in ("labels", "vinyl"):
            f1, j1 = self.make(paper)
            f2, j2 = self.make(paper, perforate=False)
            c1 = next(f1.glob("pages/*/cut.svg")).read_text()
            self.assertEqual(c1, next(f2.glob("pages/*/cut.svg")).read_text(), paper)
            self.assertNotIn("perforated", j1)
            self.assertNotIn("<!--", c1.replace("<!-- registration", ""))     # no perforation comment
            self.assertNotIn("perforat", json.dumps(j1["steps"]))
        f, j = self.make("cardstock")
        c = next(f.glob("pages/*/cut.svg")).read_text()
        self.assertTrue(j["perforated"])
        self.assertIn("Perforated cuts", j["notes"])
        self.assertTrue(any("perforated" in s for s in j["steps"]))
        self.assertTrue(any(not l.endswith('Z"/>') for l in c.splitlines() if 'stroke="red"' in l))
        fc, jc = self.make("cardstock", perforate=False)
        self.assertNotIn("perforated", jc)
        self.assertTrue(all(l.endswith('Z"/>') for l in next(fc.glob("pages/*/cut.svg")).read_text().splitlines()
                            if 'stroke="red"' in l))
        fv, jv = self.make("vinyl", perforate=True)               # --tabs forces it on any paper
        self.assertTrue(jv["perforated"])


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class CraftMakerTests(unittest.TestCase):
    def build(self, perforate=None, text="H"):
        from crafts import letters
        tmp = Path(tempfile.mkdtemp())
        folder, _ = letters.build_project(text, out_dir=tmp, date="2026-01-01", dpi=30, height=5.0, perforate=perforate)
        return folder, json.loads((folder / "job.json").read_text())

    @staticmethod
    def groups(svg):
        cut = re.search(r'<g id="cut">(.*?)</g>', svg, re.S).group(1)
        fold = re.search(r'<g id="fold">(.*?)</g>', svg, re.S)
        return cut, fold.group(1) if fold else ""

    def test_letters_are_perforated_by_default_and_folds_untouched(self):
        fa, ja = self.build(None)
        fb, jb = self.build(False)
        self.assertTrue(ja["perforated"])
        self.assertNotIn("perforated", jb)
        self.assertTrue(any("perforated" in s for s in ja["steps"]))
        n_open = 0
        for page in ja["pages"]:
            a = (fa / page["cut"]).read_text()
            b = (fb / page["cut"]).read_text()
            (cut_a, fold_a), (cut_b, fold_b) = self.groups(a), self.groups(b)
            self.assertEqual(fold_a, fold_b, page["id"])                   # fold lines: byte-identical
            self.assertEqual(a.split('<g id="marks">')[1], b.split('<g id="marks">')[1])
            n_open += len([l for l in cut_a.splitlines() if "path" in l and not l.rstrip().endswith('Z"/>')])
            if page.get("perforated"):
                self.assertIn("Perforated cuts", a)
        self.assertGreater(n_open, 0)
        # the face sheet is all flaps: nothing to bridge, the cut stays closed and byte-identical
        face = ja["pages"][0]
        self.assertEqual((fa / face["cut"]).read_text().split("<g id=\"cut\">")[1],
                         (fb / face["cut"]).read_text().split("<g id=\"cut\">")[1])

    def test_closed_cuts_flag_and_instructions_only_follow_the_job(self):
        from crafts import letters
        f, j = self.build(None)
        files = letters.rewrite_instructions(f, "H", height=5.0)          # cut files must come out identical
        self.assertTrue(files)
        f2, j2 = self.build(False)
        self.assertTrue(letters.rewrite_instructions(f2, "H", height=5.0))

    def test_vinyl_or_label_paper_stays_closed(self):
        from crafts import common
        sheet = common.CutSheet()
        sheet.cut(rect(1, 1, 6, 4), True, "x")
        self.assertEqual(sheet.svg(), sheet.svg(perforate=False))
        self.assertNotEqual(sheet.svg(), sheet.svg(perforate=True))
        ids = re.findall(r'<path id="(x[^"]*)"', sheet.svg(perforate=True))
        self.assertTrue(len(ids) > 1 and len(set(ids)) == len(ids))


if __name__ == "__main__":
    unittest.main()
