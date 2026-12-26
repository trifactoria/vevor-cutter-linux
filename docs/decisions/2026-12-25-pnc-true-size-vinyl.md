---
id: 2026-12-25-pnc-true-size-vinyl
status: implemented
topic: print-and-cut vinyl true size
prs: [1]
---

# Vinyl jobs cut through a true-size calibration taken from a printed sheet

## Decision

`vevor-pnc` cuts any SVG on vinyl with no marks: the design (real mm, x
right, y down) is placed at an offset from the origin and mapped to cutter
units by T = M ∘ B, with B the arrow-check axis mapping and M = [[x_upm, xy],
[0, y_upm]] in machine axes, saved as `true_size_calibration`. M comes from a
full registration of the built-in Calibrate size sheet (4 crosshairs 185 ×
240 mm apart, printed at actual size): the fit's linear part is A = M R B, and
M is its upper-triangular factor, as for the existing `machine_calibration`
but absolute instead of a ratio. An optional ruler check of a cut 100 mm
square (width, height, both diagonals) refines M: the measures give the drawn
square's Gram matrix, a Cholesky step gives the error E, and M becomes M E⁻¹.

## Why

- Inkcut cuts came out with different X and Y scales and not square; the
  machine is about 40.2 units/mm, not 40, and the axes differ.
- The user has a printer that is accurate at actual size and the 4-mark
  registration already measures the sheet to about 0.1 mm, so no ruler is
  needed. The page says the printer is assumed accurate.
- In simulation (machine X 1.01, Y 0.985, skew 0.4°) a 100 mm square comes out
  100 ± 0.1 mm and square after calibration.
- The machine Y axis (carriage) is the reference direction, the same choice
  as `machine_calibration`, so the two agree.

## Rejected

- A ruler-only calibration: harder to measure well than to pick crosshairs.
- Scaling `units_per_mm` per axis without skew: the skew is what made the
  cuts not square.
- Storing the calibration per job: it belongs to the machine.
