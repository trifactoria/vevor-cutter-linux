"""Pictures of the glue layout of a 3D paper letter with tabs="v" (letterparts.plan_v): a stretch of the
wall strip drawn flat with its V-cut teeth, the same stretch from above with the teeth folded onto the
face (rigid paper on their chords, letterparts.tab_polygon), and the face flaps.  Used by the assembly
pages (assembly.py) and scripts/letters-tabs-pictures.py.  Nothing here changes a cut file.

Top views are mirrored like the assembly map (front face pattern side down, seen from above)."""

import math

from PIL import Image, ImageDraw

from . import letterparts as lp
from .common import font

INK = (30, 30, 30)
SOFT = (110, 110, 110)
GREEN = (0, 150, 0)
FACE = (236, 226, 200)          # darker than the assembly map's face: the white air must stand out
STRIP = (203, 190, 160)
TOOTH = (232, 160, 60)
TOOTH_EDGE = (150, 90, 20)
FLAP = (110, 150, 205)
FLAP_EDGE = (40, 80, 150)


def curve_spots(letter):
    """(convex, concave): the (ring index, s0, s1) of the longest run of teeth on an outside curve and on
    an inside curve (None when the letter has none), for close-ups."""
    if letter.v_plan is None:
        return None, None
    best = {1: None, -1: None}
    for ri, (ring, plan) in enumerate(zip(letter.outline.rings, letter.v_plan)):
        teeth = sorted(sp for sp in plan.spans if sp[5] == "tooth")
        run = []
        for sp in teeth + [None]:
            if sp is not None and run and abs(sp[0] - run[-1][1]) < 1e-6 and \
                    _sign(ring, sp) == _sign(ring, run[-1]):
                run.append(sp)
                continue
            if len(run) >= 2:
                sg = _sign(ring, run[0])
                if sg and (best[sg] is None or len(run) > best[sg][0]):
                    best[sg] = (len(run), ri, run[0][0], run[-1][1])
            run = [sp] if sp is not None else []
    return tuple(None if best[k] is None else best[k][1:] for k in (1, -1))


def _sign(ring, sp):
    r = lp.local_radius(ring, (sp[0] + sp[1]) / 2)
    return 0 if math.isinf(r) else (1 if r > 0 else -1)


def strip_flat(letter, ri, s0, s1, ppi=90, pad=0.25, depth_shown=0.75):
    """The strip from s0 to s1 drawn flat, outside up (as cut, front edge on top): the teeth above the
    fold line, the start of the wall below (depth_shown inches of it)."""
    T = lp.TAB_IN
    plan = letter.v_plan[ri]
    W = (s1 - s0 + 2 * pad) * ppi
    H = (T + depth_shown + 0.35) * ppi
    img = Image.new("RGB", (int(W), int(H)), "white")
    d = ImageDraw.Draw(img)

    def P(s, y):
        return ((s - s0 + pad) * ppi, (y + 0.1) * ppi)
    d.rectangle([P(s0 - pad * 0.6, T), P(s1 + pad * 0.6, T + depth_shown)], fill=STRIP)
    for sp in plan.spans:
        b0, b1, f0, f1, h = sp[:5]
        if b1 < s0 - pad or b0 > s1 + pad:
            continue
        poly = [P(b0, T), P(f0, T - h), P(f1, T - h), P(b1, T)]
        d.polygon(poly, fill=TOOTH, outline=TOOTH_EDGE)
    for x in range(int(P(s0 - pad * 0.6, 0)[0]), int(P(s1 + pad * 0.6, 0)[0]), 14):
        d.line([(x, P(0, T)[1]), (x + 8, P(0, T)[1])], fill=GREEN, width=3)
    lw = max(1, ppi // 60)
    mm = ppi / 25.4
    y = P(0, T + depth_shown)[1] + 8
    d.line([(10, y + 8), (10 + 10 * mm, y + 8)], fill=INK, width=lw + 1)
    d.text((14 + 10 * mm, y), "10 mm", font=font("sans", max(11, ppi // 7)), fill=SOFT)
    return img


def bent_top_view(letter, ri, s0, s1, ppi=90, margin=0.55, show_face=True):
    """From above (mirrored, pattern side down) around the stretch s0..s1: the face, its outline, the wall
    line, and the teeth folded flat onto the face as rigid pieces on their chords; flaps as blue bands."""
    o = letter.outline
    ring = o.rings[ri]
    plan = letter.v_plan[ri]
    pts = [ring.at(s0 + (s1 - s0) * k / 40)[0] for k in range(41)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1 = min(xs) - margin, max(xs) + margin
    y0, y1 = min(ys) - margin, max(ys) + margin
    W, H = int((x1 - x0) * ppi), int((y1 - y0) * ppi)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    def P(p):                                   # mirrored: x runs right to left
        return ((x1 - p[0]) * ppi, (y1 - p[1]) * ppi)
    if show_face:
        mask = Image.new("L", img.size, 0)
        md = ImageDraw.Draw(mask)
        md.polygon([P(p) for p in o.outer.pts], fill=255)
        for r in o.rings[1:]:
            md.polygon([P(p) for p in r.pts], fill=0)
        img.paste(Image.new("RGB", img.size, FACE), (0, 0), mask)
    for sp in plan.spans:
        if sp[1] < s0 - 0.6 or sp[0] > s1 + 0.6:
            continue
        d.polygon([P(p) for p in lp.tab_polygon(ring, sp)], fill=TOOTH, outline=TOOTH_EDGE)
    for f in plan.flaps:
        a, b = f["s0"], f["s1"]
        q = [ring.at(a + (b - a) * k / 20)[0] for k in range(21)]
        d.line([P(p) for p in q], fill=FLAP, width=max(4, ppi // 12))
    lw = max(2, ppi // 40)
    for r in o.rings:
        Q = [P(p) for p in r.pts]
        d.line(Q + Q[:1], fill=(60, 60, 60), width=lw)
    # the wall, standing on the outline: a thick strip just outside it
    wall = []
    for k in range(81):
        (x, y), t = ring.at(s0 - 0.5 + (s1 - s0 + 1.0) * k / 80)
        wall.append(P((x + t[1] * 0.02, y - t[0] * 0.02)))
    d.line(wall, fill=(120, 100, 70), width=max(3, ppi // 25))
    mm = ppi / 25.4
    d.line([(10, H - 14), (10 + 10 * mm, H - 14)], fill=INK, width=lw)
    d.text((14 + 10 * mm, H - 24), "10 mm", font=font("sans", max(11, ppi // 7)), fill=SOFT)
    return img


def closeup_pair(letter, spot, ppi=90, title=None, width=None, height=None, title_px=18):
    """strip_flat over bent_top_view for one spot (ring, s0, s1), with a caption line; fitted into
    width x height pixels when given (the title keeps its size)."""
    ri, s0, s1 = spot
    a = strip_flat(letter, ri, s0, s1, ppi)
    b = bent_top_view(letter, ri, s0, s1, ppi)
    w = max(a.width, b.width)
    body = Image.new("RGB", (w, a.height + b.height + 8), "white")
    body.paste(a, ((w - a.width) // 2, 0))
    body.paste(b, ((w - b.width) // 2, a.height + 8))
    top = title_px + 12 if title else 0
    if width or height:
        W = width or body.width
        H = (height - top) if height else body.height * W // body.width
        s = min(W / body.width, H / body.height)
        body = body.resize((max(1, int(body.width * s)), max(1, int(body.height * s))), Image.LANCZOS)
        out = Image.new("RGB", (W, H + top), "white")
        out.paste(body, ((W - body.width) // 2, top))
    else:
        tw = int(font("bold", title_px).getlength(title)) + 10 if title else 0
        out = Image.new("RGB", (max(body.width, tw), body.height + top), "white")
        out.paste(body, ((out.width - body.width) // 2, top))
    if title:
        ImageDraw.Draw(out).text((4, 2), title, font=font("bold", title_px), fill=INK)
    return out
