"""Persisted calibration profiles attached to Inkcut's device plugin."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from atom.api import Bool, Enum, Float, List, Str

from inkcut.core.api import Model


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class CalibrationProfile(Model):
    """Calibration values for one machine, tool, and material combination."""

    profile_id = Str().tag(config=True)
    name = Str().tag(config=True)
    machine_model = Str().tag(config=True)
    tool_type = Enum("blade", "pen", "other").tag(config=True)
    material = Str().tag(config=True)
    blade_type_or_notes = Str().tag(config=True)
    blade_offset_enabled = Bool().tag(config=True)
    blade_offset_mm = Float().tag(config=True)
    overcut_enabled = Bool().tag(config=True)
    overcut_mm = Float().tag(config=True)
    x_scale = Float(1.0).tag(config=True)
    y_scale = Float(1.0).tag(config=True)
    notes = Str().tag(config=True)
    created_at = Str().tag(config=True)
    updated_at = Str().tag(config=True)
    last_calibrated_at = Str().tag(config=True)

    def _default_profile_id(self):
        return uuid4().hex

    def _default_created_at(self):
        return utc_timestamp()

    def _default_updated_at(self):
        return self.created_at

    def reset_values(self) -> None:
        self.blade_offset_enabled = False
        self.blade_offset_mm = 0.0
        self.overcut_enabled = False
        self.overcut_mm = 0.0
        self.x_scale = 1.0
        self.y_scale = 1.0
        self.last_calibrated_at = ""
        self.updated_at = utc_timestamp()


class CalibrationSettings(Model):
    """Profile collection saved through Inkcut's device configuration.

    The legacy scalar fields remain for compatibility with settings written by
    the earlier two-cut wizard. New code reads and writes profiles.
    """

    profiles = List(CalibrationProfile).tag(config=True)
    active_profile_id = Str().tag(config=True)

    blade_offset = Float().tag(config=True)
    overcut = Float().tag(config=True)
    x_scale = Float(1.0).tag(config=True)
    y_scale = Float(1.0).tag(config=True)

    def active_profile(self) -> CalibrationProfile | None:
        return next(
            (
                profile
                for profile in self.profiles
                if profile.profile_id == self.active_profile_id
            ),
            None,
        )

    def ensure_active_profile(
        self,
        machine_model: str = "",
    ) -> CalibrationProfile:
        profile = self.active_profile()
        if profile is not None:
            return profile

        profile = CalibrationProfile(
            name="Default",
            machine_model=machine_model,
            tool_type="blade",
            blade_offset_enabled=self.blade_offset > 0,
            blade_offset_mm=self.blade_offset,
            overcut_enabled=self.overcut > 0,
            overcut_mm=self.overcut,
            x_scale=self.x_scale,
            y_scale=self.y_scale,
        )
        self.profiles.append(profile)
        self.active_profile_id = profile.profile_id
        return profile

    def add_profile(self, profile: CalibrationProfile) -> CalibrationProfile:
        if any(item.profile_id == profile.profile_id for item in self.profiles):
            profile.profile_id = uuid4().hex
        self.profiles.append(profile)
        self.active_profile_id = profile.profile_id
        return profile

    def set_active(self, profile: CalibrationProfile) -> None:
        if profile not in self.profiles:
            self.profiles.append(profile)
        self.active_profile_id = profile.profile_id

    def sync_legacy_values(self, profile: CalibrationProfile) -> None:
        """Keep older consumers compatible while profiles become canonical."""
        self.blade_offset = profile.blade_offset_mm
        self.overcut = profile.overcut_mm
        self.x_scale = profile.x_scale
        self.y_scale = profile.y_scale

    # TODO(calibration-profile-ui): expose this active profile in the future
    # device sidebar / Configure Device > General profile selector.
