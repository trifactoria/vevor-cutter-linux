# Label collection from one sheet of pieces

`vevor-stickers collection SHEET.png [--names "A,B,.."] [--paper labels|cardstock-65lb] [--font marcellus|fondamento|FILE]`
turns one picture of separate decorative pieces (tall pointed labels, horizontal labels, medallions, small
ornaments, curly dividers, on a cream paper background with a faint halo round each) into **three projects**
in the job library (new folders, an existing one is an error unless `--overwrite`):

| project | folder (DATE-...) | pages |
|---|---|---|
| Nouveau labels: one shape per page | `nouveau-labels-by-shape` | one page per label shape, all the names on it (spills onto a 2nd page) |
| Nouveau labels: the mixed set | `nouveau-labels-mixed-set` | page A and page B: each name on its own shape, B is a different assignment |
| Nouveau lid stickers | `nouveau-lid-stickers` | ornaments, flourishes (dividers), medallions: as many copies as fit, no text |

Default names: Lentils, Chickpeas, Black Beans, White Rice, Basmati Rice, Quinoa, Oats, Flour, Sugar, Pasta,
Coffee. `--slug` changes the `nouveau` part; `--tall-in 3.4` / `--wide-in 3.2` set the label sizes.
The sheet itself (an AI picture) is never in the repo; `tests/test_collection.py` uses a drawn sheet, and the
real one only if `$VEVOR_COLLECTION_SHEET` (or the owner's default path) exists.

## What `stickers/collection.py` does

1. **Split.** Paper = within 24 of the border colour per channel *and* joined to the picture's edge (texture and
   gradient are inside that tolerance; the halo is about 20 off, so it counts as paper; blank plates are
   enclosed, so they stay part of the piece). Pieces whose halos touch are told apart by a watershed on their
   eroded cores. Specks under 1500 px are dropped. Reading order: rows from the big pieces, left to right.
2. **Plate.** The largest near-cream region inside the piece (R >= 230, G >= 212, B >= 165, R - B >= 8, grown to
   everything within 16 of its colour, opened 4 px, holes filled). Shape = the best of ellipse, pill,
   rounded rectangle, lens (two arcs meeting in points) by IoU, else `free`.
3. **Classes** (table printed by the command): `divider` (width/height >= 2.5, the cream in a flourish is not a
   plate), `ornament` (long side under 120 sheet px: a petal is not a plate), `label` (a plate), else `medallion`.
   Sizes: tall labels 3.4 in high, horizontal 3.2 in wide, ornaments 1.4 in, medallions 2.2 in, dividers 2.8 in;
   a label whose plate is under 1 in wide is enlarged up to 15 %. A plate under 0.9 in wide warns. A region that
   looks nothing like a plate (IoU under 0.7: a gap between sprigs) makes the piece unusable as a label; it
   becomes a medallion. A plate with a ragged edge (outline 1.2 x its hull) warns: it is a pale patch.
4. **Name.** Ink #183E2E (a shade darker than the art's #1F4D3A), centred in the plate (the real plate mask less
   1.6 mm, not an ellipse), the biggest size that fits, one line or two balanced lines, 0.12 to 0.6 in tall;
   under 0.17 in warns. The plate is painted clean in its own cream first.
5. **Cut line.** `trace.trace_image(art_mask=...)` (new parameter: the piece mask, since a cream plate is the
   paper colour): art grown by the 1.5 mm border, closed, simplified; the print margin outside the art is white.
   `quality_check` fails the build if the line crosses itself, comes closer than 1.1 mm to any art pixel, or
   if opening the cut shape by 1.5 mm removes more than 0.2 % of it (a thin tip). Tips: the offset rounds every
   convex tip with a radius of about 1.5 mm, so a needle of art ends in a round cut; `tr.tips['needles']` lists
   art tips thinner than 1.5 mm and longer than 1.5 mm (on the sample sheet only two tiny ones, in the
   scalloped label 17; the long pointed labels end in a 1 to 2 mm wide gold tip, see `collection-tips.png`).
6. **Mixed set.** The shapes with the biggest plates (as many as names) are used; the longest name takes the
   shape where it gets the biggest letters (greedy, capped at 0.45 in), and so on. Page B turns the same shapes by
   r places so no name keeps its shape. Both pages must be one sheet, so the pieces are scaled together to the
   largest scale at which they are (76 % on the sample sheet: 11 labels incl. 5 tall ones do not fit a sheet
   with a seam at full size); a note and a summary warning say so.

## Fonts

Marcellus (OFL, bundled; flared Roman capitals, an Art Deco feel, stems about 0.07 em, thickened by a 1 px
stroke per 60 px of size so they print firmly at 0.2 in letters) is the default; Fondamento (OFL, used by the
leaf and nouveau tags) is `--font fondamento`. Poiret One is too thin for a 0.9 in plate. The contact sheet shows
every shape in both fonts, Marcellus left.

## Pictures (from the sample sheet, `scripts/collection-pictures.py OUT_DIR SHEET`)

- `img/collection-split.png`: pieces numbered, red = piece, blue = plate, orange = rejected plate.
- `img/collection-contact-sheet.png`: every label shape, "Basmati Rice", two fonts, cut line red.
- `img/collection-mixed-a.png`, `-b.png`: the mixed set pages as they print.
- `img/collection-cut-lines.png`: cut lines on two pieces.
- `img/collection-tips.png`: a pointed label's tip, thin art in orange, and the rounded cut line.

## Unusable or weak on the sample sheet

- 22 (arched, sprigs): no plate, the pale centre is a gap between sprigs: used as a medallion.
- 19 (hexagon) and 13 (olive ellipse): the plate is an unoutlined pale patch; the name sits on a patch of the
  paper cream. 13 is a half ellipse, the name goes right of the sprig. Both work, they are the weakest labels.
- 6 (wheat) and 7 (lavender): plates 0.71 and 0.80 in wide: short names only; left out of the mixed set.
- 14, 18, 21, 23, 24 and the second flourish (27): no plate, so medallions / dividers, never labels.
