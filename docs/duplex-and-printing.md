# Duplex prints, printing a project part by part, and the expected mark 4

Three things for projects with many sheets, such as the patterned 3D letters
(`vevor-crafts letters WORD --pattern PICTURE`):

1. the printed side stays clean: the pattern and the four registration marks on the front, every guide
   (names, numbers, fold lines, glue tabs) on the back, printed duplex;
2. the project page prints one page, one group (letter), everything not yet printed, or all, and
   remembers which pages are printed and cut;
3. in the registration, "Move to expected mark 4" takes the head to where mark 4 should be, learnt from
   the last sheets.

## 1. Guides on the back (duplex)

![front and back of a letter sheet](img/letters-duplex-front-back.png)

With `--pattern` the letters are written with `--guides back` (the default with a pattern; `--guides
front` keeps the old single page, which is still the default without a pattern):

- `pages/<id>/print.pdf`: the **front** only: the pattern clipped to the pieces and the four
  crosshairs. No text, no fold lines, no numbers, no glue hatching (the glue tabs stay plain paper).
- `pages/<id>/print-duplex.pdf`: two PDF pages, the front and then the **back**: a light outline of
  each piece, the glue tabs hatched, the fold lines, the piece names and numbers, the edge matching
  numbers, the sheet footer and the glue-order strip, and a small "behind mark N" at each crosshair.
- `cut.svg` is unchanged: byte for byte the same as with `--guides front` (tested).
- `job.json` has `"duplex": "long"` (or `short`) and `"guides": "back"`; each page has `print_duplex`.

The back is drawn for the sheet turned over by the printer. Page inches, y down, 8.5 x 11:

| `--duplex` | how the sheet turns | front (x, y) is behind back (x', y') |
|---|---|---|
| `long` (default for portrait letter) | like a book page, about the vertical edge | (8.5 - x, y) |
| `short` | like a calendar, about the horizontal edge | (x, 11 - y) |

Text on the back is printed readable (only its position moves). A fold seen from the back changes
sense, so a front **mountain** is drawn as a **valley** on the back: on the back, solid green = valley
(fold toward you), dashed = mountain (away from you), as the back page's bottom line says. The pieces
that are mirrored on the front (the back faces of letters) need nothing special: every guide follows
its own point of the paper.

![the back turned over again, laid on the front](img/letters-duplex-overlay.png)

`tests/test_crafts_duplex.py` checks that a point on a fold line of the back page maps back to the
same piece's fold on the front page (and that the pattern of that piece is there), that the numbers of
the mirrored back face sit behind their points, that front mountains are solid on the back, and that
the front has nothing but the pattern and the marks.

**If the first real print comes out wrong.** A printer can only get the turn wrong by 180 degrees: the
guides then sit upside down, behind the wrong spots (for example "behind mark 1" in a bottom corner).
On the project page, set **Flip on** to the other edge and print again: it sends the same PDF with the
other `sides=` value and is saved in the config (`duplex_edge`). Or rebuild with `--duplex short`.
Hold a printed sheet against a window to check: each guide should be behind its piece. Duplex
registration on an inkjet is usually within a millimetre or two; the guides do not need more (the cut
follows the front marks only).

Other crafts: `vevor-crafts dodeca --duplex long` (and `card-xmas`) also write a `print-duplex.pdf`
with the fold lines (seen from the back) and the outlines on the back; their print is unchanged.

## 2. Printing part by part, printed and cut badges

![print buttons](img/pnc-duplex/duplex-02-print-buttons-390.png)

The project page's print card has:

- **Print this page**, **Print this letter** (all sheets of the picked group, for pages with a
  `group`), **Print everything not yet printed**, and **Print all**.
- For a duplex job, a note "Prints both sides: ... Put the sheet in as usual", a **Front only**
  fallback (prints `print.pdf`), and the **Flip on** edge.

The confirm names the project, the group, the sheet count and the papers. When the papers differ
(letter faces on 80 lb, walls and ribs on 100 lb), it prints in paper order: one `lp` job per paper,
with a stop between them ("Change the paper: load 2 sheets of Cover stock 100 lb").

![print confirm](img/pnc-duplex/duplex-03-print-letter-confirm-390.png)

The command keeps the printer's options (letter, `print-scaling=none`, the quality, colour) and adds
`-o sides=two-sided-long-edge` (or `short`) with the pages' `print-duplex.pdf` files, several files in one
`lp` job. A print never moves the cutter.

**State per page.** `pnc-state.json` in the job folder keeps, per page, when it was printed and when it
was cut (`{"pages": {"l-sheet-1": {"printed": "2026-12-29T09:12:00", "cut": "..."}}}`; a job without
pages uses the key `_job`). A print marks its pages printed (a dry run does not), a finished cut marks
its page cut (a pen test or a stopped cut does not). The page picker shows small badges, the group
buttons a count, and the picked page has **Mark as not printed / Mark as not cut** (and the opposite).
Built-in and demo projects in the repo never get a state file.

![page picker with badges](img/pnc-duplex/duplex-01-page-picker-badges-390.png)

The safety rules are as before: no cut until the marks are set in this run, the cut confirm names the
job, page and paper, and the Stop bar shows whenever the cutter moves.

## 3. Move to expected mark 4

![move to expected mark 4](img/pnc-duplex/duplex-04-move-to-expected-mark4-390.png)

Every completed registration with marks 1 and 4 set in this run (quick, or full once all marks are set,
and not refused) records the head's movement from mark 1 to mark 4 (cutter units), the paper and the
intended distance between the marks on the page, in `~/.config/vevor-pnc/mark4-history.json` (next to
the config; the last 50 runs). Setting mark 4 again on the same sheet replaces that sheet's entry.

After mark 1 is set (and the arrows confirmed), the register step shows **Move to expected mark 4** with
the prediction, for example "Based on the last 5 runs on this paper: 9.45 in down, 7.30 in right". The
prediction is the per-axis median of the last 5 runs on the same paper (any paper when there are none
on this one), each scaled by the ratio of the intended mark distances; with no history it uses the
nominal page layout. The move is one pen-up move from mark 1 as set, inside the allowed area (the
button is off and says so when the spot is outside it), like Go near; then fine tune with the arrows and
Set mark 4. `/api/state` has it as `expected_mark4` (beside `near_targets` and `predicted`), the move
is `POST /api/goto-expected`.

## Pictures and tests

- `scripts/letters-duplex-pictures.py [OUT_DIR] [LETTER] [SHEET]`: the front/back and overlay pictures.
- `scripts/pnc-duplex-screenshots.py [OUT_DIR]`: the phone screenshots (simulated cutter, dry-run printer).
- Tests: `tests/test_crafts_duplex.py` (flip, sheets, project files), `tests/test_pnc_printstate.py`
  (state file, print plans and paper order, duplex `lp` commands with a fake runner, cut marking),
  `tests/test_pnc_mark4.py` (prediction, history, the move and its limits).
