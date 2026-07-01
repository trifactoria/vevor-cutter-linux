"""Two-cut calibration workflow actions, independent of the Qt UI."""

from __future__ import annotations

from pathlib import Path

from inkcut.core.utils import from_unit, log

from .calibration import (
    COARSE_OFFSETS_MM,
    COARSE_OVERCUTS_MM,
    generate_calibration_cut,
)
from .calibration_math import (
    OFFSET_REFINEMENT_STEP_MM,
    OVERCUT_REFINEMENT_STEP_MM,
    refined_values,
)
from .calibration_state import CalibrationPass, CalibrationSession


CALIBRATION_FILTER_IDS = {"blade-offset", "overcut"}


class CalibrationController:
    def __init__(self, workbench, repo_root: Path | str):
        self.workbench = workbench
        self.repo_root = Path(repo_root).resolve()
        self.device_plugin = workbench.get_plugin("inkcut.device")
        self.settings = self.device_plugin.calibration
        self.session = CalibrationSession(
            cuts={
                1: CalibrationPass(
                    pass_number=1,
                    offset_values=COARSE_OFFSETS_MM,
                    overcut_values=COARSE_OVERCUTS_MM,
                )
            }
        )

    def cut(self, pass_number: int) -> CalibrationPass:
        return self.session.cut(pass_number)

    def _build_refined_cut(self) -> CalibrationPass:
        coarse = self.cut(1)
        selection = coarse.selection
        if not coarse.measurements_complete or selection is None:
            raise ValueError("Cut 1 measurements and best V are required")
        refined = CalibrationPass(
            pass_number=2,
            offset_values=refined_values(
                selection.blade_offset,
                OFFSET_REFINEMENT_STEP_MM,
            ),
            overcut_values=refined_values(
                selection.overcut,
                OVERCUT_REFINEMENT_STEP_MM,
            ),
            applied_x_scale=coarse.effective_x_scale,
            applied_y_scale=coarse.effective_y_scale,
        )
        self.session.cuts[2] = refined
        return refined

    def prepare_cut(self, pass_number: int) -> CalibrationPass:
        if pass_number == 1:
            cut = self.cut(1)
        elif pass_number == 2:
            cut = self.session.cuts.get(2) or self._build_refined_cut()
        else:
            raise ValueError(f"Unsupported calibration cut: {pass_number}")

        if not cut.generated:
            svg_path, hpgl_path = generate_calibration_cut(
                self.repo_root,
                pass_number=cut.pass_number,
                offset_values=cut.offset_values,
                overcut_values=cut.overcut_values,
                applied_x_scale=cut.applied_x_scale,
                applied_y_scale=cut.applied_y_scale,
                clean=cut.pass_number == 1,
            )
            cut.svg_path = svg_path
            cut.hpgl_path = hpgl_path
        self.open_cut(pass_number)
        return cut

    def open_cut(self, pass_number: int) -> Path:
        cut = self.cut(pass_number)
        if not cut.generated:
            return self.prepare_cut(pass_number).svg_path
        self.workbench.get_plugin("inkcut.job").open_document(str(cut.svg_path))
        return cut.svg_path

    def set_measurement(
        self,
        pass_number: int,
        axis: str,
        measured_mm: float | None,
    ) -> None:
        cut = self.cut(pass_number)
        value = float(measured_mm) if measured_mm is not None else None
        if value is not None and value <= 0:
            raise ValueError("Measured size must be greater than zero")
        if axis == "x":
            cut.measured_x = value
        elif axis == "y":
            cut.measured_y = value
        else:
            raise ValueError(f"Unsupported calibration axis: {axis}")
        if pass_number == 1:
            self.session.cuts.pop(2, None)

    def select_cell(self, pass_number: int, row: int, column: int):
        cut = self.cut(pass_number)
        cut.selected_row = row
        cut.selected_col = column
        try:
            selection = cut.selection
        except ValueError:
            cut.selected_row = None
            cut.selected_col = None
            raise
        if pass_number == 1:
            self.session.cuts.pop(2, None)
        return selection

    @staticmethod
    def _filter_id(filter_instance) -> str | None:
        declaration = getattr(filter_instance, "declaration", None)
        return getattr(declaration, "id", None)

    def send_cut(self, pass_number: int):
        """Invoke Inkcut's normal send command with its approval workflow."""
        self.open_cut(pass_number)
        job_plugin = self.workbench.get_plugin("inkcut.job")
        core = self.workbench.get_plugin("enaml.workbench.core")
        device = self.device_plugin.device
        if getattr(device, "busy", False):
            raise RuntimeError(
                "The device is busy. Wait for the current job before "
                "sending the calibration cut."
            )

        # Calibration SVG paths already contain per-cell compensation.
        original_filters = device.filters[:]
        device.filters = [
            item
            for item in original_filters
            if self._filter_id(item) not in CALIBRATION_FILTER_IDS
        ]

        def restore(result):
            device.filters = original_filters
            return result

        try:
            result = core.invoke_command(
                "inkcut.device.submit",
                parameters={"job": job_plugin.job},
            )
        except Exception:
            restore(None)
            raise
        if hasattr(result, "addBoth"):
            result.addBoth(restore)
        else:
            restore(result)
        return result

    def _ensure_filter(self, filter_id: str):
        device = self.device_plugin.device
        for item in device.filters:
            if self._filter_id(item) == filter_id:
                return item

        declaration = next(
            (
                item
                for item in self.device_plugin.filters
                if item.id == filter_id
            ),
            None,
        )
        if declaration is None:
            raise RuntimeError(f"Inkcut filter is unavailable: {filter_id}")
        instance = declaration.factory()
        instance.declaration = declaration
        filters = device.filters[:]
        filters.append(instance)
        order = {
            declaration.id: index
            for index, declaration in enumerate(self.device_plugin.filters)
        }
        filters.sort(key=lambda item: order.get(self._filter_id(item), -1))
        device.filters = filters
        return instance

    def apply_xy_scale_to_device_if_supported(
        self,
        x_scale: float,
        y_scale: float,
    ) -> bool:
        """Future hook for an Inkcut X/Y calibration-scale device filter.

        Inkcut 2.1.7 has no dedicated persisted calibration-scale filter.
        The values remain in CalibrationSettings until that transform exists.
        """
        return False

    def save_calibration(self) -> None:
        if not self.session.complete:
            raise ValueError("Both calibration cuts must be completed")
        selection = self.session.final_selection
        x_scale = self.session.final_x_scale
        y_scale = self.session.final_y_scale

        self.settings.blade_offset = selection.blade_offset
        self.settings.overcut = selection.overcut
        self.settings.x_scale = x_scale
        self.settings.y_scale = y_scale

        blade_filter = self._ensure_filter("blade-offset")
        blade_filter.config.offset_units = "mm"
        blade_filter.config.offset = from_unit(selection.blade_offset, "mm")

        overcut_filter = self._ensure_filter("overcut")
        overcut_filter.config.overcut_units = "mm"
        overcut_filter.config.overcut = from_unit(selection.overcut, "mm")

        self.apply_xy_scale_to_device_if_supported(x_scale, y_scale)
        self.device_plugin.save()
        log.info(
            "Calibration saved: offset=%.4f mm overcut=%.4f mm "
            "x_scale=%.8f y_scale=%.8f",
            selection.blade_offset,
            selection.overcut,
            x_scale,
            y_scale,
        )
