"""Pure calibration calculations shared by the wizard and tests."""

from __future__ import annotations

from dataclasses import dataclass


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
    """Return five deterministic values around a center, clamped to bounds."""
    if step <= 0:
        raise ValueError("Refinement step must be greater than zero")
    if minimum > maximum:
        raise ValueError("Minimum cannot exceed maximum")
    return tuple(
        round(
            max(minimum, min(maximum, center + delta * step)),
            4,
        )
        for delta in range(-REFINEMENT_RADIUS, REFINEMENT_RADIUS + 1)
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
