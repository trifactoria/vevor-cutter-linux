# 3D paper letters

Big letters (A-Z, 0-9) for a room: print on cardstock, cut with `vevor-pnc`, fold and glue.
Each letter is about 8.5 in tall (one sheet) and 1.25 in deep, and strong enough to be painted,
glued to a board, hung on string or covered in papier-mache.

```
vevor-crafts letters LAO                      # one project, a page group per letter, in ~/Stickers/jobs
vevor-crafts letters "HELLO 2026" --height 8 --depth 1.5 --ribs 4
vevor-crafts letters L --template-dir ~/out   # also every sheet as NAME.svg + NAME.pdf
```

Letters repeat once ("HELLO" makes H, E, L, O: make two L's from the same sheets). Wide letters
(A, M, O, W with this font) are scaled down until the front face fits a sheet: the sheet footer
and `job.json` give the real height. Depth is never scaled. Nothing here talks to the cutter.

![assembled views](img/letters-assembled.png)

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
  about every 18 degrees of turning, at least 0.8 in apart, so they lie flat on the face.
* No tab is narrower than 8 mm (wall tabs 10.2 mm, rib tabs 8.9 mm), no tab on the wall is shorter
  than 8 mm, nothing in the cut is finer than 1.5 mm, pieces are 2 mm apart, cut paths stay 0.35 in
  from the edges, 0.4 in from the marks and above y = 9.98 in.

### Checks in code (`Letter.verify`, `letters.check_sheet`, tests/test_crafts_letters.py)

* each contour's wall segments add up to its perimeter, and with the overlap tabs to
  perimeter + 0.6 in per segment; glue tabs cover at least 60 % of every contour;
* every rib chord lies inside the outline offset by the wall thickness (0.8 mm), does not cross a
  counter, and its tabs lie inside the paper; ribs are as high as the depth less 0.5 mm per face;
* the back is the mirror of the front; every sheet passes the margin, mark, gap and
  fine-feature checks, and the sticker maker's `check_paths`.

## Sheets

A letter needs 2 to 5 sheets of letter-size cardstock (65 lb or heavier; L takes 3, A and O 4, the
busiest letters 5): the front and the back each fill a sheet at 8.5 in, the wall strips take one or
two, and the ribs fill what is left. All 36 characters build and pass the sheet checks.
Page titles say what is on them: `A: sheet 3 of 4 (wall W2 to W5)`. In `vevor-pnc` pick the letter
first (the group buttons above the page grid), then a sheet. Page groups are the optional
`group` / `group_title` keys of a page in job.json; old projects without them look as before.

![sheets of the A](img/letters-sheets-a.png)

Sheet 1 of each letter carries a small assembly picture at the bottom (below the cut area).

## Assemble

1. Print every sheet at 100 %, register the four marks, cut. Score the green lines with an empty
   ballpoint pen and a ruler. Fold tabs back (mountain) and creases as printed.
2. **Glue: tacky white (PVA) glue**, a thin line on each tab, press, hold a minute with a clothespin.
   Glue sticks are too weak for a letter this size.
3. Join the wall segments of each contour: overlap tab `J1` goes under the start of the next segment
   (marked `J1`), and the last one under the first. Check the front side label reads upright.
4. Lay the front face printed side down. Glue the wall's front tabs to its inside, matching the
   numbers, a few inches at a time, clothespins along the edge.
5. Glue each rib in the box marked `R1`... on the wall (end tabs on the wall, long tabs on the face).
6. Glue the back tabs, set the back face on top (printed side out) and press under books for an hour.

## Strengthen and paint

* A coat of PVA glue thinned 1:1 with water over the outside.
* For a hard shell: papier-mache with thin newspaper strips (about 1 in wide) dipped in flour paste
  (1 part flour to 1 part water, boiled to a paste, or just stirred in cold) or in PVA thinned with
  1 part water. Two layers, smoothing the edges. Dry 24 hours, sand lightly, then paint.
* To hang it: a loop of string or ribbon through a small hole at the top of the wall before the back
  goes on, or glue the letter to a board.

## Font and a sellable template

The outlines come from Poppins Bold (SIL Open Font License, `crafts/fonts/`), flattened to polylines
by `scripts/make-letter-glyphs.py` into `crafts/letter_glyphs.json` (the crafts code reads only the JSON).
`--template-dir` / `letters.export_template` write each sheet as an SVG (red cut, green folds, blue
marks) and a PDF with the same geometry: the same layout could be sold as a printable template.
Pictures: `scripts/letters-contact-sheet.py`.

## Unverified until a letter is built

* That the tabs and V notches really lie flat on the faces of a real cardstock letter, and the
  wall strip's length is right (paper thickness is ignored except for the 0.8 mm rib clearance).
* That the rib tabs and the wall end up where the printed boxes say; the glue order in practice.
* Cutting 8.7 in strips and slim V notches through 65 lb cardstock with the SK720T, and how the
  3 to 4 mm wide notch tips hold.
* The papier-mache steps are the usual recipe, not tried on these letters.
