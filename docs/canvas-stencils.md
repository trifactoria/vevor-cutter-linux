# Painting stencils for three canvases (stars on waves)

`vevor-stickers canvas MOCKUP.png` turns a flat-colour picture of three
canvases side by side (cream gaps between them) into a vevor-pnc vinyl project:
one page per stencil, every page an 11 x 14 in sheet of low-tack stencil vinyl
with the shapes as windows. It also writes renders of the painted canvases and an
`instructions.pdf`.

```
vevor-stickers canvas ~/Pictures/canvases-mockup.png \
    --name "Canvases: stars on waves" --slug canvases-stars-on-waves
# -> ~/Stickers/jobs/<date>-canvases-stars-on-waves/
#    job.json (paper: vinyl, 9 pages), pages/<canvas>-<n>-<layer>/{cut.svg,preview.png},
#    canvas-left|middle|right.png, canvas-foam-continuity.png, instructions.pdf, report.json
```

The design is built in: a star in the sky over a row of foam bubbles, with pink
water below that has white lines and blue bands. The left canvas has a tilted
star and 3 bubbles, the middle one an upright star, 5 bubbles and a fan of water
lines, and the right canvas is the mirror of the left one. The picture supplies the
colours, the star shapes and the water. The foam is drawn.

## The painted canvases

![left](img/canvas-left.png) ![middle](img/canvas-middle.png) ![right](img/canvas-right.png)

These are rendered from the cut windows (filled from the cut paths, in painting
order), with the 0.5 in edge band as designed.

![foam continuity](img/canvas-foam-continuity.png)

## Colours

The picture is split into k-means colour clusters (OpenCV), and each paint takes
its nearest cluster. Here is what the tested mockup holds (share of all pixels):

| cluster | share | paint |
|---|---|---|
| `#87CEFD` | 29 % | baby blue `#86CEFD`: sky and base coat |
| `#F994B4` | 26 % | dark pink `#F994B4`: water |
| `#FEF4E5` | 16 % | cream gaps between the canvases (not painted) |
| `#FDC9D7` | 13 % | pale pink `#FDC1D2`: stars |
| `#FDFDFD` | 11 % | white `#FEFEFE`: foam and water lines |
| `#B1DEFC` | 4 % | **accent**: bubble shading and the bands in the water |

The accent is a separate, paler blue (about 40 levels lighter in red than the
sky), not the same blue. The stencils leave it covered on every sheet, so it
keeps the base coat. On the canvas it is therefore the sky blue, which keeps the
paint count at 4 (the renders show it that way). A paler accent would need a 5th
paint (baby blue plus white) dabbed into the bands at the end. It doesn't need a
stencil: every band is bordered by paint that is already dry, and none is thinner
than a brush.

A canvas that already has a brighter blue on it (not `#86CEFD`) gets one or two
coats of baby blue first. Otherwise the bands and the shading come out a
different blue from what the design shows.

## Recomposing for 11 x 14 in

A canvas in the picture is about 1:1.8, while the canvas itself is 11:14
(1:1.27). Nothing is cropped away from the stars or the foam. Each layer is
placed on its own:

* **Width**: each canvas of the picture is scaled to 11 in. The vertical frame is
  shared by all three: scale `11 / middle width` (0.0219 in per px on the tested
  picture).
* **Sky**: everything above the foam is dropped, and the stars are placed on
  their own. The middle star is 5 in wide (`STAR_W_IN`), and the side stars use
  the same scale. The middle star sits 1.0 in from the top, raised just enough to
  keep 0.3 in of sky above the foam (0.82 in on the tested picture). It is never
  raised above 0.75 in: past that it shrinks a little instead. The side stars sit
  1.25 in from the top.
* **Foam**: the top of the middle bubble is at 5.3 in. The water is placed so
  that the bottom of the picture's middle bubble (its white rim under the shading
  crescent) falls at the bottom of the drawn one. The water lines then start
  under the new foam.
* **Water**: from there down the water is kept at full scale for a moment, then
  eased (quadratic: the slope goes from 1 to 1/2 at the bottom), with a little of
  the bottom cropped (19 px of the tested picture). The fan still converges, and
  the arcs keep their shape near the foam. On the side canvases the traced water
  sits 0.45 in higher (`side_water_shift`), so the picture's own, lower foam ends
  under the drawn bubbles.

### The foam: one wave line across the three canvases

The bubbles are drawn as vector shapes, not traced, so that they are uniform:

* **Middle**: 5 circles 2.35 in apart. The centre one has r = 1.5 in and the
  other four r = 1.4 in (nearly equal: the centre one is a little bigger and a
  little higher). The outer two are cut by the canvas edges.
* **Sides**: 3 identical ellipses (2.1 x 1.75 in half axes, tilted 12° up
  toward the middle), 3.85 in apart, each one further out sitting 0.6 in lower.
* Each bubble has a shading crescent (the bubble at 85 % minus a 90 % copy raised
  by 0.46 of its height), so its rim is white. Where a bubble overlaps one behind
  it, a 2.5 mm blue strip separates them (the bubbles nearer the middle are in
  front).
* The inner side bubble is solved so that it crosses the canvas edge at exactly
  the heights where the middle's outer bubble crosses it:

| edge | foam top | foam bottom |
|---|---|---|
| inner edges (left canvas right edge = middle left edge, middle right edge = right canvas left edge) | **6.10 in** | **8.40 in** |
| outer edges of the side canvases | 7.66 in | 9.66 in |

(inches from the top of the canvas)

## Layers and stencils

Painting order and why:

0. **Base coat, baby blue, no stencil.** The sky is the largest area, and the
   blue bands and bubble shading are the same blue, so they need no paint of
   their own: every stencil just keeps them covered.
1. **Water (dark pink).** The windows are the pink. They reach 0.5 mm under the
   white (`TRAP_MM`), so a small shift leaves no blue gap between the pink and
   the white lines.
2. **Stars (pale pink).** Windows on blue only, 0.3 in clear of the foam.
3. **Foam (white).** Bubbles and water lines in one sheet. The white goes over
   the blue and over the 0.5 mm pink trap.

That is 3 stencils per canvas, the fewest possible for 3 colours on a base coat.
There is no 4th stencil for the bands (see Colours above). A positive mask
version (cut-out shapes stuck down as masks) is not recommended for any layer:
every layer is many small shapes on a large background, so negative stencils
with transfer tape keep them registered, while loose masks would each have to be
placed by eye.

Every sheet:

* is 11 x 14 in with the sheet outline cut last (the `sheet` group of `cut.svg`).
  The page's weed box option isn't needed;
* has no window within 0.5 in of the edge (`BORDER_IN`): the vinyl needs a frame
  to stay in one piece, and the sheet edge goes on the canvas edge. **The 0.5 in
  edge band is painted by hand last**, carrying each shape straight out to the
  edge and round the sides;
* has two registration windows, 1/4 in circles centred 0.9 in from the top and
  0.9 in from each side, identical on every sheet and clear of every shape. With
  stencil 1 on, make a light pencil dot through each. Later sheets go on with the
  dots centred, and at the end you dab blue over the dots;
* has windows at least 2.5 mm wide (`MIN_WINDOW_MM`). Pink slivers thinner than
  that are painted white with the lines next to them, or stay blue next to a band;
* may have islands (shading crescents fully inside a bubble window). Keep them on
  the backing when weeding and transfer the sheet with transfer tape over the
  whole sheet. The page description gives the count.

### Thin water lines (widened to 4 mm)

Water lines narrower than 4 mm in the picture are widened to 4 mm (a 4 mm disc
rolled along the thin parts, growing into the pink and the bands, never into the
foam). The tested picture had these:

| canvas | width in the picture | where (x, y in from the top left) |
|---|---|---|
| middle | 1.5 mm | the centre line (5.5, 12.5) |
| middle | 2.9 mm | the long fan lines (3.5, 11.2) and (7.5, 11.2) |
| middle | 3.0 mm | fan lines (3.1, 12.0), (7.9, 12.0), (5.2, 12.7), (5.8, 12.7) |
| middle | 3.3 mm | inner lines under the centre bubble (5.3, 9.7), (5.7, 9.7) |
| middle | 3.9 mm | (4.0, 9.5), (7.0, 9.5) |
| left (and right, mirrored) | 1.8 mm | a short piece at (4.7, 9.6) |
| left (and right) | 2.7-3.0 mm | the arcs at (10.4, 12.7) and (5.1, 13.6) |

`report.json` in the job folder lists them for any picture, with the other
notes (specks dropped, slivers moved, star raised).

## Stencil pages

| | 1 water | 2 stars | 3 foam |
|---|---|---|---|
| left | ![](img/canvas-stencil-left-1-water.png) | ![](img/canvas-stencil-left-2-stars.png) | ![](img/canvas-stencil-left-3-foam.png) |
| middle | ![](img/canvas-stencil-middle-1-water.png) | ![](img/canvas-stencil-middle-2-stars.png) | ![](img/canvas-stencil-middle-3-foam.png) |
| right | ![](img/canvas-stencil-right-1-water.png) | ![](img/canvas-stencil-right-2-stars.png) | ![](img/canvas-stencil-right-3-foam.png) |

The right pages are the left ones mirrored (x → 11 - x), written as separate
pages so nothing has to be flipped at the cutter.

## Cutting and painting

* In vevor-pnc, pick a page (vinyl, no marks, true size). Load vinyl at least
  12 in wide and set the origin at its top-left corner. With the default
  10 mm offset the 11 in sheet needs 289 mm across.
* Weed the windows and the two small circles, keep the islands, and put transfer
  tape over the whole sheet. Line the sheet edges up with the canvas edges,
  burnish, and peel the tape.
* Seal the edges: a thin coat of the colour under the window edge (blue for
  stencils 1 and 2, blue and pink for 3, or clear matte medium), left to dry.
  Then paint 2-3 thin coats, dabbing.
* Peel when the last coat is touch dry but not hard (15-30 minutes for acrylic).
  Let it dry fully before the next sheet.

`instructions.pdf` has the colour chips, the order, the technique and a
picture per step for each canvas.

## Code, tests, pictures

* `stickers/canvas.py`: `compose` (clusters, panels, warp, foam, stars),
  `stencil_windows`, `write_project`, `Design` (all the layout numbers),
  `demo_mockup()` (the drawn stand-in for tests: never commit a user's picture).
* Tests: `tests/test_canvas_stencils.py` checks the 9 pages, cut paths within
  11 x 14 in, windows off the border, no window under 2.5 mm, white lines at
  least 4 mm, identical registration windows clear of the shapes, the right =
  mirrored left, the foam heights at the edges, the stars clear of the foam,
  uniform bubbles, and a cut of one page on the SimulatedCutter. It runs on the
  stand-in, and also on the real picture when `$VEVOR_CANVAS_MOCKUP` is set.
* Pictures: `scripts/canvas-pictures.py OUT_DIR [MOCKUP]`.
