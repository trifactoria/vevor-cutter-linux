"""Painting stencils for a set of three canvases (stars surfing a foam wave).

`vevor-stickers canvas MOCKUP.png`: a flat-colour picture of three canvases
side by side (cream gaps between them) becomes a vinyl project, one page per
stencil.  Each sheet is 12 x 15 in: the 11 x 14 in canvas centred on it
(SHEET_MARGIN_IN all round), the shapes running to the canvas edge and
BLEED_IN beyond it (paint carries over the edge), four cut ticks marking the
canvas corners, and the sheet outline cut last.

How the picture is used:

* Colour clusters (k-means, OpenCV) are matched to the paints: sky blue (the
  base coat), water pink, star pink, white foam, and a paler accent blue.
* The stars are traced from the picture (largest star-pink piece per canvas)
  and placed on the true-size canvas: the middle one STAR_W_IN wide, the side
  ones at the same scale, each lowered until it nearly rides the foam.
* The foam is drawn, not traced: equal bubbles evenly spaced along one wave
  line that runs across all three canvases (as if they touched), so the foam
  meets the same heights where the canvases hang side by side.  The foam row
  sits low (the wave looms over the viewer: foam and water are the lower ~40%).
* The water (pink, white lines, accent bands) is traced from the picture and
  scaled with the canvas width; its top starts under the foam and the bottom
  is simply cropped by the canvas edge.  The right canvas is the mirror of the
  left one; the middle is symmetric.

Stencils, painted in this order over a base coat of sky blue (no stencil):
1 water (pink windows), 2 stars, 3 foam (white windows: the bubbles and the
water lines).  The accent bands stay covered on every stencil, so they keep
the base coat.  Two registration windows (REG_D_IN circles) sit inside the
canvas at the same place on every sheet.  Windows are at least MIN_WINDOW_MM
wide, water lines at least MIN_LINE_MM.

Raster work at RES px per inch over the canvas plus RASTER_MARGIN_IN all
round; the outlines are smoothed with trace.smooth_closed and simplified.
Cut paths are in sheet inches.
"""
import datetime
import json
import math
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import job as J
from .trace import smooth_closed

RES = 200                       # raster px per inch
PX_MM = RES / 25.4
PAGE_W_IN, PAGE_H_IN = 11.0, 14.0   # the canvas
SHEET_MARGIN_IN = 0.5           # vinyl round the canvas: the sheet is 12 x 15 in
BLEED_IN = 0.25                 # windows run this far past the canvas edge (paint carries over it)
RASTER_MARGIN_IN = 0.35         # the raster covers the canvas plus this all round
TICK_IN = (0.3, 0.46)           # corner ticks: cut along the canvas edge lines, this far out from the corner
REG_D_IN = 0.25                 # registration windows (circles)
REG_IN = ((0.9, 0.9), (10.1, 0.9))   # their centres on the canvas (from its top-left corner), every sheet
MIN_WINDOW_MM = 2.5             # no window narrower than this
MIN_LINE_MM = 4.0               # water lines are widened to at least this
TRAP_MM = 0.5                   # pink windows reach this far under the white (no blue gap if it shifts)
STRIP_MM = 2.5                  # blue line between overlapping bubbles
SPECK_MM2 = 60.0                # white pieces in the water smaller than this are specks
CRUMB_MM2 = 25.0                # windows smaller than this are dropped
SIMPLIFY_IN = 0.004             # Douglas-Peucker tolerance
SMOOTH_MM = 0.8                 # gaussian of the outlines

STAR_W_IN = 6.5                 # the middle star's width
MIN_STAR_TOP_IN = 0.75          # a star never comes closer to the top than this (it shrinks instead)
STAR_CLEAR_IN = 0.3             # sky between a star and the foam: the star is lowered until this is left
FOAM_TOP_IN = 8.5               # top of the middle bubble (foam and water: the lower ~40% of the canvas)

# paints (sRGB)
RM = RASTER_MARGIN_IN
SHEET_W_IN, SHEET_H_IN = PAGE_W_IN + 2 * SHEET_MARGIN_IN, PAGE_H_IN + 2 * SHEET_MARGIN_IN

SKY, WATER, STAR, WHITE, ACCENT = range(5)
NAMES = ["sky", "water", "star", "white", "accent"]
PAINT = {SKY: "#86CEFD", WATER: "#F994B4", STAR: "#FDC1D2", WHITE: "#FEFEFE", ACCENT: "#86CEFD"}
PAINT_NAMES = {SKY: "baby blue", WATER: "dark pink", STAR: "pale pink", WHITE: "white"}
CREAM = "#FDF4E3"
REF = {SKY: "#86CEFD", WATER: "#F994B4", STAR: "#FDC1D2", WHITE: "#FEFEFE", ACCENT: "#B0E0FC"}
VINYL = (232, 236, 228)


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- colours

def colour_clusters(rgb, k=6, sample=200000, seed=1):
    """k-means colour clusters of the picture: [(hex, fraction)], most common first."""
    Z = rgb.reshape(-1, 3).astype(np.float32)
    if len(Z) > sample:
        Z = Z[np.random.default_rng(seed).choice(len(Z), sample, replace=False)]
    cv2.setRNGSeed(seed)
    _, lab, cen = cv2.kmeans(Z, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.5),
                             4, cv2.KMEANS_PP_CENTERS)
    n = np.bincount(lab.ravel(), minlength=k) / len(Z)
    out = [("#%02X%02X%02X" % tuple(int(round(v)) for v in c), float(f)) for c, f in zip(cen, n)]
    return sorted(out, key=lambda t: -t[1])


def match_clusters(clusters):
    """Which cluster is which paint: {role: hex}, role in NAMES + 'cream'.
    Each reference colour takes its nearest cluster (cream: the gaps)."""
    refs = dict(REF)
    refs["cream"] = CREAM
    out = {}
    cand = [c for c, _ in clusters]
    for role, ref in sorted(refs.items(), key=lambda t: str(t[0])):
        r = np.array(hexrgb(ref), float)
        best = min(cand, key=lambda c: np.linalg.norm(np.array(hexrgb(c), float) - r))
        out[NAMES[role] if isinstance(role, int) else role] = best
    return out


def classify(rgb, centres):
    """Label image: nearest of the centres {label: (r,g,b)}; label -1 is the cream gap."""
    labs = sorted(centres)
    C = np.array([centres[k] for k in labs], float)
    d = ((rgb[:, :, None, :].astype(float) - C[None, None]) ** 2).sum(-1)
    return np.array(labs)[d.argmin(-1)]


def mode_filter(lab, labels, size=5):
    """Each pixel takes the most common label around it (drops the 1-2 px outlines)."""
    best, out = None, np.zeros(lab.shape, int)
    for k in labels:
        s = cv2.blur((lab == k).astype(np.float32), (size, size))
        if best is None:
            best, out[:] = s, k
        else:
            m = s > best
            out[m], best = k, np.maximum(best, s)
    return out


def panels(lab, cream=-1):
    """The three canvas boxes (x0, y0, x1, y1) in px, from the cream gaps."""
    nc = lab != cream
    cols = nc.mean(axis=0) > 0.5
    rows = nc.mean(axis=1) > 0.5
    runs = []
    x = 0
    while x < len(cols):
        if cols[x]:
            s = x
            while x < len(cols) and cols[x]:
                x += 1
            if x - s > 20:
                runs.append((s, x))
        x += 1
    ys = np.nonzero(rows)[0]
    if len(runs) != 3 or not len(ys):
        raise ValueError(f"expected three canvases side by side with cream gaps, found {len(runs)}")
    return [(a, int(ys[0]), b, int(ys[-1]) + 1) for a, b in runs]


# ---------------------------------------------------------------- geometry

def disc_kernel(d_px):
    d = max(int(round(d_px)), 1)
    if d % 2 == 0:
        d += 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))


def opening(mask, d_mm):
    k = disc_kernel(d_mm * PX_MM)
    return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, k).astype(bool)


def dilate(mask, d_mm):
    """Grow by d_mm on every side."""
    return cv2.dilate(mask.astype(np.uint8), disc_kernel(2 * d_mm * PX_MM)).astype(bool)


def ellipse_mask(shape, cx, cy, a, b, ang_deg=0.0, res=RES):
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    X = (xx + 0.5) / res - RM - cx           # canvas inches
    Y = (yy + 0.5) / res - RM - cy
    t = math.radians(ang_deg)
    u = X * math.cos(t) + Y * math.sin(t)
    v = -X * math.sin(t) + Y * math.cos(t)
    return (u / a) ** 2 + (v / b) ** 2 <= 1.0


@dataclass
class Bubble:
    cx: float
    cy: float
    a: float          # half width (in)
    b: float          # half height
    ang: float = 0.0  # degrees, y down: negative tilts the right side up
    z: int = 0        # higher is in front

    def chord_at_x(self, x):
        """(y_top, y_bottom) of the bubble's edge on the vertical line x, or None."""
        t = math.radians(self.ang)
        c, s = math.cos(t), math.sin(t)
        X = x - self.cx
        # (X c + Y s)^2/a^2 + (-X s + Y c)^2/b^2 = 1, quadratic in Y
        A = s * s / self.a ** 2 + c * c / self.b ** 2
        B = 2 * X * c * s / self.a ** 2 - 2 * X * s * c / self.b ** 2
        C = X * X * c * c / self.a ** 2 + X * X * s * s / self.b ** 2 - 1
        D = B * B - 4 * A * C
        if D < 0:
            return None
        r = math.sqrt(D)
        return (self.cy + (-B - r) / (2 * A), self.cy + (-B + r) / (2 * A))

    def masks(self, shape):
        """(bubble, shading crescent) masks.  The crescent is the inner part
        (the bubble shrunk to 85%) below a smile: an ellipse 0.9 the size,
        raised by 0.46 of the height."""
        full = ellipse_mask(shape, self.cx, self.cy, self.a, self.b, self.ang)
        inner = ellipse_mask(shape, self.cx, self.cy, 0.85 * self.a, 0.85 * self.b, self.ang)
        t = math.radians(self.ang)
        up = 0.46 * self.b
        sx, sy = self.cx + up * math.sin(t), self.cy - up * math.cos(t)
        smile = ellipse_mask(shape, sx, sy, 0.905 * self.a, 0.905 * self.b, self.ang)
        return full, inner & ~smile


@dataclass
class Design:
    """The recomposed layout (canvas inches).

    The foam: equal bubbles (half axes bub_a x bub_b) every `pitch` along one
    wave line across the three canvases, measured as if they touched (left
    canvas x 0-11, middle 11-22, right 22-33).  The line is highest in the
    middle (the middle bubble's top at foam_top) and drops by `drop` at the
    outer edges (a parabola); each bubble tilts with the line.  A bubble on a
    seam is drawn on both canvases, so the foam is continuous there."""
    page_w: float = PAGE_W_IN
    page_h: float = PAGE_H_IN
    foam_top: float = FOAM_TOP_IN
    star_w: float = STAR_W_IN
    bub_a: float = 1.5
    bub_b: float = 1.42
    pitch: float = 2.9
    drop: float = 0.6
    side_water_shift: float = -1.4    # the side canvases' traced water moves up this much (in), so the
                                      # picture's own (bigger, lower) side foam ends under the drawn bubbles

    @property
    def span(self):
        return 3 * self.page_w

    def line_y(self, X):
        """Centre height of the bubbles at wave position X (0..33)."""
        m = self.span / 2
        return self.foam_top + self.bub_b + self.drop * ((X - m) / m) ** 2

    def all_bubbles(self):
        m = self.span / 2
        n = int(m / self.pitch) + 2
        out = []
        for k in range(-n, n + 1):
            X = m + k * self.pitch
            slope = 2 * self.drop * (X - m) / m ** 2
            out.append((k, X, Bubble(X, self.line_y(X), self.bub_a, self.bub_b,
                                     math.degrees(math.atan(slope)), 100 - abs(k))))
        return out

    def bubbles(self, canvas):
        """The bubbles of one canvas ('left', 'middle', 'right'), in its own inches."""
        off = {"left": 0, "middle": 1, "right": 2}[canvas] * self.page_w
        out = []
        for _, X, b in self.all_bubbles():
            x = X - off
            if -RM - self.bub_a < x < self.page_w + RM + self.bub_a:
                out.append(Bubble(x, b.cy, b.a, b.b, b.ang, b.z))
        return out

    def middle_bubbles(self):
        return self.bubbles("middle")

    def left_bubbles(self):
        return self.bubbles("left")

    def edge_chord(self, canvas, x):
        """(top, bottom) of the foam on the vertical line x of a canvas."""
        cs = [b.chord_at_x(x) for b in self.bubbles(canvas)]
        cs = [c for c in cs if c]
        return (min(c[0] for c in cs), max(c[1] for c in cs)) if cs else None

    def seam(self):
        """(y_top, y_bottom) of the foam at the middle canvas's left edge (= the left canvas's right edge)."""
        return self.edge_chord("middle", 0.0)

    def centre_bottom(self):
        return self.line_y(self.span / 2) + self.bub_b


def paint_foam(lab, bubbles, res=RES):
    """Draw the bubbles into the label image, back to front, with a blue strip
    where a bubble overlaps one behind it.  Returns the foam mask."""
    shape = lab.shape
    foam = np.zeros(shape, bool)
    for bub in sorted(bubbles, key=lambda b: b.z):
        full, cres = bub.masks(shape)
        strip = dilate(full, STRIP_MM) & ~full & foam
        lab[strip] = ACCENT
        lab[full] = WHITE
        lab[cres] = ACCENT
        foam |= full
    return foam


# ---------------------------------------------------------------- recomposing

@dataclass
class VMap:
    """Mockup row (px) -> page inches: linear (scale s) down to the knee, then
    eased so the bottom ends at the page bottom with half the slope."""
    y_ft: float
    Y_ft: float
    s: float
    y_knee: float
    page_h: float
    ease: bool = True            # False: linear all the way (the canvas edge crops the bottom)

    def __post_init__(self):
        self.Y_knee = self.Y_ft + self.s * (self.y_knee - self.y_ft)
        self.T = (self.page_h - self.Y_knee) / (0.75 * self.s)
        self.q = self.s / (4 * self.T)
        self.y_end = self.y_knee + self.T

    def Y(self, y):
        y = np.asarray(y, float)
        lin = self.Y_ft + self.s * (y - self.y_ft)
        if not self.ease:
            return lin
        t = np.clip(y - self.y_knee, 0, self.T)
        eased = self.Y_knee + self.s * t - self.q * t * t
        past = np.clip(y - self.y_end, 0, None) * (self.s - 2 * self.q * self.T)   # on at the end slope
        return np.where(y <= self.y_knee, lin, eased + past)

    def y(self, Y):
        """Inverse (page inches -> mockup row)."""
        ys = np.linspace(self.y_ft - 2000, self.y_end + 2000, 40000)
        return np.interp(Y, self.Y(ys), ys)


def warp_labels(lab, box, vmap, design, labels=(SKY, WATER, WHITE, ACCENT), res=RES, mirror=False, shift=0.0):
    """The panel's labels on the page (H x W px at res), soft-resampled."""
    x0, y0, x1, y1 = box
    H, W = raster_shape(design, res)
    sx = design.page_w / (x1 - x0)
    X = (np.arange(W) + 0.5) / res - RM      # canvas inches
    Y = (np.arange(H) + 0.5) / res - RM
    mx = (x0 + X / sx - 0.5).astype(np.float32)
    if mirror:
        mx = (x1 - X / sx - 0.5).astype(np.float32)
    my = (vmap.y(Y - shift) - 0.5).astype(np.float32)
    # past the canvas's edges (the bleed): its edge column / bottom row carries on
    mx = np.clip(mx, x0 + 1.5, x1 - 2.5)
    my = np.clip(my, None, y1 - 6.5)
    MX, MY = np.meshgrid(mx, my)
    best = np.full((H, W), -1.0, np.float32)
    out = np.zeros((H, W), np.int32)
    for k in labels:
        m = cv2.GaussianBlur((lab == k).astype(np.float32), (0, 0), 0.7)
        r = cv2.remap(m, MX, MY, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        sel = r > best
        out[sel], best = k, np.where(sel, r, best)
    return out


def star_polygon(lab, box):
    """The star of a panel: the largest STAR piece's outline (px, panel coordinates)."""
    x0, y0, x1, y1 = box
    m = (lab[y0:y1, x0:x1] == STAR).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs:
        raise ValueError("no star found in a canvas")
    c = max(cs, key=cv2.contourArea)[:, 0, :].astype(float)
    return c


def raster_shape(design=None, res=RES):
    w, h = (design.page_w, design.page_h) if design else (PAGE_W_IN, PAGE_H_IN)
    return int(round((h + 2 * RM) * res)), int(round((w + 2 * RM) * res))


def px(v_in, res=RES):
    """Canvas inches -> raster pixel index."""
    return int(round((v_in + RM) * res))


def raster_poly(shape, pts_in, res=RES):
    """Fill of a polygon given in canvas inches."""
    m = np.zeros(shape, np.uint8)
    cv2.fillPoly(m, [np.round((np.asarray(pts_in) + RM) * res * 8).astype(np.int32)], 1,
                 lineType=cv2.LINE_8, shift=3)
    return m.astype(bool)


def skeleton(m):
    """One-pixel middle lines of a 0/1 mask (OpenCV contrib thinning, else morphological skeleton)."""
    if hasattr(cv2, "ximgproc"):
        return cv2.ximgproc.thinning(m.astype(np.uint8) * 255) > 0
    k = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    img, out = m.astype(np.uint8), np.zeros(m.shape, np.uint8)
    while img.any():
        er = cv2.erode(img, k)
        out |= img & ~cv2.dilate(er, k)
        img = er
    return out > 0


def thin_lines(white, min_mm=MIN_LINE_MM, res=RES):
    """The white line pieces narrower than min_mm: (skeleton mask of the thin
    parts, [(width_mm, length_mm, (x, y) in)]).  Width = twice the distance
    to the edge along the skeleton."""
    m = white.astype(np.uint8)
    dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
    skel = skeleton(m)
    thin = skel & (2 * dist / PX_MM < min_mm)
    n, comp, stats, cen = cv2.connectedComponentsWithStats(thin.astype(np.uint8), 8)
    out = []
    for i in range(1, n):
        sel = comp == i
        L = stats[i, cv2.CC_STAT_AREA] / PX_MM
        if L < 8:
            continue
        out.append((2 * float(np.median(dist[sel])) / PX_MM, L, (cen[i][0] / res, cen[i][1] / res)))
    return thin, out


@dataclass
class Canvas:
    name: str
    lab: np.ndarray                  # final labels (page px)
    foam: np.ndarray
    star: np.ndarray
    notes: list = field(default_factory=list)
    bubbles: list = field(default_factory=list)


def compose(mockup, design=None, log=print):
    """mockup path or RGB array -> (canvases {left, middle, right}, info)."""
    design = design or Design()
    rgb = np.array(Image.open(mockup).convert("RGB")) if not isinstance(mockup, np.ndarray) else mockup
    clusters = colour_clusters(rgb)
    roles = match_clusters(clusters)
    centres = {NAMES.index(r): hexrgb(h) for r, h in roles.items() if r != "cream"}
    centres[-1] = hexrgb(roles["cream"])
    raw = classify(rgb, centres)
    boxes = panels(raw)
    # cream inside a canvas (edge lines) takes the nearest canvas colour
    lab = mode_filter(raw, [-1, SKY, WATER, STAR, WHITE, ACCENT])
    info = {"clusters": clusters, "roles": roles, "boxes": boxes}
    L, M, R = boxes
    mid_w = M[2] - M[0]
    s = design.page_w / mid_w
    # the middle foam top: first row (from the top) with a wide run of white
    sub = lab[M[1]:M[3], M[0]:M[2]] == WHITE
    rows = np.nonzero(sub.sum(axis=1) > 0.04 * mid_w)[0]
    y_top = M[1] + int(rows[0])
    # the picture's middle bubble: its width a radius below its top; its bottom
    # (top + width) is put at the bottom of the drawn middle bubble, so the
    # water lines start under the new foam
    cx = (M[2] - M[0]) // 2
    # circle through the top of the bubble: half width h at depth d -> R = (h^2 + d^2) / 2d
    # (only the first rows: lower down the run joins the neighbours)
    est = []
    for dd in range(4, max(5, int(0.045 * mid_w))):
        r = int(rows[0]) + dd
        run = sub[r]
        if not run[cx]:
            continue
        a = b = cx
        while a > 0 and run[a - 1]:
            a -= 1
        while b < len(run) - 1 and run[b + 1]:
            b += 1
        h = (b - a + 1) / 2
        est.append((h * h + dd * dd) / (2 * dd))
    width = 2 * float(np.median(est))
    y_bot = y_top + width
    # better, when the picture has it: the bubble's white ring under its shading
    # crescent (white, accent, white down the middle column): the ring's bottom
    col = lab[y_top:M[3], M[0] + cx]
    runs, r0 = [], 0
    for i in range(1, len(col) + 1):
        if i == len(col) or col[i] != col[r0]:
            runs.append((int(col[r0]), r0, i))
            r0 = i
    seq = [(k, a0, a1) for k, a0, a1 in runs if a1 - a0 >= 2]
    if len(seq) >= 3 and [t[0] for t in seq[:3]] == [WHITE, ACCENT, WHITE] \
            and abs(seq[2][2] - width) < 0.15 * width:       # (not a water line running on below)
        y_bot = y_top + seq[2][2]
    vmap = VMap(y_ft=y_bot, Y_ft=design.centre_bottom(), s=s, y_knee=y_bot, page_h=design.page_h, ease=False)
    y_end = float(vmap.y(design.page_h))
    info["vmap"] = {"foam_top_px": y_top, "foam_bottom_px": y_bot, "end_px": round(y_end, 1),
                    "cropped_px": round(M[3] - y_end, 1),
                    "water_kept_in": round(design.page_h - design.centre_bottom(), 2),
                    "scale_in_per_px": round(s, 5)}
    water_lab = lab.copy()
    water_lab[(water_lab == STAR) | (water_lab == -1)] = SKY
    for x0, y0, x1, y1 in boxes:      # below a canvas: its last clean row, for the warp's overshoot
        water_lab[y1 - 4:, x0:x1] = water_lab[y1 - 5, x0:x1]

    # stars: one scale for all, the middle one design.star_w wide
    polys = [star_polygon(lab, b) for b in boxes]
    k = design.star_w / (polys[1][:, 0].max() - polys[1][:, 0].min())
    info["star_scale_in_per_px"] = k

    out = {}
    for name, box, poly, mirror in (("left", L, polys[0], False), ("middle", M, polys[1], False)):
        wl = warp_labels(water_lab, box, vmap, design, shift=0.0 if name == "middle" else design.side_water_shift)
        if name == "middle":       # symmetric: the left half mirrored
            half = wl.shape[1] // 2
            wl[:, wl.shape[1] - half:] = wl[:, :half][:, ::-1]
        bubbles = design.bubbles(name)
        cv = finish_canvas(name, wl, bubbles, poly, box, k, design, s)
        out[name] = cv
    # right = left mirrored
    lc = out["left"]
    out["right"] = Canvas("right", lc.lab[:, ::-1].copy(), lc.foam[:, ::-1].copy(), lc.star[:, ::-1].copy(),
                          ["mirror of the left canvas"],
                          [Bubble(design.page_w - b.cx, b.cy, b.a, b.b, -b.ang, b.z) for b in lc.bubbles])
    x0_, y0_, x1_, y1_ = lc.star_box
    out["right"].star_box = (design.page_w - x1_, y0_, design.page_w - x0_, y1_)
    info["seam_in"] = design.seam()
    info["outer_edge_in"] = design.edge_chord("left", 0.0)
    info["bubbles"] = {n: len([b for b in design.bubbles(n) if -b.a < b.cx < design.page_w + b.a])
                       for n in ("left", "middle")}
    info["mirror_iou"] = mirror_iou(lab, L, R)
    return out, info


def edge_span(foam, x_in):
    """(top, bottom) of the foam in the pixel column at canvas x (inches), canvas inches."""
    col = min(px(x_in), foam.shape[1] - 1)
    if x_in >= PAGE_W_IN - 1e-9:
        col = px(x_in) - 1
    ys = np.nonzero(foam[:, col])[0]
    if not len(ys):
        return None
    return (ys[0] / RES - RM, (ys[-1] + 1) / RES - RM)


def mirror_iou(lab, L, R):
    """How close the right canvas of the picture is to the mirrored left one (IoU of the non-sky)."""
    a = lab[L[1]:L[3], L[0]:L[2]] != SKY
    b = lab[R[1]:R[3], R[0]:R[2]] != SKY
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    a, b = a[:h, :w], cv2.resize(b[:, ::-1].astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)[:h, :w] > 0
    return float((a & b).sum() / max((a | b).sum(), 1))


def finish_canvas(name, wl, bubbles, poly, box, k, design, s):
    shape = wl.shape
    notes = []
    lab = wl.copy()
    # foam replaces the picture's foam: above the new foam's lower edge it is sky
    foam_only = np.zeros(shape, bool)
    for b in bubbles:
        foam_only |= ellipse_mask(shape, b.cx, b.cy, b.a, b.b, b.ang)
    rows = np.arange(shape[0])[:, None]
    has = foam_only.any(axis=0)
    low = np.where(has, shape[0] - 1 - np.argmax(foam_only[::-1], axis=0), -1)
    lab[(rows <= low[None, :]) & ~foam_only] = SKY
    # anything still white/accent above the water that touches only sky: drop it
    lab[:px(design.foam_top) - 2] = SKY

    # white specks and slivers in the water (highlights in the picture) take the colour around them
    white = (lab == WHITE) & ~foam_only
    # glints: white mostly surrounded by the accent band
    acc = cv2.blur((lab == ACCENT).astype(np.float32), (int(5 * PX_MM) | 1,) * 2)
    pink = cv2.blur((lab == WATER).astype(np.float32), (int(5 * PX_MM) | 1,) * 2)
    sliver = white & ((acc > 0.6) | ((acc > 0.25) & (pink < 0.12)))
    white &= ~sliver
    if sliver.any():
        other = np.where(sliver, -1, lab)
        lab[sliver] = mode_filter(other, [WATER, ACCENT], size=int(3 * PX_MM) | 1)[sliver]
    n, comp, stats, _ = cv2.connectedComponentsWithStats(white.astype(np.uint8), 8)
    small = np.isin(comp, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] < SPECK_MM2 * PX_MM ** 2])
    if small.any():
        other = np.where(small, -1, lab)
        lab[small] = mode_filter(other, [WATER, ACCENT], size=int(3 * PX_MM) | 1)[small]
        notes.append(f"{int((stats[1:, cv2.CC_STAT_AREA] < SPECK_MM2 * PX_MM ** 2).sum())} white specks in the "
                     "water dropped")

    # water lines: at least MIN_LINE_MM wide (a disc of that size rolled along each thin line)
    white = (lab == WHITE) & ~foam_only
    thin, pieces = thin_lines(white)
    pieces = [(w, L, (x - RM, y - RM)) for w, L, (x, y) in pieces]     # canvas inches
    pieces = [p for p in pieces if p[2][1] > design.foam_top]
    if pieces:
        grow = cv2.dilate(thin.astype(np.uint8), disc_kernel(MIN_LINE_MM * PX_MM + 1)).astype(bool)
        lab[grow & ~foam_only & ((lab == WATER) | (lab == ACCENT))] = WHITE
        notes.append(f"{len(pieces)} water line pieces {min(p[0] for p in pieces):.1f}-"
                     f"{max(p[0] for p in pieces):.1f} mm wide in the picture, widened to {MIN_LINE_MM:g} mm")
    info_widths = pieces

    # foam
    foam = paint_foam(lab, bubbles)

    # star: placed at one scale, then lowered until it nearly rides the foam
    P = poly - poly.min(axis=0)
    sw = P[:, 0].max() * k
    if name == "middle":
        cx = design.page_w / 2
    else:
        cx = (poly[:, 0].min() + poly[:, 0].max()) / 2 * design.page_w / (box[2] - box[0])
    pts = P * k + [cx - sw / 2, MIN_STAR_TOP_IN]
    star = raster_poly(shape, pts)
    clear = dilate(foam, STAR_CLEAR_IN * 25.4)
    shrunk = 0
    while (star & clear).any() and shrunk < 30:      # too big for the sky: a little smaller
        c = np.array([pts[:, 0].mean(), pts[:, 1].min()])
        pts = c + (pts - c) * 0.98
        shrunk += 1
        star = raster_poly(shape, pts)
    if shrunk:
        notes.append(f"star made {100 * (1 - 0.98 ** shrunk):.0f}% smaller to keep {STAR_CLEAR_IN} in of sky "
                     "above the foam")
    while True:
        nxt = raster_poly(shape, pts + [0, 0.02])
        if (nxt & clear).any() or pts[:, 1].max() + 0.02 > design.page_h:
            break
        pts, star = pts + [0, 0.02], nxt
    notes.append(f"star top {pts[:, 1].min():.2f} in from the top, {pts[:, 0].max() - pts[:, 0].min():.2f} in wide, "
                 f"{STAR_CLEAR_IN} in above the foam")
    star = smooth_bool(star)
    lab[star] = STAR
    cv = Canvas(name, lab, foam, star, notes, bubbles)
    cv.star_box = (pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())
    cv.thin_lines = info_widths
    return cv


def smooth_bool(mask, sigma_mm=SMOOTH_MM):
    from .trace import smooth_mask
    return smooth_mask(mask.astype(np.uint8), sigma_mm, px_per_mm=PX_MM).astype(bool)


# ---------------------------------------------------------------- stencils

def inner_rect(shape, res=RES):
    """Where windows may be: the canvas plus BLEED_IN all round (raster mask)."""
    m = np.zeros(shape, bool)
    b = int(round((RM - BLEED_IN) * res))
    m[b:shape[0] - b, b:shape[1] - b] = True
    return m


def canvas_rect(shape, res=RES):
    m = np.zeros(shape, bool)
    b = int(round(RM * res))
    m[b:shape[0] - b, b:shape[1] - b] = True
    return m


def crop_canvas(img, res=RES):
    b = int(round(RM * res))
    return img[b:img.shape[0] - b, b:img.shape[1] - b]


def stencil_windows(cv):
    """{'water': mask, 'stars': mask, 'foam': mask} of one canvas, plus notes."""
    lab = cv.lab
    inner = inner_rect(lab.shape)
    notes = []
    water = lab == WATER
    white = lab == WHITE
    # pink slivers too thin to cut go to the white when white is next to them
    keep = opening(water, MIN_WINDOW_MM + 0.2)
    lost = water & ~keep
    if lost.any():
        d_white = cv2.distanceTransform((~white).astype(np.uint8), cv2.DIST_L2, 5)
        d_other = cv2.distanceTransform((white | water).astype(np.uint8), cv2.DIST_L2, 5)
        to_white = lost & (d_white <= d_other)
        white = white | to_white
        notes.append(f"pink slivers under {MIN_WINDOW_MM} mm: {lost.sum() / PX_MM ** 2:.0f} mm2, "
                     f"{to_white.sum() / PX_MM ** 2:.0f} mm2 of it painted white with the lines")
    water = keep
    trap = dilate(water, TRAP_MM) & (white | water)
    wins = {
        "water": clean_window(trap & inner),
        "stars": clean_window(cv.star & inner),
        "foam": clean_window(white & inner),
    }
    return wins, notes


def clean_window(m):
    m = smooth_bool(m, 0.5) & inner_rect(m.shape)
    m = opening(m, MIN_WINDOW_MM + 0.2)
    # drop crumbs
    n, comp, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), 8)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < CRUMB_MM2 * PX_MM ** 2:
            m[comp == i] = False
    return m


def mask_paths(mask, res=RES):
    """Closed outlines of a raster mask, in sheet inches: outers and holes."""
    cs, hier = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    for i, c in enumerate(cs):
        if len(c) < 8:
            continue
        q = c[:, 0, :].astype(float) + 0.5
        q = smooth_closed(q, 0.35, step_mm=0.5, px_per_mm=PX_MM)
        q = cv2.approxPolyDP(q.astype(np.float32).reshape(-1, 1, 2), SIMPLIFY_IN * res, True)[:, 0, :]
        if len(q) >= 3:
            out.append([(float(x) / res + SHEET_MARGIN_IN - RM, float(y) / res + SHEET_MARGIN_IN - RM)
                        for x, y in q])
    return out


def circle_path(cx, cy, d, n=48):
    r = d / 2
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def reg_paths():
    """The registration circles, sheet inches."""
    m = SHEET_MARGIN_IN
    return [circle_path(x + m, y + m, REG_D_IN) for x, y in REG_IN]


def tick_paths(w=PAGE_W_IN, h=PAGE_H_IN):
    """Eight short open cuts on the canvas edge lines, outside each corner (sheet inches):
    the canvas edges line up with them."""
    m = SHEET_MARGIN_IN
    a, b = TICK_IN
    out = []
    for cx, sx in ((m, -1), (m + w, 1)):
        for cy, sy in ((m, -1), (m + h, 1)):
            out.append([(cx, cy + sy * a), (cx, cy + sy * b)])     # on the vertical edge line
            out.append([(cx + sx * a, cy), (cx + sx * b, cy)])     # on the horizontal edge line
    return out


def sheet_path(w=SHEET_W_IN, h=SHEET_H_IN):
    return [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]


def cut_svg(windows, title=""):
    """Windows, registration circles, corner ticks (open), then the sheet outline (cut last)."""
    f = lambda v: f"{v:.4f}"
    w, h = SHEET_W_IN, SHEET_H_IN
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}in" height="{h:g}in" viewBox="0 0 {w:g} {h:g}">',
           f"<!-- painting stencil {title}: {PAGE_W_IN:g} x {PAGE_H_IN:g} in canvas centred on the sheet "
           f"({SHEET_MARGIN_IN:g} in round it); windows, 2 registration windows, corner ticks, sheet outline -->"]
    for group, paths, closed in (("windows", windows, True), ("registration", reg_paths(), True),
                                 ("ticks", tick_paths(), False), ("sheet", [sheet_path()], True)):
        out.append(f'<g id="{group}">')
        for p in paths:
            out.append('<path fill="none" stroke="red" stroke-width="0.01" d="M'
                       + " L".join(f"{f(x)},{f(y)}" for x, y in p) + (' Z"/>' if closed else '"/>'))
        out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def svg_groups(text):
    """{group id: [paths]} of a cut.svg written by cut_svg (for checks and tests)."""
    import re
    out = {}
    for g, body in re.findall(r'<g id="(\w+)">(.*?)</g>', text, re.S):
        paths = []
        for d in re.findall(r'd="M([^"]*)"', body):
            d = d[:-2] if d.endswith(" Z") else d
            paths.append([tuple(float(v) for v in pt.split(",")) for pt in d.split(" L")])
        out[g] = paths
    return out


def fill_paths(paths, shape, res=RES):
    """Even-odd fill of closed paths (sheet inches) -> raster mask."""
    m = np.zeros(shape, np.uint8)
    for p in paths:
        t = np.zeros(shape, np.uint8)
        q = np.asarray(p) - SHEET_MARGIN_IN + RM
        cv2.fillPoly(t, [np.round(q * res * 8).astype(np.int32)], 1, shift=3)
        m ^= t
    return m.astype(bool)


def thin_area_mm2(mask, d_mm=MIN_WINDOW_MM):
    """Area (mm2) of the mask not reached by a disc of d_mm wholly inside it, per piece: [(area, (x,y) in)]."""
    keep = opening(mask, d_mm)
    lost = mask & ~keep
    n, comp, stats, cen = cv2.connectedComponentsWithStats(lost.astype(np.uint8), 8)
    return [(stats[i, cv2.CC_STAT_AREA] / PX_MM ** 2, (cen[i][0] / RES - RM, cen[i][1] / RES - RM))
            for i in range(1, n)]


# ---------------------------------------------------------------- pictures

def colour_image(lab, accent=None):
    pal = dict(PAINT)
    if accent:
        pal[ACCENT] = accent
    img = np.zeros(lab.shape + (3,), np.uint8)
    for k, h in pal.items():
        img[lab == k] = hexrgb(h)
    return img


def render_canvas(cv, scale=0.5, accent=None):
    """The finished canvas (from the cut windows, cropped to the canvas)."""
    img = Image.fromarray(crop_canvas(colour_image(state_after(cv, 3), accent)))
    w, h = img.size
    return img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


LAYERS = [(1, "water", WATER), (2, "stars", STAR), (3, "foam", WHITE)]


def state_after(cv, step):
    """Labels of the canvas as painted after stencil `step` (0 = base coat),
    from the cut windows (cv.win, filled from the cut paths)."""
    lab = np.full(cv.lab.shape, SKY)
    for num, _, k in LAYERS[:step]:
        lab[cv.win[num]] = k
    return lab


def stencil_preview(cv, step, scale=0.25):
    """Two panels: the 12 x 15 in sheet laid on the canvas (vinyl, windows
    showing the paint going on, cut lines red, the canvas edge dashed), and the
    canvas after this step."""
    from crafts.common import font
    colour = LAYERS[step - 1][2]
    win_mask = cv.win[step]
    under = colour_image(state_after(cv, step - 1))
    off = ~canvas_rect(win_mask.shape)
    under[off] = (205, 205, 205)                 # beyond the canvas edge (its sides)
    sheet = under.copy()
    vin = np.array(VINYL, float)
    cover = ~win_mask
    sheet[cover] = (0.22 * sheet[cover] + 0.78 * vin).astype(np.uint8)
    sheet[win_mask] = hexrgb(PAINT[colour])
    pad = int(round((SHEET_MARGIN_IN - RM) * RES))
    sheet = np.pad(sheet, ((pad, pad), (pad, pad), (0, 0)), constant_values=0)
    sheet[:pad], sheet[-pad:], sheet[:, :pad], sheet[:, -pad:] = (VINYL,) * 4
    H, W = sheet.shape[:2]
    a = Image.fromarray(sheet).resize((int(W * scale), int(H * scale)), Image.LANCZOS)
    d = ImageDraw.Draw(a)
    k = RES * scale
    m = SHEET_MARGIN_IN
    x0, y0, x1, y1 = m * k, m * k, (m + PAGE_W_IN) * k, (m + PAGE_H_IN) * k
    for (p0, p1) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        n = int(math.dist(p0, p1) // 8)
        for i in range(0, n, 2):
            t0, t1 = i / n, min((i + 1) / n, 1)
            d.line([(p0[0] + (p1[0] - p0[0]) * t0, p0[1] + (p1[1] - p0[1]) * t0),
                    (p0[0] + (p1[0] - p0[0]) * t1, p0[1] + (p1[1] - p0[1]) * t1)], fill=(60, 60, 60), width=1)
    for p in cv.paths[step] + reg_paths() + [sheet_path()]:
        pts = [(x * k, y * k) for x, y in p]
        d.line(pts + [pts[0]], fill=(220, 0, 0), width=1)
    for p in tick_paths():
        d.line([(x * k, y * k) for x, y in p], fill=(220, 0, 0), width=2)
    after = Image.fromarray(crop_canvas(colour_image(state_after(cv, step))))
    after = after.resize((int(after.width * scale), int(after.height * scale)), Image.LANCZOS)
    gap, top = 24, 40
    out = Image.new("RGB", (a.width + after.width + gap * 3, a.height + top + 24), "white")
    out.paste(a, (gap, top))
    out.paste(after, (2 * gap + a.width, top + int(m * k)))
    d = ImageDraw.Draw(out)
    f = font("sans", 17)
    d.text((gap, 10), f"{cv.name.title()} {step}: {PAINT_NAMES[colour]} through the windows "
           f"(sheet {SHEET_W_IN:g} x {SHEET_H_IN:g} in)", font=f, fill=(30, 30, 30))
    d.text((2 * gap + a.width, 10), "The canvas after this step", font=f, fill=(30, 30, 30))
    return out


def triptych(canvases, gap_in=1.0, scale=0.25, seam=None, outer=None):
    """The three canvases side by side, gap_in apart, with the foam heights at the edges marked."""
    from crafts.common import font
    ims = [Image.fromarray(crop_canvas(colour_image(state_after(canvases[n], 3)))) for n in ("left", "middle", "right")]
    W, H = ims[0].size
    w, h = int(W * scale), int(H * scale)
    g = int(gap_in * RES * scale)
    pad = 30
    out = Image.new("RGB", (3 * w + 2 * g + 2 * pad, h + 2 * pad + 30), "white")
    for i, im in enumerate(ims):
        out.paste(im.resize((w, h), Image.LANCZOS), (pad + i * (w + g), pad))
    d = ImageDraw.Draw(out)
    k = RES * scale
    if seam:
        for yv in seam:
            y = pad + yv * k
            d.line([(pad + w - 30, y), (pad + 2 * w + 2 * g + 30, y)], fill=(40, 40, 40), width=1)
            d.text((pad + w + 2, y - 16), f"{yv:.2f} in", font=font("sans", 12), fill=(40, 40, 40))
    d.text((pad, h + pad + 6), f"Foam continuity: the foam meets the same heights at the inner edges "
           f"({seam[0]:.2f} in and {seam[1]:.2f} in from the top); canvases {gap_in:g} in apart.",
           font=font("sans", 15), fill=(30, 30, 30))
    return out


# ---------------------------------------------------------------- project

STEPS = [
    "Paint order: base coat of baby blue on the whole canvas and its sides first (no stencil), let it dry fully.",
    "Load vinyl at least 13 in wide (the sheet is 12 x 15 in), set the panel origin at its top-left corner; "
    "cut at true size.",
    "Weed the windows and the two small registration circles. Leave the islands.",
    "Transfer tape over the whole sheet; line the canvas edges up with the 8 corner ticks, burnish, peel the tape.",
    "Seal the window edges with a thin coat of the colour underneath, then paint this stencil's colour.",
    "Peel when the last coat is touch dry (about 15-30 minutes).",
]


def stencil_steps(step, colour_name):
    first = step == 1
    return [
        "Cut on low-tack stencil vinyl, true size (vinyl page: no marks); the sheet is 12 x 15 in, outline cut last.",
        "Weed the windows and the two small registration circles; leave every island (the crescents) on the backing.",
        "Transfer tape over the whole sheet; set the canvas face up and lay the sheet so the canvas edges run "
        "along the corner ticks (the windows run 1/4 in past the edges: fold that margin down the sides).",
        ("Through the registration circles, make a light pencil dot on the canvas." if first else
         "Check that the two pencil dots show through the registration circles; adjust before burnishing."),
        "Seal: a thin coat of the colour underneath along the window edges; let it dry.",
        f"Paint {colour_name} in 2-3 thin coats, carrying it over the canvas edge; peel when touch dry.",
    ]


def write_project(mockup, folder, name="Canvases: stars on waves", design=None, log=print):
    """Compose, cut the stencils, and write the vinyl project into folder."""
    design = design or Design()
    canvases, info = compose(mockup, design, log=log)
    folder = Path(folder)
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "pages").mkdir(parents=True)
    pages, report = [], {"canvases": {}}
    left_svgs = {}
    for cname in ("left", "middle", "right"):
        cv = canvases[cname]
        cv.win, cv.paths, cv.svg = {}, {}, {}
        wins, wnotes = ({}, []) if cname == "right" else stencil_windows(cv)
        cv.notes += wnotes
        for num, lname, colour in LAYERS:
            if cname == "right":
                text = mirror_svg(left_svgs[lname])
                paths = svg_groups(text)["windows"]
            else:
                paths = mask_paths(wins[lname])
                text = cut_svg(paths, f"{cname}-{num}-{lname}")
                if cname == "left":
                    left_svgs[lname] = text
            cv.svg[num], cv.paths[num] = text, paths
            cv.win[num] = fill_paths(paths, cv.lab.shape)
        report["canvases"][cname] = {
            "notes": cv.notes,
            "thin_lines": [{"width_mm": round(w, 1), "length_mm": round(L), "at_in": [round(x, 2), round(y, 2)]}
                           for w, L, (x, y) in getattr(cv, "thin_lines", [])]}
        render_canvas(cv, 0.5).save(folder / f"canvas-{cname}.png")
        for num, lname, colour in LAYERS:
            pid = f"{cname}-{num}-{lname}"
            d = folder / "pages" / pid
            d.mkdir(parents=True)
            (d / "cut.svg").write_text(cv.svg[num])
            stencil_preview(cv, num).save(d / "preview.png")
            paths = cv.paths[num]
            islands = count_islands(paths)
            desc = (f"{cname.title()} canvas, stencil {num} of 3: {PAINT_NAMES[colour]} ({PAINT[colour]}). "
                    f"{SHEET_W_IN:g} x {SHEET_H_IN:g} in sheet (canvas centred), {len(paths)} window outline{'s' if len(paths) != 1 else ''}"
                    + (f", {islands} islands (keep them: transfer tape)" if islands else "")
                    + (". Mirror of the left canvas's stencil." if cname == "right" else "."))
            pages.append({"id": pid, "title": f"{cname.title()} {num}: {lname}", "description": desc,
                          "paper": "vinyl", "cut": f"pages/{pid}/cut.svg", "preview": f"pages/{pid}/preview.png",
                          "stickers": len(paths), "steps": stencil_steps(num, PAINT_NAMES[colour]),
                          "group": cname, "group_title": f"{cname.title()} canvas"})
    triptych(canvases, seam=info["seam_in"]).save(folder / "canvas-foam-continuity.png")
    inst = instructions(canvases, info, design)
    inst[0].save(folder / "instructions.pdf", "PDF", resolution=150.0, save_all=True, append_images=inst[1:])
    notes = notes_text(info, report, design)
    job = {"name": name, "created": datetime.datetime.now().replace(microsecond=0).isoformat(),
           "page": f"{SHEET_W_IN:g}x{SHEET_H_IN:g}in", "labels": "none", "paper": "vinyl",
           "description": ("Painting stencils for three 11 x 14 in canvases (portrait), cut from low-tack vinyl: "
                           "base coat baby blue, then per canvas stencil 1 water (dark pink), 2 stars (pale pink), "
                           "3 foam (white). instructions.pdf has the order, colours and alignment."),
           "notes": notes, "instructions": "instructions.pdf", "preview": "canvas-foam-continuity.png",
           "steps": STEPS, "pages": pages}
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    (folder / "report.json").write_text(json.dumps(
        {"clusters": info["clusters"], "roles": info["roles"], "vmap": info["vmap"],
         "seam_in": info["seam_in"], "outer_edge_in": info["outer_edge_in"], "bubbles": info["bubbles"],
         "design": {k: v for k, v in vars(design).items()},
         "mirror_iou": info["mirror_iou"], **report}, indent=2) + "\n")
    log(f"{folder}  ({len(pages)} pages)")
    return folder, canvases, info, report


def mirror_svg(text):
    g = svg_groups(text)
    wins = [[(SHEET_W_IN - x, y) for x, y in p[::-1]] for p in g["windows"]]
    return cut_svg(wins, "mirrored")


def count_islands(paths):
    """Paths inside another path (vinyl islands inside a window)."""
    n = 0
    for i, p in enumerate(paths):
        x, y = p[0]
        for j, q in enumerate(paths):
            if i != j and point_in(q, x, y):
                n += 1
                break
    return n


def point_in(poly, x, y):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def notes_text(info, report, design):
    t, b = info["seam_in"]
    o = info["outer_edge_in"]
    lines = [f"Foam: equal bubbles ({2 * design.bub_a:.1f} x {2 * design.bub_b:.1f} in) every {design.pitch:g} in "
             "along one wave line across the three canvases. Foam at the inner edges (side canvas edge = middle "
             f"canvas edge): top {t:.2f} in, bottom {b:.2f} in from the top of the canvas."]
    if o:
        lines.append(f"Foam at the outer edges of the side canvases: {o[0]:.2f}-{o[1]:.2f} in.")
    for c, r in report["canvases"].items():
        for n in r["notes"]:
            lines.append(f"{c}: {n}")
    lines.append(f"Sheets are {SHEET_W_IN:g} x {SHEET_H_IN:g} in with the canvas centred; windows run to the "
                 f"canvas edge and {BLEED_IN:g} in past it; 8 corner ticks mark the canvas edges.")
    return " ".join(lines)


def instructions(canvases, info, design):
    """Pages (PIL images, letter at 150 dpi) of instructions.pdf."""
    from crafts.instructions import Sheet, W, M
    from crafts.common import font
    pages = []
    s = Sheet("Stars on waves: painting the three canvases",
              "Three 11 x 14 in canvases (portrait): three stars surfing a wave that crashes toward you. Paint a "
              "base coat, then three vinyl stencils per canvas, in this order. The right canvas is the mirror of "
              "the left one.")
    tw = (W - 2 * M - 40) // 3
    row = Image.new("RGB", (W - 2 * M, int(tw * design.page_h / design.page_w) + 2), "white")
    for i, n in enumerate(("left", "middle", "right")):
        im = render_canvas(canvases[n], 1.0)
        im = im.resize((tw, int(tw * im.height / im.width)), Image.LANCZOS)
        row.paste(im, (i * (tw + 20), 0))
    s.img.paste(row, (M, s.y))
    s.y += row.height + 10
    d = s.d
    f = font("sans", 20)
    d.text((M, s.y), "Paints (4):", font=font("bold", 21), fill=(30, 30, 30))
    s.y += 30
    for k in (SKY, WATER, STAR, WHITE):
        d.rectangle([M, s.y, M + 60, s.y + 34], fill=PAINT[k], outline=(90, 90, 90))
        use = {SKY: "base coat over the whole canvas; also the bands and bubble shading (left uncovered)",
               WATER: "stencil 1: the water", STAR: "stencil 2: the stars",
               WHITE: "stencil 3: the foam bubbles and the water lines"}[k]
        d.text((M + 75, s.y + 6), f"{PAINT_NAMES[k]} {PAINT[k]}: {use}", font=f, fill=(30, 30, 30))
        s.y += 44
    s.y += 6
    s.note("Mix the paints to match the chips on screen or a print; a canvas already painted another blue "
           "(brighter than #86CEFD) gets one or two coats of baby blue first, so the bands and shading match the sky.")
    pages.append(s.done())

    s = Sheet("Order and technique", "Per canvas: stencil 1 water, 2 stars, 3 foam. Let each colour dry before "
              "the next stencil goes on.")
    for t in [
        "**Base coat.** Baby blue over the whole canvas and its sides, 2 coats. Dry overnight (the vinyl lifts "
        "fresh paint).",
        "**Cut and weed.** Cut each page on low-tack stencil vinyl at least 13 in wide (vinyl page in vevor-pnc: "
        "true size, no marks; the 12 x 15 in sheet outline is part of the cut). Weed the windows and the two small "
        "circles. Leave the islands (the shading crescents inside the bubbles) on the backing.",
        "**Transfer and line up.** Transfer tape over the whole sheet, so the islands stay in place. Lift it, lay "
        "it on the canvas so the canvas edges run along the 8 short corner ticks (two at each corner, on the "
        "edge lines), smooth from the middle out, peel the tape. The 1/2 in margin folds down the canvas sides; "
        "the windows reach 1/4 in past the edge, so the paint carries over it.",
        "**Pencil dots.** With stencil 1 on, make a light pencil dot through each registration circle. Stencils "
        "2 and 3 go on with the dots centred in their circles. At the end, dab blue over the dots.",
        "**Seal the edges.** Burnish every window edge, then brush a thin coat of the colour underneath over "
        "the edges and let it dry: any bleed is then the same colour, and the edge stays crisp. Stencils 1 and "
        "2: baby blue. Stencil 3: its edges sit on blue and on pink, so dab blue where the edge is on blue and "
        "pink where it is on pink (or use clear matte medium everywhere).",
        "**Paint.** 2-3 thin coats with a sponge or stencil brush, dabbing, not brushing under the edge.",
        "**Peel.** Peel when the last coat is touch dry but not hard (15-30 minutes for acrylic), "
        "pulling back low and slowly. Let it dry fully before the next stencil.",
        "**Sides.** After the last stencil, carry the colours on round the canvas sides by hand if you like "
        "(the stencils already took them 1/4 in over the edge).",
    ]:
        s.step(t)
    t, b = info["seam_in"]
    s.note(f"Foam heights at the inner edges: {t:.2f} in and {b:.2f} in from the top on both canvases, so "
           "the wave continues across when they hang side by side.")
    pages.append(s.done())

    s = Sheet("Step by step, per canvas", "Left to right: after stencil 1 (water), 2 (stars), 3 (foam). "
              "Pencil dots: through the two small circles near the top corners.")
    cw = (W - 2 * M - 60) // 4
    ch = int(cw * design.page_h / design.page_w)
    f = font("sans", 17)
    for n in ("left", "middle", "right"):
        cv = canvases[n]
        s.d.text((M, s.y), f"{n.title()} canvas" + (" (mirror of the left)" if n == "right" else ""),
                 font=font("bold", 19), fill=(30, 30, 30))
        s.y += 26
        for i in range(3):
            lab = state_after(cv, i + 1)
            im = Image.fromarray(crop_canvas(colour_image(lab))).resize((cw, ch), Image.LANCZOS)
            x = M + i * (cw + 20)
            s.img.paste(im, (x, s.y))
            if i < 3:
                d2 = ImageDraw.Draw(s.img)
                for cx_, cy_ in REG_IN:
                    r = REG_D_IN / 2 * cw / design.page_w
                    px, py = x + cx_ * cw / design.page_w, s.y + cy_ * ch / design.page_h
                    d2.ellipse([px - r - 1, py - r - 1, px + r + 1, py + r + 1], outline=(220, 0, 0))
            s.d.text((x, s.y + ch + 3), ["1 water", "2 stars", "3 foam"][i], font=f, fill=(90, 90, 90))
        s.y += ch + 34
    pages.append(s.done())
    return pages


def demo_mockup(w=1536, h=1024, ss=2):
    """A drawn stand-in for the mockup (for tests and docs, never a user's picture):
    three canvases with cream gaps, a star each, a foam row of bubbles with
    shading crescents, pink water with white lines and accent bands.  The
    right canvas is the left one mirrored."""
    W, H = w * ss, h * ss
    im = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(im)
    P = lambda v: v * ss
    sky, pink, star, white, acc = (hexrgb(REF[k]) for k in (SKY, WATER, STAR, WHITE, ACCENT))
    boxes = [(17, 67, 508, 953), (517, 67, 1020, 953)]

    def star_poly(cx, cy, r, rot):
        pts = []
        for i in range(10):
            rr = r if i % 2 == 0 else 0.48 * r
            a = math.radians(rot - 90 + 36 * i)
            pts.append((P(cx + rr * math.cos(a)), P(cy + rr * math.sin(a))))
        return pts

    def bubble(cx, cy, a, b, ring=0.15):
        d.ellipse([P(cx - a), P(cy - b), P(cx + a), P(cy + b)], fill=white)
        ia, ib = (1 - ring) * a, (1 - ring) * b
        crescent = Image.new("L", (W, H), 0)
        dc = ImageDraw.Draw(crescent)
        dc.ellipse([P(cx - ia), P(cy - ib), P(cx + ia), P(cy + ib)], fill=255)
        up = 0.46 * b
        dc.ellipse([P(cx - 0.9 * a), P(cy - up - 0.9 * b), P(cx + 0.9 * a), P(cy - up + 0.9 * b)], fill=0)
        im.paste(acc, mask=crescent)

    # middle
    x0, y0, x1, y1 = boxes[1]
    d.rectangle([P(x0), P(y0), P(x1), P(y1)], fill=sky)
    d.polygon(star_poly(768, 270, 200, 0), fill=star)
    d.rectangle([P(x0), P(540), P(x1), P(y1)], fill=pink)
    for sgn in (-1, 1):
        for k, xb in enumerate((690, 610, 540)):
            xs = 768 + sgn * (768 - xb)
            pts = [(P(xs + (768 - xs) * t * t), P(585 + (y1 - 585) * t)) for t in np.linspace(0, 1, 40)]
            d.line(pts, fill=white, width=P(5))
        d.polygon([(P(768 + sgn * 40), P(600)), (P(768 + sgn * 70), P(600)), (P(768 + sgn * 46), P(720))], fill=acc)
    d.line([(P(768), P(585)), (P(768), P(y1))], fill=white, width=P(3))
    for cx, cy, r in ((555, 532, 58), (982, 532, 58), (653, 512, 55), (887, 512, 55), (768, 512, 72)):
        bubble(cx, cy, r, r)
    d.rectangle([P(0), P(0), P(x0 - 1), P(H)], fill=CREAM)
    d.rectangle([P(x1 + 1), P(0), P(W), P(H)], fill=CREAM)
    # left
    x0, y0, x1, y1 = boxes[0]
    d.rectangle([P(x0), P(y0), P(x1), P(y1)], fill=sky)
    d.polygon(star_poly(270, 340, 200, -20), fill=star)
    d.rectangle([P(x0), P(600), P(x1), P(y1)], fill=pink)
    for cx, cy, r, wdt, col in ((120, 1000, 260, 6, white), (330, 1050, 380, 6, white), (200, 1020, 330, 14, acc)):
        d.arc([P(cx - r), P(cy - r), P(cx + r), P(cy + r)], 180, 360, fill=col, width=P(wdt))
    for cx, cy, a, b in ((80, 640, 95, 80), (250, 600, 95, 82), (420, 565, 90, 78)):
        bubble(cx, cy, a, b)
    d.rectangle([P(x1 + 1), P(0), P(516), P(H)], fill=CREAM)
    d.rectangle([P(0), P(0), P(x0 - 1), P(H)], fill=CREAM)
    left = im.crop((P(x0), 0, P(x1 + 1), H)).transpose(Image.FLIP_LEFT_RIGHT)
    im.paste(left, (P(1028), 0))
    d.rectangle([P(0), P(0), P(W), P(y0 - 1)], fill=CREAM)
    d.rectangle([P(0), P(y1 + 1), P(W), P(H)], fill=CREAM)
    return np.array(im.resize((w, h), Image.LANCZOS))


def make(mockup, name="Canvases: stars on waves", slug="canvases-stars-on-waves", jobs_dir=None, date=None,
         overwrite=False, log=print):
    folder = J.jobs_dir(jobs_dir) / f"{date or datetime.date.today().isoformat()}-{slug}"
    if folder.exists() and not overwrite:
        raise FileExistsError(f"{folder} exists (use --overwrite, or --slug for a new job)")
    return write_project(mockup, folder, name, log=log)
