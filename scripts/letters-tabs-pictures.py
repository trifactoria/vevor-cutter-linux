#!/usr/bin/env python3
"""Pictures of the V-tab layout (letters --tabs v) for the docs, on the L of the bundled Shrikhand at the
size the word "Ly" gives (8.5 in tall overall):

  tabs-wall-before-after.png   the wall strip from point 2 to point 5, classic (top) and v (bottom), as cut
  tabs-face-flaps.png          the front face with its flaps (blue) and fold lines
  tabs-vtabs-inside-curve.png  V tabs on an inside curve: the strip flat, then folded onto the face
  tabs-vtabs-outside-curve.png the same on an outside curve
  tabs-top-view.png            the whole letter from above (pattern side down): teeth folded onto the face
                               as rigid pieces on their chords, flaps as blue bands

    uv run --no-project --with pillow --with numpy --with opencv-python-headless --with fonttools python \
        scripts/letters-tabs-pictures.py [OUT_DIR]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from crafts import letterparts as lp, letters, tabviews as tv  # noqa: E402
from crafts.common import font  # noqa: E402

FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
INK = (30, 30, 30)
SOFT = (110, 110, 110)
TAB = (232, 160, 60)
TAB_EDGE = (150, 90, 20)
FLAP = (110, 150, 205)
GREEN = (0, 150, 0)


def stretch(L, s0, s1, ppi, title):
    """The wall strip between arc lengths s0 and s1 as cut (outside up), from the real wall pieces: the
    body, the glue tabs (orange), the joints (black line, J label) and the numbered points."""
    T, D = lp.TAB_IN, L.depth
    pad = 0.2
    W = int((s1 - s0 + 2 * pad) * ppi)
    H = int((2 * T + D + 0.9) * ppi)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    top = 0.55

    def P(s, y):
        return ((s - s0 + pad) * ppi, (y + top) * ppi)
    d.text((6, 4), title, font=font("bold", max(16, ppi // 4)), fill=INK)
    for p in L.wall:
        a, b = p.meta["s0"], p.meta["s1"]
        if b < s0 or a > s1:
            continue
        lo, hi = max(a, s0 - pad), min(b, s1 + pad)
        d.rectangle([P(lo, T), P(hi, T + D)], fill=(240, 232, 214), outline=(120, 120, 120))
        for t in p.tabs:
            q = [(x + a, y) for x, y in t]
            if max(x for x, _ in q) < s0 - pad or min(x for x, _ in q) > s1 + pad:
                continue
            if min(x for x, _ in t) >= p.meta["body"] - 1e-9:
                continue                                   # the joint's overlap tab (behind the next strip)
            d.polygon([P(x, y) for x, y in q], fill=TAB, outline=TAB_EDGE)
        if s0 <= a <= s1:
            d.line([P(a, -0.05), P(a, 2 * T + D + 0.05)], fill=INK, width=3)
            d.text(P(a + 0.04, T + D * 0.5), f"J{p.meta['joint_start']}", font=font("bold", ppi // 5), fill=INK)
        for x, y, text, *_ in p.labels:
            if str(text).isdigit() and s0 <= a + x <= s1:
                c = P(a + x - 0.04, T + 0.25)
                r = ppi * 0.11
                d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill="white", outline=INK, width=2)
                d.text(c, text, font=font("bold", int(ppi * 0.14)), fill=INK, anchor="mm")
    mm = ppi / 25.4
    d.line([(10, H - 12), (10 + 20 * mm, H - 12)], fill=INK, width=2)
    d.text((14 + 20 * mm, H - 22), "20 mm", font=font("sans", max(12, ppi // 7)), fill=SOFT)
    return img


def face_picture(L, ppi):
    p = L.front
    x0, y0, x1, y1 = p.bbox()
    pad = 0.3
    img = Image.new("RGB", (int((x1 - x0 + 2 * pad) * ppi), int((y1 - y0 + 2 * pad) * ppi) + 40), "white")
    d = ImageDraw.Draw(img)

    def P(q):
        return ((q[0] - x0 + pad) * ppi, (q[1] - y0 + pad) * ppi + 40)
    d.polygon([P(q) for q in p.cuts[0]], fill=(250, 246, 236), outline=INK)
    for t in p.tabs:
        d.polygon([P(q) for q in t], fill=FLAP, outline=(40, 80, 150))
    for pts, _ in p.folds:
        Q = [P(q) for q in pts]
        d.line(Q, fill=GREEN, width=3)
    for x, y, text, *_ in p.labels:
        if str(text).isdigit():
            d.text(P((x, y)), text, font=font("bold", ppi // 6), fill=SOFT, anchor="mm")
    d.text((8, 6), f"{p.id}: flaps on the straight edges (blue), folds green", font=font("bold", 18), fill=INK)
    return img


def main(out="docs/img"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    classic = letters.Word("Ly", font=str(FONT), tabs="classic").glyphs[0].parts[0]
    v = letters.Word("Ly", font=str(FONT), tabs="v").glyphs[0].parts[0]
    an = {n: s for n, ri, s in classic.anchors}
    s0, s1 = an[2] - 0.2, an[5] + 0.2
    ppi = 70
    a = stretch(classic, s0, s1, ppi, "classic: long tabs, 2 mm gaps (the inside curve 3-4 has two long tabs)")
    b = stretch(v, s0, s1, ppi, "v: V tabs on the curves, no tab where the face flaps glue (straight runs)")
    both = Image.new("RGB", (max(a.width, b.width), a.height + b.height + 10), "white")
    both.paste(a, (0, 0))
    both.paste(b, (0, a.height + 10))
    both.save(out / "tabs-wall-before-after.png", optimize=True)
    face_picture(v, 60).save(out / "tabs-face-flaps.png", optimize=True)
    vex, cave = tv.curve_spots(v)
    van = {n: s for n, ri, s in v.anchors}
    cave = (0, van[4] - 1.9, van[4] + 0.1)            # the inside curve between points 3 and 4
    tv.closeup_pair(v, cave, ppi=110, title="inside curve (points 3-4): face flap, then V tabs that fan open").save(
        out / "tabs-vtabs-inside-curve.png", optimize=True)
    tv.closeup_pair(v, vex, ppi=110, title="outside curve: the V cuts close to about 1 mm").save(
        out / "tabs-vtabs-outside-curve.png", optimize=True)
    top = tv.bent_top_view(v, 0, 0.0, v.outline.outer.perimeter, ppi=70, margin=0.4)
    cap = Image.new("RGB", (top.width, top.height + 56), "white")
    cap.paste(top, (0, 56))
    cd = ImageDraw.Draw(cap)
    cd.text((8, 6), "from above, pattern side down:", font=font("bold", 17), fill=INK)
    cd.text((8, 28), "V tabs folded onto the face (orange), face flaps (blue)", font=font("bold", 17), fill=INK)
    cap.save(out / "tabs-top-view.png", optimize=True)
    print(out)


if __name__ == "__main__":
    main(*sys.argv[1:])
