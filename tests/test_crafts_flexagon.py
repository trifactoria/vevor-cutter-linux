"""Trihexaflexagon folding model and face mapping."""

import math
import unittest

from crafts_fixtures import HAVE_IMAGING

from crafts import flexmodel as fm

ALL_SIDES = {fm.side_name(i, f) for i in range(fm.NTRI) for f in (True, False)}
GLUED = {"t0B", "t9B"}                    # tab glued back to back onto t0


class FoldingModel(unittest.TestCase):
    def setUp(self):
        self.sts = fm.states(4)

    def test_three_valid_hexagons(self):
        for st in self.sts[:3]:
            fm.check_hexagon(st.T, st.folded)         # raises if the paper would tear
            self.assertEqual(len(st.folded), 3)

    def test_folded_hinges_move_round(self):
        self.assertEqual([sorted(s.folded) for s in self.sts[:3]], [[0, 3, 6], [1, 4, 7], [2, 5, 8]])

    def test_three_flexes_come_back(self):
        self.assertTrue(fm.same_state(self.sts[0], self.sts[3]))
        self.assertFalse(fm.same_state(self.sts[0], self.sts[1]))

    def test_glue_tab_stays_on_t0(self):
        for st in self.sts:
            self.assertEqual(set(fm.corners(st.T, fm.TAB)), set(fm.corners(st.T, 0)))
            self.assertLess(fm.det(st.T[0]) * fm.det(st.T[fm.TAB]), 0)   # back to back

    def test_each_state_shows_twelve_sides_and_hides_six(self):
        for st in self.sts[:3]:
            top = [s for _, s in st.top_face()]
            bot = [s for _, s in st.bottom_face()]
            hid = st.hidden_sides()
            self.assertEqual(len(set(top + bot + hid)), 18)
            self.assertEqual(set(top + bot + hid), ALL_SIDES - GLUED)

    def test_flex_from_top_hides_the_top_and_brings_the_back_up(self):
        for a, b in zip(self.sts, self.sts[1:]):
            top_a = {s for _, s in a.top_face()}
            bot_a = {s for _, s in a.bottom_face()}
            self.assertEqual(set(b.hidden_sides()), top_a)
            self.assertEqual({s for _, s in b.top_face()}, bot_a)

    def test_pictures_use_every_side_once(self):
        plan = fm.face_plan()
        sides = [side for face in plan for side, _, _ in face]
        self.assertEqual(len(sides), 18)
        self.assertEqual(set(sides), ALL_SIDES - GLUED)
        for face in plan:
            self.assertEqual(sorted(s for _, s, _ in face), list(range(6)))

    def test_top_face_tiles_the_hexagon(self):
        """The six top sides' triangles, mapped by their isometries, cover
        the six sectors of a unit hexagon round the origin."""
        for face in fm.face_plan():
            for side, sector, T in face:
                tri = int(side[1:-1])
                pts = [fm.apply(T, p) for p in fm.paper_triangle(tri)]
                self.assertTrue(any(math.dist(p, (0, 0)) < 1e-6 for p in pts))
                self.assertEqual(fm.sector_of([fm._key(p) for p in pts]), sector)
                front_up = fm.det(T) > 0
                self.assertEqual(side.endswith("F"), front_up)

    def test_pinch_needs_top_leaves(self):
        st = self.sts[0]
        # in the first state the pats have the leaf hinged clockwise on top (t1 over t0)
        self.assertEqual(st.stacks[0][0], 1)


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class PrintedStrip(unittest.TestCase):
    """End to end: render the strip, fold it in the model, and compare what
    the top shows with the picture that was meant for that state."""

    @classmethod
    def setUpClass(cls):
        from crafts import flexagon
        from crafts.images import ImageSet
        cls.fx = flexagon
        cls.dpi = 150
        cls.page, cls.sheet, cls.pics = flexagon.render(ImageSet.synthetic_set(), dpi=cls.dpi, number=False)

    def expected(self, strip, j, size):
        from PIL import Image
        from crafts.mat import M3, inv3, mm
        pic, k, c = self.pics[strip][j]
        kv = size / 2.2
        A = mm(self.fx.plane_to_pic(k, c), inv3(self.fx.plane_to_pic(kv, size / 2)))
        data = (A[0][0], A[0][1], A[0][2], A[1][0], A[1][1], A[1][2])
        return pic.transform((size, size), Image.AFFINE, data, resample=Image.BICUBIC)

    def diff(self, a, b, size):
        import numpy as np
        from PIL import Image, ImageDraw
        m = Image.new("L", (size, size), 0)
        c, kv = size / 2, size / 2.2 * 0.92
        ImageDraw.Draw(m).polygon([(c + kv * math.cos(math.radians(60 * i)), c - kv * math.sin(math.radians(60 * i)))
                                   for i in range(6)], fill=255)
        # leave out thin bands along the six radii (dotted fold guides)
        d = ImageDraw.Draw(m)
        for i in range(6):
            d.line([(c, c), (c + size * math.cos(math.radians(60 * i)), c - size * math.sin(math.radians(60 * i)))],
                   fill=0, width=7)
        mask = np.array(m) > 0
        A = np.asarray(a, dtype=float)[mask]
        B = np.asarray(b, dtype=float)[mask]
        return float(np.abs(A - B).mean())

    def test_each_state_shows_its_whole_picture(self):
        size = 240
        sts = fm.states(3)
        for strip in range(2):
            for k, st in enumerate(sts):
                view = self.fx.folded_view(self.page, strip, st, size=size, dpi=self.dpi)
                good = self.diff(view, self.expected(strip, k, size), size)
                wrong = min(self.diff(view, self.expected(strip, j, size), size) for j in range(3) if j != k)
                self.assertLess(good, 12, (strip, k, good))
                self.assertGreater(wrong, 3 * good, (strip, k, good, wrong))

    def test_back_is_a_kaleidoscope(self):
        """The underside of state 0 is picture 2 cut up: same colours, not the picture."""
        size = 240
        st = fm.states(1)[0]
        view = self.fx.folded_view(self.page, 0, st, size=size, dpi=self.dpi, bottom=True)
        self.assertGreater(self.diff(view, self.expected(0, 1, size), size), 15)

    def test_cut_and_folds(self):
        closed = [c for c in self.sheet.cuts if c[1]]
        self.assertEqual(len(closed), 2)                         # two strip outlines
        self.assertEqual(sum(1 for f in self.sheet.folds if f[1] == "mountain"), 2)
        self.assertEqual(sum(1 for f in self.sheet.folds if f[1] == "score"), 2 * 2 * 9)


if __name__ == "__main__":
    unittest.main()
