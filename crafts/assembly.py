"""Assembly instructions for one 3D paper letter (letters.py): 2-4 letter-size pages per glyph part.

1. Parts: every piece drawn as its guide side looks (the back of the printed sheet, the side the
   builder sees after turning the piece over), named as printed (L-F, L-W1, L-R2 ...), a one-line
   description and a checklist (piece, sheet, paper, size, how many, done box).
2. Map: the face outline as it lies on the table (front face pattern side DOWN, so the guide side is
   up and the letter reads mirrored), the numbered points (the same numbers as on the backs of the
   faces and the wall strips), where each wall strip runs, the joints J1, J2 ..., the direction of
   travel, the ribs as dotted lines, and a 3/4 view of the finished letter.
3. Steps, each with a small picture in the same style: score and fold, join the strips, wall onto the
   front face (with close-ups of a sharp corner and an inside curve), ribs, back face, finishing.
4. Tricky spots from the checks (narrow notches, tight inside curves, few glue tabs) with close-ups.

Coordinates: letter space has y up and is seen from the front (letterparts.py).  The map and the
tray pictures show it mirrored left to right (X = width - x), as seen from above with the front face
pattern side down.  Nothing here changes a cut file or a printed page.
"""

import math

import numpy as np
from PIL import Image, ImageDraw

from . import duplex as dx
from . import instructions as ins
from . import letterparts as lp
from .common import font

INK = (30, 30, 30)
SOFT = (110, 110, 110)
GREEN = (0, 150, 0)
FACE = (250, 246, 236)
PAPER_BG = (232, 232, 232)
RIB = (196, 150, 100)
STRIP_COLOURS = [(214, 96, 77), (67, 147, 195), (90, 174, 97), (240, 180, 50), (153, 112, 171),
                 (64, 180, 170), (230, 120, 170), (140, 140, 60), (120, 120, 200), (200, 140, 80),
                 (100, 100, 100), (180, 80, 120)]
STEP_W = 470                    # step picture width, pixels at ins.IDPI
CAP_W = 240                     # caption width under a piece on the parts page


def strip_colour(k):
    return STRIP_COLOURS[(k - 1) % len(STRIP_COLOURS)]


def _num(pid):
    return int("".join(c for c in pid.split("-")[-1] if c.isdigit()) or 0)


# ------------------------------------------------------------------ facts about a letter

def wall_anchors(letter):
    """{wall piece id: [anchor numbers printed on it]}: every anchor lies on exactly one strip."""
    out = {p.id: [] for p in letter.wall}
    for num, ri, s in letter.anchors:
        for p in letter.wall:
            if p.meta["ring"] == ri and p.meta["s0"] - 1e-9 <= s < p.meta["s1"] - 1e-9:
                out[p.id].append(num)
                break
    return out


def face_anchor_numbers(letter):
    """Anchor numbers printed on the front face (its labels that are digits)."""
    return [int(t) for _, _, t, *_ in letter.front.labels if str(t).isdigit()]


def rib_ends(letter):
    """{rib id: [(wall id, ring index, arc length), (..)]}: the wall strips each rib end glues to
    (the boxes printed on the wall, see Letter._mark_rib_ends)."""
    o = letter.outline
    out = {}
    for rp in letter.rib_pieces:
        rib = rp.meta["rib"]
        ends = []
        for x in (rib["x0"] - lp.WALL_T_IN - 0.02, rib["x1"] + lp.WALL_T_IN + 0.02):
            pt = (x, rib["y"])
            ri = min(range(len(o.rings)), key=lambda i: o.rings[i].nearest(pt)[0])
            s = o.rings[ri].nearest(pt)[1]
            wid = next((p.id for p in letter.wall if p.meta["ring"] == ri and p.meta["s0"] <= s < p.meta["s1"]), None)
            ends.append((wid, ri, s))
        out[rp.id] = ends
    return out


def nearest_place(letter, p):
    """(ring index, arc length, nearest anchor number, wall id) for a point in letter space."""
    o = letter.outline
    ri = min(range(len(o.rings)), key=lambda i: o.rings[i].nearest(p)[0])
    ring = o.rings[ri]
    s = ring.nearest(p)[1]
    best = None
    for num, r2, s2 in letter.anchors:
        if r2 != ri:
            continue
        d = min(abs(s - s2), ring.perimeter - abs(s - s2))
        if best is None or d < best[0]:
            best = (d, num)
    wid = next((w.id for w in letter.wall if w.meta["ring"] == ri and w.meta["s0"] <= s < w.meta["s1"]), None)
    return ri, s, best[1] if best else None, wid


def checklist_rows(letter, sheet_of):
    """[(done box, piece, what, sheet, paper, size, how many)] for every piece of the letter."""
    rows = []
    for pc in letter.pieces:
        w_, h_ = pc.size()
        what = {"front": "front face", "back": "back face", "wall": "wall strip", "rib": "rib",
                "foot": "foot plate"}[pc.kind]
        if pc.kind == "wall" and pc.meta.get("base"):
            what = "base plate"
        sh = sheet_of.get(pc.id, ("?", "?"))
        rows.append(("", pc.id, what, str(sh[0]), sh[1], f"{w_:.1f} x {h_:.1f}", "1"))
    return rows


def map_numbers(letter):
    """The numbers drawn on the map (one per anchor point)."""
    return [num for num, _, _ in letter.anchors]


def describe(letter, piece):
    """One line for the parts page."""
    flaps = bool(piece.tabs) and piece.kind in ("front", "back")
    if piece.kind == "front":
        return ("front face. Lies pattern side DOWN; the wall glues onto this side first" +
                ("; its flaps fold up along the straight edges" if flaps else ""))
    if piece.kind == "back":
        return ("back face (mirror shape). Goes on LAST, pattern side up" +
                ("; its flaps fold down inside the wall" if flaps else ""))
    if piece.kind == "foot":
        return (f"foot plate, {piece.meta['width']:.1f} in wide: fold in half, glue flat, then glue it under the "
                "base (its place is printed on it), 100 lb")
    if piece.kind == "wall" and piece.meta.get("base"):
        return (f"BASE plate: the flat bottom, {piece.meta['body']:.1f} x {letter.depth:g} in, a long tab to each "
                f"face; joins the strips at both corners (tab J{piece.meta['joint_end']} folds up), 100 lb")
    if piece.kind == "wall":
        nums = wall_anchors(letter)[piece.id]
        ring = letter.outline.rings[piece.meta["ring"]]
        where = "" if len(letter.outline.rings) == 1 else f" ({ring.name})"
        pts = f"points {nums[0]}-{nums[-1]}" if len(nums) > 1 else (f"point {nums[0]}" if nums else "no point")
        glue = ""
        if "glue" in piece.meta:
            g = piece.meta["glue"]
            bits = []
            if g["teeth"]:
                bits.append(f"{g['teeth']} V tabs")
            if g["long"]:
                bits.append(f"{g['long']} long tab{'s' if g['long'] > 1 else ''}")
            if g["flap_in"] > 0.05:
                bits.append(f"{g['flap_in']:.1f} in on face flaps")
            glue = " (" + ", ".join(bits) + ")" if bits else ""
        return (f"wall strip{where}, {pts}, {piece.meta['body']:.1f} in + tab J{piece.meta['joint_end']}{glue}, "
                f"100 lb")
    rib = piece.meta["rib"]
    return (f"rib across the letter {rib['y']:.1f} in up, tabs toward the "
            f"{'top' if rib['side'] > 0 else 'bottom'}, 100 lb")


# ------------------------------------------------------------------ drawing helpers

def _text(d, xy, text, size, fill=INK, kind="sans", anchor="la"):
    d.text(xy, text, font=font(kind, size), fill=fill, anchor=anchor)


def _label(d, xy, text, size=20, fill=INK, bg=(255, 255, 255), kind="bold", pad=3, outline=None):
    f = font(kind, size)
    x0, y0, x1, y1 = d.textbbox(xy, text, font=f, anchor="mm")
    d.rounded_rectangle([x0 - pad, y0 - pad, x1 + pad, y1 + pad], radius=pad + 2, fill=bg, outline=outline,
                        width=2 if outline else 0)
    d.text(xy, text, font=f, fill=fill, anchor="mm")
    return (x0 - pad, y0 - pad, x1 + pad, y1 + pad)


def _arrow(d, a, b, fill=INK, width=3, head=12):
    d.line([a, b], fill=fill, width=width)
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    d.polygon([b, (b[0] - head * math.cos(ang - 0.42), b[1] - head * math.sin(ang - 0.42)),
               (b[0] - head * math.cos(ang + 0.42), b[1] - head * math.sin(ang + 0.42))], fill=fill)


def _hatch(img, polys, step=6, width=1):
    if not polys:
        return
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    for t in polys:
        if len(t) >= 3:
            md.polygon(t, fill=255)
    hatch = Image.new("RGB", img.size, (240, 240, 240))
    hd = ImageDraw.Draw(hatch)
    for k in range(-img.height, img.width, step):
        hd.line([(k, 0), (k + img.height, img.height)], fill=(190, 190, 190), width=width)
    img.paste(hatch, (0, 0), mask)


def _overlaps(box, boxes, pad=2):
    return any(not (box[2] + pad < b[0] or b[2] + pad < box[0] or box[3] + pad < b[1] or b[3] + pad < box[1])
               for b in boxes)


# ------------------------------------------------------------------ a piece, guide side up

def piece_back(piece, ppi, bg=PAPER_BG, pad_in=0.1):
    """The piece as its guide side looks (the back of the printed sheet, flipped on the long edge),
    held so that its name reads upright: mirrored left to right, guides as back_page draws them."""
    x0, y0, x1, y1 = piece.bbox()
    W = int(math.ceil((x1 - x0 + 2 * pad_in) * ppi))
    H = int(math.ceil((y1 - y0 + 2 * pad_in) * ppi))
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    def Pin(p):                       # piece inches -> image inches (mirrored)
        return (x1 - p[0] + pad_in, p[1] - y0 + pad_in)

    def P(p):
        q = Pin(p)
        return (q[0] * ppi, q[1] * ppi)
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    md.polygon([P(p) for p in piece.cuts[0]], fill=255)
    for c in piece.cuts[1:]:
        md.polygon([P(p) for p in c], fill=0)
    img.paste(Image.new("RGB", img.size, "white"), (0, 0), mask)
    _hatch(img, [[P(p) for p in t] for t in piece.tabs], step=max(3, int(ppi * 0.06)))
    s = ppi / 300.0
    for pts, kind in piece.folds:
        dx.draw_fold(d, [P(p) for p in pts], dx.other_side(kind), max(s, 0.34))
    for c in piece.cuts:
        Q = [P(p) for p in c]
        d.line(Q + Q[:1], fill=(90, 90, 90), width=max(1, round(ppi / 60)))
    for x, y, text, size, ang, col in piece.labels:
        dx.put_text(img, Pin((x, y)), text, size, dx.flip_angle(ang), col, ppi)
    return img


# ------------------------------------------------------------------ the map (mirrored, from above)

class View:
    """Letter space -> pixels for the mirrored top view (front face pattern side down)."""

    def __init__(self, letter, k, margin=0.9):
        self.L, self.k, self.m = letter, k, margin
        o = letter.outline
        self.w, self.h = o.width, o.height
        self.size = (int((o.width + 2 * margin) * k), int((o.height + 2 * margin) * k))

    def P(self, p):
        x, y = p
        return ((self.w - x + self.m) * self.k, (self.h - y + self.m) * self.k)

    def V(self, v):                   # a direction (unit vector) in letter space -> pixels (y down)
        return (-v[0], -v[1])


def _outward(ring, s):
    (x, y), d = ring.at(s)
    return (x, y), d, (d[1], -d[0])           # material on the left: outward is the right normal


FLAP_COL = (60, 110, 190)          # face flaps on the map (blue band inside the outline)
TOOTH_COL = (225, 140, 40)         # V tabs and long tabs of the wall strip (orange teeth inside the outline)


def draw_glue(d, letter, v):
    """tabs="v": how each stretch is glued, drawn just inside the outline: a blue band where the faces
    have flaps, the wall's teeth (folded flat, true shape) in orange elsewhere."""
    o = letter.outline
    band = max(4, v.k * 0.07)
    for ring, plan in zip(o.rings, letter.v_plan):
        for f in plan.flaps:
            a, b = f["s0"], f["s1"]
            n = max(2, int((b - a) / 0.04))
            inner, outer = [], []
            for i in range(n + 1):
                (x, y), _, nrm = _outward(ring, a + (b - a) * i / n)
                p = v.P((x, y))
                nn = v.V((-nrm[0], -nrm[1]))
                outer.append((p[0] + nn[0] * 2, p[1] + nn[1] * 2))
                inner.append((p[0] + nn[0] * (2 + band), p[1] + nn[1] * (2 + band)))
            d.polygon(outer + inner[::-1], fill=FLAP_COL)
        for sp in plan.spans:
            d.polygon([v.P(p) for p in lp.tab_polygon(ring, sp)], fill=TOOTH_COL, outline=(150, 85, 20))


def glue_legend(letter, width=600, size=17):
    """A one-line picture: blue = face flaps, orange = V tabs on the strip."""
    img = Image.new("RGB", (width, size + 14), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([4, 6, 40, 6 + size * 0.6], fill=FLAP_COL)
    _text(d, (48, 2), "face flaps (fold up, glue to the inside of the wall)", size)
    x = 48 + font("sans", size).getlength("face flaps (fold up, glue to the inside of the wall)") + 24
    for i in range(3):
        bx = x + i * 14
        d.polygon([(bx, 8 + size * 0.6), (bx + 3, 6), (bx + 9, 6), (bx + 12, 8 + size * 0.6)], fill=TOOTH_COL)
    _text(d, (x + 48, 2), "V tabs on the strip (fold onto the face)", size)
    return img


def draw_map(letter, k=110, strips=True, ribs=True, numbers=True, arrows=True, joints=True, face_fill=FACE,
             highlight=None, num_size=None, glue=True):
    """(image, View): the top view with strip bands, joints, ribs and numbered points (and, for
    tabs="v", the face flaps and the strip's teeth: draw_glue)."""
    v = View(letter, k)
    img = Image.new("RGB", v.size, "white")
    d = ImageDraw.Draw(img)
    o = letter.outline
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    md.polygon([v.P(p) for p in o.outer.pts], fill=255)
    for r in o.rings[1:]:
        md.polygon([v.P(p) for p in r.pts], fill=0)
    img.paste(Image.new("RGB", img.size, face_fill), (0, 0), mask)
    lw = max(2, round(k / 45))
    boxes = []
    band = 0.16 * k
    if strips:
        for p in letter.wall:
            ring = o.rings[p.meta["ring"]]
            n = _num(p.id)
            col = strip_colour(n)
            s0, s1 = p.meta["s0"], p.meta["s1"]
            steps = max(2, int((s1 - s0) / 0.04))
            outer_pts, inner_pts = [], []
            for i in range(steps + 1):
                s = s0 + (s1 - s0) * i / steps
                (x, y), _, nrm = _outward(ring, s)
                a = v.P((x, y))
                nn = v.V(nrm)
                inner_pts.append((a[0] + nn[0] * 4, a[1] + nn[1] * 4))
                outer_pts.append((a[0] + nn[0] * (4 + band), a[1] + nn[1] * (4 + band)))
            d.polygon(inner_pts + outer_pts[::-1], fill=col if highlight in (None, p.id) else (215, 215, 215))
            if arrows:
                for f in ((0.5,) if (s1 - s0) < 3 else (0.3, 0.7)):
                    s = s0 + (s1 - s0) * f
                    (x, y), dd, nrm = _outward(ring, s)
                    a = v.P((x, y))
                    nn, tt = v.V(nrm), v.V(dd)
                    c = (a[0] + nn[0] * (4 + band / 2), a[1] + nn[1] * (4 + band / 2))
                    L_ = 0.42 * k
                    _arrow(d, (c[0] - tt[0] * L_ / 2, c[1] - tt[1] * L_ / 2), (c[0] + tt[0] * L_ / 2, c[1] + tt[1] * L_ / 2),
                           fill="white", width=max(2, lw - 1), head=max(8, k // 9))
            # strip name, outside the band at its middle
            sm = (s0 + s1) / 2
            (x, y), _, nrm = _outward(ring, sm)
            a = v.P((x, y))
            nn = v.V(nrm)
            for extra in (0.38, 0.6, 0.85, 1.1):
                c = (a[0] + nn[0] * (band + extra * k), a[1] + nn[1] * (band + extra * k))
                f = font("bold", int(k * 0.26))
                bb = d.textbbox(c, p.id.split("-")[-1], font=f, anchor="mm")
                if not _overlaps(bb, boxes):
                    break
            boxes.append(_label(d, c, p.id.split("-")[-1], int(k * 0.26), fill="white", bg=col))
    if glue and letter.v_plan is not None:
        draw_glue(d, letter, v)
    for r in o.rings:
        Q = [v.P(p) for p in r.pts]
        d.line(Q + Q[:1], fill=(60, 60, 60), width=lw, joint="curve")
    if joints:
        for p in letter.wall:
            ring = o.rings[p.meta["ring"]]
            s0 = p.meta["s0"]
            # the overlap tab of the previous strip lies behind the first OVERLAP_IN of this one
            pts = []
            for i in range(9):
                s = s0 + lp.OVERLAP_IN * i / 8
                (x, y), _, nrm = _outward(ring, s)
                a = v.P((x, y))
                nn = v.V(nrm)
                pts.append((a[0] + nn[0] * (4 + band + 3), a[1] + nn[1] * (4 + band + 3)))
            d.line(pts, fill=INK, width=max(3, lw + 1))
            (x, y), _, nrm = _outward(ring, s0)
            a = v.P((x, y))
            nn = v.V(nrm)
            d.line([(a[0] - nn[0] * 6, a[1] - nn[1] * 6), (a[0] + nn[0] * (band + 10), a[1] + nn[1] * (band + 10))],
                   fill=INK, width=max(3, lw + 1))
            c = (a[0] + nn[0] * (band + 0.3 * k), a[1] + nn[1] * (band + 0.3 * k))
            jn = f"J{p.meta['joint_start']}"
            f = font("bold", int(k * 0.2))
            bb = d.textbbox(c, jn, font=f, anchor="mm")
            if _overlaps(bb, boxes):
                c = (a[0] + nn[0] * (band + 0.62 * k), a[1] + nn[1] * (band + 0.62 * k))
            boxes.append(_label(d, c, jn, int(k * 0.2), fill=INK, bg=(255, 255, 255), outline=INK))
    if ribs:
        for rp in letter.rib_pieces:
            rib = rp.meta["rib"]
            a, b = v.P((rib["x0"], rib["y"])), v.P((rib["x1"], rib["y"]))
            dx.dashed(d, a, b, (120, 70, 20), max(3, lw + 1), k * 0.1, k * 0.07)
            for e in (a, b):
                d.ellipse([e[0] - lw * 2, e[1] - lw * 2, e[0] + lw * 2, e[1] + lw * 2], fill=(120, 70, 20))
            side = rib["side"]
            mid = ((a[0] + b[0]) / 2, a[1])
            # a short arrow: the side the face tabs point to
            tip = (mid[0] + 0.32 * k, mid[1] - side * 0.28 * k)
            _arrow(d, (mid[0] + 0.32 * k, mid[1]), tip, fill=(120, 70, 20), width=max(2, lw), head=max(7, k // 12))
            f = font("bold", int(k * 0.2))
            c = None
            for fx in (0.5, 0.3, 0.7, 0.15, 0.85):
                for dy_ in (0.2, -0.2):
                    cand = (a[0] + (b[0] - a[0]) * fx - 0.25 * k, a[1] + side * dy_ * k)
                    bb = d.textbbox(cand, rp.id.split("-")[-1], font=f, anchor="mm")
                    if not _overlaps((bb[0] - 4, bb[1] - 4, bb[2] + 4, bb[3] + 4), boxes):
                        c = cand
                        break
                if c:
                    break
            c = c or (mid[0] - 0.25 * k, mid[1] + side * 0.2 * k)
            boxes.append(_label(d, c, rp.id.split("-")[-1], int(k * 0.2), fill="white", bg=(120, 70, 20)))
    if numbers:
        ns = num_size or max(14, int(k * 0.2))
        for num, ri, s in letter.anchors:
            ring = o.rings[ri]
            (x, y), dd, nrm = _outward(ring, s)
            a = v.P((x, y))
            d.ellipse([a[0] - lw * 2.2, a[1] - lw * 2.2, a[0] + lw * 2.2, a[1] + lw * 2.2], fill=INK)
            inn = v.V((-nrm[0], -nrm[1]))
            tt = v.V(dd)
            placed = None
            f = font("bold", ns)
            for dist in (0.3, 0.48, 0.66, 0.84, 1.02):
                for lat in (0, 0.22, -0.22, 0.44, -0.44):
                    c = (a[0] + inn[0] * dist * k + tt[0] * lat * k, a[1] + inn[1] * dist * k + tt[1] * lat * k)
                    bb = d.textbbox(c, str(num), font=f, anchor="mm")
                    bb = (bb[0] - 6, bb[1] - 6, bb[2] + 6, bb[3] + 6)
                    if not _overlaps(bb, boxes):
                        placed = c
                        break
                if placed:
                    break
            placed = placed or (a[0] + inn[0] * 0.3 * k, a[1] + inn[1] * 0.3 * k)
            if math.dist(placed, a) > 0.35 * k:
                d.line([a, placed], fill=(90, 90, 90), width=1)
            r_ = ns * 0.75
            d.ellipse([placed[0] - r_, placed[1] - r_, placed[0] + r_, placed[1] + r_], fill="white", outline=INK,
                      width=2)
            d.text(placed, str(num), font=f, fill=INK, anchor="mm")
            boxes.append((placed[0] - r_, placed[1] - r_, placed[0] + r_, placed[1] + r_))
    return img, v


# ------------------------------------------------------------------ the open tray (3/4 view from above)

def tray_view(letter, ppi, walls=None, ribs=False, back=None, lift=0.0, show_numbers=True, strip_names=False,
              highlight=None, tilt=0.42, start=False, flaps=False):
    """Cabinet view from above of the build: the front face lying pattern side down (mirrored outline),
    walls standing on it.  walls: None (all) or a list of wall ids; ribs: True for all or a list of ids;
    back: None | "lifted" | "on" (the back face hovering above, or glued on); flaps: the front face's
    flaps (tabs="v") folded up."""
    o = letter.outline
    D = letter.depth
    dxz, dyz = D * tilt, D * tilt
    lift_in = (lift if back == "lifted" else 0.0)
    W = o.width + dxz * (1 + lift_in / D) + 0.6
    H = o.height + dyz * (1 + lift_in / D) + 0.6
    img = Image.new("RGB", (int(W * ppi), int(H * ppi)), "white")
    d = ImageDraw.Draw(img)
    top = o.height + dyz * (1 + lift_in / D) + 0.3

    def S(x, y, z=0.0):              # letter space (front view), z = height above the face (inches)
        X = o.width - x
        return ((0.3 + X + dxz * z / D) * ppi, (top - (y + dyz * z / D)) * ppi)
    lw = max(1, round(ppi / 50))
    # face
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    md.polygon([S(*p) for p in o.outer.pts], fill=255)
    for r in o.rings[1:]:
        md.polygon([S(*p) for p in r.pts], fill=0)
    img.paste(Image.new("RGB", img.size, FACE), (0, 0), mask)
    for r in o.rings:
        Q = [S(*p) for p in r.pts]
        d.line(Q + Q[:1], fill=(80, 80, 80), width=lw)
    if show_numbers:
        for num, ri, s in letter.anchors:
            ring = o.rings[ri]
            (x, y), dd, nrm = _outward(ring, s)
            c = S(x - nrm[0] * 0.22, y - nrm[1] * 0.22)
            d.text(c, str(num), font=font("bold", max(10, int(ppi * 0.17))), fill=(90, 90, 90), anchor="mm")
    # walls and ribs: quads painted far to near (far = larger X + y in this projection)
    quads = []
    want = None if walls is None else set(walls)
    for p in letter.wall:
        if want is not None and p.id not in want:
            continue
        ring = o.rings[p.meta["ring"]]
        col = strip_colour(_num(p.id)) if highlight in (None, p.id) else (205, 205, 205)
        s0, s1 = p.meta["s0"], p.meta["s1"]
        n = max(2, int((s1 - s0) / 0.05))
        pts = [ring.at(s0 + (s1 - s0) * i / n)[0] for i in range(n + 1)]
        for a, b in zip(pts, pts[1:]):
            nx, ny = (b[1] - a[1]), -(b[0] - a[0])          # outward normal (letter space)
            ln = math.hypot(nx, ny) or 1.0
            # seen from above-left in the mirrored view: the outside faces the viewer when the
            # outward normal points to -X (mirrored) or -y
            facing = (nx / ln) * 1.0 - (ny / ln) * 1.0      # +: outside visible
            shade = 1.0 if facing > 0 else 0.78
            c = tuple(int(min(255, v * shade + (255 - v) * (0.0 if facing > 0 else 0.25))) for v in col)
            key = (o.width - (a[0] + b[0]) / 2) + (a[1] + b[1]) / 2
            quads.append((key, [S(*a), S(*b), S(b[0], b[1], D), S(a[0], a[1], D)], c, (S(a[0], a[1], D), S(b[0], b[1], D))))
    if flaps and letter.v_plan is not None:            # the front face's flaps, folded up inside the wall
        fh = lp.FLAP_IN
        for ring, plan in zip(o.rings, letter.v_plan):
            for f in plan.flaps:
                a_, b_ = f["s0"], f["s1"]
                n = max(2, int((b_ - a_) / 0.05))
                pts = []
                for i in range(n + 1):
                    (x, y), t = ring.at(a_ + (b_ - a_) * i / n)
                    pts.append((x - t[1] * 0.03, y + t[0] * 0.03))
                for a, b in zip(pts, pts[1:]):
                    key = (o.width - (a[0] + b[0]) / 2) + (a[1] + b[1]) / 2 + 0.01
                    quads.append((key, [S(*a), S(*b), S(b[0], b[1], fh), S(a[0], a[1], fh)], (150, 180, 225),
                                  (S(a[0], a[1], fh), S(b[0], b[1], fh))))
    rib_list = [] if not ribs else [rp for rp in letter.rib_pieces if ribs is True or rp.id in ribs]
    for rp in rib_list:
        rib = rp.meta["rib"]
        x0, x1, y = rib["x0"], rib["x1"], rib["y"]
        n = max(2, int((x1 - x0) / 0.25))
        for i in range(n):
            a = (x0 + (x1 - x0) * i / n, y)
            b = (x0 + (x1 - x0) * (i + 1) / n, y)
            key = (o.width - (a[0] + b[0]) / 2) + y
            quads.append((key, [S(*a), S(*b), S(b[0], y, D * 0.98), S(a[0], y, D * 0.98)], RIB,
                          (S(a[0], y, D * 0.98), S(b[0], y, D * 0.98))))
    for key, q, c, topedge in sorted(quads, key=lambda t: -t[0]):
        d.polygon(q, fill=c)
        d.line(topedge, fill=(60, 60, 60), width=lw)
    for rp in rib_list:
        rib = rp.meta["rib"]
        c = S((rib["x0"] + rib["x1"]) / 2, rib["y"], D * 0.55)
        _label(d, c, rp.id.split("-")[-1], max(12, int(ppi * 0.2)), fill="white", bg=(120, 70, 20))
    if strip_names:
        for p in letter.wall:
            if want is not None and p.id not in want:
                continue
            ring = o.rings[p.meta["ring"]]
            (x, y), _, nrm = _outward(ring, (p.meta["s0"] + p.meta["s1"]) / 2)
            c = S(x + nrm[0] * 0.25, y + nrm[1] * 0.25, D * 0.5)
            _label(d, c, p.id.split("-")[-1], max(12, int(ppi * 0.22)), fill="white", bg=strip_colour(_num(p.id)))
    if walls and start:
        p = next(w for w in letter.wall if w.id == walls[0])
        ring = o.rings[p.meta["ring"]]
        s0 = p.meta["s0"]
        span = min(2.0, p.meta["body"] * 0.6)
        pts = [ring.at(s0 + span * i / 12)[0] for i in range(13)]
        pts = [(x - n[0] * 0.3, y - n[1] * 0.3) for (x, y), (_, _, n) in zip(pts, [_outward(ring, s0 + span * i / 12)
                                                                                 for i in range(13)])]
        Q = [S(x, y) for x, y in pts]
        d.line(Q[:-1], fill=INK, width=max(3, lw + 2))
        _arrow(d, Q[-3], Q[-1], fill=INK, width=max(3, lw + 2), head=max(10, int(ppi * 0.2)))
        (x, y), _, n = _outward(ring, s0)
        _label(d, S(x - n[0] * 0.75, y - n[1] * 0.75), "START 1", max(13, int(ppi * 0.24)), fill="white", bg=INK)
    if back is not None:
        z = D + lift_in
        mask = Image.new("L", img.size, 0)
        md = ImageDraw.Draw(mask)
        md.polygon([S(x, y, z) for x, y in o.outer.pts], fill=255)
        for r in o.rings[1:]:
            md.polygon([S(x, y, z) for x, y in r.pts], fill=0)
        layer = Image.new("RGB", img.size, (226, 214, 190))
        if back == "lifted":
            img.paste(Image.blend(img, layer, 0.75), (0, 0), mask)
        else:
            img.paste(layer, (0, 0), mask)
        for r in o.rings:
            Q = [S(x, y, z) for x, y in r.pts]
            d.line(Q + Q[:1], fill=(60, 60, 60), width=lw + 1)
        if back == "lifted":
            for f in (0.25, 0.75):
                p, _ = o.outer.at(o.outer.perimeter * f)
                _arrow(d, S(p[0], p[1], z - 0.1), S(p[0], p[1], D + 0.1), fill=INK, width=max(2, lw + 1),
                       head=max(8, int(ppi * 0.15)))
    return img


# ------------------------------------------------------------------ pages

class Page(ins.Sheet):
    """An instruction page with a footer."""

    def __init__(self, title, subtitle=None, footer=None):
        super().__init__(title, subtitle)
        if footer:
            self.d.text((ins.W / 2, ins.H - ins.M + 30), footer, font=font("sans", 16), fill=SOFT, anchor="mm")

    def paste(self, im, x=None, w=None):
        if w and im.width != w:
            im = im.resize((w, max(1, round(im.height * w / im.width))), Image.LANCZOS)
        x = ins.M if x is None else x
        self.img.paste(im, (int(x), int(self.y)))
        self.y += im.height
        return im


def _fit(im, w, h):
    s = min(w / im.width, h / im.height)
    return im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)


def _pack(pieces, ppi, width, gap=14, cap_h=58):
    """Shelf packing of (piece, image) at ppi: [(x, y, piece, image)], height."""
    out, x, y, row_h = [], 0, 0, 0
    for pc in pieces:
        im = piece_back(pc, ppi)
        if x and x + im.width > width:
            x, y, row_h = 0, y + row_h + cap_h + gap, 0
        out.append((x, y, pc, im))
        x += max(im.width, CAP_W) + gap
        row_h = max(row_h, im.height)
    return out, y + row_h + cap_h


def parts_page(letter, sheet_of, label, footer, letter_title):
    """Page 1: the pieces as drawn on their guide side, and the checklist."""
    S = Page(f"{letter_title}: the pieces",
             "Every piece as its BACK looks (the guide side: names, numbers, fold lines). Turn each cut piece over "
             "and match it to a picture. Grey hatched = glue tabs. Solid green line = valley (fold toward you), "
             "dashed = mountain, as seen on this side.", footer)
    pieces = letter.pieces
    width = ins.W - 2 * ins.M
    room = ins.H - ins.M - 40 - S.y - (len(pieces) + 1) * 30 - 120
    ppi = 40.0
    while True:
        lay, h = _pack(pieces, ppi, width)
        if h <= room or ppi < 12:
            break
        ppi *= 0.93
    y0 = S.y
    d = S.d
    for x, y, pc, im in lay:
        S.img.paste(im, (int(ins.M + x), int(y0 + y)))
        cy = y0 + y + im.height + 4
        d.text((ins.M + x, cy), pc.id, font=font("bold", 22), fill=INK)
        desc = describe(letter, pc)
        f = font("sans", 14)
        lines = ins.wrap(desc, f, max(im.width, CAP_W))
        for k, ln in enumerate(lines[:2]):
            d.text((ins.M + x, cy + 26 + 16 * k), ln, font=f, fill=SOFT)
    S.y = y0 + h + 10
    longest = max(letter.wall, key=lambda p: p.meta["body"]) if letter.wall else letter.front
    ln_in = longest.size()[0]
    S.note(f"Pictures at 1:{PAPER_SCALE(ppi)}. Print the sheets at 100 %: {longest.id} is {ln_in:.1f} in long "
           f"(with its tab), the face {letter.width:.1f} x {letter.height:.1f} in.", size=17, colour=INK)
    # checklist
    rows = [("done", "piece", "what", "sheet", "paper", "size (in)", "how many")] + checklist_rows(letter, sheet_of)
    cols = [60, 120, 170, 90, 260, 150, 120]
    x0 = ins.M
    rh = 30
    f, fb = font("sans", 18), font("bold", 18)
    for i, row in enumerate(rows):
        y = S.y + i * rh
        if y + rh > ins.H - ins.M:
            break
        if i == 0:
            d.rectangle([x0, y, x0 + sum(cols), y + rh], fill=(235, 235, 235))
        x = x0
        for j, (cw, txt) in enumerate(zip(cols, row)):
            if j == 0 and i > 0:
                d.rectangle([x + 18, y + 5, x + 38, y + 25], outline=INK, width=2)
            else:
                d.text((x + 6, y + 5), txt, font=fb if i == 0 or j == 1 else f, fill=INK)
            x += cw
        d.line([(x0, y + rh), (x0 + sum(cols), y + rh)], fill=(210, 210, 210), width=1)
    S.y += len(rows) * rh + 10
    S.note(f"{len(pieces)} pieces. Also: PVA (white) glue, a ruler, an empty ballpoint pen to score, clothespins.",
           size=17)
    return S.done()


def PAPER_SCALE(ppi):
    v = ins.IDPI / ppi
    return f"{v:.1f}" if v < 10 else f"{v:.0f}"


def map_page(letter, footer, letter_title, pattern=None, origin=(0.0, 0.0), glyph=None):
    """Page 2: where every piece goes, then the tricky spots that fit.  Returns (page, spots left over)."""
    from . import letters as lt
    S = Page(f"{letter_title}: where it goes",
             "The front face lies PATTERN SIDE DOWN, so you see its back and the letter reads mirrored. The circled "
             "numbers are the ones printed on the back of the faces and the wall strips: number on strip = same "
             "number on the face.", footer)
    side_w = 230
    wmax, hmax = ins.W - 2 * ins.M - side_w - 10, 880
    o = letter.outline
    k = min(wmax / (o.width + 1.8), hmax / (o.height + 1.8))
    img, v = draw_map(letter, k=int(k))
    img = _fit(img, wmax, hmax)
    S.img.paste(img, (ins.M, S.y))
    side = lt.oblique_view(letter, 260, "assembled", pattern=pattern, origin=origin)
    side = _fit(side, side_w, side_w)
    sx = ins.W - ins.M - side_w
    S.img.paste(side, (sx + (side_w - side.width) // 2, S.y + 10))
    S.d.text((sx + side_w // 2, S.y + 16 + side.height), "finished, seen from the front", font=font("sans", 15),
             fill=SOFT, anchor="ma")
    ty = S.y + side.height + 60
    for ln in ins.wrap("This map: the open box seen from above, front face at the bottom. Arrows: the way the "
                       "strips run, from point 1.", font("sans", 15), side_w):
        S.d.text((sx, ty), ln, font=font("sans", 15), fill=SOFT)
        ty += 20
    S.y += img.height + 6
    if letter.v_plan is not None:
        S.img.paste(glue_legend(letter, ins.W - 2 * ins.M), (ins.M, S.y))
        S.y += 36
    else:
        S.y += 10
    # strip table
    an = wall_anchors(letter)
    ends = rib_ends(letter)
    on_wall = {}
    for rid, es in ends.items():
        for wid, _, _ in es:
            names = on_wall.setdefault(wid, [])
            nm = rid.split("-")[-1]
            if nm in names:
                names[names.index(nm)] = nm + " (both ends)"
            else:
                names.append(nm)
    f, fb = font("sans", 17), font("bold", 17)
    d = S.d
    v_tabs = letter.v_plan is not None
    rows = [("strip", "points on it", "joint at its start", "tab at its end", "rib boxes")
            + (("glued by",) if v_tabs else ())]
    for p in letter.wall:
        nums = an[p.id]
        row = (p.id, ", ".join(map(str, nums)) or "-", f"J{p.meta['joint_start']}",
               f"J{p.meta['joint_end']} ({'' if v_tabs else 'goes '}behind {next_strip(letter, p).id})",
               ", ".join(on_wall.get(p.id, [])) or "-")
        if v_tabs:
            g = p.meta["glue"]
            bits = ([f"{g['teeth']} V"] if g["teeth"] else []) + ([f"{g['long']} long"] if g["long"] else []) \
                + ([f"flaps {g['flap_in']:.1f} in"] if g["flap_in"] > 0.05 else [])
            row += (", ".join(bits) or "-",)
        rows.append(row)
    cols = [110, 170, 170, 330, 300] if not v_tabs else [100, 140, 150, 220, 170, 300]
    rh = 26
    for i, row in enumerate(rows):
        y = S.y + i * rh
        x = ins.M
        if i == 0:
            d.rectangle([x, y, x + sum(cols), y + rh], fill=(235, 235, 235))
        for j, (cw, t) in enumerate(zip(cols, row)):
            if j == 0 and i > 0:
                d.rectangle([x + 2, y + 4, x + 18, y + rh - 4], fill=strip_colour(_num(t)))
                d.text((x + 24, y + 4), t, font=fb, fill=INK)
            else:
                d.text((x + 4, y + 4), t, font=fb if i == 0 else f, fill=INK)
            x += cw
    S.y += len(rows) * rh + 8
    start = letter.wall[0]
    S.note(f"START at point 1 (joint J{start.meta['joint_start']}): {start.id} runs from there in the direction of "
           "the white arrows (clockwise in this mirrored view), then the next strip, and so on. The thick black "
           "line at each joint is where the previous strip's J tab hides behind the next one. Dotted brown "
           "lines = ribs (small arrow: the side their face tabs point to)." +
           "".join(f" {b.id} is the BASE plate along the flat bottom." for b in letter.base_pieces) +
           (" Blue = the faces' flaps glue that stretch (the strip has no tab there); orange = the strip's V "
            "tabs, drawn folded onto the face." if v_tabs else ""), size=16, colour=INK)
    spots = spots_or_corners(letter, glyph)
    rest = spots
    if S.y < ins.H - ins.M - 230:
        S.y += 6
        S.d.text((ins.M, S.y), "Tricky spots", font=font("serif", 28), fill=INK)
        S.y += 40
        rest = draw_spots(S, letter, spots, ins.H - ins.M - 10, px=180)
    return S.done(), rest


def next_strip(letter, p):
    same = [w for w in letter.wall if w.meta["ring"] == p.meta["ring"]]
    i = same.index(p)
    return same[(i + 1) % len(same)]


def _closeup(letter, p, size_in=2.6, k=150, out_px=220, title=None, **kw):
    """A square crop of the map around letter-space point p."""
    img, v = draw_map(letter, k=k, **kw)
    c = v.P(p)
    h = size_in * k / 2
    box = (int(c[0] - h), int(c[1] - h), int(c[0] + h), int(c[1] + h))
    crop = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), "white")
    crop.paste(img.crop((max(0, box[0]), max(0, box[1]), min(img.width, box[2]), min(img.height, box[3]))),
               (max(0, -box[0]), max(0, -box[1])))
    crop = crop.resize((out_px, out_px), Image.LANCZOS)
    dd = ImageDraw.Draw(crop)
    dd.rectangle([0, 0, out_px - 1, out_px - 1], outline=(150, 150, 150), width=2)
    if title:
        _label(dd, (out_px / 2, 16), title, 15, kind="bold", bg=(255, 255, 230))
    return crop


def corner_spots(letter):
    """(sharpest convex crease, most concave spot) as (point, ring index, s, kind) or None."""
    best_vex, best_cave = None, None
    for ri, ring in enumerate(letter.outline.rings):
        for b in lp.plan_breaks(ring):
            if b.kind != "crease":
                continue
            p = ring.pts[b.vertex]
            if b.phi > 0 and (best_vex is None or b.phi > best_vex[0]):
                best_vex = (b.phi, p, ri, b.s)
            if b.phi < 0 and (best_cave is None or b.phi < best_cave[0]):
                best_cave = (b.phi, p, ri, b.s)
        for z0, z1, st, rad, vtx in lp.tight_zones(ring):
            if best_cave is None or best_cave[0] > -10:
                best_cave = (-10 - 1 / max(rad, 1e-3), ring.pts[vtx], ri, st)
    if best_cave is None:            # a smooth letter: the tightest inside bend of any notch
        for ri, ring in enumerate(letter.outline.rings):
            for b in lp.plan_breaks(ring):
                if b.phi < 0 and (best_cave is None or b.phi < best_cave[0]):
                    best_cave = (b.phi, ring.pts[b.vertex], ri, b.s)
    return best_vex, best_cave


def fold_picture(letter, w=STEP_W):
    p = max(letter.wall, key=lambda q: len([f for f in q.folds if f[1] in ("mountain", "valley")]))
    im = piece_back(p, 60)
    im = _fit(im, w, 400)
    out = Image.new("RGB", (w, im.height + 70), "white")
    out.paste(im, (0, 0))
    d = ImageDraw.Draw(out)
    y = im.height + 6
    d.line([(4, y + 12), (54, y + 12)], fill=GREEN, width=4)
    d.text((62, y + 2), "valley: fold toward you", font=font("sans", 17), fill=INK)
    dx.dashed(d, (250, y + 12), (300, y + 12), GREEN, 4, 9, 6)
    d.text((308, y + 2), "mountain: away", font=font("sans", 17), fill=INK)
    d.text((4, y + 32), f"{p.id}, guide side up: both long edges fold toward you", font=font("sans", 16), fill=SOFT)
    return out


def join_picture(letter, w=STEP_W):
    """Two consecutive strips, guide side up: the first one's J tab lies on the next one's start."""
    a = letter.wall[0]
    b = next_strip(letter, a)
    ppi = 40
    ia, ib = piece_back(a, ppi, bg="white"), piece_back(b, ppi, bg="white")
    # guide side up the arc length runs right to left: b sits to the LEFT of a, a's tab over b's start
    ov = int(lp.OVERLAP_IN * ppi)
    pad = int(0.1 * ppi)
    keep_a = min(ia.width, int(2.6 * ppi))                       # a's left part (its end, with the J tab)
    keep_b = min(ib.width, int(2.6 * ppi))                       # b's right part (its start)
    ca = ia.crop((0, 0, keep_a, ia.height))
    cb = ib.crop((ib.width - keep_b, 0, ib.width, ib.height))
    W = keep_b + keep_a - ov - 2 * pad
    canvas = Image.new("RGB", (W + 20, max(ca.height, cb.height) + 20), "white")
    canvas.paste(cb, (10, 10))
    xa = 10 + keep_b - ov - 2 * pad
    mask = Image.eval(ca.convert("L"), lambda v: 0 if v > 252 else 255)
    canvas.paste(ca, (xa, 10), mask)
    d = ImageDraw.Draw(canvas)
    _label(d, (10 + keep_b * 0.35, canvas.height - 12), b.id, 18, fill="white", bg=strip_colour(_num(b.id)))
    _label(d, (xa + keep_a * 0.6, canvas.height - 12), a.id, 18, fill="white", bg=strip_colour(_num(a.id)))
    out = _fit(canvas, w, 330)
    o2 = Image.new("RGB", (w, out.height + 30), "white")
    o2.paste(out, (0, 0))
    ImageDraw.Draw(o2).text((4, out.height + 4), f"tab J{a.meta['joint_end']} of {a.id} on the J{a.meta['joint_end']} "
                            f"end of {b.id} (guide sides up)", font=font("sans", 16), fill=SOFT)
    return o2


def steps_pages(letter, footer, letter_title, pattern=None, origin=(0.0, 0.0)):
    """Pages 3 (and 4): the build, one picture per step."""
    from . import letters as lt
    wall = letter.wall
    first = wall[0]
    ring_walls = {}
    for p in wall:
        ring_walls.setdefault(p.meta["ring"], []).append(p)
    pages = []
    S = Page(f"{letter_title}: build it, step by step",
             "Pattern side = OUTSIDE on every piece, guide side (names, numbers) = INSIDE. Use PVA (white) glue, "
             "a thin line, press and hold or clip for a minute.", footer)
    v_tabs = letter.v_plan is not None
    flaps = v_tabs and any(p.flaps for p in letter.v_plan)
    if v_tabs:
        S.step("**Score and fold.** Guide side up, run an empty ballpoint pen along a ruler on every green line. "
               "Wall strips: fold both long edges toward you, every V tab and long tab with them (solid = valley, "
               "toward you; dashed = mountain, away), and every short crease across the strip, then flatten "
               "again. Do not cut extra tabs: the V cuts are already sized for each curve. Ribs: fold all four tab "
               "edges toward you." + (" Faces: fold every flap along the straight edges toward you (the "
                                      "guide side) and flatten again." if flaps else ""),
               diagram=fold_picture(letter), diagram_w=STEP_W)
    else:
        S.step("**Score and fold.** Guide side up, run an empty ballpoint pen along a ruler on every green line. "
               "Wall strips: fold both long tab edges toward you (solid = valley, toward you; dashed = mountain, "
               "away). Fold every short crease across the strip too, then flatten again. Ribs: fold all four tab "
               "edges toward you. Faces have no folds.", diagram=fold_picture(letter), diagram_w=STEP_W)
    order = []
    for ri, ws in ring_walls.items():
        chain = " + ".join(p.id.split("-")[-1] for p in ws)
        last = ws[-1]
        order.append(f"{chain} (leave J{last.meta['joint_end']} open)")
    bases = letter.base_pieces
    base_text = ""
    for b in bases:
        same = [w for w in wall if w.meta["ring"] == b.meta["ring"]]
        prev = same[same.index(b) - 1]
        base_text += (f" {b.id.split('-')[-1]} is a BASE plate, flat bottom the letter stands on: it joins like "
                      f"a strip, but the joints at its ends sit on the bottom corners, so its J tab "
                      f"(J{b.meta['joint_end']}) and the J tab of {prev.id.split('-')[-1]} fold up on their "
                      "printed lines before you glue them.")
    S.step("**Join the strips into one band.** In order: " + "; ".join(order) + ". Guide sides up, each strip's J "
           "tab lies ON the next strip's guide side, over the label with the same J number (from outside it is "
           "hidden behind). Glue on the tab's pattern side; strip ends meet edge to edge so the pattern runs on. "
           "All \"FRONT side\" edges on the same side." + base_text,
           diagram=join_picture(letter), diagram_w=STEP_W)
    tv = tray_view(letter, 50, walls=[first.id], strip_names=True, start=True, flaps=flaps)
    if flaps:
        S.step(f"**Wall onto the front face.** Front face pattern side DOWN, its flaps folded UP: they stand along "
               f"the straight edges (blue on the map). Stand the band on the face, its FRONT edge down, guide side "
               f"facing in, OUTSIDE the flaps. Start at point 1 with the start of {first.id}. On a straight edge, "
               "glue the flap to the inside of the wall (the strip has no tab there); on a curve, fold the V tabs "
               "in onto the face one by one. Match each number on the strip with the same number on the face and "
               "work a few inches at a time. Close the last joint at the end.",
               diagram=_fit(tv, STEP_W, 400), diagram_w=None)
    else:
        S.step(f"**Wall onto the front face.** Front face pattern side DOWN. Stand the band on it, its FRONT edge "
               f"down, guide side facing in. Start at point 1 with the start of {first.id}; tabs go INSIDE the "
               "outline onto the face. Match each number on the strip with the same number on the face and work a "
               "few inches at a time around the letter. Close the last joint at the end.",
               diagram=_fit(tv, STEP_W, 400), diagram_w=None)
    pages.append(S.done())
    S = Page(f"{letter_title}: build it, step by step (2)", None, footer)
    S.n = 3
    vex, cave = corner_spots(letter)
    shots = []
    if v_tabs:
        from . import tabviews
        cvex, ccave = tabviews.curve_spots(letter)
        pics = [tabviews.closeup_pair(letter, sp, ppi=70, title=t, width=225, height=300)
                for sp, t in ((cvex, "outside curve"), (ccave, "inside curve")) if sp]
        if pics:
            row = Image.new("RGB", (STEP_W, max(p.height for p in pics)), "white")
            for i, pc in enumerate(pics):
                row.paste(pc, (i * 240, 0))
            S.step("**Bending the V tabs.** Each picture: the strip flat (top), then seen from above with the tabs "
                   "folded onto the face. Outside curve: fold the tabs in one at a time; their V cuts close up to "
                   "about 1 mm and the tabs must not overlap (if two touch, trim a sliver). Inside curve: the tabs "
                   "fan open; press each flat, the gaps between them are meant to be there. Let the strip follow the "
                   "printed outline exactly: crease it only on its printed fold lines. Where a curve is too tight "
                   "for a tab the strip has a fold line: fold there and run a bead of glue along the join.",
                   diagram=row, diagram_w=STEP_W)
            vex = cave = None
    if vex:
        shots.append(_closeup(letter, vex[1], title="sharp corner", ribs=False, out_px=225))
    if cave:
        shots.append(_closeup(letter, cave[1], title="inside curve", ribs=False, out_px=225))
    if shots:
        row = Image.new("RGB", (STEP_W, 245), "white")
        for i, sh in enumerate(shots):
            row.paste(sh, (i * 240, 0))
        S.step("**Corners and curves.** Sharp corner: crease the wall on its printed line first, then glue; the "
               "notched tabs close up. Inside curve: the tabs fan apart, press each one down; where a curve is too "
               "tight for a tab, the strip has a fold line: fold there and run a bead of glue along the join.",
               diagram=row, diagram_w=STEP_W)
    ends = rib_ends(letter)
    lines = []
    for rp in letter.rib_pieces:
        rib = rp.meta["rib"]
        ws = sorted({w for w, _, _ in ends[rp.id] if w})
        lines.append(f"{rp.id.split('-')[-1]} ({rib['y']:.1f} in up, ends on {' and '.join(w.split('-')[-1] for w in ws)})")
    if letter.rib_pieces:
        S.step("**Ribs.** Each rib's place is a dotted box with its name on the wall: " + "; ".join(lines) +
               ". Glue the end tabs to the wall in those boxes and the lower long tabs to the front face; the upper "
               "ones take glue when the back goes on. Tabs point the way the map's small arrows show.",
               diagram=_fit(tray_view(letter, 50, ribs=True, show_numbers=False), STEP_W, 330), diagram_w=None)
    back_text = ("**Back face last.** Hold it pattern side UP: from above it has the same outline as the open box. Its "
                 "underside numbers sit over the same numbers on the front face. Glue the top tabs of the wall and the "
                 "ribs, lay the back on, press round the edge, then flat under books for an hour.")
    if flaps:
        back_text = ("**Back face last.** Fold its flaps DOWN (toward the guide side) and hold it pattern side UP: "
                     "from above it has the same outline as the open box, and the flaps slide INSIDE the wall like a "
                     "lid, which lines it up. Its underside numbers sit over the same numbers on the front face. Glue "
                     "the outside of the flaps, the top V tabs of the wall and the ribs' tabs, lower the back in, "
                     "press each flap against the wall from outside and the tabs from above, then flat under books "
                     "for an hour.")
    S.step(back_text,
           diagram=_fit(tray_view(letter, 50, ribs=True, back="lifted", lift=1.6, show_numbers=False), STEP_W, 320),
           diagram_w=None)
    if S.y > ins.H - ins.M - 280:
        pages.append(S.done())
        S = Page(f"{letter_title}: build it, step by step (3)", None, footer)
        S.n = 6
    if letter.foot is not None:
        f = letter.foot
        S.step(f"**Foot.** The letter's centre of weight is near or past the end of its base, so it stands on a foot: "
               f"fold {f.id} in half on its line (guide side out), glue the halves flat and let it dry under a "
               f"book. Glue it under the BASE plate, the base on the printed box ({f.meta['width']:.1f} in wide, "
               "pattern side of the base down on it), edges flush with the front and back faces.")
    fin = lt.oblique_view(letter, 300, "assembled", pattern=pattern, origin=origin)
    if bases:
        stand = ("It stands on its flat BASE plate" + (" and foot" if letter.foot is not None else "") +
                 ": set it on a flat desk or shelf")
    else:
        stand = "It stands on its bottom edge, leaning slightly back on its depth"
    S.step("**Finish.** Brush PVA thinned 1:1 with water over the outside (test a scrap: some inks run), let it dry "
           f"24 hours on its back. {stand}, or hang it "
           "with a ribbon glued inside before the back goes on.", diagram=_fit(fin, 240, 240), diagram_w=None)
    pages.append(S.done())
    return pages


def tricky_spots(letter, glyph=None):
    """[(title, text, letter-space point)] from the checks, for this part."""
    out = []
    ox, oy = letter.outline.origin
    if glyph is not None and glyph.thin is not None:
        for ch in glyph.thin.changes:
            p = (ch.x - ox, ch.y - oy)
            if not (-0.3 <= p[0] <= letter.width + 0.3 and -0.3 <= p[1] <= letter.height + 0.3):
                continue
            _, _, num, wid = nearest_place(letter, p)
            near = f" near point {num}" + (f" ({wid.split('-')[-1]})" if wid else "")
            mm = ch.width_in * 25.4
            if ch.kind == "narrow gap":
                out.append((f"Narrow notch, {mm:.1f} mm across{near}",
                            "The cutter leaves this corner nearly closed: free it with a craft knife, do not tear. "
                            "The wall turns sharply here: crease the strip on its printed fold, glue the tabs one at "
                            "a time and hold each for 30 seconds.", p))
            elif ch.kind == "thickened":
                out.append((f"Thickened stroke (was {mm:.1f} mm){near}",
                            "The font was too thin here for paper; the outline was widened a little. Nothing to do, "
                            "just know the shape differs from the font.", p))
            elif ch.kind == "trimmed":
                out.append((f"Thin part trimmed off (was {mm:.1f} mm){near}",
                            "A hairline the paper cannot hold was cut away. Draw it on afterwards if you miss it.", p))
            else:
                out.append((f"Very thin part ({mm:.1f} mm){near}",
                            "Below the limit: handle this part gently and glue it flat.", p))
    for ring_name, x, y, rad in letter.tight_spots():
        _, _, num, wid = nearest_place(letter, (x, y))
        out.append((f"Tight inside curve (radius {rad:.2f} in) near point {num}" + (f" ({wid.split('-')[-1]})" if wid else ""),
                    "No glue tab here (it could not lie flat). The strip has a fold line at this spot: fold it, then "
                    "run a thin bead of glue along the inside of the join and hold it.", (x, y)))
    for n in letter.notes():
        out.append(("Few glue tabs", n[0].upper() + n[1:] + ".", None))
    return out


def spots_or_corners(letter, glyph=None):
    spots = tricky_spots(letter, glyph)
    if spots:
        return spots
    vex, cave = corner_spots(letter)
    out = []
    if vex:
        out.append(("The sharpest corner", "Crease the wall on its printed line before gluing; the notched tabs "
                    "close up. Hold it square for a minute.", vex[1]))
    if cave:
        out.append(("The tightest inside bend", "The tabs fan apart here: press each one flat.", cave[1]))
    return out


def draw_spots(S, letter, spots, bottom, px=200):
    """Tricky spots with close-ups on page S from S.y down to `bottom`; returns the ones that did not fit."""
    rest = list(spots)
    while rest:
        title, text, p = rest[0]
        tx = ins.M + (px + 20 if p is not None else 0)
        lines = ins.wrap(text, font("sans", 19), ins.W - ins.M - tx)
        need = max(px if p is not None else 0, 32 + 25 * len(lines))
        if S.y + need > bottom:
            break
        rest.pop(0)
        y0 = S.y
        if p is not None:
            im = _closeup(letter, p, size_in=2.6, out_px=px, ribs=False)
            c = px / 2
            ImageDraw.Draw(im).ellipse([c - px * 0.11, c - px * 0.11, c + px * 0.11, c + px * 0.11],
                                       outline=(220, 0, 0), width=3)
            S.img.paste(im, (ins.M, y0))
        S.d.text((tx, y0), title, font=font("bold", 22), fill=INK)
        yy = y0 + 32
        for ln in lines:
            S.d.text((tx, yy), ln, font=font("sans", 19), fill=INK)
            yy += 25
        S.y = y0 + need + 14
    return rest


def tricky_page(letter, spots, footer, letter_title):
    S = Page(f"{letter_title}: tricky spots (more)", "Places the checks flagged, each shown on the map (pattern side "
             "down, mirrored, as on the map page).", footer)
    draw_spots(S, letter, spots, ins.H - ins.M - 10, px=240)
    return S.done()


def letter_pages(letter, sheet_of=None, glyph=None, pattern=None, origin=(0.0, 0.0), title=None):
    """The pages for one Letter (a glyph part): parts, map (+ tricky spots), steps (2 pages), and a page
    for the tricky spots that did not fit on the map page."""
    title = title or f"Letter {letter.tag}"
    sheet_of = sheet_of or {}
    pages = []
    foot = f"{title}: assembly"
    pages.append(parts_page(letter, sheet_of, letter.tag, foot, title))
    mp, rest = map_page(letter, foot, title, pattern=pattern, origin=origin, glyph=glyph)
    pages.append(mp)
    pages += steps_pages(letter, foot, title, pattern=pattern, origin=origin)
    if rest:
        pages.append(tricky_page(letter, rest, foot, title))
    n = len(pages)
    for i, pg in enumerate(pages, 1):
        ImageDraw.Draw(pg).text((ins.W - ins.M, ins.H - ins.M + 30), f"page {i} of {n}", font=font("sans", 16),
                                fill=SOFT, anchor="rm")
    return pages


def sheet_index(glyph, sheets):
    """{piece id: (sheet number, paper)} from letters.layout_glyph's result."""
    out = {}
    for i, (sh, kind) in enumerate(sheets, 1):
        paper = {"faces": "80 lb cardstock", "structure": "100 lb cover", "mixed": "65 lb+"}[kind]
        for pl in sh.placed:
            out[pl.piece.id] = (i, paper)
    return out


def glyph_pages(glyph, sheets=None, pattern=None):
    """Assembly pages for every part of a glyph (an i: the stem, then the dot)."""
    from . import letters as lt
    sheets = sheets if sheets is not None else lt.layout_glyph(glyph.parts)
    idx = sheet_index(glyph, sheets)
    out = []
    for k, L in enumerate(glyph.parts):
        title = f"Letter {glyph.ch}" + (f" (part {k + 1} of {len(glyph.parts)})" if len(glyph.parts) > 1 else "")
        ox, oy = L.outline.origin
        out += letter_pages(L, idx, glyph=glyph, pattern=pattern, origin=(glyph.pen_x + ox, oy), title=title)
    return out
