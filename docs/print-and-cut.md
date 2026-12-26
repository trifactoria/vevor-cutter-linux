# Print-and-cut design (VEVOR SK720T, no optical eye)

Status: built as `vevor-pnc` (`pnc/`, see the README section "Print and cut
stickers"), after the hardware tests of 2026-12-25. The tests themselves are
in [hardware-test-script.md](hardware-test-script.md).

What the hardware tests settled, and how the build differs from this design:

- **Transport.** `/dev/usb/lp*` gives EIO on every write. Raw libusb works:
  interface 0 (class 7, protocol 2), bulk OUT 0x02. Detach the kernel driver,
  claim the interface, write. So instead of `vevor-cut --raw`/`--session`
  (section 7), pnc has its own pyusb transport (`pnc/usbcutter.py`). It holds
  one connection for the session, writes in vevor-cut's 16-byte chunks, never
  sends `IN;`, and goes to the origin only when asked (or as the
  after-cut park). `vevor-cut` is unchanged and still serves Inkcut.
- **Position.** It survives separate USB connections. No `IN;` is needed, and
  absolute `PU`/`PD` work. There's no readback (`OA;`/`OS;` give a pipe error,
  `OI;` returns junk), so the position is tracked in software (U2, U4). It is
  also saved, so a restarted tool can resume it.
- **Axes** (sheet loaded like a typewriter). Machine +X is paper feed (down
  the page) and +Y is along the carriage (across the page). Page x ≈ machine
  Y and page y ≈ machine X: a reflection, so det M < 0. The affine solve
  allows any orientation. The config defaults are `jog_right = [0, 1]` and
  `jog_up = [-1, 0]`, and `page_right`/`page_down` follow the arrows.
  Whether +Y is page +x or −x depends on which side the head starts, so the
  page has an **arrow check** (confirm, flip, swap) before marking. Rotation
  and mirror only refuse a cut once the arrows are confirmed (until then they
  warn).
- **Negative coordinates** work, so `allow_negative` is replaced by
  `min_x_mm`/`min_y_mm` (default −50).
- **Scale.** About 40.2 units/mm, which the affine absorbs (scale ≈ 1.005).
- **Pen-test mode** draws the cut paths with no blade offset or overcut.
- **Not built:** "Align swivel" (section 3, off by default anyway).

**v2 (after the first real print-and-cut, 2026-12-25).** Sections 2–4 and 8
describe three marks and one exact solve; v2 changes that:

- **Four marks**, numbered by corner (1 TL, 2 TR, 3 BL, 4 BR). The bottom
  marks sit about 1 in up from the bottom edge: 0.25 in is past where the
  rollers hold the paper. Three-mark sheets still load (marks 1, 2, 3, full
  mode only).
- **Two registration modes.** *Quick* (marks 1 and 4): a similarity (offset,
  rotation, uniform scale, with the arrow-check mirror), corrected by the
  saved **machine calibration** C = [[ratio, skew], [0, 1]] in machine axes,
  so T = C ∘ S. *Full* (all marks): least-squares affine, per-mark residuals,
  refuses to cut over 0.5 mm. A good full run on a 4-mark sheet decomposes
  the fit (A = M·R·B with B the arrow mapping, R the paper rotation, M upper
  triangular) and saves C = M / M₂₂ to `machine_calibration` in the config.
  With four corner marks the affine has one spare degree of freedom per axis,
  so one bad pick by e shows as e/4 on every mark: the 0.5 mm limit means the
  picks disagree by about 2 mm, and the residuals can't say which mark is off.
  The calibration also lumps in the printer's x/y scale difference, which is
  fine while sheets go in the same way round.
- **Drift test**: pen-up mark 1 → mark 4 → mark 1, N times, stop over mark 1,
  optional 1 mm pen crosses at both marks; the answer is logged.
- **Job library and printing** (`pnc/library.py`): job folders in
  `~/Stickers/jobs/`, listed on the landing page; Print runs `lp` on the job's
  `print.pdf` (letter, `print-scaling=none`, colour, quality and paper from
  the page); Open folder runs `xdg-open`.

Steps for you are in [hardware-test-script.md](hardware-test-script.md),
Part E.

## 1. Goal

1. Print stickers on a letter-size label sheet (8.5 × 11 in) with an inkjet
   or laser printer. The sheet holds two half-letter labels, with the seam
   between them at y = 5.5 in.
2. Load the sheet in the cutter.
3. You register the sheet by putting the blade tip on three printed
   crosshairs.
4. The cutter cuts around each sticker.

The same tool must also be able to cut plain vinyl. That is the same
pipeline with registration skipped (identity placement at the origin), and it
can come later.

### Guiding rule: as few hand measurements as possible

The Inkcut calibration route was hard to make reliable, and every cut needed
ruler measurements. This design needs **no ruler measurements**:

- Registration is three visual alignments, with no numbers typed in.
- The transform makes scale calibration unnecessary (section 3).
- Blade offset and overcut come from the saved profile (0.24 mm and
  0.02 mm) and are not re-measured.
- The only hand measurements in the hardware tests (H9, H13) are optional
  diagnostics. Print-and-cut does not depend on them.

### Job layout

- Each job is a letter page: an SVG of cut lines plus a PDF to print.
- **Registration marks are crosshairs (+)**, drawn as thin lines with arms
  0.15 in long (0.3 in across). They are printed in the PDF, and drawn blue
  in the SVG.
- The crosshair centres sit 0.25 in in from the top-left, top-right and
  bottom-left page corners: (0.25, 0.25), (8.25, 0.25) and (0.25, 10.75) in.
  In page mm that is (6.35, 6.35), (209.55, 6.35) and (6.35, 273.05).
- Cut paths are red. No cut path crosses the seam, and they keep 0.3 in
  clear of it. The tool warns if a path breaks that rule (section 6).
- The SVG also carries a comment listing the centres:
  `<!-- registration crosshair centres (in): (0.25,0.25), (8.25,0.25), (0.25,10.75) -->`

An example is `test-svg/pnc-demo-letter-cutlines.svg` with
`test-svg/pnc-demo-letter.pdf` (made by `scripts/generate-pnc-demo.py`):

- The SVG is `width="8.5in" height="11in" viewBox="0 0 8.5 11"`, with
  closed red cut paths (M/L/Z only) and blue crosshair paths such as
  `M0.100,0.250 H0.400 M0.250,0.100 V0.400`.
- Each half-letter label holds several stickers, all well clear of the seam.
- Older half-page sheets used 0.2 in squares as marks; the tool still accepts
  those (section 5).

## 2. Approach: manual 3-point registration

- The tool moves the head pen-up in steps of 10, 1 and 0.1 mm, from
  on-screen buttons or the keyboard. The 0.1 mm step is for the final
  approach, so the tip can sit exactly on the cross centre. The machine's
  resolution is 0.025 mm, so 0.1 mm is 4 units.
- You put the blade tip on the centre of crosshair 1 and press
  "Set mark 1". Then you do the same for crosshairs 2 and 3.
- The tool made every move, so it knows the head position in cutter units
  for each mark. It does not read the position back from the machine.
- From the three (page mm → cutter units) pairs it solves an affine
  transform. It applies that to every cut path and sends the result.

Conditions:

- Nothing else may move the head during a session: no panel buttons, no
  other program. If that happens, the session's positions are invalid and
  registration starts over. The UI says so.
- The machine must execute moves exactly (no lost steps). For pen-up moves
  at the panel's speed this is normally true.

## 3. Does the affine make print-and-cut independent of scale calibration?

Yes, for everything that is linear, and that covers the errors that matter
here:

- **Cutter steps per mm**, separately per axis: 40 vs 40.197 vs a
  measured 101 mm per 100 mm.
- **Printer scaling.** A "fit to page" print at 97 % is absorbed too.
- **Sheet rotation and offset** in the rollers, and a non-square printer or
  cutter (skew).

All of these are exactly an affine map from page to cutter. Three marks pin
it down exactly, so the tool never uses the Inkcut calibration scale and does
not need it.

What the affine does not absorb:

- **Non-linear error.** Paper slipping or creeping in the pinch rollers
  during the cut, rollers that feed unevenly side to side, or back-and-forth
  feed drift. Short sheets and pen-up travel keep this small. If it shows up,
  a 4th mark used as a check (not part of the solve) catches it. That is
  optional, and off by default for this first version.
- **Pick error.** Your alignment error goes straight into the transform.
  - The letter-page crosshairs give baselines of 203.2 mm (X) and 266.7 mm
    (Y). A 0.25 mm error over those is about 0.1 % scale and 0.07°
    rotation, which is fine.
  - The bottom-right of the page is outside the marks' triangle, so errors
    there are extrapolated. The worst case there is about the TR pick error
    plus the BL pick error.
  - The "Check corner" button (section 8) lets you see this before cutting.
- **Blade offset and overcut.** These are tool geometry, not scale. They are
  still needed, and they come from the calibrated profile (0.24 mm and
  0.0217 mm today). Converting them with the nominal 40 units/mm instead of
  the true scale is off by about 1 % of 0.24 mm, which is negligible.
- **Blade tip vs holder axis.** HPGL positions are the holder axis. The tip
  trails it by the blade offset (0.24 mm) in whatever direction it last
  swivelled. You put the **tip** on the cross centre, so the recorded
  axis position can be off by up to 0.24 mm, in a direction that changes
  from mark to mark.
  - That is acceptable for stickers with a white border of 1 mm or more.
  - Optional "Align swivel" fixes it, with no hand measurement. Once you are
    within about 1 mm of a cross centre, you press "Align swivel". The
    tool then:
    1. moves pen-up 3 mm along `−jog_right` (so onto the cross's left arm,
       in the corner margin, which is waste);
    2. cuts 1 mm along `+jog_right` (`PD`);
    3. lifts and returns pen-up to where it was.

    The tip now trails the axis by `offset × d`, where `d` is the
    `jog_right` unit vector. After you fine-align the tip on the centre
    and presses "Set mark", the tool records the mark as
    `current − offset × d`: the position the axis would have if the tip
    had no offset. The cut's blade-offset compensation then puts the tip
    on the path.
  - Off by default. H12 shows whether the swivel stays put during pen-up
    jogs; if it does, turn it on (`align_swivel: true`).

## 4. Coordinates and math

Frames:

- **Page frame P**: mm, origin at the page's top-left, x right, y down. This
  is the SVG converted to mm (section 5).
- **Cutter frame C**: integer HPGL units, as the machine executes them,
  relative to the session origin (section 7). Display only: nominal mm =
  units / 40.

Transform: `C = M·P + t`, with `M = [[a, b], [c, d]]` and `t = (tx, ty)`.

- Six unknowns, and each mark gives two equations.
- Solve two 3×3 systems, `[xi yi 1]·[a b tx]ᵀ = Xi` and
  `[xi yi 1]·[c d ty]ᵀ = Yi`, with Gaussian elimination in pure Python.
- If the three marks are collinear (determinant of the 3×3 is near 0), stop
  with an error.

Sanity metrics. Shown in the UI and written to the report. Thresholds are
config values with these defaults:

| Metric | How | Warn | Refuse to cut |
|---|---|---|---|
| X scale | `‖(a,c)‖ / 40` | outside 0.99–1.01 | outside 0.97–1.03 |
| Y scale | `‖(b,d)‖ / 40` | outside 0.99–1.01 | outside 0.97–1.03 |
| Skew | angle between `(a,c)` and `(b,d)`, minus 90° | > 0.5° | > 3° |
| Rotation | `atan2(c, a)` relative to the expected orientation | > 3° | > 15° |
| Mirror | `sign(det M)` vs `expected_det_sign` in config | — | mismatch |

A mirror mismatch or a large skew almost always means the marks were set in
the wrong order. The UI says that.

Inverse: `P = M⁻¹·(C − t)`. It is used for the preview, "go to page point"
and simulate.

Rounding: cutter units are `round()`ed, not truncated (Inkcut truncates).

## 5. Job input

- **Cut SVG** (required). Its root `width`/`height` must have physical units
  (in, mm, cm, pt, pc, or px at 96/in). The `viewBox` maps user units to
  page mm. Without a viewBox, one user unit is one px (1/96 in).
- **Marks (crosshair centres)**, all taken from the SVG and decided in this
  order. The first source that yields exactly 3 marks wins.
  1. `--marks "x1,y1;x2,y2;x3,y3"` in page mm. This is a manual override
     and is reported as such.
  2. Elements with `data-pnc-mark="1"`, `"2"` and `"3"`, using the centre of
     each element's bounding box.
  3. **Crosshair paths** (the standard convention). A crosshair is a `path`,
     whatever its colour, that flattens to exactly two straight segments:
     - one horizontal and one vertical, each within 0.5° and each 2–15 mm
       long;
     - crossing each other within 0.05 mm of both segments' midpoints.

     The centre is the intersection. The demo sheets
     (`M0.100,0.250 H0.400 M0.250,0.100 V0.400`) give arms of 3.81 mm each
     side (7.62 mm across).
  4. **The comment**: an XML comment matching
     `registration crosshair centres \((in|mm)\):` followed by three
     `(x,y)` pairs, in the stated unit and page coordinates. The parser
     keeps comments for this (`ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))`).
  5. **Legacy squares**: every `<rect>` with width = height ≤ 10 mm (the old
     half-page examples), using the rect centre.

  Assignment and checks:
  - Mark 1 has the smallest x+y (top-left). Mark 2 is the one with the
    larger x of the other two (top-right). Mark 3 is the last (bottom-left).
  - If both crosshair paths (3) and the comment (4) are present, they must
    agree within 0.1 mm per mark. Otherwise it is an error showing both
    sets, because the SVG is inconsistent.
  - If no source yields exactly 3, the error lists what each source found.
  - Mark elements (crosshair paths, data-marked elements, legacy squares)
    are never cut.
- **Cut paths**: every other `path`, `rect`, `circle`, `ellipse`, `line`,
  `polyline` and `polygon`.
  - Stroke and fill colours are ignored for cutting. Marks are recognised by
    shape, not colour, so a red crosshair is still a mark.
  - `transform` on elements and groups is honoured (matrix, translate,
    scale, rotate, skewX, skewY).
  - Anything inside `defs`, `clipPath`, `mask`, `symbol` or `marker` is
    skipped.
  - `<use>`, `<text>` and `<image>` are errors ("convert to paths").
  - Path commands: all of M L H V C S Q T A Z, absolute and relative. Arcs
    use the SVG endpoint-to-centre conversion.
  - Curves are flattened to a chord tolerance of 0.02 mm.
- **Print PDF** (optional). Used only for previews, rendered with
  `pdftoppm` (poppler-utils, install it from your package manager). The page size is
  checked against the SVG; a mismatch over 0.5 mm is a warning.

Parse with `xml.etree.ElementTree` (the SVG is the user's own file).
Use stdlib only.

## 6. Cut pipeline (pure, unit-tested)

1. Parse and flatten (section 5) into polylines in page mm. A path is closed
   if it has Z, or if its first and last points are within 0.01 mm.
2. **Seam check** (letter label sheets). It runs when the page is
   8.5 × 11 in (±0.5 mm), or always when `seam_y_in` is set explicitly.
   It works on the original cut paths, before overcut and blade offset;
   those add under 0.3 mm, far inside the 0.3 in clearance.
   - A path with points both above and below y = `seam_y_in` (5.5 in =
     139.7 mm) **crosses the seam**. That is a warning naming the path,
     with its index and bounding box in inches.
   - A path that comes closer than `seam_clearance_in` (0.3 in = 7.62 mm)
     to the seam without crossing it gets a softer "too close to seam"
     warning.
   - Warnings don't block the cut. The Cut dialog lists them, and its
     confirm button reads "Cut anyway". `simulate` and `check-svg` print
     them and put them in `report.json`.
   - The previews draw the seam as a dashed line and the clearance band
     shaded.
   - The demo sheets pass, with their closest paths 0.75 in from the seam.
3. **Order.**
   - A path whose bounding box lies inside another path's bounding box is
     cut before it (inner before outer).
   - Otherwise use nearest neighbour from the session origin, after
     transform.
   - Each path keeps its own direction and start point.
4. **Overcut, then blade offset**, in page mm.
   - Overcut first: for closed paths, extend past the start by `overcut_mm`
     along the path.
   - Then blade offset: port the line handling of Inkcut 2.1.7's
     `BladeOffsetFilter` (`process_move`, `process_line`, corner arcs, cutoff
     5°). Inkcut is GPLv3, like this repo. Curves are already flattened, so
     only lines are needed.
   - This order is deliberate. Inkcut does the reverse, and then overcut is
     lost (see `calibration-audit.md`).
5. **Transform** every point with `M·P + t` and round to units.
6. **Bounds check.** No point may be below 0 unless `allow_negative` is set
   (see section 10, H6), or beyond `max_x_units`/`max_y_units`. Refuse to cut
   with a message naming the offending path.
7. **Emit HPGL**: `PU X,Y;` to each path start, then `PD X,Y;` per point,
   one command per point (Inkcut's form, which is known to work on this
   cutter). After the last path: `PU;` and a park move.
   - No `IN;`, `SP` or `VS`/`FS`. Speed and force are set on the panel.
   - Park: by default a pen-up move to the session origin, `PU0,0;`.

## 7. Sender changes (`vevor-cut`)

Today every call adds `PU0,0; IN;` before and `PU0,0;` after, and opens and
closes the device. Jogging needs moves that keep their position. Add two
modes and leave the existing modes unchanged:

- **`vevor-cut --raw FILE|-`**: send the bytes exactly as given. No prelude,
  trailer, validation or prompts. Same 16-byte chunks with 10 ms gaps. Used
  by scripts and by the hardware tests.
- **`vevor-cut --session`**: open and claim the device once, then read stdin
  line by line.
  - Each line is sent as-is, without the newline, in the same chunks.
  - After the last chunk of a line, print `ok <bytes>` on stdout and flush.
  - On a USB error, print `err <message>` and exit 1. On EOF, release and
    exit 0. No prelude, trailer or 1 s sleep per line.
  - The print-and-cut tool keeps one `--session` child for the whole session.
  - Hardware test H7 confirms that opening the device doesn't move or reset
    the head. If it does, see section 10.
- **Read-back** only if test H8 finds a bulk IN endpoint that answers `OA;`.
  Then a session line starting with `?` sends the rest and reads a reply
  (until CR or 500 ms), printing `reply <text>`. The tool would then use it
  only to verify the tracked position after a jog. Otherwise, skip it.

Also fix while there: `ends_with_trailer()` compares against trimmed input,
so the trailer is always appended (`calibration-audit.md`, section 5).

Permissions: the tool never uses sudo. You install the udev rule once
(`./scripts/setup-udev.sh`) before using it on hardware.

## 8. The tool: `vevor-pnc`, a small local web page

**Choice: a local web page served by a Python stdlib HTTP server**, not a
terminal UI and not Inkcut.

Why a web page:

- Big buttons you can tap are wanted. A browser page gives touch-sized jog
  buttons, a live preview of the page with the marks and cut paths, and
  keyboard arrows at the same time.
- A terminal UI can't show the preview and isn't tappable.
- It needs no GUI toolkit. PyQt5 just broke a fresh Inkcut install
  (`calibration-audit.md`, section 1).
- The HTTP API makes the whole tool testable headless with a simulated
  cutter.

Why not Inkcut:

- Inkcut repositions every job to its own material padding.
- It opens a new connection and sends `IN;` per job.
- It has no persistent-position jogging; its move buttons return to origin
  through `vevor-cut`.
- Its filter order loses overcut.
- It drags in Qt/enaml/twisted.

### Shape

- Python 3 stdlib only, plus the `pdftoppm` binary for PDF previews.
- New package `pnc/` at the repo root, and a launcher `scripts/vevor-pnc`.
  - `pnc/svgjob.py`: parse, units, transforms, flatten, marks.
  - `pnc/affine.py`: solve, apply, invert, metrics.
  - `pnc/toolpath.py`: ordering, overcut, blade offset.
  - `pnc/hpgl.py`: emit, and parse back for previews.
  - `pnc/cutter.py`: `SimulatedCutter`, and `VevorSessionCutter`, which
    spawns `vevor-cut --session` and waits for `ok` after each line. Both
    track the position in units.
  - `pnc/preview.py`: read PPM from `pdftoppm`, draw lines, write PNG with
    `zlib` + `struct`. Also builds the SVG overlay for the browser.
  - `pnc/server.py`: `ThreadingHTTPServer` on 127.0.0.1:8765 (configurable,
    localhost by default).
  - `pnc/static/index.html`: one page, plain JS, no build step.
- Config file: `~/.config/vevor-pnc/config.json`. Created with defaults on
  first run:

```json
{
  "units_per_mm": 40.0,
  "blade_offset_mm": 0.24,
  "overcut_mm": 0.02,
  "jog_right": [1, 0],
  "jog_up": [0, 1],
  "page_right": null,
  "page_down": null,
  "expected_det_sign": 0,
  "allow_negative": false,
  "max_x_mm": 600,
  "max_y_mm": 400,
  "seam_y_in": 5.5,
  "seam_clearance_in": 0.3,
  "align_swivel": false,
  "send_in_at_connect": false,
  "port": 8765,
  "sender": "vevor-cut"
}
```

- `jog_right` and `jog_up` are the machine unit vectors for screen → and ↑.
- `page_right` and `page_down` are the machine unit vectors for page +x
  and +y when a sheet is loaded the usual way.
- `expected_det_sign: 0` means "don't check".
- The hardware results set all of these (section 10).
- Every session appends to `~/.local/state/vevor-pnc/sessions/<time>.jsonl`.
  It logs each line sent, each mark set (page mm and units), the transform,
  and the cut. A log can be replayed in simulate mode.

### CLI

- `vevor-pnc serve --svg JOB.svg [--pdf PRINT.pdf] [--marks ...] [--sim]`
  serves the page. The job is given on the command line, so there is no
  file upload. A "Reload job" button re-reads the files.
- `vevor-pnc simulate --svg JOB.svg [--pdf PRINT.pdf] [--marks ...]
  (--fake "rot=1.5,dx=20,dy=15,sx=1.01,sy=0.99[,noise=0.2]" | --picked
  "X1,Y1;X2,Y2;X3,Y3" | --log SESSION.jsonl) --out DIR` (section 9).
- `vevor-pnc check-svg JOB.svg` prints:
  - the page size;
  - the marks found, with their centres and the source they came from
    (crosshair paths, comment, override…);
  - the path count and the bounding box;
  - the seam warnings.

  It exits 1 if the marks are missing or inconsistent, and 0 otherwise
  (seam warnings included).

### Screen (one page)

Left side, the preview:

- The page (PDF raster if given, otherwise white), cut paths in red, the
  seam as a dashed line, and the crosshairs numbered 1 to 3. The mark to set
  next pulses.
- Seam warnings appear in a yellow banner above the preview.
- After 3 marks, the head position is shown on the page through the
  inverse transform.

Right side, top to bottom:

1. Connection: "Connect cutter" or "Simulated", and status.
2. Jog pad:
   - four arrow buttons, each at least 72 px;
   - a step toggle `10 | 1 | 0.1 mm`, with the step's name shown large;
   - a position readout in nominal mm and units;
   - keyboard: arrows move by the selected step, Shift+arrow by 10 mm,
     Alt+arrow by 0.1 mm;
   - after "Set mark N", the step goes back to 10 mm for travelling to the
     next crosshair. You step down to 1 and 0.1 for the final approach.
   - "Go near mark N": after mark 1 is set, the tool can move close to
     marks 2 and 3. It uses mark 1 plus the nominal page distances
     (203.2 mm across, 266.7 mm down) along the config's `page_right` and
     `page_down` machine vectors (set from H11). It stops 2 mm short, so
     only the fine approach is left to do by hand. The button is hidden
     until `page_right`/`page_down` are set.
3. Marks: "Set mark N" for the current mark, the three marks with their
   positions, and "Go to" / "Clear" for each. If `align_swivel` is on,
   there is also "Align swivel" (section 3).
4. "Poke": blade down and up at the current position (`PD X,Y;PU X,Y;`). It
   asks for confirmation the first time in a session. Poking on the cross
   centre checks alignment: the dot should land on the line crossing.
5. After 3 marks:
   - the metrics table from section 4, with warnings;
   - "Check corner", which moves pen-up to the page's computed bottom-right
     corner, inset 2 mm;
   - "Cut", with a confirmation dialog;
   - "Stop", which sends no more lines, then `PU;` and park. Moves already
     buffered in the cutter still finish; the UI says so.

### HTTP API (JSON)

- `GET /api/state`: job summary, cutter state and position, marks,
  transform and metrics, config.
- `POST /api/connect {"backend": "vevor"|"sim"}`
- `POST /api/jog {"right_mm": 1, "up_mm": 0}`. Mapped through
  `jog_right`/`jog_up`, rounded to units, and refused if it would leave the
  bounds.
- `POST /api/goto {"x": units, "y": units}` and
  `POST /api/goto-page {"x_mm":..., "y_mm":...}` (after 3 marks).
- `POST /api/poke`, `POST /api/mark {"n": 1}`, `POST /api/clear-mark {"n": 1}`
- `POST /api/cut {"confirm": true}`, `POST /api/stop`, `POST /api/reload`
- `GET /api/preview.svg` and `GET /api/page.png`, the latter cached from
  `pdftoppm -r 100 -png`.

Every move is pen-up. Only Poke and Cut send `PD`.

## 9. Simulate mode

`vevor-pnc simulate ... --out DIR` writes:

- `DIR/job.hpgl`: exactly the bytes a session would send for the cut, with
  no prelude and no `IN;`.
- `DIR/preview.png`: the page at 150 dpi (PDF via `pdftoppm`, otherwise
  white). Drawn on it:
  - the SVG cut paths in thin blue;
  - `job.hpgl` parsed back and mapped to page mm in red, so the swivel arcs
    and overcut are visible;
  - pen-up travel as thin grey lines;
  - the seam (dashed) and its clearance band, with any path that triggered
    a seam warning drawn thicker;
  - each mark's page position as a blue cross, and where the picked
    position lands as a red circle.
- `DIR/report.json`: the transform, the metrics, the warnings, the path
  count, the cut length, and (with `--fake`) the largest distance in mm
  between the intended and the actual cut line.

Where the "picked" cutter positions come from:

- `--fake rot,dx,dy,sx,sy[,noise]` builds a true page→cutter transform and
  computes the mark positions through it. `noise` adds a random pick error
  of up to that many mm, with a fixed seed.
  - The red overlay is mapped back through the **true** transform, so pick
    noise shows up as misalignment and you can see how much error a sticker
    border tolerates.
- `--picked` or `--log` uses real recorded positions. With no ground truth,
  it maps back through the solved transform; this checks the HPGL and the
  paths, not the registration.

The web page's "Simulated" backend uses the same `SimulatedCutter`. It
starts at a fake transform (default `rot=1.5, dx=20, dy=15`), so the whole
flow, including jogging to marks, can be tried with no cutter.

## 10. Unknowns and how the design branches

The tests are in [hardware-test-script.md](hardware-test-script.md).

| # | Unknown | Test | If A | If B |
|---|---|---|---|---|
| U1 | Does `IN;` move the head, or reset the origin to the current position? | H4, H5 | `IN;` is harmless: keep `send_in_at_connect` false anyway, since it gains nothing | `IN;` re-homes or moves the head: the tool never sends it, and `--session` must not either |
| U2 | Does the position survive separate sends and USB connections (open, claim, `set_configuration`)? | H5, H7 | Yes: `--session` as designed; `--raw` per jog would also work | No (the head moves or the origin resets on connect): only `--session` works, and the tool must never reconnect mid-session (on a USB error the session is lost: "register again") |
| U3 | Which machine direction is +X and +Y, relative to the loaded page? | H2, H3, H11 | Set `jog_right`/`jog_up` so screen arrows match what you see | Same, just different values. The affine works with any orientation |
| U4 | Can the position be read back (bulk IN endpoint, `OA;` reply)? | H1, H8 | Add the `?` query to `--session` and verify the position after jogs | Skip it; position tracking is software-only (the default design) |
| U5 | Are negative coordinates and `PR` (relative) moves accepted? | H6 | `allow_negative: true` | Keep `allow_negative: false`; set the origin so the page is in +X/+Y (H11 says which corner) |
| U6 | Real units per mm on each axis? | H9 | Explains the Inkcut 101 mm; no change for print-and-cut | Same; recorded only |
| U7 | Do quick successive small moves queue correctly? | H10 | Jog sends immediately | Jog waits for the previous move's estimated time (distance ÷ 50 mm/s) before sending the next; the cut still streams |
| U8 | Does `/dev/usb/lp0` appear, for raw tests without new code? | H1 | Tests use it today | Build `vevor-cut --raw` first, then rerun H4–H8 with it |
| U9 | Can you put the blade tip on a cross centre, and does the tip's swivel stay put during pen-up jogs? | H12 | Align by eye; if the swivel holds, turn on `align_swivel` | Use Poke dots to check and adjust; leave `align_swivel` off |
| U10 | Do the pinch rollers grip a letter sheet (8.5 × 11 in), in which orientation, and which machine directions are page +x/+y? | H11 | Set `page_right`/`page_down` and `expected_det_sign`; record the orientation in the README | Use a carrier sheet; note it |
| U11 | Does the printer print the crosshairs fully? The arm ends are 0.1 in from the edges. | H13 | Fine | Only the centre matters: a clipped arm end is harmless as long as the crossing prints |

Not tested, because print-and-cut doesn't need them: whether the
controller honours `VS`/`FS` (speed and force are set on the panel), and
`SP` pen select.

## 11. Build order for the next task

1. `vevor-cut --raw` and `--session` (and the trailer fix).
   - Test with a fake device. The bulk-write function goes behind a
     compile-time switch that writes to a file instead of USB, so the
     framing can be checked in CI without hardware.
   - Note that `libusb-1.0-0-dev` may not be installed.
     Install it, or let CI build it.
2. `pnc/affine.py` with tests: round trip, rotation, scale, skew, mirror
   sign, collinear error, metrics.
3. `pnc/svgjob.py` with tests:
   - a synthetic letter-page fixture shaped like the demo sheets: 3 blue
     crosshair paths, the centres comment, closed red paths, inch viewBox.
     Mark centres must come out as (6.35, 6.35), (209.55, 6.35),
     (6.35, 273.05) mm.
   - Variants of the fixture:
     - crosshairs only;
     - comment only;
     - crosshairs and comment that disagree (error);
     - legacy squares;
     - a red crosshair (still a mark);
     - a path crossing y = 5.5 in (crosses-seam warning);
     - a path 0.2 in from the seam (too-close warning).
   - Transforms, arcs, units, and errors.
   - Don't copy users' sticker files into the repo.
4. `pnc/toolpath.py` with tests:
   - a square with overcut;
   - blade offset on a square (corner arcs present, holder path offset by
     the offset);
   - inner before outer.
5. `pnc/hpgl.py` with tests: no `IN;`, rounding, park, and a parse-back
   round trip.
6. `pnc/preview.py` and `vevor-pnc simulate`. Run it on
   `test-svg/pnc-demo-letter-cutlines.svg` with its PDF, `--fake` and
   `noise=0.2`. Attach the PNGs to the PR.
7. `pnc/server.py` + `index.html` with the `SimulatedCutter`. Test the API
   with urllib against a server in a thread. Take a screenshot of the page.
8. `VevorSessionCutter`. Test it against a stub `vevor-cut` script that
   prints `ok`.
9. Apply the hardware results to config defaults (section 10). Do the
   first real registration and cut on plain paper first,
   then on a label sheet.

Out of scope for now: vinyl mode UI, a 4th check mark, auto-detecting marks
in the PDF raster, and generating the job layout itself.
