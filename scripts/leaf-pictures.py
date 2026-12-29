#!/usr/bin/env python3
"""Pictures for the leaf tags: python3 scripts/leaf-pictures.py [--single] OUT_DIR SHEET.png...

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


def main_single(out, files):
    """Single-leaf files: leaves-single-contact-sheet.png, leaves-single-page.png (one nested page) and
    leaves-single-cut-<leaf>.png (the cut line in red on the picture) for the first two files."""
    from PIL import Image, ImageDraw
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    stickers = []
    for i, f in enumerate(files):
        lf = LV.split_sheet(f, single=True)[0]
        stickers.append(LV.make_sticker(lf, "Basmati Rice", max_height_in=3.08))
        if i < 2:
            tr = LV.make_sticker(lf, "Quinoa", max_height_in=3.08)
            im = Image.new("RGB", tr.image.size, "white")
            im.paste(tr.image, (0, 0), tr.image)
            big = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
            d = ImageDraw.Draw(big)
            for p in tr.paths:
                pts = [(x * 2, y * 2) for x, y in p.tolist()]
                d.line(pts + [pts[0]], fill=(230, 0, 0), width=4, joint="curve")
            big.save(out / f"leaves-single-cut-{lf.name}.png")
    LV.contact_sheet(stickers, cols=5, cell=300).save(out / "leaves-single-contact-sheet.png")
    lf = LV.split_sheet(files[1], single=True)[0]
    page = nest.pack([LV.make_sticker(lf, n, max_height_in=3.08) for n in NAMES])[0]
    J.render_preview(J.render_print(page), J.page_paths_in(page), seam=False).save(out / "leaves-single-page.png")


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
    if sys.argv[1] == "--single":
        main_single(sys.argv[2], sys.argv[3:])
    else:
        main(sys.argv[1], sys.argv[2:])
