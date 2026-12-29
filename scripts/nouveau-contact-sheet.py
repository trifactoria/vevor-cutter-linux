#!/usr/bin/env python3
"""Contact sheet of the Nouveau label styles and the hang tags (docs/img/nouveau-contact-sheet.png),
with the cut lines in red.  No cutter, no printer."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from stickers import nouveau as N  # noqa: E402


def main(out=ROOT / "docs" / "img"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = [(f"Label: {st.title}", sid, 3) for sid, st in N.LABEL_STYLES.items()] + \
           [(f"Tag: {st.title}", sid, 3) for sid, st in N.TAG_STYLES.items()]
    tile_w, tile_h = 2000, 560
    sheet = Image.new("RGB", (tile_w, tile_h * len(rows)), (250, 250, 247))
    d = ImageDraw.Draw(sheet)
    for n, (title, sid, count) in enumerate(rows):
        y0 = n * tile_h
        d.text((16, y0 + 8), title + "  (red = cut line)", fill=(60, 30, 60))
        x = 16
        for lab in N.build(N.DEFAULT_ITEMS[0:], sid)[:count]:
            im = lab.sticker.image
            s = min(1.0, (tile_h - 50) / im.height)
            im2 = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
            sheet.paste(im2, (x, y0 + 32), im2)
            for p in lab.sticker.paths:
                pts = [(x + px * s, y0 + 32 + py * s) for px, py in p.tolist()]
                d.line(pts + [pts[0]], fill=(225, 0, 0), width=2)
            x += im2.width + 24
    sheet.save(out / "nouveau-contact-sheet.png")
    print("wrote", out / "nouveau-contact-sheet.png")


if __name__ == "__main__":
    main(*sys.argv[1:2])
