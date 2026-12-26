# Hardware test script: check your own cutter

These tests settle the unknowns in [print-and-cut.md](print-and-cut.md),
section 10. Run them yourself with the cutter connected. They were first run
on a VEVOR SK720T; the answers for that unit are in the design's status note.
Automated tools should never run these.

Each step is one short command and what to look for. Write the answers in
the results table at the end.

## Before you start

- Load plain paper (letter or A4) under the pinch rollers.
- If you have a pen holder, use a pen for H9. H12 needs the blade, at low
  force, because it checks the tip and its swivel.
- The only ruler measurement is H9, and it is optional: it explains
  the Inkcut calibration numbers, but print-and-cut doesn't depend on it.
- All moves in Part B are pen-up, except the poke in H12.
- Stopping: the cutter's power switch stops everything. Power-cycling only
  loses the head position, which these tests re-establish anyway.
- During Parts B and D, don't press panel buttons unless a step says so.
  Panel moves make the software's position wrong.
- The commands use `sudo`. Once you install the udev rule
  (`scripts/setup-udev.sh`) you can drop it.

## Part A: setup (no motion)

**H0. Set the start point.**

1. Power on, and set the origin with the panel the way you normally do
   before a cut.
2. Put a small piece of tape on the paper right under the blade holder.
   Draw a pencil tick on it at the holder's centre. Put a second tick on
   tape on the carriage rail, level with the carriage. These are "the
   start".
3. Record whether the panel has an Origin or Set-origin key, and whether you
   used it.

**H1. What the USB device offers.**

```bash
lsusb | grep 0483:5750
lsusb -v -d 0483:5750 2>/dev/null | grep -E 'bInterfaceClass|bInterfaceProtocol|bEndpointAddress|Transfer Type'
ls -l /dev/usb/lp*
```

- An endpoint line with `IN` (for example `0x81 EP 1 IN`) means the cutter
  could answer queries (U4). `bInterfaceProtocol 2` means bidirectional.
- `/dev/usb/lp0` existing means raw tests work today with no new code (U8).
- If there is no `lp0`, skip Part B. The next task builds `vevor-cut --raw`
  first, then Part B is run with the `r` helper from Part D.

Define the raw-send helper. It sends exactly the bytes you give it, with no
`IN;` and no return to origin:

```bash
hp() { printf '%s' "$1" | sudo tee /dev/usb/lp0 >/dev/null; }
```

Any `vevor-cut` send detaches the kernel printer driver, and `lp0`
disappears until the cutter is unplugged and plugged back in. So do Part B
before Part C. If `lp0` vanishes, replug.

## Part B: raw moves (pen-up)

**H2. Which way is +X?**

```bash
hp 'PU400,0;'
```

- Which way did it move: the carriage left or right, or the paper in or
  out?
- How far? It should be about 10 mm from the start tick.
- If nothing moved, try `hp 'IN;PU400,0;'`, record that it needed `IN;`,
  and note it before going on.

**H3. Which way is +Y?**

```bash
hp 'PU400,400;'
```

It should move only along the other axis, by about 10 mm. Record the
direction.

**H4. Does the position persist between sends?**

```bash
hp 'PU0,0;'
hp 'PU400,0;'
hp 'PU400,0;'
```

- After the first `PU400,0;` the head is 10 mm out.
- After the second, did it stay put (position persists, as hoped) or go out
  another 10 mm, to 20 mm (each send restarts coordinates)?

```bash
hp 'PU0,0;'
```

Is it back exactly on the start ticks?

**H5. What does `IN;` do?**

```bash
hp 'PU400,0;'
hp 'IN;'
```

Did the head move when `IN;` was sent? If so, where to?

```bash
hp 'PU0,0;'
```

- Went back to the start ticks: `IN;` keeps the origin.
- Stayed where it was: `IN;` made the current spot the new origin.
- Somewhere else: say where.

If the origin moved, note it. Then move the head back to the start
ticks with the panel, set the origin there with the panel as in H0, and go
on.

**H6. Relative and negative moves.**

```bash
hp 'PR400,0;'
hp 'PR400,0;'
```

Is it 20 mm out in total (relative moves work)? Or did it not move, or move
differently?

```bash
hp 'PR-400,0;'
```

Back to 10 mm?

```bash
hp 'PU0,0;'
hp 'PU-400,0;'
```

Did it go 10 mm past the start the other way (negative coordinates allowed),
not move (clamped or ignored), or something else?

```bash
hp 'PU0,0;'
```

**H7a. Does just opening the USB device move the head?**

```bash
hp 'PU400,400;'
sudo vevor-cut --info
```

`--info` opens the device and sends nothing. Did the head move? Then return
to the start:

```bash
hp 'PU0,0;'
```

**H8. Can it report its position?** Only if H1 showed an IN endpoint.

```bash
hp 'PU400,0;'
hp 'OA;'
sudo timeout 3 cat /dev/usb/lp0 | xxd | head
hp 'OI;'
sudo timeout 3 cat /dev/usb/lp0 | xxd | head
hp 'PU0,0;'
```

Any bytes, such as `400,0,0` for `OA;` or a model name for `OI;`? Or
nothing, or an I/O error?

**H10. Many small moves in a row.**

```bash
for i in 1 2 3 4 5 6 7 8 9 10; do hp "PU$((i*40)),0;"; done
```

The head should step 1 mm ten times and end exactly 10 mm out. Did any step
get lost, or did they bunch up? Then:

```bash
hp 'PU0,0;'
```

## Part C: with today's `vevor-cut` (draws on paper)

**H9. Real units per mm** (optional). Pen in the holder, or blade on paper.

```bash
printf 'PU200,100;PD200,300;PU4200,100;PD4200,300;PU600,200;PD800,200;PU600,4200;PD800,4200;PU0,0;' > /tmp/h9.hpgl
sudo vevor-cut --force /tmp/h9.hpgl
```

This draws two short ticks 4000 units apart along X, and two along Y. At
40 units/mm both gaps are exactly 100.0 mm. Measure tick centre to tick
centre:

- X gap = ___ mm. Expect 100.0. If it is about 99.5, the machine is about
  39.8 units/mm, which matches the 101 mm Inkcut box.
- Y gap = ___ mm.

**H13. Do the crosshairs print?** No measuring needed.

1. Print `test-svg/pnc-demo-letter.pdf` (or a sheet of your own) on plain
   letter paper at **100 % / Actual size**.
2. Are all three crosshairs there, top-left, top-right and bottom-left,
   with the crossing point clearly printed? A clipped arm end near the
   paper edge is fine.
3. Optional, only if curious: measure crosshair 1 → 2 (expect 203.2 mm)
   and 1 → 3 (expect 266.7 mm). Print-and-cut doesn't need these numbers.

**H11. How the letter sheet sits in the cutter.**

1. Load the H13 print, or a letter label sheet, the way you plan to load
   stickers.
2. Do the pinch rollers grip it?
3. Using the H2/H3 directions, draw pencil arrows on the sheet for +X and
   +Y.
4. Record two things, for example "+X = page left→right, +Y = page
   bottom→top":
   - Moving right along the page (crosshair 1 → 2) is which machine
     direction?
   - Moving down the page (crosshair 1 → 3) is which machine direction?
5. Which page corner is nearest the cutter's origin side?

**H12. Can you put the blade tip on a cross centre?** Needs `lp0`. Replug
the cutter if `vevor-cut` was used.

1. With the H13 print loaded, jog with absolute moves until the blade tip
   is on the centre of crosshair 1. Change the numbers in steps (40 units =
   1 mm, 4 units = 0.1 mm), for example:

   ```bash
   hp 'PU1200,800;'
   ```

2. Can you see the tip against the cross lines well enough to centre it to
   about 0.2 mm?
3. Poke a dot at the current position (use your last numbers):

   ```bash
   hp 'PD1200,800;PU1200,800;'
   ```

   Is the dot on the crossing? If not, about how far off is it?
4. Does the blade's swivel stay put while the head moves pen-up? Move 10 mm
   away and back, then poke again at the same numbers:

   ```bash
   hp 'PU1600,800;'
   hp 'PU1200,800;'
   hp 'PD1200,800;PU1200,800;'
   ```

   Is the second dot on top of the first (the swivel held), or a little
   apart (it turned)?
5. Return to the start:

   ```bash
   hp 'PU0,0;'
   ```

## Part D: after the next task adds `vevor-cut --raw` and `--session`

```bash
r() { printf '%s' "$1" | sudo vevor-cut --raw -; }
```

- If Part B was skipped (no `lp0`), run H2–H6 and H10 now with `r` in place
  of `hp`.
- **H7. Does a full USB connection reset anything?** Each `r` call opens,
  claims, sets configuration and closes the device.

  ```bash
  r 'PU400,400;'
  r 'PU400,400;'
  r 'PU0,0;'
  ```

  The second call should not move the head, and the third should land on
  the start ticks.

- **H14. Session mode.**

  ```bash
  sudo vevor-cut --session
  ```

  Then type `PU400,0;` and Enter, `PU400,400;` and Enter, `PU0,0;` and
  Enter, then Ctrl-D. Each line should print `ok …` and move the head
  straight away.

## Part E: vevor-pnc v2 (4 marks, quick/full, drift test, print)

Use a sheet made with 4 crosshairs (the sticker-sheet maker, or the demo job
`test-svg/jobs/2026-12-25-pnc-demo-4-marks`). Start with `vevor-pnc serve`
(no argument opens the job library).

- **H15. Print.** In the library, leave Quality High, Paper Stationery,
  Copies 1, and click **Print** on the job. The page should show an `lp`
  job id. Check the printed sheet: actual size (measure mark 1 → mark 2:
  7.27 in on the standard layout), colour, all 4 crosshairs printed.
- **H16. First full run (saves the calibration).** Click **Cut this**.
  Connect, do the arrow check, click **Full**, then set marks 1, 2, 3 and 4
  (jog onto each crosshair; **Go near** helps). Every residual should be
  green and under 0.5 mm, and the page should say "Saved the machine
  calibration … X/Y ratio …, skew …". Write down the ratio and skew. If it
  refuses: **Go to** each mark, re-set the one that's off the cross (or
  reload the paper if it moved). Then **Pen test** on plain paper, or Cut.
- **H17. Drift test.** Right after registering, set Passes 5 and click **Run
  drift test**. When it stops over mark 1, look: still on the cross? Click
  **Go to mark 4**: still on that cross? Answer **Still on the cross** or
  **Moved**. With a pen loaded, tick "draw a 1 mm cross" and run it again:
  the drawn crosses should sit on the printed ones.
- **H18. Everyday quick run.** Load a new sheet, set the panel origin, open
  the job, Connect, arrow check, click **Quick**, set marks 1 and 4. Click
  **Go to mark 2** and **Go to mark 3**: the tip should land on those crosses
  (it uses the H16 calibration). Note how far off each one is, then Pen test
  or Cut.

## Results (write your answers here)

| Test | Question | Answer |
|---|---|---|
| H0 | Panel origin key used? | |
| H1 | IN endpoint? `bInterfaceProtocol`? `/dev/usb/lp0` present? | |
| H2 | +X direction, distance for 400 units | |
| H3 | +Y direction, distance | |
| H4 | Second `PU400,0;`: stayed, or moved again? Back on ticks after `PU0,0;`? | |
| H5 | `IN;` moved the head? Origin kept or reset? | |
| H6 | `PR` works? Negative `PU` allowed, clamped or ignored? | |
| H7a | `vevor-cut --info` moved the head? | |
| H8 | `OA;`/`OI;` reply bytes? | |
| H10 | Ten 1 mm steps: all there, ended at 10 mm? | |
| H9 | X gap, Y gap (mm) | |
| H13 | All three crosshair centres printed? (optional: 1→2, 1→3 in mm) | |
| H11 | Rollers grip a letter sheet? Page right = machine ___, page down = machine ___, origin corner | |
| H12 | Tip centred to ~0.2 mm? Poke dot on the crossing? Second dot on the first (swivel held)? | |
| H7 | (Part D) Position kept across `--raw` calls? | |
| H14 | (Part D) Session lines move immediately? | |
| H15 | (Part E) `lp` job id shown? Printed at actual size (mark 1→2 = 7.27 in), colour, 4 crosshairs? | |
| H16 | (Part E) Full: residuals (mm), saved ratio and skew | |
| H17 | (Part E) Drift: still on the cross at mark 1 and mark 4 after 5 passes? Pen crosses on the printed ones? | |
| H18 | (Part E) Quick: how far off is the tip at marks 2 and 3 (mm)? | |
