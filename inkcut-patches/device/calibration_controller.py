"""Three-cut calibration actions, independent of the Qt UI."""

from __future__ import annotations

from math import isfinite
from pathlib import Path
from uuid import uuid4

from inkcut.core.utils import from_unit, log

from .calibration import (
    COARSE_OFFSETS_MM,
    COARSE_OVERCUTS_MM,
    CONSERVATIVE_OVERCUT_MM,
    GRID_SIZE,
    generate_calibration_cut,
)
from .calibration_math import (
    OFFSET_REFINEMENT_STEP_MM,
    OVERCUT_REFINEMENT_STEP_MM,
    linear_sweep_values,
    refined_values,
    sweep_cells,
)
from .calibration_settings import (
    CalibrationProfile,
    utc_timestamp,
)
from .calibration_state import CalibrationPass, CalibrationSession


CALIBRATION_FILTER_IDS = {"blade-offset", "overcut"}
PROFILE_FIELDS = (
    "name",
    "machine_model",
    "tool_type",
    "material",
    "blade_type_or_notes",
    "notes",
)


def apply_profile_scale_to_device(
    device_plugin,
    x_scale: float,
    y_scale: float,
    *,
    profile_name: str = "",
) -> bool:
    """Apply normal graphics X/Y scale through Inkcut's output transform."""
    x_value = float(x_scale)
    y_value = float(y_scale)
    if (
        not isfinite(x_value)
        or not isfinite(y_value)
        or x_value <= 0
        or y_value <= 0
    ):
        raise ValueError("Calibration scale values must be finite and positive")

    device = getattr(device_plugin, "device", None)
    config = getattr(device, "config", None)
    if config is None or not hasattr(config, "scale"):
        return False

    # Inkcut's Device.init passes this directly to Job.create as [X, Y].
    # X therefore scales horizontal/width geometry; Y scales vertical/height.
    config.scale = [x_value, y_value]
    log.info(
        "Calibration profile scale applied to normal jobs: "
        "profile=%s x_scale=%.8f (width) y_scale=%.8f (height)",
        profile_name or "<active>",
        x_value,
        y_value,
    )
    return True


def restore_active_profile_scale(device_plugin) -> bool:
    """Restore an existing active profile into Inkcut's device output scale."""
    settings = getattr(device_plugin, "calibration", None)
    profile = settings.active_profile() if settings is not None else None
    if profile is None:
        return False
    return apply_profile_scale_to_device(
        device_plugin,
        profile.x_scale,
        profile.y_scale,
        profile_name=profile.name,
    )


def _copy_profile(
    profile: CalibrationProfile,
    *,
    new_identity: bool = False,
) -> CalibrationProfile:
    copy = CalibrationProfile()
    for field in (
        "name",
        "machine_model",
        "tool_type",
        "material",
        "blade_type_or_notes",
        "blade_offset_enabled",
        "blade_offset_mm",
        "overcut_enabled",
        "overcut_mm",
        "x_scale",
        "y_scale",
        "notes",
        "created_at",
        "updated_at",
        "last_calibrated_at",
    ):
        setattr(copy, field, getattr(profile, field))
    copy.profile_id = uuid4().hex if new_identity else profile.profile_id
    if new_identity:
        copy.created_at = utc_timestamp()
    return copy


class CalibrationController:
    def __init__(self, workbench, repo_root: Path | str):
        self.workbench = workbench
        self.repo_root = Path(repo_root).resolve()
        self.device_plugin = workbench.get_plugin("inkcut.device")
        self.settings = self.device_plugin.calibration
        active = self.settings.ensure_active_profile(self._machine_model())
        self.profile = _copy_profile(active)
        self.source_profile_id = active.profile_id
        self.session = CalibrationSession(tool_type=self.profile.tool_type)
        self._reset_session()

    def _machine_model(self) -> str:
        device = getattr(self.device_plugin, "device", None)
        values = []
        declaration = getattr(device, "declaration", None)
        for source in (device, declaration):
            for name in ("manufacturer", "model", "name"):
                value = getattr(source, name, "")
                if value and str(value) not in values:
                    values.append(str(value))
        return " ".join(values)

    @property
    def profiles(self) -> tuple[CalibrationProfile, ...]:
        return tuple(self.settings.profiles)

    @property
    def uses_blade_calibration(self) -> bool:
        return self.profile.tool_type != "pen"

    def configure_profile(
        self,
        profile_id: str | None,
        *,
        name: str,
        tool_type: str,
        material: str,
        blade_type_or_notes: str,
    ) -> CalibrationProfile:
        if profile_id:
            source = next(
                (
                    item
                    for item in self.settings.profiles
                    if item.profile_id == profile_id
                ),
                None,
            )
            if source is None:
                raise ValueError("The selected calibration profile no longer exists")
            profile = _copy_profile(source)
            self.source_profile_id = source.profile_id
        else:
            profile = CalibrationProfile(
                machine_model=self._machine_model(),
                tool_type=tool_type,
            )
            self.source_profile_id = ""

        profile.name = name.strip() or "Untitled Profile"
        profile.tool_type = tool_type
        profile.material = material.strip()
        profile.blade_type_or_notes = blade_type_or_notes.strip()
        profile.updated_at = utc_timestamp()
        self.profile = profile
        self._reset_session()
        return profile

    def reset_active_profile(self, profile_id: str) -> CalibrationProfile:
        profile = next(
            (
                item
                for item in self.settings.profiles
                if item.profile_id == profile_id
            ),
            None,
        )
        if profile is None:
            raise ValueError("Select an existing profile before resetting it")
        profile.reset_values()
        self.settings.set_active(profile)
        self.settings.sync_legacy_values(profile)
        self._remove_calibration_filters()
        self.apply_xy_scale_to_device_if_supported(
            1.0,
            1.0,
            profile_name=profile.name,
        )
        self.device_plugin.save()
        self.profile = _copy_profile(profile)
        self.source_profile_id = profile.profile_id
        self._reset_session()
        return profile

    def _reset_session(self) -> None:
        pen = self.profile.tool_type == "pen"
        offsets = (0.0,) * GRID_SIZE if pen else COARSE_OFFSETS_MM
        overcuts = (0.0,) * GRID_SIZE if pen else (CONSERVATIVE_OVERCUT_MM,)
        cells = (
            ()
            if pen
            else sweep_cells(
                offsets,
                sweep="blade_offset",
                fixed_value=CONSERVATIVE_OVERCUT_MM,
                columns=GRID_SIZE,
            )
        )
        self.session = CalibrationSession(
            tool_type=self.profile.tool_type,
            cuts={
                1: CalibrationPass(
                    pass_number=1,
                    offset_values=offsets,
                    overcut_values=overcuts,
                    shape_kind="scale" if pen else "v",
                    selection_mode="none" if pen else "offset",
                    cell_values=cells,
                )
            },
        )

    def cut(self, pass_number: int) -> CalibrationPass:
        return self.session.cut(pass_number)

    @staticmethod
    def _remove_generated_files(cut: CalibrationPass) -> None:
        for path in (cut.svg_path, cut.hpgl_path):
            if path is not None and path.is_file():
                path.unlink()
        cut.svg_path = None
        cut.hpgl_path = None

    def invalidate_cut(self, pass_number: int) -> None:
        cut = self.session.cuts.get(pass_number)
        if cut is not None:
            self._remove_generated_files(cut)
            cut.measured_x = None
            cut.measured_y = None
            cut.selected_row = None
            cut.selected_col = None
        for later in range(pass_number + 1, 4):
            later_cut = self.session.cuts.pop(later, None)
            if later_cut is not None:
                self._remove_generated_files(later_cut)

    def configure_cut1_sweep(
        self,
        minimum: float,
        maximum: float,
        fixed_overcut: float,
    ) -> CalibrationPass:
        values = linear_sweep_values(minimum, maximum, GRID_SIZE * GRID_SIZE)
        cells = sweep_cells(
            values,
            sweep="blade_offset",
            fixed_value=fixed_overcut,
            columns=GRID_SIZE,
        )
        cut = self.cut(1)
        self.invalidate_cut(1)
        cut.offset_values = values
        cut.overcut_values = (float(fixed_overcut),)
        cut.cell_values = cells
        return cut

    def configure_cut2_sweep(
        self,
        minimum: float,
        maximum: float,
    ) -> CalibrationPass:
        cut = self.cut(2)
        blade_offset = (
            cut.cell_values[0].blade_offset_mm
            if cut.cell_values
            else cut.offset_values[0]
        )
        values = linear_sweep_values(minimum, maximum, GRID_SIZE * GRID_SIZE)
        cells = sweep_cells(
            values,
            sweep="overcut",
            fixed_value=blade_offset,
            columns=GRID_SIZE,
        )
        self.invalidate_cut(2)
        cut.offset_values = (float(blade_offset),)
        cut.overcut_values = values
        cut.cell_values = cells
        return cut

    def _build_overcut_cut(self) -> CalibrationPass:
        coarse = self.cut(1)
        if not coarse.measurements_complete:
            raise ValueError("Cut 1 width and height measurements are required")
        if self.uses_blade_calibration and coarse.selection is None:
            raise ValueError("Select the best V from Cut 1")

        blade_offset = (
            coarse.selection.blade_offset
            if coarse.selection is not None
            else 0.0
        )
        pen = not self.uses_blade_calibration
        overcuts = (0.0,) * GRID_SIZE if pen else COARSE_OVERCUTS_MM
        cells = (
            ()
            if pen
            else sweep_cells(
                overcuts,
                sweep="overcut",
                fixed_value=blade_offset,
                columns=GRID_SIZE,
            )
        )
        cut = CalibrationPass(
            pass_number=2,
            offset_values=(blade_offset,) * GRID_SIZE if pen else (blade_offset,),
            overcut_values=overcuts,
            applied_x_scale=coarse.effective_x_scale,
            applied_y_scale=coarse.effective_y_scale,
            shape_kind="scale" if pen else "closure",
            selection_mode="none" if pen else "overcut",
            cell_values=cells,
        )
        self.session.cuts[2] = cut
        return cut

    def _build_fine_cut(self) -> CalibrationPass:
        overcut_cut = self.cut(2)
        if not overcut_cut.measurements_complete:
            raise ValueError("Cut 2 width and height measurements are required")
        if self.uses_blade_calibration and overcut_cut.selection is None:
            raise ValueError("Select the best-weeding cell from Cut 2")

        pen = not self.uses_blade_calibration
        if pen:
            offsets = (0.0,) * GRID_SIZE
            overcuts = (0.0,) * GRID_SIZE
        else:
            selection = overcut_cut.selection
            offsets = refined_values(
                selection.blade_offset,
                OFFSET_REFINEMENT_STEP_MM,
            )
            overcuts = refined_values(
                selection.overcut,
                OVERCUT_REFINEMENT_STEP_MM,
            )
        cut = CalibrationPass(
            pass_number=3,
            offset_values=offsets,
            overcut_values=overcuts,
            applied_x_scale=overcut_cut.effective_x_scale,
            applied_y_scale=overcut_cut.effective_y_scale,
            shape_kind="scale" if pen else "fine",
            selection_mode="none" if pen else "both",
        )
        self.session.cuts[3] = cut
        return cut

    def prepare_cut(self, pass_number: int) -> CalibrationPass:
        if pass_number == 1:
            cut = self.cut(1)
        elif pass_number == 2:
            cut = self.session.cuts.get(2) or self._build_overcut_cut()
        elif pass_number == 3:
            cut = self.session.cuts.get(3) or self._build_fine_cut()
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
                cell_values=cut.cell_values,
                shape_kind=cut.shape_kind,
                compensate_blade=self.uses_blade_calibration,
                clean=cut.pass_number == 1,
            )
            cut.svg_path = svg_path
            cut.hpgl_path = hpgl_path
            log.info(
                "Calibration cut %d paths: svg=%s hpgl=%s",
                pass_number,
                svg_path,
                hpgl_path,
            )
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
        dimension: str,
        measured_mm: float | None,
    ) -> None:
        cut = self.cut(pass_number)
        value = float(measured_mm) if measured_mm is not None else None
        if value is not None and value <= 0:
            raise ValueError("Measured size must be greater than zero")
        if dimension in {"x", "width"}:
            cut.measured_width = value
        elif dimension in {"y", "height"}:
            cut.measured_height = value
        else:
            raise ValueError(f"Unsupported calibration dimension: {dimension}")
        for later in range(pass_number + 1, 4):
            self.session.cuts.pop(later, None)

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
        for later in range(pass_number + 1, 4):
            self.session.cuts.pop(later, None)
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

        # Calibration SVG paths already contain per-cell blade/overcut and
        # pass-specific X/Y scale compensation. Temporarily bypass the normal
        # device transforms so they are not applied twice.
        original_filters = device.filters[:]
        original_scale = list(device.config.scale)
        device.filters = [
            item
            for item in original_filters
            if self._filter_id(item) not in CALIBRATION_FILTER_IDS
        ]
        device.config.scale = [1.0, 1.0]

        def restore(result):
            device.filters = original_filters
            device.config.scale = original_scale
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

    def _remove_calibration_filters(self) -> None:
        device = self.device_plugin.device
        device.filters = [
            item
            for item in device.filters
            if self._filter_id(item) not in CALIBRATION_FILTER_IDS
        ]

    def apply_xy_scale_to_device_if_supported(
        self,
        x_scale: float,
        y_scale: float,
        *,
        profile_name: str = "",
    ) -> bool:
        """Apply profile scale to Inkcut's persisted normal-job transform."""
        return apply_profile_scale_to_device(
            self.device_plugin,
            x_scale,
            y_scale,
            profile_name=profile_name or self.profile.name,
        )

    def _apply_profile_to_device(
        self,
        profile: CalibrationProfile,
    ) -> None:
        if profile.tool_type == "pen":
            self._remove_calibration_filters()
        else:
            blade_filter = self._ensure_filter("blade-offset")
            blade_filter.config.offset_units = "mm"
            blade_filter.config.offset = from_unit(
                profile.blade_offset_mm,
                "mm",
            )
            overcut_filter = self._ensure_filter("overcut")
            overcut_filter.config.overcut_units = "mm"
            overcut_filter.config.overcut = from_unit(
                profile.overcut_mm,
                "mm",
            )
        self.apply_xy_scale_to_device_if_supported(
            profile.x_scale,
            profile.y_scale,
            profile_name=profile.name,
        )

    def save_calibration(self, mode: str = "active") -> CalibrationProfile:
        if not self.session.complete:
            raise ValueError("All three calibration cuts must be completed")
        if mode not in {"active", "new", "session"}:
            raise ValueError(f"Unsupported calibration save mode: {mode}")

        selection = self.session.final_selection
        profile = _copy_profile(
            self.profile,
            new_identity=mode == "new" or not self.source_profile_id,
        )
        profile.x_scale = self.session.final_x_scale
        profile.y_scale = self.session.final_y_scale
        if profile.tool_type == "pen":
            profile.blade_offset_enabled = False
            profile.blade_offset_mm = 0.0
            profile.overcut_enabled = False
            profile.overcut_mm = 0.0
        else:
            profile.blade_offset_enabled = True
            profile.blade_offset_mm = selection.blade_offset
            profile.overcut_enabled = True
            profile.overcut_mm = selection.overcut
        now = utc_timestamp()
        profile.updated_at = now
        profile.last_calibrated_at = now

        self._apply_profile_to_device(profile)
        if mode != "session":
            if mode == "active" and self.source_profile_id:
                target = next(
                    item
                    for item in self.settings.profiles
                    if item.profile_id == self.source_profile_id
                )
                for field in PROFILE_FIELDS + (
                    "blade_offset_enabled",
                    "blade_offset_mm",
                    "overcut_enabled",
                    "overcut_mm",
                    "x_scale",
                    "y_scale",
                    "created_at",
                    "updated_at",
                    "last_calibrated_at",
                ):
                    setattr(target, field, getattr(profile, field))
                profile = target
                self.settings.set_active(target)
            else:
                self.settings.add_profile(profile)
            self.settings.sync_legacy_values(profile)
            self.device_plugin.save()

        log.info(
            "Calibration applied (%s): profile=%s tool=%s "
            "offset=%.4f mm overcut=%.4f mm x_scale=%.8f y_scale=%.8f",
            mode,
            profile.name,
            profile.tool_type,
            profile.blade_offset_mm,
            profile.overcut_mm,
            profile.x_scale,
            profile.y_scale,
        )
        return profile
