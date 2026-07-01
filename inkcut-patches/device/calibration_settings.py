"""Persisted calibration values attached to Inkcut's device plugin."""

from atom.api import Float

from inkcut.core.api import Model


class CalibrationSettings(Model):
    """Values saved through Inkcut's normal plugin configuration state.

    Blade offset and overcut are millimetres. X/Y scale values are multipliers,
    where 0.9852 is displayed as 98.52%.
    """

    blade_offset = Float().tag(config=True)
    overcut = Float().tag(config=True)
    x_scale = Float(1.0).tag(config=True)
    y_scale = Float(1.0).tag(config=True)
