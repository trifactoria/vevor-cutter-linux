import unittest

from patchpkg import load

cm = load("calibration_math")
cs = load("calibration_state")


def offset_cut(**kwargs):
    values = cm.linear_sweep_values(0.0, 0.5)
    return cs.CalibrationPass(
        pass_number=1,
        offset_values=values,
        overcut_values=(0.05,),
        cell_values=cm.sweep_cells(values, sweep="blade_offset", fixed_value=0.05),
        selection_mode="offset",
        **kwargs,
    )


class CalibrationPassTest(unittest.TestCase):
    def test_selection_uses_per_cell_values(self):
        cut = offset_cut(selected_row=2, selected_col=2)
        selection = cut.selection
        self.assertAlmostEqual(selection.blade_offset, 0.25)
        self.assertEqual(selection.overcut, 0.05)

    def test_two_dimensional_grid_without_cells(self):
        cut = cs.CalibrationPass(
            pass_number=3,
            offset_values=(0.23, 0.24, 0.25, 0.26, 0.27),
            overcut_values=(0.0, 0.02, 0.04, 0.06, 0.08),
            selected_row=1,
            selected_col=3,
        )
        self.assertEqual(
            (cut.selection.blade_offset, cut.selection.overcut), (0.24, 0.06)
        )

    def test_invalid_cell(self):
        cut = offset_cut()
        with self.assertRaises(ValueError):
            cut.cell(5, 0)

    def test_effective_scale_combines_applied_and_measured(self):
        cut = offset_cut(applied_x_scale=0.99, applied_y_scale=1.0)
        self.assertIsNone(cut.effective_x_scale)
        cut.measured_width = 100.5
        cut.measured_height = 99.0
        self.assertAlmostEqual(cut.effective_x_scale, 0.99 * 100 / 100.5)
        self.assertAlmostEqual(cut.effective_y_scale, 100 / 99.0)
        self.assertTrue(cut.measurements_complete)

    def test_width_is_x_and_height_is_y(self):
        cut = offset_cut()
        cut.measured_width = 101.0
        cut.measured_height = 99.0
        self.assertEqual((cut.measured_x, cut.measured_y), (101.0, 99.0))


class SessionTest(unittest.TestCase):
    def _complete_session(self, tool_type="blade"):
        cuts = {}
        for number in (1, 2, 3):
            cuts[number] = cs.CalibrationPass(
                pass_number=number,
                offset_values=(0.23, 0.24, 0.25, 0.26, 0.27),
                overcut_values=(0.0, 0.02, 0.04, 0.06, 0.08),
                measured_x=100.0,
                measured_y=100.0,
                selected_row=2,
                selected_col=2,
            )
        cuts[3].applied_x_scale = 0.98
        cuts[3].applied_y_scale = 0.97
        return cs.CalibrationSession(cuts=cuts, tool_type=tool_type)

    def test_complete_session_final_values(self):
        session = self._complete_session()
        self.assertTrue(session.complete)
        self.assertEqual(session.final_selection.blade_offset, 0.25)
        self.assertAlmostEqual(session.final_x_scale, 0.98)
        self.assertAlmostEqual(session.final_y_scale, 0.97)

    def test_pen_has_no_blade_selection(self):
        self.assertIsNone(self._complete_session("pen").final_selection)

    def test_incomplete_session(self):
        session = self._complete_session()
        session.cuts[2].measured_y = None
        self.assertFalse(session.complete)
        with self.assertRaises(ValueError):
            cs.CalibrationSession().cut(1)


if __name__ == "__main__":
    unittest.main()
