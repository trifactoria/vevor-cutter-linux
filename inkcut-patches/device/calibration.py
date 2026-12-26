"""Deterministic three-cut calibration geometry and HPGL generation."""

from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

from enaml.qt.QtGui import QPainterPath, QTransform

from inkcut.core.utils import log
from inkcut.device.filters.blade_offset import BladeOffsetFilter
from inkcut.device.filters.overcut import OvercutFilter

from .calibration_geometry import (
    CELL_SIZE_MM,
    GRID_MARGIN_MM,
    GRID_SIZE,
    HPGL_UNITS_PER_PIXEL,
    SIZE_MM,
    V_GLYPH,
    V_GLYPH_HEIGHT,
    V_GLYPH_WIDTH,
    V_HEIGHT_MM,
    build_hpgl as _build_hpgl,
    cell_shapes as _cell_shapes,
    diamond_points_for_cell as _diamond_points_for_cell,
    hpgl_coordinate as _hpgl_coordinate,
    mapping_lines as _mapping_lines,
    mm_to_px as _mm_to_px,
    number_text as _number,
    output_point_from_svg_mm as _output_point_from_svg_mm,
    reference_output_paths as _raw_output_paths,
    svg_point_from_output_px as _svg_point_from_output_px,
    v_points_for_cell as _v_points_for_cell,
)
from .calibration_math import (
    CalibrationCell,
    OFFSET_REFINEMENT_STEP_MM,
    OVERCUT_REFINEMENT_STEP_MM,
    linear_sweep_values,
    refined_values,
    sweep_cells,
)


SVG_NS = "http://www.w3.org/2000/svg"

COARSE_OFFSET_MIN_MM = 0.00
COARSE_OFFSET_MAX_MM = 0.50
COARSE_OVERCUT_MIN_MM = 0.00
COARSE_OVERCUT_MAX_MM = 1.00
CONSERVATIVE_OVERCUT_MM = 0.05
COARSE_OFFSETS_MM = linear_sweep_values(
    COARSE_OFFSET_MIN_MM,
    COARSE_OFFSET_MAX_MM,
)
COARSE_OVERCUTS_MM = linear_sweep_values(
    COARSE_OVERCUT_MIN_MM,
    COARSE_OVERCUT_MAX_MM,
)

# Compatibility aliases used by scripts and older checks.
BLADE_OFFSETS_MM = COARSE_OFFSETS_MM
OVERCUTS_MM = COARSE_OVERCUTS_MM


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


def _calibration_paths(
    offset_values: tuple[float, ...],
    overcut_values: tuple[float, ...],
    applied_x_scale: float,
    applied_y_scale: float,
    *,
    cell_values: tuple[CalibrationCell, ...],
    shape_kind: str,
    compensate_blade: bool,
) -> list[dict[str, object]]:
    if cell_values:
        cells = tuple(cell_values)
        expected_positions = {
            (row, column)
            for row in range(GRID_SIZE)
            for column in range(GRID_SIZE)
        }
        actual_positions = {(cell.row, cell.column) for cell in cells}
        if (
            len(cells) != GRID_SIZE * GRID_SIZE
            or actual_positions != expected_positions
        ):
            raise ValueError(
                "Calibration cell metadata must cover each 5x5 cell exactly once"
            )
    else:
        if len(offset_values) != GRID_SIZE or len(overcut_values) != GRID_SIZE:
            raise ValueError(
                "Two-dimensional calibration cuts require five row and "
                "five column values"
            )
        cells = tuple(
            CalibrationCell(
                row=row,
                column=column,
                blade_offset_mm=blade_offset,
                overcut_mm=overcut,
            )
            for row, blade_offset in enumerate(offset_values)
            for column, overcut in enumerate(overcut_values)
        )

    paths: list[dict[str, object]] = [
        {"id": path_id, "points": points, "kind": "reference"}
        for path_id, points in _raw_output_paths(
            applied_x_scale,
            applied_y_scale,
        )
    ]
    for cell in cells:
        for shape_index, shape_points in enumerate(
            _cell_shapes(cell.row, cell.column, shape_kind)
        ):
            polygons = _preprocess_shape(
                shape_points,
                cell.blade_offset_mm,
                cell.overcut_mm,
                applied_x_scale,
                applied_y_scale,
                compensate_blade=compensate_blade,
            )
            for polygon_index, points in enumerate(polygons):
                paths.append(
                    {
                        "id": (
                            f"cell-r{cell.row + 1}-c{cell.column + 1}-"
                            f"{shape_kind}-{shape_index + 1}-"
                            f"{polygon_index + 1}"
                        ),
                        "points": points,
                        "kind": "cell",
                        "primary": shape_index == 0 and polygon_index == 0,
                        "row": cell.row,
                        "column": cell.column,
                        "blade_offset_mm": cell.blade_offset_mm,
                        "overcut_mm": cell.overcut_mm,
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
                "    <!-- row {row}, column {column}: "
                "blade_offset_mm={blade:.6f}; overcut_mm={overcut:.6f} -->".format(
                    row=int(item["row"]) + 1,
                    blade=float(item["blade_offset_mm"]),
                    column=int(item["column"]) + 1,
                    overcut=float(item["overcut_mm"]),
                )
            )
            metadata = (
                f' data-row="{int(item["row"]) + 1}"'
                f' data-column="{int(item["column"]) + 1}"'
                f' data-blade-offset-mm="{float(item["blade_offset_mm"]):.6f}"'
                f' data-overcut-mm="{float(item["overcut_mm"]):.6f}"'
            )
        lines.append(
            f'    <path id="{item["id"]}"{metadata} '
            f'd="{_svg_path_data(item["points"], applied_y_scale)}"/>'
        )
    lines.extend(["  </g>", "</svg>", ""])
    return "\n".join(lines)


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
    cell_values: tuple[CalibrationCell, ...] = (),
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
        cell_values=tuple(cell_values),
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
        tuple(cell_values),
    ):
        print(line)
        log.info(line)
    print(f"Generated preview: {svg_path}")
    print(f"Generated preprocessed HPGL: {hpgl_path}")
    log.info("Calibration preview generated: %s", svg_path)
    log.info("Calibration HPGL generated: %s", hpgl_path)
    return svg_path, hpgl_path


def generate_coarse_calibration(repo_root: Path | str) -> tuple[Path, Path]:
    cells = sweep_cells(
        COARSE_OFFSETS_MM,
        sweep="blade_offset",
        fixed_value=CONSERVATIVE_OVERCUT_MM,
        columns=GRID_SIZE,
    )
    return generate_calibration_cut(
        repo_root,
        pass_number=1,
        offset_values=COARSE_OFFSETS_MM,
        overcut_values=(CONSERVATIVE_OVERCUT_MM,),
        cell_values=cells,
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
