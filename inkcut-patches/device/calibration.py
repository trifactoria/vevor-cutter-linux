"""Deterministic coarse and refined calibration cut generation."""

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

# Compatibility aliases used by existing scripts and checks.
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
    """Map preview geometry to Inkcut output axes with calibration scaling.

    Inkcut X is material feed and therefore scales vertical preview geometry.
    Inkcut Y is carriage travel and therefore scales horizontal geometry.
    """
    horizontal_mm = x_mm * applied_y_scale
    vertical_mm = (SIZE_MM - y_mm) * applied_x_scale
    return _mm_to_px(horizontal_mm), _mm_to_px(vertical_mm)


def _svg_point_from_output_px(
    x_px: float,
    y_px: float,
    applied_x_scale: float,
) -> tuple[float, float]:
    return (
        QtSvgDoc.convertToUnit(x_px, "mm"),
        SIZE_MM * applied_x_scale - QtSvgDoc.convertToUnit(y_px, "mm"),
    )


def _v_path_for_cell(
    row: int,
    column: int,
    applied_x_scale: float,
    applied_y_scale: float,
) -> QPainterPath:
    cell_x = GRID_MARGIN_MM + column * CELL_SIZE_MM
    cell_y = GRID_MARGIN_MM + row * CELL_SIZE_MM
    scale = V_HEIGHT_MM / V_GLYPH_HEIGHT
    width = V_GLYPH_WIDTH * scale
    x = cell_x + (CELL_SIZE_MM - width) / 2.0
    y = cell_y + (CELL_SIZE_MM - V_HEIGHT_MM) / 2.0

    path = QPainterPath()
    for index, (glyph_x, glyph_y) in enumerate(V_GLYPH):
        point = _output_point_from_svg_mm(
            x + glyph_x * scale,
            y + glyph_y * scale,
            applied_x_scale,
            applied_y_scale,
        )
        if index == 0:
            path.moveTo(*point)
        else:
            path.lineTo(*point)
    path.closeSubpath()
    return path


def _preprocess_v(
    row: int,
    column: int,
    blade_offset_mm: float,
    overcut_mm: float,
    applied_x_scale: float,
    applied_y_scale: float,
) -> list[list[tuple[float, float]]]:
    """Scale the blade-tip outline, apply overcut, then compensate offset."""
    identity = QTransform.fromScale(1, 1)
    tip_path = _v_path_for_cell(
        row,
        column,
        applied_x_scale,
        applied_y_scale,
    )
    tip_polygons = list(tip_path.toSubpathPolygons(identity))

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

    # Inkcut X is vertical/material feed; Inkcut Y is horizontal/carriage.
    svg_paths.extend(
        [
            (
                "x-axis-marker",
                [
                    (96.2, 48.5), (97.0, 48.5), (97.7, 49.6),
                    (98.4, 48.5), (99.2, 48.5), (98.1, 50.0),
                    (99.2, 51.5), (98.4, 51.5), (97.7, 50.4),
                    (97.0, 51.5), (96.2, 51.5), (97.3, 50.0),
                    (96.2, 48.5),
                ],
            ),
            (
                "y-axis-marker",
                [
                    (48.5, 0.8), (49.4, 0.8), (50.0, 1.9),
                    (50.6, 0.8), (51.5, 0.8), (50.4, 2.6),
                    (50.4, 3.8), (49.6, 3.8), (49.6, 2.6),
                    (48.5, 0.8),
                ],
            ),
        ]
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
            polygons = _preprocess_v(
                row,
                column,
                blade_offset,
                overcut,
                applied_x_scale,
                applied_y_scale,
            )
            for polygon_index, points in enumerate(polygons):
                suffix = f"-{polygon_index + 1}" if len(polygons) > 1 else ""
                paths.append(
                    {
                        "id": f"cell-r{row + 1}-c{column + 1}-v{suffix}",
                        "points": points,
                        "kind": "cell",
                        "row": row,
                        "column": column,
                        "blade_offset_mm": blade_offset,
                        "overcut_mm": overcut,
                    }
                )
    return paths


def _svg_path_data(
    points: list[tuple[float, float]],
    applied_x_scale: float,
) -> str:
    svg_points = [
        _svg_point_from_output_px(x, y, applied_x_scale)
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
) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="{SVG_NS}" version="1.1" width="100mm" height="100mm" '
            f'viewBox="0 0 100 100" data-cut-number="{pass_number}" '
            f'data-applied-x-scale="{applied_x_scale:.8f}" '
            f'data-applied-y-scale="{applied_y_scale:.8f}">'
        ),
        "  <!-- Inkcut X = material feed/vertical; Y = carriage/horizontal. -->",
        "  <!-- Rows map to blade offset; columns map to overcut. -->",
        '  <g fill="none" stroke="#000000" stroke-width="0.2">',
    ]
    for item in paths:
        if item["kind"] == "cell":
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
        else:
            metadata = ""
        lines.append(
            f'    <path id="{item["id"]}"{metadata} '
            f'd="{_svg_path_data(item["points"], applied_x_scale)}"/>'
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
) -> list[str]:
    lines = [
        f"Calibration cut {pass_number}",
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
        raise ValueError("Calibration SVG must contain exactly 25 V cells")


def generate_calibration_cut(
    repo_root: Path | str,
    *,
    pass_number: int,
    offset_values: tuple[float, ...],
    overcut_values: tuple[float, ...],
    applied_x_scale: float = 1.0,
    applied_y_scale: float = 1.0,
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
    )
    svg_path = svg_dir / f"calibrate-cut{pass_number}.svg"
    hpgl_path = hpgl_dir / f"calibrate-cut{pass_number}.hpgl"
    svg_path.write_text(
        _build_svg(
            paths,
            pass_number,
            applied_x_scale,
            applied_y_scale,
        ),
        encoding="utf-8",
    )
    hpgl_path.write_text(_build_hpgl(paths), encoding="ascii")
    _validate_svg(svg_path)

    for line in _mapping_lines(pass_number, offset_values, overcut_values):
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
        overcut_values=COARSE_OVERCUTS_MM,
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
    offsets = refined_values(blade_offset, OFFSET_REFINEMENT_STEP_MM)
    overcuts = refined_values(overcut, OVERCUT_REFINEMENT_STEP_MM)
    svg_path, hpgl_path = generate_calibration_cut(
        repo_root,
        pass_number=2,
        offset_values=offsets,
        overcut_values=overcuts,
        applied_x_scale=x_scale,
        applied_y_scale=y_scale,
    )
    return svg_path, hpgl_path, offsets, overcuts


# Compatibility entry point retained for the existing generator script.
generate_phase1 = generate_coarse_calibration


def run_phase1(workbench, repo_root: Path | str) -> tuple[Path, Path]:
    svg_path, hpgl_path = generate_coarse_calibration(repo_root)
    workbench.get_plugin("inkcut.job").open_document(str(svg_path))
    return svg_path, hpgl_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate coarse calibration.")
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
