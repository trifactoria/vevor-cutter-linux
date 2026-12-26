---
id: 2026-12-25-pnc-quick-registration-calibration
status: implemented
topic: print-and-cut registration
prs: [4]
---

# Quick registration: two marks plus a saved machine calibration

## Decision

Sheets carry four corner crosshairs. `vevor-pnc` has two modes. *Full* sets
all four marks, fits a least-squares affine, shows each mark's residual and
refuses to cut over 0.5 mm. A good full run saves a machine calibration,
C = [[ratio, skew], [0, 1]] in machine axes, to `machine_calibration` in the
config. *Quick* sets only marks 1 and 4 (opposite corners), fits a similarity
(offset, rotation, uniform scale, with the arrow-check mirror) to the marks
pulled back through C⁻¹, and cuts with T = C ∘ S. Without a saved calibration,
C is the identity.

## Why

- The user wanted fewer marks per sheet. Two marks fix offset, rotation and one
  scale, but not the machine's X/Y scale difference or skew. Those belong to
  the cutter (and printer), not to the sheet, so they can be measured once
  and reused.
- In simulation a 0.6 % X/Y difference with 0.2° skew puts quick mode about
  1 mm off at marks 2 and 3; with the calibration it is under 0.1 mm.
- Four marks give a check that three can't: three marks fit an affine
  exactly, so a bad pick goes unnoticed.

## Rejected

- Quick with an affine from marks 1, 4 and a nominal third point: it would
  build the nominal scale into every cut instead of a measured one.
- Naming the bad mark from the residuals: with four corner marks one bad pick
  shows as a quarter of its error on all four, so the page says to check
  every mark.
