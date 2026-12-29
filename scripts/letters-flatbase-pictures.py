#!/usr/bin/env python3
"""Pictures of the flat bottoms (letters --flat-base) for the docs, on the word "CURLY" in the bundled
Shrikhand with the drawn demo pattern (never a user's picture):

  flatbase-letters.png    the letters: the font outline (grey dashes), the cut outline, the flat base
                          (thick blue), the centre of mass of the face (red dot, dropped to the table) and
                          the contact span, with the numbers of the standing check
  flatbase-pieces.png     the BASE plate of the U as cut (tabs, fold lines) and, for comparison, the FOOT
                          plate a lowercase y gets (its centre of mass is outside its base)
  flatbase-assembled.png  the assembled word standing on a table line (cabinet view, pattern on)
  flatbase-foot.png       the lowercase y with its foot, assembled

    uv run --no-project --with pillow --with numpy --with opencv-python-headless --with fonttools python \
        scripts/letters-flatbase-pictures.py [OUT_DIR] [WORD]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from crafts import flatbase as fb, letterparts as lp, letters, pattern as pat  # noqa: E402
from crafts.common import font  # noqa: E402

FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
WORD = "CURLY"
INK = (30, 30, 30)
SOFT = (120, 120, 120)
FACE = (250, 244, 228)
BASE = (40, 90, 200)
COM = (210, 40, 40)
TAB = (232, 160, 60)
TAB_EDGE = (150, 90, 20)
GREEN = (0, 150, 0)


def dashed(d, a, b, fill, width=1, on=6, off=4):
    import math
    L = math.dist(a, b)
    if L < 1e-9:
        return
    n = int(L // (on + off)) + 1
    for k in range(n):
        t0, t1 = k * (on + off) / L, min(1.0, (k * (on + off) + on) / L)
        d.line([(a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)], fill=fill, width=width)


def letter_panel(word, g, ppi=48):
    L = g.parts[0]
    o = L.outline
    ox, oy = o.origin
    raw = g.font_polys                       # the font outline, inches, y up, baseline 0
    xs = [p[0] for c in raw for p in c] + [ox, ox + o.width]
    ys = [p[1] for c in raw for p in c]
    x0, x1 = min(xs) - 0.6, max(xs) + 0.6
    y0, y1 = min(ys) - 0.9, max(ys) + 0.3
    W, H = int((x1 - x0) * ppi), int((y1 - y0) * ppi) + 110
    W = max(W, 470)                          # room for the three caption lines
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    def P(x, y):                             # glyph inches -> pixels
        return ((x - x0) * ppi, (y1 - y) * ppi)

    def Q(x, y):                             # letter space (outline) -> pixels
        return P(x + ox, y + oy)
    d.polygon([Q(*p) for p in o.outer.pts], fill=FACE)
    for r in o.rings[1:]:
        d.polygon([Q(*p) for p in r.pts], fill="white")
    for c in raw:
        pts = [P(*p) for p in c]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            dashed(d, a, b, SOFT, 1, 5, 4)
    for r in o.rings:
        pts = [Q(*p) for p in r.pts]
        d.line(pts + pts[:1], fill=INK, width=2)
    # table line at the cut, flat base, centre of mass
    yt = Q(0, 0)[1]
    d.line([(8, yt), (W - 8, yt)], fill=(170, 170, 170), width=1)
    for a, b in o.flats:
        d.line([Q(a, 0), Q(b, 0)], fill=BASE, width=6)
    st = L.standing["own"]
    from crafts.flatbase import silhouette
    _, cx, cy = silhouette([r.pts for r in o.rings])
    c = Q(cx, cy)
    dashed(d, c, (c[0], yt), COM, 2, 6, 4)
    d.ellipse([c[0] - 7, c[1] - 7, c[0] + 7, c[1] + 7], fill=COM, outline="white", width=2)
    ca, cb = st["contact"]
    yb = yt + 16
    d.line([Q(ca, 0)[0], yb, Q(cb, 0)[0], yb], fill=BASE, width=2)
    for x in (ca, cb):
        d.line([Q(x, 0)[0], yb - 6, Q(x, 0)[0], yb + 6], fill=BASE, width=2)
    d.polygon([(c[0], yt + 2), (c[0] - 7, yt + 13), (c[0] + 7, yt + 13)], fill=COM)
    row = next(r for r in word.standing() if r["tag"] == L.tag)
    cut = {"flat bar": "flat bar, trued up 1 mm", "trimmed": f"cut {row['trim_in']:.2f} in up",
           "trimmed deeper": f"cut deeper, {row['trim_in']:.2f} in up"}[row["cut"]]
    lines = [(f"{g.ch}: {cut}", "bold", INK),
             (f"base {row['contact_in']:.1f} in, centre of mass {row['margin_in']:.2f} in inside", "sans", INK),
             ("stands on its own" if not row["foot"] else f"FOOT {row['foot_in']:.1f} in", "sans",
              (0, 120, 0) if not row["foot"] else COM)]
    y = H - 100
    for text, kind, col in lines:
        d.text((12, y), text, font=font(kind, 20), fill=col)
        y += 28
    return img


def hstack(images, gap=24, bg="white"):
    W = sum(i.width for i in images) + gap * (len(images) - 1)
    H = max(i.height for i in images)
    out = Image.new("RGB", (W, H), bg)
    x = 0
    for i in images:
        out.paste(i, (x, H - i.height))
        x += i.width + gap
    return out


def titled(img, title, sub=None):
    pad = 70 if sub else 46
    probe = ImageDraw.Draw(img)
    tw = max(probe.textlength(title, font=font("bold", 26)), probe.textlength(sub or "", font=font("sans", 18)))
    out = Image.new("RGB", (int(max(img.width, tw)) + 30, img.height + pad + 15), "white")
    d = ImageDraw.Draw(out)
    d.text((15, 10), title, font=font("bold", 26), fill=INK)
    if sub:
        d.text((15, 42), sub, font=font("sans", 18), fill=SOFT)
    out.paste(img, (15, pad))
    return out


def piece_picture(piece, ppi=70, title=None):
    x0, y0, x1, y1 = piece.bbox()
    m = 0.25
    W, H = int((x1 - x0 + 2 * m) * ppi), int((y1 - y0 + 2 * m) * ppi) + 34
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    def P(p):
        return ((p[0] - x0 + m) * ppi, (p[1] - y0 + m) * ppi + 34)
    for c in piece.cuts:
        d.polygon([P(p) for p in c], fill=FACE)
    for t in piece.tabs:
        d.polygon([P(p) for p in t], fill=TAB, outline=TAB_EDGE)
    for c in piece.cuts:
        pts = [P(p) for p in c]
        d.line(pts + pts[:1], fill=(200, 40, 40), width=2)
    for pts, kind in piece.folds:
        q = [P(p) for p in pts]
        for a, b in zip(q, q[1:]):
            if kind == "mountain":
                dashed(d, a, b, GREEN, 2, 8, 5)
            elif kind == "valley":
                d.line([a, b], fill=GREEN, width=2)
            else:
                dashed(d, a, b, (90, 160, 90), 1, 3, 3)
    for x, y, text, size, ang, col in piece.labels:
        if ang == 0 and size >= 0.11:
            d.text(P((x, y)), str(text), font=font("bold" if size >= 0.17 else "sans", max(11, int(size * ppi))),
                   fill=col, anchor="mm")
    if title:
        tw = int(d.textlength(title, font=font("bold", 20))) + 16
        if tw > W:
            wide = Image.new("RGB", (tw, H), "white")
            wide.paste(img, (0, 0))
            img, d = wide, ImageDraw.Draw(wide)
        d.text((8, 6), title, font=font("bold", 20), fill=INK)
    return img


def from_below(L, ppi=40):
    """The assembled letter seen from the front, below and to the right (a cabinet view of the letter
    flipped upside down, flipped back): the bottom of the box shows, the BASE plate tinted blue."""
    from types import SimpleNamespace
    o = L.outline
    H = o.height
    flip = [[(x, H - y) for x, y in r.pts] for r in o.rings]
    fo = lp.Outline("x", polys=flip)
    fake = SimpleNamespace(outline=fo, depth=L.depth, foot=None, rib_pieces=[])
    img = letters.oblique_view(fake, ppi=ppi, mode="assembled")
    d = ImageDraw.Draw(img, "RGBA")
    D, dx, dy = L.depth, L.depth * 0.75, L.depth * 0.75
    x_shift = fo.origin[0]                  # Outline moved the flipped rings to x = 0

    def S(x, y, z):
        return (6 + (x - x_shift + dx * z / D) * ppi, 6 + (fo.height + dy - (y + dy * z / D)) * ppi)
    for a, b in o.flats:
        quad = [S(a, H, 0), S(b, H, 0), S(b, H, 1), S(a, H, 1)]
        d.polygon(quad, fill=(40, 90, 200, 150), outline=(20, 50, 140, 255))
    return img.transpose(Image.FLIP_TOP_BOTTOM)


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pt = pat.Pattern(pat.demo_pattern(), 3.0)
    word = letters.Word(WORD, font=str(FONT), height=8.5, tabs="v", flat_base=fb.DEFAULT_FLAT_IN)
    panels = [letter_panel(word, g) for g in word.glyphs]
    titled(hstack(panels), f"{WORD} with flat bottoms (--flat-base 0.35)",
           "grey dashes: the font outline; blue: the flat base; red: the centre of mass of the face, dropped to "
           "the table").save(out / "flatbase-letters.png", optimize=True)

    U = next((g for g in word.glyphs if g.ch == "U"), word.glyphs[0]).parts[0]
    base = U.base_pieces[0]
    lower = letters.Word("y", font=str(FONT), height=8.5, tabs="v", flat_base=fb.DEFAULT_FLAT_IN)
    y = lower.glyphs[0].parts[0]
    pics = [piece_picture(base, title=f"{base.id}: the BASE plate of the U ({base.meta['body']:.1f} x "
                                      f"{U.depth:g} in)")]
    if y.foot is not None:
        pics.append(piece_picture(y.foot, title=f"{y.foot.id}: foot of a lowercase y ({y.foot.meta['width']:.1f} in)"))
    titled(hstack(pics, 40), "The base piece",
           "orange: glue tabs (one to each face, J tab at the end folds up at the corner); green: fold lines "
           "(dashed = mountain)").save(out / "flatbase-pieces.png", optimize=True)

    ob = letters.word_oblique(word, ppi=40, pattern=pt)
    d = ImageDraw.Draw(ob)
    top = max(g.bounds()[3] for g in word.glyphs) + word.depth * 0.75 + 0.4      # as word_oblique
    x_left = min(px + g.bounds()[0] for g, px in word.sequence if g) - 0.4
    shift = word.depth * 0.75 + 0.15
    for k, (g, px) in enumerate(word.sequence):
        if g is None:
            continue
        L = g.parts[0]
        yt = (top - L.outline.origin[1]) * 40                  # the letter's flat bottom, front edge
        xa = (px + k * shift + L.outline.origin[0] - x_left - 0.3) * 40
        xb = xa + (L.outline.width + word.depth * 0.75 + 0.6) * 40
        d.line([(xa, yt + 1), (xb, yt + 1)], fill=(120, 120, 120), width=2)
    below = hstack([from_below(g.parts[0]) for g in word.glyphs], 40)
    both = Image.new("RGB", (max(ob.width, below.width), ob.height + below.height + 50), "white")
    both.paste(ob, (0, 0))
    ImageDraw.Draw(both).text((10, ob.height + 10), "seen from below: the BASE plates (blue) are the flat bottoms",
                              font=font("sans", 20), fill=SOFT)
    both.paste(below, (0, ob.height + 50))
    titled(both, "Assembled: each letter stands on its BASE plate",
           "cabinet view, demo pattern; grey line = the table").save(out / "flatbase-assembled.png", optimize=True)

    if y.foot is not None:
        v = letters.oblique_view(y, ppi=40, pattern=pt, origin=(y.outline.origin[0], y.outline.origin[1]))
        titled(v, "A lowercase y on its FOOT", "its tail puts the centre of mass outside the base: the foot is "
               "1.5 x the base and reaches 0.5 in past it").save(out / "flatbase-foot.png", optimize=True)
    for r in word.standing():
        print(f"{r['tag']}: {r['cut']} {r['trim_in']:.3f} in, contact {r['contact_in']:.2f} in "
              f"({r['contact'][0]:.2f}-{r['contact'][1]:.2f}), centre of mass x {r['cx_in']:.2f}, margin "
              f"{r['margin_in']:.2f} in, inside {r['inside']}, foot {r['foot']}")
    for r in lower.standing():
        print(f"{r['tag']} (lowercase): contact {r['contact_in']:.2f} in, margin {r['margin_in']:.2f}, foot "
              f"{r['foot_in']} in, margin with foot {r['margin_foot_in']}")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        WORD = sys.argv[2]
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs" / "img")
