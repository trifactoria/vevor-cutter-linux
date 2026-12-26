import math
import unittest

import pnc_fixtures as fx
from pnc import svgjob


def close(a, b, tol=1e-6):
    return all(math.dist(p, q) <= tol for p, q in zip(a, b))


class MarksTest(unittest.TestCase):
    def test_letter_fixture(self):
        job = svgjob.load_svg(fx.letter_svg())
        self.assertTrue(close(job.marks, fx.CENTRES_MM))
        self.assertEqual(job.marks_source, "crosshair paths (agree with comment)")
        self.assertEqual(len(job.paths), len(fx.STICKERS))   # crosshairs are not cut
        self.assertTrue(all(p.closed for p in job.paths))
        self.assertAlmostEqual(job.width_mm, 215.9)
        self.assertTrue(job.is_letter)
        self.assertEqual(job.seam_warnings, [])

    def test_crosshairs_only(self):
        job = svgjob.load_svg(fx.letter_svg(with_comment=False))
        self.assertEqual(job.marks_source, "crosshair paths")
        self.assertTrue(close(job.marks, fx.CENTRES_MM))

    def test_comment_only(self):
        job = svgjob.load_svg(fx.letter_svg(crosshairs=False))
        self.assertEqual(job.marks_source, "comment")
        self.assertTrue(close(job.marks, fx.CENTRES_MM))
        self.assertEqual(len(job.paths), len(fx.STICKERS))

    def test_disagreeing_comment_is_an_error(self):
        bad = [(0.25, 0.25), (8.25, 0.25), (0.25, 10.70)]
        with self.assertRaisesRegex(svgjob.JobError, "disagree"):
            svgjob.load_svg(fx.letter_svg(comment_centres=bad))

    def test_legacy_squares(self):
        job = svgjob.load_svg(fx.legacy_squares_svg())
        self.assertEqual(job.marks_source, "legacy squares")
        self.assertTrue(close(job.marks, fx.CENTRES_MM, 1e-6))
        self.assertEqual(len(job.paths), 1)

    def test_red_crosshair_still_a_mark(self):
        job = svgjob.load_svg(fx.letter_svg(with_comment=False, cross_colour="red"))
        self.assertEqual(len(job.paths), len(fx.STICKERS))
        self.assertTrue(close(job.marks, fx.CENTRES_MM))

    def test_mark_order_from_any_order(self):
        self.assertEqual(svgjob.order_marks([(6, 270), (200, 6), (6, 6)]), [(6, 6), (200, 6), (6, 270)])

    def test_override_and_data_attr(self):
        job = svgjob.load_svg(fx.letter_svg(), marks_override=[(1, 1), (100, 1), (1, 200)])
        self.assertEqual(job.marks, [(1, 1), (100, 1), (1, 200)])
        self.assertEqual(len(job.paths), len(fx.STICKERS))
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
               '<circle data-pnc-mark="1" cx="5" cy="5" r="1"/><circle data-pnc-mark="2" cx="95" cy="5" r="1"/>'
               '<circle data-pnc-mark="3" cx="5" cy="95" r="1"/><rect x="20" y="20" width="30" height="30"/></svg>')
        job = svgjob.load_svg(svg)
        self.assertEqual(job.marks_source, "data-pnc-mark")
        self.assertTrue(close(job.marks, [(5, 5), (95, 5), (5, 95)]))
        self.assertEqual(len(job.paths), 1)

    def test_missing_marks_lists_sources(self):
        svg = fx.letter_svg(crosshairs=False, with_comment=False)
        with self.assertRaisesRegex(svgjob.JobError, "crosshair paths: 0"):
            svgjob.load_svg(svg)

    def test_parse_marks_arg(self):
        self.assertEqual(svgjob.parse_marks_arg("1,2;3,4;5,6"), [(1, 2), (3, 4), (5, 6)])
        with self.assertRaises(svgjob.JobError):
            svgjob.parse_marks_arg("1,2;3,4")


class SeamTest(unittest.TestCase):
    def test_crossing_path(self):
        job = svgjob.load_svg(fx.letter_svg(extra_paths=["M1,5 L2,5 L2,6 L1,6 Z"]))
        kinds = [w["kind"] for w in job.seam_warnings]
        self.assertEqual(kinds, ["crosses-seam"])
        self.assertIn("path 6", job.seam_warnings[0]["message"])

    def test_too_close(self):
        job = svgjob.load_svg(fx.letter_svg(extra_paths=["M1,4.5 L2,4.5 L2,5.3 L1,5.3 Z"]))   # 0.2 in above
        self.assertEqual([w["kind"] for w in job.seam_warnings], ["near-seam"])
        self.assertIn("0.20 in", job.seam_warnings[0]["message"])

    def test_not_letter_no_check(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="200mm">'
               '<rect x="1" y="1" width="2" height="2"/><rect x="200" y="1" width="2" height="2"/>'
               '<rect x="1" y="400" width="2" height="2"/><path d="M10,500 L20,560"/></svg>')
        job = svgjob.load_svg(svg)
        self.assertIsNone(job.seam_y_mm)


class GeometryTest(unittest.TestCase):
    def wrap(self, body, extra=""):
        return ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
                '<g data-x="marks"><circle data-pnc-mark="1" cx="1" cy="1" r=".5"/>'
                '<circle data-pnc-mark="2" cx="99" cy="1" r=".5"/><circle data-pnc-mark="3" cx="1" cy="99" r=".5"/></g>'
                + body + "</svg>")

    def test_units(self):
        self.assertAlmostEqual(svgjob.parse_length("8.5in"), 215.9)
        self.assertAlmostEqual(svgjob.parse_length("96px"), 25.4)
        self.assertAlmostEqual(svgjob.parse_length("72pt"), 25.4)
        self.assertAlmostEqual(svgjob.parse_length("2cm"), 20)
        with self.assertRaises(svgjob.JobError):
            svgjob.parse_length("10em")

    def test_no_physical_units_is_an_error(self):
        with self.assertRaisesRegex(svgjob.JobError, "physical units"):
            svgjob.load_svg('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0,0 L1,1"/></svg>')

    def test_no_viewbox_px(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="96px" height="96px">'
               '<path d="M0,0 L96,0"/></svg>')
        job = svgjob.load_svg(svg, marks_override=[(0, 0), (10, 0), (0, 10)])
        self.assertAlmostEqual(job.paths[0].points[-1][0], 25.4)

    def test_group_transforms(self):
        job = svgjob.load_svg(self.wrap(
            '<g transform="translate(10,20)"><g transform="scale(2)"><path d="M0,0 L5,0"/></g></g>'
            '<path transform="rotate(90 50 50)" d="M50,50 L60,50"/>'
            '<path transform="matrix(1,0,0,1,1,1) skewX(45)" d="M0,10 L0,10.0001"/>'))
        p0, p1, p2 = job.paths
        self.assertTrue(close(p0.points, [(10, 20), (20, 20)]))
        self.assertTrue(close(p1.points, [(50, 50), (50, 60)], 1e-9))
        self.assertAlmostEqual(p2.points[0][0], 11.0, places=6)   # skewX(45): x += y
        self.assertAlmostEqual(p2.points[0][1], 11.0, places=6)

    def test_relative_and_hv(self):
        job = svgjob.load_svg(self.wrap('<path d="m10,10 h10 v10 h-10 z"/>'))
        p = job.paths[0]
        self.assertTrue(p.closed)
        self.assertTrue(close(p.points, [(10, 10), (20, 10), (20, 20), (10, 20), (10, 10)]))

    def test_arc_half_circle(self):
        job = svgjob.load_svg(self.wrap('<path d="M40,50 A10,10 0 0 1 60,50"/>'))
        pts = job.paths[0].points
        self.assertTrue(close([pts[-1]], [(60, 50)]))
        for x, y in pts:
            self.assertAlmostEqual(math.dist((x, y), (50, 50)), 10, delta=0.03)
        self.assertLess(min(y for _, y in pts), 41)   # sweep=1 goes through y=40 (upwards in y-down)

    def test_compact_arc_flags(self):
        subs = svgjob.parse_path_d("M0 0 a1 1 0 011 1", 0.01)
        self.assertTrue(close([subs[0][0][-1]], [(1, 1)]))

    def test_curves_flatten_within_tolerance(self):
        job = svgjob.load_svg(self.wrap('<path d="M10,10 C10,40 40,40 40,10 S70,-20 70,10 Q85,40 90,10 T95,10"/>'))
        pts = job.paths[0].points
        self.assertTrue(close([pts[-1]], [(95, 10)]))
        # the cubic's midpoint is (25, 32.5)
        self.assertLess(min(math.dist(p, (25, 32.5)) for p in pts), 0.05)

    def test_shapes(self):
        job = svgjob.load_svg(self.wrap(
            '<rect x="10" y="10" width="20" height="10" rx="2"/><circle cx="50" cy="50" r="5"/>'
            '<ellipse cx="70" cy="70" rx="5" ry="3"/><line x1="0" y1="0" x2="5" y2="5"/>'
            '<polyline points="1,1 2,2 3,1"/><polygon points="10,80 20,80 15,90"/>'))
        kinds = [(p.source, p.closed) for p in job.paths]
        self.assertEqual(kinds, [("rect", True), ("circle", True), ("ellipse", True), ("line", False),
                                 ("polyline", False), ("polygon", True)])
        circ = job.paths[1].points
        for p in circ:
            self.assertAlmostEqual(math.dist(p, (50, 50)), 5, places=6)

    def test_defs_skipped_and_unsupported_errors(self):
        job = svgjob.load_svg(self.wrap('<defs><path d="M0,0 L9,9"/></defs><path d="M1,1 L2,2"/>'))
        self.assertEqual(len(job.paths), 1)
        for bad in ('<text x="1" y="1">hi</text>', '<use href="#a"/>', '<image href="a.png"/>'):
            with self.assertRaisesRegex(svgjob.JobError, "convert it to paths"):
                svgjob.load_svg(self.wrap(bad))

    def test_crosshair_rules(self):
        c = svgjob.crosshair_centre
        good = [([(0, 5), (10, 5)], False, True), ([(5, 0), (5, 10)], False, True)]
        self.assertEqual(c(good), (5, 5))
        off_centre = [([(0, 5), (10, 5)], False, True), ([(2, 0), (2, 10)], False, True)]
        self.assertIsNone(c(off_centre))
        too_long = [([(0, 5), (20, 5)], False, True), ([(10, -5), (10, 15)], False, True)]
        self.assertIsNone(c(too_long))
        tilted = [([(0, 5), (10, 5.5)], False, True), ([(5, 0), (5, 10)], False, True)]
        self.assertIsNone(c(tilted))


if __name__ == "__main__":
    unittest.main()
