"""Large 3D paper letters from any font as a multi-page print-and-cut project.

A word is laid out at its true proportions (one scale for the whole word: the tallest part,
descenders included, is the requested height), thin parts are thickened or trimmed at the final
size (thinfeat.py), and each distinct glyph becomes a page group: a front face, its mirror image
as the back, a wall strip that follows every contour (cut into segments that fit a sheet) and
cross-section ribs.  Faces are nested on 80 lb sheets, walls and ribs on 100 lb sheets, each with
the four registration marks.  Only the outline is cut (red); folds and scores are printed (green).
The geometry is in letterparts.py, the outlines in fontglyphs.py (a .ttf/.otf, or the bundled
Poppins Bold polylines); this module scales, nests, draws, checks the sheets and writes the job.
"""

import json
import math
import re
import datetime as _dt
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import duplex as dx
from . import flatbase as fbase
from . import fontglyphs as fg
from . import instructions as ins
from . import letterparts as lp
from . import pattern as pat
from . import thinfeat
from .common import (PERFORATION_STEP, CUT_MAX_Y_IN, DPI, MARK_CLEAR_IN, MARKS_IN, PAGE_IN, CutSheet, draw_crosshairs,
                     font, jobs_dir, new_page, preview, save_pdf)

PAPER = "cardstock-65lb"           # legacy single paper (build_project(paper=...))
FACE_PAPER = "cardstock-80lb"      # front and back faces
WALL_PAPER = "cardstock-100lb"     # wall strips and ribs: the structure
DEFAULT_DEPTH = 1.5
DEFAULT_MIN_FEATURE_MM = 7.0
DEFAULT_TABS = "v"                 # face flaps on straight runs + V-cut teeth on curves; "classic" = the old tabs
REGION = (0.35, 0.35, PAGE_IN[0] - 0.35, CUT_MAX_Y_IN)    # cut paths stay inside (x0, y0, x1, y1); 0.35 in as the sticker sheets
CELL = 0.04                  # nesting grid, inches
GAP_CELLS = 2                # 2 cells = 2 mm between neighbouring pieces
MIN_GAP_IN = 1.5 / 25.4      # checked on the exact geometry
GREEN = (0, 150, 0)
INK = (40, 40, 40)
PROJECT_NAME = "3D paper letters"


class LayoutError(ValueError):
    pass


# ------------------------------------------------------------------ placing pieces

@dataclass
class Placed:
    piece: lp.Piece
    rot: int            # 0 or 90 (clockwise on the page)
    tx: float           # page position of the rotated bounding box's top-left corner
    ty: float

    def xf(self, p):
        x0, y0, x1, y1 = self.piece.bbox()
        if self.rot == 0:
            return (p[0] - x0 + self.tx, p[1] - y0 + self.ty)
        return (p[1] - y0 + self.tx, (x1 - p[0]) + self.ty)

    def cuts(self):
        return [[self.xf(p) for p in c] for c in self.piece.cuts]

    def extra_angle(self):
        return 90.0 if self.rot else 0.0

    def size(self):
        w, h = self.piece.size()
        return (w, h) if self.rot == 0 else (h, w)


@dataclass
class Sheet:
    placed: list = field(default_factory=list)

    def __post_init__(self):
        self.G = GAP_CELLS
        self.gw = math.ceil(PAGE_IN[0] / CELL) + self.G + 3
        self.gh = math.ceil(PAGE_IN[1] / CELL) + self.G + 3
        self.occ = np.zeros((self.gh, self.gw), np.uint8)
        for mx, my in MARKS_IN:
            cv2.circle(self.occ, (int(round(mx / CELL)), int(round(my / CELL))),
                       math.ceil((MARK_CLEAR_IN + 0.04) / CELL) + 1, 1, -1)

    def try_place(self, piece, rots=(0, 90)):
        best = None
        for rot in rots:
            cover, kern = _raster(piece, rot, self.G)
            hh, ww = cover.shape
            fh, fw = kern.shape
            bad = cv2.filter2D(self.occ.astype(np.float32), -1, kern.astype(np.float32), anchor=(0, 0),
                               borderType=cv2.BORDER_CONSTANT)
            gx0 = math.ceil(REGION[0] / CELL) - self.G
            gy0 = math.ceil(REGION[1] / CELL) - self.G
            gx1 = math.floor(REGION[2] / CELL) - ww - self.G
            gy1 = math.floor(REGION[3] / CELL) - hh - self.G
            if gx1 < gx0 or gy1 < gy0:
                continue
            ok = np.zeros(bad.shape, bool)
            ok[gy0:gy1 + 1, gx0:gx1 + 1] = bad[gy0:gy1 + 1, gx0:gx1 + 1] < 0.5
            ys, xs = np.nonzero(ok)
            if not len(ys):
                continue
            k = int(np.lexsort((xs, ys + hh))[0])      # lowest bottom edge, then leftmost
            cand = (int(ys[k]) + hh, int(xs[k]), rot, int(ys[k]), cover)
            if best is None or cand[:2] < best[:2]:
                best = cand
        if best is None:
            return None
        _, gx, rot, gy, cover = best
        hh, ww = cover.shape
        self.occ[gy + self.G:gy + self.G + hh, gx + self.G:gx + self.G + ww] |= cover
        pl = Placed(piece, rot, (gx + self.G) * CELL, (gy + self.G) * CELL)
        self.placed.append(pl)
        return pl


def _raster(piece, rot, G):
    cache = piece.__dict__.setdefault("_rcache", {}) if hasattr(piece, "__dict__") and isinstance(piece, lp.Piece) else {}
    key = (rot, G)
    if key in cache:
        return cache[key]
    x0, y0, x1, y1 = piece.bbox()
    w, h = x1 - x0, y1 - y0
    pts = piece.cuts[0]
    if rot == 0:
        q = [(x - x0, y - y0) for x, y in pts]
        W, H = w, h
    else:
        q = [(y - y0, x1 - x) for x, y in pts]
        W, H = h, w
    ww, hh = math.ceil(W / CELL) + 1, math.ceil(H / CELL) + 1
    S = 4
    canvas = np.zeros((hh * S, ww * S), np.uint8)
    a = np.array([[round(x / CELL * S), round(y / CELL * S)] for x, y in q], np.int32)
    cv2.fillPoly(canvas, [a], 1)
    cv2.polylines(canvas, [a], True, 1, thickness=S)
    cover = canvas.reshape(hh, S, ww, S).max(axis=(1, 3)).astype(np.uint8)
    kern = np.zeros((hh + 2 * G, ww + 2 * G), np.uint8)
    kern[G:G + hh, G:G + ww] = cover
    kern = cv2.dilate(kern, np.ones((2 * G + 1, 2 * G + 1), np.uint8))
    cache[key] = (cover, kern)
    return cover, kern


def fits_alone(outline_w_h_polys):
    """Whether this polygon (page inches, min corner 0, 0) fits an empty sheet without turning."""
    class _P:
        id = "probe"
        cuts = [outline_w_h_polys]

        @staticmethod
        def bbox():
            xs = [p[0] for p in outline_w_h_polys]
            ys = [p[1] for p in outline_w_h_polys]
            return (min(xs), min(ys), max(xs), max(ys))
    return Sheet().try_place(_P, rots=(0,)) is not None


def fit_scale(ch, height, min_scale=0.4):
    """Largest scale (<= 1) at which the front face fits a sheet: wide letters shrink."""
    def ok(sc):
        o = lp.Outline(ch, height * sc)
        return fits_alone(lp.face_polys(o)[0])
    if ok(1.0):
        return 1.0
    lo, hi = min_scale, 1.0
    if not ok(lo):
        raise LayoutError(f"{ch}: does not fit a sheet even at {min_scale:.0%} size")
    for _ in range(9):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return math.floor(lo * 400) / 400


def make_letter(ch, height=8.5, depth=DEFAULT_DEPTH, ribs=3):
    """A verified Letter, scaled down if it is too wide for a sheet."""
    sc = fit_scale(ch, height)
    letter = lp.Letter(ch, height, depth, ribs, scale=sc)
    letter.verify()
    return letter


def layout(letter):
    """Nest all pieces of a letter on as few sheets as it takes (first fit)."""
    sheets = [Sheet()]
    order = [letter.front, letter.back] + sorted(letter.wall, key=lambda p: -p.size()[0]) \
        + sorted(letter.rib_pieces, key=lambda p: -p.size()[0]) + ([letter.foot] if letter.foot else [])
    for piece in order:
        done = False
        for s in sheets:
            if s.try_place(piece, rots=(0,) if piece.kind in ("front", "back") else (0, 90)):
                done = True
                break
        if not done:
            s = Sheet()
            if not s.try_place(piece, rots=(0,) if piece.kind in ("front", "back") else (0, 90)):
                raise LayoutError(f"{piece.id}: does not fit a sheet")
            sheets.append(s)
    return sheets


# ------------------------------------------------------------------ checks on a sheet

def check_sheet(sheet, name=""):
    """Hard checks on exact geometry: margins, marks, gaps between pieces, nothing finer than 1.5 mm.
    Returns a list of problems."""
    problems = []
    x0, y0, x1, y1 = REGION
    polys = []
    for pl in sheet.placed:
        for k, c in enumerate(pl.cuts()):
            a = np.array(c)
            if a[:, 0].min() < x0 - 1e-9 or a[:, 0].max() > x1 + 1e-9 or a[:, 1].min() < y0 - 1e-9 \
                    or a[:, 1].max() > y1 + 1e-9:
                problems.append(f"{pl.piece.id}: outside the margins")
            for m, (mx, my) in enumerate(MARKS_IN, 1):
                d = min(lp.seg_dist((mx, my), c[i], c[(i + 1) % len(c)])[0] for i in range(len(c)))
                if d < MARK_CLEAR_IN:
                    problems.append(f"{pl.piece.id}: {d:.2f} in from crosshair {m}")
            if k == 0:
                polys.append((pl.piece.id, a))
        bad = lp.thin_features(pl.piece.cuts)
        if bad:
            problems.append(f"{pl.piece.id}: finer than 1.5 mm near {bad[0]}")
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            ida, a = polys[i]
            idb, b = polys[j]
            if a[:, 0].min() > b[:, 0].max() + 0.2 or b[:, 0].min() > a[:, 0].max() + 0.2 \
                    or a[:, 1].min() > b[:, 1].max() + 0.2 or b[:, 1].min() > a[:, 1].max() + 0.2:
                continue
            d = _min_dist(a, b)
            if d < MIN_GAP_IN:
                problems.append(f"{ida} and {idb}: {d / 0.03937:.1f} mm apart")
    return problems


def _dense(a, step=0.03):
    out = []
    n = len(a)
    for i in range(n):
        p, q = a[i], a[(i + 1) % n]
        k = max(1, int(math.dist(p, q) / step))
        for j in range(k):
            out.append(p + (q - p) * j / k)
    return np.array(out)


def _min_dist(a, b):
    """Smallest distance between two closed polylines (dense samples against segments)."""
    pa = _dense(a)
    best = 1e9
    n = len(b)
    for i in range(n):
        p, q = b[i], b[(i + 1) % n]
        d = q - p
        l2 = float(d @ d) or 1e-18
        t = np.clip(((pa - p) @ d) / l2, 0, 1)
        proj = p + t[:, None] * d
        best = min(best, float(np.hypot(*(pa - proj).T).min()))
    return best


# ------------------------------------------------------------------ drawing

def _P(pt, dpi=DPI):
    return (pt[0] * dpi, pt[1] * dpi)


def put_text(img, xy_in, text, size_in, angle, colour, dpi=DPI, kind="bold", halo=False):
    """Text centred at xy_in (page inches), rotated `angle` degrees counter-clockwise.  halo: a thin
    cream outline behind the letters, for text printed on a pattern."""
    px = max(8, int(round(size_in * dpi)))
    f = font(kind, px)
    stroke = max(2, int(round(px * 0.1))) if halo else 0
    w = int(f.getlength(text)) + 8 + 2 * stroke
    h = int(px * 1.4) + 4 + 2 * stroke
    layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    if halo:
        colour = tuple(int(c * 0.55) for c in colour)          # darker too: grey is faint on a pattern
    ImageDraw.Draw(layer).text((w / 2, h / 2), text, font=f, fill=tuple(colour) + (255,), anchor="mm",
                               stroke_width=stroke, stroke_fill=pat.CREAM + (255,))
    if angle:
        layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.paste(layer, (int(xy_in[0] * dpi - layer.width / 2), int(xy_in[1] * dpi - layer.height / 2)), layer)


def _dashed(d, a, b, fill, width, on, off):
    ln = math.dist(a, b)
    if ln == 0:
        return
    ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
    t = 0.0
    while t < ln:
        t1 = min(ln, t + on)
        d.line([(a[0] + ux * t, a[1] + uy * t), (a[0] + ux * t1, a[1] + uy * t1)], fill=fill, width=width)
        t = t1 + off


def sheet_guides(sheet):
    """The guides of a nested sheet (outlines, glue tabs, folds, labels) in front page inches, for the
    back page of a duplex print."""
    g = dx.Guides()
    for pl in sheet.placed:
        g.outlines += pl.cuts()
        g.tabs += [[pl.xf(p) for p in t] for t in pl.piece.tabs]
        g.folds += [([pl.xf(p) for p in pts], kind) for pts, kind in pl.piece.folds]
        for x, y, text, size, ang, col in pl.piece.labels:
            q = pl.xf((x, y))
            g.labels.append((q[0], q[1], text, size, ang + pl.extra_angle(), col))
    return g


def render_back(sheet, footer, extra=None, dpi=DPI, edge=dx.DEFAULT_EDGE, title=None):
    """The back page of a sheet printed duplex: every guide, behind its piece after the flip."""
    return sheet_guides(sheet).back_page(edge, dpi, title=title, footer=footer, extra=extra)


def render_sheet(sheet, footer, extra=None, dpi=DPI, pattern=None, owners=None, guides="front"):
    """The print page (green folds, grey glue shading, labels, marks) and the CutSheet.
    pattern (a pattern.Pattern) paints the faces and the walls first; owners maps id(piece) to
    (Letter, pen_x) so each piece finds its place in the word.  The cut paths do not depend on it.
    guides="back": the page has only the pattern and the marks (the guides go on render_back's page)."""
    page = new_page(dpi=dpi)
    d = ImageDraw.Draw(page)
    cs = CutSheet()
    if pattern is not None:
        pat.paint_sheet(page, sheet.placed, owners or {}, pattern, dpi)
    if guides == "back":
        for pl in sheet.placed:
            pid = pl.piece.id
            for pts, kind in pl.piece.folds:
                cs.fold([pl.xf(p) for p in pts], kind, f"{pid}-fold-{len(cs.folds) + 1}")
            for k, c in enumerate(pl.cuts()):
                cs.cut(c, True, pid if k == 0 else f"{pid}-hole{k}")
        draw_crosshairs(page, dpi)
        return page, cs
    tab_mask = Image.new("L", page.size, 0)
    md = ImageDraw.Draw(tab_mask)
    for pl in sheet.placed:
        for t in pl.piece.tabs:
            md.polygon([_P(pl.xf(p), dpi) for p in t], fill=255)
    hatch = Image.new("RGB", page.size, (240, 240, 240))
    hd = ImageDraw.Draw(hatch)
    step = int(dpi * 0.06)
    for k in range(-page.height, page.width, step):
        hd.line([(k, 0), (k + page.height, page.height)], fill=(205, 205, 205), width=2)
    page.paste(hatch, (0, 0), tab_mask)
    for pl in sheet.placed:
        pid = pl.piece.id
        for pts, kind in pl.piece.folds:
            P = [pl.xf(p) for p in pts]
            Q = [_P(p, dpi) for p in P]
            if pattern is not None:                  # a white underlay: the green line shows on the pattern
                d.line(Q, fill=(255, 255, 255), width=11)
            if kind == "mountain":
                for a, b in zip(Q, Q[1:]):
                    _dashed(d, a, b, GREEN, 4, 16, 9)
            elif kind == "valley":
                d.line(Q, fill=GREEN, width=4)
            else:
                for a, b in zip(Q, Q[1:]):
                    _dashed(d, a, b, GREEN, 3, 4, 7)
            cs.fold(P, kind, f"{pid}-fold-{len(cs.folds) + 1}")
        for k, c in enumerate(pl.cuts()):
            cs.cut(c, True, pid if k == 0 else f"{pid}-hole{k}")
        for x, y, text, size, ang, col in pl.piece.labels:
            q = pl.xf((x, y))
            put_text(page, q, text, size, ang + pl.extra_angle(), col, dpi, halo=pattern is not None)
    if extra:
        extra(page)
    put_text(page, (PAGE_IN[0] / 2, 10.66), footer, 0.11, 0, (110, 110, 110), dpi, kind="sans")
    draw_crosshairs(page, dpi)
    return page, cs


# ------------------------------------------------------------------ assembled views

SHADE = {"front": (250, 247, 238), "back": (222, 222, 222), "wall": (203, 190, 160), "wall2": (176, 160, 128),
         "rib": (190, 150, 105), "line": (55, 55, 55)}


def _paint_wall_quad(img, pattern, a, b, n, D, S, vz, shade, org, ppi):
    """The pattern on one wall quad of the cabinet view.  a, b: ring points (letter space), n: unit
    outward normal, S: letter space -> pixels, vz: pixel step for the whole depth, shade: brightness,
    org: letter space -> word space offset."""
    sa, sb = S(*a), S(*b)
    pts = [sa, sb, (sb[0] + vz[0], sb[1] + vz[1]), (sa[0] + vz[0], sa[1] + vz[1])]
    x0, x1 = int(math.floor(min(p[0] for p in pts))), int(math.ceil(max(p[0] for p in pts)))
    y0, y1 = int(math.floor(min(p[1] for p in pts))), int(math.ceil(max(p[1] for p in pts)))
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1 + 1, img.width), min(y1 + 1, img.height)
    if x1 <= x0 or y1 <= y0:
        return
    eb = (sb[0] - sa[0], sb[1] - sa[1])
    det = eb[0] * vz[1] - eb[1] * vz[0]
    if abs(det) < 1e-9:
        return
    gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5 - sa[0], np.arange(y0, y1) + 0.5 - sa[1])
    t = (gx * vz[1] - gy * vz[0]) / det
    z = (eb[0] * gy - eb[1] * gx) / det
    inside = (t >= -0.02) & (t <= 1.02) & (z >= -0.02) & (z <= 1.02)
    if not inside.any():
        return
    t, z = np.clip(t, 0, 1), np.clip(z, 0, 1)
    X = org[0] + a[0] + (b[0] - a[0]) * t + n[0] * D * z
    Y = org[1] + a[1] + (b[1] - a[1]) * t + n[1] * D * z
    col = pattern.sample(X, Y, ppi).astype(np.float32) * shade
    cur = np.asarray(img.crop((x0, y0, x1, y1))).copy()
    cur[inside] = np.clip(col[inside], 0, 255).astype(np.uint8)
    img.paste(Image.fromarray(cur), (x0, y0))


def oblique_view(letter, width_px=420, mode="assembled", tilt=(0.75, 0.75), ppi=None, pattern=None,
                 origin=(0.0, 0.0)):
    """Cabinet-projection picture of the letter: back shifted up and to the right.
    mode: assembled | wall (wall ring standing on the front, no back) | ribs (front shown as an outline).
    ppi fixes the scale (pixels per inch) instead of the width.  pattern (pattern.Pattern) is drawn on
    the front face and the wall; origin is where the letter's corner sits in word inches (pen x plus
    the part's origin, baseline offset), so neighbouring letters share one pattern plane."""
    o = letter.outline
    D = letter.depth
    dx, dy = D * tilt[0], D * tilt[1]
    foot = getattr(letter, "foot", None)
    FT = 0.06                   # the foot's drawn thickness (inches; really two layers of card)
    lx = max(0.0, -foot.meta["span"][0]) if foot else 0.0          # the foot may stick out left ...
    rx = max(0.0, foot.meta["span"][1] - o.width) if foot else 0.0  # ... or right of the letter
    bt = FT if foot else 0.0
    W, H = o.width + dx + lx + rx, o.height + dy + bt
    k = ppi if ppi else (width_px - 12) / W
    width_px = int(W * k) + 12 if ppi else width_px
    hpx = int(H * k) + 12
    img = Image.new("RGB", (width_px, hpx), "white")
    img.info["left_in"] = lx    # where letter x = 0 is: lx inches right of the usual place
    d = ImageDraw.Draw(img)

    def S(x, y, z=0.0):         # letter space (y up) -> pixels
        return (6 + (lx + x + dx * z / D) * k, 6 + (o.height + dy - (y + dy * z / D)) * k)

    if foot is not None and mode == "assembled":
        f0, f1 = foot.meta["span"]
        top = [S(f0, 0, 0), S(f1, 0, 0), S(f1, 0, 1), S(f0, 0, 1)]
        front = [S(f0, 0, 0), S(f1, 0, 0), S(f1, -FT, 0), S(f0, -FT, 0)]
        side = [S(f1, 0, 0), S(f1, 0, 1), S(f1, -FT, 1), S(f1, -FT, 0)]
        d.polygon(top, fill=(225, 218, 200), outline=SHADE["line"])
        d.polygon(side, fill=SHADE["wall2"], outline=SHADE["line"])
        d.polygon(front, fill=SHADE["wall"], outline=SHADE["line"])

    ln = max(1, round(k * 0.012))
    if mode == "assembled":
        mask = Image.new("L", img.size, 0)
        md = ImageDraw.Draw(mask)
        md.polygon([S(x, y, 1) for x, y in o.outer.pts], fill=255)
        for r in o.rings[1:]:
            md.polygon([S(x, y, 1) for x, y in r.pts], fill=0)
        img.paste(Image.new("RGB", img.size, SHADE["back"]), (0, 0), mask)
    vx, vy = dx, dy
    for r in o.rings:
        for i in range(r.n):
            a, b = r.pts[i], r.pts[(i + 1) % r.n]
            nx, ny = (b[1] - a[1]), -(b[0] - a[0])          # outward (away from the material)
            ln_ = math.hypot(nx, ny) or 1.0
            facing = (nx * vx + ny * vy) / ln_ / math.hypot(vx, vy)
            if facing <= 0:
                continue
            col = SHADE["wall"] if facing > 0.5 else SHADE["wall2"]
            d.polygon([S(*a), S(*b), S(b[0], b[1], 1), S(a[0], a[1], 1)], fill=col)
            if pattern is not None:
                zs = S(a[0], a[1], 1)
                sa_ = S(*a)
                _paint_wall_quad(img, pattern, a, b, (nx / ln_, ny / ln_),
                                 D, S, (zs[0] - sa_[0], zs[1] - sa_[1]), 0.8 if facing > 0.5 else 0.62,
                                 origin, k)
    if mode == "ribs":
        for rp in letter.rib_pieces:
            r = rp.meta["rib"]
            quad = [S(r["x0"], r["y"], 0), S(r["x1"], r["y"], 0), S(r["x1"], r["y"], 1), S(r["x0"], r["y"], 1)]
            d.polygon(quad, fill=SHADE["rib"], outline=SHADE["line"])
    # front face (outline only in ribs mode)
    if mode == "ribs":
        for r in o.rings:
            P = [S(x, y) for x, y in r.pts]
            for a, b in zip(P, P[1:] + P[:1]):
                _dashed(d, a, b, SHADE["line"], ln, 6, 4)
    else:
        mask = Image.new("L", img.size, 0)
        md = ImageDraw.Draw(mask)
        md.polygon([S(x, y) for x, y in o.outer.pts], fill=255)
        for r in o.rings[1:]:
            md.polygon([S(x, y) for x, y in r.pts], fill=0)
        if pattern is not None:
            gx = (np.arange(img.width) + 0.5 - 6) / k
            gy = o.height + dy - (np.arange(img.height) + 0.5 - 6) / k
            XX, YY = np.meshgrid(gx, gy)
            img.paste(Image.fromarray(pattern.sample(origin[0] + XX, origin[1] + YY, k)), (0, 0), mask)
        else:
            img.paste(Image.new("RGB", img.size, SHADE["front"]), (0, 0), mask)
        for r in o.rings:
            P = [S(x, y) for x, y in r.pts]
            d.line(P + P[:1], fill=SHADE["line"], width=ln)
    if mode == "assembled":
        for r in o.rings:
            vis = [((r.pts[(i + 1) % r.n][1] - r.pts[i][1]) * vx - (r.pts[(i + 1) % r.n][0] - r.pts[i][0]) * vy) > 0
                   for i in range(r.n)]
            for i in range(r.n):
                if abs(r.turn[i]) > math.radians(lp.CORNER_DEG) and vis[i] and vis[i - 1]:
                    a, b = S(*r.pts[i]), S(r.pts[i][0], r.pts[i][1], 1)
                    d.line([a, b], fill=SHADE["line"], width=max(1, ln // 2 + 1))
    return img


def assembly_strip(letter, height_px=210):
    """Three small pictures: wall on the front, ribs inside, back on top."""
    views = [oblique_view(letter, 330, m) for m in ("wall", "ribs", "assembled")]
    h = max(v.height for v in views)
    out = Image.new("RGB", (sum(v.width for v in views) + 40, h + 28), "white")
    x = 0
    d = ImageDraw.Draw(out)
    for n, (v, t) in enumerate(zip(views, ("1 wall on the front", "2 ribs inside", "3 back on top"))):
        out.paste(v, (x, 0))
        d.text((x + 6, h + 6), t, font=font("sans", 17), fill=INK)
        x += v.width + 20
    s = height_px / out.height
    return out.resize((int(out.width * s), height_px), Image.LANCZOS)


# ------------------------------------------------------------------ sheet titles and project

def sheet_contents(sheet):
    kinds = [p.piece for p in sheet.placed]
    parts = []
    fb = {p.kind for p in kinds if p.kind in ("front", "back")}
    if len(fb) == 2:
        parts.append("front and back")
    elif fb:
        parts.append(fb.pop())
    for kind, word in (("wall", "wall"), ("rib", "ribs")):
        ids = sorted((p for p in kinds if p.kind == kind and not p.meta.get("base")), key=lambda p: int(re.sub(r"\D", "", p.id.split("-")[1])))
        if ids:
            nums = [p.id.split("-")[1] for p in ids]
            ints = [int(re.sub(r"\D", "", n)) for n in nums]
            if len(nums) == 1:
                parts.append(f"{word} {nums[0]}")
            elif ints == list(range(ints[0], ints[0] + len(ints))) and len(set(nums)) == len(nums):
                parts.append(f"{word} {nums[0]} to {nums[-1]}")
            else:                                  # not consecutive: name them all
                parts.append(f"{word} {', '.join(nums)}")
    for p in kinds:
        if p.kind == "wall" and p.meta.get("base"):
            parts.append(f"base {p.id.split('-')[1]}")
    if any(p.kind == "foot" for p in kinds):
        parts.append("foot")
    return ", ".join(parts)


def layout_glyph(parts, split=True):
    """Nest the pieces of one glyph (all its parts) on sheets.  split: faces on their own sheets
    (80 lb) and walls and ribs on others (100 lb).  Returns [(Sheet, kind)], kind faces | structure | mixed."""
    faces = [p for L in parts for p in (L.front, L.back)]
    walls = sorted((p for L in parts for p in L.wall), key=lambda p: -p.size()[0])
    ribs = sorted((p for L in parts for p in L.rib_pieces), key=lambda p: -p.size()[0])
    ribs += [L.foot for L in parts if L.foot is not None]
    groups = [(faces, "faces"), (walls + ribs, "structure")] if split else [(faces + walls + ribs, "mixed")]
    out = []
    for pieces, kind in groups:
        sheets = []
        for piece in pieces:
            rots = (0,) if piece.kind in ("front", "back") else (0, 90)
            if not any(s.try_place(piece, rots) for s in sheets):
                s = Sheet()
                if not s.try_place(piece, rots):
                    raise LayoutError(f"{piece.id}: does not fit a sheet")
                sheets.append(s)
        out += [(s, kind) for s in sheets]
    return out


def glyph_pages(glyph, depth, dpi=DPI, split=True, pattern=None, guides=None, edge=dx.DEFAULT_EDGE):
    """[(page id, title, description, print image, CutSheet, sheet, kind, back image or None)] for one
    glyph.  pattern: a pattern.Pattern printed on the faces and walls (word coordinates: glyph.pen_x).
    guides: "front" (labels, folds and glue shading on the printed page) or "back" (a clean front and a
    second page with the guides, flipped on `edge`); default back with a pattern, front without."""
    guides = guides or ("back" if pattern is not None else "front")
    if guides not in ("front", "back"):
        raise ValueError("guides must be front or back")
    sheets = layout_glyph(glyph.parts, split)
    owners = {id(p): (L, glyph.pen_x) for L in glyph.parts for p in L.pieces}
    n = len(sheets)
    out = []
    first = glyph.parts[0]
    for i, (sh, kind) in enumerate(sheets, 1):
        problems = check_sheet(sh)
        if problems:
            raise LayoutError(f"{glyph.ch} sheet {i}: " + "; ".join(problems))
        stock = {"faces": "80 lb", "structure": "100 lb cover", "mixed": "65 lb+"}[kind]
        footer = (f"{glyph.ch}  sheet {i} of {n}   depth {depth:g} in   height {glyph.height:.1f} in   "
                  f"{stock} cardstock, print at 100 %, cut line is not printed")
        strip = assembly_strip(first, 160) if i == 1 else None

        def extra(page, strip=strip):
            if strip is not None:
                s = 0.55 / (strip.height / dpi)
                im = strip.resize((int(strip.width * s), int(strip.height * s)), Image.LANCZOS)
                page.paste(im, (int(1.05 * dpi), int(10.0 * dpi)))
                put_text(page, (1.05 + im.width / dpi + 1.9, 10.28), "Glue order: wall to the front, ribs, back last.",
                         0.1, 0, (110, 110, 110), dpi, kind="sans")
        page, cs = render_sheet(sh, footer, extra, dpi, pattern=pattern, owners=owners, guides=guides)
        back = None
        if guides == "back":
            back = render_back(sh, footer, extra, dpi, edge,
                               title=f"BACK of {glyph.ch} sheet {i} of {n}: the guides. This side goes inside.")
        title = f"{glyph.ch}: sheet {i} of {n} ({sheet_contents(sh)})"
        desc = f"{', '.join(p.piece.id for p in sh.placed)}"
        out.append((f"{glyph.page_tag}-sheet-{i}", title, desc, page, cs, sh, kind, back))
    return out


def letter_pages(letter, dpi=DPI):
    """Pages of one Letter, faces and structure mixed (the old layout)."""
    g = Glyph(letter.ch, letter.ch.lower(), [letter])
    return [t[:6] for t in glyph_pages(g, letter.depth, dpi, split=False)]


PAGE_STEPS = [
    "Print this page at 100 %, no scaling, on the cardstock the page asks for (faces 80 lb, walls and ribs "
    "100 lb cover). Only the green fold lines and the labels are printed.",
    "Load the printed sheet, register the four crosshairs and cut: only the outline (red) is cut.",
    "Score every green line with an empty ballpoint pen against a ruler. Dashed = mountain (fold away from you), "
    "solid = valley.",
    "Fold the tabs back and the wall at every green crease, then glue with PVA (see the instructions).",
]

PAGE_STEPS_DUPLEX = [
    "Print this page on both sides (vevor-pnc's Print does it: print-duplex.pdf, flipped on the long edge), "
    "at 100 %, on the cardstock the page asks for. The front has only the pattern and the four marks; the "
    "back has the piece names, numbers, fold lines and glue tabs.",
    "Load the sheet front (pattern) up, register the four crosshairs and cut: only the outline is cut.",
    "Turn the pieces over: score every green line on the back with an empty ballpoint pen against a ruler. "
    "Seen from the back: solid = valley (fold toward you), dashed = mountain.",
    "Fold the tabs and the wall, then glue with PVA (see the instructions). The guides stay inside.",
]

JOB_STEPS_PATTERN = [
    "Pick a letter, then a sheet. Each letter has a few sheets: front and back (80 lb), the wall strips and "
    "ribs (100 lb cover). The faces and the outside of the wall strips carry the pattern.",
    "Print each sheet at 100 %, register the marks, cut. Printed both sides, the pattern is on the front and "
    "every guide (names, numbers, fold lines, glue tabs) on the back: print one letter first and check it.",
    "Score and fold the green lines, then glue: wall to the front face, ribs inside, the back last. Keep the "
    "wall strips in order around the letter: the pattern runs on from one to the next.",
    "Seal the outside with thinned PVA if you like. No painting needed.",
]

JOB_STEPS = [
    "Pick a letter, then a sheet. Each letter has a few sheets: front and back (80 lb), the wall strips and "
    "ribs (100 lb cover).",
    "Print each sheet at 100 %, register the marks, cut.",
    "Score and fold the green lines, then glue: wall to the front face, ribs inside, the back last.",
    "Strengthen and paint when dry (instructions.pdf).",
]


def letter_names(text, source=None):
    """Unique glyphs of `text` in order (spaces skipped).  The bundled Poppins source folds case
    and knows A-Z and 0-9; a font file keeps case and takes any character it has an outline for."""
    source = source or fg.JsonGlyphs()
    out = []
    for c in text:
        if c.isspace():
            continue
        if source.fold_case:
            c = c.upper()
            if c not in lp.CHARS:
                raise ValueError(f"no outline for {c!r}: letters A-Z and digits 0-9 only (or pass --font)")
        elif not source.has(c):
            raise ValueError(f"the font {source.name} has no outline for {c!r}")
        if c not in out:
            out.append(c)
    if not out:
        raise ValueError("no letters given")
    return out


def page_tag(ch, chars):
    """Page id prefix: a for A (as before), a-small for a when A is in the same word, u0026 for &."""
    if ch.isascii() and ch.isalnum():
        if ch.islower() and ch.upper() in chars:
            return ch + "-small"
        return ch.lower()
    return f"u{ord(ch):04x}"


def piece_tag(ch):
    """Piece id prefix (A-F, a-W1 ...): the character itself when it is a plain letter or digit."""
    return ch if ch.isascii() and ch.isalnum() else f"u{ord(ch):04x}"


def group_parts(polys):
    """Closed polylines -> parts: [[outer, hole, ...]], each outer with the holes directly inside it
    (an i is two parts: the stem and the dot).  Nesting by containment; orientation is ignored."""
    areas = [abs(lp.signed_area(p)) for p in polys]
    depth = []
    for i, p in enumerate(polys):
        probe = p[0]
        depth.append(sum(1 for j, q in enumerate(polys) if j != i and areas[j] > areas[i]
                         and lp.point_in_poly(probe, q)))
    parts = {}
    for i in sorted(range(len(polys)), key=lambda i: -areas[i]):
        if depth[i] % 2 == 0:
            parts[i] = [polys[i]]
    for i in range(len(polys)):
        if depth[i] % 2 == 1:
            owners = [j for j in parts if depth[j] == depth[i] - 1 and areas[j] > areas[i]
                      and lp.point_in_poly(polys[i][0], polys[j])]
            if owners:
                parts[min(owners, key=lambda j: areas[j])].append(polys[i])
    return sorted(parts.values(), key=lambda pp: min(x for x, _ in pp[0]))


@dataclass
class Glyph:
    """One distinct character of the word: its parts (Letters), where it sits in the word, and what
    the thin-feature treatment did."""
    ch: str
    page_tag: str
    parts: list
    pen_x: float = 0.0            # inches from the word's start (advance widths, kerning ignored)
    advance: float = 0.0
    font_polys: list = None       # the font outline at the final size, inches, y up, baseline y = 0
    thin: "thinfeat.Result" = None

    @property
    def height(self):
        ys = [L.outline.origin[1] + d for L in self.parts for d in (0.0, L.outline.height)]
        return max(ys) - min(ys)

    @property
    def width(self):
        xs = [L.outline.origin[0] + d for L in self.parts for d in (0.0, L.outline.width)]
        return max(xs) - min(xs)

    def bounds(self):
        """(x0, y0, x1, y1) of the treated glyph, inches, baseline y = 0."""
        xs = [L.outline.origin[0] + d for L in self.parts for d in (0.0, L.outline.width)]
        ys = [L.outline.origin[1] + d for L in self.parts for d in (0.0, L.outline.height)]
        return min(xs), min(ys), max(xs), max(ys)


class Word:
    """A word at its true proportions: one scale for every glyph so the tallest part (descenders
    included) is `height`; shrunk as a whole if a face would not fit a sheet."""

    def __init__(self, text, font=None, height=8.5, depth=DEFAULT_DEPTH, ribs=3,
                 min_feature_mm=DEFAULT_MIN_FEATURE_MM, thin="thicken", log=None, tabs=DEFAULT_TABS,
                 flat_base=None):
        """flat_base: None (the outlines as drawn) or inches: every part is cut flat that far above its
        lowest point (flatbase.py: a flat bar only trued up, a narrow bottom trimmed deeper), its wall
        gets a BASE plate there and, when the centre of mass is not well inside the base, a FOOT."""
        if tabs not in lp.TAB_MODES:
            raise ValueError(f"--tabs: {' or '.join(lp.TAB_MODES)}")
        if flat_base is not None and not 0.05 <= flat_base <= 1.5:
            raise ValueError("--flat-base: 0.05 to 1.5 inches")
        self.tabs = tabs
        self.flat_base = flat_base
        self.source = fg.open_source(font)
        self.text = text
        self.chars = letter_names(text, self.source)
        self.requested_height = float(height)
        self.depth, self.ribs = float(depth), ribs
        self.min_feature_in = min_feature_mm / 25.4
        self.thin_mode = thin
        raw = {c: self.source.contours(c) for c in self.chars}
        top = max(p[1] for c in raw.values() for q in c for p in q)
        bottom = min(p[1] for c in raw.values() for q in c for p in q)
        self.unit = height / (top - bottom)               # inches per font unit at full size
        self.raw = raw
        self.scale = self._fit_scale()
        for attempt in range(6):
            try:
                self.glyphs = [self._glyph(c, log) for c in self.chars]
                break
            except _TooWide:
                self.scale = math.floor(self.scale * 0.98 * 400) / 400
        else:
            raise LayoutError("the word does not fit the sheets even after shrinking")
        x = 0.0
        sequence = [c.upper() if self.source.fold_case else c for c in text]
        self.sequence = []                                 # (glyph or None for a space, pen x)
        by_ch = {g.ch: g for g in self.glyphs}
        gap = 0.4                                          # letters are separate pieces: a little air
        for c in sequence:
            if c.isspace():
                x += 0.3 * self.unit * self.scale * self._em()
                self.sequence.append((None, x))
                continue
            g = by_ch[c]
            self.sequence.append((g, x))
            x += g.advance + gap
        for g in self.glyphs:
            g.pen_x = next(px for gg, px in self.sequence if gg is g)

    def _em(self):
        return self.source.units_per_em

    @property
    def k(self):
        return self.unit * self.scale

    def _scaled(self, c, k=None):
        k = self.k if k is None else k
        return [[(x * k, y * k) for x, y in q] for q in self.raw[c]]

    def _fit_scale(self, min_scale=0.4):
        def ok(sc):
            for c in self.chars:
                for part in group_parts(self._scaled(c, self.unit * sc)):
                    o = lp.Outline(c, polys=part)
                    if not fits_alone(lp.face_polys(o)[0]):
                        return False
            return True
        if ok(1.0):
            return 1.0
        lo, hi = min_scale, 1.0
        if not ok(lo):
            raise LayoutError(f"the word does not fit a sheet even at {min_scale:.0%} size")
        for _ in range(9):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if ok(mid) else (lo, mid)
        return math.floor(lo * 400) / 400

    def _glyph(self, c, log=None):
        if log:
            log(f"{c}: building")
        polys = self._scaled(c)
        res = thinfeat.treat(polys, self.min_feature_in, self.thin_mode)
        parts = group_parts(res.polys)
        letters_ = []
        ptag = piece_tag(c)
        for k, part in enumerate(parts):
            if self.flat_base is not None:
                part, flats, cut = fbase.cut_part(part, self.flat_base)
                o = lp.Outline(c, polys=part, flats=flats)
                o.cut_plan = cut
            else:
                o = lp.Outline(c, polys=part)
            if not fits_alone(lp.face_polys(o)[0]):
                raise _TooWide(c)
            tag = ptag if k == 0 else f"{ptag}.{k + 1}"
            L = lp.Letter(c, self.requested_height, self.depth, self.ribs, scale=self.scale, outline=o,
                          tag=tag, tabs=self.tabs)
            if self.tabs == "v" and not fits_alone(L.front.cuts[0]):
                # the flaps make the face too big for a sheet: teeth and long tabs on the strip only
                L = lp.Letter(c, self.requested_height, self.depth, self.ribs, scale=self.scale, outline=o,
                              tag=tag, tabs="v", flaps=False)
            L.verify()
            letters_.append(L)
        return Glyph(c, page_tag(c, self.chars), letters_, advance=self.source.advance(c) * self.k,
                     font_polys=polys, thin=res)

    @property
    def height(self):
        ys = [y for g in self.glyphs for y in g.bounds()[1::2]]
        return max(ys) - min(ys)

    def warnings(self):
        """Human-readable list: thin parts changed or still below the limit, narrow notches, tight
        inside curves (no tab there, fold line on the wall), glyphs in several parts."""
        out = []
        lim = self.min_feature_in * 25.4
        for g in self.glyphs:
            for ch in g.thin.changes:
                if ch.kind == "narrow gap":
                    out.append(f"{g.ch}: narrow notch or sharp inside corner, {ch.where} at ({ch.x:.1f}, {ch.y:.1f} in), "
                               f"{ch.width_in * 25.4:.1f} mm across (< {lim:g} mm): weed it carefully, the wall turns "
                               f"sharply there")
                else:
                    out.append(ch.text(g.ch) + f" (limit {lim:g} mm)")
            for L in g.parts:
                ox, oy = L.outline.origin
                for ring, x, y, r in L.tight_spots():
                    out.append(f"{g.ch}: tight inside curve on the {ring} at ({x + ox:.1f}, {y + oy:.1f} in), "
                               f"radius {r:.2f} in (< {lp.TIGHT_CONCAVE_IN:g} in): no glue tab there, fold the wall "
                               f"on the printed line")
            for L in g.parts:
                out += [f"{g.ch}: {n}" for n in L.notes()]
            if len(g.parts) > 1:
                out.append(f"{g.ch}: {len(g.parts)} separate parts, each built as its own piece set")
            for row in self.standing():
                if row["ch"] == g.ch and row["foot"]:
                    where = (f"{row['margin_in']:.2f} in from the end of" if row["margin_in"] >= 0
                             else f"{-row['margin_in']:.2f} in outside")
                    out.append(f"{row['tag']}: centre of mass {where} its {row['contact_in']:.1f} in flat base: "
                               f"a FOOT plate {row['foot_in']:.1f} in wide goes under it")
        return out

    def standing(self):
        """The standing check per part with a flat base: [{ch, tag, cut, trim_in, contact (x0, x1) and
        contact_in (inches, letter space), cx_in, margin_in, inside, foot, foot_in, margin_foot_in}]."""
        rows = []
        for g in self.glyphs:
            for L in g.parts:
                if L.standing is None:
                    continue
                own, wf = L.standing["own"], L.standing["with_foot"]
                cut = getattr(L.outline, "cut_plan", None)
                rows.append({"ch": g.ch, "tag": L.tag, "cut": cut.kind if cut else None,
                             "trim_in": round(cut.trim_in, 3) if cut else None,
                             "contact": [round(v, 3) for v in own["contact"]], "contact_in": round(own["width"], 3),
                             "cx_in": round(own["cx"], 3), "margin_in": round(own["margin"], 3),
                             "inside": own["inside"], "foot": L.foot is not None,
                             "foot_in": round(wf["width"], 3) if wf else None,
                             "margin_foot_in": round(wf["margin"], 3) if wf else None})
        return rows


class _TooWide(Exception):
    pass


# ------------------------------------------------------------------ word pictures

def word_preview(word, ppi=60, show_font=True, pattern=None):
    """The assembled word on one line, at true relative size, with the baseline (kerning ignored)."""
    m = 0.6
    x1 = max(px + g.bounds()[2] for g, px in word.sequence if g) + m
    x0 = min(px + g.bounds()[0] for g, px in word.sequence if g) - m
    top = max(g.bounds()[3] for g in word.glyphs) + m
    bot = min(g.bounds()[1] for g in word.glyphs) - m - 0.5
    W, H = int((x1 - x0) * ppi), int((top - bot) * ppi)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    def P(x, y):
        return ((x - x0) * ppi, (top - y) * ppi)
    d.line([P(x0, 0), P(x1, 0)], fill=(120, 160, 220), width=2)
    d.text((W - 6, P(0, 0)[1] + 4), "baseline", font=font("sans", 14), fill=(120, 160, 220), anchor="ra")
    for g, px in word.sequence:
        if g is None:
            continue
        mask = Image.new("L", img.size, 0)
        md = ImageDraw.Draw(mask)
        for L in g.parts:
            ox, oy = L.outline.origin
            o = L.outline
            md.polygon([P(px + ox + x, oy + y) for x, y in o.outer.pts], fill=255)
            for r in o.rings[1:]:
                md.polygon([P(px + ox + x, oy + y) for x, y in r.pts], fill=0)
        if pattern is not None:
            XX, YY = np.meshgrid(x0 + (np.arange(W) + 0.5) / ppi, top - (np.arange(H) + 0.5) / ppi)
            img.paste(Image.fromarray(pattern.sample(XX, YY, ppi)), (0, 0), mask)
        else:
            img.paste(Image.new("RGB", img.size, SHADE["front"]), (0, 0), mask)
        for L in g.parts:
            ox, oy = L.outline.origin
            for r in L.outline.rings:
                pts = [P(px + ox + x, oy + y) for x, y in r.pts]
                d.line(pts + pts[:1], fill=SHADE["line"], width=2)
        if show_font and g.thin.changed:
            for q in g.font_polys:
                pts = [P(px + x, y) for x, y in q]
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    _dashed(d, a, b, (200, 60, 60), 1, 5, 4)
        b = g.bounds()
        d.text((P(px + (b[0] + b[2]) / 2, 0)[0], P(0, bot + 0.35)[1]),
               f"{g.ch}: {g.height:.1f} in tall, {g.width:.1f} in wide", font=font("sans", 15), fill=INK, anchor="mm")
    return img


def word_oblique(word, ppi=40, mode="assembled", pattern=None):
    """Cabinet view of every letter of the word, in order, on the baseline."""
    tilt = 0.75
    D = word.depth
    m = 0.4
    shift = D * tilt + 0.15                       # each letter moves right by its depth offset: no overlap
    seq = [(g, px + k * shift, px) for k, (g, px) in enumerate(word.sequence)]
    x0 = min(px + g.bounds()[0] for g, px, _ in seq if g) - m
    x1 = max(px + g.bounds()[2] for g, px, _ in seq if g) + D * tilt + m
    top = max(g.bounds()[3] for g in word.glyphs) + D * tilt + m
    bot = min(g.bounds()[1] for g in word.glyphs) - m
    img = Image.new("RGB", (int((x1 - x0) * ppi), int((top - bot) * ppi)), "white")
    for g, px, px0 in seq:
        if g is None:
            continue
        for L in g.parts:
            ox, oy = L.outline.origin
            v = oblique_view(L, mode=mode, ppi=ppi, pattern=pattern, origin=(px0 + ox, oy))
            X = (px + ox - x0 - v.info.get("left_in", 0.0)) * ppi - 6
            Y = (top - (oy + L.outline.height + D * tilt)) * ppi - 6
            mask = Image.eval(v.convert("L"), lambda a: 255 if a < 250 else 0)
            img.paste(v, (int(round(X)), int(round(Y))), mask)
    return img


def thin_picture(word, ppi=40):
    """Font outline (black line), treated outline (grey), thickened areas red, trimmed areas blue,
    with the change list under each letter."""
    cols = []
    for g in word.glyphs:
        r = g.thin
        before, after = r.before, r.after
        im = np.full(before.shape + (3,), 255, np.uint8)
        im[after] = (215, 215, 215)
        im[after & ~before] = (215, 40, 40)
        im[before & ~after] = (60, 90, 220)
        cnt, _ = cv2.findContours(before.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(im, cnt, -1, (0, 0, 0), max(1, int(round(0.012 / r.res))))
        s = ppi * r.res
        pil = Image.fromarray(im).resize((max(1, int(im.shape[1] * s)), max(1, int(im.shape[0] * s))), Image.LANCZOS)
        cols.append((g, pil, r.origin[1]))
    top = max(o for _, _, o in cols)
    hmax = max(int((top - o) * ppi) + p.height for _, p, o in cols)
    notes = {g.ch: [c.text() for c in g.thin.changes if c.kind != "narrow gap"] or ["no change"] for g in word.glyphs}
    nlines = max(len(v) for v in notes.values())
    colw = [max(p.width, 300) for _, p, _ in cols]
    W = sum(colw) + 20 * (len(cols) + 1)
    H = hmax + 70 + 20 * nlines
    out = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(out)
    d.text((20, 8), f"font outline (black line), treated: thickened = red, trimmed = blue; limit "
                    f"{word.min_feature_in * 25.4:g} mm, mode {word.thin_mode}", font=font("sans", 16), fill=INK)
    x = 20
    for (g, p, o), w in zip(cols, colw):
        y = 34 + int((top - o) * ppi)
        out.paste(p, (x, y))
        for k, ln in enumerate(notes[g.ch]):
            d.text((x, 40 + hmax + 20 * k), ln[:60], font=font("sans", 13), fill=(70, 70, 70))
        x += w + 20
    return out


def instructions_page(letters, pattern=False):
    S = ins.Sheet("3D paper letters",
                  "Big letters from cardstock: a front and a back face joined by a wall strip, with ribs inside. "
                  "About one sheet tall, " + f"{letters[0].depth:g} in deep.")
    S.step("**Print and cut** every sheet of the letter (vevor-pnc: pick the letter, then each sheet). "
           "Faces on 80 lb cardstock, wall strips and ribs on 100 lb cover stock or thicker, at 100 %. "
           "Only the red outline is cut; green lines are printed.")
    S.step("**Score and fold.** Run an empty ballpoint pen along a ruler on every green line, then fold: dashed "
           "lines fold away from you (mountain), solid lines toward you (valley). The grey hatched tabs are glue "
           "tabs. Pieces are numbered; the small numbers on the faces and on the wall mark the same points.",
           diagram=assembly_strip(letters[0], 150), diagram_w=380)
    S.step("**Glue with PVA (white glue) or book-binding glue,** not a glue stick: a thin line on the tab, press, "
           "clamp with clothespins for a minute. Join the wall segments first (overlap tab J1 under the start of "
           "the next segment, in order), around every outline and every counter (hole).")
    if any(L.v_plan is not None for L in letters):
        S.step("**Wall to the front.** Lay the front face printed side down and fold its flaps up: they stand along "
               "the straight edges. Stand the wall strip outside them and glue each flap to the inside of the wall "
               "(the strip has no tab there). On the curves the strip has V tabs, cut to fit the curve: fold them in "
               "onto the face one at a time (on an outside curve their cuts close to about 1 mm, on an inside curve "
               "they fan open). Match the numbers (1, 2, 3 ...) and work a few inches at a time.")
        S.step("**Ribs.** Each rib is marked on the wall (a dotted box with R1, R2 ...). Glue its end tabs to the wall "
               "there and its long tabs to the face, then fit the next one.")
        S.step("**Back last.** Fold the back face's flaps down; they slide inside the wall like a lid. Glue the flaps, "
               "the wall's back V tabs and the ribs, set the back on, printed side up. Press flat under books for an "
               "hour.")
    else:
        S.step("**Wall to the front.** Lay the front face printed side down. Glue the wall's front tabs to the "
               "inside of the face, matching the numbers (1, 2, 3 ...). Work around a few inches at a time. Where a "
               "tight inside curve has no tab, fold the wall on its printed line and run a bead of glue along the join.")
        S.step("**Ribs.** Each rib is marked on the wall (a dotted box with R1, R2 ...). Glue its end tabs to the wall "
               "there and its long tabs to the face, then fit the next one.")
        S.step("**Back last.** Run glue on the wall's back tabs and set the back face on top, printed side up, edges "
               "matching. Press flat under books for an hour.")
    if pattern:
        S.step("**The pattern is printed.** Keep the wall strips in their order around the letter: the pattern "
               "carries on from the front face over the edge and from one strip to the next. Brush a coat of PVA "
               "glue thinned 1:1 with water over the outside to seal and stiffen it (test it on a scrap first: "
               "some inks run). No painting needed. Add a loop of string at the top (a ribbon through the wall "
               "before the back goes on), or glue the letter to a board.")
    else:
        S.step("**Make it strong and paint it.** Brush a coat of PVA glue thinned 1:1 with water over the outside. "
        "For a hard shell, cover it in papier-mache: thin newspaper strips (about 1 in) dipped in wheat or "
        "flour paste or PVA thinned with 1 part water, two layers, smoothing the edges. Dry 24 hours, sand "
        "lightly, prime with gesso or white acrylic, then paint. Glue it to a board, or add a loop of string "
        "at the top (a ribbon through the wall before the back goes on).")
    S.note("After the next page: 4 or 5 pages per letter (also as instructions-<letter>.pdf): every piece as its "
           "back looks, a map of where each strip and rib goes, the steps with pictures and the tricky spots.",
           size=19, colour=ins.INK)
    S.note("Nothing here talks to the cutter by itself: vevor-pnc cuts the sheets.")
    return S.done()


def word_page(word, table):
    """Instructions page 2: the whole word, the sheets per letter and the warnings."""
    S = ins.Sheet("The word, assembled",
                  f"{word.source.name}, {word.height:.1f} in tall overall (descenders included), {word.depth:g} in "
                  f"deep, at true proportions: put the letters side by side on one baseline.")
    prev = word_preview(word, 60, show_font=False)
    w = ins.W - 2 * ins.M
    prev = prev.resize((w, int(prev.height * w / prev.width)), Image.LANCZOS)
    S.img.paste(prev, (ins.M, S.y))
    S.y += prev.height + 16
    S.note("Sheets per letter: " + "; ".join(f"{ch} {n['faces']} faces (80 lb) + {n['structure']} wall/rib "
                                              f"(100 lb)" for ch, n in table.items()), size=19, colour=ins.INK)
    warns = word.warnings()
    S.note("Checks: " + (f"{len(warns)} notes" if warns else "nothing thinner than "
                         f"{word.min_feature_in * 25.4:g} mm, no tight curves"), size=19, colour=ins.INK)
    for wn in warns[:18]:
        S.note("- " + wn, size=16)
    return S.done()


def build_project(text, out_dir=None, date=None, height=8.5, depth=DEFAULT_DEPTH, ribs=3, name=None, dpi=DPI,
                  paper=None, template_dir=None, log=None, font=None, min_feature=DEFAULT_MIN_FEATURE_MM,
                  thin="thicken", slug=None, pattern=None, pattern_scale=pat.DEFAULT_SCALE_IN, guides=None,
                  duplex=dx.DEFAULT_EDGE, tabs=DEFAULT_TABS, flat_base=None, perforate=None):
    """Write one project folder with a page group per distinct glyph.  Returns (folder, letters)
    where letters lists every part's Letter; the Word is folder-independent and on `build_project.word`.
    paper=None puts faces on 80 lb and walls and ribs on 100 lb sheets; a paper name puts everything
    on that paper (pieces mixed).
    pattern: an image file printed on the outside (faces and walls), tiled over the whole word as one
    sheet, mirrored tiles, pattern_scale inches per picture.  The cut files do not change.
    guides: "back" puts the labels, fold lines and glue shading on a second page (print-duplex.pdf:
    front, back; print.pdf stays the clean front), "front" keeps them on the printed page; default
    back with a pattern, front without.  duplex: the edge the printer turns the sheet on (long | short).
    tabs: "v" (flaps on the faces along straight runs, V-cut teeth on the wall strip along curves) or
    "classic" (glue tabs on the wall strip all round, as before); job.json keeps it as "tabs".
    flat_base: inches (flatbase.py) to cut every letter flat at the bottom with a BASE plate (and a FOOT
    where it needs one), so it stands on a desk; job.json keeps "flat_base_in" and "standing".
    perforate: True / False forces the cut files as perforations (tiny bridges on the plain straight outer edges,
    stickers/perforate.py) / closed; None follows stickers.perforate.FORCED, then each page's paper (all the
    letters' papers are unbacked: perforated).  The page's "perforated" key says what was written."""
    from stickers import perforate as PF
    dx.check_edge(duplex)
    guides = guides or ("back" if pattern is not None else "front")
    if guides not in ("front", "back"):
        raise ValueError("--guides: front or back")
    if slug and not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        raise ValueError("--slug: lower-case letters, digits and dashes")
    pt = pat.Pattern(pattern, pattern_scale) if pattern is not None else None
    word = Word(text, font=font, height=height, depth=depth, ribs=ribs, min_feature_mm=min_feature, thin=thin,
                log=log, tabs=tabs, flat_base=flat_base)
    build_project.word = word
    build_project.pattern_warnings = list(pt.warnings) if pt is not None else []
    date = date or _dt.date.today().isoformat()
    if not slug:
        slug = "paper-letters-" + "".join(c.lower() if c.isascii() and c.isalnum() else "" for c in word.chars)
    folder = Path(out_dir or jobs_dir()) / f"{date}-{slug}"
    pages = []
    perf_reports = []
    letters_ = [L for g in word.glyphs for L in g.parts]
    table = {}
    for g in word.glyphs:
        split = paper is None
        made = glyph_pages(g, depth, dpi, split=split, pattern=pt, guides=guides, edge=duplex)
        table[g.ch] = {"faces": sum(1 for t in made if t[6] == "faces"),
                       "structure": sum(1 for t in made if t[6] == "structure"), "total": len(made)}
        for pid, title, desc, page, cs, sh, kind, back in made:
            d = folder / "pages" / pid
            d.mkdir(parents=True, exist_ok=True)
            save_pdf(d / "print.pdf", [page], dpi)
            pg_paper = paper or (FACE_PAPER if kind == "faces" else WALL_PAPER)
            use_perf = PF.wants_perforation(pg_paper, PF.FORCED if perforate is None else perforate)
            (d / "cut.svg").write_text(cs.svg(folds=True, perforate=use_perf))
            preview(page, cs).save(d / "preview.png", optimize=True)
            entry = {
                "id": pid, "title": title, "description": desc, "paper": pg_paper,
                "group": g.ch, "group_title": f"Letter {g.ch}",
                "cut": f"pages/{pid}/cut.svg", "print": f"pages/{pid}/print.pdf",
                "preview": f"pages/{pid}/preview.png", "stickers": len(sh.placed),
                "marks_in": [list(m) for m in MARKS_IN], "steps": PAGE_STEPS}
            if use_perf:
                entry["perforated"] = True
                entry["steps"] = list(entry["steps"]) + [PERFORATION_STEP]
                perf_reports.append(cs.perforated_cuts()[1])
            if back is not None:
                dx.write_duplex(d / "print-duplex.pdf", page, back, dpi)
                entry["print_duplex"] = f"pages/{pid}/print-duplex.pdf"
                entry["steps"] = PAGE_STEPS_DUPLEX
            pages.append(entry)
            if template_dir:
                export_template(None, pid, page, cs, template_dir, back=back, perforate=use_perf)
    folder.mkdir(parents=True, exist_ok=True)
    word_preview(word, pattern=pt).save(folder / "word-preview.png", optimize=True)
    word_oblique(word, pattern=pt).save(folder / "word-assembled.png", optimize=True)
    if pt is not None:
        pat_file = "pattern" + (Path(pt.path).suffix.lower() if pt.path and Path(pt.path).suffix else ".png")
        if pt.path:
            shutil.copyfile(pt.path, folder / pat_file)
        else:
            pt.image.save(folder / pat_file)
    thin_picture(word).save(folder / "thin-features.png", optimize=True)
    letter_files = write_instructions(folder, word, letters_, table, pt)
    chars = word.chars
    sizes = ", ".join(f"{g.ch} {g.height:.1f} x {g.width:.1f} in" for g in word.glyphs)
    warns = word.warnings() + (pt.warnings if pt is not None else [])
    job = {"name": name or PROJECT_NAME + (": " + ", ".join(chars) if len(chars) <= 8 else ""),
           "created": _dt.datetime.now().isoformat(timespec="seconds"), "page": "letter", "labels": "none",
           "kind": "craft", "paper": paper or FACE_PAPER, "marks_in": [list(m) for m in MARKS_IN],
           "instructions": "instructions.pdf",
           "notes": (f"Font {word.source.name}. Depth {depth:g} in, ribs {ribs}, scale {word.scale:.3f}. Sizes: {sizes}. "
                     + ("Faces 80 lb cardstock, walls and ribs 100 lb cover or thicker." if paper is None
                        else f"Paper {paper}.")),
           "description": (f"Big paper letters ({', '.join(chars)}) in {word.source.name}, {word.height:.1f} in tall "
                           f"overall at true proportions and {depth:g} in deep: front and back faces, a wall strip "
                           "and ribs. Pick a letter, then print and cut each of its sheets."),
           "font": word.source.name, "height_in": round(word.height, 3), "depth_in": depth, "scale": word.scale,
           "min_feature_mm": min_feature, "thin": thin, "warnings": warns, "sheets": table,
           "word_preview": "word-preview.png",
           "steps": JOB_STEPS if pt is None else JOB_STEPS_PATTERN, "letter_instructions": letter_files,
           "text": text, "font_file": str(Path(font).resolve()) if font else None, "ribs": ribs, "tabs": tabs,
           "pages": pages}
    if perf_reports:
        job["perforated"] = True
        job["notes"] += " " + PF.Report.total(perf_reports).note()
        job["steps"] = list(job["steps"]) + [PERFORATION_STEP]
    if flat_base is not None:
        job["flat_base_in"] = flat_base
        job["standing"] = word.standing()
        feet = [r["tag"] for r in job["standing"] if r["foot"]]
        job["notes"] += (f" Flat bottoms ({flat_base:g} in): each letter stands on its BASE plate"
                         + (f"; a FOOT plate under {', '.join(feet)}." if feet else "; no letter needs a foot."))
    if guides == "back":
        # vevor-pnc prints print_duplex on both sides (lp -o sides=two-sided-<duplex>-edge)
        job["duplex"] = duplex
        job["guides"] = "back"
    if pt is not None:
        job["pattern"] = {"file": pat_file, "scale_in": pt.scale_in, "effective_dpi": round(pt.native_dpi)}
        job["notes"] += (f" Pattern {pat_file}, {pt.scale_in:g} in per picture, printed on the faces and wall "
                         "strips (the cut lines are the same as without it).")
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return folder, letters_


def write_instructions(folder, word, letters_, table, pattern=None):
    """instructions.pdf (the overview, the word, then every letter's assembly pages) and one
    instructions-<page tag>.pdf per glyph.  Returns {glyph: file name}."""
    from . import assembly
    folder = Path(folder)
    files, every = {}, []
    for g in word.glyphs:
        pages = assembly.glyph_pages(g, pattern=pattern)
        name = f"instructions-{g.page_tag}.pdf"
        save_pdf(folder / name, pages, dpi=ins.IDPI)
        files[g.ch] = name
        every += pages
    save_pdf(folder / "instructions.pdf", [instructions_page(letters_, pattern=pattern is not None),
                                           word_page(word, table)] + every, dpi=ins.IDPI)
    return files


def rewrite_instructions(folder, text, font=None, height=8.5, depth=DEFAULT_DEPTH, ribs=3,
                         min_feature=DEFAULT_MIN_FEATURE_MM, thin="thicken", pattern=None,
                         pattern_scale=pat.DEFAULT_SCALE_IN, log=None):
    """Rebuild the instruction PDFs of an existing letters job in place, nothing else.  The word is
    built again from the same options; every page's cut.svg must come out byte-identical (else a
    LayoutError and nothing is written), so the pictures show exactly the pieces that were cut.
    The tab layout comes from job.json ("tabs"; a job written before it existed is "classic"), and so
    does the flat base ("flat_base_in", none when missing)."""
    folder = Path(folder)
    job = json.loads((folder / "job.json").read_text())
    word = Word(text, font=font, height=height, depth=depth, ribs=ribs, min_feature_mm=min_feature, thin=thin,
                log=log, tabs=job.get("tabs", "classic"), flat_base=job.get("flat_base_in"))
    by_id = {p["id"]: p for p in job.get("pages", [])}
    table = {}
    for g in word.glyphs:
        sheets = layout_glyph(g.parts)
        table[g.ch] = {"faces": sum(1 for _, k in sheets if k == "faces"),
                       "structure": sum(1 for _, k in sheets if k == "structure"), "total": len(sheets)}
        for i, (sh, kind) in enumerate(sheets, 1):
            pid = f"{g.page_tag}-sheet-{i}"
            if pid not in by_id:
                raise LayoutError(f"{pid}: not in {folder / 'job.json'} (different word or options?)")
            _, cs = render_sheet(sh, "", dpi=30, guides="back")
            if (folder / by_id[pid]["cut"]).read_text() != cs.svg(folds=True, perforate=bool(by_id[pid].get("perforated"))):
                raise LayoutError(f"{pid}: the cut file differs from a fresh build (different word or options?)")
    if len(by_id) != sum(t["total"] for t in table.values()):
        raise LayoutError("the job has a different number of pages than a fresh build")
    pt = None
    if pattern is None and job.get("pattern"):
        pattern = folder / job["pattern"]["file"]
        pattern_scale = job["pattern"].get("scale_in", pattern_scale)
    if pattern is not None:
        pt = pat.Pattern(pattern, pattern_scale)
    letters_ = [L for g in word.glyphs for L in g.parts]
    files = write_instructions(folder, word, letters_, table, pt)
    job["letter_instructions"] = files
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return files


def export_template(letter, pid, page, cs, folder, back=None, perforate=False):
    """The same geometry as a sellable template: one SVG (cut red, fold green, marks blue) and one
    print PDF per sheet, named after the letter and the sheet (two pages, front and back, when the
    guides are on the back)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{pid}.svg").write_text(cs.svg(folds=True, perforate=perforate))
    save_pdf(folder / f"{pid}.pdf", [page] if back is None else [page, back])
    return folder / f"{pid}.svg", folder / f"{pid}.pdf"
