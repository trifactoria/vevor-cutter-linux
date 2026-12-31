"""Perforated cut lines: a closed outline cut as segments with small uncut bridges (tabs).

Generic helpers any job maker can use (inches, but nothing here cares about the unit):

  rect_outline(x0, y0, x1, y1, r)   -> (points, straight_spans): a (rounded) rectangle as a closed polyline and the
                                       arc-length spans of its straight sides (no bridge inside the corner radius)
  side_bridges(spans, gap, ...)     -> arc-length intervals (a, b) of the bridges: a handful per straight side
                                       (1 under 1.5, 2 up to 4, 3 over 4; bridges=N for a fixed number), evenly
                                       spaced, none near a corner.  cut=LEN (old model): an odd number per side
                                       until no cut segment is longer than LEN
  split_closed(points, intervals)   -> the open polylines left after removing the intervals

The corners stay cut, so a piece snaps out cleanly along the perforation.
"""
import math

DEFAULT_GAP_IN = 0.06       # uncut bridge
DEFAULT_CUT_IN = None       # longest cut segment: only when asked for (old model: bridges until no segment is longer)
CORNER_CLEAR_IN = 0.25      # no bridge within this of a corner

MIN_SEG_IN = 0.08           # a cut segment shorter than this is not worth a bridge: the side stays uncut-free


def rect_outline(x0, y0, x1, y1, r=0.0, steps=12):
    """Closed polyline of the rectangle (corner radius r) and its straight spans [(s0, s1)].

    Same point order as photos.job.Piece.path(): rounded starts at the top-right arc and runs clockwise (y down)."""
    if r <= 1e-9:
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        pts = []
        for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
            for i in range(steps + 1):
                a = math.radians(a0 + 90 * i / steps)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    cum = cumulative(pts)
    n = len(pts)
    if r <= 1e-9:
        idx = range(n)
    else:
        idx = [steps, 2 * steps + 1, 3 * steps + 2, 4 * steps + 3]      # last point of an arc -> first of the next
    spans = []
    for i in idx:
        j = (i + 1) % n
        s0 = cum[i]
        s1 = cum[j] if j else cum[-1]
        if s1 - s0 > 1e-9:
            spans.append((s0, s1))
    return pts, spans


def cumulative(pts):
    """Arc length at each point; the last entry is the full perimeter (closing edge included)."""
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.dist(pts[i - 1], pts[i]))
    cum.append(cum[-1] + math.dist(pts[-1], pts[0]))
    return cum[:-1] + [cum[-1]]


def bridge_count(length):
    """Default bridges on a side of this length: under 1.5 in 1, 1.5 to 4 in 2, over 4 in 3."""
    return 1 if length < 1.5 else 2 if length <= 4 else 3


def side_bridges(spans, gap=DEFAULT_GAP_IN, cut=DEFAULT_CUT_IN, bridges=None, corner=0.0, clear=CORNER_CLEAR_IN):
    """Bridge intervals for straight spans.

    Default (cut None): bridge_count(side length) bridges per span, or `bridges` when given, evenly spaced, none
    within `clear` of a corner (corner = the corner radius: a span ends that far from its corner, and the side is
    its span + 2 * corner long).  With `cut` (old model): an odd number per span, evenly spaced and centred, the
    fewest that keep every cut segment <= cut.  A span too short for a bridge plus MIN_SEG on each side gets none."""
    if gap <= 0:
        return []
    out = []
    for s0, s1 in spans:
        length = s1 - s0
        if length < gap + 2 * MIN_SEG_IN:
            continue
        if cut is None:
            n = bridges if bridges is not None else bridge_count(length + 2 * corner)
            c = max(0.0, clear - corner)                     # distance from the span's end to the first allowed centre
            a, b = s0 + c + gap / 2, s1 - c - gap / 2
            if b < a:
                continue
            cs = [min(b, max(a, s0 + (k + 1) * length / (n + 1))) for k in range(n)]     # 1/2, 1/3 2/3, 1/4 2/4 3/4
            out += [(m - gap / 2, m + gap / 2) for m in cs]
            continue
        n = 1
        while (length - n * gap) / (n + 1) > cut + 1e-9:
            n += 2
        if (length - n * gap) / (n + 1) < MIN_SEG_IN:
            n = max(1, n - 2)
        seg = (length - n * gap) / (n + 1)
        for k in range(n):
            c = s0 + (k + 1) * seg + k * gap + gap / 2
            out.append((c - gap / 2, c + gap / 2))
    return out


def _point_at(pts, cum, s):
    """Point at arc length s, 0 <= s <= perimeter."""
    n = len(pts)
    for i in range(n):
        if s <= cum[i + 1] + 1e-12:
            a, b = pts[i], pts[(i + 1) % n]
            seg = cum[i + 1] - cum[i]
            t = 0.0 if seg <= 0 else (s - cum[i]) / seg
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return pts[0]


def split_closed(pts, intervals):
    """[(points, closed)] for the closed polyline pts with the arc-length intervals removed.

    No intervals: the closed outline itself, [(pts, True)].  Otherwise one open polyline per cut segment
    (the one that runs over the start of pts is joined)."""
    if not intervals:
        return [(list(pts), True)]
    cum = cumulative(pts)
    per = cum[-1]
    n = len(pts)
    iv = sorted((max(0.0, a), min(per, b)) for a, b in intervals)
    verts = [(cum[i], pts[i]) for i in range(n)] + [(cum[i] + per, pts[i]) for i in range(n)]
    out = []
    for k, (a, b) in enumerate(iv):
        s0 = b
        s1 = iv[(k + 1) % len(iv)][0] + (per if k + 1 == len(iv) else 0.0)
        if s1 - s0 <= 1e-9:
            continue
        poly = [_point_at(pts, cum, s0 % per if s0 < per else s0 - per)]
        poly += [p for s, p in verts if s0 + 1e-9 < s < s1 - 1e-9]
        poly.append(_point_at(pts, cum, s1 % per if s1 > per else s1))
        out.append((poly, False))
    return out
