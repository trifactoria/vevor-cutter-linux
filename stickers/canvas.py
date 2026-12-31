"""Painting stencils for a set of three canvases (stars surfing a foam wave), traced from a pencil drawing.

`vevor-stickers canvas DRAWING.jpg [--mockup MOCKUP.png]`: a photo of the outline drawing (three framed
pencil drawings side by side) becomes a vinyl project, one page per stencil.  Each sheet is 12 x 15 in:
the 11 x 14 in canvas centred on it (SHEET_MARGIN_IN all round), the shapes running to the canvas edge and
BLEED_IN beyond it (paint carries over the edge), eight cut ticks marking the canvas corners, and the sheet
outline cut last.

How the drawing is used (stickers.canvastrace does the tracing):

* Everything is traced: the stars, the foam bubbles, the water arcs and fan lines, the thin crescents
  between double arcs.  Each frame is rectified to 11 in wide; every outline is the middle of a pencil line,
  smoothed (no wobble, corners such as star points kept).  Nothing is redrawn: the bubbles keep the size,
  shape and place the drawing gives them.
* Colours as in the flat-colour mockup: sky = the base coat (baby blue), stars pale pink, foam white, water
  dark pink, every pencil line in the water a white line MIN_LINE_MM wide, a blue strip between overlapping
  bubbles, the thin crescents between double arcs and the shading crescent in each bubble accent (kept
  covered: base blue).  With --mockup, the paints are matched to the mockup's colour clusters for the report.
* Layout: the drawing keeps its scale (frame width = 11 in).  Each canvas is a 14 in window of its frame:
  the sky above is trimmed (the middle's foam top at FOAM_TOP_IN) and the water below is cut off by the
  canvas bottom, so the wave looms over the viewer.  The side canvases' window is nudged up or down by the
  least amount that makes their foam meet the middle canvas's foam at the seams.
* One side canvas is traced (the one that traces cleaner: the smoothed outlines closer to the pencil), the
  other is its exact mirror.

Stencils, painted in this order over a base coat of sky blue (no stencil): 1 water (pink windows), 2 stars,
3 foam (white windows: the bubbles and the water lines).  Two registration windows (REG_D_IN circles) sit
inside the canvas at the same place on every sheet.  Windows are at least MIN_WINDOW_MM wide.

Rasters are RES px per inch over the canvas plus RASTER_MARGIN_IN all round; cut paths in sheet inches.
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

from . import canvastrace as T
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
MIN_LINE_MM = 4.0               # the pencil lines in the water become white lines this wide
TRAP_MM = 0.5                   # pink windows reach this far under the white (no blue gap if it shifts)
STRIP_MM = 2.5                  # blue line between overlapping bubbles
CRUMB_MM2 = 25.0                # windows smaller than this are dropped
SIMPLIFY_IN = 0.004             # Douglas-Peucker tolerance
FOAM_TOP_IN = 8.5               # top of the middle canvas's foam (foam and water: the lower ~40%)
SEAM_EDGE_IN = 0.15             # the foam heights at a seam are read this far in from the frame edge
CRESCENT = (0.85, 0.905, 0.46)  # bubble shading: inner outline scale, "smile" scale, smile raised by x half height
CRESCENT_MIN_IN2 = 1.0          # bubbles smaller than this get no shading crescent
CRESCENT_EDGE = 0.25            # nor bubbles with more than this share of their outline on the frame edge

RM = RASTER_MARGIN_IN
SHEET_W_IN, SHEET_H_IN = PAGE_W_IN + 2 * SHEET_MARGIN_IN, PAGE_H_IN + 2 * SHEET_MARGIN_IN
CANVASES = ("left", "middle", "right")

SKY, WATER, STAR, WHITE, ACCENT = T.SKY, T.WATER, T.STAR, T.WHITE, T.ACCENT
NAMES = ["sky", "water", "star", "white", "accent"]
PAINT = {SKY: "#86CEFD", WATER: "#F994B4", STAR: "#FDC1D2", WHITE: "#FEFEFE", ACCENT: "#86CEFD"}
PAINT_NAMES = {SKY: "baby blue", WATER: "dark pink", STAR: "pale pink", WHITE: "white"}
CREAM = "#FDF4E3"
REF = {SKY: "#86CEFD", WATER: "#F994B4", STAR: "#FDC1D2", WHITE: "#FEFEFE", ACCENT: "#B0E0FC"}
VINYL = (232, 236, 228)


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- the mockup's colours (report only)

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
    """Which cluster is which paint: {role: hex}, role in NAMES + 'cream'."""
    refs = dict(REF)
    refs["cream"] = CREAM
    out = {}
    cand = [c for c, _ in clusters]
    for role, ref in sorted(refs.items(), key=lambda t: str(t[0])):
        r = np.array(hexrgb(ref), float)
        best = min(cand, key=lambda c: np.linalg.norm(np.array(hexrgb(c), float) - r))
        out[NAMES[role] if isinstance(role, int) else role] = best
    return out


def mockup_palette(mockup):
    """{'clusters': [(hex, share)], 'roles': {role: hex}} of a flat-colour mockup (path or RGB array)."""
    rgb = np.array(Image.open(mockup).convert("RGB")) if not isinstance(mockup, np.ndarray) else mockup
    clusters = colour_clusters(rgb)
    return {"clusters": clusters, "roles": match_clusters(clusters)}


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


def raster_shape(res=RES):
    return int(round((PAGE_H_IN + 2 * RM) * res)), int(round((PAGE_W_IN + 2 * RM) * res))


def px(v_in, res=RES):
    """Canvas inches -> raster pixel index."""
    return int(round((v_in + RM) * res))


def fill_in(shape, polys_in, res=RES):
    """Even-odd fill of closed polygons given in canvas inches."""
    m = np.zeros(shape, np.uint8)
    for p in polys_in:
        t = np.zeros(shape, np.uint8)
        cv2.fillPoly(t, [np.round((np.asarray(p) + RM) * res * 8).astype(np.int32)], 1, shift=3)
        m ^= t
    return m.astype(bool)


def poly_area(p):
    x, y = np.asarray(p).T
    return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))


def poly_centroid(p):
    x, y = np.asarray(p).T
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    c = x * y1 - x1 * y
    a = c.sum() / 2
    if abs(a) < 1e-12:
        return np.array([x.mean(), y.mean()])
    return np.array([((x + x1) * c).sum() / (6 * a), ((y + y1) * c).sum() / (6 * a)])


# ---------------------------------------------------------------- layout

@dataclass
class Design:
    page_w: float = PAGE_W_IN
    page_h: float = PAGE_H_IN
    foam_top: float = FOAM_TOP_IN     # the middle canvas's foam top, from the canvas top (in)
    side: str = "auto"                # the side canvas that is traced ("left", "right", auto: the cleaner)


@dataclass
class Canvas:
    name: str
    lab: np.ndarray                  # final labels (raster)
    roles: np.ndarray                # face roles before lines/strips/crescents
    foam: np.ndarray
    star: np.ndarray
    outlines: list                   # [(role, polygon in canvas inches)]: the smoothed traced outlines
    y0: float                        # the frame row (in) at the canvas top
    notes: list = field(default_factory=list)


def foam_top(frame):
    ys = [p[:, 1].min() for i, ps in frame.polys.items() if frame.roles[i] == WHITE for p in ps]
    if not ys:
        raise ValueError(f"no foam found in the {frame.name} drawing")
    return float(min(ys))


def plan_layout(frames, design):
    """Which side is traced, the window of each canvas (y0 = frame inches at the canvas top) and the seams."""
    F = dict(zip(CANVASES, frames))
    dev = {n: T.deviation(F[n]) for n in CANVASES}
    if design.side in ("left", "right"):
        side = design.side
    else:
        side = min(("left", "right"), key=lambda n: (round(dev[n]["p99"], 2), n != "left"))
    mid, sf = F["middle"], F[side]
    y0m = foam_top(mid) - design.foam_top
    e = SEAM_EDGE_IN
    inner = sf.w_in - e if side == "left" else e
    s = T.seam_span(sf, inner)
    mL, mR = T.seam_span(mid, e), T.seam_span(mid, mid.w_in - e)
    if not (s and mL and mR):
        raise ValueError("the foam does not reach the canvas edges at the seams")
    diffs = [s[0] - mL[0], s[1] - mL[1], s[0] - mR[0], s[1] - mR[1]]
    nudge = float(np.mean(diffs))
    y0s = y0m + nudge
    seams = {
        "middle_left_edge_in": [round(mL[0] - y0m, 2), round(mL[1] - y0m, 2)],
        "middle_right_edge_in": [round(mR[0] - y0m, 2), round(mR[1] - y0m, 2)],
        "side_inner_edge_in": [round(s[0] - y0s, 2), round(s[1] - y0s, 2)],
        "residual_in": [round(d - nudge, 2) for d in diffs],
    }
    on_canvas = {n: {k: round(v, 2) for k, v in T.deviation(F[n], rows=(y0 - BLEED_IN, y0 + design.page_h + BLEED_IN)).items()}
                 for n, y0 in (("middle", y0m), (side, y0s))}
    return {"side": side, "mirror": "right" if side == "left" else "left", "y0": {"middle": y0m, "side": y0s},
            "nudge_in": nudge, "seams": seams, "deviation_mm": {n: {k: round(v, 2) for k, v in d.items()}
                                                                 for n, d in dev.items()},
            "deviation_on_canvas_mm": on_canvas,
            "junk": {n: round(F[n].junk, 1) for n in CANVASES}}


# ---------------------------------------------------------------- one canvas from its traced frame

def face_raster(frame, y0, shape, res=RES):
    """Face id per raster pixel: the smoothed face outlines filled biggest first (frame inches -> canvas),
    gaps to the nearest face, the frame's edge columns carried on into the bleed."""
    H, W = shape
    wf = int(round(frame.w_in * res))
    ids = np.zeros((H, wf), np.int32)
    order = sorted(frame.polys, key=lambda i: -sum(poly_area(p) for p in frame.polys[i]))
    for i in order:
        for p in frame.polys[i]:
            q = (p - [0.0, y0 - RM]) * res * 8
            cv2.fillPoly(ids, [np.round(q).astype(np.int32)], int(i), shift=3)
    gap = ids == 0
    if gap.any():
        _, lbl = cv2.distanceTransformWithLabels(gap.astype(np.uint8), cv2.DIST_L2, 5,
                                                 labelType=cv2.DIST_LABEL_PIXEL)
        idx = np.zeros(lbl.max() + 1, np.int32)
        idx[lbl[~gap]] = ids[~gap]
        ids = np.where(gap, idx[lbl], ids)
    pad = (W - wf) // 2
    return np.pad(ids, ((0, 0), (pad, W - wf - pad)), mode="edge")


def boundary_masks(ids, lut):
    """(white line centre, blue strip centre) masks: pixels on a boundary between two faces whose pencil line
    is a white line in the water (water/accent with water/accent/foam) or a strip (foam with foam)."""
    white = np.zeros(ids.shape, bool)
    strip = np.zeros(ids.shape, bool)
    wet = lambda r: (r == WATER) | (r == ACCENT)
    for sa, sb in (((slice(None), slice(None, -1)), (slice(None), slice(1, None))),
                   ((slice(None, -1), slice(None)), (slice(1, None), slice(None)))):
        A, B = ids[sa], ids[sb]
        d = A != B
        ra, rb = lut[A], lut[B]
        w = d & ((wet(ra) & (wet(rb) | (rb == WHITE))) | (wet(rb) & (ra == WHITE)))
        s = d & (ra == WHITE) & (rb == WHITE)
        white[sa] |= w
        white[sb] |= w
        strip[sa] |= s
        strip[sb] |= s
    return white, strip


def build_canvas(name, frame, y0, design):
    shape = raster_shape()
    ids = face_raster(frame, y0, shape)
    lut = np.zeros(max(frame.roles) + 1, np.int32)
    for i, r in frame.roles.items():
        lut[i] = r
    roles = lut[ids]
    lab = roles.copy()
    notes = []
    wline, sline = boundary_masks(ids, lut)
    band = cv2.dilate(wline.astype(np.uint8), disc_kernel((MIN_LINE_MM + 0.4) * PX_MM)).astype(bool)   # (smoothing eats ~0.2 mm)
    lab[band & (roles != SKY) & (roles != STAR)] = WHITE
    strip = cv2.dilate(sline.astype(np.uint8), disc_kernel(STRIP_MM * PX_MM - 1)).astype(bool)
    lab[strip & (roles == WHITE)] = ACCENT
    # shading crescents in the whole bubbles (the mockup's shading, laid in the traced bubble outline)
    k_in, k_smile, up = CRESCENT
    ncres = 0
    for i, ps in frame.polys.items():
        if frame.roles[i] != WHITE or not ps:
            continue
        P = max(ps, key=poly_area)
        on_edge = float(np.mean((P[:, 0] < 0.05) | (P[:, 0] > frame.w_in - 0.05)))
        if poly_area(P) < CRESCENT_MIN_IN2 or on_edge > CRESCENT_EDGE:     # cut off by the edge: no crescent
            continue
        c = poly_centroid(P)
        hh = (P[:, 1].max() - P[:, 1].min()) / 2
        inner = c + (P - c) * k_in - [0.0, y0]
        smile = c + (P - c) * k_smile - [0.0, up * hh + y0]
        cres = fill_in(shape, [inner]) & ~fill_in(shape, [smile]) & (ids == i) & (lab == WHITE)
        cres = opening(cres, MIN_WINDOW_MM)
        n, comp, st, _ = cv2.connectedComponentsWithStats(cres.astype(np.uint8), 8)
        if n > 2:                                   # one crescent: the horns' crumbs go
            cres = comp == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
        if cres.any():
            lab[cres] = ACCENT
            ncres += 1
    if ncres:
        notes.append(f"{ncres} bubbles with a shading crescent")
    outlines = [(frame.roles[i], p - [0.0, y0]) for i, ps in frame.polys.items() for p in ps]
    cv = Canvas(name, lab, roles, roles == WHITE, roles == STAR, outlines, y0, notes)
    cv.white_lines = wline          # the middle of every white line (for checks)
    star = cv.star
    if star.any():
        d = cv2.distanceTransform((~star).astype(np.uint8), cv2.DIST_L2, 5)
        foam_px = (lab == WHITE) & ~star
        gap = float(d[foam_px].min()) / PX_MM if foam_px.any() else float("inf")
        ys, xs = np.nonzero(star)
        cv.star_box = (xs.min() / RES - RM, ys.min() / RES - RM, (xs.max() + 1) / RES - RM, (ys.max() + 1) / RES - RM)
        notes.append(f"star {cv.star_box[2] - cv.star_box[0]:.2f} x {cv.star_box[3] - cv.star_box[1]:.2f} in, "
                     f"top {cv.star_box[1]:.2f} in from the canvas top, {gap:.0f} mm above the foam (as drawn)")
    return cv


def mirror_canvas(cv, name, design):
    m = Canvas(name, cv.lab[:, ::-1].copy(), cv.roles[:, ::-1].copy(), cv.foam[:, ::-1].copy(),
               cv.star[:, ::-1].copy(), [(r, np.c_[design.page_w - p[:, 0], p[:, 1]]) for r, p in cv.outlines],
               cv.y0, [f"mirror of the {cv.name} canvas"])
    m.white_lines = cv.white_lines[:, ::-1].copy()
    if hasattr(cv, "star_box"):
        x0, y0, x1, y1 = cv.star_box
        m.star_box = (design.page_w - x1, y0, design.page_w - x0, y1)
    return m


def load_gray(drawing):
    if isinstance(drawing, np.ndarray):
        a = drawing
        return cv2.cvtColor(a, cv2.COLOR_RGB2GRAY) if a.ndim == 3 else a
    return np.array(Image.open(drawing).convert("L"))


def compose(drawing, design=None, mockup=None, log=print):
    """drawing (photo path or array) -> ({left, middle, right: Canvas}, info)."""
    design = design or Design()
    frames = T.trace_drawing(load_gray(drawing))
    F = dict(zip(CANVASES, frames))
    lay = plan_layout(frames, design)
    side, other = lay["side"], lay["mirror"]
    out = {"middle": build_canvas("middle", F["middle"], lay["y0"]["middle"], design),
           side: build_canvas(side, F[side], lay["y0"]["side"], design)}
    out[other] = mirror_canvas(out[side], other, design)
    info = dict(lay)
    info["frames"] = frames
    info["roles"] = {n: {T.ROLE_NAMES[r]: sum(1 for v in F[n].roles.values() if v == r) for r in T.ROLE_NAMES}
                     for n in CANVASES}
    info["frame_h_in"] = {n: round(F[n].h_in, 2) for n in CANVASES}
    info["foam_top_in"] = {"middle": round(foam_top(F["middle"]) - lay["y0"]["middle"], 2),
                           side: round(foam_top(F[side]) - lay["y0"]["side"], 2)}
    if mockup is not None:
        info["mockup"] = mockup_palette(mockup)
    return out, info


# ---------------------------------------------------------------- stencils

def smooth_bool(mask, sigma_mm=0.8):
    from .trace import smooth_mask
    return smooth_mask(mask.astype(np.uint8), sigma_mm, px_per_mm=PX_MM).astype(bool)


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
    # pink slivers too thin to cut (the tips of the wedges between lines) go to the white next to them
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


# ---------------------------------------------------------------- pictures

def colour_image(lab, accent=None):
    pal = dict(PAINT)
    if accent:
        pal[ACCENT] = accent
    img = np.zeros(lab.shape + (3,), np.uint8)
    for k, h in pal.items():
        img[lab == k] = hexrgb(h)
    return img


LAYERS = [(1, "water", WATER), (2, "stars", STAR), (3, "foam", WHITE)]


def state_after(cv, step):
    """Labels of the canvas as painted after stencil `step` (0 = base coat),
    from the cut windows (cv.win, filled from the cut paths)."""
    lab = np.full(cv.lab.shape, SKY)
    for num, _, k in LAYERS[:step]:
        lab[cv.win[num]] = k
    return lab


def render_canvas(cv, scale=0.5, accent=None):
    """The finished canvas (from the cut windows, cropped to the canvas)."""
    img = Image.fromarray(crop_canvas(colour_image(state_after(cv, 3), accent)))
    w, h = img.size
    return img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


def overlay_picture(cv, frame, mirrored=False, ppi=60):
    """The pencil drawing (this canvas's window of its frame) with the traced, smoothed outlines in red.
    For the mirrored canvas: its own drawing under the mirrored outlines of the traced side."""
    from crafts.common import font
    D = frame.dark
    W, H = int(PAGE_W_IN * ppi), int(PAGE_H_IN * ppi)
    k = ppi / T.R
    M = np.float32([[k, 0, 0], [0, k, -cv.y0 * ppi]])
    g = cv2.warpAffine(255 - np.clip(D * 3, 0, 255).astype(np.uint8), M, (W, H), flags=cv2.INTER_AREA,
                       borderValue=255)
    g = (150 + g.astype(np.float32) * 105 / 255).astype(np.uint8)       # the pencil, a little faded
    img = cv2.cvtColor(g, cv2.COLOR_GRAY2RGB)
    for _, p in cv.outlines:
        q = np.round(p * ppi * 4).astype(np.int32)
        cv2.polylines(img, [q], True, (220, 0, 0), 2, cv2.LINE_AA, shift=2)
    pad, top = 16, 46
    out = Image.new("RGB", (W + 2 * pad, H + top + pad), "white")
    out.paste(Image.fromarray(img), (pad, top))
    d = ImageDraw.Draw(out)
    t = (f"{cv.name.title()}: red = the traced, smoothed outlines on your drawing" if not mirrored else
         f"{cv.name.title()}: red = the mirrored traced outlines on your {cv.name} drawing")
    d.text((pad, 8), t, font=font("sans", 15), fill=(30, 30, 30))
    d.text((pad, 26), f"canvas window: frame rows {cv.y0:.2f}-{cv.y0 + PAGE_H_IN:.2f} in", font=font("sans", 13),
           fill=(90, 90, 90))
    return out


def stencil_preview(cv, step, scale=0.25):
    """Two panels: the 12 x 15 in sheet laid on the canvas (vinyl, windows showing the paint going on, cut
    lines red, the canvas edge dashed), and the canvas after this step."""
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


def triptych(canvases, info, gap_in=1.0, scale=0.25):
    """The three painted canvases side by side, gap_in apart, with the foam heights at the seams marked."""
    from crafts.common import font
    ims = [Image.fromarray(crop_canvas(colour_image(state_after(canvases[n], 3)))) for n in CANVASES]
    W, H = ims[0].size
    w, h = int(W * scale), int(H * scale)
    g = int(gap_in * RES * scale)
    pad = 30
    out = Image.new("RGB", (3 * w + 2 * g + 2 * pad, h + 2 * pad + 50), "white")
    for i, im in enumerate(ims):
        out.paste(im.resize((w, h), Image.LANCZOS), (pad + i * (w + g), pad))
    d = ImageDraw.Draw(out)
    k = RES * scale
    s = info["seams"]
    f12 = font("sans", 12)
    for xs, mid, sid in ((pad + w, s["middle_left_edge_in"], s["side_inner_edge_in"]),
                         (pad + 2 * w + g, s["middle_right_edge_in"], s["side_inner_edge_in"])):
        left_vals, right_vals = (sid, mid) if xs == pad + w else (mid, sid)
        for yv in left_vals:
            d.line([(xs - 14, pad + yv * k), (xs, pad + yv * k)], fill=(30, 30, 30), width=2)
        for yv in right_vals:
            d.line([(xs + g, pad + yv * k), (xs + g + 14, pad + yv * k)], fill=(30, 30, 30), width=2)
        d.text((xs + 3, pad + mid[0] * k - 14), f"{left_vals[0]:.2f}|{right_vals[0]:.2f}", font=f12, fill=(40, 40, 40))
    d.text((pad, h + pad + 6), f"Foam at the seams (in from the top, side | middle): see the ticks. The {info['side']} "
           f"canvas window is nudged {info['nudge_in']:+.2f} in against the middle's so they meet; the "
           f"{info['mirror']} canvas is its mirror.", font=font("sans", 14), fill=(30, 30, 30))
    d.text((pad, h + pad + 26), f"Canvases {gap_in:g} in apart.", font=font("sans", 14), fill=(30, 30, 30))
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


def write_project(drawing, folder, name="Canvases: stars on waves", design=None, mockup=None, log=print):
    """Trace, compose, cut the stencils, and write the vinyl project into folder."""
    design = design or Design()
    canvases, info = compose(drawing, design, mockup=mockup, log=log)
    frames = dict(zip(CANVASES, info["frames"]))
    side, other = info["side"], info["mirror"]
    folder = Path(folder)
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "pages").mkdir(parents=True)
    report = {"canvases": {}}
    svgs = {}
    for cname in (side, "middle", other):
        cv = canvases[cname]
        cv.win, cv.paths, cv.svg = {}, {}, {}
        wins, wnotes = ({}, []) if cname == other else stencil_windows(cv)
        cv.notes += wnotes
        for num, lname, colour in LAYERS:
            if cname == other:
                text = mirror_svg(svgs[(side, lname)])
                paths = svg_groups(text)["windows"]
            else:
                paths = mask_paths(wins[lname])
                text = cut_svg(paths, f"{cname}-{num}-{lname}")
            svgs[(cname, lname)] = text
            cv.svg[num], cv.paths[num] = text, paths
            cv.win[num] = fill_paths(paths, cv.lab.shape)
        report["canvases"][cname] = {"notes": cv.notes, "window_y0_in": round(cv.y0, 3)}
    pages = []
    for cname in CANVASES:
        cv = canvases[cname]
        render_canvas(cv, 0.5).save(folder / f"canvas-{cname}.png")
        overlay_picture(cv, frames[cname], mirrored=cname == other).save(folder / f"canvas-overlay-{cname}.png")
        for num, lname, colour in LAYERS:
            pid = f"{cname}-{num}-{lname}"
            d = folder / "pages" / pid
            d.mkdir(parents=True)
            (d / "cut.svg").write_text(cv.svg[num])
            stencil_preview(cv, num).save(d / "preview.png")
            paths = cv.paths[num]
            islands = count_islands(paths)
            desc = (f"{cname.title()} canvas, stencil {num} of 3: {PAINT_NAMES[colour]} ({PAINT[colour]}). "
                    f"{SHEET_W_IN:g} x {SHEET_H_IN:g} in sheet (canvas centred), {len(paths)} window outline"
                    f"{'s' if len(paths) != 1 else ''}"
                    + (f", {islands} islands (keep them: transfer tape)" if islands else "")
                    + (f". Mirror of the {side} canvas's stencil." if cname == other else "."))
            pages.append({"id": pid, "title": f"{cname.title()} {num}: {lname}", "description": desc,
                          "paper": "vinyl", "cut": f"pages/{pid}/cut.svg", "preview": f"pages/{pid}/preview.png",
                          "stickers": len(paths), "steps": stencil_steps(num, PAINT_NAMES[colour]),
                          "group": cname, "group_title": f"{cname.title()} canvas"})
    triptych(canvases, info).save(folder / "canvas-foam-continuity.png")
    inst = instructions(canvases, info, design)
    inst[0].save(folder / "instructions.pdf", "PDF", resolution=150.0, save_all=True, append_images=inst[1:])
    notes = notes_text(info, report)
    job = {"name": name, "created": datetime.datetime.now().replace(microsecond=0).isoformat(),
           "page": f"{SHEET_W_IN:g}x{SHEET_H_IN:g}in", "labels": "none", "paper": "vinyl",
           "description": ("Painting stencils for three 11 x 14 in canvases (portrait), traced from the pencil "
                           "drawing and cut from low-tack vinyl: base coat baby blue, then per canvas stencil 1 "
                           "water (dark pink), 2 stars (pale pink), 3 foam (white). instructions.pdf has the "
                           "order, colours and alignment."),
           "notes": notes, "instructions": "instructions.pdf", "preview": "canvas-foam-continuity.png",
           "steps": STEPS, "pages": pages}
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    rep = {k: v for k, v in info.items() if k != "frames"}
    rep["design"] = dict(vars(design))
    rep.update(report)
    (folder / "report.json").write_text(json.dumps(rep, indent=2, default=float) + "\n")
    log(f"{folder}  ({len(pages)} pages)")
    return folder, canvases, info, report


def notes_text(info, report):
    s = info["seams"]
    dv = info["deviation_on_canvas_mm"]
    traced = [n for n in CANVASES if n != info["mirror"]]
    lines = [f"Traced from the pencil drawing (frame width = 11 in); the {info['side']} canvas is traced and the "
             f"{info['mirror']} canvas is its exact mirror.",
             f"Smoothed outlines vs the middle of the pencil lines, on the canvases: 99% within "
             + ", ".join(f"{n} {dv[n]['p99']:.1f} mm" for n in traced)
             + "; largest " + ", ".join(f"{n} {dv[n]['max']:.1f} mm" for n in traced)
             + " (where two strokes run together into one, at crescent and wedge tips), "
             + ", ".join(f"{n} {dv[n]['max_away']:.1f} mm" for n in traced) + " away from those.",
             f"Side canvas window nudged {info['nudge_in']:+.2f} in against the middle's so the foam meets at the "
             f"seams: middle edges {s['middle_left_edge_in']} / {s['middle_right_edge_in']} in, side inner edge "
             f"{s['side_inner_edge_in']} in (top, bottom from the canvas top)."]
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
              f"base coat, then three vinyl stencils per canvas, in this order. The {info['mirror']} canvas is "
              f"the mirror of the {info['side']} one.")
    tw = (W - 2 * M - 40) // 3
    row = Image.new("RGB", (W - 2 * M, int(tw * design.page_h / design.page_w) + 2), "white")
    for i, n in enumerate(CANVASES):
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
        use = {SKY: "base coat over the whole canvas; also the crescents and strips (left uncovered)",
               WATER: "stencil 1: the water", STAR: "stencil 2: the stars",
               WHITE: "stencil 3: the foam bubbles and the water lines"}[k]
        d.text((M + 75, s.y + 6), f"{PAINT_NAMES[k]} {PAINT[k]}: {use}", font=f, fill=(30, 30, 30))
        s.y += 44
    s.y += 6
    s.note("Mix the paints to match the chips on screen or a print; a canvas already painted another blue "
           "(brighter than #86CEFD) gets one or two coats of baby blue first, so the crescents match the sky.")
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
    sm = info["seams"]
    s.note(f"Foam at the seams, inches from the top: middle canvas edges {sm['middle_left_edge_in']} and "
           f"{sm['middle_right_edge_in']}, side canvases' inner edges {sm['side_inner_edge_in']}.")
    pages.append(s.done())

    s = Sheet("Step by step, per canvas", "Left to right: after stencil 1 (water), 2 (stars), 3 (foam). "
              "Pencil dots: through the two small circles near the top corners.")
    cw = (W - 2 * M - 60) // 4
    ch = int(cw * design.page_h / design.page_w)
    f = font("sans", 17)
    for n in CANVASES:
        cv = canvases[n]
        s.d.text((M, s.y), f"{n.title()} canvas" + (f" (mirror of the {info['side']})" if n == info["mirror"] else ""),
                 font=font("bold", 19), fill=(30, 30, 30))
        s.y += 26
        for i in range(3):
            lab = state_after(cv, i + 1)
            im = Image.fromarray(crop_canvas(colour_image(lab))).resize((cw, ch), Image.LANCZOS)
            x = M + i * (cw + 20)
            s.img.paste(im, (x, s.y))
            d2 = ImageDraw.Draw(s.img)
            for cx_, cy_ in REG_IN:
                r = REG_D_IN / 2 * cw / design.page_w
                px_, py_ = x + cx_ * cw / design.page_w, s.y + cy_ * ch / design.page_h
                d2.ellipse([px_ - r - 1, py_ - r - 1, px_ + r + 1, py_ + r + 1], outline=(220, 0, 0))
            s.d.text((x, s.y + ch + 3), ["1 water", "2 stars", "3 foam"][i], font=f, fill=(90, 90, 90))
        s.y += ch + 34
    pages.append(s.done())
    return pages


# ---------------------------------------------------------------- drawn stand-ins (tests, docs)

def demo_shapes():
    """The stand-in drawing's shapes per frame, in frame inches (11 x DEMO_H): {'left'|'middle': {...}}.
    Bubbles are (cx, cy, a, b) ellipses, back to front; stars (cx, cy, R, r, rotation deg)."""
    return {
        "left": {"star": (4.6, 8.6, 2.7, 1.25, -14),
                 "bubbles": [(-0.6, 13.2, 2.4, 1.2), (4.0, 13.7, 2.6, 1.55), (8.4, 12.9, 2.0, 1.45),
                             (11.6, 12.4, 1.4, 1.25)],
                 "arcs": [(1.0, 20.0, 5.0), (1.6, 20.4, 4.4), (13.5, 21.0, 7.6)]},
        "middle": {"star": (5.5, 6.4, 3.1, 1.4, 0),
                   "bubbles": [(-0.3, 11.5, 2.3, 1.1), (11.3, 11.5, 2.3, 1.1), (3.0, 11.2, 1.2, 1.15),
                               (8.0, 11.2, 1.2, 1.15), (5.5, 11.6, 1.45, 1.7)],
                   "fan": [(1.0, 12.4), (2.2, 12.5), (3.6, 12.5), (4.6, 13.0), (6.4, 13.0), (7.4, 12.5),
                           (8.8, 12.5), (10.0, 12.4)], "fan_to": (5.5, 19.5)},
    }


DEMO_H = 21.5


def _star_pts(cx, cy, Ro, Ri, rot, n=10):
    pts = []
    for i in range(n):
        rr = Ro if i % 2 == 0 else Ri
        a = math.radians(rot - 90 + 36 * i)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return np.array(pts)


def _ellipse_pts(cx, cy, a, b, n=360):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[cx + a * np.cos(t), cy + b * np.sin(t)]


def _inside_ell(P, e):
    cx, cy, a, b = e
    return ((P[:, 0] - cx) / a) ** 2 + ((P[:, 1] - cy) / b) ** 2 < 1


def demo_frame_strokes(name):
    """[polyline (frame inches)] of the stand-in drawing of one frame ('left' or 'middle')."""
    S = demo_shapes()[name]
    strokes = []
    st = _star_pts(*S["star"])
    strokes.append(np.vstack([st, st[:1]]))
    bubs = S["bubbles"]
    for k, e in enumerate(bubs):                     # each bubble: the parts not behind a later (front) bubble
        P = _ellipse_pts(*e)
        hidden = np.zeros(len(P), bool)
        for f in bubs[k + 1:]:
            hidden |= _inside_ell(P, f)
        P = np.vstack([P, P[:1]])
        hidden = np.r_[hidden, hidden[:1]]
        run = []
        for p, h in zip(P, hidden):
            if h:
                if len(run) > 1:
                    strokes.append(np.array(run))
                run = []
            else:
                run.append(p)
        if len(run) > 1:
            strokes.append(np.array(run))

    def under_foam(P):
        ok = np.ones(len(P), bool)
        for e in bubs:
            ok &= ~_inside_ell(P, e)
        # below the foam: under the lowest bubble edge at this x (or the bottom of the foam row)
        return ok

    def add_clipped(P):
        ok = under_foam(P) & (P[:, 1] > 11.0)
        run = []
        for p, o in zip(P, ok):
            if o:
                run.append(p)
            else:
                if len(run) > 1:
                    strokes.append(np.array(run))
                run = []
        if len(run) > 1:
            strokes.append(np.array(run))

    for cx, cy, r in S.get("arcs", []):
        t = np.linspace(np.pi, 2 * np.pi, 400)
        add_clipped(np.c_[cx + r * np.cos(t), cy + r * np.sin(t)])
    if "fan" in S:
        tx, ty = S["fan_to"]
        for x0, y0 in S["fan"]:
            t = np.linspace(0, 1, 200)[:, None]
            c = np.array([x0 + 0.6 * (tx - x0), y0 + 0.1 * (ty - y0)])
            P = (1 - t) ** 2 * [x0, y0 - 0.6] + 2 * (1 - t) * t * c + t * t * [tx, ty]
            add_clipped(P)
        add_clipped(np.c_[np.full(50, tx), np.linspace(ty, DEMO_H + 0.2, 50)])
    return strokes


def demo_drawing(w=2600, h=1700, ppi=60, tilt=0.02, stray=True, seed=3):
    """A drawn stand-in for the photo of the outline drawing (for tests and docs, never a user's picture):
    three pencil frames on paper, slightly out of square, with uneven light.  The right frame is the left
    one mirrored, drawn a little less cleanly (wobble and a stray mark)."""
    rng = np.random.default_rng(seed)
    W = int(11 * ppi)
    H = int(DEMO_H * ppi)
    gap = (w - 3 * W) // 4
    top = (h - H) // 2
    ss = 2
    img = Image.new("L", (w * ss, h * ss), 255)
    d = ImageDraw.Draw(img)
    lw = 3 * ss
    pencil = 70

    def draw(P, ox, mirror=False, wobble=0.0):
        P = np.asarray(P, float).copy()
        if mirror:
            P[:, 0] = 11 - P[:, 0]
        if wobble:
            n = len(P)
            P += np.c_[np.sin(np.arange(n) / 7.0), np.cos(np.arange(n) / 9.0)] * wobble
        q = [((ox + x * ppi) * ss, (top + y * ppi) * ss) for x, y in P]
        d.line(q, fill=pencil, width=lw, joint="curve")

    for k, name in enumerate(CANVASES):
        ox = gap + k * (W + gap)
        d.rectangle([ox * ss, top * ss, (ox + W) * ss, (top + H) * ss], outline=pencil, width=lw)
        src = "middle" if name == "middle" else "left"
        for P in demo_frame_strokes(src):
            P = P[(P[:, 0] > -0.05) & (P[:, 0] < 11.05) & (P[:, 1] < DEMO_H)] if len(P) else P
            if len(P) > 1:
                draw(P, ox, mirror=name == "right", wobble=0.03 if name == "right" else 0.0)
        if name == "right" and stray:
            draw([(0.3, 12.0), (0.9, 12.25), (1.0, 12.6)], ox)
            draw([(9.0, 4.0), (9.4, 4.3)], ox)
    img = img.resize((w, h), Image.LANCZOS)
    a = np.asarray(img, np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    light = 215 + 25 * (xx / w) - 15 * (yy / h)
    a = a / 255.0 * light + rng.normal(0, 2.0, a.shape)
    # a slightly tilted camera
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[w * tilt, h * tilt], [w * (1 - tilt * 0.5), 0], [w, h * (1 - tilt)], [0, h]])
    a = cv2.warpPerspective(np.clip(a, 0, 255).astype(np.uint8), cv2.getPerspectiveTransform(src, dst), (w, h),
                            borderValue=200)
    return a


def demo_mockup(w=1536, h=1024, ss=2):
    """A drawn stand-in for a flat-colour mockup (only its colours are used: the report's palette)."""
    W, H = w * ss, h * ss
    im = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(im)
    P = lambda v: v * ss
    sky, pink, star, white, acc = (hexrgb(REF[k]) for k in (SKY, WATER, STAR, WHITE, ACCENT))
    for x0, x1 in ((17, 508), (517, 1020), (1028, 1519)):
        d.rectangle([P(x0), P(67), P(x1), P(953)], fill=sky)
        d.rectangle([P(x0), P(600), P(x1), P(953)], fill=pink)
        d.polygon([(P(x0 + 100), P(400)), (P(x0 + 250), P(150)), (P(x0 + 400), P(400))], fill=star)
        d.ellipse([P(x0 + 60), P(520), P(x0 + 260), P(700)], fill=white)
        d.ellipse([P(x0 + 100), P(620), P(x0 + 220), P(680)], fill=acc)
        d.line([(P(x0 + 50), P(800)), (P(x1 - 50), P(900))], fill=white, width=P(6))
    return np.array(im.resize((w, h), Image.LANCZOS))


def make(drawing, name="Canvases: stars on waves", slug="canvases-stars-on-waves", jobs_dir=None, date=None,
         overwrite=False, mockup=None, side="auto", log=print):
    folder = J.jobs_dir(jobs_dir) / f"{date or datetime.date.today().isoformat()}-{slug}"
    if folder.exists() and not overwrite:
        raise FileExistsError(f"{folder} exists (use --overwrite, or --slug for a new job)")
    return write_project(drawing, folder, name, design=Design(side=side), mockup=mockup, log=log)
