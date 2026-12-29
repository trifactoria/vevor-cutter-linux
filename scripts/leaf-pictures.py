#!/usr/bin/env python3
"""Pictures for the leaf tags: python3 scripts/leaf-pictures.py OUT_DIR SHEET.png...

Writes OUT_DIR/leaves-split-<sheet>.png (the split leaves with the detected plate ellipse),
leaves-contact-sheet.png (every leaf type with a sample name, cut line red) and
leaves-page.png (one nested page, cut lines red)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stickers import job as J
from stickers import leaves as LV
from stickers import nest

NAMES = ["Lentils", "Chickpeas", "Black Beans", "White Rice", "Basmati Rice", "Quinoa", "Oats", "Flour",
         "Sugar", "Pasta"]


def main(out, sheets):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    stickers, first = [], None
    for sh in sheets:
        leaves = LV.split_sheet(sh)
        LV.plate_picture(leaves).save(out / f"leaves-split-{Path(sh).stem.split('-')[-1]}.png")
        for lf in leaves:
            stickers.append(LV.make_sticker(lf, "Basmati Rice"))
            if first is None and lf.name == "maple":
                first = [LV.make_sticker(lf, n) for n in NAMES]
    LV.contact_sheet(stickers).save(out / "leaves-contact-sheet.png")
    if first:
        page = nest.pack(first)[0]
        J.render_preview(J.render_print(page), J.page_paths_in(page), seam=False).save(out / "leaves-page.png")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
