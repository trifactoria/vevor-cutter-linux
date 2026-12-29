---
id: 2026-12-29-crafts-guides-on-the-back
status: implemented
topic: duplex prints for patterned crafts, print by part, expected mark 4
prs: [15]
---

# Patterned crafts print the guides on the back (duplex, long edge by default)

## Decision

A craft sheet with art on it (`vevor-crafts letters --pattern`) is printed duplex: `print.pdf` is the
clean front (pattern and the four registration marks), `print-duplex.pdf` has the front and a back page
with every guide drawn where it lands after the printer turns the sheet over. The default edge is the
long edge (front (x, y) behind back (8.5 - x, y)); `--duplex short` and the page's "Flip on" switch
(config `duplex_edge`, the same PDF with the other `sides=`) cover a printer that turns it the other way.
Folds on the back are drawn in the sense seen from the back (mountain and valley swapped). The cut file
does not change.

The project page prints a page, a group, everything not yet printed, or all, batched by paper (one lp job
per paper, a stop between), and keeps printed/cut dates per page in `pnc-state.json` in the job folder.
"Move to expected mark 4" predicts mark 4 from the median of the last 5 registrations on the same paper,
stored beside the config.

## Why

- Labels, numbers and fold lines on the pattern show on the finished letter; on the back they end up
  inside, where they help gluing (the numbers match on the inside of the faces and the wall).
- A printer can only get the turn wrong by 180 degrees, so one switch (long/short) fixes any wrong
  first print without rebuilding the job.
- The state belongs to the job (a project printed on the laptop and cut from the phone), not to the
  tool's config; the mark 4 history belongs to the machine, so it sits beside the config.
- Andy jogs from mark 1 to mark 4 on every sheet; the movement repeats closely for one paper type.

## Rejected

- Mirroring the back page's content (a mirrored PDF page): text would print mirrored.
- One lp job for a group with mixed papers: the printer has one tray; a stop to change the paper is needed.
- A state file in the user's config keyed by job path: lost when the job folder moves.
- Predicting mark 4 from the saved machine calibration only: it is the nominal geometry, which Andy
  already has to correct by many clicks; the learnt movement includes the paper's real placement.
