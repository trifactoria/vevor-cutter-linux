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

DEFAULT_GAP_IN = 0.02       # uncut bridge (0.5 mm): it only keeps the piece in the sheet, and tears easily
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


# ------------------------------------------------------------------ the general rule: perforate non-backed material
#
# Material without an adhesive backing sheet (plain paper, cardstock, photo paper) is cut as a perforation: the cut
# lines keep a few tiny uncut bridges (DEFAULT_GAP_IN) so a cut piece cannot fall out of the sheet, slide under it
# and be cut again.  Backed material (vinyl, sticker/label stock: pnc/papers.py "backed") keeps closed cuts, the
# backing holds the pieces.  Job makers ask `wants_perforation(paper, forced)` and, for polylines they already have,
# call `perforate_paths`; photos uses the rectangle helpers above.

MIN_RUN_IN = 1.0            # a straight run shorter than this gets no bridge (unless the piece would have none)
FALLBACK_MIN_PERIMETER_IN = 0.5   # a closed outline shorter than this stays closed (nothing worth bridging)
FALLBACK_MIN_CHAIN_IN = 0.5      # the two anti-drift bridges need a free stretch at least this long
CORNER_DEG = 25.0           # a turn this sharp is a corner
STRAIGHT_DEV_IN = 0.004     # a run stays straight while every vertex is this close to its chord
FOLD_NEAR_IN = 0.02         # a run that starts or ends on a fold line belongs to a flap: left closed


def wants_perforation(paper, forced=None):
    """True when a job on this paper (a pnc/papers.py key) is cut as a perforation.
    forced: True (--tabs / --perforate), False (--tabs-off / --closed-cuts) or None (decide by the material:
    perforate unless it is backed or the paper says "perforate": False, like stencil film).  An unknown paper
    counts as not backed."""
    if forced is not None:
        return bool(forced)
    from pnc import papers
    return papers.perforates_by_default(paper)


# one process-wide choice for the command-line tools (None: by material); set by the CLIs from their flags
FORCED = None


def set_forced(value):
    global FORCED
    FORCED = value


class Report:
    """What perforate_paths did: counts for job notes."""
    def __init__(self):
        self.bridges = 0
        self.pieces = 0             # outlines that got bridges
        self.fallback = 0           # of them, pieces that only got the 2 anti-drift bridges
        self.holes = 0              # closed paths inside another one: left closed
        self.open = 0               # open paths (slits ...): left as they are
        self.left_closed = []       # outlines left closed because they could not be classified safely

    @staticmethod
    def total(reports):
        t = Report()
        for r in reports:
            t.bridges += r.bridges
            t.pieces += r.pieces
            t.fallback += r.fallback
            t.holes += r.holes
            t.open += r.open
            t.left_closed += r.left_closed
        return t

    def note(self, gap=DEFAULT_GAP_IN):
        s = (f"Perforated cuts (non-backed material): {self.bridges} bridges of {gap:g} in "
             f"({gap * 25.4:.1f} mm) on {self.pieces} pieces; flaps, fold lines and holes stay closed")
        if self.left_closed:
            s += f"; {len(self.left_closed)} left closed"
        return s + "."


def _turn_deg(a, b, c):
    u = (b[0] - a[0], b[1] - a[1])
    v = (c[0] - b[0], c[1] - b[1])
    lu, lv = math.hypot(*u), math.hypot(*v)
    if lu < 1e-12 or lv < 1e-12:
        return 0.0
    cs = max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (lu * lv)))
    return math.degrees(math.acos(cs))


def _dist_to_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 < 1e-18:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _inside(pt, poly):
    x, y = pt
    c = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            c = not c
    return c


def _clean(pts):
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 1e-6:
            out.append((float(p[0]), float(p[1])))
    if len(out) > 1 and math.dist(out[0], out[-1]) <= 1e-6:
        out.pop()
    return out


def _fold_paths(p, folds):
    """Indices of the fold polylines p lies on."""
    return {k for k, fp in enumerate(folds) if any(_dist_to_seg(p, a, b) <= FOLD_NEAR_IN for a, b in zip(fp, fp[1:]))}


def _flap_edges(pts, folds):
    """Edge indices (edge k = vertex k to k + 1) that belong to a flap or lie on a fold line.

    A flap is a stretch of the outline that leaves a fold line and comes back to the same fold line (its base),
    with vertices of its own in between; an edge that runs along a fold line is excluded too.  Both are left
    closed: the existing tab-and-slot flaps are glued, not torn out."""
    n = len(pts)
    if not folds:
        return set()
    on = [_fold_paths(p, folds) for p in pts]
    bad = set()
    for k in range(n):                                            # an edge lying along a fold line
        a, b = pts[k], pts[(k + 1) % n]
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if on[k] and on[(k + 1) % n] and _fold_paths(mid, folds) & on[k] & on[(k + 1) % n]:
            bad.add(k)
    idx = [i for i in range(n) if on[i]]
    cum = cumulative(pts)

    def length(i, j):
        return (cum[j] - cum[i]) if j > i else cum[-1] - cum[i] + cum[j]

    cands = []
    for x, i in enumerate(idx):
        j = idx[(x + 1) % len(idx)]
        if j != i and on[i] & on[j]:
            cands.append((i, j))
    if len(cands) == 2 and len(idx) == 2:                         # one fold line: the shorter way round is the flap
        cands = [min(cands, key=lambda c: length(*c))]
    for i, j in cands:
        bad.update((i + t) % n for t in range((j - i) % n))
    return bad


def _runs(pts, breaks=()):
    """Cut the closed polyline (already rotated to start at a break) into straight runs.
    Returns [(i0, i1, corner_at_end)]: run k covers vertices i0..i1 (i1 == len(pts) means back to 0)."""
    n = len(pts)
    breaks = set(breaks)
    turns = [_turn_deg(pts[i - 1], pts[i], pts[(i + 1) % n]) for i in range(n)]
    runs = []
    i = 0
    while i < n:
        j = i + 1
        while j < n:
            k = j + 1                                   # try to extend the run to vertex k
            a, b = pts[i], pts[k % n]
            if (turns[j] >= CORNER_DEG or j in breaks
                    or any(_dist_to_seg(pts[m], a, b) > STRAIGHT_DEV_IN for m in range(i + 1, k))
                    or _turn_deg(pts[i], pts[j], pts[k % n]) > 90):
                break
            j = k
        runs.append((i, j, turns[j % n] >= CORNER_DEG or j % n in breaks))
        i = j
    return runs


def perforate_outline(pts, folds=(), gap=DEFAULT_GAP_IN, report=None):
    """One closed outline -> [(points, closed)]: its straight edges of MIN_RUN_IN or more cut with bridges
    (bridge_count by the run's length, none within CORNER_CLEAR_IN of a corner; curves, short runs, flaps and
    edges on fold lines stay closed).  When that leaves the outline without a bridge, the longest
    corner-to-corner stretch (curved or straight, flaps excluded) gets two, so the piece cannot drift.  Too
    small, or nothing safe to bridge: stays closed (and is listed in the report)."""
    rep = report or Report()
    pts = _clean(pts)
    if len(pts) < 3:
        rep.left_closed.append("fewer than 3 points")
        return [(list(pts), True)]
    if cumulative(pts)[-1] < FALLBACK_MIN_PERIMETER_IN:
        rep.left_closed.append(f"perimeter {cumulative(pts)[-1]:.2f} in is too small")
        return [(pts, True)]
    n = len(pts)
    turns = [_turn_deg(pts[i - 1], pts[i], pts[(i + 1) % n]) for i in range(n)]
    start = max(range(n), key=lambda i: turns[i])
    pts = pts[start:] + pts[:start]
    bad = _flap_edges(pts, folds)
    on_fold = [i for i in range(n) if folds and _fold_paths(pts[i], folds)]
    runs = _runs(pts, on_fold)
    cum = cumulative(pts)
    excluded = [any((e % n) in bad for e in range(i0, i1)) for i0, i1, _ in runs]
    spans = [(cum[i0], cum[i1] if i1 < n else cum[-1])
             for (i0, i1, _), ex in zip(runs, excluded)
             if not ex and (cum[i1] if i1 < n else cum[-1]) - cum[i0] >= MIN_RUN_IN - 1e-9]
    ivs = side_bridges(spans, gap)
    if ivs:
        rep.pieces += 1
        rep.bridges += len(ivs)
        return split_closed(pts, ivs)
    # no bridge at all: two on the longest stretch of free runs between corners (a closed curve: the outline)
    per = cum[-1]
    chains, cur = [], None
    for (i0, i1, corner), ex in zip(runs, excluded):
        if ex:
            cur = None
            continue
        end = cum[i1] if i1 < n else per
        if cur is None:
            cur = [cum[i0], end]
            chains.append(cur)
        else:
            cur[1] = end
        if corner:
            cur = None
    chains = [c for c in chains if c[1] - c[0] >= FALLBACK_MIN_CHAIN_IN]
    if not chains:
        rep.left_closed.append("no free stretch to bridge (only flaps, fold edges and short edges)")
        return [(pts, True)]
    whole = len(chains) == 1 and chains[0][0] == 0.0 and abs(chains[0][1] - per) < 1e-9
    lo, hi = max(chains, key=lambda c: c[1] - c[0])
    if whole:
        iv = [per * 0.25, per * 0.75]
    else:
        c = CORNER_CLEAR_IN if hi - lo >= 2 * CORNER_CLEAR_IN + 2 * gap + 2 * MIN_SEG_IN else 0.0
        lo, hi = lo + c, hi - c
        iv = [lo + (hi - lo) / 3, lo + 2 * (hi - lo) / 3]
    ivs = [(m - gap / 2, m + gap / 2) for m in iv]
    if hi - lo < 4 * gap or any(a < 0 or b > per for a, b in ivs):
        rep.left_closed.append("no room for two bridges")
        return [(pts, True)]
    rep.pieces += 1
    rep.fallback += 1
    rep.bridges += len(ivs)
    return split_closed(pts, ivs)


def perforate_paths(paths, folds=(), gap=DEFAULT_GAP_IN):
    """paths: [(points, closed)] (one job page).  Returns ([(points, closed, source index)], Report).

    Closed outlines that lie inside another closed path (holes, slots) and open paths (slits) are left as they
    are.  `folds` are the fold/score polylines of the page: nothing is bridged next to them (a flap's own edges
    stay closed)."""
    rep = Report()
    cleaned = [(_clean(p), c) for p, c in paths]
    out = []
    for k, (pts, closed) in enumerate(paths):
        if not closed:
            rep.open += 1
            out.append((list(pts), False, k))
            continue
        cp = cleaned[k][0]
        hole = len(cp) >= 3 and any(j != k and c2 and len(q) >= 3 and _inside(cp[0], q)
                                    for j, (q, c2) in enumerate(cleaned))
        if hole:
            rep.holes += 1
            out.append((list(pts), True, k))
            continue
        for q, c in perforate_outline(pts, folds, gap, rep):
            out.append((q, c, k))
    return out, rep
