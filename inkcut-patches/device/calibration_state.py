"""State model for the two-cut calibration workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .calibration_math import (
    CalibrationSelection,
    calculate_scale,
    combine_scale,
    resolve_cell,
)


@dataclass
class CalibrationPass:
    pass_number: int
    offset_values: tuple[float, ...]
    overcut_values: tuple[float, ...]
    applied_x_scale: float = 1.0
    applied_y_scale: float = 1.0
    measured_x: float | None = None
    measured_y: float | None = None
    selected_row: int | None = None
    selected_col: int | None = None
    svg_path: Path | None = None
    hpgl_path: Path | None = None

    @property
    def x_residual_scale(self) -> float | None:
        return (
            calculate_scale(self.measured_x)
            if self.measured_x is not None
            else None
        )

    @property
    def y_residual_scale(self) -> float | None:
        return (
            calculate_scale(self.measured_y)
            if self.measured_y is not None
            else None
        )

    @property
    def effective_x_scale(self) -> float | None:
        return (
            combine_scale(self.applied_x_scale, self.measured_x)
            if self.measured_x is not None
            else None
        )

    @property
    def effective_y_scale(self) -> float | None:
        return (
            combine_scale(self.applied_y_scale, self.measured_y)
            if self.measured_y is not None
            else None
        )

    @property
    def selection(self) -> CalibrationSelection | None:
        if self.selected_row is None or self.selected_col is None:
            return None
        return resolve_cell(
            self.selected_row,
            self.selected_col,
            self.offset_values,
            self.overcut_values,
        )

    @property
    def measurements_complete(self) -> bool:
        return self.measured_x is not None and self.measured_y is not None

    @property
    def selection_complete(self) -> bool:
        return self.selection is not None

    @property
    def generated(self) -> bool:
        return (
            self.svg_path is not None
            and self.hpgl_path is not None
            and self.svg_path.is_file()
            and self.hpgl_path.is_file()
        )


@dataclass
class CalibrationSession:
    cuts: dict[int, CalibrationPass] = field(default_factory=dict)

    def cut(self, pass_number: int) -> CalibrationPass:
        try:
            return self.cuts[pass_number]
        except KeyError:
            raise ValueError(f"Calibration cut {pass_number} is not available")

    @property
    def complete(self) -> bool:
        return (
            2 in self.cuts
            and self.cuts[1].measurements_complete
            and self.cuts[1].selection_complete
            and self.cuts[2].measurements_complete
            and self.cuts[2].selection_complete
        )

    @property
    def final_selection(self) -> CalibrationSelection | None:
        return self.cuts[2].selection if 2 in self.cuts else None

    @property
    def final_x_scale(self) -> float | None:
        return self.cuts[2].effective_x_scale if 2 in self.cuts else None

    @property
    def final_y_scale(self) -> float | None:
        return self.cuts[2].effective_y_scale if 2 in self.cuts else None
