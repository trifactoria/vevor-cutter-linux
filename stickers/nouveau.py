"""Art Nouveau / botanical pantry labels (six styles, label sheets) and cardstock hang
tags (five styles).  Same geometry rules as artlabels.py (nothing finer than 1.5 mm, printed
detail 1 mm inside the cut, paper colour 0.6 mm past it), same Label machinery; this module
only adds the drawing: curves, leaves, plants, and the styles.

Project 1, "Pantry labels: Nouveau": LABEL_STYLES, ten names on a label sheet per page.
Project 2, "Pantry hang tags (cardstock)": TAG_STYLES, ten 2.85 x 1.8 in tags per page, cut
through cardstock, printed on the front only.  Names are set in Fondamento (OFL, bundled).
"""
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import artlabels as A
from . import jarlabels as JL
from .artlabels import (DEFAULT_ITEMS, DETAIL_CLEAR_MM, FRAME_MM, MMK, PX, Style, dilate, ellipse_pts, rrect_pts)
from .layout import DPI

# palette
PLUM, TEAL, TERRA = (59, 31, 63), (47, 127, 121), (200, 100, 60)
MUSTARD, SAGE, CREAM, INK = (217, 164, 65), (143, 174, 139), (246, 239, 225), (42, 34, 48)
DARKSAGE = (96, 132, 98)

FONT_FILE = Path(__file__).parent / "fonts" / "Fondamento-Regular.ttf"

# the two colours each ingredient leans on, so a sheet has colour in it
ACCENTS = {"Lentils": (TERRA, MUSTARD), "Chickpeas": (MUSTARD, TERRA), "Black Beans": (TEAL, SAGE),
           "White Rice": (SAGE, TEAL), "Basmati Rice": (TEAL, MUSTARD), "Quinoa": (TERRA, SAGE),
           "Oats": (MUSTARD, TEAL), "Flour": (SAGE, TERRA), "Sugar": (TERRA, TEAL), "Pasta": (MUSTARD, SAGE)}
_FALLBACK = [(TERRA, MUSTARD), (TEAL, SAGE), (MUSTARD, TERRA), (SAGE, TEAL)]


def accents(name):
    return ACCENTS.get(name) or _FALLBACK[sum(map(ord, name)) % len(_FALLBACK)]


# --- curves ------------------------------------------------------------------------

def catmull(pts, closed=False, n=10):
    P = list(pts)
    ext = ([P[-1]] + P + [P[0], P[1]]) if closed else ([P[0]] + P + [P[-1]])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1:i + 3]
        for j in range(n):
            t = j / n
            out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                                    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in (0, 1)))
    if not closed:
        out.append(P[-1])
    return out


def stroke(center, w0, w1=None):
    """Polygon of a centre line with a width that tapers from w0 to w1 (inches)."""
    w1 = w0 if w1 is None else w1
    n = len(center)
    left, right = [], []
    for i, (x, y) in enumerate(center):
        a, b = center[max(i - 1, 0)], center[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        w = (w0 + (w1 - w0) * i / max(n - 1, 1)) / 2
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    return left + right[::-1]


def spiral(cx, cy, r0, r1, turns, a0, n=40):
    return [(cx + (r0 + (r1 - r0) * i / n) * math.cos(math.radians(a0 + 360 * turns * i / n)),
             cy + (r0 + (r1 - r0) * i / n) * math.sin(math.radians(a0 + 360 * turns * i / n))) for i in range(n + 1)]


def leaf_pts(x, y, length, width, deg, fat=0.4, bend=0.0, n=22):
    """A leaf with its base at x, y pointing deg degrees (screen, y down)."""
    p = math.log(.5) / math.log(fat)
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    up, dn = [], []
    for i in range(n + 1):
        t = i / n
        hw = width / 2 * math.sin(math.pi * t ** p) ** 0.9
        yb = bend * length * t * t
        up.append((t * length, yb - hw))
        dn.append((t * length, yb + hw))
    return [(x + u * c - v * s, y + u * s + v * c) for u, v in up + dn[::-1]]


def mirror(pts):
    return [(-x, y) for x, y in pts]


def blob_pts(cx, cy, r, rnd, n=90, amp=0.18):
    ph = [rnd.uniform(0, 6.28) for _ in range(4)]
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        rr = r * (1 + amp * (math.sin(2 * t + ph[0]) * .5 + math.sin(3 * t + ph[1]) * .35 + math.sin(5 * t + ph[2]) * .15))
        out.append((cx + rr * math.cos(t), cy + rr * math.sin(t) * .92))
    return out


def scale_pts(pts, k, ox=0.0, oy=0.0):
    return [(ox + (x - ox) * k, oy + (y - oy) * k) for x, y in pts]


# --- helpers on the label under construction ------------------------------------

def polys_mask(L, polys):
    return L.region(lambda d, p: [d.polygon([p(*q) for q in pts], fill=255) for pts in polys])


def paint(L, m, color, grow_mm=1.4):
    """Paper colour over mask m, running past the cut line so the bleed is coloured too."""
    L.fill_bg(m | (dilate(m, grow_mm * MMK) & ~L.mask), color)


def band_in(L, region, a_mm, b_mm, color, but=None):
    """A line a..b mm inside a region (a bool mask), not a cut path."""
    d = A._dt(region)
    m = (d > a_mm * MMK) & (d <= b_mm * MMK)
    if but is not None:
        m &= ~but
    L.fill_ink(m, color)


def curve(L, pts, color, mm=0.5, closed=False):
    pts = catmull(pts, closed)
    L.line(pts + ([pts[0]] if closed else []), color, mm)


def erase_ink(L, m):
    a = np.array(L.ink)
    a[m, 3] = 0
    L.ink = Image.fromarray(a, "RGBA")
    L.d = ImageDraw.Draw(L.ink)


def ink_polys(L, items):
    for pts, color in items:
        L.poly(pts, color)


def write_in_on(L, x, y, w, color=(110, 100, 112)):
    L.write_in(x, y, w, rows=(("Best by",),), color=color)


def finish_ink(L, mm=DETAIL_CLEAR_MM + 0.15):
    """Print nothing closer than mm to a cut path (before the text is set)."""
    L.clip_ink(mm)


# =============================== PROJECT 1: LABELS ================================

# 1. Nouveau panel -------------------------------------------------------------

def _panel_body(hw=0.70, cy=-0.22, bot=0.76):
    arch = [(hw * math.cos(math.radians(180 + 180 * i / 40)), cy + hw * math.sin(math.radians(180 + 180 * i / 40)))
            for i in range(41)]
    side = [(hw + .02 * (math.cos(2 * math.pi * i / 16) - (1 if i == 16 else 0)), cy + (bot - cy) * i / 16)
            for i in range(1, 17)]
    return arch + side + [(-x, y) for x, y in side[::-1]]


def _curls():
    """The curled top ornament (a finial and a tendril) and the foot curls: polygons, right side."""
    top = catmull([(0.30, -0.82), (0.40, -0.97), (0.54, -1.0)], n=6) + spiral(0.54, -0.86, 0.14, 0.075, 0.85, 270, 36)
    foot = catmull([(0.60, 0.60), (0.76, 0.80), (0.92, 0.78)], n=6) + spiral(0.92, 0.64, 0.14, 0.075, -0.85, 90, 36)
    return stroke(top, .075, .062), stroke(foot, .08, .062)


def _finial():
    return leaf_pts(0, -.86, .27, .14, -90, fat=.5)


def _panel_shape(sh, name, kind, rnd):
    sh.poly(_panel_body())
    t, f = _curls()
    for pts in (t, f):
        sh.poly(pts)
        sh.poly(mirror(pts))
    sh.poly(_finial())


def _panel_paint(L):
    body = L.poly_mask(_panel_body())
    a, b = accents(L.name)
    t, f = _curls()
    L.fill_bg(np.ones_like(L.mask), PLUM)
    L.fill_bg(body, CREAM)
    L.fill_bg(polys_mask(L, [_finial()]) & ~body, PLUM)
    band_in(L, body, 1.3, 1.9, PLUM)
    band_in(L, body, 3.0, 3.3, MUSTARD)
    # whiplash lines up both sides, ending in curls, with leaves
    for s, col in ((1, a), (-1, b)):
        w = [(s * .50, .52), (s * .56, .22), (s * .50, -.10), (s * .36, -.34), (s * .20, -.46)]
        c = catmull(w)
        c += spiral(s * .17, -.52, .07, .02, 1.0, 90 if s < 0 else 90)[::-1][::-1] if False else []
        L.line(c, col, 0.7)
        for i, (px, py) in enumerate(((s * .56, .26), (s * .52, -.02), (s * .40, -.28))):
            L.poly(leaf_pts(px, py, .15, .075, (-110 if s > 0 else -70) + i * 12 * s, bend=.1), DARKSAGE if i % 2 else col)
        L.dot(s * .2, -.46, .035, MUSTARD)
    # the little lotus at the top of the arch
    for deg in (-90, -50, -130):
        L.poly(leaf_pts(0, -.5, .2, .09, deg), MUSTARD)
    L.dot(0, -.52, .03, TERRA)
    finish_ink(L)
    L.name_text(L.rect_mask(0, .12, .86, .56), color=PLUM, max_em_in=.38, strict=True)
    write_in_on(L, 0, .56, .78)


# 2. Botanical corners ------------------------------------------------------------

def _rect_chamfer(hw, hh, c, corners):
    pts = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, y = sx * hw, sy * hh
        if (sx, sy) in corners:
            pts += [(x, y - sy * c), (x - sx * c, y)] if sx * sy > 0 else [(x - sx * c, y), (x, y - sy * c)]
        else:
            pts += [(x, y)]
    return pts


SPRIG = ((-52, .40, .15), (-26, .49, .17), (0, .54, .18), (26, .49, .17), (52, .40, .15))
CW, CH = .80, .56


def _sprig(corner, hw, hh):
    sx, sy = corner
    ox, oy = sx * (hw - .12), sy * (hh - .12)
    base = math.degrees(math.atan2(sy, sx))
    out = []
    for k, (da, ln, wd) in enumerate(SPRIG):
        out.append((leaf_pts(ox, oy, ln, wd, base + da, bend=.06 * (1 if da > 0 else -1)), k))
    return out


def _corners_shape(sh, name, kind, rnd):
    hw, hh = CW, CH
    sh.poly(_rect_chamfer(hw, hh, .26, {(-1, -1), (1, 1)}))
    for c in ((-1, -1), (1, 1)):
        for pts, _ in _sprig(c, hw, hh):
            sh.poly(pts)


def _corners_paint(L):
    hw, hh = CW, CH
    a, b = accents(L.name)
    plate = L.poly_mask(_rect_chamfer(hw, hh, .26, {(-1, -1), (1, 1)}))
    leaves, cols = [], []
    for c in ((-1, -1), (1, 1)):
        for pts, k in _sprig(c, hw, hh):
            leaves.append(pts)
            cols.append((a, DARKSAGE, SAGE, DARKSAGE, a)[k] if c[0] < 0 else (b, DARKSAGE, SAGE, DARKSAGE, b)[k])
    lm = polys_mask(L, leaves)
    paint(L, L.mask & ~plate, CREAM)
    band_in(L, plate, 1.3, 1.9, PLUM, but=lm)
    band_in(L, plate, 3.0, 3.3, MUSTARD, but=lm)
    for pts, col in zip(leaves, cols):
        paint(L, polys_mask(L, [pts]), col, 1.4)
    # veins: a cream midrib in every leaf
    for c in ((-1, -1), (1, 1)):
        sx, sy = c
        ox, oy = sx * (hw - .12), sy * (hh - .12)
        base = math.degrees(math.atan2(sy, sx))
        for da, ln, _w in SPRIG:
            ex, ey = ox + ln * .8 * math.cos(math.radians(base + da)), oy + ln * .8 * math.sin(math.radians(base + da))
            L.line([(ox + .07 * math.cos(math.radians(base + da)), oy + .07 * math.sin(math.radians(base + da))), (ex, ey)],
                   CREAM, 0.35)
    # the two plain corners: a pair of curls and dots
    for c, col in (((1, -1), b), ((-1, 1), a)):
        sx, sy = c
        cx, cy = sx * (hw - .27), sy * (hh - .27)
        sp = spiral(cx, cy, .11, .02, 1.3, 0 if sx > 0 else 180)
        L.line(sp, col, .7)
        L.dot(cx + sx * .14, cy + sy * .14, .03, MUSTARD)
    finish_ink(L)
    L.name_text(L.rect_mask(0, -.04, 1.15, .6), max_em_in=.44, strict=True)
    write_in_on(L, 0, .38, .9)


# 3. Vine border -------------------------------------------------------------------

def _vine_outline(rnd_phase=0.0, n=120):
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        w = 1 + .035 * math.sin(3 * t + rnd_phase) + .02 * math.sin(5 * t + 1.7 * rnd_phase)
        out.append((.92 * w * math.cos(t), .66 * w * math.sin(t)))
    return out


def _vine_leaves(rnd_phase):
    out = []
    n = 9
    for i in range(n):
        t = 2 * math.pi * (i + .5) / n + .2
        x, y = .90 * math.cos(t), .64 * math.sin(t)
        tang = math.degrees(math.atan2(.64 * math.cos(t), -.92 * math.sin(t)))
        out.append(leaf_pts(x - .03 * math.cos(t), y - .03 * math.sin(t), .24, .12, tang + (38 if i % 2 else -38) + (0 if i % 2 else 180) * 0
                            + (0), bend=.05))
    return out


def _vine_shape(sh, name, kind, rnd):
    ph = rnd.uniform(0, 6)
    sh.poly(_vine_outline(ph))
    for lp in _vine_leaves(ph):
        sh.poly(lp)


def _vine_paint(L):
    rnd = random.Random(L.name)
    ph = random.Random(f"vine/{L.name}").uniform(0, 6)
    a, b = accents(L.name)
    base = L.poly_mask(_vine_outline(ph))
    leaves = polys_mask(L, _vine_leaves(ph))
    paint(L, L.mask & ~base, SAGE)
    paint(L, leaves, SAGE)
    L.fill_bg(base, CREAM)
    band_in(L, base, 1.3, 1.9, PLUM)
    # the vine: a wave around inside the frame, leaves alternating, berries in pairs
    n = 160
    vine = []
    for i in range(n + 1):
        t = 2 * math.pi * i / n
        w = 1 + .02 * math.sin(3 * t + ph)
        o = .035 * math.sin(10 * t)
        vine.append(((.76 + o) * w * math.cos(t), (.52 + o * .7) * w * math.sin(t)))
    L.line(vine, TEAL, .6)
    for i in range(14):
        t = 2 * math.pi * (i + .3) / 14
        k = int(round(t / (2 * math.pi) * n))
        x, y = vine[k]
        tang = math.degrees(math.atan2(vine[k + 1][1] - vine[k - 1][1], vine[k + 1][0] - vine[k - 1][0]))
        side = 1 if i % 2 else -1
        L.poly(leaf_pts(x, y, .17, .085, tang + side * 55, bend=.08 * side), (a, DARKSAGE, b)[i % 3])
        if i % 4 == 0:
            L.dot(x + .05 * math.cos(math.radians(tang - side * 90)), y + .05 * math.sin(math.radians(tang - side * 90)), .028, TERRA)
    finish_ink(L)
    L.name_text(L.ellipse_mask(0, -.06, .56, .26), max_em_in=.44, strict=True)
    write_in_on(L, 0, .26, .72)


# 4. Iris panel --------------------------------------------------------------------

def _iris_outline():
    pts = []
    left = ellipse_pts(-.62, -.05, .56, .8)
    right = rrect_pts(-.6, -.62, 1.17, .62, .32)
    return left, right


def _iris_shape(sh, name, kind, rnd):
    l, r = _iris_outline()
    sh.poly(l)
    sh.poly(r)


def _iris_flower(L, a, b):
    fx, fy = -.62, -.16
    # sword leaves and stem
    for deg, ln, dx in ((-112, .95, -.08), (-70, .85, .08)):
        L.poly(leaf_pts(-.62 + dx, .68, ln, .13, deg, fat=.45, bend=.05 * (1 if deg < -90 else -1)), SAGE)
    L.poly(stroke(catmull([(-.62, .7), (-.60, .35), (-.62, .0)]), .05, .04), SAGE)
    # falls (drooping), standards (upright)
    for deg in (140, 40, 90):
        L.poly(leaf_pts(fx, fy, .4, .25 if deg == 90 else .22, deg, fat=.55, bend=.04), a if deg != 90 else TERRA)
        L.line([(fx, fy + .02), (fx + .26 * math.cos(math.radians(deg)), fy + .26 * math.sin(math.radians(deg)))], CREAM, .3)
    for deg in (-90, -140, -40):
        L.poly(leaf_pts(fx, fy, .46 if deg == -90 else .4, .2, deg, fat=.5), b)
    L.dot(fx, fy, .045, CREAM)
    L.dot(fx, fy, .02, PLUM)


def _iris_paint(L):
    a, b = accents(L.name)
    # the plum ground on the left, with a curved edge to the cream
    edge = [(-.02 + .07 * math.sin(2.2 * y), y) for y in np.linspace(-1.0, 1.0, 40)]
    left = L.poly_mask(edge + [(-2, 1.0), (-2, -1.0)])
    paint(L, L.mask & left, PLUM)
    fill_cut = L.mask & ~left
    L.fill_ink(L.region(lambda d, p: d.line([p(*q) for q in edge], fill=255, width=int(.7 * MMK))) & L.mask, MUSTARD)
    cream_part = L.mask & ~left
    band_in(L, L.mask, 1.3, 1.9, CREAM if False else PLUM, but=left)
    band_in(L, L.mask, 1.3, 1.9, MUSTARD, but=~left)
    _iris_flower(L, a, b)
    # tiny buds on the cream side
    for x, y in ((1.0, -.42), (1.05, .42)):
        L.poly(leaf_pts(x, y, .15, .07, -140 if y < 0 else 140), SAGE)
        L.dot(x, y, .025, a)
    finish_ink(L)
    L.name_text(L.rect_mask(.55, -.06, 1.0, .62), max_em_in=.4, strict=True)
    write_in_on(L, .55, .40, .76)


# 5. Abstract colour blobs --------------------------------------------------------------

def _blobs(rnd):
    centres = [(-.58, -.10, .52), (.52, -.16, .56), (-.02, .30, .5), (-.88, .30, .34), (.88, .26, .36), (-.12, -.45, .4)]
    return [blob_pts((x + rnd.uniform(-.03, .03)) * .92, (y + rnd.uniform(-.03, .03)) * .95, r * .92, rnd) for x, y, r in centres]


def _blobs_shape(sh, name, kind, rnd):
    for pts in _blobs(rnd):
        sh.poly(pts)


def _blobs_paint(L):
    rnd = random.Random(f"blobs/{L.name}")
    blobs = _blobs(random.Random(f"blobs/{L.name}"))      # same draw as the shape
    # build_label seeds the shape the same way: random.Random(f"{style}/{name}")
    cols = [TEAL, TERRA, MUSTARD, SAGE, PLUM, TEAL]
    rot = rnd.randrange(6)
    cols = cols[rot:] + cols[:rot]
    rings = [MUSTARD, CREAM, PLUM, PLUM, CREAM, MUSTARD]
    rings = rings[rot:] + rings[:rot]
    masks = [polys_mask(L, [b]) for b in blobs]
    for i, (m, c) in enumerate(zip(masks, cols)):
        paint(L, m, c, 1.6)
    for i, b in enumerate(blobs):
        later = np.zeros_like(masks[0])
        for m in masks[i + 1:]:
            later |= m
        cx = sum(x for x, _ in b) / len(b)
        cy = sum(y for _, y in b) / len(b)
        for k, col in ((.72, rings[i]), (.46, rings[i])):
            ring = L.region(lambda d, p, b=b, k=k: d.line([p(*q) for q in scale_pts(b, k, cx, cy) + [scale_pts(b, k, cx, cy)[0]]],
                                                              fill=255, width=int(.45 * MMK)))
            L.fill_ink(ring & ~later, col)
        L.fill_ink(L.ellipse_mask(cx, cy, .035, .035) & ~later, rings[i])
    # the name plate: a soft cream patch on top of the colour
    plate = blob_pts(0, .04, .78, random.Random(L.name + "plate"), amp=.05)
    plate = [(x, y * .66) for x, y in plate]
    pm = polys_mask(L, [plate])
    erase_ink(L, pm)
    L.fill_bg(pm, CREAM)
    L.fill_ink(L.region(lambda d, p: d.line([p(*q) for q in scale_pts(plate, .93) + [scale_pts(plate, .93)[0]]], fill=255,
                                            width=int(.4 * MMK))), PLUM)
    finish_ink(L)
    L.name_text(L.ellipse_mask(0, -.04, .66, .24), max_em_in=.4, min_em_in=.17, strict=True)
    write_in_on(L, 0, .31, .66)


# 6. Plant badge -----------------------------------------------------------------------

DISC = (0.0, 0.2, 0.74)


def _ears(n, x0, y0, y1, length, width, sway, spread=34, plump=1.0):
    """Pairs of grains up a stem; returns (stem polygon, [grain polygons])."""
    stem = catmull([(x0, y0), (x0 + sway * .3, (y0 + y1) / 2), (x0 + sway, y1)])
    grains = []
    for i in range(n):
        t = i / max(n - 1, 1)
        k = int(round(t * (len(stem) - 1)))
        sx, sy = stem[min(k, len(stem) - 1)]
        for s in (-1, 1):
            grains.append(leaf_pts(sx, sy, length * (1 - .25 * t), width * plump, -90 + s * spread * (1 - .3 * t), fat=.55))
    grains.append(leaf_pts(stem[-1][0], stem[-1][1], length * .9, width, -90, fat=.55))
    return stroke(stem, .06, .04), grains


def _plant(kind):
    """The plant of an ingredient: [(polygon, colour)], base near (0, .12), tip near y = -1.0."""
    P = []
    if kind in ("rice", "oat", "grain", "quinoa", "flour", "pasta"):
        if kind == "pasta":                                # basil
            st = stroke(catmull([(0, .14), (.03, -.3), (0, -.85)]), .06, .04)
            P.append((st, SAGE))
            for i, y in enumerate((-.05, -.35, -.62)):
                for s in (-1, 1):
                    P.append((leaf_pts(0.01, y, .36 - i * .05, .21 - i * .02, -90 + s * 62, fat=.4, bend=.08 * s), SAGE if i % 2 else DARKSAGE))
            P.append((leaf_pts(0, -.78, .26, .16, -90), SAGE))
            return P
        n, ln, wd = {"rice": (7, .24, .08), "oat": (6, .23, .11), "grain": (7, .24, .09), "quinoa": (5, .22, .12),
                     "flour": (7, .24, .095)}[kind]
        st, grains = _ears(n, 0, .14, -.58 if kind == "quinoa" else -.72, ln, wd, -.07)
        P.append((st, SAGE))
        for i, g in enumerate(grains):
            P.append((g, MUSTARD if kind != "quinoa" else (TERRA, MUSTARD)[i % 2]))
        for s in (-1, 1):                                  # two long leaves
            P.append((leaf_pts(0, .13, .7, .11, -90 + s * 36, fat=.35, bend=.2 * s), DARKSAGE))
        return P
    if kind == "bean":
        pod = stroke(catmull([(.10, -.02), (.18, -.3), (.1, -.64), (-.08, -.95)]), .14, .09)
        P.append((pod, TERRA))
        for t, (px, py) in enumerate(((.16, -.08), (.17, -.32), (.1, -.58))):
            P.append((ellipse_pts(px, py, .06, .06), MUSTARD))
        for s in (-1, 1):
            P.append((leaf_pts(-.02, .14, .5, .3, -90 + s * 56, fat=.45, bend=.1 * s), DARKSAGE if s > 0 else SAGE))
        return P
    if kind == "chickpea":
        P.append((stroke(catmull([(0, .14), (-.04, -.35), (0, -.85)]), .06, .04), SAGE))
        for i, y in enumerate((-.12, -.36, -.6)):
            for s in (-1, 1):
                P.append((leaf_pts(-.02, y, .3, .13, -90 + s * 55, fat=.45), SAGE if i % 2 else DARKSAGE))
        for x, y in ((.2, -.15), (-.2, -.4)):
            P.append((ellipse_pts(x, y, .13, .095, 20 if x > 0 else -20), MUSTARD))
            P.append((ellipse_pts(x, y, .045, .045), TERRA))
        P.append((leaf_pts(0, -.78, .2, .1, -90), SAGE))
        return P
    if kind == "lentil":                                   # a pinnate fern-like leaf
        stem = catmull([(0, .14), (.05, -.3), (-.04, -.7), (-.1, -.92)])
        P.append((stroke(stem, .06, .035), SAGE))
        for i in range(6):
            k = int(round((.12 + i * .15) * (len(stem) - 1)))
            sx, sy = stem[k]
            for s in (-1, 1):
                P.append((leaf_pts(sx, sy, .3 - i * .03, .12, -90 + s * 70, fat=.5, bend=.05 * s), SAGE if i % 2 else DARKSAGE))
        P.append((leaf_pts(-.1, -.88, .15, .1, -100), SAGE))
        for x, y in ((.22, -.1), (-.18, -.45)):
            P.append((ellipse_pts(x, y, .08, .06, 20), MUSTARD))
        return P
    if kind == "sugar":                                    # cane
        for dx, h in ((-.1, -.7), (.1, -.82)):
            P.append((stroke(catmull([(dx * .6, .14), (dx, -.3), (dx * 1.2, h)]), .085, .07), MUSTARD))
        for s in (-1, 1):
            P.append((leaf_pts(0, -.3, .75, .13, -90 + s * 50, fat=.3, bend=.3 * s), DARKSAGE))
            P.append((leaf_pts(0, -.5, .6, .11, -90 + s * 26, fat=.3, bend=.2 * s), SAGE))
        return P
    return _plant("rice")


def _badge_plant(kind):
    return [([(x * 1.25, .12 + (y - .12) * .93) for x, y in pts], col) for pts, col in _plant(kind)]


def _badge_shape(sh, name, kind, rnd):
    cx, cy, r = DISC
    sh.circle(cx, cy, r)
    for pts, _ in _badge_plant(kind):
        sh.poly(pts)


def _badge_paint(L):
    cx, cy, r = DISC
    disc = L.ellipse_mask(cx, cy, r, r)
    paint(L, L.mask, PLUM, 2.0)
    ring = L.ellipse_mask(cx, cy, r - .07, r - .07) & ~L.ellipse_mask(cx, cy, r - .095, r - .095)
    L.fill_ink(ring, MUSTARD)
    L.fill_ink(L.ellipse_mask(cx, cy, r - .14, r - .14) & ~L.ellipse_mask(cx, cy, r - .153, r - .153), TEAL)
    plate = L.ellipse_mask(0, .44, .62, .27)
    L.fill_bg(plate, CREAM)
    L.fill_ink(L.ellipse_mask(0, .44, .59, .245) & ~L.ellipse_mask(0, .44, .575, .23), MUSTARD)
    parts = _badge_plant(L.kind)
    erase_ink(L, polys_mask(L, [pts for pts, _ in parts]))
    for pts, col in parts:
        paint(L, polys_mask(L, [pts]), col, 1.4)
    finish_ink(L)
    L.name_text(L.ellipse_mask(0, .39, .52, .15), max_em_in=.34, min_em_in=.17, strict=True)
    write_in_on(L, 0, .60, .6)


# ================================ PROJECT 2: TAGS ===================================

TAG_W, TAG_H = 2.85, 1.8
SLOT_W_MM, SLOT_H_MM = 5.0, 10.0
SLOT_W, SLOT_H = SLOT_W_MM / 25.4, SLOT_H_MM / 25.4
SLOT_X, SLOT_Y = 1.19, -.34            # centre of the right slot; the left one mirrors it
TAG_CANVAS = (3.4, 2.4)


def slot_pts(x, y):
    return rrect_pts(x - SLOT_W / 2, y - SLOT_H / 2, x + SLOT_W / 2, y + SLOT_H / 2, SLOT_W / 2 - .002, 8)


def _slots(sh, y=SLOT_Y, x=SLOT_X):
    for s in (-1, 1):
        sh.poly(slot_pts(s * x, y), v=0)


def _stepped(hw, hh, s, n=2):
    return A.stepped_rect(0, 0, hw, hh, s, n)


def _tag_name(L, w=1.5, h=.62, y=-.02, **kw):
    L.name_text(L.rect_mask(0, y, w, h), strict=True, **kw)


# T1. Deco tag ------------------------------------------------------------------------

def _tdeco_shape(sh, name, kind, rnd):
    sh.poly(_stepped(TAG_W / 2, TAG_H / 2, .11))
    _slots(sh)


def _tdeco_paint(L):
    a, b = accents(L.name)
    plate = _stepped(.93, .6, .07)
    paint(L, L.mask, PLUM, 2.0)
    L.fill_bg(L.poly_mask(plate), CREAM)
    L.line(plate + [plate[0]], MUSTARD, .45)
    for qx, qy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        for i in range(7):
            ang = math.radians(90 * i / 6)
            L.line([(qx * TAG_W / 2, qy * TAG_H / 2),
                    (qx * (TAG_W / 2 - .33 * math.cos(ang)), qy * (TAG_H / 2 - .33 * math.sin(ang)))], MUSTARD, .25)
    for qy in (-1, 1):
        L.line([(-1.0, qy * .73), (1.0, qy * .73)], MUSTARD, .3)
    L.dot(-.98 * 0, -.72 * 0, .0, MUSTARD)
    L.clip_ink(FRAME_MM + .4)
    L.frame(gold=False, main=MUSTARD)
    L.clip_ink(DETAIL_CLEAR_MM + .15)
    _tag_name(L, 1.5, .6, -.04, max_em_in=.5)
    write_in_on(L, 0, .36, 1.2)


# T2. Nouveau arched tag --------------------------------------------------------------

def _tarch_outline():
    hw, base = TAG_W / 2, TAG_H / 2
    pts = []
    for i in range(0, 61):                          # top edge: shoulders rising into an ogee arch
        x = -hw + 2 * hw * i / 60
        u = abs(x) / hw
        rise = .3 * math.exp(-(u / .5) ** 2.2) + .05 * (1 - u * u)
        pts.append((x, -base + .3 - rise + (0 if True else 0) - 0.0))
    top = [(x, y) for x, y in pts]
    body = top + rrect_pts(-hw, -.9 + .3 - .0, hw, base, .12, 6)[0:0]
    bottom = [(hw, base - .12), (hw - .02, base - .03), (hw - .12, base), (-hw + .12, base), (-hw + .02, base - .03), (-hw, base - .12)]
    return top + bottom


def _tarch_shape(sh, name, kind, rnd):
    sh.poly(_tarch_outline())
    _slots(sh, SLOT_Y + .06)


def _tarch_paint(L):
    a, b = accents(L.name)
    body = L.poly_mask(_tarch_outline())
    paint(L, L.mask, CREAM)
    band_in(L, L.mask, 1.3, 1.9, PLUM)
    band_in(L, L.mask, 3.0, 3.3, MUSTARD)
    # whiplash curls in the lower corners and a lotus under the crest
    for s, col in ((1, a), (-1, b)):
        c = catmull([(s * 1.2, .72), (s * 1.0, .5), (s * .86, .62), (s * .76, .8)])
        L.line(c, col, .7)
        L.line(catmull([(s * 1.2, .32), (s * 1.12, .55), (s * .96, .6)]), col, .5)
        sp = spiral(s * .74, .6, .1, .02, 1.1, 20 if s < 0 else 160)
        L.line(sp, col, .6)
        for i in range(3):
            L.poly(leaf_pts(s * (.96 + i * .06), .66 - i * .13, .14, .07, -100 - 20 * s * i), DARKSAGE)
    for deg in (-90, -50, -130):
        L.poly(leaf_pts(0, -.5, .22, .1, deg), MUSTARD)
    L.dot(0, -.52, .03, TERRA)
    finish_ink(L)
    _tag_name(L, 1.4, .6, .04, max_em_in=.5)
    write_in_on(L, 0, .5, 1.1)


# T3. Leaf tag -------------------------------------------------------------------------

LEAF_L = 2.82


def _tleaf_outline():
    return leaf_pts(-LEAF_L / 2, 0.0, LEAF_L, TAG_H, 0, fat=.42, n=60)


def _tleaf_shape(sh, name, kind, rnd):
    sh.poly(_tleaf_outline())
    sh.circle(-LEAF_L / 2 + .43, 0, 3.0 / 25.4, v=0)        # 6 mm hole near the stem end


def _tleaf_paint(L):
    a, b = accents(L.name)
    paint(L, L.mask, SAGE, 2.0)
    x0 = -LEAF_L / 2
    for i in range(1, 8):                                    # side veins
        t = .12 + i * .105
        vx = x0 + t * LEAF_L
        hw = TAG_H / 2 * math.sin(math.pi * t ** (math.log(.5) / math.log(.42))) ** .9
        for s in (-1, 1):
            L.line([(vx, 0), (vx + .22, s * hw * .84)], DARKSAGE, .5)
    L.line([(x0 + .62, 0), (x0 + LEAF_L * .94, 0)], DARKSAGE, .8)
    L.clip_ink()
    band_in(L, L.mask, 1.3, 1.9, PLUM)
    pm = L.ellipse_mask(.12, 0, .82, .46)
    erase_ink(L, pm)
    L.fill_bg(pm, CREAM)
    L.fill_ink(L.ellipse_mask(.12, 0, .79, .43) & ~L.ellipse_mask(.12, 0, .775, .415), a)
    finish_ink(L)
    L.name_text(L.rect_mask(.12, -.06, 1.2, .5), max_em_in=.46, strict=True)
    write_in_on(L, .12, .28, .9)


# T3b. Upright leaf tag: portrait, stem and hole at the top, the name reads level ------------

UP_W, UP_H = 1.8, 2.85
UP_TOP = -UP_H / 2
UP_STEM = .26                         # the stem knob above the blade
UP_CANVAS = (2.4, 3.4)
UP_HOLE_MM = 4.0


def _tleafup_blade():
    return leaf_pts(0, UP_TOP + UP_STEM, UP_H - UP_STEM, UP_W, 90, fat=.42, n=60)


def _tleafup_shape(sh, name, kind, rnd):
    sh.poly(_tleafup_blade())
    sh.circle(0, UP_TOP + .2, .2)                                   # stem knob
    sh.rrect(-.15, UP_TOP + .2, .15, UP_TOP + UP_STEM + .3, .04)      # joins knob and blade
    sh.circle(0, UP_TOP + .2, UP_HOLE_MM / 2 / 25.4, v=0)           # 4 mm hole in the stem


def _tleafup_paint(L):
    a, b = accents(L.name)
    paint(L, L.mask, SAGE, 2.0)
    y0, ln = UP_TOP + UP_STEM, UP_H - UP_STEM
    pw = math.log(.5) / math.log(.42)
    for i in range(1, 9):                                    # side veins, angled toward the tip
        t = .1 + i * .095
        vy = y0 + t * ln
        hw = UP_W / 2 * math.sin(math.pi * t ** pw) ** .9
        for s in (-1, 1):
            L.line([(0, vy), (s * hw * .84, vy + .24)], DARKSAGE, .5)
    L.line([(0, UP_TOP + .45), (0, y0 + ln * .94)], DARKSAGE, .8)
    L.clip_ink()
    band_in(L, L.mask, 1.3, 1.9, PLUM)
    cy = .08
    pm = L.ellipse_mask(0, cy, .66, .7)
    erase_ink(L, pm)
    L.fill_bg(pm, CREAM)
    L.fill_ink(L.ellipse_mask(0, cy, .63, .67) & ~L.ellipse_mask(0, cy, .615, .655), a)
    finish_ink(L)
    L.name_text(L.rect_mask(0, cy - .15, 1.0, .72), max_em_in=.42, strict=True)
    write_in_on(L, 0, cy + .43, .8)


# T4. Notched tag -------------------------------------------------------------------------

NOTCH_Y = -.3
NOTCH_D = .33


def _tnotch_shape(sh, name, kind, rnd):
    hw, hh = TAG_W / 2, TAG_H / 2
    sh.rrect(-hw, -hh, hw, hh, .14)
    for s in (-1, 1):
        sh.poly(rrect_pts(min(s * (hw - NOTCH_D), s * (hw + .1)), NOTCH_Y - SLOT_W / 2,
                          max(s * (hw - NOTCH_D), s * (hw + .1)), NOTCH_Y + SLOT_W / 2, SLOT_W / 2 - .002, 8), v=0)


def _tnotch_paint(L):
    a, b = accents(L.name)
    hw = TAG_W / 2
    paint(L, L.mask, a if a != SAGE else TEAL, 2.0)
    plate = L.rect_mask(0, 0, 2.2, 1.34)
    L.fill_bg(plate, CREAM)
    band_in(L, L.mask, 1.3, 1.9, PLUM)
    L.fill_ink(L.rect_mask(0, 0, 2.2, 1.34) & ~L.rect_mask(0, 0, 2.18, 1.32), MUSTARD)
    L.line([(-1.1, -.67), (1.1, -.67), (1.1, .67), (-1.1, .67)], MUSTARD, .4, ) if False else None
    for s in (-1, 1):                                       # small sprigs on the side bands
        for i in range(3):
            L.poly(leaf_pts(s * 1.28, .12 + i * .2, .16, .075, -90 + s * 40 * (1 if i % 2 else -1)), CREAM)
    # sprigs in the plate corners
    for sx, sy in ((1, 1), (-1, 1)):
        for i in range(3):
            L.poly(leaf_pts(sx * .9, sy * .5, .2, .09, math.degrees(math.atan2(-sy, -sx)) + (i - 1) * 34, bend=.05), DARKSAGE)
    finish_ink(L)
    _tag_name(L, 1.5, .58, -.05, max_em_in=.5)
    write_in_on(L, 0, .4, 1.1)


# T5. Ornate rectangle ----------------------------------------------------------------------

def _tornate_shape(sh, name, kind, rnd):
    hw, hh = TAG_W / 2, TAG_H / 2
    sh.rrect(-hw, -hh, hw, hh, .06)
    for sx in (-1, 1):
        for sy in (-1, 1):
            sh.circle(sx * hw, sy * hh, .17, v=0)
    _slots(sh, SLOT_Y + .05, SLOT_X + .02)


def _tornate_paint(L):
    a, b = accents(L.name)
    hw, hh = TAG_W / 2, TAG_H / 2
    paint(L, L.mask, PLUM, 2.0)
    plate = L.rect_mask(0, 0, 1.96, 1.26)
    L.fill_bg(plate, CREAM)
    L.fill_ink(L.rect_mask(0, 0, 2.02, 1.32) & ~L.rect_mask(0, 0, 1.99, 1.29), MUSTARD)
    L.fill_ink(L.rect_mask(0, 0, 1.88, 1.18) & ~L.rect_mask(0, 0, 1.87, 1.17), TEAL)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * (hw - .46), sy * (hh - .36)
            L.line(spiral(cx, cy, .14, .02, 1.25, 0 if sx * sy > 0 else 180), MUSTARD, .6)
            L.dot(cx, cy, .025, MUSTARD)
    for s in (-1, 1):                                       # a small leafy flourish above and below the name
        for i in range(3):
            L.poly(leaf_pts(s * .08, -.52, .22, .09, -90 + s * (20 + 24 * i) - 0, bend=.1 * s), (a, DARKSAGE, b)[i])
    L.clip_ink(FRAME_MM + .4)
    L.frame(gold=False, main=MUSTARD)
    L.clip_ink(DETAIL_CLEAR_MM + .15)
    _tag_name(L, 1.5, .5, .0, max_em_in=.46)
    write_in_on(L, 0, .36, 1.1)


# --- registries --------------------------------------------------------------------------

LABEL_STYLES = {
    "panel": Style("Nouveau panel", "tall arch with whiplash curves and a curled top ornament", _panel_shape,
                   _panel_paint, (3.0, 2.6)),
    "corners": Style("Botanical corners", "rectangle with two corners as leafy sprigs (the cut follows the leaves)",
                     _corners_shape, _corners_paint, (3.2, 2.4)),
    "vine": Style("Vine border", "organic outline with a vine, leaves and berries around the name", _vine_shape,
                  _vine_paint, (3.4, 2.4)),
    "iris": Style("Iris panel", "iris on a plum ground, name on cream, curved outline", _iris_shape, _iris_paint,
                  (3.4, 2.4)),
    "blobs": Style("Colour blobs", "overlapping colour shapes like acrylic paint, name on a cream patch",
                   _blobs_shape, _blobs_paint, (3.4, 2.4)),
    "badge": Style("Plant badge", "round badge with the ingredient's own plant growing over the rim",
                   _badge_shape, _badge_paint, (3.0, 2.6)),
}

TAG_STYLES = {
    "deco": Style("Deco tag", "art deco stepped corners, a slot left and right", _tdeco_shape, _tdeco_paint,
                  TAG_CANVAS),
    "arch": Style("Nouveau arch tag", "arched top with whiplash curls, a slot left and right", _tarch_shape,
                  _tarch_paint, TAG_CANVAS),
    "leafup": Style("Leaf (upright)", "portrait leaf (1.8 x 2.85 in), stem and a 4 mm hole at the top, the name "
                    "level in the middle", _tleafup_shape, _tleafup_paint, UP_CANVAS),
    "leaf": Style("Leaf (old, hangs sideways)", "landscape leaf, a hole at the stem end: the name runs sideways "
                  "when it hangs; use Leaf (upright)", _tleaf_shape, _tleaf_paint, TAG_CANVAS),
    "notch": Style("Notched tag", "a notch in each side edge to wind the twine around", _tnotch_shape,
                   _tnotch_paint, TAG_CANVAS),
    "ornate": Style("Ornate tag", "scooped corners, flourishes, a slot left and right", _tornate_shape,
                    _tornate_paint, TAG_CANVAS),
}

REGISTRY = {**LABEL_STYLES, **TAG_STYLES}


def build(items, style, font=None):
    return A.build(items, style, font=font or FONT_FILE, styles=REGISTRY)


# --- placing the tags: ten to a cardstock sheet (two columns of five) ---------------------

TAG_X_MID = 4.25
TAG_COL_GAP_IN = 0.2
TAG_Y_IN = (0.45, 10.15)


def arrange_tags(stickers):
    """Two columns of five (landscape tags) or four columns by three rows (portrait tags), one page
    per ten tags.  Returns pages of Placed."""
    from .nest import Placed
    pages = []
    for i0 in range(0, len(stickers), 10):
        chunk, placed = stickers[i0:i0 + 10], []
        w = max(s.width for s in chunk) / DPI
        h = max(s.height for s in chunk) / DPI
        ya, yb = TAG_Y_IN
        if h > w:                                   # portrait tags: four columns, three rows (8 + 2)
            gap, cols, rows = .1, 4, 3
            pitch_y = h + gap
            top = (ya + yb) / 2 - (rows * h + (rows - 1) * gap) / 2
            for k, s in enumerate(chunk):
                r, c = k // cols, k % cols
                n_in_row = min(cols, len(chunk) - r * cols)
                xc = TAG_X_MID + (c - (n_in_row - 1) / 2) * (w + gap)
                yc = top + h / 2 + r * pitch_y
                placed.append(Placed(s, int(round(xc * DPI - s.width / 2)), int(round(yc * DPI - s.height / 2))))
            pages.append(placed)
            continue
        rows = 5
        pitch = (yb - ya - h) / (rows - 1)
        for k, s in enumerate(chunk):
            c, r = k % 2, k // 2
            xc = TAG_X_MID + (c - .5) * (w + TAG_COL_GAP_IN)
            yc = ya + h / 2 + r * pitch
            placed.append(Placed(s, int(round(xc * DPI - s.width / 2)), int(round(yc * DPI - s.height / 2))))
        pages.append(placed)
    return pages


# --- the two projects ---------------------------------------------------------------------------

NOUVEAU_STEPS = [
    "Print on a letter sheet of 2 half-letter labels, actual size (no scaling).",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Kiss cut: through the label, not the backing.",
    "Peel the labels.",
]

TAG_STEPS = [
    "Print on letter cardstock (65 lb), actual size (no scaling), single-sided: the back stays plain.",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Through-cut: all the way through the cardstock, with a backing sheet under it.",
    "Pop out the tags and the slot pieces; thread hemp twine through the two slots.",
]


def make_project(kind, items=None, jobs_dir=None, date=None, slug=None, overwrite=False, blank_preview=False,
                 log=print):
    """kind "labels" or "tags": write the project folder (one page per style).  New folders only."""
    import datetime
    import shutil
    from . import job as J
    items = items or DEFAULT_ITEMS
    if kind == "labels":
        styles, name, slug = LABEL_STYLES, "Pantry labels: Nouveau", slug or "pantry-labels-nouveau"
        paper, steps = "labels-2x-half-letter", NOUVEAU_STEPS
        desc = ("Art Nouveau and botanical jar labels in plum, teal, terracotta, mustard and sage: six styles, "
                "ten names each. Print a page on a label sheet and kiss cut it.")
    elif kind == "tags":
        styles, name, slug = TAG_STYLES, "Pantry hang tags (cardstock)", slug or "pantry-hang-tags"
        paper, steps = "cardstock-65lb", TAG_STEPS
        desc = ("Cardstock hang tags (about 2.85 x 1.8 in) for jars, no adhesive: thread hemp twine through the two "
                "slots (5 x 10 mm) and tie it round the jar neck under the lid band. Printed on the front only; "
                "the back is plain cardstock (write on it if you like).")
    else:
        raise ValueError(f"unknown project {kind!r} (labels or tags)")
    folder = J.jobs_dir(jobs_dir) / f"{date or datetime.date.today().isoformat()}-{slug}"
    if folder.exists():
        if not overwrite:
            raise FileExistsError(f"{folder} exists (use --overwrite, or --slug for a new job)")
        shutil.rmtree(folder)
    pages = []
    for sid, st in styles.items():
        stickers = [lab.sticker for lab in build(items, sid)]
        sheets = A.arrange(stickers) if kind == "labels" else arrange_tags(stickers)
        for n, placed in enumerate(sheets):
            pid = sid if len(sheets) == 1 else f"{sid}-{n + 1}"
            title = st.title if len(sheets) == 1 else f"{st.title} {n + 1}/{len(sheets)}"
            pages.append((pid, title, placed, f"{st.desc}; {len(placed)} on this sheet"))
    job = J.write_project(folder, name, pages, created=datetime.datetime.now().replace(microsecond=0),
                          description=desc, blank_preview=blank_preview, steps=steps, paper=paper)
    log(f"{folder}  ({len(job['pages'])} pages)")
    return folder


def add_tag_pages(folder, style_ids, items=None, blank_preview=False, log=print):
    """Add (or replace) hang-tag pages in an existing tags project folder.  Every other page, with
    its files, is left untouched; new pages go before the old "leaf" page if the style is there,
    else at the end.  Returns the job.json dict."""
    import json
    from pathlib import Path
    from . import job as J
    folder = Path(folder)
    job = json.loads((folder / "job.json").read_text())
    items = items or DEFAULT_ITEMS
    paper = job.get("paper", "cardstock-65lb")
    pages = job.setdefault("pages", [])
    for sid in style_ids:
        st = TAG_STYLES[sid]
        stickers = [lab.sticker for lab in build(items, sid)]
        sheets = arrange_tags(stickers)
        for n, placed in enumerate(sheets):
            pid = sid if len(sheets) == 1 else f"{sid}-{n + 1}"
            title = st.title if len(sheets) == 1 else f"{st.title} {n + 1}/{len(sheets)}"
            J.write_page_files(folder / "pages" / pid, f"{job['name']} / {title}", placed, blank_preview,
                               seam=paper.startswith("labels"), paper=paper)
            entry = J.page_entry(pid, title, f"pages/{pid}", len(placed), f"{st.desc}; {len(placed)} on this sheet",
                                 job.get("steps"), paper)
            ids = [p["id"] for p in pages]
            if pid in ids:
                pages[ids.index(pid)] = entry
            elif "leaf" in ids and sid == "leafup":
                pages.insert(ids.index("leaf"), entry)
            else:
                pages.append(entry)
        for p in pages:                       # the old leaf page says what is wrong with it
            if p["id"] == "leaf":
                p["title"] = TAG_STYLES["leaf"].title
                p["description"] = f"{TAG_STYLES['leaf'].desc}; {p['stickers']} on this sheet"
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    log(f"{folder}  ({len(job['pages'])} pages)")
    return job
