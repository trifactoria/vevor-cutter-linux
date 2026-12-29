# vevor-crafts: paper crafts as print-and-cut jobs

`vevor-crafts` makes letter-size print-and-cut jobs for `vevor-pnc`: a pop-up
Christmas card with its cover sticker sheet, trihexaflexagons, and a
dodecahedron ornament. The decorations come from photo cutouts plus shapes
drawn in code (tree, star, snowflakes, presents, poinsettia). Photos are only
cropped, scaled and mirrored. Nothing here talks to the cutter or the printer.

```bash
scripts/vevor-crafts card-xmas      # pop-up card + cover sticker sheet (2 jobs)
scripts/vevor-crafts flexagon       # two trihexaflexagons on one sheet
scripts/vevor-crafts dodeca         # dodecahedron ornament
scripts/vevor-crafts letters Hay --font crafts/fonts/Shrikhand-Regular.ttf   # big 3D paper letters, see ../docs/paper-letters.md
scripts/vevor-crafts letters CURLY --font crafts/fonts/Shrikhand-Regular.ttf --flat-base   # letters that stand: flat bottoms
scripts/vevor-crafts all
scripts/vevor-crafts roles          # the image roles
scripts/vevor-crafts all --synthetic --out /tmp/demo   # drawn stand-ins, no photos
```

The pictures below were made with `--synthetic`.

| Card (inside) | Cover sticker sheet | Flexagons | Ornament |
|---|---|---|---|
| ![card](../docs/img/crafts-card.png) | ![cover](../docs/img/crafts-cover.png) | ![flexagon](../docs/img/crafts-flexagon.png) | ![dodeca](../docs/img/crafts-dodeca.png) |

Instruction sheets: [card](../docs/img/crafts-card-instructions.png),
[flexagon](../docs/img/crafts-flexagon-instructions.png). The bottom of the
flexagon sheet is sampled from the print through the folding model.

![3D paper letters](../docs/img/letters-assembled.png)

`letters TEXT` makes one project with a page group per letter: front, back, wall strips and ribs on
cardstock sheets, the word at its true proportions, from any .ttf/.otf (`--font`; default the bundled
Poppins Bold capitals), thin parts thickened or trimmed ([docs/paper-letters.md](../docs/paper-letters.md)).
Glue layout `--tabs v` (default): flaps on the faces along straight edges, V-cut teeth sized to each curve on
the wall strip; `--tabs classic` keeps the long wall tabs.

## Images

Images are not in the repo. `~/.config/vevor-crafts/images.json` (or
`--images FILE`) maps each role to an RGBA cutout with the background
removed. An entry is either a path or `{"path", "oval": [x0, y0, x1, y1],
"mirror"}`: `oval` crops a plain photo to an ellipse, with the box given as
fractions. See `images.example.json`. `--synthetic` uses `synth.py`, which
draws figures from circles and triangles. The tests and the pictures above
use only the synthetic set.

## Texts

Personal texts are not in the repo either. `~/.config/vevor-crafts/card.toml`
(or `--spec FILE`) sets the card's greeting (`title`), `signature`,
`cover_title`, the image roles of the three pop-up steps (`figures`), the
names used in the instructions (`recipient`, `person`), the job names, and
optional `[flexagon]` / `[dodeca]` headings. See `card.example.toml`. Without
it the texts are generic: "Merry Christmas!" and no signature.
(`VEVOR_CRAFTS_CONFIG_DIR` moves both private files.)

## Job folder

`$VEVOR_JOBS_DIR` (default `~/Stickers/jobs`), then `<date>-<slug>/`:

| file | |
|---|---|
| `job.json` | `name`, `created`, `page: "letter"`, `labels` (`"none"` for a plain sheet, `"2x-half-letter"` for the label sheet), `kind` (`card` or `craft`), `marks_in`, `print`, `cut`, `preview`, `instructions`, `stickers` (count), `pieces` (details), `notes` |
| `print.pdf` | 300 dpi, letter. No printed cut lines. The only fold guides printed are the flexagon hinges (light dotted grey). |
| `cut.svg` | `width="8.5in" height="11in" viewBox="0 0 8.5 11"`. **Red** = cut, closed or open paths. **Green** = fold or score, never cut: `data-fold="valley"` (solid), `"mountain"` (dashed), or `"score"`, seen from the printed side. **Blue** = 4 crosshairs, plus the comment `registration crosshair centres (in): ...` with 4 centres. The marks also carry `data-pnc-mark="1..4"`. |
| `preview.png` | The print with cut lines (red), folds (green, dashed = mountain) and marks (blue). |
| `instructions.pdf` | One page. |

The marks sit at (0.60, 0.45), (7.87, 0.45), (0.60, 9.98) and (7.87, 9.98) in.
They are numbered 1 = top left, 2 = top right, 3 = bottom left, 4 = bottom
right. Each arm is 0.15 in, and each mark is printed on a small white disc
so it shows on a background. Cut paths keep 0.4 in from the marks and stay
above y = 9.98 in. Below that the rollers lose the paper.

## Pop-up card (`card.py`, `popup.py`)

One letter sheet of cardstock folded at y = 5.5 in. The top half is the back
wall, which carries the scene and the greeting. The bottom half is the base,
with the signature if the spec has one. Three **box steps** cross the fold,
each with a figure from the spec's `figures`: a person stands on a snow
mound, a butterfly on a potted poinsettia. The default is two butterflies
and a person reaching toward them.

A step is two slits at x0 and x1, with length `rise` above the fold and
`depth` below it:

```
y_top = 5.5 - rise           valley   (wall -> tread)
y_mid = 5.5 - rise + depth   mountain (tread -> riser: front edge of the box)
y_bot = 5.5 + depth          valley   (riser -> base)
```

Open at 90 degrees, the strip is a box `rise` tall and `depth` deep. The
figure is printed on the tread with its base on `y_mid`, and cut all round
except along that base, which is not creased. It stays in the plane of the
riser, so it stands up from the front of the box, parallel to the back wall.
The hole the box leaves in the wall is exactly behind the box.

The geometry rules (`popup.check`, with the numbers in `popup.py`):

- **Closed card.** In the cross-section, every point is `a e_base + b e_wall`
  with a, b >= 0, so nothing goes through a half. Closed, the farthest point
  is `rise + depth + figure height` from the fold. That must be no more than
  5.5 - 0.3 in.
- **Figure on the tread.** Figure height <= depth - 0.2 in, so the figure
  never cuts into the back wall and the tread stays attached at the back.
- **Slits.** At least 0.2 in from the figure to each slit, and at least
  0.2 in of front fold on each side of the figure's base.
- **No collisions.** Steps are at least 0.25 in apart in x. Everything turns
  about lines parallel to the fold, so steps that do not share x cannot
  touch.
- **Moving card.** `check_motion` moves the card from 0 to 180 degrees in
  2-degree steps. It checks that nothing leaves the space between the halves
  or sticks out of the card footprint (up to 90 degrees), and that the figure
  never crosses the wall, the base or its own tread.

The cover is a separate sticker job on a 2x half-letter label sheet: a
rounded 7.7 x 4.28 in rectangle with `cover_title` and a collage, plus
small extra stickers packed on the bottom label. It goes on the outside of
the top half, top edge at the fold, so no double-sided printing is needed.

## Flexagons (`flexagon.py`, `flexmodel.py`)

The sheet holds two trihexaflexagons, each with 3 pictures. Each strip is 9
triangles plus a glue tab (side 1.7 in, so the hexagon is 3.4 in across).
The front and back are printed side by side, mirrored about the long middle
line. Fold the strip on that line (mountain, pictures out) and glue the halves
together. No double-sided printing is needed.

**Folding model.** A flat state is set by which hinges are folded flat. A
flat hinge keeps both triangles on one isometry; a folded hinge reflects the
next triangle across the hinge line. The tab is glued back to back onto
triangle 1, so the loop closes. Searching every set of folded hinges finds
exactly three hexagon states: hinges {1|2, 4|5, 7|8}, {2|3, 5|6, 8|9} and
{3|4, 6|7, 9|tab}. Each state has a different triangle corner at the centre.

- **Construction.** Folding 1|2, 4|5 and 7|8, each time bringing the rest of
  the strip over the top, gives state 0. The tab is then tucked under
  triangle 1.
- **Pinch flex from the top.** It folds the three alternate radii whose
  hinges join the top leaves of neighbouring sectors (they meet top side to
  top side), and it opens the three folded hinges.
- **Orientation.** The new pats stay at the azimuth they were pinched at, so
  the model mirrors the computed state when the cyclic order would flip. The
  result: **the old top becomes hidden, the old back comes up on top, and
  the hidden face appears underneath.** Three flexes come back to the start.

**Face mapping.** Picture 1 goes on the six sides on top in state 0, picture
2 on the top sides of state 1, and picture 3 on those of state 2. Each side
gets `picture(T(p))`, where T is the side's isometry from paper to hexagon.
So **looking at the top while flexing from the top shows picture 1, 2, 3, 1
...**, each whole. The underside shows cut-up, turned versions: a
kaleidoscope, which is the nature of the trihexaflexagon.

The tests check the model: the hinge edges meet, the glue closes, each state
shows 12 sides and hides 6, the 18 sides are used once, three flexes return
to the start, and the old back comes to the top. They also run end to end:
they render the strip, fold it in the model, and compare the view from the
top with the intended picture. The mean pixel difference is about 1, against
68-106 for the wrong picture.

## Dodecahedron ornament (`dodeca.py`, `dodecanet.py`)

The net is unfolded from the solid along a two-flower spanning tree: the top
face (the star, with a ribbon slot) with its 5 neighbours, and the bottom face
("Christmas 2026") with its 5. One edge joins the two flowers. The edge is
1.1 in, so the ornament is 3.1 in vertex to vertex and 2.45 in face to face.
Of the 30 edges, 11 are folds and 19 are glued pairs. That makes 38 outline
edges, and tabs go on every other one, which gives each pair exactly one tab.
A tab end next to a 36-degree notch is made steep so it clears the
neighbouring face. Pictures point "up" toward the star, which is the top when
the ornament hangs. The tests check the faces, the edge pairs, the
alternating tabs, that nothing overlaps, and the placement on the page.

## How vevor-pnc reads these jobs

- **Marks.** It reads the 4 marks from `data-pnc-mark="1..4"` (also from the
  crosshairs and the comment), so quick registration (marks 1 and 4) works.
- **Open paths.** They are cut as polylines, with overcut only on closed
  paths.
- **Folds.** Paths with a green stroke (`green`, `lime`, `#008000`,
  `#00ff00`, `rgb(0,128,0)`) or a `data-fold` attribute (on the path or a
  parent group) are never cut. The page and `check-svg` show "N fold lines
  (not cut)". Score them by hand.
- **Seam.** With job.json `labels: "none"` (plain cardstock or paper) there is
  no label seam, so the y = 5.5 in seam check is off.

## Tests

`python3 -m unittest discover -s tests -p "test_crafts*"`. These need Pillow,
numpy and OpenCV; the geometry tests need only the standard library.
