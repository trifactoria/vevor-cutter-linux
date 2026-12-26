import math
import unittest

from patchpkg import load

cm = load("calibration_math")


class LinearSweepTest(unittest.TestCase):
    def test_default_blade_offset_sweep_is_inclusive_25_values(self):
        values = cm.linear_sweep_values(0.0, 0.5)
        self.assertEqual(len(values), 25)
        self.assertEqual(values[0], 0.0)
        self.assertEqual(values[-1], 0.5)
        self.assertEqual(len(set(values)), 25)
        # 24 intervals: steps of 0.5/24 = 0.0208333 mm (not round numbers).
        self.assertAlmostEqual(values[1], 0.020833, places=6)

    def test_single_value(self):
        self.assertEqual(cm.linear_sweep_values(0.3, 0.9, 1), (0.3,))

    def test_rejects_bad_limits(self):
        for args in ((-0.1, 0.5), (0.5, 0.1), (0.0, math.inf), (0.0, math.nan)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                cm.linear_sweep_values(*args)
        with self.assertRaises(ValueError):
            cm.linear_sweep_values(0.0, 1.0, 0)


class SweepCellsTest(unittest.TestCase):
    def test_row_major_blade_offset_cells(self):
        values = cm.linear_sweep_values(0.0, 0.5)
        cells = cm.sweep_cells(values, sweep="blade_offset", fixed_value=0.05)
        self.assertEqual(len(cells), 25)
        self.assertEqual((cells[0].row, cells[0].column), (0, 0))
        self.assertEqual((cells[4].row, cells[4].column), (0, 4))
        self.assertEqual((cells[5].row, cells[5].column), (1, 0))
        self.assertEqual((cells[24].row, cells[24].column), (4, 4))
        self.assertEqual(cells[24].blade_offset_mm, 0.5)
        self.assertTrue(all(cell.overcut_mm == 0.05 for cell in cells))

    def test_overcut_cells_keep_offset_fixed(self):
        values = cm.linear_sweep_values(0.0, 1.0)
        cells = cm.sweep_cells(values, sweep="overcut", fixed_value=0.25)
        self.assertTrue(all(cell.blade_offset_mm == 0.25 for cell in cells))
        self.assertEqual(cells[-1].overcut_mm, 1.0)
        selection = cells[7].selection
        self.assertEqual((selection.row, selection.column), (1, 2))
        self.assertEqual(selection.overcut, values[7])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            cm.sweep_cells((0.1,), sweep="speed", fixed_value=0.0)
        with self.assertRaises(ValueError):
            cm.sweep_cells((0.1,), sweep="overcut", fixed_value=-1.0)
        with self.assertRaises(ValueError):
            cm.sweep_cells((0.1,), sweep="overcut", fixed_value=0.0, columns=0)


class ScaleTest(unittest.TestCase):
    def test_scale_is_expected_over_measured(self):
        # A 100 mm box that measures 101.5 mm needs 98.52 % scale.
        self.assertAlmostEqual(cm.calculate_scale(101.5), 100 / 101.5)
        self.assertEqual(round(cm.scale_percent(cm.calculate_scale(101.5)), 2), 98.52)
        self.assertEqual(cm.calculate_scale(100.0), 1.0)

    def test_combine_scale_multiplies_residuals(self):
        # Cut 1 measured 101.0 mm; Cut 2 was cut with that correction and
        # measured 100.4 mm. The final scale corrects both.
        first = cm.calculate_scale(101.0)
        final = cm.combine_scale(first, 100.4)
        self.assertAlmostEqual(final, (100 / 101.0) * (100 / 100.4))
        # A perfect second measurement leaves the first correction alone.
        self.assertAlmostEqual(cm.combine_scale(first, 100.0), first)

    def test_saved_profile_scale(self):
        # A real saved profile had
        # x_scale = y_scale = 0.9900990099: Cut 1 measured 101.0 mm and
        # Cuts 2 and 3 measured 100.0 mm.
        scale = cm.combine_scale(cm.combine_scale(cm.calculate_scale(101.0), 100.0), 100.0)
        self.assertAlmostEqual(scale, 0.9900990099, places=9)

    def test_rejects_non_positive(self):
        for bad in (0.0, -1.0):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cm.calculate_scale(bad)
        with self.assertRaises(ValueError):
            cm.calculate_scale(100.0, expected_mm=0.0)


class RefinedValuesTest(unittest.TestCase):
    def test_centered_window(self):
        self.assertEqual(cm.refined_values(0.25, 0.01), (0.23, 0.24, 0.25, 0.26, 0.27))
        self.assertEqual(cm.refined_values(0.20, 0.02), (0.16, 0.18, 0.20, 0.22, 0.24))

    def test_window_slides_at_lower_bound_instead_of_repeating(self):
        self.assertEqual(cm.refined_values(0.0, 0.01), (0.0, 0.01, 0.02, 0.03, 0.04))
        self.assertEqual(cm.refined_values(0.01, 0.01), (0.0, 0.01, 0.02, 0.03, 0.04))

    def test_window_slides_at_upper_bound(self):
        self.assertEqual(cm.refined_values(1.0, 0.02), (0.92, 0.94, 0.96, 0.98, 1.0))

    def test_values_stay_distinct_and_contain_center_when_possible(self):
        for center in (0.0, 0.005, 0.03, 0.5, 0.99, 1.0):
            values = cm.refined_values(center, 0.01)
            with self.subTest(center=center):
                self.assertEqual(len(set(values)), 5)
                self.assertTrue(values[0] <= center <= values[-1])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            cm.refined_values(0.2, 0.0)
        with self.assertRaises(ValueError):
            cm.refined_values(0.2, 0.01, minimum=1.0, maximum=0.0)


class ResolveCellTest(unittest.TestCase):
    def test_rows_are_offsets_columns_are_overcuts(self):
        selection = cm.resolve_cell(
            2, 1, (0.15, 0.20, 0.25, 0.30, 0.35), (0.0, 0.1, 0.2, 0.3, 0.4)
        )
        self.assertEqual((selection.blade_offset, selection.overcut), (0.25, 0.1))

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            cm.resolve_cell(5, 0, (0.1,) * 5, (0.1,) * 5)
        with self.assertRaises(ValueError):
            cm.resolve_cell(0, -1, (0.1,) * 5, (0.1,) * 5)


if __name__ == "__main__":
    unittest.main()
