"""Pure calibration calculations shared by the wizard and tests."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


EXPECTED_SIZE_MM = 100.0
REFINEMENT_RADIUS = 2
OFFSET_REFINEMENT_STEP_MM = 0.01
OVERCUT_REFINEMENT_STEP_MM = 0.02
MIN_CALIBRATION_MM = 0.0
MAX_CALIBRATION_MM = 1.0


@dataclass(frozen=True)
class CalibrationSelection:
    row: int
    column: int
    blade_offset: float
    overcut: float


@dataclass(frozen=True)
class CalibrationCell:
    row: int
    column: int
    blade_offset_mm: float
    overcut_mm: float

    @property
    def selection(self) -> CalibrationSelection:
        return CalibrationSelection(
            row=self.row,
            column=self.column,
            blade_offset=self.blade_offset_mm,
            overcut=self.overcut_mm,
        )


def linear_sweep_values(
    min_value: float,
    max_value: float,
    count: int = 25,
) -> tuple[float, ...]:
    """Return an inclusive, deterministic linear sweep."""
    minimum = float(min_value)
    maximum = float(max_value)
    if not isfinite(minimum) or not isfinite(maximum):
        raise ValueError("Sweep limits must be finite")
    if minimum < 0 or maximum < 0:
        raise ValueError("Sweep limits cannot be negative")
    if minimum > maximum:
        raise ValueError("Sweep minimum cannot exceed maximum")
    if count <= 0:
        raise ValueError("Sweep count must be greater than zero")
    if count == 1:
        return (round(minimum, 6),)
    step = (maximum - minimum) / (count - 1)
    return tuple(
        round(minimum + index * step, 6)
        for index in range(count)
    )


def sweep_cells(
    values: tuple[float, ...],
    *,
    sweep: str,
    fixed_value: float,
    columns: int = 5,
) -> tuple[CalibrationCell, ...]:
    """Map a one-dimensional sweep into row-major calibration cells."""
    if columns <= 0:
        raise ValueError("Column count must be greater than zero")
    if sweep not in {"blade_offset", "overcut"}:
        raise ValueError(f"Unsupported calibration sweep: {sweep}")
    fixed = float(fixed_value)
    if not isfinite(fixed) or fixed < 0:
        raise ValueError("Fixed calibration value must be finite and non-negative")
    cells = []
    for index, value in enumerate(values):
        row, column = divmod(index, columns)
        cells.append(
            CalibrationCell(
                row=row,
                column=column,
                blade_offset_mm=float(value) if sweep == "blade_offset" else fixed,
                overcut_mm=float(value) if sweep == "overcut" else fixed,
            )
        )
    return tuple(cells)


def calculate_scale(
    measured_mm: float,
    expected_mm: float = EXPECTED_SIZE_MM,
) -> float:
    """Return Inkcut's scale multiplier for an expected/measured dimension."""
    measured = float(measured_mm)
    expected = float(expected_mm)
    if measured <= 0:
        raise ValueError("Measured size must be greater than zero")
    if expected <= 0:
        raise ValueError("Expected size must be greater than zero")
    return expected / measured


def scale_percent(scale: float) -> float:
    return float(scale) * 100.0


def combine_scale(applied_scale: float, measured_mm: float) -> float:
    """Combine an already-applied scale with a measured residual correction."""
    return float(applied_scale) * calculate_scale(measured_mm)


def refined_values(
    center: float,
    step: float,
    *,
    minimum: float = MIN_CALIBRATION_MM,
    maximum: float = MAX_CALIBRATION_MM,
) -> tuple[float, ...]:
    """Return five evenly spaced values around a center, inside the bounds.

    Near a bound the window slides inward instead of clamping, so the five
    values stay distinct (center 0.00, step 0.01 gives 0.00 ... 0.04, not
    0.00, 0.00, 0.00, 0.01, 0.02). Values are only clamped, and may repeat,
    when the bounds are narrower than the window itself.
    """
    if step <= 0:
        raise ValueError("Refinement step must be greater than zero")
    if minimum > maximum:
        raise ValueError("Minimum cannot exceed maximum")
    span = 2 * REFINEMENT_RADIUS * step
    start = center - REFINEMENT_RADIUS * step
    if start < minimum:
        start = minimum
    if start + span > maximum:
        start = maximum - span
    return tuple(
        round(
            max(minimum, min(maximum, start + index * step)),
            6,
        )
        for index in range(2 * REFINEMENT_RADIUS + 1)
    )


def resolve_cell(
    row: int,
    column: int,
    blade_offsets: tuple[float, ...],
    overcuts: tuple[float, ...],
) -> CalibrationSelection:
    if not 0 <= row < len(blade_offsets):
        raise ValueError(f"Invalid calibration row: {row}")
    if not 0 <= column < len(overcuts):
        raise ValueError(f"Invalid calibration column: {column}")
    return CalibrationSelection(
        row=row,
        column=column,
        blade_offset=float(blade_offsets[row]),
        overcut=float(overcuts[column]),
    )
