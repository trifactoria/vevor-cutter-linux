# VEVOR Linux Cutter

Software for driving a VEVOR SK720T USB vinyl cutter from Linux. The cutter has no optical eye, so the main workflow is print-and-cut: print a sheet with registration crosshairs, line the blade tip up on them from a local web page, and cut around your stickers.

Three programs, one workflow. The **makers** (`vevor-stickers`, `vevor-crafts`) write a *job folder* (a print file, the cut lines and a preview) into `~/Stickers/jobs/` (or `$VEVOR_JOBS_DIR`). **`vevor-pnc`** opens those folders in a local web page: print, register the crosshairs, cut.

The older Inkcut route (a native USB HPGL sender plus Inkcut patches) still works but gets no new features; it is described [further down](#legacy-inkcut-route). For print and cut you only need `scripts/install-pnc.sh`.

All the pictures below are made from the demo data in this repo (made-up shapes, drawn stand-in patterns), with a simulated cutter and a fake printer. No real cutter or printer was involved.

## Contents

- [The tour](#the-tour): [print and cut](#print-and-cut-vevor-pnc) · [calibrate size](#calibrate-size) · [stickers and labels](#stickers-labels-and-hang-tags-vevor-stickers) · [photos](#photos-at-frame-sizes-vevor-photos) · [3D paper letters](#3d-paper-letters-vevor-crafts-letters) · [paint stencils](#paint-stencils-on-stencil-film-vevor-stencils) · [canvas stencils](#canvas-stencils)
- [Install and requirements](#requirements) · [Print and cut in detail](#print-and-cut-stickers) · [Sticker sheets in detail](#make-sticker-sheets) · [Crafts](#crafts)
- [Legacy Inkcut route](#legacy-inkcut-route) · [Troubleshooting](#troubleshooting)

## The tour

### Print and cut (`vevor-pnc`)

The SK720T has no optical eye, so you register a printed sheet by hand: jog the blade onto the printed crosshairs, and the tool works out where the page sits. The page also runs a **vinyl** mode (any SVG at true size, no printing) and a simulator. One-time install (no sudo; the second line, once, makes the USB device writable):

```bash
./scripts/install-pnc.sh && ./scripts/setup-udev.sh
VEVOR_JOBS_DIR=test-svg/jobs vevor-pnc serve --sim --print-dry-run   # try it with the demo jobs, no cutter, no printer
vevor-pnc serve                                                      # the real thing: http://127.0.0.1:8765
```

![the projects page: one card per job folder, plus built-in tools](docs/img/readme-pnc-library.png)

A card opens the project page: paper to load, steps, **Print**, **Open folder** and **Cut →** (guided steps: load, connect, arrows, register, cut; Stop is always on screen while the blade moves).

![a project page](docs/img/readme-pnc-project.png)

A project can have **several pages** (for example one 3D letter: front, back, wall strips, ribs). The page picker groups them, and the badges show which sheets were already **printed** and **cut** (kept in `pnc-state.json` in the job folder). Phone-sized view (the page also works on a phone over your tailnet, see [From your phone](#from-your-phone-tailnet-only)):

<img src="docs/img/readme-pnc-page-picker.png" width="320" alt="page picker with printed and cut badges">

`vevor-pnc simulate JOB --fake "rot=1.5,dx=20,dy=15" --out DIR` runs the whole pipeline on a fake sheet placement and draws what would be cut (red) over the SVG (blue); it writes `job.hpgl`, `preview.png` and `report.json` into `DIR`.

![simulated cut](docs/img/readme-pnc-simulate.png)

Output: the cutter itself; settings in `~/.config/vevor-pnc/config.json`, logs in `~/.local/state/vevor-pnc/`. More: [Print and cut stickers](#print-and-cut-stickers), [docs/print-and-cut.md](docs/print-and-cut.md).

### Calibrate size

Cuts came out slightly stretched or skewed because the two axes have a slightly different scale. The built-in **Calibrate size** project prints a sheet with four crosshairs and a 100 mm square; you register all four marks in **Full** mode and the tool saves X scale, Y scale and skew as `true_size_calibration`. Vinyl jobs then come out at true size and square. No ruler needed (an optional ruler check refines it).

```bash
vevor-pnc serve            # Projects > Tools > Calibrate size > Print, then Cut →
```

![Calibrate size, with the saved values](docs/img/readme-pnc-calibrate-size.png)

Output: `true_size_calibration` in `~/.config/vevor-pnc/config.json`. More: [Calibrate size (once)](#calibrate-size-once).

### Stickers, labels and hang tags (`vevor-stickers`)

Turns pictures into print-and-cut job folders: it cuts out the subject, adds a border and a smooth cut line, and nests the pieces on a letter sheet (two half-letter labels, or cardstock for tags) clear of the crosshairs and the seam.

```bash
./scripts/vevor-stickers sheet spec.toml                    # stickers from cutouts (see "Make sticker sheets")
./scripts/vevor-stickers jars "Lentils:lentil" "Oats:oat"   # pantry jar labels, 8 per sheet
./scripts/vevor-stickers jars --styles art                  # ten shaped label styles
./scripts/vevor-stickers nouveau labels                     # Art Nouveau jar labels (6 pages)
./scripts/vevor-stickers nouveau tags                       # cardstock hang tags (6 pages)
./scripts/vevor-stickers trace art.png --paper vinyl        # flat art on white: cut line traced from the picture
./scripts/vevor-stickers collection SHEET.png               # a sheet of decorative pieces to label projects
```

A demo sticker sheet (made-up shapes; `scripts/generate-stickers-demo.py` writes the files):

<img src="docs/img/readme-stickers-demo.png" width="360" alt="demo sticker sheet with cut lines">

Shaped jar labels (`jars --styles art`):

![shaped jar labels](docs/img/readme-jar-labels.png)

Labels cut from a sheet of decorative pieces (`collection`; the picture is made from a stand-in sheet), and the same pieces as cardstock hang tags with twine holes:

![label collection](docs/img/readme-collection.png)

<img src="docs/img/readme-hang-tags.png" width="360" alt="hang tags with twine holes">

Output: one folder per job in `~/Stickers/jobs/<YYYY-MM-DD>-<slug>/` with `job.json`, `print.pdf`, `cut.svg` and `preview.png`; open it in `vevor-pnc`. More: [Make sticker sheets](#make-sticker-sheets), [docs/image-stickers.md](docs/image-stickers.md), [docs/collection-labels.md](docs/collection-labels.md), [docs/hang-tags.md](docs/hang-tags.md), [docs/leaf-labels.md](docs/leaf-labels.md).

### Photos at frame sizes (`vevor-photos`)

Already-cropped pictures placed on a letter sheet at their true size (PDF at 100 %, no resampling; a JPEG is embedded byte for byte, never upscaled) with a cut line round each one, plus, on request (`--test-square`), a **1 x 1 in test square** cut in the space the photos leave (not printed). By default nothing but the pictures is printed: **the sheet's own corners are the registration** (see [Fit planner and corners registration](#fit-planner-and-corners-registration)); `--registration crosshairs` gives the four crosshairs of the sticker sheets. Paper type "Glossy photo paper": thicker and heavier than sticker stock and **not cut-tested yet**: set blade depth and force on the machine (`--test-square` adds a square to try them on).

```bash
./scripts/vevor-photos layout.json                         # {"paper": "letter", "pieces": [{"file": "crop.png", "w_in": 4, "h_in": 6.125, "x_in": 1, "y_in": 1.5, "corner_radius_in": 0}, ...]}
./scripts/vevor-photos --image test.png --size 4x6.125     # centre-crops to that shape
./scripts/vevor-photos layout.json --bleed 0.03            # printed picture runs 0.03 in past the cut line
```

`x_in`/`y_in` are optional (the packer chooses; explicit spots are refused if they touch a margin, a crosshair keep-out or another piece). The picture must already have the shape of `w_in` x `h_in`. With a bleed the picture is scaled up by `(w + 2 bleed) / w` so its edge lands on the bleed edge. The test square is **off by default**: `--test-square` (layout `"test_square": true`) adds it, and with no room it is left out with a warning, never a failure. `--no-test-square` is kept as a no-op. Convenience checks (low dpi, margin under 0.12 in, bleed over 0.25 in, carrier grip) are warnings on stderr; only a piece that cannot fit, a missing file or a picture whose shape is off by more than 1 % stops the job. Pictures from placeholder images (`scripts/photos-pictures.py OUT_DIR`): print page, then the cut page (cut lines red), then with `--bleed 0.03` and rounded corners:

<img src="docs/img/photos-print.png" width="220" alt="print page"> <img src="docs/img/photos-cut.png" width="220" alt="cut page"> <img src="docs/img/photos-bleed.png" width="220" alt="cut page with bleed and rounded corners">

Output: `~/Stickers/jobs/<date>-photos/`; open it in `vevor-pnc` like any job (the job list shows every folder, there is no per-maker picker).

**Tabs (perforation), on by default.** Photo paper has no backing sheet (see [Perforated cuts on material without a backing](#perforated-cuts-on-material-without-a-backing)), so every photo is cut as a perforation unless you say otherwise: a handful of tiny uncut bridges per side, released by hand along the line afterwards. The bridges only keep a piece from falling out of the sheet and sliding under it to be cut again; the sheet is taped to a backing, so they do not need to be strong, just tear easily: **0.02 in (0.5 mm) wide by default**.

```bash
./scripts/vevor-photos layout.json                              # perforated by default: bridges 0.02 in, 1 / 2 / 3 per side by side length
./scripts/vevor-photos layout.json --closed-cuts                # closed cuts (same as --tabs-off, or "tabs": false in the layout)
./scripts/vevor-photos layout.json --tabs --tab-gap 0.04 --bridges-per-side 2   # --tabs forces it; wider bridges, fixed number per side
./scripts/vevor-photos layout.json --tabs --tab-cut 0.4          # old model: bridges until no cut segment is longer
```

In the layout file: `"tabs": false` (closed cuts), `"tabs": true` or `"tabs": {"gap_in": 0.02, "bridges": 2}` (a piece may say `"tabs": false`; `"cut_in"` is the optional old model); `--tabs-off` / `--closed-cuts` wins over the layout file. Every straight side gets just a few evenly spaced bridges by its length: **1 under 1.5 in, 2 from 1.5 to 4 in, 3 over 4 in** (`--bridges-per-side N` / `"bridges": N` sets it), so a 4 x 6 1/8 in photo has 10 bridges (2 + 3 + 2 + 3) of 0.2 in in all, against 19.65 in of cut line (the old 0.5 in segments gave 36 bridges). `--tab-cut IN` is only used when you pass it: bridges are then added until no cut segment is longer. There is **no bridge inside a corner radius or within 0.25 in of a corner** and the corners themselves are cut, so a piece snaps out cleanly. cut.svg holds the cut segments as open paths (the gaps are the bridges; the rest is unchanged, and with `--closed-cuts` the file is the closed outline as before); preview.png also marks each bridge with a green ring. With tabs and `--test-square` the **test square comes twice, closed and perforated** ("TEST SQUARE + TABS"), so you can test how well the perforation holds on the machine and how it snaps. The bridge length is 0.02 in (0.5 mm) by default (it was 0.06 in; the first perforated photo job on 170 gsm glossy paper showed the bridges were too wide, the count was about right): the blade offset and the paper decide whether it stays closed; widen it with `--tab-gap` if a photo falls out, and find your value with the perforated test square. The helpers (`stickers/perforate.py`: `rect_outline`, `side_bridges`, `split_closed`) take any closed outline, and `stickers.job.cut_svg(..., closed=[...])` writes open paths, so other job makers can use them.

**Carrier mode.** To spare the sheet's edges, tape the printed sheet on a larger piece of poster board or cardstock that the rollers grip instead.

```bash
./scripts/vevor-photos layout.json --tabs --carrier 11x14                      # sheet centred on an 11 x 14 in carrier
./scripts/vevor-photos layout.json --carrier 11x14 --carrier-offset 1.25,2     # the sheet's top-left corner, in inches
```

(`"carrier": {"w_in": 11, "h_in": 14, "x_in": 1.25, "y_in": 1.5}` in the layout file; the carrier is W wide across the page and H long down it, like the sheet.) The job's paper is "Glossy photo paper on a carrier": its material is the carrier, so cut.svg is carrier-sized and the crosshairs and cuts sit at the sheet's place on it; print.pdf stays the letter sheet at actual size. The registration marks stay on the printed sheet (the cutter finds the sheet through them, so a shifted sheet does not matter), the job steps say to tape the sheet flat on all four edges and to load the carrier with the panel origin at its top-left corner, and cut paths are only allowed inside the sheet (inside the sheet's margins, 0.15 in by default; anything outside is refused when the job is made).

What pnc says about material size and grip, as found in the code: pnc takes the material size from the SVG (`cut.svg` width and height), there is no separate margin setting; the only limits are the cutter area in the config (`max_x_mm` 1000 down the page, `max_y_mm` 600 across, so a carrier up to about 23.6 x 39.4 in; larger is refused) and `min_x_mm`/`min_y_mm` (-50 mm). Grip margins are **not** measured: the sticker layout keeps the last crosshair 1 in from the sheet's bottom edge because the rollers lose the paper near the edge, so the job warns when the sheet is less than 1 in from any carrier edge (the 11 x 14 in default gives 1.25 in at the sides and 1.5 in at top and bottom). Load the carrier so both pinch rollers sit on it (they must not be on the photo paper), and expect the blade to score the carrier: use the lightest force that cuts the photo paper and test it first. Nothing about carrier mode has been cut on the machine yet.

<img src="docs/img/photos-cut-closed.png" width="200" alt="cut.svg, closed cuts"> <img src="docs/img/photos-cut-tabs.png" width="200" alt="cut.svg with tabs and two test squares"> <img src="docs/img/photos-tabs-zoom.png" width="260" alt="the perforation, enlarged"> <img src="docs/img/photos-carrier.png" width="200" alt="preview of a sheet on an 11 x 14 in carrier"> <img src="docs/img/photos-carrier-cut.png" width="200" alt="cut.svg of a sheet on a carrier">

#### Fit planner and corners registration

**Plan first.** `vevor-photos --plan LAYOUT.json` prints JSON only and writes nothing: where every piece goes (`x_in`, `y_in`, `rotated`), what did not fit, the free rectangles left on the sheet and which standard frames (2x3, wallet 2.5x3.5, 3x5, 3.5x5, 4x4, 4x5, 4x5.125, 4x6, 4x6.125, 5x7, 8x10) could still be added there and how many. The pieces need no `file` for this, only `w_in` / `h_in`. The job maker uses the very same packer whenever positions are left out (`x_in` / `y_in` given are kept and treated as obstacles), so the plan and the job agree.

```bash
echo '{"pieces": [{"w_in": 4, "h_in": 5.125}, {"w_in": 4, "h_in": 6.125}, {"w_in": 3.5, "h_in": 5}]}' > three.json
./scripts/vevor-photos --plan three.json            # + --registration crosshairs --margin 0.15 --gap 0.15 --keep-order --sheet 8.5x11 --bleed 0.03 --test-square
```

```json
{
  "sheet": {"w_in": 8.5, "h_in": 11.0},
  "registration": "corners",
  "margin_in": 0.15,
  "gap_in": 0.15,
  "bleed_in": 0.0,
  "keep_order": false,
  "fits_all": true,
  "placements": [
    {"index": 1, "w_in": 4.0, "h_in": 5.125, "x_in": 0.15, "y_in": 0.15, "rotated": false, "placed_w_in": 4.0, "placed_h_in": 5.125},
    {"index": 2, "w_in": 4.0, "h_in": 6.125, "x_in": 4.3, "y_in": 0.15, "rotated": false, "placed_w_in": 4.0, "placed_h_in": 6.125},
    {"index": 3, "w_in": 3.5, "h_in": 5.0, "x_in": 0.15, "y_in": 5.425, "rotated": false, "placed_w_in": 3.5, "placed_h_in": 5.0}
  ],
  "not_fitted": [],
  "test_squares": [
    {"x_in": 7.35, "y_in": 9.85, "w_in": 1.0, "h_in": 1.0}
  ],
  "test_squares_not_fitted": 0,
  "free_rects": [
    {"x_in": 3.8, "y_in": 5.425, "w_in": 0.35, "h_in": 5.425, "area_sq_in": 1.899},
    {"x_in": 3.8, "y_in": 6.425, "w_in": 3.4, "h_in": 4.425, "area_sq_in": 15.045},
    {"x_in": 3.8, "y_in": 6.425, "w_in": 4.55, "h_in": 3.275, "area_sq_in": 14.901},
    {"x_in": 0.15, "y_in": 10.575, "w_in": 7.05, "h_in": 0.275, "area_sq_in": 1.939}
  ],
  "could_add": [
    {"frame": "2x3", "w_in": 2, "h_in": 3, "count": 2},
    {"frame": "wallet 2.5x3.5", "w_in": 2.5, "h_in": 3.5, "count": 1}
  ],
  "photo_area_sq_in": 62.5,
  "usable_area_sq_in": 87.74,
  "used_pct": 71.2
}
```

The packer is MaxRects (best short side / best area / bottom-left / best long side), 90 degree turns allowed (a piece may say `"rotate": false`), tried without turns first and then with them, on the order given, by area, by long and short side, by width and height, and on every order (up to 6 pieces) or 300 random ones; the best is kept: most photo area placed, then most pieces, then fewest turns, then the biggest single free rectangle. `--keep-order` (or `"keep_order": true`) packs in the order given and does not reorder. With `--test-square`, the 1 x 1 in test square (two with `--tabs`) goes where it spoils the leftover space least, in a corner of the free space. `--gap` is the clear space between pieces (default 0.15 in); `--bleed` counts on both sides.

**No crosshairs: `--registration corners`** (the default; `"registration": "corners"` in the layout file). The machine has no optical eye, so printed crosshairs are only a manual aid, and they cost paper: they keep the top and bottom 0.85 in clear and the side margins at 0.35 in. In corners mode nothing is printed but the pictures; the sheet's four corners are the calibration points (1 top-left, 2 top-right, 3 bottom-left, 4 bottom-right, written to `cut.svg` / `job.json` as the job's marks), so pieces may come down to `--margin` (default 0.15 in; `"margin_in"`) from the sheet edge. A margin under 0.12 in warns: most printers cannot print that close. `--registration crosshairs` keeps the old sheet (Letter only, margins 0.35 in). `--sheet WxH` / `"sheet": [w, h]` sets another sheet size (corners only); with `--carrier` the corners are the sheet's, at its place on the carrier.

For three photos (4 x 5 1/8, 4 x 6 1/8, 3.5 x 5) the crosshair sheet has no room unless one is turned 90 degrees (the left picture: crosshairs registration, nothing turned); the corners sheet fits all three, leaves a 3.4 x 4.4 in and a 4.55 x 3.3 in free rectangle and room for two 2x3 or a wallet, and (with `--test-square`) puts the test square in the far corner:

<img src="docs/img/photos-fit-before.png" width="260" alt="before: crosshairs, no room for the third piece"> <img src="docs/img/photos-fit-after.png" width="260" alt="after: corners, all three fit, free space in green"> <img src="docs/img/photos-fit-after-job.png" width="260" alt="the job's preview.png: cut lines red, blue brackets at the corner points">

(`scripts/photos-fit-pictures.py OUT_DIR`; the third picture is the real job preview from placeholder pictures.)

**Calibrating on the corners (vevor-pnc, Corners mode).** The Register step has a third mode button, *Corners* (named "Corners (this sheet)" for a corners job). Everything moves only when you tap, and nothing is cut: the moves are pen-up (`PU`) and the cut needs a confirmed Cut.

1. Put the tip on the sheet's top-left corner (the sheet size comes from the job: Letter by default, any `sheet` the job declares, or the sheet at its place on the carrier) and press *Set point 1*.
2. Tap *Move to expected point 4*: the head goes to the best guess of the bottom-right corner from the sheet size (corrected by what earlier sheets on this paper measured). Jog within a millimetre or two onto the corner and press *Set point 4*. That is enough to cut: points 1 and 4 give a rigid rectangle (rotation and scale from those two, plus the saved machine calibration, as in Quick).
3. Points 2 and 3 (top-right, bottom-left) now show as *predicted*. *Go to* drives the head to where the model puts them; fine tune with a jog and press *Set*, or press *Skip*. A skipped point is taken from the model. Set points refit: with 3 set points the fit is exact, with 4 it is least squares and the residuals are checked against the usual limit.

Each point shows as *set*, *predicted*, *skipped (from model)* or *expected* (point 4 before it is set). Clearing a point puts it back to predicted. The saved calibration format is unchanged (Corners does not write the calibration; run Full once on a crosshair sheet to refresh it). API: `POST /api/mode {"mode": "corners"}`, `/api/skip-mark {"n": 2}`; `state` has `optional_marks`, `skipped_marks`, `mark_status`.

<img src="docs/img/pnc-corners/corners-03-move-to-expected-point-4-390.png" width="190" alt="point 1 set, Move to expected point 4"> <img src="docs/img/pnc-corners/corners-04-points-2-and-3-predicted-390.png" width="190" alt="points 1 and 4 set, 2 and 3 predicted"> <img src="docs/img/pnc-corners/corners-05-one-set-one-skipped-390.png" width="190" alt="point 3 set, point 2 skipped">

(`scripts/pnc-corners-screenshots.py OUT_DIR`, simulated cutter, 390 px.)

Pictures: `scripts/photos-tabs-pictures.py OUT_DIR` (placeholder images). Left to right: closed cuts, tabs (the second test square is the perforated one), the perforation of a rounded photo enlarged, the carrier preview (bridges ringed in green) and its cut.svg.

### Perforated cuts on material without a backing

Pieces cut out of a sheet that has **no adhesive backing** (plain paper, cardstock, glossy photo paper, a carrier) can fall out of the sheet while the machine works, slide under it and be cut again. So every job on such material is cut as a **perforation** by default: tiny uncut bridges (0.02 in = 0.5 mm, they tear easily) on the plain straight edges. Material **with** a backing sheet (vinyl, sticker/label stock) keeps closed cuts, and its cut files are byte-identical to before.

Which is which is the `backed` attribute of each paper type in `pnc/papers.py` (labels sheet and vinyl: `true`; cardstock 65/80/100 lb, plain, glossy photo paper, photo paper on a carrier: `false`; a paper key that is not in the table counts as not backed, so a new type must say so). One shared helper, `stickers.perforate.wants_perforation(paper, forced)`, decides; `perforate_paths` / `perforate_outline` do the work for any closed outline.

| tool | default on cardstock / plain / photo paper | force it on | closed cuts |
| --- | --- | --- | --- |
| `vevor-photos` | perforated | `--tabs` | `--tabs-off`, `--closed-cuts`, `"tabs": false` |
| `vevor-stickers` (hang tags, leaves, collection, trace on cardstock) | perforated | `--tabs` | `--tabs-off`, `--closed-cuts` |
| `vevor-crafts` (letters, card, dodeca, flexagon; `--tabs` there is the glue layout) | perforated | `--perforate` | `--closed-cuts` |

The rules for outlines the makers already have as paths (stickers, crafts):

- A **straight run of 1 in or more** gets bridges by the same rule as photos: 1 under 1.5 in, 2 up to 4 in, 3 over 4 in, evenly spaced, **none within 0.25 in of a corner**. Curves and runs under 1 in get none.
- If that leaves a piece with no bridge at all (a round sticker, a leaf), the **longest corner-to-corner stretch gets two**, so the piece cannot drift. If even that has no room (a piece smaller than 0.5 in, or only flaps), it stays closed and the job notes say so.
- **Fold and glue flaps stay closed**: the fold/score lines are separate paths and are never touched, nothing is bridged along a fold line, and a flap (an outline stretch that leaves a fold line and comes back to it) is cut through. Holes, slots and slits (a closed path inside another one, or an open path) are left as they are.
- The job notes, the page steps and cut.svg's comment say that perforation was applied (`job.json`: `"perforated": true`); cut.svg holds the cut segments as open paths and the gaps are the bridges.

Pictures (made-up jobs; before = closed cuts, after = the default; bridges ringed blue and enlarged): `scripts/perforation-pictures.py OUT_DIR`.

<img src="docs/img/perforation-photos.png" width="320" alt="photos: closed vs perforated"> <img src="docs/img/perforation-letters-face.png" width="320" alt="paper letter face sheet: every edge is a flap, nothing changes"> <img src="docs/img/perforation-letters-wall.png" width="320" alt="paper letter wall sheet: bridges only on plain straight ends, flaps and folds untouched"> <img src="docs/img/perforation-vinyl.png" width="320" alt="vinyl stickers: unchanged"> <img src="docs/img/perforation-traced-cardstock.png" width="320" alt="the same traced picture on cardstock: two bridges on the longest stretch">

### 3D paper letters (`vevor-crafts letters`)

Big hollow letters from cardstock, in any font: a front face, a mirrored back, wall strips and ribs per letter, with glue tabs (flaps on straight runs, V-cut teeth on curves) and optional flat bottoms so a letter stands up. The word can carry a printed pattern (`--pattern IMAGE`) with duplex guides on the back, and every letter gets assembly pages with a map and step pictures. The paper is **cardstock** (80 lb for the faces, 100 lb cover for walls and ribs), so these cut all the way through.

```bash
./scripts/vevor-crafts letters Hay                                   # bundled Poppins Bold, default 1.5 in depth
./scripts/vevor-crafts letters CURLY --font crafts/fonts/Shrikhand-Regular.ttf --flat-base   # standing letters
./scripts/vevor-crafts letters CURLY --font F.ttf --pattern my-picture.png --duplex long      # printed pattern, guides on the back
./scripts/vevor-crafts letters --instructions-only FOLDER            # rewrite only the instruction PDFs
```

Each print sheet has the guides (outlines, hatched glue tabs, fold lines, piece names) on its back, shown here beside the clean front (the pattern is a drawn stand-in):

![front and back of a wall-strip sheet](docs/img/readme-letters-duplex.png)

With `--flat-base` each letter stands on its own base plate (the picture is the assembled word, cabinet view):

![standing letters](docs/img/readme-letters-flatbase.png)

Per letter, `instructions-<letter>.pdf` lists every piece with a checklist, then a map and the steps; the first page of the L:

<img src="docs/img/readme-letters-instructions.png" width="400" alt="instructions page: the pieces of the letter L">

Glue tabs, `--tabs classic` above and the default `--tabs v` below (V-cut teeth along curves, no tab where the face flaps glue):

![classic and V tabs](docs/img/readme-letters-tabs.png)

Output: `~/Stickers/jobs/<date>-paper-letters-<word>/` with `job.json` (one page per sheet, grouped by letter), `pages/`, `instructions.pdf`, one `instructions-<letter>.pdf` per letter, `word-preview.png`, `word-assembled.png` and `thin-features.png`. Open it in `vevor-pnc`: pick a letter in the page picker, print its sheets, cut them. Notes from the tests: with the default Poppins font `--flat-base` currently stops with "glue tab ... reaches out of the letter" and mixed-case words such as `Curly` in Shrikhand stop with "base corners are not on the outer contour"; capitals in Shrikhand and `Hay` in Shrikhand work. More: [docs/paper-letters.md](docs/paper-letters.md), [docs/duplex-and-printing.md](docs/duplex-and-printing.md), [crafts/README.md](crafts/README.md). The same tool also makes a pop-up card, flexagons and a dodecahedron ornament (see [Crafts](#crafts)).

### Paint stencils on stencil film (`vevor-stencils`)

A sheet picture of black designs (Art Deco or Art Nouveau silhouettes, say) to **paint stencils** cut in stencil film (clear polypropylene or PET, the plastic of a shopping bag's bottom insert, about 0.15 to 0.25 mm), with **ties** small enough to paint through. **Black is cut out** (the paint goes through), white stays; `--invert` swaps that. Nothing is printed and nothing is perforated: a stencil is a cut-out shape held by its ties. Paper type "Stencil film" (`pnc/papers.py`: not backed, but `"perforate": false`, so the perforation-by-default rule of [Perforated cuts](#perforated-cuts-on-material-without-a-backing) does not apply; `--tabs`-style forcing still wins for other makers).

```bash
./scripts/vevor-stencils SHEET.png --list                  # numbers every design, writes ~/Stickers/stencil-lists/SHEET-designs.png (--out DIR), nothing else
./scripts/vevor-stencils SHEET.png --list --json           # the same as one JSON object on stdout (also on a job run: --pick/--all ... --json)
./scripts/vevor-stencils SHEET.png --pick 3,7,12           # or 2-5,9, or --all
./scripts/vevor-stencils SHEET.png --pick 3,7 --width-in 5 --tie-mm 1.5 --sheet 12x18
./scripts/vevor-stencils --tie-test                        # the tie test strip (below)
```

The picture is split into designs: clusters of ink (shapes closer than `--merge` px, default 3, belong together; 2 to 4 all split a tightly packed sheet right; a dot inside a ring belongs to the ring; clusters under `--min-size` of the sheet are specks and dropped), numbered in reading order. `--list` writes the contact sheet with the numbers so you can choose. Each chosen design is scaled to `--width-in` (default 4, aspect kept; shrunk with a warning if it cannot fit the sheet), traced and packed on the sheet (default **12 x 12 in**, margins 0.25 in, gaps 0.25 in, `--sheet WxH`, `--margin`, `--gap`, `--no-rotate`, `--keep-order`) with the MaxRects packer of `vevor-photos`; **the sheet's four corners are the registration** (Corners mode in `vevor-pnc`). Output: `~/Stickers/jobs/<date>-stencils-<name>/` with `job.json`, `cut.svg`, `preview.png` (the numbers are drawn there, not cut) and `contact-sheet.png` (the chosen designs boxed in green); the design numbers, sizes and places are also in the job notes.

<img src="docs/img/stencils-contact.png" width="420" alt="contact sheet with design numbers"> <img src="docs/img/stencils-job.png" width="300" alt="the packed job: cut-out areas dark, cut lines red, ties as green rings">

**Tracing.** The ink is thresholded on a raster of 16 px/mm (a smooth up-scaling, so a 1000 px sheet traced at 4 in still has soft edges), specks under 0.6 mm2 are dropped, and the outline is smoothed (gaussian 0.2 mm along the outline, simplified within 0.03 mm) with **real corners kept exactly** (a turn over 50 degrees within 0.8 mm stays at the corner pixel). A circle traces within 0.1 mm and a square keeps its corners (tests). The cut-out area comes out 0.03 mm smaller all round (the outline runs through the edge pixels' centres). It reuses the smoothing helpers of `stickers/trace.py` but not its silhouette tracer (that one fills every hole; a stencil needs them).

**Islands and ties.** White that is completely enclosed by cut-out area (the middle of an O, a petal, a gap between branches) would fall out of the film. Many designs already join such areas to the film with thin white lines; those are **not** islands and get nothing. For every real island the maker adds ties, **1 to 3 by the island's size** (under 6 mm across 1, under 20 mm 2, else 3; `--ties N` fixes it). A tie is a strip of film `--tie-mm` wide left uncut across the cut-out band between the island and the film around it. (Not a gap in one cut line: a gap in the island's line alone would join the island to the cut-out piece, which is itself loose. The cut line stops on both sides of the strip and runs along its two long edges, so the outline is one closed path with a notch, and cut.svg has no open paths.) Where: the shortest crossing of the band, on a straight stretch of the island's edge (turn under 30 degrees over 4 mm, none within 2.5 mm of a corner), the strip meeting the far edge within 30 degrees of square, not on a tight curve; the strips are spread round the island and never touch another island. If a band is wider than 10 mm (or nothing better exists) the rules relax in two steps and the job warns that those ties are long: a long 1 mm tie is the weak spot, use a wider `--tie-mm`. Islands nested in islands are tied outwards one level at a time. An island narrower than 1.5 tie widths (or under 1.2 mm2) is cut out instead and the job says so.

<img src="docs/img/stencils-design.png" width="360" alt="one traced design, ties as green strips with rings"> <img src="docs/img/stencils-tie-zoom.png" width="200" alt="a 1 mm tie, enlarged">

**How thin can a tie be? Be careful.** **0.5 mm is too thin for stencil film on a blade cutter**: the blade lifts and swivels at the narrow ends of a strip, and the plastic tears at the tie, and a 0.5 mm strip of 0.2 mm film does not survive a brush. Typical stencil practice is about **1.5 to 3 mm on mylar**. The default here is **1.0 mm**, a compromise for small designs where bigger ties would show in the paint; the maker warns below 0.8 mm (`--tie-mm`, 0.2 to 10). None of this has been cut on the machine yet: **cut the tie test strip first** (`--tie-test`, 8.5 x 11 in by default): the same ring with ties of **0.4, 0.6, 0.8, 1.0, 1.5 and 2.0 mm**, two ties each, in that order left to right, top to bottom (labelled in the preview, not cut). Paint through it, peel it off, and use the smallest tie that survives (`--tie-mm`). Cut a corner of the sheet first to set blade depth and force.

<img src="docs/img/stencils-tie-test.png" width="300" alt="the tie test strip">

Not covered: white details thinner than a tie that are not enclosed (a thin white line that is part of the design stays as it is, however fragile), and the picture must be black shapes on white (a mostly dark picture gets a warning). Pictures from a drawn Art Deco-like sheet: `scripts/stencils-pictures.py OUT_DIR`; tests: `tests/test_stencils.py` (synthetic pictures only). The generated sheets of the real designs are the user's own and never go in the repo.

### Canvas stencils

`vevor-stickers canvas DRAWING.jpg` traces a photo of a pencil outline drawing of three canvases side by side and writes a vinyl project of low-tack stencil vinyl, one page per stencil (water lines, stars, foam), plus renders of the painted canvases and an `instructions.pdf`. It lives on the branch `vevor-linux-cutter-canvas` (`stickers/canvas.py`, `docs/canvas-stencils.md` there) and is **not on `main` yet**, and it needs the user's own drawing as input, so this README has no picture for it. Once the branch is merged, add one of its pictures here.

## Supported cutter

The code currently hard-codes the tested cutter USB ID:

```text
VID:PID 0483:5750
```

That ID is listed in [config/cutters.conf](config/cutters.conf). Other HPGL cutters may work conceptually, but this repository should not be treated as a generic cutter package yet.

## What Is Included

- `vevor-pnc`: print-and-cut and vinyl tool (`scripts/install-pnc.sh`, see "Print and cut stickers"), also from a phone.
- `vevor-stickers` and `vevor-crafts`: job makers for sticker sheets, labels, hang tags, paper crafts and 3D paper letters.
- `vevor-cut` (legacy route): a C program that sends HPGL directly to the cutter with `libusb`.
- Inkcut setup: scripts that create `.venv-inkcut` and install `inkcut==2.1.7`.
- Inkcut patches: a `VEVOR USB` connection that spools HPGL to
  `vevor-cut`, plus a profile-aware three-cut `Device > Calibrate...` wizard.
- udev rule setup: installs permissions for the USB IDs in `config/cutters.conf`.
- Test SVGs: simple geometry and blade/detail test files under `test-svg/`.
- Calibration outputs: a generated preview under `calibration-svg/` and
  preprocessed cut data under `calibration-hpgl/`.

## Requirements

The scripts are written for apt-based Linux systems and were developed on Ubuntu. They assume:

- `bash`
- `sudo`
- `gcc`/build tools
- `libusb-1.0` development headers
- `usbutils` for `lsusb`
- `uv` for creating the Inkcut Python environment

Install the system packages:

```bash
sudo apt update
sudo apt install -y build-essential libusb-1.0-0-dev git usbutils
```

Install `uv` if it is not already available:

```bash
command -v uv || curl -LsSf https://astral.sh/uv/install.sh | sh
```

If the `uv` installer updates your shell startup files, open a new shell or source the file it prints before continuing.

## Legacy Inkcut route

This part (Quick Start through Calibration) sets up and uses the older Inkcut route. Skip it if you only want print and cut.

### Quick Start

Clone the repository:

```bash
git clone https://github.com/trifactoria/vevor-cutter-linux.git
cd vevor-cutter-linux
```

Run the all-in-one setup script:

```bash
./scripts/install.sh
```

That script:

1. Installs apt dependencies.
2. Creates `.venv-inkcut` with Python 3.12.
3. Installs Inkcut 2.1.7 and PyQt5.
4. Builds and installs `vevor-cut` to `$HOME/.local/bin/vevor-cut`.
5. Installs udev rules from `config/cutters.conf`.
6. Patches the local Inkcut environment with the `VEVOR USB` transport.
7. Installs the calibration modules and `Device > Calibrate...` wizard.
8. Generates the coarse calibration SVG preview and preprocessed HPGL.
9. Regenerates the test SVGs.
10. Runs the install check script.

After udev rules are installed, unplug/replug or power-cycle the cutter.

Verify the setup:

```bash
./scripts/check-install.sh
```

The final line should be:

```text
All basic checks completed.
```

## Build Only

To build just the C sender:

```bash
./scripts/build-vevor-cut.sh
```

Equivalent manual command:

```bash
gcc -O2 -Wall vevor-cut/src/vevor-cut.c -o vevor-cut/vevor-cut -lusb-1.0
mkdir -p "$HOME/.local/bin"
cp vevor-cut/vevor-cut "$HOME/.local/bin/vevor-cut"
```

Make sure `$HOME/.local/bin` is in your `PATH` if you want to run `vevor-cut` without the full path.

## Inkcut Setup

To set up only Inkcut:

```bash
./scripts/setup-inkcut.sh
```

Run Inkcut with:

```bash
.venv-inkcut/bin/inkcut
```

To apply only the local VEVOR transport patch:

```bash
./scripts/patch-inkcut-vevor-transport.sh
```

Restart Inkcut after patching. In the device connection settings, choose `VEVOR USB`. The transport writes HPGL to a temporary spool file and then runs:

```bash
vevor-cut --force /path/to/spooled-file.hpgl
```

By default the patched transport keeps the spooled HPGL file. You can change the command, extra arguments, spool directory, and keep-file option in the transport settings.

To apply only the calibration menu patch:

```bash
./scripts/patch-inkcut-calibration.sh
```

This patches the Inkcut package installed under `.venv-inkcut/`. Restart
Inkcut, then choose `Device > Calibrate...`. The wizard generates/opens the
coarse and refined cuts, calculates scale from both measurements, accepts
clicked best cells, and stores/applies the final values. Sending uses Inkcut's
normal approval flow; the wizard never silently starts a cut.

## udev Setup

To install only the USB permission rules:

```bash
./scripts/setup-udev.sh
```

This writes:

```text
/etc/udev/rules.d/99-vevor-linux-cutter.rules
```

The generated rules are based on `config/cutters.conf`.

Check whether the cutter is visible on USB:

```bash
lsusb | grep -i '0483:5750'
```

## Using vevor-cut

Display USB information:

```bash
vevor-cut --info
```

This scans USB devices and reports the known supported cutter ID, plus any likely USB printer-class cutter devices. The output includes VID:PID, bus/address, manufacturer/product strings when available, interface, detected bulk OUT endpoint, kernel driver status, and whether the known device looks ready for libusb sending.

Cut a built-in 1/4 inch square at the current origin:

```bash
vevor-cut --test
```

Send an HPGL file:

```bash
vevor-cut file.hpgl
```

Preview validation and payload size without sending:

```bash
vevor-cut --dry-run file.hpgl
```

Show the startup/trailer commands that would be added:

```bash
vevor-cut --debug file.hpgl
```

Write a repaired HPGL payload to a new file:

```bash
vevor-cut --fix input.hpgl
```

That writes `input-fixed.hpgl`. You can also choose the output path:

```bash
vevor-cut --fix input.hpgl output.hpgl
```

Skip interactive safety prompts:

```bash
vevor-cut --force file.hpgl
```

Print transmitted bytes while sending:

```bash
vevor-cut --verbose file.hpgl
```

`vevor-cut` performs only simple HPGL checks and wrapping:

- warns if the file does not start with `IN;` or the program's known startup prelude
- warns if the file does not contain both `PU` and `PD`
- warns if no `PU0,0;` appears near the end
- strips trailing `IN;` and `SP0;` before appending its return-to-origin trailer
- sends the final payload over USB endpoint `0x02` in 16-byte chunks

It does not parse or fully validate all HPGL.

## Test SVGs

The `test-svg/` directory contains simple files for communication and cutter calibration checks:

- `01-quarter-inch-square.svg`
- `02-blade-offset-basic.svg`
- `03-tiny-detail-test.svg`

Regenerate them with:

```bash
./scripts/generate-test-svgs.py
```

Open these in Inkcut and use conservative cutter settings for the first cuts.

## Calibration

Generate the first calibration preview and HPGL:

```bash
./scripts/generate-calibration-sheets.py
```

The generated files are:

- `calibration-svg/calibrate-cut1.svg`: a text-free 100 mm × 100 mm preview
  containing a 5×5 grid of 18 mm cells and one bold outlined V per cell.
- `calibration-hpgl/calibrate-cut1.hpgl`: the corresponding HPGL with each
  V already preprocessed for its cell's blade offset.

Cut 1 uses all 25 cells for an inclusive row-major Blade Offset sweep from
`0.00` to `0.50 mm`, with Overcut fixed at `0.05 mm`. Cut 2 uses all 25 cells
for an inclusive row-major Overcut sweep from `0.00` to `1.00 mm`. These ranges
are editable in the wizard, and the generator prints every cell mapping.

`Device > Calibrate...` opens a profile-aware three-cut wizard:

1. Cut 1 sweeps blade offset and calculates scale from the measured 100 mm
   box.
2. Cut 2 fixes the selected blade offset, sweeps overcut, and verifies scale.
3. Cut 3 fine-tunes both values and performs a final scale verification.

Calibration uses standard graphics coordinates: X is horizontal width and Y is
vertical height. The wizard asks for measured width and height and never swaps
them. Physical cutter motor mechanics remain a transport/driver concern.

Profiles associate calibration with a machine, tool, material, and blade/tool
notes. Pen profiles skip blade offset and overcut and calibrate only X/Y scale.
At completion, values can be saved to the active profile, saved as a new
profile, or applied for the current session only. Saved X/Y values update
Inkcut's normal device output scale, so they also correct ordinary SVG jobs
before HPGL is emitted.

The wizard does not cut automatically. Its send buttons invoke Inkcut's normal
send command and approval dialog. Calibration paths already contain per-cell
compensation, so the controller temporarily excludes ordinary Blade Offset and
Overcut filters for those sends and restores them afterward.

The exact generated HPGL can also be sent through the existing sender:

```bash
vevor-cut calibration-hpgl/calibrate-cut1.hpgl
vevor-cut calibration-hpgl/calibrate-cut2.hpgl
vevor-cut calibration-hpgl/calibrate-cut3.hpgl
```

See [docs/calibration.md](docs/calibration.md) for the workflow, profile
persistence, and residual scale calculations, and
[docs/calibration-audit.md](docs/calibration-audit.md) for known issues.
One of them: with Blade Offset enabled, Inkcut drops Overcut from ordinary
jobs.

## Tests

Unit tests for the calibration code, vevor-pnc, stickers and crafts (no Qt,
no Inkcut, no cutter: pnc tests use the simulated cutter and a fake `usb`
module):

```bash
python3 -m unittest discover -s tests -v
```

The sticker-sheet tests (`tests/test_stickers.py`) need numpy, Pillow and
opencv and skip themselves when those are missing. They use made-up shapes
and a fake background remover: no model download, no photos.

Check that the Inkcut patches still apply to a fresh Inkcut 2.1.7. It uses a
throwaway venv in a temporary folder, and touches neither `.venv-inkcut`,
`~/.local/bin` nor the cutter:

```bash
./scripts/check-inkcut-patch.sh
```

`./scripts/check-install.sh --no-hardware` skips rebuilding `vevor-cut` and
the USB scan.

`setup-inkcut.sh` pins `PyQt5==5.15.11`, because PyQt5 5.15.12 crashes
Inkcut on startup.

## Print and cut stickers

`vevor-pnc` cuts around printed stickers. The SK720T has no optical eye, so you
register the sheet yourself: you jog the blade onto printed crosshairs, and the
tool works out where the page sits before it cuts. It doesn't use Inkcut. It
talks to the cutter over raw USB (pyusb), keeps one connection open, and tracks
the head position itself. The design is in
[docs/print-and-cut.md](docs/print-and-cut.md).

Install once (no sudo). This puts `vevor-pnc` in `~/.local/bin`:

```bash
./scripts/install-pnc.sh
./scripts/setup-udev.sh   # once, uses sudo: makes the cutter's USB device writable; then replug the cutter
```

Try it with no cutter, on the made-up demo jobs (print goes to a dry run):

```bash
VEVOR_JOBS_DIR=test-svg/jobs vevor-pnc serve --sim --print-dry-run
```

### Projects

`vevor-pnc serve` with no argument opens the **projects page**: one card per
folder in `~/Stickers/jobs/` (or `$VEVOR_JOBS_DIR`), newest first, with its
thumbnail, name, paper type and a short description. Under **Tools** are the
built-in projects: **Cut an SVG on vinyl**, **Calibrate size** and the **100 mm
test square**.

Click a card to open its **project page**: the description, the steps (and the
job's `instructions.pdf`, if it has one), which paper to load and how deep to
cut, and three buttons:

- **Print**: `lp -d EPSON_ET_4850_Series -o PageSize=Letter -o print-scaling=none
  -o cupsPrintQuality=High -o ColorModel=RGB -o MediaType=Stationery print.pdf`.
  Quality (High or Normal), paper (Stationery or the photo papers the printer
  lists) and copies (1–10) are on the page. It shows the `lp` job id or the
  error. The printer name is `printer` in the config.
- **Open folder**: `xdg-open` on the job folder.
- **Cut →**: start the guided cutting steps.

A job folder is `<YYYY-MM-DD>-<slug>/` with `job.json`, `print.pdf` (art and
crosshairs, no cut lines), `cut.svg` (red cut paths, blue crosshairs, centres
comment), `preview.png` and optionally `instructions.pdf`. `job.json` can say:

- `paper`: `labels-2x-half-letter` (a letter sheet of two half-letter labels,
  seam at 5.5 in), `cardstock-65lb`, `cardstock-80lb`, `plain` or `vinyl`.
  Labels and vinyl are kiss cut (through the top layer only), cardstock and
  plain paper are cut through. The cutter takes its force from the panel, so
  the depth is an instruction on the page. The label-seam check runs on label
  sheets only. Old jobs with only `labels` still work: `2x-half-letter` means
  the label sheet, `none` plain paper.
- `description`: one or two sentences for the card.
- `steps`: a list of short instructions for the project page.

`vevor-pnc serve JOB` still works, for a job folder or for a cut SVG (old
sheets: `JOB-cutlines.svg` with `JOB.pdf` next to it). `vevor-pnc jobs` lists
the library.

![projects](docs/img/pnc-v3/01-library.png)
![project page](docs/img/pnc-v3/02-project.png)

### Marks and registration

Sheets have four crosshairs, numbered by corner: 1 top-left, 2 top-right,
3 bottom-left, 4 bottom-right. The bottom ones sit about 1 in up from the
bottom edge (0.25 in is past where the rollers hold the paper). Old sheets
with three crosshairs (1, 2, 3) still work, in full mode.

Once the job is loaded, pick a mode:

- **Quick, marks 1 and 4**, for everyday sheets. Offset, rotation and uniform
  scale from the two marks, corrected by the saved machine calibration (X/Y
  scale ratio and skew). The page shows where marks 2 and 3 should be, and
  **Go to mark 2** / **Go to mark 3** move there as a check.
- **Full, all 4 marks**: run it once in a while, or when quick looks off. A
  least-squares fit; it shows each mark's residual and refuses to cut when
  one is over 0.5 mm (a bad pick, or the paper slipped). With four corner
  marks, one bad pick shows up on all four residuals equally (a quarter of
  the pick error each), so check every mark. A good full run saves the
  machine calibration (`machine_calibration` in the config) for quick mode.

### The guided cutting steps

**Cut →** on a project page opens the steps, one at a time, with **Back** and
**Next** and the sheet preview beside them:

1. **Load**: what paper to load and how, origin at the top-left corner with
   the panel, then hands off the panel.
2. **Connect**: **Connect cutter** (or **Simulated**).
3. **Arrows**: press → and ↓ once each; confirm, or flip/swap them.
4. **Register**: **Quick** or **Full** (explained on the page), then jog onto
   each crosshair the page asks for (steps of 10, 1 and 0.1 mm; **Go near**
   gets you within 2 mm) and click **Set mark N**.
5. **Drift test** (optional, see below).
6. **Pen test** (optional): draws the cut lines with a pen, no blade offset.
7. **Cut**, with the depth reminder and the transform numbers.

**Next** waits until the step is done (connected, arrows confirmed, marks
set). **More (expert controls)** under the steps keeps the jog pad, **Go to
origin**, **Poke**, **Check corner**, **Reload job**, **Open folder**,
**Print**, the transform table and the session log path.

Don't press panel buttons during a session: the tool can't read the head
position back, so a panel move puts it wrong.

![step 1, load](docs/img/pnc-v3/03-flow-1-load.png)
![step 4, registration](docs/img/pnc-v3/06-flow-4-register.png)

Safety rules (the server enforces them, not only the page):

- **No cut without a registration in this session.** Cut and Pen test stay
  off until every mark the mode needs was set with **Set mark** since the job
  was loaded. A saved calibration, a resumed head position or a restart never
  counts; loading another job or clearing a mark undoes it. Vinyl jobs have no
  marks, so this step does not apply to them.
- **The confirm names the job and the paper** ("Cut *Jar labels 1* on *Label
  sheet*"), and the cut carries that name: if another browser loaded a
  different job meanwhile, the server refuses it.
- **Stop is always on screen while the cutter moves**: a bar fixed at the
  bottom of every view, with the job name and the progress.
- A banner says **Cutter not connected** when the USB device is missing (read
  from sysfs; nothing is opened) or not connected yet.

### From your phone (tailnet only)

The phone is a remote screen and controller: you still stand at the cutter
to load the sheet and watch the blade. The page fits a 390 px screen (library
cards in one column, the step panel above the preview, big jog buttons).

Install once (no sudo; needs Tailscale on the laptop and the phone):

```bash
./scripts/install-pnc-phone.sh --dry-run   # shows what it will do
./scripts/install-pnc-phone.sh
```

It writes the systemd user unit `vevor-pnc.service` (started at login:
`vevor-pnc serve --no-open --port 3170 --allow-host <tailnet name>`, listening
on 127.0.0.1 only) and runs `tailscale serve --bg --https=8460
http://127.0.0.1:3170`. Then open `https://<laptop>.<tailnet>.ts.net:8460` on
the phone. Tailscale serve shares it on the tailnet only (not funnel), and the
server answers only requests that name localhost or that tailnet name.
`--port` and `--https-port` pick other ports; the script refuses a tailscale
port already shared to something else. `--uninstall` removes the unit and the
share. Logs: `journalctl --user -u vevor-pnc -f`.

Run either the service or a `vevor-pnc serve` by hand when cutting, not both:
only one of them can hold the cutter's USB connection.

<img src="docs/img/pnc-phone/01-library-390.png" width="240" alt="library on a phone"> <img src="docs/img/pnc-phone/02-job-390.png" width="240" alt="job page on a phone"> <img src="docs/img/pnc-phone/06-cut-confirm-390.png" width="240" alt="cut confirm naming the job and paper"> <img src="docs/img/pnc-phone/07-cutting-stop-bar-library-390.png" width="240" alt="stop bar while cutting">

### Vinyl: any SVG at true size

The **Cut an SVG on vinyl** card (or `vevor-pnc serve FILE.svg --vinyl`) cuts
any SVG with no printing and no marks:

- Choose the SVG. Units are read the way Inkscape and browsers write them: px
  at 96 per inch, mm, in, and viewBox scaling. A file with no width/height is
  read at 96 px per inch. `vevor-pnc check-svg FILE.svg --vinyl` prints the
  true size.
- The page shows the cut size in mm and in. **Set width** scales it to a
  target width; **100 %** goes back.
- **Offset right/down** places it from the origin (the spot set on the panel).
- **Weed box** adds a rectangle around the design (margin in mm), cut last.
  **Mirror** is for heat-transfer vinyl.
- **Next: cut →** opens the steps without registration: Load, Connect,
  Arrows, Pen test, Cut. The cut goes through the **true-size calibration**
  and uses the blade offset and overcut from the config.

![vinyl job](docs/img/pnc-v3/10-vinyl.png)

### Calibrate size (once)

Inkcut cuts came out taller and thinner (or shorter and fatter) and not
square: the machine's two axes have slightly different scales (about 40.2
units per mm) and some skew. The **Calibrate size** project measures them
without a ruler:

1. Open **Calibrate size**, **Print** it at actual size. The sheet has 4
   crosshairs 185 × 240 mm apart and a 100 mm reference square; the square
   should measure 100 mm. The tool assumes the printer is accurate at actual
   size.
2. **Cut →**, load it, connect, arrows, choose **Full** and set all 4 marks.
3. When the 4th mark is set, the tool saves the machine's X scale, Y scale
   and skew as `true_size_calibration` in the config (apart from the
   per-sheet registration). The project page shows the values.
4. Optional ruler check: cut or draw the **100 mm test square**, measure the
   width, height and both diagonals, type them on the Calibrate size page and
   press **Refine the calibration**.

![calibrate size](docs/img/pnc-v3/14-calibrate-size-saved.png)

### Drift test

After registering, **Run drift test** moves the head pen-up from mark 1 to
mark 4 and back (5 times by default), then stops over mark 1. Answer **Still
on the cross** or **Moved**; the result goes in the session log. **Go to
mark 4** checks the far corner. With a pen loaded, tick the box to draw a
1 mm cross at both marks at the end, so any slip shows on the paper.

### Simulate

`vevor-pnc simulate` runs the whole pipeline with a fake sheet placement and
draws what would be cut (red) over the SVG (blue), with pen-up travel in grey
and the label seam in yellow. `--fake` takes `mx`/`mskew` for a machine X/Y
scale difference and skew, which is what the calibration corrects:

```bash
J=test-svg/jobs/2026-12-25-pnc-demo-4-marks
F="rot=1.5,dx=20,dy=15,mx=1.006,mskew=0.004,noise=0.1"
vevor-pnc simulate $J --fake "$F" --mode full --out /tmp/pnc-full     # prints the calibration it would save
vevor-pnc simulate $J --fake "$F" --mode quick --out /tmp/pnc-quick   # ~1 mm off at marks 2 and 3
vevor-pnc simulate $J --fake "$F" --mode quick --cal 1.006,0.004 --out /tmp/pnc-quick-cal   # < 0.1 mm
vevor-pnc check-svg $J
```

![simulate preview](docs/img/pnc-sim-demo.png)

Settings are in `~/.config/vevor-pnc/config.json` (blade offset 0.24 mm,
overcut 0.02 mm, arrow directions, machine calibration, true-size
calibration, vinyl offset and weed margin, residual limit, drift passes,
printer). Session logs go to `~/.local/state/vevor-pnc/sessions/`; SVGs opened
from the vinyl page are kept in `~/.local/state/vevor-pnc/vinyl/`.
`scripts/pnc-screenshots.py` (with playwright) redraws the page pictures
(`docs/img/pnc-v3/`) on the demo jobs. The simulator's `--fake` takes
`mx`, `my` and `mskew` for a machine with its own scale per axis and skew.

## Make sticker sheets

`vevor-stickers` turns photos into print-and-cut jobs for `vevor-pnc`: cut out
the subject, give each sticker a white border and a smooth cut line, nest them
on a letter sheet that holds two half-letter labels (seam at 5.5 in), and write
a job folder. Needs `uv` (it fetches numpy, Pillow and opencv; `cutout` also
fetches rembg, and its `birefnet-general` model, about 900 MB, is cached in
`~/.rembg`).

```bash
./scripts/vevor-stickers cutout photo1.jpg photo2.jpg --out cutouts/   # --portrait for the portrait model
./scripts/vevor-stickers sheet spec.toml
./scripts/vevor-stickers sheet --name "Butterflies" --height-in 1.8 --copies 2 cutouts/*.png   # one style, no spec
```

`cutout` applies the photo's EXIF rotation, removes the background and crops
the PNG to its contents. If the cutout covers more than 85 % of the frame (a
close-up) it warns: there is no background to cut out, use the `oval` style on
the photo instead.

A spec lists the stickers. Image paths are relative to the spec file:

```toml
name = "Demo stickers"           # also notes = "...", slug = "..."

[[sticker]]
image = "cutouts/butterfly.png"
height_in = 1.6                  # or width_in; plain is the default style
copies = 3

[[sticker]]
image = "cutouts/photo.jpg"
style = "oval"                   # oval crop of a photo region
box = [0.2, 0.1, 0.8, 0.9]       # x0, y0, x1, y1 as fractions of the photo
height_in = 1.6

[[sticker]]
image = "cutouts/climber.png"
style = "climb"                  # two mirrored copies that wrap a rod
rod_mm = 8

[[sticker]]
image = "cutouts/climber.png"
style = "corner"                 # two mirrored copies back to back
height_in = 1.5
```

| style | what it makes | main keys (besides `image`, `copies`) |
|---|---|---|
| `plain` | the cutout, a white border, a smooth outline | `height_in` or `width_in`, `border_in = 0.07`, `max_w_in = 3.6` |
| `oval` | oval crop of a photo | `box`, `height_in` or `width_in`, `border_in` |
| `climb` | figure on a pole, two mirrored copies joined at the hands and by a thin loop at the feet, sized to the rod | `rod_mm`, `knuckle_gap_mm = 3`, `feet_loop_mm = 4`, `side = "left"` |
| `corner` | two mirrored copies back to back with a fold strip | `height_in`, `fold_mm = 4`, `back = "right"` |

`climb` finds the pole edge from the cutout: at the hands (rows 8 to 25 % of
the height) and at the feet (rows 70 to 90 %). The distance between them is the
visible half of the pole, and sets the scale. That was tuned on one photo, so
every part can be overridden, as fractions of the cutout's height (`x` ones:
of its width): `hand_rows = [0.08, 0.25]`, `feet_rows = [0.70, 0.90]`,
`hand_x`, `feet_x` (the pole edges themselves), `hand_bridge = [y0, y1]` (the
rows joined at the hands), `feet_y` (the centre of the feet loop). Use
`side = "right"` when the pole is on the right of the figure. A hole is cut
between hands and feet; if a sticker has none, the command warns.

### Jar labels

`vevor-stickers jars` makes pantry jar labels (3.25 x 1.75 in, rounded
corners) from `NAME:KIND` items: 4 per half-letter label, 8 per sheet, one job
folder per sheet (`DATE-jar-labels-1`, `-2`, ...). The cut line is the
rounded outline and the printed frame sits 0.04 in inside it, so the blade
doesn't eat the border. Kinds: `lentil chickpea bean rice oat grain pasta
quinoa flour sugar`. `--font FILE.ttf` sets the name font (default DejaVu Sans
Bold).

```bash
./scripts/vevor-stickers jars "Lentils:lentil" "Black Beans:bean" "Oats:oat" --font MyFont.ttf
```

#### Shaped styles (artsy labels)

`vevor-stickers jars --styles art` (no items: the ten pantry names) writes one
project "Pantry jar labels" with ten pages, every page a full letter sheet of
the same ten labels in one cut style: scalloped badge, ribbon with swallow
tails, arch with a sun fan and two star cut-outs, leaf wreath, notched
honeycomb hexagon, hang tag with a hole and string loop, rounded rectangle with
a bite in the shape of the ingredient's grain, starburst seal, cloud, art deco
steps. Mix with the plain ones (`--styles classic,scallop,deco`) or name the
styles you want; `stickers/artlabels.py` holds them. Names are in Pacifico
(bundled, SIL OFL; `$VEVOR_LABEL_FONT` or `--font` overrides). Rules every
label meets (tested in `tests/test_artlabels.py`): the cut is closed paths
only, nothing narrower than 1.5 mm and no gap narrower than that, printed
detail at least 1 mm inside every cut path (holes too), 0.6 mm of paper colour
past the cut line, five labels per half-letter label clear of the seam, and
the page passes the usual hard checks. `scripts/jar-art-contact-sheet.py`
renders the picture below.

![shaped jar labels](docs/img/jar-art-contact-sheet.png)

More colour: `vevor-stickers nouveau labels` makes the "Pantry labels: Nouveau" project (six
Art Nouveau / botanical styles, Fondamento font) and `vevor-stickers nouveau tags` the
"Pantry hang tags (cardstock)" project (six tag styles: twine slots, notches or a hole, printed on the
front only). See [docs/hang-tags.md](docs/hang-tags.md), including how to try a tag on a jar.

![nouveau labels and hang tags](docs/img/nouveau-contact-sheet.png)

Cut-line quality: every outline is grown by the border, opened with a 1.5 mm
disk (so no spike or needle thinner than that is left, as on antennae), closed
and smoothed. Only the largest piece is kept. Holes of 20 mm² or more are cut
as inner paths (corner fills them); all paths are closed.

The nest packs by real outline, biggest first, top to bottom, into both half
labels, with a 0.35 in page margin, 0.3 in clear of the seam, 0.4 in clear of
each crosshair and at least 0.06 in between cut lines. More stickers than fit
spill onto a second job. Before writing, hard checks make sure that no cut path
crosses the seam band, none touches a crosshair keep-out and none leaves the
margins; a failed check is an error and nothing is written.

The jobs go to `~/Stickers/jobs/` (or `$VEVOR_JOBS_DIR`, or `--jobs-dir`), one
folder per job, `YYYY-MM-DD-slug`, and `-2`, `-3` for the spill. It won't
overwrite one without `--overwrite`.

| file | content |
|---|---|
| `job.json` | name, created, page, labels, `marks_in`, file names, sticker count, notes |
| `print.pdf` | the letter page to print: art, white borders, four crosshairs, **no cut lines** |
| `cut.svg` | cut paths in red, crosshairs in blue, and the `registration crosshair centres (in)` comment |
| `preview.png` | the print with the cut lines drawn over it, and the seam band shaded |

The four crosshairs are at (0.60, 0.45), (7.87, 0.45), (0.60, 9.98) and
(7.87, 9.98) in (1 top-left, 2 top-right, 3 bottom-left, 4 bottom-right), 0.15
in per arm and 4 px at 300 dpi. The bottom ones sit about 1 in from the edge
because the rollers lose the paper near it.

A demo made from made-up shapes (`scripts/generate-stickers-demo.py` writes the
images, the spec and the job; no photos):

![demo sheet](docs/img/stickers-demo.png)

## Crafts

`vevor-crafts` makes letter-size print-and-cut jobs for paper crafts: a pop-up
card with a cover sticker sheet, trihexaflexagons and a dodecahedron ornament,
and large 3D paper letters (see [3D paper letters](#3d-paper-letters-vevor-crafts-letters)).

```bash
scripts/vevor-crafts card-xmas
scripts/vevor-crafts flexagon
scripts/vevor-crafts dodeca
scripts/vevor-crafts letters Hay        # 3D paper letters
scripts/vevor-crafts all --synthetic --out /tmp/demo   # drawn stand-ins, no photos
```

Your own images and card texts live outside the repo, in
`~/.config/vevor-crafts/` (examples: `crafts/images.example.json`,
`crafts/card.example.toml`). See [crafts/README.md](crafts/README.md).

## Repository Layout

```text
config/
  USB cutter ID list used by setup-udev.sh

scripts/
  setup, build, patch, check, and test-SVG generation scripts

test-svg/
  generated SVG test files

calibration-svg/
  generated Cut 1, Cut 2, and Cut 3 Inkcut previews

calibration-hpgl/
  generated Cut 1, Cut 2, and Cut 3 preprocessed HPGL

docs/
  calibration procedure and audit, print-and-cut design, hardware tests, one guide per
  maker (labels, hang tags, trace, leaves, collection, paper letters, duplex printing);
  img/ holds the pictures in this README (readme-*.png) and in the guides

pnc/
  vevor-pnc: print-and-cut and vinyl (SVG parsing, affine, true size, toolpath, HPGL,
  pyusb transport, web page); builtin/ holds the Calibrate size and test-square projects

stickers/
  vevor-stickers: pictures to print-and-cut job folders (cutout, outlines, nesting, checks,
  jar labels, Nouveau labels and hang tags, trace, leaves, collection)

crafts/
  vevor-crafts: pop-up card, flexagons, dodecahedron ornament, 3D paper letters as
  print-and-cut jobs

tests/
  unit tests for the calibration modules, pnc and stickers (python3 -m unittest discover -s tests)

vevor-cut/src/
  C source for the native USB HPGL sender

screenshots/
  Inkcut screenshots used by this README (pnc, stickers and crafts images are in docs/img/)

inkcut-patches/
  source modules copied into the local Inkcut installation
```

## Troubleshooting

The tested VEVOR SK720T appears as:

```text
0483:5750
```

Those numbers are the USB vendor ID and product ID, usually written as `VID:PID`. Other VEVOR models or hardware revisions may use different IDs.

If `vevor-cut --info` cannot find a known supported cutter, check that the cutter is powered on and connected directly by USB. Then collect USB diagnostics:

```bash
vevor-cut --info
lsusb
lsusb -v
```

If your cutter appears under `Likely USB printer/cutter devices`, it may be compatible even if its VID:PID is not supported by this project yet.

If `sudo vevor-cut --test` works but `vevor-cut --test` fails, reinstall the udev rules:

```bash
./scripts/setup-udev.sh
```

Then unplug/replug or power-cycle the cutter.

If Inkcut does not start, recreate the local Inkcut environment:

```bash
./scripts/setup-inkcut.sh
```

If Inkcut does not show `VEVOR USB`, rerun the patch script and restart Inkcut:

```bash
./scripts/patch-inkcut-vevor-transport.sh
```

If the cutter does not return to origin, inspect the generated payload:

```bash
vevor-cut --debug file.hpgl
```

## Adding Support for Another Cutter

Open an issue with:

- cutter model
- `vevor-cut --info` output
- `lsusb` output
- `lsusb -v` output for the device
- sample HPGL if available

## Status

This is an experimental project for one tested USB cutter model. Print and
cut (`vevor-pnc`, with the sticker, jar-label and craft makers) is the main
route, also from a phone over the tailnet. The direct USB sender, the Inkcut
transport patch and its calibration wizard are the older route: they still
work but get no new features. Packaging and broader cutter support remain
limited.

## License

GPL v3. See [LICENSE](LICENSE).
