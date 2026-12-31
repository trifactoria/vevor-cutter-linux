#!/usr/bin/env python3
"""Before/after pictures of perforated cut files: python3 scripts/perforation-pictures.py OUT_DIR

Three made-up jobs: photos (glossy paper), paper letters (cardstock; the glue flaps stay closed) and a vinyl sticker
sheet (backed: unchanged).  Each is drawn twice from its own cut.svg: closed cuts (before) and the default (after).
Red = cut, green = fold line (never cut), blue ring = a bridge (the gap in a cut line, 8x its real width)."""
import math
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw

S = 100          # px per inch


def read(svg):
    """([(points, closed)], [fold points]) from a cut.svg."""
    cuts, folds = [], []
    for m in re.finditer(r'<path ([^>]*?)\sd="([^"]+)"', svg):
        attrs, d = m.groups()
        if 'stroke="blue"' in attrs or "data-pnc-mark" in attrs:
            continue
        if "H" in d and "V" in d:
            continue
        pts = [tuple(map(float, p.split(","))) for p in re.findall(r"[-\d.]+,[-\d.]+", d)]
        if not pts:
            continue
        (folds if "data-fold" in attrs else cuts).append((pts, d.strip().endswith("Z")))
    return cuts, [p for p, _ in folds]


def draw(svg, title, size=(8.5, 11)):
    cuts, folds = read(svg)
    im = Image.new("RGB", (int(size[0] * S), int(size[1] * S) + 30), "white")
    d = ImageDraw.Draw(im)
    d.text((8, 6), title, fill="black")
    off = 30
    pt = lambda p: (p[0] * S, p[1] * S + off)
    for f in folds:
        d.line([pt(p) for p in f], fill=(0, 150, 0), width=1)
    ends = []
    for pts, closed in cuts:
        P = [pt(p) for p in pts] + ([pt(pts[0])] if closed else [])
        d.line(P, fill=(230, 0, 0), width=2)
        if not closed:
            ends += [pts[0], pts[-1]]
    # a bridge is where two open cut ends face each other: ring the midpoint of ends closer than 0.05 in
    for i, a in enumerate(ends):
        for b in ends[i + 1:]:
            if 0 < math.dist(a, b) < 0.05:
                x, y = pt(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
                d.ellipse([x - 6, y - 6, x + 6, y + 6], outline=(0, 0, 255), width=2)
    return im


def pair(before, after, name, out, crop=None):
    a, b = draw(before, name + ": closed cuts (before)"), draw(after, name + ": default (after)")
    if crop:
        a, b = a.crop(crop), b.crop(crop)
    im = Image.new("RGB", (a.width + b.width + 10, a.height), "grey")
    im.paste(a, (0, 0))
    im.paste(b, (a.width + 10, 0))
    im.save(out)
    print(out)


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "perforation-pictures")
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    from stickers import perforate as PF

    # photos: two placeholder pictures on glossy paper
    from photos import job as PJ
    from PIL import Image as I
    img = tmp / "pic.png"
    I.new("RGB", (900, 600), (90, 140, 200)).save(img)
    texts = {}
    for key, forced in (("before", False), ("after", None)):
        pieces = [PJ.Piece(str(img), 6, 4, 0.5, 0.8, 0.12), PJ.Piece(str(img), 3, 2, 0.5, 5.4, 0.0)]
        tabs = None if forced is False else PJ.Tabs()
        f = tmp / f"photos-{key}"
        PJ.load_pieces(pieces)
        PJ.write_job(f, "Photos", pieces, tabs=tabs)
        texts[key] = (f / "cut.svg").read_text()
    pair(texts["before"], texts["after"], "photos on glossy paper", out / "photos.png", (0, 0, 850, 800))

    # paper letters on cardstock: the flaps stay closed
    from crafts import letters
    texts = {}
    for key, forced in (("before", False), ("after", None)):
        PF.set_forced(forced)
        f, _ = letters.build_project("H", out_dir=tmp / key, date="2026-01-01", dpi=40, perforate=forced, height=5.0)
        texts[key] = (f / "pages" / "h-sheet-1" / "cut.svg").read_text()
        texts[key + "-2"] = (f / "pages" / "h-sheet-3" / "cut.svg").read_text()
    pair(texts["before"], texts["after"], "paper letter H, face sheet", out / "letters-face.png")
    pair(texts["before-2"], texts["after-2"], "paper letter H, wall sheet", out / "letters-wall.png")

    # vinyl stickers (traced from a drawn picture): backed, so the same file before and after
    from stickers import synthetic, trace
    pic = tmp / "butterfly.png"
    (synthetic.butterfly() if isinstance(synthetic.butterfly(), I.Image) else I.fromarray(synthetic.butterfly())).save(pic)
    texts = {}
    for key, forced in (("before", False), ("after", None)):
        PF.set_forced(forced)
        trace.make_project([str(pic)], 1, 3.0, "vinyl", name="Vinyl", slug=f"vinyl-{key}", jobs_dir=str(tmp),
                           date="2026-01-01", overwrite=True)
        texts[key] = next((tmp / f"2026-01-01-vinyl-{key}").glob("pages/*/cut.svg")).read_text()
    # the same picture on cardstock: no straight run, so the two anti-drift bridges on the longest stretch
    PF.set_forced(None)
    trace.make_project([str(pic)], 1, 3.0, "cardstock", name="Card", slug="card", jobs_dir=str(tmp),
                       date="2026-01-01", overwrite=True)
    card = next((tmp / "2026-01-01-card").glob("pages/*/cut.svg")).read_text()
    pair(texts["before"], card, "traced art: vinyl vs cardstock", out / "traced-cardstock.png", (0, 0, 500, 330))
    print("vinyl cut.svg identical before and after:", texts["before"] == texts["after"])
    pair(texts["before"], texts["after"], "vinyl stickers (backed)", out / "vinyl.png", (0, 0, 500, 330))
    PF.set_forced(None)


if __name__ == "__main__":
    main()
