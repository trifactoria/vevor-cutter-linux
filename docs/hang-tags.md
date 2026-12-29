# Nouveau labels and cardstock hang tags

Two projects, made with the multi-page support (docs/multi-page-projects.md), same geometry
rules as the shaped labels in `stickers/artlabels.py` (nothing finer than 1.5 mm, print at
least 1 mm inside the cut, 0.6 mm of bleed, nothing within 0.3 in of the seam on label sheets).

```
vevor-stickers nouveau labels   # "Pantry labels: Nouveau": 6 pages, label sheet, kiss cut
vevor-stickers nouveau tags     # "Pantry hang tags (cardstock)": 6 pages, cardstock, through-cut
```

New folders only (`--slug`, `--date`; `--overwrite` replaces a folder of the same name).
Names are set in Fondamento (OFL, bundled in `stickers/fonts/`). Picture:
`scripts/nouveau-contact-sheet.py` -> `docs/img/nouveau-contact-sheet.png`.

Labels: Nouveau panel, Botanical corners, Vine border, Iris panel, Colour blobs, Plant badge
(a grain sprig, bean pod, pinnate lentil leaf, ... per ingredient).
Tags (2.85 x 1.8 in, ten per sheet): Deco (two slots), Nouveau arch (two slots), Leaf (upright: portrait,
1.8 x 2.85 in, stem and a 4 mm hole at the top, the name level; four columns by three rows, 10 per sheet),
Leaf (old: landscape, hole at the stem end, the name runs sideways when it hangs, kept for compatibility), Notched (a notch in each side), Ornate (two slots). Slots are 5 x 10 mm (width x height).
Cardstock sheets have no seam, so the seam band is not enforced for them (paper `cardstock-65lb`;
80 lb works too, pick it in the page).

**Print is single-sided: the back of a tag is plain cardstock** (write on it if you like).

## Try a tag on a jar
1. Cut a 60 cm piece of hemp twine, thread it in one slot from the front and out the other from the back.
2. Take the twine around the jar neck under the lid band, tie a bow behind the tag; the slots sit in the upper half so the tag hangs flat on the shoulder.
3. For the leaf tag pass a twine loop through the hole and lark's-head it round the neck; for the notched tag wind the twine in the notches.

## Adding a page to a tags folder you already have
`vevor-stickers nouveau tags --add-to ~/Stickers/jobs/<folder> [--styles leafup]` writes the new pages
into that folder (replacing a page of the same id) and leaves every other page and its files alone.
