"""Large 3D paper letters (A-Z, 0-9) as a multi-page print-and-cut project.

Each letter is a page group: a front face, its mirror image as the back, a wall strip
that follows every contour (cut into segments that fit a sheet) and cross-section ribs.
The pieces are nested on letter-size cardstock sheets with the four registration marks.
Only the outline is cut (red); folds and scores are printed (green).  The geometry is in
letterparts.py; this module nests, draws, checks the sheets and writes the job folder.
"""

import json
import math
import re
import datetime as _dt
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import instructions as ins
from . import letterparts as lp
from .common import (CUT_MAX_Y_IN, DPI, MARK_CLEAR_IN, MARKS_IN, PAGE_IN, CutSheet, draw_crosshairs,
                     font, jobs_dir, new_page, preview, save_pdf)

PAPER = "cardstock-65lb"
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


def make_letter(ch, height=8.5, depth=1.25, ribs=3):
    """A verified Letter, scaled down if it is too wide for a sheet."""
    sc = fit_scale(ch, height)
    letter = lp.Letter(ch, height, depth, ribs, scale=sc)
    letter.verify()
    return letter


def layout(letter):
    """Nest all pieces of a letter on as few sheets as it takes (first fit)."""
    sheets = [Sheet()]
    order = [letter.front, letter.back] + sorted(letter.wall, key=lambda p: -p.size()[0]) \
        + sorted(letter.rib_pieces, key=lambda p: -p.size()[0])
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


def put_text(img, xy_in, text, size_in, angle, colour, dpi=DPI, kind="bold"):
    """Text centred at xy_in (page inches), rotated `angle` degrees counter-clockwise."""
    px = max(8, int(round(size_in * dpi)))
    f = font(kind, px)
    w = int(f.getlength(text)) + 8
    h = int(px * 1.4) + 4
    layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    ImageDraw.Draw(layer).text((w / 2, h / 2), text, font=f, fill=tuple(colour) + (255,), anchor="mm")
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


def render_sheet(sheet, footer, extra=None, dpi=DPI):
    """The print page (green folds, grey glue shading, labels, marks) and the CutSheet."""
    page = new_page(dpi=dpi)
    d = ImageDraw.Draw(page)
    cs = CutSheet()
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
            put_text(page, q, text, size, ang + pl.extra_angle(), col, dpi)
    if extra:
        extra(page)
    put_text(page, (PAGE_IN[0] / 2, 10.66), footer, 0.11, 0, (110, 110, 110), dpi, kind="sans")
    draw_crosshairs(page, dpi)
    return page, cs


# ------------------------------------------------------------------ assembled views

SHADE = {"front": (250, 247, 238), "back": (222, 222, 222), "wall": (203, 190, 160), "wall2": (176, 160, 128),
         "rib": (190, 150, 105), "line": (55, 55, 55)}


def oblique_view(letter, width_px=420, mode="assembled", tilt=(0.75, 0.75)):
    """Cabinet-projection picture of the letter: back shifted up and to the right.
    mode: assembled | wall (wall ring standing on the front, no back) | ribs (front shown as an outline)."""
    o = letter.outline
    D = letter.depth
    dx, dy = D * tilt[0], D * tilt[1]
    W, H = o.width + dx, o.height + dy
    k = (width_px - 12) / W
    hpx = int(H * k) + 12
    img = Image.new("RGB", (width_px, hpx), "white")
    d = ImageDraw.Draw(img)

    def S(x, y, z=0.0):         # letter space (y up) -> pixels
        return (6 + (x + dx * z / D) * k, 6 + (o.height + dy - (y + dy * z / D)) * k)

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
    fb = [p.kind for p in kinds if p.kind in ("front", "back")]
    if len(fb) == 2:
        parts.append("front and back")
    elif fb:
        parts.append(fb[0])
    for kind, word in (("wall", "wall"), ("rib", "ribs")):
        ids = sorted((p for p in kinds if p.kind == kind), key=lambda p: int(re.sub(r"\D", "", p.id.split("-")[1])))
        if ids:
            nums = [p.id.split("-")[1] for p in ids]
            parts.append(f"{word} {nums[0]}" if len(nums) == 1 else f"{word} {nums[0]} to {nums[-1]}")
    return ", ".join(parts)


def letter_pages(letter, dpi=DPI):
    """[(page id, title, description, print image, CutSheet, sheet)] for one letter."""
    sheets = layout(letter)
    n = len(sheets)
    out = []
    for i, sh in enumerate(sheets, 1):
        problems = check_sheet(sh)
        if problems:
            raise LayoutError(f"{letter.ch} sheet {i}: " + "; ".join(problems))
        footer = (f"{letter.ch}  sheet {i} of {n}   depth {letter.depth:g} in   height {letter.height:.1f} in   "
                  f"cardstock, print at 100 %, cut line is not printed")
        strip = assembly_strip(letter, 160) if i == 1 else None

        def extra(page, strip=strip):
            if strip is not None:
                s = 0.55 / (strip.height / dpi)
                im = strip.resize((int(strip.width * s), int(strip.height * s)), Image.LANCZOS)
                page.paste(im, (int(1.05 * dpi), int(10.0 * dpi)))
                put_text(page, (1.05 + im.width / dpi + 1.9, 10.28), "Glue order: wall to the front, ribs, back last.",
                         0.1, 0, (110, 110, 110), dpi, kind="sans")
        page, cs = render_sheet(sh, footer, extra)
        title = f"{letter.ch}: sheet {i} of {n} ({sheet_contents(sh)})"
        desc = f"{', '.join(p.piece.id for p in sh.placed)}"
        out.append((f"{letter.ch.lower()}-sheet-{i}", title, desc, page, cs, sh))
    return out


PAGE_STEPS = [
    "Print this page on cardstock at 100 %, no scaling. Only the green fold lines and the labels are printed.",
    "Load the printed sheet, register the four crosshairs and cut: only the outline (red) is cut.",
    "Score every green line with an empty ballpoint pen against a ruler. Dashed = mountain (fold away from you), "
    "solid = valley.",
    "Fold the tabs back and the wall at every green crease, then glue with tacky glue (see the instructions).",
]

JOB_STEPS = [
    "Pick a letter, then a sheet. Each letter has a few sheets: front, back, the wall strips and the ribs.",
    "Print each sheet on cardstock at 100 %, register the marks, cut.",
    "Score and fold the green lines, then glue: wall to the front face, ribs inside, the back last.",
    "Strengthen and paint when dry (instructions.pdf).",
]


def letter_names(text):
    """Unique supported characters of `text` in order (spaces are skipped, case folded)."""
    out = []
    for c in text.upper():
        if c.isspace():
            continue
        if c not in lp.CHARS:
            raise ValueError(f"no outline for {c!r}: letters A-Z and digits 0-9 only")
        if c not in out:
            out.append(c)
    if not out:
        raise ValueError("no letters given")
    return out


def instructions_page(letters):
    S = ins.Sheet("3D paper letters",
                  "Big letters from cardstock: a front and a back face joined by a wall strip, with ribs inside. "
                  "About one sheet tall, " + f"{letters[0].depth:g} in deep.")
    S.step("**Print and cut** every sheet of the letter (vevor-pnc: pick the letter, then each sheet). "
           "Print on cardstock at 100 %. Only the red outline is cut; green lines are printed.")
    S.step("**Score and fold.** Run an empty ballpoint pen along a ruler on every green line, then fold: dashed "
           "lines fold away from you (mountain), solid lines toward you (valley). The grey hatched tabs are glue "
           "tabs. Pieces are numbered; the small numbers on the faces and on the wall mark the same points.",
           diagram=assembly_strip(letters[0], 150), diagram_w=380)
    S.step("**Glue with tacky white glue (PVA)**, not a glue stick: a thin line on the tab, press, clamp with "
           "clothespins for a minute. Join the wall segments first (overlap tab J1 under the start of the next "
           "segment, in order), around every outline and every counter (hole).")
    S.step("**Wall to the front.** Lay the front face printed side down. Glue the wall's front tabs to the "
           "inside of the face, matching the numbers (1, 2, 3 ...). Work around a few inches at a time.")
    S.step("**Ribs.** Each rib is marked on the wall (a dotted box with R1, R2 ...). Glue its end tabs to the wall "
           "there and its long tabs to the face, then fit the next one.")
    S.step("**Back last.** Run glue on the wall's back tabs and set the back face on top, printed side up, edges "
           "matching. Press flat under books for an hour.")
    S.step("**Make it strong and paint it.** Brush a coat of PVA glue thinned 1:1 with water over the outside. "
           "For a hard shell, cover it in papier-mache: thin newspaper strips (about 1 in) dipped in flour paste "
           "or PVA glue thinned with 1 part water, two layers, smoothing the edges. Dry 24 hours, sand lightly, "
           "then paint. Glue it to a board, or add a loop of string at the top (a ribbon through the wall "
           "before the back goes on).")
    S.note("Wide letters are scaled down to fit a sheet: the sheets say the height. Nothing here talks to the "
           "cutter by itself: vevor-pnc cuts the sheets.")
    return S.done()


def build_project(text, out_dir=None, date=None, height=8.5, depth=1.25, ribs=3, name=None, dpi=DPI,
                  paper=PAPER, template_dir=None, log=None):
    """Write one project folder with a page group per letter.  Returns (folder, letters)."""
    chars = letter_names(text)
    date = date or _dt.date.today().isoformat()
    slug = "paper-letters-" + "".join(c.lower() for c in chars)
    folder = Path(out_dir or jobs_dir()) / f"{date}-{slug}"
    pages = []
    letters = []
    for ch in chars:
        if log:
            log(f"{ch}: building")
        letter = make_letter(ch, height, depth, ribs)
        letters.append(letter)
        for pid, title, desc, page, cs, sh in letter_pages(letter, dpi):
            d = folder / "pages" / pid
            d.mkdir(parents=True, exist_ok=True)
            save_pdf(d / "print.pdf", [page], dpi)
            (d / "cut.svg").write_text(cs.svg(folds=True))
            preview(page, cs).save(d / "preview.png", optimize=True)
            pages.append({
                "id": pid, "title": title, "description": desc, "paper": paper,
                "group": ch, "group_title": f"Letter {ch}",
                "cut": f"pages/{pid}/cut.svg", "print": f"pages/{pid}/print.pdf",
                "preview": f"pages/{pid}/preview.png", "stickers": len(sh.placed),
                "marks_in": [list(m) for m in MARKS_IN], "steps": PAGE_STEPS})
            if template_dir:
                export_template(letter, pid, page, cs, template_dir)
    save_pdf(folder / "instructions.pdf", [instructions_page(letters)], dpi=ins.IDPI)
    sizes = ", ".join(f"{L.ch} {L.height:.1f} x {L.width:.1f} in" for L in letters)
    job = {"name": name or PROJECT_NAME + (": " + ", ".join(chars) if len(chars) <= 8 else ""),
           "created": _dt.datetime.now().isoformat(timespec="seconds"), "page": "letter", "labels": "none",
           "kind": "craft", "paper": paper, "marks_in": [list(m) for m in MARKS_IN], "instructions": "instructions.pdf",
           "notes": f"Depth {depth:g} in, ribs {ribs}. Sizes: {sizes}. Cardstock 65 lb or heavier.",
           "description": (f"Big paper letters ({', '.join(chars)}), about {height:g} in tall and {depth:g} in deep: "
                           "front and back faces, a wall strip and ribs. Pick a letter, then print and cut each "
                           "of its sheets."),
           "steps": JOB_STEPS, "pages": pages}
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return folder, letters


def export_template(letter, pid, page, cs, folder):
    """The same geometry as a sellable template: one SVG (cut red, fold green, marks blue) and one
    print PDF per sheet, named after the letter and the sheet."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{pid}.svg").write_text(cs.svg(folds=True))
    save_pdf(folder / f"{pid}.pdf", [page])
    return folder / f"{pid}.svg", folder / f"{pid}.pdf"
