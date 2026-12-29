"""Assembly instructions per letter (crafts/assembly.py): the parts checklist lists every piece of the
job, every numbered point on the map is printed on exactly one wall strip and on the face, the names and
numbers on the piece backs are big enough, and an existing job's instructions can be rewritten in place
without touching its cut files.  Shrikhand (bundled) with the test word "Lucky".  Nothing touches the
cutter, USB or a printer."""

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
    from crafts import assembly as asm
    from crafts import instructions as ins
    from crafts import letters
    from crafts.__main__ import main as crafts_main

FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
NEEDS = unittest.skipUnless(HAVE_IMAGING and HAVE_FONTTOOLS, "needs Pillow, numpy, OpenCV and fontTools")


@NEEDS
class AssemblyFactsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.word = letters.Word("Lucky", font=FONT)

    def test_parts_checklist_lists_every_piece_of_the_job(self):
        for g in self.word.glyphs:
            sheets = letters.layout_glyph(g.parts)
            on_sheets = sorted(pl.piece.id for sh, _ in sheets for pl in sh.placed)
            idx = asm.sheet_index(g, sheets)
            rows = [r for L in g.parts for r in asm.checklist_rows(L, idx)]
            self.assertEqual(sorted(r[1] for r in rows), on_sheets, g.ch)
            self.assertEqual(len(rows), sum(len(L.pieces) for L in g.parts))
            self.assertTrue(all(r[3] != "?" for r in rows))                  # every piece has its sheet

    def test_every_map_number_is_on_one_wall_strip_and_on_the_face(self):
        for g in self.word.glyphs:
            for L in g.parts:
                on_map = asm.map_numbers(L)
                on_walls = [n for nums in asm.wall_anchors(L).values() for n in nums]
                self.assertEqual(sorted(on_walls), sorted(on_map), L.tag)
                self.assertEqual(len(set(on_walls)), len(on_walls))          # once each
                self.assertEqual(sorted(asm.face_anchor_numbers(L)), sorted(on_map))
                printed = [int(t) for p in L.wall for _, _, t, *_ in p.labels if str(t).isdigit()]
                self.assertEqual(sorted(printed), sorted(on_map))

    def test_names_and_numbers_on_the_backs_are_big_enough(self):
        for g in self.word.glyphs:
            for L in g.parts:
                for p in L.pieces:
                    labels = [lb for lb in p.labels]
                    names = [lb for lb in labels if p.id in str(lb[2]) or str(lb[2]).startswith(f"{L.tag}  ")]
                    self.assertTrue(names, p.id)                             # the piece name is on its back
                    self.assertGreaterEqual(max(lb[3] for lb in names) * 72, 12, p.id)
                    for x, y, t, size, *_ in labels:
                        if re.fullmatch(r"\d+|J\d+|R\d+", str(t)):
                            self.assertGreaterEqual(size * 72, 9, (p.id, t))

    def test_strips_cover_the_ring_in_order_and_ribs_end_on_strips(self):
        for g in self.word.glyphs:
            for L in g.parts:
                for p in L.wall:
                    nxt = asm.next_strip(L, p)
                    self.assertEqual(nxt.meta["joint_start"], p.meta["joint_end"])
                for rid, ends in asm.rib_ends(L).items():
                    self.assertEqual(len(ends), 2)
                    self.assertTrue(all(w is not None for w, _, _ in ends), rid)

    def test_piece_back_is_mirrored(self):
        L = self.word.glyphs[0].parts[0]
        im = asm.piece_back(L.front, 20, pad_in=0.0)
        w, h = L.front.size()
        self.assertAlmostEqual(im.width, w * 20, delta=2)
        # the front face's back shows the letter mirrored: ink on the left/right swapped against the cut
        import numpy as np
        from PIL import Image, ImageDraw
        a = np.asarray(im.convert("L")) > 250                                 # white = paper
        x0, y0, _, _ = L.front.bbox()
        ref = Image.new("L", im.size, 0)                                      # the cut, not mirrored
        rd = ImageDraw.Draw(ref)
        rd.polygon([((x - x0) * 20, (y - y0) * 20) for x, y in L.front.cuts[0]], fill=255)
        for c in L.front.cuts[1:]:
            rd.polygon([((x - x0) * 20, (y - y0) * 20) for x, y in c], fill=0)
        cut_mid = np.nonzero(np.asarray(ref) > 0)[1].mean() / 20
        img_mid = np.nonzero(a)[1].mean() / 20
        self.assertLess(abs((w - cut_mid) - img_mid), abs(cut_mid - img_mid) + 0.3)

    def test_pages_per_letter(self):
        g = self.word.glyphs[0]
        pages = asm.glyph_pages(g)
        self.assertTrue(4 <= len(pages) <= 5, len(pages))
        for p in pages:
            self.assertEqual(p.size, (ins.W, ins.H))                          # letter portrait


@NEEDS
class AssemblyProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder, _ = letters.build_project("Ly", out_dir=cls.tmp.name, date="2026-12-29", font=FONT)
        cls.job = json.loads((cls.folder / "job.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cuts(self):
        return {p: (self.folder / p).read_bytes() for p in sorted(x["cut"] for x in self.job["pages"])}

    def test_per_letter_pdfs(self):
        self.assertEqual(self.job["letter_instructions"], {"L": "instructions-l.pdf", "y": "instructions-y.pdf"})
        self.assertEqual(self.job["text"], "Ly")
        for f in self.job["letter_instructions"].values():
            self.assertTrue((self.folder / f).read_bytes().startswith(b"%PDF"))

    def test_rewrite_in_place_keeps_the_cut_files(self):
        before = self.cuts()
        (self.folder / "instructions-l.pdf").unlink()
        rc = crafts_main(["letters", "Ly", "--font", str(FONT), "--instructions-only", str(self.folder)])
        self.assertEqual(rc, 0)
        self.assertTrue((self.folder / "instructions-l.pdf").exists())
        self.assertEqual(self.cuts(), before)

    def test_rewrite_refuses_another_word(self):
        stamp = (self.folder / "instructions.pdf").stat().st_mtime_ns
        rc = crafts_main(["letters", "Lu", "--font", str(FONT), "--instructions-only", str(self.folder)])
        self.assertEqual(rc, 2)
        rc = crafts_main(["letters", "Ly", "--font", str(FONT), "--depth", "2",
                          "--instructions-only", str(self.folder)])
        self.assertEqual(rc, 2)
        self.assertEqual((self.folder / "instructions.pdf").stat().st_mtime_ns, stamp)


if __name__ == "__main__":
    unittest.main()
