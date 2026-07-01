# Inkcut Calibration Wizard

Choose:

```text
Device > Calibrate...
```

The wizard calibrates blade offset, overcut, and X/Y scale using two test
cuts. It generates and opens each cut automatically. Sending remains under
user control through Inkcut's normal send and approval workflow.

## Inkcut axis convention

- X = vinyl/material feed, toward or away from the operator, vertical in the
  preview.
- Y = cutter carriage travel, left/right across the machine, horizontal in the
  preview.

X measurements and X scale always refer to material feed. Y measurements and Y
scale always refer to carriage travel.

## Cut 1: coarse calibration

The first cut contains:

- a 100 mm × 100 mm outer box
- a 5×5 grid of 18 mm × 18 mm cells
- one centered bold outlined V per cell
- X and Y vector markers

Rows, top to bottom:

| Row | Blade Offset |
|---:|---:|
| 1 | 0.15 mm |
| 2 | 0.20 mm |
| 3 | 0.25 mm |
| 4 | 0.30 mm |
| 5 | 0.35 mm |

Columns, left to right:

| Column | Overcut |
|---:|---:|
| 1 | 0.00 mm |
| 2 | 0.10 mm |
| 3 | 0.20 mm |
| 4 | 0.30 mm |
| 5 | 0.40 mm |

Measure the outer box and enter:

```text
X correction = 100 / measured X
Y correction = 100 / measured Y
```

Then click the grid cell whose V looked best.

## Cut 2: refined calibration

The second cut uses the selected coarse values as its center:

- Blade Offset step: 0.01 mm
- Overcut step: 0.02 mm
- Both ranges are clamped to 0.00–1.00 mm

For a selected Blade Offset of `0.25 mm`, rows are `0.23`, `0.24`, `0.25`,
`0.26`, and `0.27 mm`.

For a selected Overcut of `0.20 mm`, columns are `0.16`, `0.18`, `0.20`,
`0.22`, and `0.24 mm`.

Cut 1 scale corrections are applied to Cut 2 geometry. With Inkcut's axis
convention, X scales vertical/material-feed geometry and Y scales
horizontal/carriage geometry.

After measuring Cut 2, final scales are:

```text
Final X scale = Cut 1 X correction × (100 / Cut 2 measured X)
Final Y scale = Cut 1 Y correction × (100 / Cut 2 measured Y)
```

Click the best V from Cut 2, review the results, and choose
`Save Calibration`.

## Saving

Saving:

- persists final `blade_offset`, `overcut`, `x_scale`, and `y_scale`
- enables or updates Inkcut's Blade Offset filter
- enables or updates Inkcut's Overcut filter
- stores X/Y scale in the calibration settings model

Inkcut 2.1.7 has no dedicated calibration-scale filter. The clearly named
`apply_xy_scale_to_device_if_supported()` method is the future integration
point for applying stored X/Y scale automatically to ordinary jobs.

## Generated files

The generator keeps only the current two cut files:

```text
calibration-svg/calibrate-cut1.svg
calibration-svg/calibrate-cut2.svg
calibration-hpgl/calibrate-cut1.hpgl
calibration-hpgl/calibrate-cut2.hpgl
```

Each SVG is text-free. Each V is preprocessed with its cell's blade offset and
overcut before HPGL emission. During calibration sends, the wizard temporarily
excludes ordinary Blade Offset and Overcut filters because compensation is
already baked into the calibration paths.

## Architecture

- `calibration.py`: deterministic coarse/refined SVG and HPGL generation
- `calibration_math.py`: scale, refinement, and selection calculations
- `calibration_state.py`: per-cut and session state
- `calibration_settings.py`: persisted Inkcut settings model
- `calibration_controller.py`: generation, send, filter, and save actions
- `calibration_wizard.py`: Qt wizard pages
