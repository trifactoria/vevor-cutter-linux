# Label collection from one sheet of pieces

`vevor-stickers collection SHEET.png [--names "A,B,.."] [--paper labels|cardstock-65lb] [--font marcellus|fondamento|FILE]`
turns one picture of separate decorative pieces (tall pointed labels, horizontal labels, medallions, small
ornaments, curly dividers, on a cream paper background with a faint halo round each) into **four projects**
in the job library (new folders, an existing one is an error unless `--overwrite`):

| project | folder (DATE-...) | pages |
|---|---|---|
| Nouveau labels: one shape per page | `nouveau-labels-by-shape` | one page per label shape, all the names on it (spills onto a 2nd page) |
| Nouveau labels: the mixed set | `nouveau-labels-mixed-set` | page A and page B: each name on its own shape, B is a different assignment |
| Nouveau lid stickers | `nouveau-lid-stickers` | ornaments, flourishes (dividers), medallions: as many copies as fit, no text |
| Nouveau hang tags (with twine holes) | `nouveau-hang-tags` | the mixed set on cardstock-65lb with a 4 mm twine hole in every tag, pages A and B |

The mixed set has four pages on sticker paper: A, B, and **A / B (with twine holes)**, the same sets with a
hole, so the same set prints as sticky labels or (on cardstock) as hang tags. `--hole` / `--no-hole` puts the hole in
every label of the by-shape and mixed projects (default: on with `--paper cardstock-65lb`, off with `labels`; with
holes on, the mixed set is just A and B with holes).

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
5. **Tight art mask** (`trace.refine_art_mask`, per piece at final size). The split's mask still has the AI
   picture's halo, feathered edge and shadow in it, which made the cut line wobble and sit 2 to 3.5 mm from the art.
   Now: distance from the paper colour in Lab; threshold = 0.5 x the Otsu split of that distance along the piece's
   edge band (2.5 mm wide: art edge against halo; the half keeps the art's half-tone rim; clamped 12..40, 21 to 30 on
   the sample sheet); specks under 0.3 mm2 dropped; gaps under 0.4 mm closed; holes filled (the plate too, it is
   always part of the mask); components under 3 % of the largest dropped (not "the largest only": a label can
   have a separate sprig); eroded 0.2 mm (the last of the halo). The print outside the art plus 0.4 mm is white, so
   the halo is not printed in the margin.
6. **Cut line.** `trace.trace_image(art_mask=..., clean=True)`: the art's outline is resampled every 1 mm and smoothed
   (gaussian, sigma 1.2 mm, each stretch between real corners on its own with its ends fixed; a corner is a turn of
   more than 60 degrees over 1.5 mm); the smoothed shape is united with the art (never cuts it); then grown by the
   **0.9 mm border** with a disk (round join), closed 1.5 mm, simplified to 0.12 mm. `quality_check` fails the build
   if the line crosses itself, comes closer than 0.5 mm to any art pixel, or if opening the cut shape by 1.5 mm
   removes more than 0.2 % of it (a thin tip; the round offset gives every tip a radius of 0.9 mm or more).
   On the sample sheet the cut line is now 0.65 to 1.0 mm from the art on average, at most 1.1 to 1.45 mm
   (95 % of it within 1.05 to 1.2 mm); it was 1.1 to 2.0 mm on average and up to 3.6 mm. Leaves use the same
   code (`clean=True`) and were already tight, so they change little (`img/leaves-clean-cut-maple.png`).
7. **Twine hole** (`plan_twine`, `trace_image(twine=, ear=)`, `make_sticker(twine=True)`): a 4 mm hole, cut, with a
   gold ring printed 0.6 mm outside it. Its edge is at least 2.5 mm from the plate and from the cut line, so the
   plate and the name are never touched (tested pixel for pixel). Tall labels: the spot nearest the top centre.
   Other labels: the middle of the widest run of valid spots within 6 mm of the topmost spot. If there is no
   valid spot in the top 35 % of the piece, the cut line grows a round **ear** of 9 mm at the top (centre 2.8 mm
   above the art, the hole in its centre). On the sample sheet every label has room in the art, so no ear is used
   there; the ear is exercised by `tests/test_collection.py` (a round label with a frame too thin for a hole).
   Hole size and position are at final size: the mixed set at 92 % scale still gets a 4 mm hole.
8. **Mixed set.** The shapes with the biggest plates (as many as names) are used; the longest name takes the
   shape where it gets the biggest letters (greedy, capped at 0.45 in), and so on. Page B turns the same shapes by
   r places so no name keeps its shape. Both pages must be one sheet, so the pieces are scaled together to the
   largest scale at which they are (about 76 to 92 % on the sample sheet: 11 labels incl. 5 tall ones do not fit a sheet
   with a seam at full size; the version with holes is scaled on its own); a note and a summary warning say so.

## Fonts

Marcellus (OFL, bundled; flared Roman capitals, an Art Deco feel, stems about 0.07 em, thickened by a 1 px
stroke per 60 px of size so they print firmly at 0.2 in letters) is the default; Fondamento (OFL, used by the
leaf and nouveau tags) is `--font fondamento`. Poiret One is too thin for a 0.9 in plate. The contact sheet shows
every shape in both fonts, Marcellus left.

## Pictures (from the sample sheet, `scripts/collection-pictures.py OUT_DIR SHEET`)

- `img/collection-split.png`: pieces numbered, red = piece, blue = plate, orange = rejected plate.
- `img/collection-contact-sheet.png`: every label shape, "Basmati Rice", two fonts, cut line red.
- `img/collection-mixed-a.png`, `-b.png`: the mixed set pages as they print.
- `img/collection-cut-lines.png`: cut lines on two pieces (before the clean cut lines).
- `img/collection-clean-cut-lines.png`, `-more.png`: before / after on four pieces (`scripts/collection-clean-pictures.py`,
  which also prints the mm table); `img/collection-clean-holes.png`: every label with its twine hole;
  `img/collection-hang-tags-a.png`: the hang tags page A as it prints; `img/leaves-clean-cut-maple.png`: a leaf.
- `img/collection-tips.png`: a pointed label's tip, thin art in orange, and the rounded cut line.

## Unusable or weak on the sample sheet

- 22 (arched, sprigs): no plate, the pale centre is a gap between sprigs: used as a medallion.
- 19 (hexagon) and 13 (olive ellipse): the plate is an unoutlined pale patch; the name sits on a patch of the
  paper cream. 13 is a half ellipse, the name goes right of the sprig. Both work, they are the weakest labels.
- 6 (wheat) and 7 (lavender): plates 0.71 and 0.80 in wide: short names only; left out of the mixed set.
- 14, 18, 21, 23, 24 and the second flourish (27): no plate, so medallions / dividers, never labels.
