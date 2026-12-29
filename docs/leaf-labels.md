# Leaf tags from leaf sheets and single leaf pictures

`vevor-stickers leaves SHEET.png... --names "Lentils,Chickpeas,..."` makes cardstock hang tags shaped like
real leaves, the name printed on a blank plate, one project with one page per leaf type.

```
vevor-stickers leaves leaves-a.png leaves-b.png \
    --names "Lentils,Chickpeas,Black Beans,White Rice,Basmati Rice,Quinoa,Oats,Flour,Sugar,Pasta" \
    --name "Leaf tags (AI sheets)" --slug leaf-tags-ai-sheets
```

Options: `--names-file F` (one per line), `--leaf-names "oak,maple,..."` (sheet order, row-major; the default
is a table for `leaves-a.png` and `leaves-b.png`, other files get `<file>-1`, ...), `--width-in 1.8`
(leaf width), `--max-height-in 3` (a narrow leaf shrinks until it is no taller), `--font PATH` (default
Fondamento), `--paper cardstock-65lb`, `--jobs-dir`, `--date`, `--overwrite`.

## What a sheet looks like

Separate leaves on a plain background, 3 columns x 2 rows, flat colours, a dark outline, a small round hole
at the stem tip at the top, a big blank cream oval in the middle.  (The sample sheets were made with an
image generator and are not in the repo.)  `stickers/leaves.py` does the rest:

1. **Split**: pixels more than 12 off the background colour, pieces closer than 5 px joined (the olive's
   sprigs), pieces under 4000 px dropped; rows by centre height, then left to right.
2. **Plate**: the largest near-cream region of the leaf (light, red clearly above blue), filled, with its
   bounding ellipse.  The plate is painted clean in its own cream before the name goes on.
3. **Name**: autofit inside the ellipse less 1.6 mm, one line or (with a space) two balanced lines,
   at most 0.6 in and at least 0.1 in tall; the ink is centred in the ellipse.
4. **Outline**: `trace.trace_image(..., keep_holes_near_top=True, bg_tol=10)`: art = not background, grown
   by the 1.5 mm border.  `bg_tol` 10 keeps the cream plate from counting as background (it is 24 off white).
5. **Stem hole**: the small enclosed island in the top quarter of the art is cut as a circle.  Measured, the
   holes in the sheets are 1.4 to 2.4 mm wide at 1.8 in, so every one is enlarged to 4 mm (a hole of 3.5 mm
   or more keeps its size).  The cut line is pushed out to leave 2 mm of cardstock all round the hole.
6. **Page**: tags nested by outline (`nest.pack`), 4 marks, no seam check, through-cut.  If the names do not
   fit on one sheet there are more pages (`Oak 1/2`).

## Pictures

`scripts/leaf-pictures.py OUT_DIR SHEET...` writes `leaves-split-a.png`, `leaves-split-b.png` (the split
leaves with the detected plate ellipse in red), `leaves-contact-sheet.png` (the 12 leaf types with a sample
name, cut line red) and `leaves-page.png` (one nested page).  They are in `docs/img/`.

## Weak shapes

- **ginkgo**: a fan with a fork at the stem, not a ginkgo leaf.
- **olive**: a spike with loose sprigs; the sprigs are thin and the cut line has to go round all of them.
- Narrow leaves (willow, bay laurel, eucalyptus, olive) are 1.2 to 1.7 in wide at the 3 in height cap, so
  the name is smaller there.  Raise `--max-height-in` if the sheet has room.
- The stem knob in the picture is about 3.8 mm across, so the 4 mm hole removes it: only the dark outline
  arcs and the margin ring are left round the hole.

Tests: `tests/test_leaves.py` (synthetic sheets; the two real sheets from `$VEVOR_TRACE_PICTURES` if present).

## Single-leaf pictures (one tag per file)

```
vevor-stickers leaves oak.png maple.png ... olive.png \
    --names "Lentils,Chickpeas,Black Beans,White Rice,Basmati Rice,Quinoa,Oats,Flour,Sugar,Pasta,Coffee" \
    --name "Leaf tags (single leaves)" --slug leaf-tags-single-leaves
```

Every name, Coffee included, goes on every ordinary leaf type: eleven tags fit one page of each of the
12 leaf types (the 13th picture, `coffee.png`, a coffee-bean leaf, is still supported but left out of this
project: a name is not a leaf).  More names than fit one sheet spill onto a second page (`Oak 1/2`).

A file with one connected leaf is a single tag (auto-detected: one leaf per file for every file);
`--single` forces it and drops any other piece (halo specks, a stray blob), keeping the biggest.  The leaf
type is the file name (`baylaurel` becomes `bay-laurel`; `--leaf-names` overrides).  The same code as for
sheets finds the plate (a round or oval cream region; the coloured ring line round it stays), paints it
clean, fits the name (one or two lines) and traces the cut line.

- **Size**: 1.8 in wide, but the cut tag is never taller than **3.2 in** (the 1.5 mm margin included), so a
  narrow leaf (willow, olive) is smaller, about 1.3 in wide.  Override with `--max-height-in`.
- **Plate warning**: a plate under **0.9 in** across prints `WARNING <leaf>: the plate is only ...` (the
  name is then small, 0.1 in at the least).  In the 13 sample pictures: maple 0.66, ginkgo 0.81, birch 0.85,
  willow 0.87, oak 0.88 in.
- **Knob hole**: it is a real cut-out.  The pictures' holes are 2.4-3.5 mm at this size, so every one is
  cut as 4 mm (the warning says so) and the cut line is pushed out round the knob to leave 2 mm of cardstock,
  which grows the knob in the cut line only; the printed knob is not changed.
- **`--only LEAF=NAME[*N],...`** (repeatable): that leaf type gets only these names, e.g. `coffee=Coffee*6`.
- The single-leaf project has a page per leaf type, `cardstock-65lb`, 4 marks, tags nested.  The sample
  weak-shape notes (ginkgo, olive) apply to the sheets only.

Pictures: `scripts/leaf-pictures.py --single docs/img FILE...` writes `leaves-single-contact-sheet.png`
(13 leaves, sample name), `leaves-single-page.png` (one nested page) and `leaves-single-cut-<leaf>.png`
(cut line red, first two files).  Tests: `SingleLeaf` (synthetic) and `RealSingles` (the 13 files from
`$VEVOR_TRACE_PICTURES/leaf/` if present).

Poor ones in the sample set: **maple** (plate 0.66 in, the smallest text), **ginkgo** (a fan shape, plate
0.81 in), **willow** (narrow: 1.3 in wide, plate 0.87 in).  The tags themselves cut cleanly.
