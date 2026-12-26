import math
import unittest

import pnc_fixtures  # noqa: F401  (sys.path)
from pnc import affine

MARKS = [(6.35, 6.35), (209.55, 6.35), (6.35, 273.05)]
SWAP = dict(page_right=(0, 1), page_down=(1, 0))   # SK720T: page x -> machine Y, page y -> machine X


def through(t, pts):
    return [t.apply(*p) for p in pts]


class SolveTest(unittest.TestCase):
    def assertAffineEqual(self, a, b, places=6):
        for k in "abcdef"[:4]:
            self.assertAlmostEqual(getattr(a, k), getattr(b, k), places=places)
        self.assertAlmostEqual(a.tx, b.tx, places=places - 3)
        self.assertAlmostEqual(a.ty, b.ty, places=places - 3)

    def test_round_trip(self):
        t = affine.from_params(2.0, 15, 30, 1.01, 0.99)
        s = affine.solve(MARKS, through(t, MARKS))
        self.assertAffineEqual(s, t)
        p = (100.0, 150.0)
        self.assertAlmostEqual(s.inverse().apply(*s.apply(*p))[0], p[0], places=9)
        self.assertAlmostEqual(s.inverse().apply(*s.apply(*p))[1], p[1], places=9)

    def test_rotation_and_scale(self):
        t = affine.from_params(5.0, 0, 0, 1.0, 1.0)
        m = affine.metrics(affine.solve(MARKS, through(t, MARKS)), page_right=(1, 0), page_down=(0, 1))
        self.assertAlmostEqual(m["rotation_deg"], 5.0, places=6)
        self.assertAlmostEqual(m["scale_x"], 1.0, places=9)
        self.assertAlmostEqual(m["skew_deg"], 0.0, places=6)

    def test_skew(self):
        sk = affine.Affine(40, 40 * math.tan(math.radians(1.0)), 0, 40, 0, 0)
        m = affine.metrics(affine.solve(MARKS, through(sk, MARKS)))
        self.assertAlmostEqual(m["skew_deg"], 1.0, places=4)
        self.assertTrue(any("skew" in w for w in m["warnings"]))
        self.assertFalse(m["refusals"])

    def test_swapped_axes_is_a_mirror_and_accepted(self):
        t = affine.from_params(1.5, 20, 15, 1.005, 1.005, **SWAP)
        s = affine.solve(MARKS, through(t, MARKS))
        self.assertLess(s.det, 0)
        # page +x goes along machine +Y
        dx = s.apply(100, 0)[1] - s.apply(0, 0)[1]
        self.assertGreater(dx, 3900)
        m = affine.metrics(s, 40, orientation_confirmed=True, **SWAP)
        self.assertTrue(m["mirrored"])
        self.assertEqual(m["expected_det_sign"], -1)
        self.assertAlmostEqual(m["rotation_deg"], 1.5, places=6)
        self.assertEqual(m["refusals"], [])

    def test_wrong_mark_order_refused(self):
        t = affine.from_params(0, 20, 15, **SWAP)
        picked = through(t, MARKS)
        picked[1], picked[2] = picked[2], picked[1]   # marks 2 and 3 picked swapped
        s = affine.solve(MARKS, picked)
        m = affine.metrics(s, 40, orientation_confirmed=True, **SWAP)
        self.assertTrue(m["refusals"])

    def test_mirror_only_warns_until_confirmed(self):
        t = affine.from_params(0, 20, 15)                   # not swapped
        s = affine.solve(MARKS, through(t, MARKS))
        m = affine.metrics(s, 40, orientation_confirmed=False, **SWAP)
        self.assertFalse(m["refusals"])
        self.assertTrue(any("mirrored" in w for w in m["warnings"]))
        m = affine.metrics(s, 40, orientation_confirmed=True, **SWAP)
        self.assertTrue(any("mirrored" in r for r in m["refusals"]))

    def test_scale_limits(self):
        t = affine.from_params(0, 0, 0, 1.02, 1.0)
        m = affine.metrics(affine.solve(MARKS, through(t, MARKS)))
        self.assertTrue(m["warnings"]) ; self.assertFalse(m["refusals"])
        t = affine.from_params(0, 0, 0, 1.05, 1.0)
        m = affine.metrics(affine.solve(MARKS, through(t, MARKS)))
        self.assertTrue(m["refusals"])

    def test_collinear(self):
        with self.assertRaises(affine.CollinearMarksError):
            affine.solve([(0, 0), (10, 10), (20, 20)], [(0, 0), (1, 1), (2, 2)])
        with self.assertRaises(affine.CollinearMarksError):
            affine.solve([(0, 0), (0, 0), (5, 1)], [(0, 0), (0, 0), (5, 1)])

    def test_compose_and_dict(self):
        t = affine.from_params(3, 1, 2)
        self.assertEqual(affine.Affine.from_dict(t.to_dict()), t)
        i = t.compose(t.inverse())
        self.assertAlmostEqual(i.a, 1); self.assertAlmostEqual(i.b, 0); self.assertAlmostEqual(i.tx, 0)


if __name__ == "__main__":
    unittest.main()
