# 3D paper letters

Big letters for a room, from any font: print on cardstock, cut with `vevor-pnc`, fold and glue.
A word is built at its true proportions (capitals, x-height and descenders keep their sizes),
about one sheet tall and 1.5 in deep, strong enough to be painted, glued to a board, hung on
string or covered in papier-mache.

```
vevor-crafts letters Hay --font crafts/fonts/Shrikhand-Regular.ttf          # any .ttf / .otf, case kept
vevor-crafts letters Hay --font F.ttf --height 8 --depth 2 --ribs 4
vevor-crafts letters Hay --font F.ttf --min-feature 9 --thin trim           # thin parts: thicken | trim | none
vevor-crafts letters Hay --font F.ttf --name "3D paper letters: hall" --slug hall-letters
vevor-crafts letters LAO                       # no --font: the bundled Poppins Bold capitals (A-Z, 0-9)
vevor-crafts letters L --template-dir ~/out    # also every sheet as NAME.svg + NAME.pdf
```

One project goes to `~/Stickers/jobs/<date>-paper-letters-<letters>` (`--slug` changes the part
after the date, `--name` the project name). Each distinct character is made once ("Hello" makes H,
e, l, o: cut the l twice). The command prints the sizes and a list of warnings (below); they are
also in `job.json` (`warnings`) and on page 2 of `instructions.pdf`. Nothing here talks to the
cutter.

![the word in cabinet view](img/letters-font-assembled.png)

## Any font, one scale for the word

`crafts/fontglyphs.py` reads the outlines straight from the font file with fontTools (curves
flattened to polylines; overlapping contours are united). Mixed case and any glyph the font has
work; a character the font has no outline for is an error before anything is written.

The whole word gets one scale factor: the distance from the lowest point (a descender) to the
highest point of any of its letters is `--height` (default 8.5 in). So in "Hay" the H is cap
height, the a x-height and the y hangs below the baseline, as in print. If a letter's face would
not fit a sheet (7.8 in across inside the margins and marks), the **whole word** shrinks until it
does: the proportions never change, the printed height says what you get. Depth is never scaled.

The letters stay separate pieces, a page group each ("H", "a", "y" in the `vevor-pnc` page
picker). The project folder holds `word-preview.png` (the word on one line, on its baseline,
kerning ignored because the pieces are separate), `word-assembled.png` (cabinet view) and
`thin-features.png`. A glyph in several parts (the dot of an i) becomes one piece set per part
(`i-F`, `i.2-F` ...) in the same group.

![word preview](img/letters-font-word.png)

Without `--font` the bundled Poppins Bold polylines are used (`crafts/letter_glyphs.json`, made by
`scripts/make-letter-glyphs.py`): capitals and digits, lower case folded to capitals, the same
word layout. Fonts in `crafts/fonts/`: Poppins Bold and Shrikhand, both SIL Open Font License,
licence files next to them. The sheets of a Poppins A:

![sheets of a Poppins A](img/letters-sheets-a.png)

## Thin features

Paper narrower than about 7 mm (a hairline, the tapering tip of a swash, a pointed spur) tears,
will not carry a wall, and fills with paint. `crafts/thinfeat.py` checks every letter at its
**final size**: the outline is rasterised (0.005 in per pixel) and opened with a disc of diameter
`--min-feature` (default 7 mm). What the opening removes, and what sticks out of the opened shape
by more than half the disc's radius (so square corners do not count), is a thin part.

* `--thin thicken` (default): discs as wide as the limit are added along the middle line of every
  thin part, so it becomes `--min-feature` wide with a round tip; the joins are smoothed. The shape
  stays recognisable (a curl stays a curl, just fatter).
* `--thin trim`: the thin parts are cut away (morphological opening), corners elsewhere stay sharp.
* `--thin none`: nothing changes, the parts are only listed.

Every change is listed with letter, place (inches from the letter's left edge and the baseline)
and the width it had; so is anything still below the limit after treatment, and every narrow notch
or sharp inside corner (narrower than the limit; reported, never changed). The picture shows the
font outline (black line) over the treated outline (grey), added areas red, removed areas blue.
Hairline fonts (Limelight-like) are the failure case: thickening every hairline changes the font's
look, trimming deletes strokes; pick a heavier font or a larger height.

![thin features](img/letters-font-thin.png)

## The pieces

| piece | what |
|---|---|
| front `X-F` | the outline, holes (counters) cut out; printed side = outside |
| back `X-B` | the mirror image of the front |
| wall `X-W1`... | a strip as deep as the letter plus a glue tab on each long edge, following every contour (outer outline and each counter). Cut into segments of at most 8.7 in (plus a 0.6 in overlap tab `J1`, `J2`... that glues under the start of the next segment) so each fits a sheet |
| ribs `X-R1`... | cross-sections between the faces: a strip across the letter at a scan line (0.1, 0.5 and 0.9 of the height by default), with tabs for both faces and for the wall at each end. They keep the faces apart so the letter does not squash, and stop the wall bowing |

Folds are printed (green: dashed = mountain, fold away from you; solid = valley; dotted box =
where a rib end tab is glued), only the outline is cut (red). The cut.svg holds both; `vevor-pnc`
cuts the red paths. Glue tabs are hatched grey. Numbers on the faces and on the wall mark the
same points (anchor `3` on the front meets anchor `3` on the wall); `J1`... number the segment
joints; `R1`... the ribs.

### How the wall bends

* A corner of the outline (turn above 24 degrees) is a crease across the wall, **mountain** when the
  letter's corner is convex and **valley** when it is concave. Tabs end in a mitre: a V notch whose
  tip is on the fold line at convex corners, a 2 mm gap at concave ones.
* A smooth curve has no creases: the paper bends. The tabs get a V notch (convex) or a gap (concave)
  about every 18 degrees of turning, at least 0.8 in apart, so they lie flat on the face. Where a
  convex curve turns so fast that a tab between two notches would be shorter than 8 mm, that tab
  is left out.
* **Tight inside curves** (concave, radius under 0.2 in, not a sharp corner; typical where a swash or
  spur joins a stem): the tab cannot lie flat there and the card would have to curl round a pencil.
  So the tab is cut away over the tight stretch and the wall gets a printed valley fold at the
  tightest point ("cut and fold"): fold it there if the card resists the curve, then run a bead of
  glue along the join. Each one is in the warning list with its radius.
* A glue tab whose free edge would reach across a narrow stroke (out of the letter, or within the
  wall thickness of the other side) is shortened or left out. A contour with tabs on less than 60 %
  of its length gets a note (glue bead there); under 35 % is an error.
* No tab is narrower than 8 mm (wall tabs 10.2 mm, rib tabs 8.9 mm), no tab on the wall is shorter
  than 8 mm, nothing in the cut is finer than 1.5 mm, pieces are 2 mm apart, cut paths stay 0.35 in
  from the edges, 0.4 in from the marks and above y = 9.98 in.

The list above is `--tabs classic`. New projects use `--tabs v` (next section).

### Face flaps and V tabs (`--tabs v`, the default)

The first built letter (a Shrikhand L with the pattern) stood well but took 1.5 to 2 hours, most of it
gluing: the classic tabs are long and straight, so on curves they do not wrap and the builder cut many
small triangles by hand. The strip round the inside curve between points 3 and 4 also seemed to come up
short. `--tabs v` changes the gluing, not the shape of the letter:

* **Straight runs** (at least 0.8 in long; every vertex turns less than 3 degrees and lies within
  0.3 mm of the chord) get a **flap on each face**: 10.2 mm deep, ends slanted 30 degrees (more where a
  concave corner needs it, so neighbouring flaps do not overlap in the flat), 1 mm short of the run's
  ends. It folds away from the printed side and glues to the inside of the wall; the strip has no tab
  there. A flap that would touch the letter or another flap in the flat (a narrow notch, a counter) is
  shortened to its clear part or left out. If the flaps make a face too big for a sheet, that letter is
  built without flaps (`Letter(..., flaps=False)`).
* **Curves** get **V tabs** on the strip: a row of teeth with V cuts between them. A tooth is rigid
  paper with its base on the chord of the curve, so its width follows the local radius R: the chord
  strays at most 0.5 mm from the curve (width = sqrt(8 R x 0.5 mm)), the curve turns at most 40 degrees
  (outside curves) or 25 degrees (inside curves) under one tooth, and teeth are 4 mm to 1 in wide (never
  under 3 mm at the base).
  * On an **outside (convex) curve** the teeth fold toward the centre of the curve and would overlap: each
    V cut opens 2 T tan(phi / 2) + 1 mm at the free edge (T = 10.2 mm, phi = the turn between the two
    teeth's chords), so when bent the cuts close to about 1 mm and never overlap. On a tight curve the
    sides meet before the full depth: the tooth is made shorter, a triangle with a 2 mm tip, at least
    4 mm deep (else left out).
  * On an **inside (concave) curve** the teeth fan apart: a narrow V (1.5 mm at the free edge) is enough,
    and the small turn per tooth keeps the fanned gaps a few mm; the base stays continuous.
  * Next to a shortened tooth a V cut still opens 1.5 mm at the short tooth's tip (or the shorter one
    is left out): no air slot the blade cannot cut.
* **Shorter straight runs** keep one long tab; tight inside curves keep the classic cut and fold.
* Joints keep 0.45 in after a crease (else the classic 0.15 in), so a strip never ends in a stub just
  past a sharp corner (the classic L-W2 ended 3.8 mm past the corner at point 4, inside the 2.8 mm
  notch).

![The L's wall strip from point 2 to point 5, classic and v](img/tabs-wall-before-after.png)

![The front face with its flaps](img/tabs-face-flaps.png)

![V tabs on the inside curve 3-4 and on an outside curve, flat and folded](img/tabs-vtabs-inside-curve.png)
![V tabs on an outside curve](img/tabs-vtabs-outside-curve.png)

![From above: every V tab folded onto the face as rigid paper, the flaps in blue](img/tabs-top-view.png)

**Why this layout.** Flaps on the straight runs are long, quick to glue, fold on a crisp printed
line, and on the back face they work like a lid that lines the face up with the box. On curves a
flap would have to be slit as finely as the teeth and would glue to the wall, where it is hard to
press, so the curves keep tabs on the strip, but cut to fit, so nothing has to be trimmed by hand.
Teeth on straight runs would only add pieces to glue. The pictures above are
`scripts/letters-tabs-pictures.py [OUT_DIR]` (the L of the word "Ly", the same size as the built L).

**The short strip, measured.** Every classic wall strip of the built L, measured along its fold line in
the cut files, is as long as the face outline it covers: L-W1 180.42 mm, L-W2 191.85, L-W3 168.99,
L-W4 180.42 (the face cut is 721.70 mm round, the four strips 721.70 mm); no segment differs by more
than 0.01 mm, and the numbered points on the strip sit where they are on the face. So the strip was
not cut short. The likely cause is the tabs: between points 3 and 4 the curve tightens to a radius
of 7 to 10 mm near point 4, and the two classic tabs there (44 mm and 25 mm long, 10.2 mm deep, only
2 mm gaps) would need 3.2 + 4.1 mm more free edge than they have to lie flat. A straight tab glued
flat pulls the wall onto a tighter line, so the strip uses more length than the outline: about 7 mm
short over 3-4, more where the hand-cut triangles did not reach the fold. On top of that L-W2 ended
3.8 mm past the sharp corner at point 4. The paper's thickness (wall outside the face edge) adds
under 0.3 mm per segment. `Letter.strip_lengths()` and `verify()` now check strip = outline (within
0.5 mm) for every segment, in both layouts.

### Checks in code (`Letter.verify`, `letters.check_sheet`, tests)

* each contour's wall segments add up to its perimeter, and with the overlap tabs to
  perimeter + 0.6 in per segment; glue tabs (and face flaps) cover at least 35 % of every contour;
* each strip, measured along its fold line, is as long as the outline it covers (within 0.5 mm);
* `--tabs v`: every stretch of a contour is glued once (a face flap or a wall tab, never both, no two
  tabs over the same stretch: `letterparts.coverage`), and neighbouring teeth folded onto the face as
  rigid paper do not overlap (`letterparts.bent_overlaps`); tests in `tests/test_crafts_vtabs.py`
  (Shrikhand "Hay", "Lucky", "Ly", Poppins "Bog", the bundled "SQ8", a square with a round counter, a
  disk: strip lengths, overlap, outside-curve gaps under 3 mm, sizes, tooth counts, flaps clear of the
  letter, the project, the CLI, a simulated cut of a face and a wall sheet);
* no two contour segments cross (the wall, standing square on the face, would run through itself)
  and no glue tab reaches out of the letter (`letterparts.wall_problems`); checked for Shrikhand
  "Hay" at 1.5 in depth in `tests/test_crafts_fontletters.py`;
* every rib chord lies inside the outline offset by the wall thickness (0.8 mm), does not cross a
  counter, and its tabs lie inside the paper; ribs are as high as the depth less 0.5 mm per face;
* the back is the mirror of the front; every sheet passes the margin, mark, gap and
  fine-feature checks, and the sticker maker's `check_paths`;
* one scale for the word, baselines kept, thin parts at least the limit after `thicken`
  (`tests/test_crafts_fontletters.py`).

### Flat bottoms for letters that stand (`--flat-base [IN]`)

A letter on a desk or a dresser stands on its bottom wall. A round or pointed bottom (U, C, O, a
lowercase c or y) rocks or rolls. `--flat-base` (default 0.35 in when given without a number) cuts
each letter's outline flat along a horizontal line and turns the stretch of wall strip on that edge
into a **BASE plate** (`crafts/flatbase.py`):

![CURLY with flat bottoms](img/flatbase-letters.png)

* **Where the cut goes.** A bottom that is already a flat bar (at 1 mm above the lowest point the
  outline is at least 1 in wide and at least 60 % as wide as at the requested height: the foot of an
  L, the flared stem of the Shrikhand Y) is only trued up, cut 1 mm up, so it keeps its shape. Any
  other bottom is cut at IN above its lowest point; if the flat edge there is under 1 in, deeper (in
  0.05 in steps, at most 1 in) until it is 1 in wide. A counter that would reach below the line is an
  error (use a smaller value). Two feet give two flat edges and two base plates.
* **The BASE plate** is the wall segment along the flat edge, always W1 (the outer contour starts at
  the base's left corner): the flat width x the depth, with a long glue tab to each face (the faces
  get no flaps on that edge) and the joints at its two corners, so its J tab and the J tab of the last
  strip fold up there (a fold line across each). It is 100 lb like the walls and carries the pattern
  on its outer side, the underside (the cut files keep one wall pattern; it costs nothing).
  The other strips are split as before, but never inside a V tooth.
* **The standing check** (`flatbase.stability`, 2D): the centre of the face's area (the silhouette;
  for a box of even depth that is the centre of mass) must project inside the contact span (the flat
  edges). It is in `job.json` (`standing`: cut, trim, contact span, centre of mass, margin) and the
  CLI prints it. When the centre is outside, closer than 0.15 in to an end, or the contact is under
  1 in, the letter gets a **FOOT** (`flatbase.build_foot`): one piece twice the depth tall, folded in
  half and glued flat (double card), 1.5 x the contact width, at least 1 in, reaching 0.5 in past the
  centre of mass either way; the base's place is printed on it and it glues under the base. Pieces
  list, sheets ("base W1", "foot"), the parts page, the map note, the join step (fold the corner
  tabs), a Foot step and the Finish step all mention them.

"CURLY" in Shrikhand capitals at 8.5 in (shrunk to 78 %, 6.5 in tall, to fit the sheets):

| letter | cut | flat base | centre of mass from the nearer end | foot |
|---|---|---|---|---|
| C | 0.35 in | 3.0 in | 1.40 in inside | no |
| U | 0.35 in | 3.2 in | 0.89 in inside | no |
| R | 0.35 in, two legs: two base plates | 6.9 in span | 2.77 in inside | no |
| L | flat bar, 1 mm | 5.2 in | 2.31 in inside | no |
| Y | flat bar, 1 mm (flared stem) | 3.1 in | 0.60 in inside | no |

None needs a foot. A lowercase Shrikhand y does: its tail puts the centre of mass 0.55 in outside
its 2.9 in base, so it gets a 4.6 in foot (0.5 in margin):

![The base plate and a foot](img/flatbase-pieces.png)

![Assembled, and seen from below](img/flatbase-assembled.png)

![A lowercase y on its foot](img/flatbase-foot.png)

Tests: `tests/test_crafts_flatbase.py` (the cut on a disk, a flat bar, a narrow vee, two feet,
counters; the BASE segment, its tabs, corner folds and strip lengths in both layouts; a leaning
stroke that falls over without a foot and stands with one; CURLY stands; the lowercase y needs a foot;
the project, the instructions, `--instructions-only`, the CLI). Pictures:
`scripts/letters-flatbase-pictures.py [OUT_DIR]`. Untested on paper: that the corner-folded J tabs
hold the base square, and how firmly a 6.5 in letter stands on a 3 in base.

## Sheets and paper

Faces go on their own sheets, **80 lb cardstock** (`cardstock-80lb`); wall strips and ribs on
**100 lb cover stock or thicker** (`cardstock-100lb`): the structure carries the paint and the
papier-mache. Each page in `job.json` says its paper, and `vevor-pnc` asks for it. A letter about
8.5 in tall takes 4 to 5 sheets: the front and the back fill a sheet each, the wall and ribs two or
three. Page titles say what is on them: `y: sheet 4 of 5 (wall W4 to W5, ribs R1 to R2)`. In
`vevor-pnc` pick the letter first (the group buttons above the page grid), then a sheet.
`build_project(paper=...)` still puts everything on one paper, pieces mixed.

![sheets of the L](img/letters-font-sheets.png)

Sheet 1 of each letter carries a small assembly picture at the bottom (below the cut area).

## Assemble

1. Print every sheet at 100 % on its paper, register the four marks, cut. Score the green lines
   with an empty ballpoint pen and a ruler. Fold tabs back (mountain) and creases as printed.
2. **Glue: PVA (white glue) or book-binding glue**, a thin line on each tab, press, hold a minute
   with a clothespin. Glue sticks are too weak for a letter this size.
3. Join the wall segments of each contour: overlap tab `J1` goes under the start of the next segment
   (marked `J1`), and the last one under the first. Check the front side label reads upright.
4. Lay the front face printed side down. Glue the wall's front tabs to its inside, matching the
   numbers, a few inches at a time, clothespins along the edge. At a tight inside curve (no tab,
   a printed fold), fold the wall and run a bead of glue along the inside of the join.
   With `--tabs v`: fold the face's flaps up first; the wall stands outside them, each flap glues to
   the inside of the wall, and on the curves the strip's V tabs fold onto the face one at a time.
5. Glue each rib in the box marked `R1`... on the wall (end tabs on the wall, long tabs on the face).
6. Glue the back tabs, set the back face on top (printed side out) and press under books for an hour.
   With `--tabs v` the back face's flaps fold down and slide inside the wall like a lid.

### Assembly instructions per letter (`crafts/assembly.py`)

`instructions.pdf` has the overview and the word, then 4 or 5 pages per letter (each letter also as
`instructions-<page tag>.pdf`, listed in job.json `letter_instructions`):

1. **The pieces**: every piece drawn as its guide side looks (the back of the printed sheet, held so its
   name reads upright: mirrored against the sheet front, folds in their back-side style), with the name
   printed on it (`L-F`, `L-W2`, `L-R1` ...), one line on what it is, and a checklist (piece, what,
   sheet, paper, size, how many, a done box). The scale and the length of the longest piece check the
   print at 100 %.
2. **Where it goes**: the face as it lies on the table (front face pattern side DOWN, so the letter
   reads mirrored), the numbered points (the numbers on the backs of the faces and the strips), each
   wall strip as a coloured band with white arrows (the order, from point 1), the joints `J1`, `J2` ...
   (a thick line where the previous strip's J tab hides), the ribs as dotted lines (a small arrow: the
   side their face tabs point to), a table (points on each strip, joints, rib boxes), a 3/4 view of
   the finished letter, and the tricky spots that fit (narrow notches, tight inside curves, few tabs,
   from the checks; else the sharpest corner) with close-ups. More spots get a page of their own.
3. **Steps** (two pages, a picture each): score and fold (guide side up: solid = toward you), join the
   strips (the J tab lies on the next strip's guide side), wall onto the front face from point 1, corners
   and curves, ribs (which strips each one ends on), the back face (pattern side up, same outline as the
   open box), finishing.

![parts page of the L](img/letters-assembly-l-1.png)
![map page of the L](img/letters-assembly-l-2.png)
![joining two strips](img/letters-assembly-step-join.png)
![the first strip on the front face](img/letters-assembly-step-wall.png)

Rewrite only the instruction PDFs of a job made before (same text and options; every page's cut.svg is
built again and must be byte-identical, else nothing is written; the pattern and the tab layout are taken
from job.json, a job without `"tabs"` is classic):

    vevor-crafts letters Lucy --font crafts/fonts/Shrikhand-Regular.ttf --instructions-only ~/Stickers/jobs/<folder>

The backs of the pieces: piece names are 17 pt (faces at least 12 pt), the numbers on faces and wall
strips 12 pt, `J` and `R` marks 11-12 pt; ribs say which way their tabs point ("tabs toward the top"),
which holds whichever side the guides are printed on. Pictures: `scripts/letters-assembly-pictures.py`,
tests `tests/test_crafts_assembly.py`.

## Strengthen and paint

* A coat of PVA glue thinned 1:1 with water over the outside; let it dry.
* For a hard shell: papier-mache with thin newspaper strips (about 1 in wide) dipped in wheat paste,
  flour paste (1 part flour to 1 part water, boiled to a paste, or just stirred in cold) or PVA
  thinned with 1 part water. Two layers, smoothing the edges and the tight curves. Dry 24 hours.
* Sand lightly, prime with gesso or white acrylic (the print would show through light colours),
  then paint with acrylics. A coat of clear acrylic varnish keeps it wipeable.
* To hang it: a loop of string or ribbon through a small hole at the top of the wall before the back
  goes on, or glue the letter to a board.

## A sellable template

`--template-dir` / `letters.export_template` write each sheet as an SVG (red cut, green folds,
blue marks) and a PDF with the same geometry. Pictures: `scripts/letters-font-pictures.py [WORD]
[OUT_DIR]` (from a font; prints the table of sheets per letter and the warnings) and
`scripts/letters-contact-sheet.py` (Poppins L, A, O).

## Unverified until a letter is built

* That the tabs and V notches really lie flat on the faces of a real cardstock letter, and the
  wall strip's length is right (paper thickness is ignored except for the 0.8 mm rib clearance).
  (The classic L was built: it stands and looks good; see the V tabs section for what changed.)
* `--tabs v`: that the face flaps fold cleanly on 80 lb, slide inside the wall when the back goes on,
  and that the V tabs close to about 1 mm on outside curves on real card; whether building takes less
  time than the classic L.
* That folding the wall at a tight inside curve looks better than curling it, and that the face
  then still covers the wall there.
* That the rib tabs and the wall end up where the printed boxes say; the glue order in practice.
* Feeding and cutting 100 lb cover stock with the printer and the SK720T (blade depth, force), and
  how the 3 to 4 mm wide notch tips hold in it.
* The papier-mache steps are the usual recipe, not tried on these letters.

## A printed pattern instead of paint (`--pattern`)

```
vevor-crafts letters Hay --font F.ttf --pattern PICTURE.png [--pattern-scale 3]
```

The picture is printed on the outside, so the finished letters need no painting (seal them with thinned PVA).
Only `print.pdf` changes: the cut files are byte for byte the same as without `--pattern`, and the plain
project stays as it was (give the patterned one its own `--slug`; the picture is copied into the job folder
as `pattern.<ext>`, and `job.json` has a `pattern` entry).

With a pattern the guides go on the back of the sheet (`--guides back`, the default with `--pattern`): `print.pdf`
is the clean front (pattern and the four marks only) and `print-duplex.pdf` has the front and a back page with the
names, numbers, fold lines and glue tabs, placed behind their pieces for a sheet turned on the long edge
(`--duplex short` for the other edge). vevor-pnc prints it on both sides. `--guides front` gives the old single page
with everything on top of the pattern. See [duplex-and-printing.md](duplex-and-printing.md).

- **One printed sheet for the word.** The picture is tiled over word coordinates (inches from the first letter,
  up from the baseline), mirrored tiles (every second tile flipped, so no seam shows), `--pattern-scale` inches
  per picture (default 3).  Every face and wall uses the same plane, so the pattern runs on from one letter to
  the next.  A letter that repeats in the word is printed once, at its first place.
- **Faces.** Clipped to the face outline (counters left out).  The back is the same plane seen from behind: the
  mirror image of the front print.
- **Wall strips.** The outer side carries the pattern, continuing over the front edge: the strip at arc
  length s and depth z shows the pattern at the front edge point plus the outward normal times z, so it
  joins the face at the front fold and runs on along the outline, segment after segment.  Glue tabs keep the
  grey hatch, ribs stay plain.  At the back fold the strip does not match the back face, and round a tight curve
  the strip is stretched (the pattern fans out along the normals).
- **Labels and folds** stay readable: small text has a cream halo (and is darker), fold lines have a white
  underlay.  The face labels ("FRONT", the numbers) are printed on the outside as before.
- **Resolution.** The picture is resampled (Lanczos) to the print resolution; under 150 dpi effective
  (picture width in px / `--pattern-scale`) the command warns, and the warning is in `job.json`.  A 1024 px
  picture at 3 in is 341 dpi.
- The printed faces end exactly at the cut line: a cut that is a millimetre off shows a cream edge (no bleed).

![the faces of two neighbouring letters, one printed sheet](img/letters-pattern-faces.png)
![a wall-strip sheet](img/letters-pattern-walls.png)
![the assembled word](img/letters-pattern-assembled.png)

The pictures use a drawn stand-in pattern (`crafts.pattern.demo_pattern`), made by
`scripts/letters-pattern-pictures.py [WORD] [OUT]` (`--pattern IMAGE` for your own).  Tests:
`tests/test_crafts_pattern.py`.
