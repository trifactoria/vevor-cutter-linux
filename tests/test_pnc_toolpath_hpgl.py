import math
import unittest

import pnc_fixtures  # noqa: F401
from pnc import affine, hpgl, toolpath
from pnc.svgjob import CutPath

SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]


class OvercutTest(unittest.TestCase):
    def test_square_overcut(self):
        out = toolpath.add_overcut(SQUARE, True, 0.5)
        self.assertEqual(out[:5], SQUARE)
        self.assertEqual(len(out), 6)
        self.assertAlmostEqual(out[-1][0], 0.5)
        self.assertAlmostEqual(out[-1][1], 0.0)

    def test_overcut_past_a_corner(self):
        out = toolpath.add_overcut(SQUARE, True, 12)
        self.assertEqual(out[5], (10, 0))
        self.assertAlmostEqual(out[6][1], 2.0)

    def test_open_paths_untouched(self):
        self.assertEqual(toolpath.add_overcut(SQUARE[:3], False, 1), SQUARE[:3])


class BladeOffsetTest(unittest.TestCase):
    def test_square(self):
        r = 0.5
        holder = toolpath.BladeOffset(r).path(SQUARE)
        # The start uses the unknown-swivel default (+y), then each line end is offset along travel.
        self.assertEqual(holder[0], (0, 0.5))
        self.assertIn((10.5, 0.0), holder)
        # Corner arcs: points at distance r from the corner (10, 0) between the two directions.
        arc = [p for p in holder if abs(math.dist(p, (10, 0)) - r) < 1e-9 and p[0] > 10 and p[1] > 0]
        self.assertGreater(len(arc), 3)
        # Last holder point: tip at (0,0) moving -y -> holder at (0, -0.5).
        self.assertAlmostEqual(holder[-1][0], 0.0)
        self.assertAlmostEqual(holder[-1][1], -0.5)

    def test_straight_continuation_has_no_arc(self):
        holder = toolpath.BladeOffset(0.5).path([(0, 0), (5, 0), (10, 0.1)])
        self.assertEqual(len(holder), 3)   # 1.1 deg < 5 deg cutoff

    def test_build_pen_test_is_exact(self):
        ordered, polys = toolpath.build([CutPath(SQUARE, True)], blade_offset_mm=0, overcut_mm=0)
        self.assertEqual(polys[0], SQUARE)

    def test_build_overcut_then_offset(self):
        _, polys = toolpath.build([CutPath(SQUARE, True)], blade_offset_mm=0.24, overcut_mm=1.0)
        # The extended last segment ends at tip (1, 0) moving +x: holder (1.24, 0).
        self.assertAlmostEqual(polys[0][-1][0], 1.24)
        self.assertAlmostEqual(polys[0][-1][1], 0.0)


class OrderTest(unittest.TestCase):
    def test_inner_before_outer(self):
        outer = CutPath([(0, 0), (50, 0), (50, 50), (0, 50), (0, 0)], True, 0)
        inner = CutPath([(20, 20), (30, 20), (30, 30), (20, 20)], True, 1)
        other = CutPath([(60, 0), (70, 0), (70, 10), (60, 0)], True, 2)
        order = toolpath.order_paths([outer, other, inner], start=(0, 0))
        self.assertLess(order.index(inner), order.index(outer))

    def test_nearest_neighbour(self):
        a = CutPath([(100, 100), (101, 100)], False, 0)
        b = CutPath([(1, 1), (2, 1)], False, 1)
        c = CutPath([(50, 50), (51, 50)], False, 2)
        self.assertEqual([p.index for p in toolpath.order_paths([a, b, c], (0, 0))], [1, 2, 0])


class HpglTest(unittest.TestCase):
    def test_emit(self):
        lines = hpgl.emit_lines([[(0, 0), (10, 0), (10, 0), (10, 10)]], park=(0, 0))
        self.assertEqual(lines, ["PU0,0;", "PD10,0;", "PD10,10;", "PU;", "PU0,0;"])
        text = "".join(lines)
        for bad in ("IN", "SP", "VS", "FS"):
            self.assertNotIn(bad, text)

    def test_no_park(self):
        self.assertEqual(hpgl.emit_lines([[(1, 2), (3, 4)]], park=None)[-1], "PU;")

    def test_rounding_not_truncation(self):
        t = affine.Affine(1, 0, 0, 1, 0, 0)
        self.assertEqual(hpgl.to_units(t, (2.6, -2.6)), (3, -3))
        self.assertEqual(hpgl.to_units(t, (2.4, 2.5000001)), (2, 3))

    def test_parse_round_trip(self):
        polys = [[(0, 0), (40, 0), (40, 40)], [(100, 100), (120, 100)]]
        strokes, end = hpgl.parse("".join(hpgl.emit_lines(polys, park=(0, 0))))
        down = [pts for d, pts in strokes if d]
        self.assertEqual(down, polys)
        self.assertEqual(end, (0, 0))
        self.assertFalse(strokes[0][0])   # travel from the origin first

    def test_bounds(self):
        hpgl.check_bounds([[(0, 0), (10, 10)]], (0, 0, 10, 10))
        with self.assertRaisesRegex(hpgl.BoundsError, "path 1"):
            hpgl.check_bounds([[(0, 0), (-1, 5)]], (0, 0, 10, 10))


if __name__ == "__main__":
    unittest.main()
