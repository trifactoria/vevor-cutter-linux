# Inkcut patch sources

The `device/calibration*.py` modules are copied into the Inkcut virtualenv by
`scripts/patch-inkcut-calibration.sh`. Keep these sources authoritative;
`.venv-inkcut/` is recreated by `scripts/setup-inkcut.sh`.

The patch adds the profile-aware three-cut `Device > Calibrate...` workflow
without changing Inkcut's normal job submission pipeline.
