"""Step pop-up geometry: every piece stays inside the closed card, figures
stand clear of the wall, the base and each other."""

import math
import unittest

from crafts_fixtures import HAVE_IMAGING

from crafts import popup
from crafts.popup import Step


def step(name="s", x0=1.0, x1=3.0, rise=0.7, depth=2.3, fig_h=2.0, fx=(1.3, 2.7), base=(1.6, 2.4)):
    return Step(name, x0, x1, rise, depth, fx[0], fx[1], fig_h, base[0], base[1])


class StepGeometry(unittest.TestCase):
    def test_fold_positions(self):
        s = step(rise=0.7, depth=2.3)
        self.assertAlmostEqual(s.y_top, 4.8)
        self.assertAlmostEqual(s.y_mid, 7.1)
        self.assertAlmostEqual(s.y_bot, 7.8)
        self.assertAlmostEqual(s.closed_reach(), 0.7 + 2.3 + 2.0)

    def test_open_at_90_is_a_box_with_a_standing_figure(self):
        s = step(rise=0.7, depth=2.3, fig_h=2.0)
        sec = popup.section(s, 90)
        for u, z in sec["tread"]:
            self.assertAlmostEqual(z, 0.7)                 # tread level at the box height
        for u, z in sec["riser"] + sec["figure"]:
            self.assertAlmostEqual(u, 2.3)                 # riser and figure in one vertical plane
        self.assertAlmostEqual(sec["figure"][-1][1], 0.7 + 2.0)

    def test_closed_card_lies_flat_inside_the_half(self):
        s = step()
        sec = popup.section(s, 0)
        for key in ("tread", "riser", "figure"):
            for u, z in sec[key]:
                self.assertAlmostEqual(z, 0.0, places=9)
                self.assertLessEqual(u, popup.HALF - popup.MARGIN + 1e-9)

    def test_good_step_passes(self):
        self.assertEqual(popup.check([step()]), [])

    def test_too_deep_sticks_out_when_closed(self):
        s = step(rise=1.5, depth=2.3, fig_h=2.0)          # reach 5.8 > 5.2
        probs = popup.check([s])
        self.assertTrue(any("when closed" in p for p in probs), probs)
        self.assertTrue(any("sticks out" in p for p in popup.check_motion(s)))

    def test_figure_taller_than_tread_is_refused(self):
        probs = popup.check([step(rise=0.5, depth=1.5, fig_h=1.5)])
        self.assertTrue(any("does not fit on a" in p for p in probs), probs)

    def test_overlapping_steps_are_refused(self):
        a = step("a", 1.0, 3.0)
        b = step("b", 2.9, 4.9, fx=(3.2, 4.6), base=(3.5, 4.3))
        probs = popup.check([a, b])
        self.assertTrue(any("overlap" in p for p in probs), probs)

    def test_figure_too_close_to_slit(self):
        probs = popup.check([step(fx=(1.05, 2.7), base=(1.6, 2.4))])
        self.assertTrue(any("closer than" in p for p in probs), probs)

    def test_folds(self):
        a = step("a", 1.0, 3.0)
        b = step("b", 3.5, 5.5, fx=(3.8, 5.2), base=(4.1, 4.9))
        f = popup.folds([a, b])
        kinds = {ident: kind for ident, kind, _ in f}
        self.assertEqual(kinds["a-back"], "valley")
        self.assertEqual(kinds["a-front-l"], "mountain")
        self.assertEqual(kinds["a-front-r"], "mountain")
        self.assertEqual(kinds["a-bottom"], "valley")
        # the card fold runs between the steps, never inside a strip
        for ident, kind, pts in f:
            if ident.startswith("card-fold"):
                (x0, y0), (x1, y1) = pts
                self.assertEqual((y0, y1), (5.5, 5.5))
                for s in (a, b):
                    self.assertTrue(x1 <= s.x0 + 1e-9 or x0 >= s.x1 - 1e-9)
        # front fold leaves the figure base uncreased
        (l0, _), (l1, _) = dict((i, p) for i, _, p in f)["a-front-l"]
        self.assertEqual((l0, l1), (1.0, 1.6))

    def test_motion_samples_every_angle(self):
        # a figure drawn leaning back (negative rise) would leave the wedge
        s = step(rise=-0.5)
        self.assertTrue(any("between the halves" in p for p in popup.check_motion(s)))


@unittest.skipUnless(HAVE_IMAGING, "needs Pillow, numpy and OpenCV")
class CardLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from crafts import card
        from crafts.images import ImageSet
        cls.card = card
        cls.lay = card.layout(ImageSet.synthetic_set(), dpi=150)

    def test_layout_passes_all_rules(self):
        self.assertEqual(popup.check(self.lay.steps), [])
        self.assertEqual(len(self.lay.steps), 3)

    def test_every_step_fits_the_closed_card(self):
        for s in self.lay.steps:
            self.assertLessEqual(s.closed_reach(), popup.HALF - popup.MARGIN + 1e-9, s.name)
            self.assertLessEqual(s.fig_h, s.depth - popup.BACK_CLEAR + 1e-9, s.name)

    def test_steps_do_not_share_x(self):
        xs = sorted((s.x0, s.x1) for s in self.lay.steps)
        for (a0, a1), (b0, b1) in zip(xs, xs[1:]):
            self.assertGreaterEqual(b0 - a1, popup.MIN_GAP - 1e-9)

    def test_figure_outline_is_open_along_its_base(self):
        for s in self.lay.steps:
            fig, (fx, fy) = self.lay.figures[s.name]
            pts = [(fx + x / 150, fy + y / 150) for x, y in fig.path]
            (x0, y0), (x1, y1) = pts[0], pts[-1]
            self.assertAlmostEqual(y0, s.y_mid, places=6)
            self.assertAlmostEqual(y1, s.y_mid, places=6)
            self.assertAlmostEqual(min(x0, x1), s.base_x0, places=6)
            self.assertAlmostEqual(max(x0, x1), s.base_x1, places=6)
            for x, y in pts[1:-1]:
                self.assertLess(y, s.y_mid)                       # above the base line
                self.assertGreaterEqual(y, s.y_top + popup.BACK_CLEAR - 0.02)
                self.assertTrue(s.x0 < x < s.x1)
            self.assertGreater(math.dist(pts[0], pts[-1]), 0.3)  # a real hinge, not a point


if __name__ == "__main__":
    unittest.main()
