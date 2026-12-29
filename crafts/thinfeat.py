"""Thin features of a letter outline at its final size: find, trim or thicken them.

Paper parts narrower than about 7 mm (a hairline, the tapering tip of a swash, a sharp spur) cannot
carry a wall and tear when painted.  The outline is rasterised (RES inches per pixel) and opened
with a disc of diameter `min_feature` (erode then dilate, both from exact distance transforms):
what the opening removes is thinner than the limit.  Square-ish corners also lose a sliver to the
opening; a removed part counts only if it sticks out of the opened shape by more than half the
disc's radius (a 90 degree corner sticks out 0.41 r, a 60 degree point r).

  trim     the thin parts are cut away (the opened shape, corners kept sharp elsewhere)
  thicken  discs of the limit's diameter are added along the middle line (the ridge of the distance
           transform) of every thin part: each thin stretch becomes min_feature wide, its tip a round
           end; the joins are smoothed with a small closing near the change only

Narrow gaps (closing minus the shape) are reported, not changed.  The result is traced back to
polylines (y up, inches), smoothed by a few pixels.  All coordinates are letter space, inches.
"""

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

RES = 0.005                    # inches per pixel
PROTRUDE = 0.5                 # a removed part counts if it sticks out more than this x the disc radius
MIN_AREA_PX = 6


@dataclass
class Change:
    kind: str                  # thickened | trimmed | below limit | narrow gap
    x: float                   # letter space, inches (y up)
    y: float
    width_in: float            # widest point of the thin part (or of the gap) before treatment
    where: str = ""

    def text(self, label=""):
        mm = self.width_in * 25.4
        what = {"thickened": f"thickened (was {mm:.1f} mm wide)",
                "trimmed": f"trimmed off (was {mm:.1f} mm wide)",
                "below limit": f"still below the limit ({mm:.1f} mm)",
                "narrow gap": f"narrow gap ({mm:.1f} mm)"}[self.kind]
        return f"{label}{': ' if label else ''}{self.where} ({self.x:.1f}, {self.y:.1f} in): {what}"


@dataclass
class Result:
    polys: list                         # treated closed polylines, inches, y up
    changes: list = field(default_factory=list)
    changed: bool = False
    before: np.ndarray = None           # masks for pictures (row 0 = top)
    after: np.ndarray = None
    origin: tuple = (0.0, 0.0)          # letter-space inches of pixel (0, 0)'s centre, x and top y
    res: float = RES

    def to_px(self, x, y):
        return ((x - self.origin[0]) / self.res, (self.origin[1] - y) / self.res)


def _disc_erode(mask, r):
    """Pixels whose distance to the outside is more than r."""
    if not mask.any():
        return mask.copy()
    d = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return d > r


def _disc_dilate(mask, r):
    if not mask.any():
        return mask.copy()
    d = cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return d <= r


def rasterise(polys, res=RES, margin=0.5):
    """Non-zero winding fill (overlapping contours of a font glyph are united).  Returns (mask, origin)."""
    xs = [p[0] for c in polys for p in c]
    ys = [p[1] for c in polys for p in c]
    x0, y1 = min(xs) - margin, max(ys) + margin
    w = int(math.ceil((max(xs) + margin - x0) / res)) + 1
    h = int(math.ceil((y1 - (min(ys) - margin)) / res)) + 1
    acc = np.zeros((h, w), np.int32)
    S = 4                                   # subpixel bits for fillPoly
    for c in polys:
        a = np.array([[round((x - x0) / res * (1 << S)), round((y1 - y) / res * (1 << S))] for x, y in c], np.int64)
        m = np.zeros((h, w), np.uint8)
        cv2.fillPoly(m, [a.astype(np.int32)], 1, lineType=cv2.LINE_8, shift=S)
        sgn = 1 if _area(c) > 0 else -1
        acc += sgn * m.astype(np.int32)
    return acc != 0, (x0, y1)


def _area(c):
    return 0.5 * sum(c[i][0] * c[(i + 1) % len(c)][1] - c[(i + 1) % len(c)][0] * c[i][1] for i in range(len(c)))


def _where(cx, cy, bbox):
    x0, y0, x1, y1 = bbox
    fx = (cx - x0) / max(1e-9, x1 - x0)
    fy = (cy - y0) / max(1e-9, y1 - y0)
    v = "top" if fy > 0.67 else "bottom" if fy < 0.33 else "middle"
    h = "left" if fx < 0.33 else "right" if fx > 0.67 else "centre"
    return "centre" if (v, h) == ("middle", "centre") else f"{v} {h}" if h != "centre" else v


def _ridge(dist, tol=0.001):
    """Middle line of the shape: pixels at least as far from the edge as both neighbours across
    some direction (horizontal, vertical or a diagonal), and farther than one of them (a flat run
    along a stroke is not a ridge across it).  Works on tapering strokes, where the
    distance keeps rising along the stroke and a plain local maximum never fires."""
    p = np.pad(dist, 1, mode="constant")
    c = p[1:-1, 1:-1]
    out = np.zeros(dist.shape, bool)
    for (ay, ax), (by, bx) in (((0, 1), (2, 1)), ((1, 0), (1, 2)), ((0, 0), (2, 2)), ((0, 2), (2, 0))):
        a = p[ay:ay + dist.shape[0], ax:ax + dist.shape[1]]
        b = p[by:by + dist.shape[0], bx:bx + dist.shape[1]]
        out |= (c >= a - tol) & (c >= b - tol) & ((c - a > 0.2) | (c - b > 0.2))
    return out


def thin_parts(mask, r):
    """Components of (mask minus its opening) that stick out more than PROTRUDE * r.
    Returns (labels image, [component ids], opened)."""
    opened = _disc_dilate(_disc_erode(mask, r), r) & mask
    diff = mask & ~opened
    n, lab, stats, _ = cv2.connectedComponentsWithStats(diff.astype(np.uint8), connectivity=8)
    if n <= 1:
        return lab, [], opened
    away = cv2.distanceTransform((~opened).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE) \
        if opened.any() else np.full(mask.shape, 1e9, np.float32)
    keep = []
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_AREA] < MIN_AREA_PX:
            continue
        if float(away[lab == k].max()) > PROTRUDE * r:
            keep.append(k)
    return lab, keep, opened


def narrow_gaps(mask, r):
    closed = _disc_erode(_disc_dilate(mask, r), r) | mask
    gap = closed & ~mask
    n, lab, stats, _ = cv2.connectedComponentsWithStats(gap.astype(np.uint8), connectivity=8)
    out = []
    if n <= 1:
        return out
    away = cv2.distanceTransform(closed.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    inner = cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_AREA] < MIN_AREA_PX:
            continue
        sel = lab == k
        if float(away[sel].max()) > PROTRUDE * r:
            out.append((sel, 2 * float(inner[sel].max())))
    return out


def treat(polys, min_feature_in, mode="thicken", res=RES):
    """Find (and trim or thicken) parts thinner than min_feature_in.  mode: thicken | trim | none."""
    if mode not in ("thicken", "trim", "none"):
        raise ValueError(f"thin treatment {mode!r}: thicken, trim or none")
    r = min_feature_in / 2 / res
    margin = min_feature_in + 0.1
    mask, origin = rasterise(polys, res, margin)
    xs = [p[0] for c in polys for p in c]
    ys = [p[1] for c in polys for p in c]
    bbox = (min(xs), min(ys), max(xs), max(ys))

    def to_in(px, py):
        return origin[0] + px * res, origin[1] - py * res

    inside = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    lab, comps, opened = thin_parts(mask, r)
    changes = []
    out = mask.copy()
    if comps and mode != "none":
        thin = np.isin(lab, comps)
        if mode == "trim":
            out = mask & ~thin
            out = _disc_dilate(_disc_erode(out, 2), 2) & out         # crumbs left at the cut
        else:
            for _ in range(3):                      # a tip can need a second pass
                zone = _disc_dilate(thin, 2) & out
                dist = cv2.distanceTransform(out.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
                ridge = _ridge(dist) & zone & (dist > 0.5)
                add = _disc_dilate(ridge, r)
                grown = out | add
                near = _disc_dilate(add & ~out, r)
                closed = _disc_erode(_disc_dilate(grown, r * 0.5), r * 0.5)
                out = grown | (closed & near)
                lab_, comps_, _ = thin_parts(out, r * 0.97)
                if not comps_:
                    break
                thin = np.isin(lab_, comps_)
        # light smoothing of the traced edge happens in trace()
    for k in comps:
        sel = lab == k
        yy, xx = np.nonzero(sel)
        i = int(np.argmax(inside[sel]))
        width = 2 * float(inside[sel].max()) * res
        cx, cy = to_in(float(xx.mean()), float(yy.mean()))
        kind = {"thicken": "thickened", "trim": "trimmed", "none": "below limit"}[mode]
        changes.append(Change(kind, round(cx, 2), round(cy, 2), width, _where(cx, cy, bbox)))
        del i
    if mode != "none" and comps:
        lab2, comps2, _ = thin_parts(out, r * 0.97)
        for k in comps2:
            sel = lab2 == k
            yy, xx = np.nonzero(sel)
            cx, cy = to_in(float(xx.mean()), float(yy.mean()))
            d2 = cv2.distanceTransform(out.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
            changes.append(Change("below limit", round(cx, 2), round(cy, 2), 2 * float(d2[sel].max()) * res,
                                  _where(cx, cy, bbox)))
    for sel, w in narrow_gaps(out, r):
        yy, xx = np.nonzero(sel)
        cx, cy = to_in(float(xx.mean()), float(yy.mean()))
        changes.append(Change("narrow gap", round(cx, 2), round(cy, 2), w * res, _where(cx, cy, bbox)))
    changed = bool(comps) and mode != "none"
    new_polys = trace(out, origin, res) if changed else [list(c) for c in polys]
    return Result(new_polys, changes, changed, mask, out, origin, res)


def trace(mask, origin, res, sigma_px=1.5):
    """Mask -> closed polylines in inches (y up): every outer edge and hole, smoothed by sigma_px."""
    m = mask.astype(np.uint8) * 255
    contours, _ = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in contours:
        a = c[:, 0, :].astype(np.float64)
        if len(a) < 8:
            continue
        a = _smooth_closed(a, sigma_px)
        pts = [(origin[0] + x * res, origin[1] - y * res) for x, y in a]
        if abs(_area(pts)) < (4 * res) ** 2:
            continue
        out.append(pts)
    return out


def _smooth_closed(a, sigma):
    n = len(a)
    k = int(math.ceil(3 * sigma))
    w = np.exp(-0.5 * (np.arange(-k, k + 1) / sigma) ** 2)
    w /= w.sum()
    idx = (np.arange(n)[:, None] + np.arange(-k, k + 1)[None, :]) % n
    return (a[idx] * w[None, :, None]).sum(axis=1)
