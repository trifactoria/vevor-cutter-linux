# Pictures to print-and-cut stickers

`vevor-stickers trace` turns a picture of flat-colour art on a plain white
background (the kind an image API makes for "a sticker of ...") into a
print-and-cut job: the picture is printed at true size and the cut line is
traced from it, a little outside the art.

```
vevor-stickers trace butterfly.png fern.png cat.png \
    --copies 4 --width-in 2.5 --paper labels --border 1.5 \
    --name "My stickers" --slug my-stickers
```

Result: `~/Stickers/jobs/<date>-my-stickers/` (or `$VEVOR_JOBS_DIR`), one project,
one page per picture (a second sheet when the copies do not fit on one).
Open it in `vevor-pnc serve` and follow the steps in the page, as for any
other sticker job.

| flag | default | meaning |
|---|---|---|
| `--copies N` | 1 | copies of each picture nested on its sheet |
| `--width-in W` | 2.5 | printed width of the picture (the border adds a little) |
| `--paper` | `labels` | `labels` (half-letter label sheet, seam rule), `cardstock` (4 marks, no seam rule), `vinyl` (no print, no marks, true-size cut) |
| `--border MM` | 1.5 | white margin between the art and the cut line |
| `--name`, `--slug`, `--jobs-dir`, `--date`, `--overwrite`, `--blank-preview` | | as for `jars` |

## How the outline is made

1. The background colour is the median of the picture's edge pixels. The
   background is every pixel within a small tolerance of it that is joined
   to the picture's edge. Everything else is the art, including its own
   white border (if that is separated from the background by a coloured line)
   and any enclosed island of white.
2. Background islands inside the art are filled, unless they are real cut-outs:
   at least 6 mm wide and 60 mm² at the final size. A thin white ring between
   two outlines is not a cut-out.
3. The shape is closed (gaps under 1.5 mm), smoothed, then grown by `--border`
   (plus the 0.25 mm the simplification may move the line), so the blade runs
   in the white margin and never through the art.
4. The contour is simplified with Douglas-Peucker (0.25 mm), so corners stay and curves
   are a few straight pieces per centimetre. If the simplified line would cross
   itself, the tolerance is tightened.
5. Detached pieces each get their own closed path, specks under 0.3 mm² are dropped
   (with a warning), real holes are extra closed paths.

The nesting is the same as for the other sticker jobs (at least 0.06 in between
cut lines, page margins, crosshair keep-outs, the seam on label sheets).

## Check the outline before you cut

`scripts/trace-pictures.py IMAGE_DIR OUT_DIR` writes, for every `tN-*.png` in the
folder, a picture of the original next to the original with the cut line in red,
and a nested sheet. `docs/img/trace-*.png` are those for six sample pictures
(two butterflies, a fern with a flower, a cat with a border). The sheet's
`preview.png` in each page folder also shows the cut lines on the print.

## Limits

- The picture must have a plain, light, even background touching its edges. A
  gradient or a photo is not handled (use `vevor-stickers cutout` first, then `sheet`).
- A white sticker border drawn on white paper cannot be told from the background:
  the cut line is then `--border` outside the coloured art, not outside the white.
- Pieces that are not joined (two blobs) stay on the same sticker and are cut as
  separate paths.
