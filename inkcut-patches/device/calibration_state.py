"""State model for the three-cut calibration workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .calibration_math import (
    CalibrationCell,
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
    shape_kind: str = "v"
    selection_mode: str = "both"
    cell_values: tuple[CalibrationCell, ...] = ()
    svg_path: Path | None = None
    hpgl_path: Path | None = None

    @property
    def measured_width(self) -> float | None:
        return self.measured_x

    @measured_width.setter
    def measured_width(self, value: float | None) -> None:
        self.measured_x = value

    @property
    def measured_height(self) -> float | None:
        return self.measured_y

    @measured_height.setter
    def measured_height(self, value: float | None) -> None:
        self.measured_y = value

    @property
    def x_residual_scale(self) -> float | None:
        return calculate_scale(self.measured_x) if self.measured_x else None

    @property
    def y_residual_scale(self) -> float | None:
        return calculate_scale(self.measured_y) if self.measured_y else None

    @property
    def effective_x_scale(self) -> float | None:
        return (
            combine_scale(self.applied_x_scale, self.measured_x)
            if self.measured_x
            else None
        )

    @property
    def effective_y_scale(self) -> float | None:
        return (
            combine_scale(self.applied_y_scale, self.measured_y)
            if self.measured_y
            else None
        )

    @property
    def selection(self) -> CalibrationSelection | None:
        if self.selected_row is None or self.selected_col is None:
            return None
        return self.cell(self.selected_row, self.selected_col).selection

    def cell(self, row: int, column: int) -> CalibrationCell:
        if self.cell_values:
            cell = next(
                (
                    item
                    for item in self.cell_values
                    if item.row == row and item.column == column
                ),
                None,
            )
            if cell is None:
                raise ValueError(
                    f"Invalid calibration cell: row={row}, column={column}"
                )
            return cell
        selection = resolve_cell(
            row,
            column,
            self.offset_values,
            self.overcut_values,
        )
        return CalibrationCell(
            row=row,
            column=column,
            blade_offset_mm=selection.blade_offset,
            overcut_mm=selection.overcut,
        )

    @property
    def measurements_complete(self) -> bool:
        return self.measured_x is not None and self.measured_y is not None

    @property
    def selection_complete(self) -> bool:
        return self.selection_mode == "none" or self.selection is not None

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
    tool_type: str = "blade"

    def cut(self, pass_number: int) -> CalibrationPass:
        try:
            return self.cuts[pass_number]
        except KeyError:
            raise ValueError(f"Calibration cut {pass_number} is not available")

    @property
    def complete(self) -> bool:
        return all(
            number in self.cuts
            and self.cuts[number].measurements_complete
            and self.cuts[number].selection_complete
            for number in (1, 2, 3)
        )

    @property
    def final_selection(self) -> CalibrationSelection | None:
        if self.tool_type == "pen":
            return None
        return self.cuts[3].selection if 3 in self.cuts else None

    @property
    def final_x_scale(self) -> float | None:
        return self.cuts[3].effective_x_scale if 3 in self.cuts else None

    @property
    def final_y_scale(self) -> float | None:
        return self.cuts[3].effective_y_scale if 3 in self.cuts else None
