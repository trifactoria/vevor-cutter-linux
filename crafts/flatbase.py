"""Flat bottoms for paper letters that stand on a desk (`vevor-crafts letters --flat-base [IN]`).

A letter with a round or pointed bottom (U, C, O, a lowercase y ...) rocks or rolls.  The outline is
cut flat along a horizontal line a little above its lowest point; the stretch of wall strip that runs
along that straight edge becomes the BASE plate (a strip segment of its own, the flat width x the
depth, with its own glue tabs to both faces and its joints folded up at the two corners), so the box
has a true flat bottom.

Where the trim goes (`plan_cut`):
- a bottom that is already a flat bar (at 1 mm above the lowest point the outline is at least 1 in
  wide and at least 60 % as wide as at the requested height, as the foot of an L) is only trued up:
  trimmed 1 mm, so it keeps its shape;
- otherwise it is trimmed at the requested height (default 0.35 in); if the flat edge there is
  narrower than 1 in, deeper (in 0.05 in steps, at most 1 in) until it is 1 in wide.

The standing check (`stability`) is 2D: the centre of the face's area (the letter's silhouette, the
centre of mass of a box of even depth) must project inside the contact span (the flat edges).  When it
falls outside, or within STABLE_MARGIN_IN of an end, or the contact is narrower than 1 in, the letter
gets a FOOT (`foot_span`, `build_foot`): a plate 1.5 x the contact width (at least 1 in, and reaching
0.5 in past the centre of mass either way), cut double (one piece folded in half and glued flat) and
glued under the base.
"""

import math
from dataclasses import dataclass

DEFAULT_FLAT_IN = 0.35
MIN_BASE_IN = 1.0            # a flat bottom narrower than this is trimmed deeper (or gets a foot)
FLAT_TOL_IN = 1.0 / 25.4     # a flat bar is only trued up: trimmed this much
FLAT_BAR_SHARE = 0.6         # ... when it is at least this share of the width at the requested height
MAX_DEEP_IN = 1.0            # never trim deeper than this to widen the base
DEEP_STEP_IN = 0.05
STABLE_MARGIN_IN = 0.15      # the centre of mass must be this far inside the contact span, else a foot
FOOT_FACTOR = 1.5            # foot width / contact width
FOOT_REACH_IN = 0.5          # the foot reaches at least this far past the centre of mass either way


class FlatBaseError(ValueError):
    pass


def _area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def widest_at(outer, y):
    """Widest interval (x0, x1) of the closed polygon `outer` on the horizontal line y (None if none)."""
    xs = []
    n = len(outer)
    for i in range(n):
        a, b = outer[i], outer[(i + 1) % n]
        if (a[1] > y) != (b[1] > y):
            xs.append(a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]))
    xs.sort()
    iv = [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]
    return max(iv, key=lambda t: t[1] - t[0]) if iv else None


def _width(outer, y):
    w = widest_at(outer, y)
    return 0.0 if w is None else w[1] - w[0]


@dataclass
class CutPlan:
    trim_in: float          # height of the cut above the lowest point
    kind: str               # "flat bar" (trued up) | "trimmed" | "trimmed deeper"
    width_in: float         # widest flat edge at the cut


def plan_cut(polys, flat_in=DEFAULT_FLAT_IN):
    """Where to cut the part `polys` (outer first or largest, y up): a CutPlan."""
    outer = max(polys, key=lambda p: abs(_area(p)))
    ymin = min(p[1] for p in outer)
    w_tol = _width(outer, ymin + FLAT_TOL_IN)
    w_req = _width(outer, ymin + flat_in)
    if w_tol >= MIN_BASE_IN and w_tol >= FLAT_BAR_SHARE * w_req:
        return CutPlan(FLAT_TOL_IN, "flat bar", float(w_tol))
    h = flat_in
    while _width(outer, ymin + h) < MIN_BASE_IN and h + DEEP_STEP_IN <= MAX_DEEP_IN + 1e-9:
        h += DEEP_STEP_IN
    kind = "trimmed" if abs(h - flat_in) < 1e-9 else "trimmed deeper"
    return CutPlan(h, kind, float(_width(outer, ymin + h)))


def cut_ring(pts, yc):
    """The outer contour (ccw, y up) cut along y = yc: every stretch below the line is replaced by a
    straight edge on it.  Returns (points, [(xa, xb)] flat edges, left to right)."""
    n = len(pts)
    above = [p[1] >= yc for p in pts]
    if all(above):
        return list(pts), []
    if not any(above):
        raise FlatBaseError("the whole contour is below the flat base line")
    k = above.index(True)
    P = pts[k:] + pts[:k]
    out, flats, down = [], [], None
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        ia, ib = a[1] >= yc, b[1] >= yc
        if ia:
            out.append(a)
        if ia != ib:
            x = a[0] + (b[0] - a[0]) * (yc - a[1]) / (b[1] - a[1])
            out.append((x, yc))
            if ia:
                down = x
            else:
                if x < down:
                    raise FlatBaseError("the contour dips below the base line from inside")
                flats.append((down, x))
    clean = []
    for p in out:
        if not clean or math.dist(p, clean[-1]) > 1e-9:
            clean.append(p)
    if len(clean) > 1 and math.dist(clean[0], clean[-1]) <= 1e-9:
        clean.pop()
    return clean, sorted(flats)


def cut_part(polys, flat_in=DEFAULT_FLAT_IN):
    """A glyph part (outer + holes, y up, inches) cut flat at the bottom.  Returns (polys, flats, plan):
    the cut contours (outer ccw first, then the holes that are kept), the flat edges [(xa, xb)] at the
    new lowest y, and the CutPlan.  A counter that reaches below the line is an error."""
    polys = [[(float(x), float(y)) for x, y in p] for p in polys]
    plan = plan_cut(polys, flat_in)
    oi = max(range(len(polys)), key=lambda i: abs(_area(polys[i])))
    outer = list(polys[oi])
    if _area(outer) < 0:
        outer = outer[::-1]
    yc = min(p[1] for p in outer) + plan.trim_in
    new_outer, flats = cut_ring(outer, yc)
    holes = []
    for i, h in enumerate(polys):
        if i == oi:
            continue
        lo, hi = min(p[1] for p in h), max(p[1] for p in h)
        if hi <= yc:
            continue                       # it was in the part that is cut away
        if lo < yc:
            raise FlatBaseError(f"a counter reaches below the flat base line ({plan.trim_in:.2f} in up): "
                                "use a smaller --flat-base")
        holes.append(list(h))
    if not flats:
        raise FlatBaseError("no flat edge at the base line")
    return [new_outer] + holes, flats, plan


# ------------------------------------------------------------------ standing check

def silhouette(rings):
    """(area, cx, cy) of the face: rings = outer ccw then holes cw (lp.Outline), signed areas add up."""
    A = cx = cy = 0.0
    for r in rings:
        n = len(r)
        for i in range(n):
            (x0, y0), (x1, y1) = r[i], r[(i + 1) % n]
            c = x0 * y1 - x1 * y0
            A += c
            cx += (x0 + x1) * c
            cy += (y0 + y1) * c
    A *= 0.5
    return A, cx / (6 * A), cy / (6 * A)


def stability(outline, foot=None):
    """The 2D standing check of an lp.Outline with flats: {contact (x0, x1), width, area, cx, inside,
    margin, ok}.  foot: (x0, x1) of a foot plate, which then is the contact span.  inside: the centre of
    mass projects inside the span; margin: its distance to the nearer end (negative when outside); ok:
    margin >= STABLE_MARGIN_IN and the span at least MIN_BASE_IN wide."""
    flats = getattr(outline, "flats", None) or []
    if foot is not None:
        x0, x1 = foot
    elif flats:
        x0, x1 = min(a for a, _ in flats), max(b for _, b in flats)
    else:
        lo = min(p[1] for p in outline.outer.pts)
        pts = [p[0] for p in outline.outer.pts if p[1] <= lo + 1e-6]
        x0, x1 = min(pts), max(pts)
    A, cx, _ = silhouette([r.pts for r in outline.rings])
    margin = min(cx - x0, x1 - cx)
    return {"contact": (x0, x1), "width": x1 - x0, "area": A, "cx": cx, "inside": x0 <= cx <= x1,
            "margin": margin, "ok": margin >= STABLE_MARGIN_IN - 1e-9 and x1 - x0 >= MIN_BASE_IN - 1e-9}


def foot_span(outline):
    """(x0, x1) of the foot plate for an outline that does not stand well on its own flat edges."""
    st = stability(outline)
    x0, x1 = st["contact"]
    c, w = (x0 + x1) / 2, x1 - x0
    half = max(FOOT_FACTOR * w, MIN_BASE_IN) / 2
    return (min(c - half, st["cx"] - FOOT_REACH_IN), max(c + half, st["cx"] + FOOT_REACH_IN))


def build_foot(tag, span, base, depth):
    """The foot plate: one piece (local inches, y down), span wide and 2 x depth tall, folded in half
    along the middle (double thickness) and glued under the base; the base's place is printed on it."""
    from .letterparts import Piece
    fx0, fx1 = span
    W, D = fx1 - fx0, depth
    cut = [(0.0, 0.0), (W, 0.0), (W, 2 * D), (0.0, 2 * D)]
    bx0, bx1 = base[0] - fx0, base[1] - fx0
    box = [(bx0, 0.08), (bx1, 0.08), (bx1, D - 0.08), (bx0, D - 0.08), (bx0, 0.08)]
    folds = [([(0.0, D), (W, D)], "valley"), (box, "score")]
    grey = (90, 90, 90)
    labels = [((bx0 + bx1) / 2, D / 2 - 0.1, f"{tag}-FOOT", 0.2, 0, grey),
              ((bx0 + bx1) / 2, D / 2 + 0.16, "the base goes here", 0.11, 0, (120, 120, 120)),
              (W / 2, 1.5 * D, "fold in half, glue flat", 0.12, 0, (120, 120, 120))]
    return Piece(f"{tag}-FOOT", "foot", [cut], folds, [], labels,
                 {"span": (fx0, fx1), "base": tuple(base), "width": W, "depth": D,
                  "title": (f"{tag}-FOOT", "foot plate, fold in half")})
