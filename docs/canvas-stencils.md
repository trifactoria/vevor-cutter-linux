# Painting stencils for three canvases (stars surfing a wave)

`vevor-stickers canvas DRAWING.jpg` traces a photo of a pencil outline
drawing of three canvases side by side and turns it into a vevor-pnc vinyl
project, with one page per stencil. Each page is a 12 x 15 in sheet of
low-tack stencil vinyl with the 11 x 14 in canvas centred on it. The command
also writes the traced outlines on the drawing, renders of the painted
canvases and an `instructions.pdf`.

```
vevor-stickers canvas ~/Pictures/canvases-outline.jpg --mockup ~/Pictures/canvases-mockup.png \
    --name "Canvases: stars on waves" --slug canvases-stars-on-waves
# -> ~/Stickers/jobs/<date>-canvases-stars-on-waves/
#    job.json (paper: vinyl, 9 pages), pages/<canvas>-<n>-<layer>/{cut.svg,preview.png},
#    canvas-overlay-left|middle|right.png, canvas-left|middle|right.png,
#    canvas-foam-continuity.png, instructions.pdf, report.json
```

`--side left|right` picks the side canvas to trace (default `auto`: the one
that traces cleaner); the other is its exact mirror. `--mockup` is optional:
the paints are fixed (below), and the mockup's colour clusters only go in
`report.json` as a check.

**Everything is traced, nothing is redrawn.** The stars, the foam bubbles, the
water arcs and fan lines and the crescents between double arcs all come from
the pencil lines. The bubbles keep the size, shape and place they are drawn
with, so the foam looks the way it is drawn, not uniform. The outlines are then
only smoothed: the wobble of the hand and the pixel steps go, real corners
stay, and the smoothed line stays within about 1 mm of the traced one.

## Tracing (`stickers/canvastrace.py`)

1. **Darkness.** The paper brightness (a wide blur of the photo) minus each
   pixel, so uneven light on the page doesn't matter.
2. **Frames.** The three biggest closed line drawings are the frames. Each
   frame is a quadrilateral in the photo, because the photo isn't square on.
   It is rectified to 11 in wide, at the height its own sides give. The corners
   are moved in by half a stroke, so the frame line's middle is the canvas edge.
3. **Lines.** Pencil is darkness over a threshold, with specks dropped. A line
   end that stops just short of another line (up to `GAP_IN`, 3 mm) is carried
   on to it.
4. **Faces.** The faces are the paper areas between the lines. A hairline
   channel of paper inside a doubled stroke (under `CHANNEL_IN`, 1 mm) doesn't
   join two faces. Every pencil pixel goes to the nearest face, so neighbouring
   faces meet along the middle of each stroke.
5. **What each face is.** This is read from the structure, painted the way the
   colour mockup paints each kind of area:
   * the face at the top is the sky;
   * a face bordered only by sky is a star;
   * the faces under the sky are foam;
   * the rest is water;
   * a thin, curved water face along a bubble's edge (between a double arc) is
     an accent crescent: the bubble's shadow band.
6. **Smoothing** (`smooth_outline`). Each face outline is split at its real
   corners: star points, and where three faces meet. Each stretch is then
   smoothed with a shrink-compensated gaussian (2G - GG). The strength is chosen
   point by point: as strong as possible (up to 8 mm) while staying within
   `TOL_MM` (1 mm) of the traced outline, blended along the outline. Long gentle
   curves lose all their wobble, and tight turns keep their shape.
7. **Check** (`deviation`). This measures how far the smoothed outlines are
   from the middle of the pencil lines (the skeleton): the largest distance, the
   99th percentile, and the largest away from junctions. At a junction, two
   strokes run together into one, at the tips of crescents and wedges. A free
   line end, where faces meet over open paper, is left out.

The overlay pictures show the smoothed outlines in red on the drawing,
cropped to each canvas window. On the mirrored canvas, the red is the mirror of
the traced side, drawn over that side's own drawing.

![overlay left](img/canvas-overlay-left.png) ![overlay middle](img/canvas-overlay-middle.png) ![overlay right](img/canvas-overlay-right.png)

(The pictures here come from the drawn stand-in, `canvas.demo_drawing()`,
never from a user's photo. Its right frame is drawn less cleanly on purpose:
a wobble and two stray marks. So the left one is traced.)

### Results on the tested drawing

On the tested photo (4000 x 3000 px, the frames about 1030 px wide):

* **Traced side.** The left canvas is traced (99th percentile 0.95 mm against
  1.04 mm for the right). The right canvas is the left one mirrored.
* **Smoothed outlines against the pencil lines**, within the canvas windows:

  | canvas | 99% of points within | largest |
  |---|---|---|
  | left | 0.95 mm | 1.3 mm |
  | middle | 1.3 mm | 2.2 mm (1.6 mm away from junctions) |

  The largest ones are at the tips of wedges, where two strokes merge into one
  thick line.
* **Not followed.** The thin partial bubble right on the left canvas's right
  edge is narrower than the frame line band (0.1 in), so it is not a face of
  its own. On the canvas it is part of the egg next to it.

## The painted canvases

![left](img/canvas-left.png) ![middle](img/canvas-middle.png) ![right](img/canvas-right.png)

These are rendered from the cut windows (filled from the cut paths, in painting
order) and cropped to the canvas.

![foam continuity](img/canvas-foam-continuity.png)

## Colours

| area | paint |
|---|---|
| sky | baby blue `#86CEFD`: the base coat |
| water | dark pink `#F994B4` |
| stars | pale pink `#FDC1D2` |
| foam and water lines | white `#FEFEFE` |
| accent | kept covered on every stencil, so it stays the base-coat blue |

Accent areas:

* the crescents between double arcs (a bubble's shadow band);
* a shading crescent in each whole bubble;
* a 2.5 mm strip between overlapping bubbles.

The drawing has no shading in the bubbles. The shading crescent takes the
mockup's shading form (the bubble outline at 85%, minus a "smile": the outline
at 90.5%, raised by 0.46 of the half height). It is laid in each traced bubble
outline, so it follows the bubble's own shape. Bubbles that the canvas edge
cuts off (more than a quarter of the outline on the frame edge) get none.

Every pencil line in the water becomes a white line `MIN_LINE_MM` (4 mm) wide,
centred on the line. That includes the lines between water and foam, where the
white joins the bubble.

## Composing on 11 x 14 in

The drawing keeps its own scale: the frame's width is the canvas width. A frame
in a drawing like this is about 1:2, while the canvas is 11:14. So each canvas
is a 14 in tall window of its frame:

* **Sky trimmed above.** The middle window starts so that the middle canvas's
  foam top is at `FOAM_TOP_IN` (8.5 in), the lower ~40% of the canvas.
* **Water cut off below** by the canvas bottom, so the wave looms over the
  viewer.
* **Seams.** The side canvas's window is nudged up or down against the
  middle's, by the least amount (least squares) that makes the foam meet at the
  seams. That is the top and bottom of the foam, 0.15 in in from each edge, at
  both seams. The middle's two edges are not quite level in a hand drawing, so a
  remainder is left; it is reported.
* **Stars** stay where they are drawn, at the drawn size.

| tested drawing | |
|---|---|
| nudge of the side windows | **+1.18 in** (the side drawing's foam sits that much lower in its frame than the middle's) |
| foam at the seams, top / bottom from the canvas top | middle left edge 9.52 / 11.93 in, middle right edge 9.10 / 11.91 in, side inner edges 9.40 / 11.83 in |
| what is left over | -0.13, -0.10 in at the left seam; +0.30, -0.07 in at the right seam |
| stars | middle 7.2 x 7.1 in, top 1.46 in from the canvas top, 6 mm above the foam; sides 5.7 x 6.2 in, top 2.75 in, 29 mm above the foam |

## Layers and stencils

Painting order and why:

0. **Base coat, baby blue, no stencil.** The sky is the largest area, and the
   crescents and strips are the same blue, so they need no paint of their own:
   every stencil just keeps them covered.
1. **Water (dark pink).** The windows are the pink. They reach 0.5 mm under the
   white (`TRAP_MM`), so a small shift leaves no blue gap between the pink and
   the white lines.
2. **Stars (pale pink).**
3. **Foam (white).** The bubbles and the water lines in one sheet. The white
   goes over the blue and over the 0.5 mm pink trap.

### The sheet

* **12 x 15 in, canvas centred** (`SHEET_MARGIN_IN`, 0.5 in of vinyl round
  it). The sheet outline is cut last (the `sheet` group of `cut.svg`).
* **Shapes run to the canvas edge and 1/4 in past it** (`BLEED_IN`), so the
  paint carries over the edge. Past the frame's side edges, the edge column of
  the drawing carries on.
* **Corner ticks.** Eight short open cuts, two at each corner, lie on the
  canvas edge lines, 0.30-0.46 in out from the corner. Lay the sheet so the
  canvas edges run along them.
* **Registration windows.** Two 1/4 in circles sit inside the canvas, centred
  0.9 in from its top and from each side. They are the same on every sheet and
  clear of every shape. With stencil 1 on, make a light pencil dot through each.
  Later sheets go on with the dots centred.
* **Window width.** Every window is at least 2.5 mm wide (`MIN_WINDOW_MM`).
  Pink slivers thinner than that (the tips of the wedges between converging
  lines) are painted white with the lines next to them.
* **Islands.** The shading crescents sit inside the bubble windows. Keep them
  on the backing when weeding, and transfer with tape over the whole sheet.
* **Vinyl width.** With the default 10 mm offset, the 12 in sheet needs vinyl
  about 13 in wide.

## Stencil pages

| | 1 water | 2 stars | 3 foam |
|---|---|---|---|
| left | ![](img/canvas-stencil-left-1-water.png) | ![](img/canvas-stencil-left-2-stars.png) | ![](img/canvas-stencil-left-3-foam.png) |
| middle | ![](img/canvas-stencil-middle-1-water.png) | ![](img/canvas-stencil-middle-2-stars.png) | ![](img/canvas-stencil-middle-3-foam.png) |
| right | ![](img/canvas-stencil-right-1-water.png) | ![](img/canvas-stencil-right-2-stars.png) | ![](img/canvas-stencil-right-3-foam.png) |

Each preview has two panels:

* **The sheet:** the vinyl, the windows in the paint colour, the cut lines in
  red, the canvas edge dashed.
* **The canvas after that step.**

The mirrored canvas's pages are the traced side's pages mirrored (x → 12 - x).
They are written as separate pages, so nothing has to be flipped at the
cutter.

## Cutting and painting

* In vevor-pnc, pick a page (vinyl, no marks, true size). Load vinyl at least
  13 in wide and set the origin at its top-left corner.
* Weed the windows and the two small circles, and keep the islands. Put
  transfer tape over the whole sheet.
* Lay the sheet on the canvas with the canvas edges along the corner ticks.
  Burnish, peel the tape, and fold the margin down the sides.
* Seal the edges with a thin coat of the colour under the window edge, and let
  it dry. Then paint 2-3 thin coats, dabbing.
* Peel when touch dry. Let it dry fully before the next sheet.

## Code, tests, pictures

* `stickers/canvastrace.py`: `trace_drawing` (frames, lines, faces, roles,
  smoothed polygons in frame inches), `smooth_outline`, `deviation`,
  `seam_span`.
* `stickers/canvas.py`:
  * `plan_layout` (traced side, windows, seam nudge);
  * `build_canvas` / `mirror_canvas` (faces to a raster, white lines, strips,
    shading crescents);
  * `stencil_windows`, `write_project`, `overlay_picture`;
  * `demo_drawing()` / `demo_shapes()` (the drawn stand-in with known shapes)
    and `demo_mockup()`.
* Tests: `tests/test_canvas_stencils.py` runs on the stand-in, and also on the
  real photo when `$VEVOR_CANVAS_DRAWING` is set (`$VEVOR_CANVAS_MOCKUP` for
  its mockup). It checks:
  * the pages and the job;
  * cut paths within the sheet;
  * windows only in the canvas plus its bleed, with the foam and lines running
    off both sides and the bottom;
  * the corner ticks;
  * the foam in the lower ~40%, with the middle's top at 8.5 in;
  * no window under 2.5 mm;
  * white lines 4 mm wide along their middle;
  * the registration circles;
  * the mirror, exact (labels, cut paths and outlines);
  * the foam meeting at the seams (within the reported remainder);
  * the smoothed outlines on the pencil (99th percentile and maximum);
  * the stars as drawn;
  * a cut on the SimulatedCutter.

  On the stand-in, it also checks:
  * the traced star against the true one (within about 1.3 mm, and within
    1.5 mm of the true outline away from its sharp points);
  * the bubbles keeping their drawn size and place (within 2 mm);
  * `smooth_outline` taking a hand wobble off a circle without changing its
    radius, and keeping a square's corners;
  * the cleaner side being traced;
  * the mockup palette.
* Pictures: `scripts/canvas-pictures.py OUT_DIR [DRAWING [MOCKUP]]`.
