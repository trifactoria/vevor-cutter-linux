# Painting stencils for three canvases (stars surfing a wave)

`vevor-stickers canvas MOCKUP.png` turns a flat-colour picture of three
canvases side by side (cream gaps between them) into a vevor-pnc vinyl project
with one page per stencil. Each page is a 12 x 15 in sheet of low-tack stencil
vinyl with the 11 x 14 in canvas centred on it. The command also writes renders
of the painted canvases and an `instructions.pdf`.

```
vevor-stickers canvas ~/Pictures/canvases-mockup.png \
    --name "Canvases: stars on waves" --slug canvases-stars-on-waves
# -> ~/Stickers/jobs/<date>-canvases-stars-on-waves/
#    job.json (paper: vinyl, 9 pages), pages/<canvas>-<n>-<layer>/{cut.svg,preview.png},
#    canvas-left|middle|right.png, canvas-foam-continuity.png, instructions.pdf, report.json
```

The design is built in. Three stars surf a wave that crashes toward the viewer,
as if you stood under it:

* the foam row sits low and looms, with foam and water taking at most about
  the lower 40% of the canvas;
* a big star rides just above the foam;
* only the top of the water shows below the foam.

The left canvas has a tilted star. The middle one has an upright star and a fan
of water lines coming toward you. The right canvas is the mirror of the left.
The picture supplies the colours, the star shapes and the water. The foam is
drawn.

## The painted canvases

![left](img/canvas-left.png) ![middle](img/canvas-middle.png) ![right](img/canvas-right.png)

These are rendered from the cut windows (filled from the cut paths, in painting
order) and cropped to the canvas.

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
stencil: every band is bordered by paint that is already dry.

A canvas that already has a brighter blue on it (not `#86CEFD`) gets one or two
coats of baby blue first. Otherwise the bands and the shading come out a
different blue from what the design shows.

## Composing on 11 x 14 in

A canvas in the picture is about 1:1.8, while the canvas itself is 11:14. Each
layer is placed on its own (all numbers are in `Design` and in the job's
`report.json`):

* **Foam: one wave line across the three canvases.** Equal bubbles (3.0 x 2.8 in,
  each with a shading crescent) sit every 2.9 in along one wave line. The line is
  measured as if the canvases touched (left 0-11 in, middle 11-22, right 22-33).
  It is highest in the middle: the middle bubble's top is at 8.5 in. It drops
  0.6 in by the outer edges, and each bubble tilts with it (at most about 4°).
  The middle shows 3 whole bubbles plus a part bubble at each edge. Each side
  canvas shows 3 whole bubbles, a part bubble at the inner edge and a sliver at
  the outer edge. A bubble on a seam is the same bubble on both canvases, so the
  foam is continuous there. A 2.5 mm blue strip separates overlapping bubbles;
  the ones nearer the middle are in front.

| edge | foam top | foam bottom |
|---|---|---|
| inner edges (left canvas right edge = middle left edge; middle right edge = right canvas left edge) | **8.60 in** | **11.38 in** |
| outer edges of the side canvases | 9.44 in | 11.72 in |

(inches from the top of the canvas)

* **Water**: it keeps the canvas-width scale (0.0219 in per px of the tested
  picture) and starts under the foam: the bottom of the picture's middle bubble
  falls at the bottom of the drawn one. The bottom is simply cut off by the
  canvas edge, so about 2.7 in of water shows under the middle bubble and 240 px
  of the picture's water are dropped. On the side canvases the traced water sits
  1.4 in higher (`side_water_shift`), so the picture's own, bigger side foam ends
  under the drawn bubbles.
* **Stars**: traced from the picture. The middle star is 6.5 in wide; the side
  stars use the same scale (6.0 in wide). Each is lowered until only 0.3 in of
  sky is left above the foam. The middle star's top is then at 2.57 in, the side
  stars' at 2.43 in.

## Layers and stencils

Painting order and why:

0. **Base coat, baby blue, no stencil.** The sky is the largest area, and the
   blue bands and bubble shading are the same blue, so they need no paint of
   their own: every stencil just keeps them covered.
1. **Water (dark pink).** The windows are the pink. They reach 0.5 mm under the
   white (`TRAP_MM`), so a small shift leaves no blue gap between the pink and
   the white lines.
2. **Stars (pale pink).** Windows on blue only, clear of the foam.
3. **Foam (white).** Bubbles and water lines in one sheet. The white goes over
   the blue and over the 0.5 mm pink trap.

That is 3 stencils per canvas, the fewest possible for 3 colours on a base coat.
There is no 4th stencil for the bands (see Colours above). A positive mask
version (cut-out shapes stuck down as masks) is not recommended for any layer:
every layer is many small shapes on a large background, so negative stencils
with transfer tape keep them registered, while loose masks would each have to be
placed by eye.

### The sheet

* **12 x 15 in, canvas centred** (`SHEET_MARGIN_IN` 0.5 in of vinyl round it).
  The sheet outline is cut last (the `sheet` group of `cut.svg`); the page's weed
  box option isn't needed.
* **Shapes run to the canvas edge and 1/4 in past it** (`BLEED_IN`), so the paint
  carries over the edge. The margin folds down the canvas sides. There is no
  hand-painted band.
* **Corner ticks**: eight short open cuts, two at each corner, lying on the
  canvas edge lines, 0.30-0.46 in out from the corner (in the margin, past the
  bleed). Lay the sheet so the canvas edges run along them.
* **Registration windows**: 1/4 in circles inside the canvas, centred 0.9 in from
  its top and from each side, the same on every sheet and clear of every shape.
  With stencil 1 on, make a light pencil dot through each. Later sheets go on
  with the dots centred, and at the end you dab blue over the dots.
* **Window width**: every window is at least 2.5 mm wide (`MIN_WINDOW_MM`). Pink
  slivers thinner than that are painted white with the lines next to them, or
  stay blue next to a band.
* **Islands**: some shading crescents sit fully inside a bubble window. Keep
  them on the backing when weeding and transfer the sheet with transfer tape over
  the whole sheet. The page description gives the count.
* **Vinyl width**: the sheet is 12 in across, so with the default 10 mm vinyl
  offset it needs vinyl at least 315 mm (about 13 in) wide. A 12 in roll is too
  narrow.

### Thin water lines (widened to 4 mm)

Water lines narrower than 4 mm in the picture are widened to 4 mm (a 4 mm disc
rolled along the thin parts, growing into the pink and the bands, never into the
foam). With the water cropped, these remain on the tested picture, all on the
middle canvas and mirrored left/right:

| width in the picture | where (x, y in from the canvas top left) |
|---|---|
| 2.7 mm | (1.9, 13.8), (9.1, 13.8) |
| 3.1 mm | (5.3, 13.0), (5.7, 13.0) |
| 3.5 mm | the long fan lines (2.7, 12.9), (8.3, 12.9) |
| 3.8-3.9 mm | (1.4, 11.5), (9.6, 11.5), (5.2, 12.3), (5.8, 12.3), (5.5, 14.3) |

The side canvases have no line under 4 mm left in view. `report.json` lists them
for any picture, with the other notes (specks dropped, slivers moved, star
size and place).

## Stencil pages

| | 1 water | 2 stars | 3 foam |
|---|---|---|---|
| left | ![](img/canvas-stencil-left-1-water.png) | ![](img/canvas-stencil-left-2-stars.png) | ![](img/canvas-stencil-left-3-foam.png) |
| middle | ![](img/canvas-stencil-middle-1-water.png) | ![](img/canvas-stencil-middle-2-stars.png) | ![](img/canvas-stencil-middle-3-foam.png) |
| right | ![](img/canvas-stencil-right-1-water.png) | ![](img/canvas-stencil-right-2-stars.png) | ![](img/canvas-stencil-right-3-foam.png) |

Each preview shows the sheet on the left (the vinyl, the windows in the paint
colour, the cut lines in red, the canvas edge dashed, the area past the edge in
grey) and the canvas after that step on the right. The right pages are the left
ones mirrored (x → 12 - x on the sheet), written as separate pages so nothing
has to be flipped at the cutter.

## Cutting and painting

* In vevor-pnc, pick a page (vinyl, no marks, true size). Load vinyl at least
  13 in wide and set the origin at its top-left corner.
* Weed the windows and the two small circles, keep the islands, and put transfer
  tape over the whole sheet. Lay the sheet on the canvas with the canvas edges
  along the corner ticks, burnish, peel the tape, and fold the margin down the
  sides.
* Seal the edges: a thin coat of the colour under the window edge (blue for
  stencils 1 and 2, blue and pink for 3, or clear matte medium), left to dry.
  Then paint 2-3 thin coats, dabbing, carrying the paint over the canvas edge.
* Peel when the last coat is touch dry but not hard (15-30 minutes for acrylic).
  Let it dry fully before the next sheet.

`instructions.pdf` has the colour chips, the order, the technique and a picture
per step for each canvas.

## Code, tests, pictures

* `stickers/canvas.py`: `compose` (clusters, panels, warp, foam, stars),
  `stencil_windows`, `write_project`, `Design` (the layout numbers and the wave
  line: `all_bubbles`, `bubbles(canvas)`, `seam()`), `demo_mockup()` (the drawn
  stand-in for tests: never commit a user's picture). The raster covers the
  canvas plus `RASTER_MARGIN_IN`; cut paths are in sheet inches.
* Tests: `tests/test_canvas_stencils.py` checks:
  - the 9 pages, all vinyl;
  - cut paths within 12 x 15 in;
  - windows only in the canvas plus its 1/4 in bleed, with the water and foam
    running past the canvas edges;
  - 8 corner ticks, identical on every page, in the margin;
  - foam in the lower ~40% of the canvas;
  - no window under 2.5 mm;
  - white lines at least 4 mm;
  - identical registration circles inside the canvas, clear of the shapes;
  - the right pages = the mirrored left ones;
  - foam heights matching at the edges;
  - stars clear of the foam;
  - one bubble size, even spacing, slight tilt, about 3 whole bubbles per canvas
    and the seam bubble shared;
  - a cut of one page on the SimulatedCutter.

  The tests run on the stand-in, and also on the real picture when
  `$VEVOR_CANVAS_MOCKUP` is set.
* Pictures: `scripts/canvas-pictures.py OUT_DIR [MOCKUP]`.
