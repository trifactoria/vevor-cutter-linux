import unittest
from pathlib import Path
from types import SimpleNamespace

from patchpkg import load

geo = load("calibration_geometry")

REPO = Path(__file__).resolve().parent.parent


def hpgl_point(x_mm, y_mm, x_scale=1.0, y_scale=1.0):
    x_px, y_px = geo.output_point_from_svg_mm(x_mm, y_mm, x_scale, y_scale)
    return geo.hpgl_coordinate(x_px), geo.hpgl_coordinate(y_px)


class UnitsTest(unittest.TestCase):
    def test_inkcut_hpgl_is_1021_units_per_inch(self):
        # 25.4 mm -> 1021 units (truncated: 1020.99999...)
        self.assertAlmostEqual(geo.HPGL_UNITS_PER_MM * 25.4, 1021.0, places=6)
        self.assertAlmostEqual(geo.HPGL_UNITS_PER_MM, 40.19685, places=5)

    def test_100mm_box_is_4019_units_not_4000(self):
        # Standard HPGL (40 units/mm) would be 4000. Inkcut emits 4019, so
        # on a true 40 units/mm machine an uncorrected 100 mm box cuts at
        # about 100.49 mm.
        self.assertEqual(hpgl_point(100, 100), (4019, 0))
        self.assertEqual(hpgl_point(0, 0), (0, 4019))
        self.assertAlmostEqual(4019 / 40.0, 100.475)

    def test_hpgl_coordinate_truncates_and_clamps_at_zero(self):
        self.assertEqual(geo.hpgl_coordinate(1.0), 11)  # 11.344 -> 11
        self.assertEqual(geo.hpgl_coordinate(-5.0), 0)

    def test_mm_px_round_trip(self):
        self.assertAlmostEqual(geo.px_to_mm(geo.mm_to_px(12.34)), 12.34)


class AxisMappingTest(unittest.TestCase):
    def test_svg_top_left_maps_to_hpgl_high_y(self):
        # SVG y grows downward; HPGL y grows upward. Only Y is flipped.
        self.assertEqual(hpgl_point(0, 0), (0, 4019))
        self.assertEqual(hpgl_point(0, 100), (0, 0))
        self.assertEqual(hpgl_point(100, 100), (4019, 0))

    def test_x_scale_only_affects_x_and_y_scale_only_affects_y(self):
        self.assertEqual(hpgl_point(100, 100, 0.9, 1.0), hpgl_point(90, 100))
        x_full, y_full = hpgl_point(0, 0, 1.0, 1.0)
        x_scaled, y_scaled = hpgl_point(0, 0, 1.0, 0.8)
        self.assertEqual(x_full, x_scaled)
        self.assertEqual(y_scaled, hpgl_point(0, 20)[1])

    def test_preview_inverse(self):
        x_px, y_px = geo.output_point_from_svg_mm(30.0, 20.0, 0.9, 0.8)
        x_mm, y_mm = geo.svg_point_from_output_px(x_px, y_px, 0.8)
        self.assertAlmostEqual(x_mm, 27.0)  # scaled output width
        self.assertAlmostEqual(y_mm, 16.0)  # 20 mm down, times 0.8


class ShapesTest(unittest.TestCase):
    def test_v_fits_and_is_centered_in_its_cell(self):
        for row, column in ((0, 0), (2, 3), (4, 4)):
            points = geo.v_points_for_cell(row, column)
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            cell_x = geo.GRID_MARGIN_MM + column * geo.CELL_SIZE_MM
            cell_y = geo.GRID_MARGIN_MM + row * geo.CELL_SIZE_MM
            with self.subTest(row=row, column=column):
                self.assertAlmostEqual(max(ys) - min(ys), geo.V_HEIGHT_MM)
                self.assertGreater(min(xs), cell_x)
                self.assertLess(max(xs), cell_x + geo.CELL_SIZE_MM)
                self.assertAlmostEqual(
                    (min(ys) + max(ys)) / 2, cell_y + geo.CELL_SIZE_MM / 2
                )

    def test_v_opens_toward_top_of_sheet(self):
        # The arms (first and fourth glyph points) are at the smallest SVG
        # y, i.e. at the top. This is what tells you which cut edge is X.
        points = geo.v_points_for_cell(0, 0)
        top = min(p[1] for p in points)
        self.assertEqual(points[0][1], top)
        self.assertEqual(points[3][1], top)

    def test_diamond(self):
        points = geo.diamond_points_for_cell(1, 1, size_mm=6.0)
        center = geo.GRID_MARGIN_MM + geo.CELL_SIZE_MM * 1.5
        self.assertEqual(points[0], (center, center - 3.0))
        self.assertEqual(points[1], (center + 3.0, center))

    def test_cell_shapes_kinds(self):
        self.assertEqual(len(geo.cell_shapes(0, 0, "v")), 1)
        self.assertEqual(len(geo.cell_shapes(0, 0, "closure")), 1)
        self.assertEqual(len(geo.cell_shapes(0, 0, "scale")), 1)
        self.assertEqual(len(geo.cell_shapes(0, 0, "fine")), 2)
        with self.assertRaises(ValueError):
            geo.cell_shapes(0, 0, "circle")

    def test_reference_paths(self):
        paths = dict(geo.reference_paths_mm())
        self.assertEqual(
            paths["outer-100mm-box"],
            [(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)],
        )
        columns = [paths[f"grid-column-{i}"][0][0] for i in range(1, 5)]
        rows = [paths[f"grid-row-{i}"][0][1] for i in range(1, 5)]
        self.assertEqual(columns, [23.0, 41.0, 59.0, 77.0])
        self.assertEqual(rows, [23.0, 41.0, 59.0, 77.0])


class HpglTextTest(unittest.TestCase):
    def test_build_hpgl_framing(self):
        text = geo.build_hpgl(
            [
                {"points": [(0.0, 0.0), (10.0, 0.0)]},
                {"points": []},
                {"points": [(1.0, 1.0)]},
            ]
        )
        self.assertEqual(
            text.split("\n"),
            ["IN;", "SP1;", "PU0,0;", "PD113,0;", "PU11,11;", "PU0,0;", "SP0;", ""],
        )

    def test_committed_cut1_uses_default_scale(self):
        # The committed calibration-hpgl/calibrate-cut1.hpgl must be the
        # default (scale 1.0) Cut 1, not a file left by a wizard session.
        expected = geo.build_hpgl(
            [
                {"points": points}
                for _, points in geo.reference_output_paths(1.0, 1.0)
            ]
        )
        expected_body = expected.split("\n")[:-3]  # drop PU0,0 / SP0 / ""
        committed = (REPO / "calibration-hpgl" / "calibrate-cut1.hpgl").read_text()
        self.assertEqual(committed.split("\n")[: len(expected_body)], expected_body)


class MappingLinesTest(unittest.TestCase):
    def test_cell_listing(self):
        cells = (
            SimpleNamespace(row=0, column=0, blade_offset_mm=0.1, overcut_mm=0.05),
            SimpleNamespace(row=0, column=1, blade_offset_mm=0.2, overcut_mm=0.05),
        )
        lines = geo.mapping_lines(1, (), (), "v", cells)
        self.assertEqual(lines[0], "Calibration cut 1: v")
        self.assertIn("row 1, column 2: blade offset 0.200000 mm", lines[3])

    def test_grid_listing(self):
        lines = geo.mapping_lines(3, (0.23, 0.24), (0.0, 0.02), "fine")
        self.assertIn("    row 2: 0.24 mm", lines)
        self.assertIn("    column 2: 0.02 mm", lines)

    def test_number_text(self):
        self.assertEqual(geo.number_text(1.50000), "1.5")
        self.assertEqual(geo.number_text(-0.0000001), "0")
        self.assertEqual(geo.number_text(100.0), "100")


if __name__ == "__main__":
    unittest.main()
