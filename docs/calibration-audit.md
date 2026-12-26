# Calibration wizard audit (2026-12-25)

This audit covers the Inkcut calibration wizard, as it was left uncommitted on
2026-07-02. It is based on reading the code, a throwaway Inkcut 2.1.7 install,
a real saved Inkcut settings directory (`~/.config/inkcut/`), spooled jobs in
`output/` and the sender source. Nothing was sent to the cutter.

## Short version

- The wizard works. A full three-cut calibration was finished with the WIP
  code. It saved a profile with blade offset 0.24 mm, overcut 0.0217 mm, X and
  Y scale 0.990099 (Cut 1 measured 101.0 mm, Cuts 2 and 3 measured 100.0 mm).
- Inkcut was later re-applying that scale at startup, as its log shows.
- A fresh install today would not start Inkcut at all. The current PyQt5
  (5.15.12) segfaults as soon as a Qt application is created. **Fixed:**
  PyQt5 is pinned to 5.15.11.
- The repo's own `check-install.sh` failed on the WIP. A wizard session had
  overwritten the committed `calibrate-cut1.svg/.hpgl` with its own values.
  **Fixed:** Cut 1 is regenerated at the defaults, and a unit test guards it.
- Scale correction does reach ordinary Inkcut jobs. The 40 vs 40.197 units/mm
  difference is absorbed by the measurement, because the same constant is
  used everywhere.
- Blade offset and overcut are not applied twice to calibration cuts.
- **Overcut is not applied at all to ordinary jobs** while blade offset is on.
  This is an Inkcut filter-order problem. **Not fixed**: the new
  print-and-cut tool will not use Inkcut.
- Half-finished in the WIP: the wizard writes into tracked repo folders, the
  sweep values are odd numbers, and the Cut 3 window repeated values near
  zero. **Fixed:** the repeated values. The rest is listed below.

## 1. Does the wizard code run?

Yes, with the PyQt5 pin. Checked with `scripts/check-inkcut-patch.sh`, which
copies the repo to a temporary folder and makes a throwaway `.venv-inkcut`
there with `inkcut==2.1.7` from PyPI and Python 3.12. It then checks that:

- both patch scripts apply, and apply again on a second run with no
  duplicate edits;
- every patched module imports: the manifest with the `Calibrate...`
  command, the patched `DevicePlugin`, the six calibration modules and the
  VEVOR transport;
- Cut 1 generates, and its HPGL is byte-identical to the committed file;
- `check-install.sh --no-hardware` passes;
- the patched Inkcut app starts headless and is still running after 15 s.
  It runs with a temporary `HOME`, so your settings are not touched.

What was wrong:

- **PyQt5 5.15.12 crashes Qt on startup.** The crash is in
  `QLibraryInfo::platformPluginArguments` → `QSettings` → a `memcpy` while
  reading Qt's built-in `qt.conf`. It happens before any platform plugin is
  chosen. Tested with `offscreen` and `minimal`; from the stack it also hits
  a normal desktop session, but that was not tried. PyQt5 5.15.10 and
  5.15.11 work with every PyQt5-Qt5 tried (5.15.2 to 5.15.19).
  `setup-inkcut.sh` installed an unpinned `PyQt5`, so a fresh install
  today gets 5.15.12. (A `~/.config/inkcut/logs/crash.txt` seen on the
  tested machine is a different crash: an abort inside the running event
  loop, not at startup.) **Fixed:** pinned `PyQt5==5.15.11`.
- Other dependencies are still unpinned: enaml 0.20.0, atom 0.14.1,
  twisted 26.10.0 and numpy 2.5.5 resolve today and work. Any of them can
  break the same way later. That is part of why the print-and-cut tool
  avoids Inkcut and Qt.
- The patch scripts hard-code `lib/python3.12/site-packages`. That is fine
  while `setup-inkcut.sh` pins Python 3.12.
- `patch-inkcut-vevor-transport.sh` copies `plugin.py` to `plugin.py.vevor.bak`
  on every run, so a second run overwrites the clean backup with the
  patched file. Minor, not fixed.

## 2. Is the scale math right?

### 40 vs 40.19 units/mm

- Inkcut's `HPGLProtocol` uses 1021 units per 90 px, with 90 px per inch.
  That is 1021 units/inch, or **40.197 units/mm**.
- Standard HPGL is 1016 units/inch (40 units/mm). `vevor-cut --test` also
  assumes 40/mm: its 1/4 inch square is 254 units.
- So Inkcut's 100 mm box is `4019` units (`calibration-hpgl/calibrate-cut1.hpgl`
  starts `PU0,4019;PD4019,4019;`). On a true 40 units/mm machine that cuts at
  100.49 mm.
- The tested run measured 101.0 mm. Either the SK720T moves about 39.8 units per mm,
  or the measurement was rounded up from about 100.5 mm. Hardware test H9
  settles which.
- **It doesn't matter for the wizard.** The correction is measured
  (`100 / measured`), and the same 1021/inch constant is used for the
  calibration cuts and for ordinary jobs. So the saved 0.990099 corrects
  Inkcut's 0.49 % and the machine's own error together.
- It does matter for any other tool. A tool that emits 40 units/mm (like
  `vevor-cut --test` or the planned print-and-cut tool) must not reuse the
  Inkcut scale factor. Print-and-cut does not need it anyway (see
  `print-and-cut.md`).

### The 100 mm box

- The outer box runs from (0,0) to (100,100) mm. It is a reference path, so no
  blade offset is applied to it, and the grid lines sit at 23/41/59/77 mm.
- HPGL coordinates are truncated, not rounded. The worst-case loss is
  0.025 mm, which is negligible.
- Measuring the middle of each side is right. The uncompensated box only
  rounds its corners.

### X/Y mapping

- SVG X becomes HPGL X. SVG Y becomes HPGL Y, flipped so that SVG y=0 (the
  top) is HPGL y=4019. Nothing is swapped.
- `x_scale` only changes X and `y_scale` only changes Y. Both are
  unit-tested.
- In ordinary jobs, Inkcut applies `config.scale` before its optional
  `swap_xy` rotation, so the scale stays attached to the SVG axes.
- To tell the axes apart on the cut piece: the V shapes open toward the top
  of the sheet, so SVG X runs along the V's arms. The two measurements in the
  tested run were equal (101.0), so this did not matter there.
- Which physical motor is HPGL X is still unknown (hardware tests H2/H3).

### Combining three measurements

Each later cut is generated pre-scaled by the previous result and sent with
the device scale at 1.0. The final scale is `scale1 × 100/m2 × 100/m3`.
That is correct, and it is unit-tested (including a real saved 0.990099).

### Does the saved scale reach ordinary jobs?

Yes.

- `save_calibration` writes it to `device.config.scale`, which Inkcut saves.
- The patched `DevicePlugin.start()` re-applies the active profile's scale
  on every launch. The log shows: `Calibration profile scale
  applied to normal jobs: profile=<name> x_scale=0.99009901`.
- `Device.init` passes it to `Job.create(scale=...)`.

Two side effects:

- The startup restore overwrites any scale typed into Inkcut's own device
  settings dialog.
- "Apply for this session only" is not session-only for blade offset and
  overcut. Those values are written to the device filters, and Inkcut saves
  them; only the scale is restored from the profile at startup. This comes
  from reading the code; it was not tested.

## 3. Blade offset and overcut: applied twice, or not at all?

- **Calibration cuts sent from the wizard: applied once.** The per-cell
  values are built into the geometry. `send_cut` removes Inkcut's
  blade-offset and overcut filters and sets the device scale to 1.0 for
  that one send. It restores them when the job's Deferred fires, which is
  after Inkcut has already built the path (`Device.init` runs before the
  approval wait).
- **Calibration HPGL sent with `vevor-cut`: applied once.** Inkcut is not
  involved.
- **Ordinary jobs: blade offset is applied once, overcut is not applied at
  all.**
  - Inkcut's `Device.process` first runs every filter's `apply_to_model`
    (blade offset turns each closed shape into an open holder path).
  - Then it runs every filter's `apply_to_polypath`. Overcut only touches
    polygons where `isClosed()` is true, so it skips all of them.
  - Reproduced with the real Inkcut 2.1.7 filters on a 10 mm square:
    - offset 0 → closed polygon, overcut adds a point;
    - offset 0.25 mm → open polygon, overcut adds nothing.
  - The calibration generator does the opposite: overcut on the closed tip
    path first, then blade offset. So the calibration cuts were not made the
    way ordinary jobs are.
  - The calibrated overcut in the tested run (0.0217 mm) is tiny, so in practice the
    difference is small. Any overcut larger than that is silently lost on
    ordinary jobs while blade offset is on.
  - Not fixed. It would take another Inkcut patch, for example running
    overcut in `apply_to_model` before blade offset. The print-and-cut tool
    applies overcut before blade offset itself.

## 4. What in the WIP diff is half-finished

The WIP changed Cuts 1 and 2 from "rows × repeated columns" to 25-value
row-major sweeps, with editable min/max and a "Regenerate Cut" button. The
code is complete and it ran: the committed `calibrate-cut3.svg` has the WIP's
6-decimal labels, and the profile was saved right after it. Loose ends:

1. **Generated files are written into tracked repo folders.** The wizard
   writes `calibration-svg/` and `calibration-hpgl/` in the checkout. Starting
   Cut 1 deletes every `*.svg`/`*.hpgl` there (`clean=True`). So every
   wizard run dirties git, and the WIP had committed one user's session files
   (Cut 1 with fixed overcut 0.20, Cuts 2 and 3 pre-scaled by 0.990099). That
   is why `check-install.sh` failed ("Cut 1 must keep overcut fixed").
   - **Fixed:** Cut 1 is regenerated at the defaults, and
     `tests/test_calibration_geometry.py` checks the committed Cut 1 is the
     default.
   - Not fixed: the wizard should write to an ignored folder such as
     `output/calibration/`. `calibrate-cut2/3.*` are still session
     previews; regenerating Cut 1 removes them.
2. **Repeated values in Cut 3.** `refined_values` clamped each value to
   0–1 mm, so a Cut 2 pick of 0.00 mm overcut gave Cut 3 overcuts
   0, 0, 0, 0.02, 0.04 (three identical columns). **Fixed:** the window now
   slides inside the bounds (0, 0.02, 0.04, 0.06, 0.08). Unit-tested.
3. **Odd sweep values.** 0.00–0.50 mm over 25 cells is 24 steps of
   0.0208 mm, which gives labels like 0.020833 and 0.041667. That is where
   the saved overcut 0.021667 comes from. 0.00–0.48 mm would give round
   0.02 mm steps. Not changed.
4. The parameter spin boxes allow 0–10 mm, but the refinement clamps to
   0–1 mm. A Cut 2 overcut sweep above 1 mm would produce a Cut 3 window
   that cannot contain the pick. Not changed.
5. Every keystroke in a parameter box invalidates the cut and deletes its
   files (`valueChanged`). Typed measurements for that cut are lost. Clumsy,
   but not wrong.
6. Cut 3 still uses the 5×5 rows (offset) × columns (overcut) layout. That
   is intended, not unfinished.

## 5. Sender findings that matter for print-and-cut

Checked with `vevor-cut --fix`, which returns before any USB call.

- Every call sends `PU;PU0,0;PU;IN;PA;PU;`, then the file, then
  `PU;PA;PU0,0;PU;PU0,0;PU;`. `PU400,0;` alone becomes a move out to (400,0)
  and straight back to (0,0).
- The trailer is always appended. `ends_with_trailer()` compares against
  input whose trailing CR/LF was trimmed, so it never matches. Running
  `--fix` on an already-fixed file adds a second trailer. Harmless today.
- `send_usb` calls `libusb_set_configuration(handle, 1)` on every send, and
  sleeps 1 s after the last chunk.
- The 2026-07-01 17:31–17:33 spool files (`IN;PU0,0;PU1134,0;PU1134,1134;...`)
  are Inkcut's manual move buttons. Each was sent as its own `vevor-cut`
  call, so the head returned to the origin after every press. That is
  probably why jogging from Inkcut looked broken.

## Tests added

- `tests/test_calibration_math.py`: sweeps, cells, scale and combined scale
  (including a real saved profile), refinement window, cell resolution.
- `tests/test_calibration_geometry.py`: units (40.197/mm, the 100 mm box is
  4019), Y flip, per-axis scale, V placement and orientation, grid lines,
  HPGL framing, and that the committed Cut 1 is the default.
- `tests/test_calibration_state.py`: per-cell selection, effective scale,
  session completion.

To make the generator testable, its pure parts moved from `calibration.py`
to `calibration_geometry.py`. The output is byte-identical: Cuts 1–3 were
generated before and after the move with the same inputs, and their md5s
match.
