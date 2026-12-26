"""Pure calibration geometry and HPGL text, with no Qt or Inkcut imports.

calibration.py adds the Qt/Inkcut parts (blade offset and overcut
filters, SVG preview). Everything here can be unit-tested with plain
Python; see tests/test_calibration_geometry.py.
"""

from __future__ import annotations

SIZE_MM = 100.0
GRID_MARGIN_MM = 5.0
CELL_SIZE_MM = 18.0
GRID_SIZE = 5
V_HEIGHT_MM = 11.5

# Inkcut's internal unit is the 90 dpi "px". This is the exact constant
# Inkcut 2.1.7 uses for mm (QtSvgItem._uuconv["mm"]), so output matches
# what Inkcut itself would produce.
PX_PER_MM = 3.5433070866

# Inkcut's HPGLProtocol uses 1021 plotter units per 90 internal pixels,
# that is 1021 units per inch, about 40.197 units per mm. Standard HPGL
# is 1016 units per inch (40 per mm), so Inkcut output is about 0.49 %
# larger than nominal on a 40 units/mm machine. The measured-scale
# calibration absorbs this as long as the same constant is used for the
# calibration cuts and for ordinary jobs, which it is.
HPGL_UNITS_PER_PIXEL = 1021.0 / 90.0
HPGL_UNITS_PER_MM = PX_PER_MM * HPGL_UNITS_PER_PIXEL

# Hardcoded DejaVu Sans Bold V outline. No runtime font conversion occurs.
# Points are already in SVG (y-down) orientation: y=0 is the top of the
# two arms, so the V opens toward the top of the sheet.
V_GLYPH = (
    (0.484, 0.0),
    (19.390, 0.0),
    (38.719, 53.8125),
    (58.016, 0.0),
    (76.906, 0.0),
    (49.906, 72.906),
    (27.484, 72.906),
)
V_GLYPH_HEIGHT = 72.906
V_GLYPH_WIDTH = 76.906

Point = tuple[float, float]


def number_text(value: float) -> str:
    """Format a coordinate compactly for SVG path data."""
    if abs(value) < 0.0000005:
        value = 0.0
    return f"{value:.5f}".rstrip("0").rstrip(".")


def mm_to_px(value: float) -> float:
    return value * PX_PER_MM


def px_to_mm(value: float) -> float:
    return value / PX_PER_MM


def output_point_from_svg_mm(
    x_mm: float,
    y_mm: float,
    applied_x_scale: float,
    applied_y_scale: float,
) -> Point:
    """Map normal SVG coordinates to Inkcut output coordinates (px).

    X remains horizontal/width and receives x_scale. Y remains
    vertical/height and receives y_scale. The Y subtraction only converts
    SVG's top-left origin to Inkcut's output origin; it does not swap axes.
    """
    horizontal_mm = x_mm * applied_x_scale
    vertical_mm = (SIZE_MM - y_mm) * applied_y_scale
    return mm_to_px(horizontal_mm), mm_to_px(vertical_mm)


def svg_point_from_output_px(
    x_px: float,
    y_px: float,
    applied_y_scale: float,
) -> Point:
    """Inverse of output_point_from_svg_mm for the preview SVG.

    X is returned in scaled output mm (no x_scale division) so the preview
    shows the box at the size that will be cut.
    """
    return (
        px_to_mm(x_px),
        SIZE_MM * applied_y_scale - px_to_mm(y_px),
    )


def v_points_for_cell(
    row: int,
    column: int,
    *,
    height_mm: float = V_HEIGHT_MM,
    x_shift_mm: float = 0.0,
) -> tuple[Point, ...]:
    cell_x = GRID_MARGIN_MM + column * CELL_SIZE_MM
    cell_y = GRID_MARGIN_MM + row * CELL_SIZE_MM
    scale = height_mm / V_GLYPH_HEIGHT
    width = V_GLYPH_WIDTH * scale
    x = cell_x + (CELL_SIZE_MM - width) / 2.0 + x_shift_mm
    y = cell_y + (CELL_SIZE_MM - height_mm) / 2.0
    return tuple(
        (x + glyph_x * scale, y + glyph_y * scale)
        for glyph_x, glyph_y in V_GLYPH
    )


def diamond_points_for_cell(
    row: int,
    column: int,
    *,
    size_mm: float,
    x_shift_mm: float = 0.0,
) -> tuple[Point, ...]:
    center_x = (
        GRID_MARGIN_MM
        + column * CELL_SIZE_MM
        + CELL_SIZE_MM / 2.0
        + x_shift_mm
    )
    center_y = GRID_MARGIN_MM + row * CELL_SIZE_MM + CELL_SIZE_MM / 2.0
    radius = size_mm / 2.0
    return (
        (center_x, center_y - radius),
        (center_x + radius, center_y),
        (center_x, center_y + radius),
        (center_x - radius, center_y),
    )


def cell_shapes(
    row: int,
    column: int,
    shape_kind: str,
) -> tuple[tuple[Point, ...], ...]:
    if shape_kind == "v":
        return (v_points_for_cell(row, column),)
    if shape_kind in {"closure", "scale"}:
        return (diamond_points_for_cell(row, column, size_mm=6.0),)
    if shape_kind == "fine":
        return (
            v_points_for_cell(
                row,
                column,
                height_mm=9.5,
                x_shift_mm=-2.2,
            ),
            diamond_points_for_cell(
                row,
                column,
                size_mm=3.2,
                x_shift_mm=5.2,
            ),
        )
    raise ValueError(f"Unsupported calibration shape: {shape_kind}")


def reference_paths_mm() -> list[tuple[str, list[Point]]]:
    """The uncompensated 100 mm box, grid border and grid lines, in SVG mm."""
    svg_paths: list[tuple[str, list[Point]]] = [
        (
            "outer-100mm-box",
            [(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)],
        ),
        (
            "grid-border",
            [(5, 5), (95, 5), (95, 95), (5, 95), (5, 5)],
        ),
    ]
    for index in range(1, GRID_SIZE):
        position = GRID_MARGIN_MM + index * CELL_SIZE_MM
        svg_paths.append(
            (f"grid-column-{index}", [(position, 5), (position, 95)])
        )
        svg_paths.append(
            (f"grid-row-{index}", [(5, position), (95, position)])
        )
    return svg_paths


def reference_output_paths(
    applied_x_scale: float,
    applied_y_scale: float,
) -> list[tuple[str, list[Point]]]:
    return [
        (
            path_id,
            [
                output_point_from_svg_mm(
                    x,
                    y,
                    applied_x_scale,
                    applied_y_scale,
                )
                for x, y in points
            ],
        )
        for path_id, points in reference_paths_mm()
    ]


def hpgl_coordinate(value_px: float) -> int:
    """Inkcut-compatible px -> HPGL units: truncate, never below zero."""
    return max(0, int(value_px * HPGL_UNITS_PER_PIXEL))


def build_hpgl(paths: list[dict[str, object]]) -> str:
    commands = ["IN;", "SP1;"]
    for item in paths:
        points = item["points"]
        if not points:
            continue
        x, y = points[0]
        commands.append(f"PU{hpgl_coordinate(x)},{hpgl_coordinate(y)};")
        for x, y in points[1:]:
            commands.append(f"PD{hpgl_coordinate(x)},{hpgl_coordinate(y)};")
    commands.extend(["PU0,0;", "SP0;", ""])
    return "\n".join(commands)


def mapping_lines(
    pass_number: int,
    offset_values: tuple[float, ...],
    overcut_values: tuple[float, ...],
    shape_kind: str,
    cell_values: tuple = (),
) -> list[str]:
    lines = [f"Calibration cut {pass_number}: {shape_kind}"]
    if cell_values:
        lines.append("  cells (row-major, top-left to bottom-right)")
        for cell in cell_values:
            lines.append(
                f"    row {cell.row + 1}, column {cell.column + 1}: "
                f"blade offset {cell.blade_offset_mm:.6f} mm; "
                f"overcut {cell.overcut_mm:.6f} mm"
            )
        return lines
    lines.append("  rows (top to bottom) = blade offset")
    for index, value in enumerate(offset_values, start=1):
        lines.append(f"    row {index}: {value:.2f} mm")
    lines.append("  columns (left to right) = overcut")
    for index, value in enumerate(overcut_values, start=1):
        lines.append(f"    column {index}: {value:.2f} mm")
    return lines
