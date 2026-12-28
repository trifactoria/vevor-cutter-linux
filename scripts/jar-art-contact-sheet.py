#!/usr/bin/env python3
"""Render a contact sheet of every shaped jar-label style (docs/img/jar-art-contact-sheet.png),
and one full sheet with its cut lines (docs/img/jar-art-sheet-example.png).  No cutter, no printer."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from stickers import artlabels as A  # noqa: E402
from stickers import job as J  # noqa: E402
from stickers.layout import DPI  # noqa: E402


def main(out=ROOT / "docs" / "img"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cols, tile_w, tile_h, per = 2, 1500, 500, 4
    rows = len(A.STYLES) // cols
    sheet = Image.new("RGB", (cols * tile_w, rows * tile_h), (250, 250, 247))
    d = ImageDraw.Draw(sheet)
    example = None
    for n, (sid, st) in enumerate(A.STYLES.items()):
        labs = A.build(A.DEFAULT_ITEMS, sid)
        if sid == "grainbite":
            example = A.arrange([l.sticker for l in labs])[0]
        x0, y0 = (n % cols) * tile_w, (n // cols) * tile_h
        d.text((x0 + 20, y0 + 12), f"{n + 1}. {st.title}: {st.desc}", fill=(60, 30, 60))
        x = x0 + 20
        show = labs[:3 if sid in ("grainbite", "tag", "ribbon") else per]
        for lab in show:
            im = lab.sticker.image
            s = min(1.0, ((tile_w - 40) / len(show) - 14) / im.width, (tile_h - 60) / im.height)
            im2 = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
            sheet.paste(im2, (x, y0 + 44), im2)
            dd = ImageDraw.Draw(sheet)
            for p in lab.sticker.paths:
                pts = [(x + px * s, y0 + 44 + py * s) for px, py in p.tolist()]
                dd.line(pts + [pts[0]], fill=(225, 0, 0), width=1)
            x += im2.width + 14
    sheet.save(out / "jar-art-contact-sheet.png")
    pages = {sid: A.arrange([l.sticker for l in A.build(A.DEFAULT_ITEMS, sid)])[0] for sid in ("arch", "tag")}
    for sid, placed in pages.items():
        paths = J.page_paths_in(placed)
        J.render_preview(J.render_print(placed), paths, 0.5).save(out / f"jar-art-sheet-{sid}.png")
    print("wrote", out)


if __name__ == "__main__":
    main(*sys.argv[1:2])
