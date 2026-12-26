# Inkcut Calibration Wizard

Choose:

```text
Device > Calibrate...
```

The wizard calibrates scale, blade offset, and overcut with three test cuts.
Each cut is generated and opened automatically. Sending remains under user
control through Inkcut's normal send and approval workflow.

## Coordinates and measurements

Calibration uses normal SVG and Inkcut preview coordinates:

- X = horizontal width
- Y = vertical height

Enter the measured **width** and **height** of the 100 mm outer box. Width maps
to `x_scale`; height maps to `y_scale`. The artwork is not rotated and the
axes are never swapped to represent cutter motors.

```text
x_scale correction = 100 / measured_width_mm
y_scale correction = 100 / measured_height_mm
```

For example, a measured width of `101.50 mm` gives an X correction of
`98.52%`.

## Calibration profiles

The first page selects an existing profile or creates one. A profile records:

- profile name and machine/model
- Blade, Pen, or Other tool type
- material and blade/tool notes
- whether blade offset and overcut are enabled and their values
- X and Y scale
- notes and creation/update/calibration timestamps

`Reset Active Profile` clears blade offset, overcut, X scale, and Y scale to
their defaults. Use it after changing the blade, material, or tool.

Pen profiles skip blade offset and overcut selection pages. Their three cuts
verify and refine scale only.

## Cut 1: coarse blade offset and scale

Cut 1 contains:

- a 100 mm × 100 mm outer measurement box
- a 5×5 grid of 18 mm × 18 mm cells
- one centered bold outlined V per cell

All 25 cells sweep Blade Offset in row-major order. The top-left cell is the
minimum and the bottom-right cell is the maximum. Defaults are:

- Blade Offset Min: `0.00 mm`
- Blade Offset Max: `0.50 mm`
- Fixed Overcut: `0.05 mm`

The 25 values are evenly spaced and inclusive. The wizard labels each cell
with its assigned value. These three parameters are editable; changing one
invalidates the old generated cut until `Regenerate Cut` is used. Measure the
outer box width and height, then select the V with the most even legs and
cleanest inside point.

## Cut 2: overcut sweep and scale verification

Cut 2 applies the Cut 1 X/Y correction and fixes Blade Offset at the exact
selected Cut 1 cell value. All 25 cells sweep Overcut in row-major order from
the editable minimum to maximum. Defaults are:

- Overcut Min: `0.00 mm`
- Overcut Max: `1.00 mm`

The values are evenly spaced and inclusive. Changing either limit invalidates
the old generated cut until `Regenerate Cut` is used.

Each cell has one small closed diamond. Weed the grid and select the cell where
the surrounding vinyl releases most smoothly while the detail remains
attached. Overcut is primarily a weeding/release setting, not a V-symmetry
setting.

Measure width and height again. Since Cut 1 scale was already applied:

```text
combined_x_scale = cut1_x_scale × (100 / cut2_measured_width)
combined_y_scale = cut1_y_scale × (100 / cut2_measured_height)
```

## Cut 3: fine tune and verification

Cut 3 applies the combined Cut 2 scale. It uses a fine 5×5 matrix around the
selected Blade Offset and Overcut:

- Blade Offset rows: selected value ± `0.01 mm` steps
- Overcut columns: selected value ± `0.02 mm` steps
- values are clamped to `0.00–1.00 mm`

Each cell contains one compact V and one small closure diamond. Select the best
balance of V symmetry, corner closure, and easy weeding. Measure the outer box
one final time:

```text
final_x_scale = combined_x_scale × (100 / cut3_measured_width)
final_y_scale = combined_y_scale × (100 / cut3_measured_height)
```

## Saving

The completion page offers:

- Save to Active Profile
- Save as New Profile
- Apply for This Session Only

Saved blade profiles enable or update Inkcut's Blade Offset and Overcut
filters. Pen profiles disable those filters. X/Y scale is stored in the
profile and copied to Inkcut's persisted device output scale:

```text
device.config.scale[0] = profile.x_scale  # horizontal width / X
device.config.scale[1] = profile.y_scale  # vertical height / Y
```

This transform applies to ordinary SVG jobs before Blade Offset and Overcut
processing and before HPGL output. For example, a profile scale near `0.98969`
corrects a nominal 6.000-inch job that previously cut near 6.0625 inches.
Inkcut restores the active profile's scale into the current device when the
device plugin starts.

Calibration SVG geometry already contains the scale for its pass. While a
wizard calibration cut is sent, the controller temporarily uses a neutral
`[1.0, 1.0]` device scale and temporarily excludes Blade Offset and Overcut,
then restores all ordinary-job settings after the send completes.

The active profile is stored on the device plugin. A future device sidebar or
Configure Device profile selector can reuse the same settings model.

## Generated files

The workflow generates only:

```text
calibration-svg/calibrate-cut1.svg
calibration-svg/calibrate-cut2.svg
calibration-svg/calibrate-cut3.svg
calibration-hpgl/calibrate-cut1.hpgl
calibration-hpgl/calibrate-cut2.hpgl
calibration-hpgl/calibrate-cut3.hpgl
```

Starting Cut 1 removes stale calibration SVG and HPGL files. Cuttable SVGs use
millimetres, contain no SVG text nodes, and keep standard graphics orientation.
Per-cell Blade Offset and Overcut compensation is baked into geometry before
HPGL emission. The wizard temporarily excludes ordinary device calibration
transforms when sending calibration cuts, then restores them afterward.

## Architecture

- `calibration.py`: deterministic SVG/HPGL generation for all three cuts
  (the Qt/Inkcut parts: blade-offset and overcut filters, SVG preview)
- `calibration_geometry.py`: pure grid, V, diamond and HPGL text helpers
  (no Qt or Inkcut imports)
- `calibration_math.py`: scale, refinement, and cell-selection calculations

The pure modules (`calibration_math.py`, `calibration_geometry.py`,
`calibration_state.py`) have unit tests that need no Qt and no Inkcut:

```bash
python3 -m unittest discover -s tests -v
```

See [calibration-audit.md](calibration-audit.md) for the 2026-12 audit of
this wizard: what works, what does not reach ordinary jobs, and what is
half-finished.
- `calibration_state.py`: per-cut and session state
- `calibration_settings.py`: persisted profiles and active-profile state
- `calibration_controller.py`: generation, send, filters, profiles, and save
- `calibration_wizard.py`: Qt workflow pages
