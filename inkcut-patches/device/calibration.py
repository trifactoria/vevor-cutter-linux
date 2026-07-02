"""Deterministic three-cut calibration geometry and HPGL generation."""

from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

from enaml.qt.QtGui import QPainterPath, QTransform

from inkcut.core.svg import QtSvgDoc
from inkcut.core.utils import from_unit, log
from inkcut.device.filters.blade_offset import BladeOffsetFilter
from inkcut.device.filters.overcut import OvercutFilter

from .calibration_math import (
    OFFSET_REFINEMENT_STEP_MM,
    OVERCUT_REFINEMENT_STEP_MM,
    refined_values,
)


SIZE_MM = 100.0
GRID_MARGIN_MM = 5.0
CELL_SIZE_MM = 18.0
GRID_SIZE = 5
V_HEIGHT_MM = 11.5
SVG_NS = "http://www.w3.org/2000/svg"

COARSE_OFFSETS_MM = (0.15, 0.20, 0.25, 0.30, 0.35)
COARSE_OVERCUTS_MM = (0.00, 0.10, 0.20, 0.30, 0.40)
CONSERVATIVE_OVERCUT_MM = 0.05

# Compatibility aliases used by scripts and older checks.
BLADE_OFFSETS_MM = COARSE_OFFSETS_MM
OVERCUTS_MM = COARSE_OVERCUTS_MM

# Hardcoded DejaVu Sans Bold V outline. No runtime font conversion occurs.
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

# Inkcut's HPGLProtocol uses 1021 plotter units per 90 internal pixels.
HPGL_UNITS_PER_PIXEL = 1021.0 / 90.0


def _number(value: float) -> str:
    if abs(value) < 0.0000005:
        value = 0.0
    return f"{value:.5f}".rstrip("0").rstrip(".")


def _mm_to_px(value: float) -> float:
    return from_unit(value, "mm")


def _output_point_from_svg_mm(
    x_mm: float,
    y_mm: float,
    applied_x_scale: float,
    applied_y_scale: float,
) -> tuple[float, float]:
    """Map normal SVG coordinates to Inkcut output coordinates.

    X remains horizontal/width and receives x_scale. Y remains
    vertical/height and receives y_scale. The Y subtraction only converts
    SVG's top-left origin to Inkcut's output origin; it does not swap axes.
    """
    horizontal_mm = x_mm * applied_x_scale
    vertical_mm = (SIZE_MM - y_mm) * applied_y_scale
    return _mm_to_px(horizontal_mm), _mm_to_px(vertical_mm)


def _svg_point_from_output_px(
    x_px: float,
    y_px: float,
    applied_y_scale: float,
) -> tuple[float, float]:
    return (
        QtSvgDoc.convertToUnit(x_px, "mm"),
        SIZE_MM * applied_y_scale - QtSvgDoc.convertToUnit(y_px, "mm"),
    )


def _polygon_path(
    points_mm: tuple[tuple[float, float], ...],
    applied_x_scale: float,
    applied_y_scale: float,
) -> QPainterPath:
    path = QPainterPath()
    for index, (x_mm, y_mm) in enumerate(points_mm):
        point = _output_point_from_svg_mm(
            x_mm,
            y_mm,
            applied_x_scale,
            applied_y_scale,
        )
        if index == 0:
            path.moveTo(*point)
        else:
            path.lineTo(*point)
    path.closeSubpath()
    return path


def _v_points_for_cell(
    row: int,
    column: int,
    *,
    height_mm: float = V_HEIGHT_MM,
    x_shift_mm: float = 0.0,
) -> tuple[tuple[float, float], ...]:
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


def _diamond_points_for_cell(
    row: int,
    column: int,
    *,
    size_mm: float,
    x_shift_mm: float = 0.0,
) -> tuple[tuple[float, float], ...]:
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


def _cell_shapes(
    row: int,
    column: int,
    shape_kind: str,
) -> tuple[tuple[tuple[float, float], ...], ...]:
    if shape_kind == "v":
        return (_v_points_for_cell(row, column),)
    if shape_kind in {"closure", "scale"}:
        return (_diamond_points_for_cell(row, column, size_mm=6.0),)
    if shape_kind == "fine":
        return (
            _v_points_for_cell(
                row,
                column,
                height_mm=9.5,
                x_shift_mm=-2.2,
            ),
            _diamond_points_for_cell(
                row,
                column,
                size_mm=3.2,
                x_shift_mm=5.2,
            ),
        )
    raise ValueError(f"Unsupported calibration shape: {shape_kind}")


def _preprocess_shape(
    points_mm: tuple[tuple[float, float], ...],
    blade_offset_mm: float,
    overcut_mm: float,
    applied_x_scale: float,
    applied_y_scale: float,
    *,
    compensate_blade: bool,
) -> list[list[tuple[float, float]]]:
    """Scale a tip path, then apply the selected per-cell cutter filters."""
    identity = QTransform.fromScale(1, 1)
    tip_path = _polygon_path(
        points_mm,
        applied_x_scale,
        applied_y_scale,
    )
    tip_polygons = list(tip_path.toSubpathPolygons(identity))
    if not compensate_blade:
        return [
            [(point.x(), point.y()) for point in polygon]
            for polygon in tip_polygons
        ]

    overcut_filter = OvercutFilter()
    overcut_filter.config.overcut = _mm_to_px(overcut_mm)
    tip_polygons = overcut_filter.apply_to_polypath(tip_polygons)

    extended_tip_path = QPainterPath()
    for polygon in tip_polygons:
        for index, point in enumerate(polygon):
            if index == 0:
                extended_tip_path.moveTo(point)
            else:
                extended_tip_path.lineTo(point)

    blade_filter = BladeOffsetFilter()
    blade_filter.config.offset = _mm_to_px(blade_offset_mm)
    blade_filter.config.cutoff = 5.0
    job = SimpleNamespace(config=SimpleNamespace(quality_factor=1.0))
    holder_path = blade_filter.apply_to_model(extended_tip_path, job)
    return [
        [(point.x(), point.y()) for point in polygon]
        for polygon in holder_path.toSubpathPolygons(identity)
    ]


def _raw_output_paths(
    applied_x_scale: float,
    applied_y_scale: float,
) -> list[tuple[str, list[tuple[float, float]]]]:
    svg_paths: list[tuple[str, list[tuple[float, float]]]] = [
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
    return [
        (
            path_id,
            [
                _output_point_from_svg_mm(
                    x,
                    y,
                    applied_x_scale,
                    applied_y_scale,
                )
                for x, y in points
            ],
        )
        for path_id, points in svg_paths
    ]


def _calibration_paths(
    offset_values: tuple[float, ...],
    overcut_values: tuple[float, ...],
    applied_x_scale: float,
    applied_y_scale: float,
    *,
    shape_kind: str,
    compensate_blade: bool,
) -> list[dict[str, object]]:
    if len(offset_values) != GRID_SIZE or len(overcut_values) != GRID_SIZE:
        raise ValueError("Calibration cuts require five offset and overcut values")

    paths: list[dict[str, object]] = [
        {"id": path_id, "points": points, "kind": "reference"}
        for path_id, points in _raw_output_paths(
            applied_x_scale,
            applied_y_scale,
        )
    ]
    for row, blade_offset in enumerate(offset_values):
        for column, overcut in enumerate(overcut_values):
            for shape_index, shape_points in enumerate(
                _cell_shapes(row, column, shape_kind)
            ):
                polygons = _preprocess_shape(
                    shape_points,
                    blade_offset,
                    overcut,
                    applied_x_scale,
                    applied_y_scale,
                    compensate_blade=compensate_blade,
                )
                for polygon_index, points in enumerate(polygons):
                    paths.append(
                        {
                            "id": (
                                f"cell-r{row + 1}-c{column + 1}-"
                                f"{shape_kind}-{shape_index + 1}-"
                                f"{polygon_index + 1}"
                            ),
                            "points": points,
                            "kind": "cell",
                            "primary": shape_index == 0 and polygon_index == 0,
                            "row": row,
                            "column": column,
                            "blade_offset_mm": blade_offset,
                            "overcut_mm": overcut,
                        }
                    )
    return paths


def _svg_path_data(
    points: list[tuple[float, float]],
    applied_y_scale: float,
) -> str:
    svg_points = [
        _svg_point_from_output_px(x, y, applied_y_scale)
        for x, y in points
    ]
    commands = [
        f"M {_number(svg_points[0][0])} {_number(svg_points[0][1])}"
    ]
    commands.extend(
        f"L {_number(x)} {_number(y)}" for x, y in svg_points[1:]
    )
    return " ".join(commands)


def _build_svg(
    paths: list[dict[str, object]],
    pass_number: int,
    applied_x_scale: float,
    applied_y_scale: float,
    shape_kind: str,
) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="{SVG_NS}" version="1.1" width="100mm" height="100mm" '
            f'viewBox="0 0 100 100" data-cut-number="{pass_number}" '
            f'data-shape-kind="{shape_kind}" '
            f'data-applied-x-scale="{applied_x_scale:.8f}" '
            f'data-applied-y-scale="{applied_y_scale:.8f}">'
        ),
        "  <!-- Standard SVG coordinates: X is width; Y is height. -->",
        "  <!-- Per-cell values are baked into geometry before HPGL output. -->",
        '  <g fill="none" stroke="#000000" stroke-width="0.2">',
    ]
    for item in paths:
        metadata = ""
        if item["kind"] == "cell" and item["primary"]:
            lines.append(
                "    <!-- row {row}: blade_offset_mm={blade:.2f}; "
                "column {column}: overcut_mm={overcut:.2f} -->".format(
                    row=int(item["row"]) + 1,
                    blade=float(item["blade_offset_mm"]),
                    column=int(item["column"]) + 1,
                    overcut=float(item["overcut_mm"]),
                )
            )
            metadata = (
                f' data-row="{int(item["row"]) + 1}"'
                f' data-column="{int(item["column"]) + 1}"'
                f' data-blade-offset-mm="{float(item["blade_offset_mm"]):.2f}"'
                f' data-overcut-mm="{float(item["overcut_mm"]):.2f}"'
            )
        lines.append(
            f'    <path id="{item["id"]}"{metadata} '
            f'd="{_svg_path_data(item["points"], applied_y_scale)}"/>'
        )
    lines.extend(["  </g>", "</svg>", ""])
    return "\n".join(lines)


def _hpgl_coordinate(value_px: float) -> int:
    return max(0, int(value_px * HPGL_UNITS_PER_PIXEL))


def _build_hpgl(paths: list[dict[str, object]]) -> str:
    commands = ["IN;", "SP1;"]
    for item in paths:
        points = item["points"]
        if not points:
            continue
        x, y = points[0]
        commands.append(f"PU{_hpgl_coordinate(x)},{_hpgl_coordinate(y)};")
        for x, y in points[1:]:
            commands.append(f"PD{_hpgl_coordinate(x)},{_hpgl_coordinate(y)};")
    commands.extend(["PU0,0;", "SP0;", ""])
    return "\n".join(commands)


def _mapping_lines(
    pass_number: int,
    offset_values: tuple[float, ...],
    overcut_values: tuple[float, ...],
    shape_kind: str,
) -> list[str]:
    lines = [
        f"Calibration cut {pass_number}: {shape_kind}",
        "  rows (top to bottom) = blade offset",
    ]
    for index, value in enumerate(offset_values, start=1):
        lines.append(f"    row {index}: {value:.2f} mm")
    lines.append("  columns (left to right) = overcut")
    for index, value in enumerate(overcut_values, start=1):
        lines.append(f"    column {index}: {value:.2f} mm")
    return lines


def _validate_svg(path: Path) -> None:
    root = ET.parse(path).getroot()
    if root.get("width") != "100mm" or root.get("height") != "100mm":
        raise ValueError("Calibration SVG canvas must be 100 mm x 100 mm")
    local_names = [element.tag.rsplit("}", 1)[-1] for element in root.iter()]
    if "text" in local_names or "tspan" in local_names:
        raise ValueError("Calibration cut SVG must not contain text nodes")
    if any(name not in {"svg", "g", "path"} for name in local_names):
        raise ValueError("Calibration cut SVG contains unsupported elements")
    cells = [
        element
        for element in root.iter()
        if element.get("data-blade-offset-mm") is not None
    ]
    if len(cells) != GRID_SIZE * GRID_SIZE:
        raise ValueError("Calibration SVG must contain exactly 25 cells")


def generate_calibration_cut(
    repo_root: Path | str,
    *,
    pass_number: int,
    offset_values: tuple[float, ...],
    overcut_values: tuple[float, ...],
    applied_x_scale: float = 1.0,
    applied_y_scale: float = 1.0,
    shape_kind: str = "v",
    compensate_blade: bool = True,
    clean: bool = False,
) -> tuple[Path, Path]:
    root = Path(repo_root).resolve()
    svg_dir = root / "calibration-svg"
    hpgl_dir = root / "calibration-hpgl"
    svg_dir.mkdir(parents=True, exist_ok=True)
    hpgl_dir.mkdir(parents=True, exist_ok=True)
    if clean:
        for stale in svg_dir.glob("*.svg"):
            stale.unlink()
        for stale in hpgl_dir.glob("*.hpgl"):
            stale.unlink()

    paths = _calibration_paths(
        tuple(offset_values),
        tuple(overcut_values),
        applied_x_scale,
        applied_y_scale,
        shape_kind=shape_kind,
        compensate_blade=compensate_blade,
    )
    svg_path = svg_dir / f"calibrate-cut{pass_number}.svg"
    hpgl_path = hpgl_dir / f"calibrate-cut{pass_number}.hpgl"
    svg_path.write_text(
        _build_svg(
            paths,
            pass_number,
            applied_x_scale,
            applied_y_scale,
            shape_kind,
        ),
        encoding="utf-8",
    )
    hpgl_path.write_text(_build_hpgl(paths), encoding="ascii")
    _validate_svg(svg_path)

    for line in _mapping_lines(
        pass_number,
        offset_values,
        overcut_values,
        shape_kind,
    ):
        print(line)
        log.info(line)
    print(f"Generated preview: {svg_path}")
    print(f"Generated preprocessed HPGL: {hpgl_path}")
    log.info("Calibration preview generated: %s", svg_path)
    log.info("Calibration HPGL generated: %s", hpgl_path)
    return svg_path, hpgl_path


def generate_coarse_calibration(repo_root: Path | str) -> tuple[Path, Path]:
    return generate_calibration_cut(
        repo_root,
        pass_number=1,
        offset_values=COARSE_OFFSETS_MM,
        overcut_values=(CONSERVATIVE_OVERCUT_MM,) * GRID_SIZE,
        shape_kind="v",
        clean=True,
    )


def generate_refined_calibration(
    *,
    blade_offset: float,
    overcut: float,
    x_scale: float,
    y_scale: float,
    repo_root: Path | str,
) -> tuple[Path, Path, tuple[float, ...], tuple[float, ...]]:
    """Compatibility wrapper that now creates the third, fine-tune cut."""
    offsets = refined_values(blade_offset, OFFSET_REFINEMENT_STEP_MM)
    overcuts = refined_values(overcut, OVERCUT_REFINEMENT_STEP_MM)
    svg_path, hpgl_path = generate_calibration_cut(
        repo_root,
        pass_number=3,
        offset_values=offsets,
        overcut_values=overcuts,
        applied_x_scale=x_scale,
        applied_y_scale=y_scale,
        shape_kind="fine",
    )
    return svg_path, hpgl_path, offsets, overcuts


generate_phase1 = generate_coarse_calibration


def run_phase1(workbench, repo_root: Path | str) -> tuple[Path, Path]:
    svg_path, hpgl_path = generate_coarse_calibration(repo_root)
    workbench.get_plugin("inkcut.job").open_document(str(svg_path))
    return svg_path, hpgl_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the first calibration cut.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        required=True,
        help="vevor-cutter-linux repository root",
    )
    args = parser.parse_args(argv)
    generate_coarse_calibration(args.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
