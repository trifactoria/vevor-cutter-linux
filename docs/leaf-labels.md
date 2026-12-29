# Leaf tags from leaf sheets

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
