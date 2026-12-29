"""Shaped ("artsy") pantry jar labels: ten cut-out styles, one page each.

Each style draws its cut shape first (inches from the label centre, y down),
then the shape is made safe for the cutter and the label stock:

* nothing narrower than MIN_FEATURE_MM is left (opening), no gap or bay
  narrower than that (closing), so the blade never has to turn on a pinhead;
* the printed detail (frame lines, ornaments, text, write-in lines) is kept
  DETAIL_CLEAR_MM or more inside every cut path, holes included;
* the paper colour runs BLEED_MM past the cut line, so a blade that lands a
  little outside the line still cuts through printed paper.

Everything is drawn at K x 300 dpi and scaled down at the end.  The outline is
the cut path (outer path first, then the holes), in 300 dpi px relative to the
top-left of the label image, like every other Sticker.
"""
import math
import os
import random
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import jarlabels as JL
from .geometry import Sticker
from .layout import DPI, MM

K = 3                           # drawing scale over 300 dpi
PX = DPI * K                    # px per inch at drawing scale
MMK = MM * K                    # px per mm at drawing scale
MIN_FEATURE_MM = 1.5            # narrowest material or gap
DETAIL_CLEAR_MM = 1.0           # printed detail to cut path
FRAME_MM = 1.3                  # outer edge of the frame lines, from the cut path
BLEED_MM = 0.6                  # paper colour past the cut line
TEXT_CLEAR_MM = 2.2             # name and write-in lines stay this far in
TEXT_PAD = int(0.6 * PX)              # strict text fit: margin of the text measuring canvas: overflow must not be cropped away

PLUM, CREAM, GOLD, GRAY = JL.PLUM, JL.CREAM, JL.GOLD, JL.GRAY
BROWN = (122, 84, 56)
TINT = (238, 222, 186)          # pale gold
DEEP = (44, 22, 48)

FONT_FILE = Path(__file__).parent / "fonts" / "Pacifico-Regular.ttf"

DEFAULT_ITEMS = ["Lentils:lentil", "Chickpeas:chickpea", "Black Beans:bean", "White Rice:rice",
                 "Basmati Rice:rice", "Quinoa:quinoa", "Oats:oat", "Flour:flour", "Sugar:sugar",
                 "Pasta:pasta"]

# Placement on the letter sheet: five labels per half-letter label.
TOP_Y_IN = (0.9, 5.1)
BOTTOM_Y_IN = (5.9, 10.15)
X_IN = (0.4, 8.1)
GAP_IN = 0.15


def name_font(size_px, font=None):
    for p in (font, os.environ.get("VEVOR_LABEL_FONT"), FONT_FILE):
        if p:
            try:
                return ImageFont.truetype(str(p), size_px)
            except OSError:
                continue
    return JL._truetype(None, size_px)


def small_font(size_px):
    return JL._small(size_px)


# --- distance-transform morphology (exact disks, fast at any radius) -------

def _dt(m):
    return cv2.distanceTransform(m.astype(np.uint8), cv2.DIST_L2, 5)


def erode(m, r):
    return _dt(m) > r


def dilate(m, r):
    return _dt(~m) <= r


def open_close(m, r):
    """Remove material narrower than 2r, then fill gaps and bays narrower than 2r."""
    m = dilate(erode(m, r), r)
    m = erode(dilate(m, r), r)
    return m


# --- the shape canvas --------------------------------------------------------

class Shape:
    """Draw the cut shape in inches from the centre, y down."""

    def __init__(self, w_in=3.6, h_in=2.4):
        self.w, self.h = int(w_in * PX), int(h_in * PX)
        self.im = Image.new("L", (self.w, self.h), 0)
        self.d = ImageDraw.Draw(self.im)
        self.cx, self.cy = self.w / 2, self.h / 2

    def p(self, x, y):
        return (self.cx + x * PX, self.cy + y * PX)

    def poly(self, pts, v=255):
        self.d.polygon([self.p(x, y) for x, y in pts], fill=v)

    def circle(self, x, y, r, v=255):
        self.poly(ellipse_pts(x, y, r, r), v)

    def ellipse(self, x, y, rx, ry, rot=0.0, v=255):
        self.poly(ellipse_pts(x, y, rx, ry, rot), v)

    def rrect(self, x0, y0, x1, y1, r, v=255):
        self.poly(rrect_pts(x0, y0, x1, y1, r), v)

    def star(self, x, y, R, r, n=5, rot=-90.0, v=255):
        self.poly(star_pts(x, y, R, r, n, rot), v)

    def mask(self):
        return np.array(self.im) > 127


def ellipse_pts(x, y, rx, ry, rot=0.0, n=120):
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        a, b = rx * math.cos(t), ry * math.sin(t)
        out.append((x + a * c - b * s, y + a * s + b * c))
    return out


def rrect_pts(x0, y0, x1, y1, r, n=16):
    out = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def star_pts(x, y, R, r, n=5, rot=-90.0):
    out = []
    for i in range(2 * n):
        a = math.radians(rot + 180 * i / n)
        rr = R if i % 2 == 0 else r
        out.append((x + rr * math.cos(a), y + rr * math.sin(a)))
    return out


def rot_pts(pts, deg, ox=0.0, oy=0.0):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(ox + x * c - y * s, oy + x * s + y * c) for x, y in pts]


def grain_pts(kind, x, y, deg=35.0):
    """The silhouette of a grain (in inches) centred at x, y, turned deg degrees."""
    t = [2 * math.pi * i / 90 for i in range(90)]
    if kind in ("lentil", "quinoa"):
        r = .2 if kind == "lentil" else .15
        pts = [(r * math.cos(a), r * math.sin(a)) for a in t]
    elif kind == "chickpea":
        pts = [(.2 * (1 + .28 * math.exp(-(math.atan2(math.sin(a), math.cos(a)) / .4) ** 2)) * math.cos(a),
                .2 * (1 + .28 * math.exp(-(math.atan2(math.sin(a), math.cos(a)) / .4) ** 2)) * math.sin(a))
               for a in t]
    elif kind == "bean":
        pts = []
        for a in t:
            px, py = .32 * math.cos(a), .18 * math.sin(a)
            if py < 0:
                py *= 1 - .4 * math.exp(-(px / .12) ** 2)
            pts.append((px, py))
    elif kind == "rice":
        pts = [(.36 * math.cos(a), .11 * math.sin(a) * (1 - .25 * abs(math.cos(a)) ** 3)) for a in t]
    elif kind == "oat":
        pts = [(.28 * math.cos(a), .14 * math.sin(a) * (1 - .35 * abs(math.cos(a)))) for a in t]
    elif kind == "flour":
        pts = [(.3 * math.cos(a), .15 * math.sin(a) * (1 - .3 * math.cos(a))) for a in t]
    elif kind == "sugar":
        pts = [(.24, 0), (0, .24), (-.24, 0), (0, -.24)]
    elif kind == "pasta":
        pts = [(-.32, -.18), (-.05, -.06), (.05, -.06), (.32, -.18), (.32, .18), (.05, .06), (-.05, .06),
               (-.32, .18)]
    else:
        pts = [(.26 * math.cos(a), .09 * math.sin(a)) for a in t]
    return rot_pts([(px * 1.3, py * 1.3) for px, py in pts], deg, x, y)


# --- the label under construction ---------------------------------------------

class Label:
    """A cut mask plus the layers the style paints on (all at K x 300 dpi)."""

    def __init__(self, mask, origin, name, kind, font=None):
        self.mask = mask
        self.h, self.w = mask.shape
        self.ox, self.oy = origin                  # design (0, 0) in canvas px
        self.name, self.kind, self.font = name, kind, font
        self.dist = _dt(mask)
        self._safe = {}
        self.bg = Image.new("RGB", (self.w, self.h), CREAM)
        self.bgd = ImageDraw.Draw(self.bg)
        self.ink = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.ink)
        self.text_info = {}

    # geometry helpers
    def pt(self, x, y):
        return (self.ox + x * PX, self.oy + y * PX)

    def pts(self, pts):
        return [self.pt(x, y) for x, y in pts]

    def safe(self, mm):
        key = round(mm, 3)
        if key not in self._safe:
            self._safe[key] = self.dist > mm * MMK
        return self._safe[key]

    def region(self, fn):
        """A bool mask from a drawing function fn(draw, pt)."""
        im = Image.new("L", (self.w, self.h), 0)
        fn(ImageDraw.Draw(im), self.pt)
        return np.array(im) > 127

    def ellipse_mask(self, x, y, rx, ry):
        return self.region(lambda d, p: d.polygon([p(*q) for q in ellipse_pts(x, y, rx, ry)], fill=255))

    def rect_mask(self, x, y, w, h):
        return self.region(lambda d, p: d.rectangle([p(x - w / 2, y - h / 2), p(x + w / 2, y + h / 2)], fill=255))

    def poly_mask(self, pts):
        return self.region(lambda d, p: d.polygon([p(*q) for q in pts], fill=255))

    # painting
    def fill_bg(self, m, color):
        self.bg.paste(color, mask=Image.fromarray(m.astype(np.uint8) * 255))

    def fill_ink(self, m, color):
        self.ink.paste(color + (255,), mask=Image.fromarray(m.astype(np.uint8) * 255))

    def band(self, from_mm, to_mm, color):
        """A line that follows every cut path (holes too), from_mm..to_mm inside it."""
        self.fill_ink(self.safe(from_mm) & ~self.safe(to_mm), color)

    def frame(self, gold=True, main=PLUM, second=GOLD):
        self.clip_ink()
        self.band(FRAME_MM, FRAME_MM + 0.6, main)
        if gold:
            self.band(FRAME_MM + 1.2, FRAME_MM + 1.5, second)

    def line(self, pts, color, mm=0.3):
        self.d.line(self.pts(pts), fill=color + (255,), width=max(1, round(mm * MMK)), joint="curve")

    def poly(self, pts, color, outline=None):
        self.d.polygon(self.pts(pts), fill=color + (255,), outline=(outline + (255,)) if outline else None)

    def dot(self, x, y, r_in, color):
        self.poly(ellipse_pts(x, y, r_in, r_in, n=24), color)

    def icon(self, x, y, r_in):
        cx, cy = self.pt(x, y)
        JL.icon(self.d, self.kind, cx / K, cy / K, r_in * DPI, K)

    def clip_ink(self, mm=FRAME_MM):
        """Take away any ink closer than mm to a cut path (for ornaments that run to the edge)."""
        a = np.array(self.ink)
        a[~self.safe(mm), 3] = 0
        self.ink = Image.fromarray(a, "RGBA")
        self.d = ImageDraw.Draw(self.ink)

    # text
    def name_text(self, zone, color=PLUM, max_em_in=0.52, min_em_in=0.2, dy_in=0.0, strict=False):
        """Fit the name into `zone` (bool mask) in the biggest Pacifico size that keeps every
        letter TEXT_CLEAR_MM inside the cut paths; one line, or two when it has a space.
        strict: measure on a canvas padded far past the zone, so a name that is too big can
        never pass by being cropped (the ten shaped styles keep the old, looser measure)."""
        pad = TEXT_PAD if strict else 2 * K
        allowed = zone & self.safe(TEXT_CLEAR_MM)
        ys, xs = np.where(allowed)
        if not len(ys):
            raise ValueError(f"{self.name}: no room for the name")
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        sub = allowed[y0:y1, x0:x1]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + dy_in * PX
        words = self.name.split()
        configs = [[self.name]]
        if len(words) > 1:
            best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
            configs.append([" ".join(words[:best]), " ".join(words[best:])])
        best = None
        for lines in configs:
            em = max_em_in
            while em >= min_em_in - 1e-9:
                f = name_font(int(em * PX), self.font)
                lh = 1.0 * em * PX
                if strict and max(f.getlength(ln) for ln in lines) > (x1 - x0) + 4 * K:
                    em -= 0.01
                    continue
                im = Image.new("L", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), 0)
                dr = ImageDraw.Draw(im)
                for i, ln in enumerate(lines):
                    dr.text(((x1 - x0) / 2 + pad, (y1 - y0) / 2 + pad + (i - (len(lines) - 1) / 2) * lh), ln,
                            font=f, fill=255, anchor="mm")
                a = np.array(im) > 100
                yy, xx = np.where(a)
                if len(yy):
                    ix = (xx.min() + xx.max()) / 2 - (x1 - x0) / 2 - pad
                    iy = (yy.min() + yy.max()) / 2 - (y1 - y0) / 2 - pad
                    dx, dy = int(round(-ix + (cx - (x0 + x1) / 2))), int(round(-iy + (cy - (y0 + y1) / 2)))
                    px_, py_ = xx - pad + dx, yy - pad + dy
                    ok = (px_ >= 0).all() and (py_ >= 0).all() and (px_ < sub.shape[1]).all() \
                        and (py_ < sub.shape[0]).all() and sub[py_.clip(0, sub.shape[0] - 1),
                                                               px_.clip(0, sub.shape[1] - 1)].all()
                    if ok:
                        if best is None or em > best[0] + 1e-9:
                            best = (em, lines, dx, dy)
                        break
                em -= 0.01
        if best is None:
            raise ValueError(f"{self.name}: the name does not fit at {min_em_in} in")
        em, lines, dx, dy = best
        f = name_font(int(em * PX), self.font)
        lh = 1.0 * em * PX
        # ink centre offset again for the final draw
        tmp = Image.new("L", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), 0)
        td = ImageDraw.Draw(tmp)
        for i, ln in enumerate(lines):
            td.text(((x1 - x0) / 2 + pad, (y1 - y0) / 2 + pad + (i - (len(lines) - 1) / 2) * lh), ln, font=f,
                    fill=255, anchor="mm")
        for i, ln in enumerate(lines):
            self.d.text(((x1 - x0) / 2 + x0 + dx, (y1 - y0) / 2 + y0 + dy + (i - (len(lines) - 1) / 2) * lh), ln,
                        font=f, fill=color + (255,), anchor="mm")
        self.text_info = {"em_in": round(em, 3), "lines": lines}

    def write_in(self, x, y, w_in, rows=(("Filled", "Best by"),), pitch_in=0.2, size=24, color=GRAY):
        """Write-in lines: each row is a tuple of captions side by side across w_in, centred on x, y."""
        f = small_font(size * K)
        for r, row in enumerate(rows):
            yy = y + (r - (len(rows) - 1) / 2) * pitch_in
            slot = w_in / len(row)
            for i, cap in enumerate(row):
                sx = x - w_in / 2 + i * slot
                tw = self.d.textlength(cap, font=f) / PX
                gx = 0.06 if len(row) > 1 else 0.0
                self.d.text(self.pt(sx, yy), cap, font=f, fill=color + (255,), anchor="lm")
                self.line([(sx + tw + 0.05, yy + 0.045), (sx + slot - (gx if i < len(row) - 1 else 0), yy + 0.045)],
                          color, 0.2)


# --- the ten styles -------------------------------------------------------------

def _scallop_shape(sh, name, kind, rnd):
    n, base, br = 16, 0.77, 0.185
    sh.circle(0, 0, base)
    for i in range(n):
        a = 2 * math.pi * i / n
        sh.circle(base * math.cos(a), base * math.sin(a), br)


def _scallop_paint(L):
    L.fill_bg(~L.ellipse_mask(0, 0, 0.70, 0.70), PLUM)
    L.fill_ink(L.ellipse_mask(0, 0, 0.725, 0.725) & ~L.ellipse_mask(0, 0, 0.715, 0.715), GOLD)
    for i in range(32):
        a = 2 * math.pi * (i + .5) / 32
        L.dot(0.83 * math.cos(a), 0.83 * math.sin(a), 0.028, GOLD)
    L.frame(gold=False)
    L.icon(0, -0.43, 0.13)
    L.name_text(L.ellipse_mask(0, 0.0, 0.62, 0.3), dy_in=-0.02)
    L.write_in(0, 0.44, 0.78, rows=(("Best by",),))


def _ribbon_shape(sh, name, kind, rnd):
    sh.rrect(-0.9, -0.5, 0.9, 0.5, 0.04)
    for s in (-1, 1):
        sh.poly([(s * 1.2, -0.28), (s * 0.7, -0.28), (s * 0.7, 0.68), (s * 1.2, 0.68), (s * 1.06, 0.2)])


def _ribbon_paint(L):
    tails = L.rect_mask(0, 0, 2.6, 2) & ~L.rect_mask(0, 0, 1.8, 2)
    L.fill_bg(tails, GOLD)
    for s in (-1, 1):
        L.poly([(s * 0.9, 0.5), (s * 0.7, 0.5), (s * 0.7, 0.68)], BROWN)
        L.line([(s * 0.9, -0.5), (s * 0.9, 0.5)], PLUM, 0.4)
    L.frame(gold=False)
    L.name_text(L.rect_mask(0, -0.1, 1.6, 0.62))
    L.write_in(0, 0.33, 1.5, rows=(("Filled", "Best by"),))
    for s in (-1, 1):
        for i in range(3):
            L.dot(s * 0.95, -0.12 + i * 0.12 + 0.12, 0.022, PLUM)


def _arch_shape(sh, name, kind, rnd):
    sh.circle(0, -0.2, 0.8)
    sh.poly([(-0.8, -0.2), (0.8, -0.2), (0.8, 0.93), (-0.8, 0.93)])
    for s in (-1, 1):
        sh.star(s * 0.5, -0.45, 0.1, 0.045, v=0)


def _arch_paint(L):
    L.fill_bg(L.rect_mask(0, -1.0, 2, 1.4), PLUM)
    L.fill_ink(L.rect_mask(0, -0.3, 2, 0.012), GOLD)
    L.d.pieslice([L.pt(-0.12, -0.42), L.pt(0.12, -0.18)], 180, 360, fill=GOLD + (255,))
    for i in range(13):
        a = math.radians(180 + 180 * i / 12 + (0 if i else 3) - (3 if i == 12 else 0))
        r0, r1 = 0.17, (0.38 if i % 2 == 0 else 0.30)
        w = math.radians(4.5)
        L.poly([(r0 * math.cos(a - w), -0.3 + r0 * math.sin(a - w)), (r1 * math.cos(a), -0.3 + r1 * math.sin(a)),
                (r0 * math.cos(a + w), -0.3 + r0 * math.sin(a + w))], GOLD)
    L.frame()
    L.name_text(L.rect_mask(0, 0.12, 1.3, 0.5))
    L.write_in(0, 0.64, 0.95, rows=(("Filled",), ("Best by",)), pitch_in=0.15)


def _wreath_shape(sh, name, kind, rnd):
    a, b = 0.88, 0.64
    sh.ellipse(0, 0, a, b)
    n = 18
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = a * math.cos(t), b * math.sin(t)
        tx, ty = -a * math.sin(t), b * math.cos(t)
        nl = math.hypot(tx, ty)
        nx, ny = ty / nl, -tx / nl
        ang = math.degrees(math.atan2(ty, tx)) + (32 if i % 2 else -32)
        sh.ellipse(x + nx * 0.06, y + ny * 0.06, 0.26, 0.1, ang)


def _wreath_paint(L):
    L.fill_bg(~L.ellipse_mask(0, 0, 0.74, 0.5), TINT)
    L.fill_ink(L.ellipse_mask(0, 0, 0.765, 0.525) & ~L.ellipse_mask(0, 0, 0.75, 0.51), GOLD)
    L.clip_ink()
    L.frame(gold=False)
    L.name_text(L.ellipse_mask(0, -0.04, 0.68, 0.34))
    L.write_in(0, 0.33, 0.9, rows=(("Best by",),))


def _hex_pts(R, rot=0.0):
    return [(R * math.cos(math.radians(rot + 60 * i)), R * math.sin(math.radians(rot + 60 * i))) for i in range(6)]


def _hexagon_shape(sh, name, kind, rnd):
    sh.poly(_hex_pts(1.0))
    for x, y in _hex_pts(1.0):
        sh.circle(x, y, 0.11, v=0)


def _hexagon_paint(L):
    s = 0.15
    w = s * math.sqrt(3)
    for row in range(-9, 10):
        for col in range(-9, 10):
            x = col * w + (w / 2 if row % 2 else 0)
            y = row * s * 1.5
            if abs(x) > 1.25 or abs(y) > 1.1:
                continue
            L.bgd.polygon(L.pts([(x + px, y + py) for px, py in _hex_pts(s - 0.012, 30)]),
                          fill=TINT if (row + col) % 2 else (230, 205, 150))
    L.fill_bg(L.poly_mask(_hex_pts(0.72)) & L.rect_mask(0, 0, 2, 2), CREAM)
    L.line(_hex_pts(0.72) + [_hex_pts(0.72)[0]], GOLD, 0.5)
    L.clip_ink()
    L.frame()
    L.icon(0, -0.47, 0.13)
    L.name_text(L.rect_mask(0, -0.04, 1.2, 0.52))
    L.write_in(0, 0.46, 0.85, rows=(("Best by",),))


def _tag_shape(sh, name, kind, rnd):
    sh.poly([(-0.45, -0.6), (1.2, -0.6), (1.2, 0.6), (-0.45, 0.6), (-0.7, 0.3), (-0.7, -0.3)])
    # the string: a loop through the hole, one ring joined to the tag
    sh.circle(-0.88, 0, 0.25)
    sh.circle(-0.88, 0, 0.12, v=0)
    sh.circle(-0.43, 0, 0.075, v=0)


def _tag_paint(L):
    L.fill_bg(~L.rect_mask(0.45, 0, 2.5, 2.5) | L.rect_mask(-0.9, 0, 0.4, 2), BROWN)
    L.fill_bg(L.rect_mask(0.4, 0, 1.45, 2) & L.rect_mask(0.4, 0, 3, 2), CREAM)
    L.fill_bg(L.rect_mask(-0.2, 0, 0.42, 2), TINT)
    L.fill_ink(L.rect_mask(-0.0, 0, 0.012, 1.1), GOLD)
    L.clip_ink()
    L.frame()
    L.name_text(L.rect_mask(0.5, -0.07, 1.35, 0.55))
    L.write_in(0.5, 0.43, 1.2, rows=(("Best by",),))


def _bite_pos():
    return (-1.5 + 0.1, -0.625 + 0.1)


def _grainbite_shape(sh, name, kind, rnd):
    sh.rrect(-1.5, -0.625, 1.5, 0.625, 0.12)
    sh.poly(grain_pts(kind, *_bite_pos(), 35), v=0)


def _grainbite_paint(L):
    L.fill_bg(L.rect_mask(1.05, 0, 0.9, 2) | L.rect_mask(-1.5, 0.5, 0.1, 0.1), TINT)
    L.fill_ink(L.rect_mask(0.6, 0, 0.012, 1.0), GOLD)
    L.clip_ink()
    L.frame()
    L.icon(1.04, -0.02, 0.33)
    L.name_text(L.rect_mask(-0.45, -0.1, 1.75, 0.62))
    L.write_in(-0.25, 0.42, 1.4, rows=(("Filled", "Best by"),))


def _starburst_shape(sh, name, kind, rnd):
    sh.star(0, 0, 0.99, 0.84, n=24, rot=-90)
    sh.circle(0, 0, 0.88)


def _starburst_paint(L):
    L.fill_bg(~L.ellipse_mask(0, 0, 0.66, 0.66), GOLD)
    L.fill_ink(L.ellipse_mask(0, 0, 0.68, 0.68) & ~L.ellipse_mask(0, 0, 0.665, 0.665), PLUM)
    L.fill_ink(L.ellipse_mask(0, 0, 0.62, 0.62) & ~L.ellipse_mask(0, 0, 0.61, 0.61), GOLD)
    L.frame(gold=False)
    L.icon(0, -0.43, 0.12)
    L.name_text(L.ellipse_mask(0, -0.02, 0.58, 0.28), dy_in=-0.02)
    L.write_in(0, 0.43, 0.75, rows=(("Best by",),))


def _cloud_shape(sh, name, kind, rnd):
    j = lambda v, s=0.05: v * (1 + rnd.uniform(-s, s))
    sh.rrect(-1.0, -0.05, 1.0, 0.62, 0.3)
    for x, y, r in ((-0.62, -0.1, 0.42), (-0.05, -0.3, 0.55), (0.6, -0.06, 0.4)):
        sh.circle(x + rnd.uniform(-0.03, 0.03), y + rnd.uniform(-0.03, 0.03), j(r))


def _cloud_paint(L):
    L.fill_bg(L.rect_mask(0, 0.85, 3, 0.5), TINT)
    for x, y in ((-0.82, -0.35), (0.84, -0.3), (0.0, -0.78)):
        L.d.polygon(L.pts(star_pts(x, y, 0.06, 0.025, 4)), fill=GOLD + (255,))
    L.frame()
    L.name_text(L.rect_mask(0, -0.08, 1.4, 0.55))
    L.write_in(0, 0.36, 1.0, rows=(("Best by",),))




def stepped_rect(cx, cy, hw, hh, s, n=2):
    """Clockwise outline of a rectangle whose corners are cut in n steps of size s."""
    px, py = cx + hw, cy - hh
    tr = [(px - n * s, py)]
    for i in range(n):
        tr.append((px - (n - i) * s, py + (i + 1) * s))
        tr.append((px - (n - i - 1) * s, py + (i + 1) * s))
    fy = lambda pts: [(x, 2 * cy - y) for x, y in pts]
    fx = lambda pts: [(2 * cx - x, y) for x, y in pts]
    return tr + fy(tr)[::-1] + fx(fy(tr)) + fx(tr)[::-1]


def _deco_shape(sh, name, kind, rnd):
    sh.poly(stepped_rect(0, 0, 1.17, 0.78, 0.11))
    for s in (-1, 1):
        sh.poly([(s * 1.0, -0.11), (s * 1.11, 0), (s * 1.0, 0.11), (s * 0.89, 0)], v=0)


def _deco_paint(L):
    L.fill_bg(~L.poly_mask(stepped_rect(0, 0, 0.84, 0.52, 0.07)), PLUM)
    plate = stepped_rect(0, 0, 0.87, 0.55, 0.07)
    L.line(plate + [plate[0]], GOLD, 0.45)
    for qx, qy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        for i in range(7):
            a = math.radians(90 * i / 6)
            L.line([(qx * 1.17, qy * 0.78),
                    (qx * (1.17 - 0.5 * math.cos(a)), qy * (0.78 - 0.5 * math.sin(a)))], GOLD, 0.25)
    for s in (-1, 1):
        L.dot(s * 0.96, -0.34, 0.025, GOLD)
        L.dot(s * 0.96, 0.34, 0.025, GOLD)
    L.clip_ink(FRAME_MM + 0.4)
    L.frame(gold=False, main=GOLD)
    L.name_text(L.rect_mask(0, -0.08, 1.45, 0.55))
    L.write_in(0, 0.33, 1.4, rows=(("Filled", "Best by"),))


@dataclass
class Style:
    title: str
    desc: str
    shape: object
    paint: object
    canvas: tuple = (3.6, 2.4)       # drawing canvas in inches (w, h)


STYLES = {
    "scallop": Style("Scalloped badge", "scalloped circle badge with an inner ring", _scallop_shape, _scallop_paint),
    "ribbon": Style("Ribbon banner", "ribbon banner with swallow-tail ends", _ribbon_shape, _ribbon_paint),
    "arch": Style("Arch window", "arch window with a sun-ray fan and two star cut-outs", _arch_shape, _arch_paint),
    "wreath": Style("Leaf wreath", "leaf wreath around the name", _wreath_shape, _wreath_paint),
    "hexagon": Style("Honeycomb hexagon", "hexagon with notched corners, honeycomb print", _hexagon_shape,
                     _hexagon_paint),
    "tag": Style("Hang tag", "tag with a hole and a string loop", _tag_shape, _tag_paint),
    "grainbite": Style("Grain bite", "rounded rectangle with a grain-shaped bite out of one corner",
                       _grainbite_shape, _grainbite_paint),
    "starburst": Style("Starburst seal", "starburst seal", _starburst_shape, _starburst_paint),
    "cloud": Style("Cloud", "cloud / pebble blob, a little different each time", _cloud_shape, _cloud_paint),
    "deco": Style("Art deco", "art deco stepped corners with fan ornaments", _deco_shape, _deco_paint),
}


@dataclass
class ArtLabel:
    sticker: Sticker
    mask: np.ndarray                 # the cut shape at K x 300 dpi, same box as the image
    detail: np.ndarray               # every printed ink pixel (frame, ornaments, text), same grid
    text: dict = field(default_factory=dict)
    k: int = K


def build_label(style, name, kind="grain", font=None, styles=None):
    """One label as an ArtLabel (sticker = image with bleed + cut paths).
    `styles` is the registry the style id comes from (default STYLES)."""
    st = (styles or STYLES)[style]
    rnd = random.Random(f"{style}/{name}")
    sh = Shape(*st.canvas)
    st.shape(sh, name, kind, rnd)
    r = MIN_FEATURE_MM / 2 * MMK
    mask = open_close(sh.mask(), r)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    if n > 2:
        keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        mask = lab == keep
    ys, xs = np.where(dilate(mask, BLEED_MM * MMK))
    x0, y0 = int(xs.min()) // K * K, int(ys.min()) // K * K
    x1, y1 = -(-(int(xs.max()) + 1) // K) * K, -(-(int(ys.max()) + 1) // K) * K
    mask = mask[y0:y1, x0:x1]
    L = Label(mask, (sh.cx - x0, sh.cy - y0), name, kind, font)
    st.paint(L)
    detail = np.array(L.ink.getchannel("A")) > 0
    bad = detail & ~L.safe(DETAIL_CLEAR_MM)
    if bad.any():
        raise ValueError(f"{style}/{name}: printed detail within {DETAIL_CLEAR_MM} mm of the cut ({int(bad.sum())} px)")
    base = L.bg.convert("RGBA")
    base.alpha_composite(L.ink)
    bleed = dilate(mask, BLEED_MM * MMK)
    arr = np.array(base)
    arr[:, :, 3] = bleed.astype(np.uint8) * 255
    img = Image.fromarray(cv2.resize(arr, (arr.shape[1] // K, arr.shape[0] // K), interpolation=cv2.INTER_AREA), "RGBA")
    cs, hier = cv2.findContours(mask.astype(np.uint8) * 255, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    hier = hier[0]
    top = max((i for i in range(len(cs)) if hier[i][3] == -1), key=lambda i: cv2.contourArea(cs[i]))
    paths = []
    for i in [top] + [i for i in range(len(cs)) if hier[i][3] == top]:
        c = cv2.approxPolyDP(cs[i], 1.5, True)[:, 0, :] / K
        c = np.rint(c).astype(np.int32)
        keepi = [j for j in range(len(c)) if (c[j] != c[j - 1]).any()]
        paths.append(c[keepi])
    return ArtLabel(Sticker(img, paths, label=name, style=style), mask, detail, L.text_info)


def build(items, style, font=None, styles=None):
    return [build_label(style, *JL.parse_item(t), font=font, styles=styles) for t in items]


def arrange(stickers):
    """Five labels per half letter label, ten per sheet: a grid that fills the half, rows centred."""
    from .nest import Placed
    if not stickers:
        return []
    w = max(s.width for s in stickers) / DPI
    h = max(s.height for s in stickers) / DPI
    xa, xb = X_IN
    cmax = int((xb - xa + GAP_IN) / (w + GAP_IN))
    pages = []
    for i0 in range(0, len(stickers), 10):
        chunk, placed = stickers[i0:i0 + 10], []
        for half, (ya, yb) in enumerate((TOP_Y_IN, BOTTOM_Y_IN)):
            items = chunk[half * 5:half * 5 + 5]
            if not items:
                break
            n = len(items)
            rmax = int((yb - ya + GAP_IN) / (h + GAP_IN))
            rows = -(-n // max(cmax, 1))
            if cmax < 1 or rows > rmax:
                raise ValueError(f"{items[0].style}: labels of {w:.2f} x {h:.2f} in do not fit {n} to a half sheet")
            cols = -(-n // rows)
            pitch = (xb - xa - w) / (cols - 1) if cols > 1 else 0
            pitch = min(pitch, w + 0.6)
            k = 0
            for r in range(rows):
                m = min(cols, n - k)
                yc = ya + h / 2 + (r * (yb - ya - h) / (rows - 1) if rows > 1 else (yb - ya - h) / 2)
                for c in range(m):
                    xc = (xa + xb) / 2 + (c - (m - 1) / 2) * pitch
                    s = items[k]
                    placed.append(Placed(s, int(round(xc * DPI - s.width / 2)), int(round(yc * DPI - s.height / 2))))
                    k += 1
        pages.append(placed)
    return pages


def sheets(items, style, font=None):
    """The labels of one style as pages of Placed (ten to a sheet)."""
    return arrange([a.sticker for a in build(items, style, font)])
