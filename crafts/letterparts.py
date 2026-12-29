"""Geometry of a large 3D paper letter: no imaging, no pages (see letters.py).

A letter is a front face (the outline), a back face (its mirror image), a wall
that follows every contour (outer outline and counters) and cross-section
ribs.  All lengths are inches.

Coordinates.  The letter space has y up and is seen from the front; the outer
ring runs counter-clockwise and the counters clockwise, so the material is
always on the left of the direction of travel.  A left turn is then a convex
corner of the material.  The flat pieces use page coordinates (y down).

Wall strip (flat, seen from outside = the printed side): x = distance along the
contour, y = 0..T front tab (glued to the inside of the front face), T..T+D
the wall (D = depth), T+D..2T+D back tab.  Tabs fold backward (mountain).
A corner of the letter is a vertical crease on the wall (mountain when convex,
valley when concave).  At a convex corner or around a curve the tabs on the
inside of the face would overlap, so a V notch with its tip on the fold line
takes the extra away; at a concave corner they spread, so a small gap keeps
them apart.  Long contours are cut into segments, each with an overlap tab
that glues under the start of the next one.

Ribs are cross-sections perpendicular to the faces (they keep the faces apart
and keep the wall from bowing): a strip of the depth's height across the
letter at a scan line, with tabs for the two faces and for the wall at both
ends.  Their plan view is the chord of the scan line through the material.
"""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MM = 1 / 25.4
TAB_IN = 0.40                 # glue tab depth on the wall strip (10.2 mm)
RIB_TAB_IN = 0.35             # glue tab depth on the ribs (8.9 mm)
RIB_END_IN = 0.40             # rib end tab (glued to the wall)
MIN_TAB_IN = 8 * MM           # no tab narrower than 8 mm
OVERLAP_IN = 0.60             # segment overlap tab
MAX_BODY_IN = 8.7             # longest wall segment (body, without the overlap tab)
CORNER_DEG = 24.0             # a turn above this is a crease (fold line)
SMOOTH_BREAK_DEG = 18.0       # on curves a notch after this much turning
GAP_IN = 2 * MM               # gap between tabs where they spread
WALL_T_IN = 0.8 * MM          # paper thickness plus clearance: ribs keep this far from the outline
MIN_FEATURE_IN = 1.5 * MM     # nothing finer than this in the cut
ANCHOR_SPACING_IN = 3.5
MIN_NOTCH_SPACING_IN = 0.8    # tabs between notches stay long enough to glue
MIN_TAB_COVER = 0.35          # glue tabs cover at least this share of every contour (else an error) ...
LOW_TAB_COVER = 0.6           # ... and below this share the letter gets a note (run a glue bead there)
TIGHT_CONCAVE_IN = 0.2        # an inside curve tighter than this radius: no tab there, a fold line on the wall
TIGHT_MERGE_IN = 0.25        # tight stretches closer than this are one bend
TIGHT_PROBE_IN = 0.06         # radius estimate from points this far along the contour on either side

GLYPHS_FILE = Path(__file__).with_name("letter_glyphs.json")
CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


class GeometryError(ValueError):
    pass


# ------------------------------------------------------------------ small geometry

def signed_area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def point_in_poly(p, poly):
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy), t


def clip_x(poly, x0, x1):
    """Sutherland-Hodgman against x >= x0 and x <= x1."""
    def clip(pts, inside, cut):
        out = []
        for i, p in enumerate(pts):
            q = pts[(i + 1) % len(pts)]
            pi, qi = inside(p), inside(q)
            if pi:
                out.append(p)
            if pi != qi:
                out.append(cut(p, q))
        return out

    def at(x):
        return lambda p, q: (x, p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0]))
    pts = clip(list(poly), lambda p: p[0] >= x0 - 1e-12, at(x0))
    if pts:
        pts = clip(pts, lambda p: p[0] <= x1 + 1e-12, at(x1))
    return pts


def dedupe(pts, eps=1e-9):
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > eps:
            out.append(p)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= eps:
        out.pop()
    return out


# ------------------------------------------------------------------ glyphs and rings

_GLYPHS = None


def load_glyph(ch):
    """Contours of one glyph in cap-height units, y up (Poppins Bold, SIL OFL)."""
    global _GLYPHS
    if _GLYPHS is None:
        _GLYPHS = json.loads(GLYPHS_FILE.read_text())["glyphs"]
    ch = ch.upper()
    if ch not in _GLYPHS:
        raise GeometryError(f"no outline for {ch!r} (A-Z and 0-9)")
    return [[tuple(p) for p in c] for c in _GLYPHS[ch]["contours"]]


def simplify_ring(pts, tol):
    """Douglas-Peucker on a closed ring (split at the two farthest vertices)."""
    def rdp(seg):
        if len(seg) < 3:
            return seg
        a, b = seg[0], seg[-1]
        ln = math.dist(a, b) or 1e-12
        best, k = -1.0, 0
        for i in range(1, len(seg) - 1):
            d = abs((b[1] - a[1]) * (seg[i][0] - a[0]) - (b[0] - a[0]) * (seg[i][1] - a[1])) / ln
            if d > best:
                best, k = d, i
        if best <= tol:
            return [a, b]
        return rdp(seg[:k + 1])[:-1] + rdp(seg[k:])
    i = max(range(len(pts)), key=lambda k: math.dist(pts[0], pts[k]))
    return rdp(pts[:i + 1])[:-1] + rdp(pts[i:] + [pts[0]])[:-1]


def _turns(pts):
    n = len(pts)
    out = []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        a1 = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        a2 = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
        out.append((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)
    return out


def _rotate_to_start(pts, extra=()):
    """Rotate the ring so that vertex 0 sits on a straight run where the segment joint can go: the
    overlap tab (OVERLAP_IN long) must start there and fit between creases.  The start is put in the
    largest gap between creases (the whole ring if it has none)."""
    n = len(pts)
    edge = [math.dist(pts[i], pts[(i + 1) % n]) for i in range(n)]
    cum = [0.0]
    for e in edge[:-1]:
        cum.append(cum[-1] + e)
    P = sum(edge)
    corner = math.radians(CORNER_DEG)
    cr = sorted(cum[i] for i, t in enumerate(_turns(pts)) if abs(t) > corner or i in extra)
    if not cr:
        k = max(range(n), key=lambda i: edge[i])
        pos = cum[k] + edge[k] / 2
    else:
        best = (-1.0, 0.0)
        for a, b in zip(cr, cr[1:] + [cr[0] + P]):
            if b - a > best[0]:
                best = (b - a, a)
        gap, a = best
        pos = a + gap / 2 - OVERLAP_IN / 2
        pos = pos % P
    # insert a vertex at arc length pos and start there
    k = max(i for i in range(n) if cum[i] <= pos + 1e-12)
    t = (pos - cum[k]) / edge[k] if edge[k] else 0.0
    a, b = pts[k], pts[(k + 1) % n]
    mid = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    out = [mid] + pts[k + 1:] + pts[:k + 1]
    return out if math.dist(mid, a) > 1e-9 else out[:-1] if math.dist(out[-1], mid) < 1e-9 else out


class Ring:
    """A closed contour with the material on its left."""

    def __init__(self, pts, hole=False, name=""):
        raw = dedupe(list(pts))
        self._setup(_rotate_to_start(raw))
        tight = {self.pts[z[4]] for z in tight_zones(self)}       # folds too: keep the joint away from them
        if tight:
            self._setup(_rotate_to_start(raw, {i for i, p in enumerate(raw) if p in tight}))
        self.hole = hole
        self.name = name

    def _setup(self, pts):
        self.pts = pts
        self.n = len(pts)
        self.edge = [math.dist(pts[i], pts[(i + 1) % self.n]) for i in range(self.n)]
        self.s = [0.0]
        for e in self.edge[:-1]:
            self.s.append(self.s[-1] + e)
        self.perimeter = sum(self.edge)
        self.turn = []
        for i in range(self.n):
            p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % self.n]
            a1 = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
            a2 = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
            self.turn.append((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)

    def at(self, s):
        """Point on the ring at arc length s, and the unit tangent."""
        s = s % self.perimeter
        lo, hi = 0, self.n - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.s[mid] <= s:
                lo = mid
            else:
                hi = mid - 1
        a, b = self.pts[lo], self.pts[(lo + 1) % self.n]
        t = (s - self.s[lo]) / self.edge[lo] if self.edge[lo] else 0.0
        d = ((b[0] - a[0]) / (self.edge[lo] or 1), (b[1] - a[1]) / (self.edge[lo] or 1))
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), d

    def nearest(self, p):
        """(distance, arc length) of the point on the ring nearest to p."""
        best = (1e18, 0.0)
        for i in range(self.n):
            d, t = seg_dist(p, self.pts[i], self.pts[(i + 1) % self.n])
            if d < best[0]:
                best = (d, self.s[i] + t * self.edge[i])
        return best

    def inward(self, i):
        """Unit vector from vertex i into the material (bisector of the left normals)."""
        p0, p1, p2 = self.pts[i - 1], self.pts[i], self.pts[(i + 1) % self.n]
        d1 = ((p1[0] - p0[0]) / (math.dist(p0, p1) or 1), (p1[1] - p0[1]) / (math.dist(p0, p1) or 1))
        d2 = ((p2[0] - p1[0]) / (math.dist(p1, p2) or 1), (p2[1] - p1[1]) / (math.dist(p1, p2) or 1))
        n1, n2 = (-d1[1], d1[0]), (-d2[1], d2[0])
        v = (n1[0] + n2[0], n1[1] + n2[1])
        ln = math.hypot(*v) or 1.0
        return (v[0] / ln, v[1] / ln)


class Outline:
    """Outer ring plus counters of a letter, in letter space (y up, min corner at 0, 0)."""

    def __init__(self, ch, height_in=None, simplify_in=0.004, polys=None):
        """`ch` at `height_in` from the bundled Poppins outlines, or `polys`: one part of a glyph (an
        outer contour and its holes) already in inches, y up (see letters.Word)."""
        if polys is None:
            contours = load_glyph(ch)
            cap = height_in
            polys = [[(x * cap, y * cap) for x, y in c] for c in contours]
        polys = [dedupe(simplify_ring(dedupe(list(p)), simplify_in)) for p in polys]
        polys = [p for p in polys if len(p) >= 3]
        xs = [p[0] for c in polys for p in c]
        ys = [p[1] for c in polys for p in c]
        x0, y0 = min(xs), min(ys)
        self.origin = (x0, y0)                # where the min corner was (y = 0 is the baseline for a font glyph)
        polys = [[(x - x0, y - y0) for x, y in c] for c in polys]
        self.width = max(xs) - x0
        self.height = max(ys) - y0
        areas = [signed_area(p) for p in polys]
        outer_i = max(range(len(polys)), key=lambda i: abs(areas[i]))
        rings = []
        for i, p in enumerate(polys):
            hole = i != outer_i
            ccw = areas[i] > 0
            if ccw == hole:                      # outer must be ccw, counters cw
                p = p[::-1]
            rings.append(Ring(p, hole=hole))
        rings.sort(key=lambda r: r.hole)
        # counters in reading order, top to bottom
        rings[1:] = sorted(rings[1:], key=lambda r: -sum(p[1] for p in r.pts) / r.n)
        for k, r in enumerate(rings):
            r.name = "outer" if k == 0 else f"counter {k}"
        self.rings = rings

    @property
    def outer(self):
        return self.rings[0]

    def inside(self, p, margin=0.0):
        """True if p is in the material at least `margin` from every contour."""
        if not point_in_poly(p, self.outer.pts):
            return False
        for r in self.rings[1:]:
            if point_in_poly(p, r.pts):
                return False
        return self.clearance(p) >= margin

    def clearance(self, p):
        return min(r.nearest(p)[0] for r in self.rings)

    def perimeter(self):
        return sum(r.perimeter for r in self.rings)


# ------------------------------------------------------------------ pieces

@dataclass
class Piece:
    id: str
    kind: str                     # front | back | wall | rib
    cuts: list                    # closed polygons (outer first, then holes), local inches, y down
    folds: list = field(default_factory=list)      # (points, "mountain" | "valley" | "score")
    tabs: list = field(default_factory=list)       # polygons printed with the glue shading
    labels: list = field(default_factory=list)     # (x, y, text, size_in, angle_deg, colour)
    meta: dict = field(default_factory=dict)

    def bbox(self):
        pts = [p for c in self.cuts for p in c]
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))

    def size(self):
        x0, y0, x1, y1 = self.bbox()
        return x1 - x0, y1 - y0


# ------------------------------------------------------------------ wall

@dataclass
class Break:
    s: float
    kind: str          # crease | smooth
    phi: float         # effective turn for the notch (rad, + convex)
    vertex: int


def curve_radius(ring, i, h=TIGHT_PROBE_IN):
    """Signed radius of the contour at vertex i (+ convex, - concave) from the circle through the
    points h before and after it along the contour; inf on a straight run."""
    s = ring.s[i]
    a, _ = ring.at(s - h)
    b = ring.pts[i]
    c, _ = ring.at(s + h)
    cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
    if abs(cross) < 1e-12:
        return math.inf
    return math.dist(a, b) * math.dist(b, c) * math.dist(a, c) / (2 * cross)


def tight_zones(ring, limit=TIGHT_CONCAVE_IN):
    """Inside (concave) curves tighter than `limit` that are not a sharp corner:
    [(s0, s1, s_tightest, radius, vertex)] along the ring.  The wall strip would have to curl
    round a pencil there and a tab cannot lie flat, so the tab is left out (cut) and the wall gets
    a printed fold line at the tightest point (fold instead of curl if the card resists)."""
    corner = math.radians(CORNER_DEG)
    crease_s = [ring.s[i] for i in range(ring.n) if abs(ring.turn[i]) > corner]
    zones, cur = [], None
    for i in range(ring.n):
        r = curve_radius(ring, i)
        s = ring.s[i]
        near_corner = any(min(abs(s - c), ring.perimeter - abs(s - c)) <= TIGHT_PROBE_IN * 1.5 for c in crease_s)
        if r < 0 and -r < limit and not near_corner:
            if cur is None:
                cur = [s, s, s, -r, i]
            cur[1] = s
            if -r < cur[3]:
                cur[2], cur[3], cur[4] = s, -r, i
        elif cur is not None:
            zones.append(tuple(cur))
            cur = None
    if cur is not None:
        zones.append(tuple(cur))
    merged = []                       # zones closer than TIGHT_MERGE_IN are one bend: one fold at the tightest point
    for z in zones:
        if merged and z[0] - merged[-1][1] < TIGHT_MERGE_IN:     # (not across the ring start)
            m = merged[-1]
            merged[-1] = (m[0], z[1]) + (m[2:] if m[3] <= z[3] else z[2:])
        else:
            merged.append(z)
    return [(max(0.0, z0 - 0.04), min(ring.perimeter, z1 + 0.04), st, r, v) for z0, z1, st, r, v in merged]


def plan_breaks(ring):
    """Where the wall is creased or the tabs are notched, along the ring.  A tight inside curve
    (tight_zones) is a fold, like a concave corner."""
    corner = math.radians(CORNER_DEG)
    smooth = math.radians(SMOOTH_BREAK_DEG)
    tight = {z[4] for z in tight_zones(ring)}
    raw = []                    # (vertex, kind, own turn, smooth turning since the previous break)
    acc = 0.0
    inner = 0.0
    last_s = 0.0
    for i in range(1, ring.n):
        t = ring.turn[i]
        if abs(t) > corner or i in tight:
            raw.append([i, "crease", t, inner])
            acc, inner, last_s = 0.0, 0.0, ring.s[i]
        else:
            acc += t
            if abs(acc) >= smooth and ring.s[i] - last_s >= MIN_NOTCH_SPACING_IN:
                raw.append([i, "smooth", t, inner])
                acc, inner, last_s = 0.0, 0.0, ring.s[i]
            else:
                inner += t
    tail = inner
    out = []
    for k, (i, kind, t, before) in enumerate(raw):
        after = raw[k + 1][3] if k + 1 < len(raw) else tail
        phi = t + 0.5 * (before + after)
        out.append(Break(ring.s[i], kind, phi, i))
    return out


def _notch(phi, tab):
    """A V notch where the turn is convex enough for it to be at least as wide as a gap."""
    return phi > 0 and 2 * tab * math.tan(min(phi, math.radians(150)) / 2) >= GAP_IN


def tab_spans(ring, breaks, tab=TAB_IN, outline=None):
    """Glue tabs along the ring: (base0, base1, free0, free1) in arc length, no tab shorter than 8 mm.
    No tab over a tight inside curve.  With the outline, a tab whose free edge would reach across the
    stroke (out of the material, or within the wall thickness of another contour) is shortened or
    dropped."""
    spans = _raw_tab_spans(ring, breaks, tab)
    cuts = [(z0, z1) for z0, z1, *_ in tight_zones(ring)]
    out = []
    for sp in spans:
        for piece in _subtract(sp, cuts):
            out += _reach_ok(piece, ring, tab, outline)
    return [sp for sp in out if sp[3] - sp[2] >= MIN_TAB_IN]


def _subtract(span, cuts):
    """A span minus arc-length intervals: the ends that are cut become square (base = free)."""
    parts = [span]
    for c0, c1 in cuts:
        nxt = []
        for b0, b1, f0, f1 in parts:
            if c1 <= f0 or c0 >= f1:
                nxt.append((b0, b1, f0, f1))
                continue
            if c0 > f0:
                nxt.append((b0, c0, f0, c0))
            if c1 < f1:
                nxt.append((c1, b1, c1, f1))
        parts = nxt
    return parts


def _reach_ok(span, ring, tab, outline, step=0.05):
    if outline is None:
        return [span]
    b0, b1, f0, f1 = span
    n = max(2, int((f1 - f0) / step) + 1)
    ss = [f0 + (f1 - f0) * k / (n - 1) for k in range(n)]
    ok = []
    for s in ss:
        (x, y), d = ring.at(s)
        q = (x - d[1] * (tab + WALL_T_IN), y + d[0] * (tab + WALL_T_IN))      # left = into the material
        mid = (x - d[1] * tab * 0.5, y + d[0] * tab * 0.5)
        ok.append(outline.inside(q) and outline.inside(mid))
    if all(ok):
        return [span]
    out, k = [], 0
    while k < n:
        if not ok[k]:
            k += 1
            continue
        j = k
        while j + 1 < n and ok[j + 1]:
            j += 1
        first, last = k == 0, j == n - 1
        a = f0 if first else ss[k] + step * 0.5
        b = f1 if last else ss[j] - step * 0.5
        out.append((b0 if first else a, b1 if last else b, a, b))
        k = j + 1
    return out


def _raw_tab_spans(ring, breaks, tab=TAB_IN):
    bounds = [None] + list(breaks) + [None]
    spans = []
    for a, b in zip(bounds, bounds[1:]):
        if a is None:
            b0 = f0 = 0.0
        elif _notch(a.phi, tab):
            b0 = a.s
            f0 = a.s + tab * math.tan(min(a.phi, math.radians(150)) / 2)
        else:
            b0 = f0 = a.s + GAP_IN / 2
        if b is None:
            b1 = f1 = ring.perimeter
        elif _notch(b.phi, tab):
            b1 = b.s
            f1 = b.s - tab * math.tan(min(b.phi, math.radians(150)) / 2)
        else:
            b1 = f1 = b.s - GAP_IN / 2
        if f1 - f0 >= MIN_TAB_IN:
            spans.append((b0, b1, f0, f1))
    return spans


def choose_splits(ring, breaks, max_body=MAX_BODY_IN, overlap=OVERLAP_IN):
    """Arc lengths where the ring is cut into segments: each at most max_body long, with no
    crease within 0.15 in of a joint or under its overlap tab."""
    creases = [b.s for b in breaks if b.kind == "crease"]
    P = ring.perimeter

    def free(s):
        for c in creases:
            # joint at s, the overlap tab covers s .. s + overlap (mod P)
            d = (c - s) % P
            if d <= overlap + 0.15 or d >= P - 0.15:
                return False
        return True

    if not free(0.0) and creases:
        raise GeometryError(f"{ring.name}: a crease next to the ring start")
    n = max(1, math.ceil(P / max_body - 1e-9))
    while True:
        if n == 1:
            return [0.0, P]
        pts = [0.0]
        ok = True
        for k in range(1, n):
            ideal = k * P / n
            found = None
            for step in range(0, 61):
                for sgn in (1, -1):
                    s = ideal + sgn * step * 0.05
                    if pts[-1] + 0.8 < s < P - 0.8 and free(s):
                        found = s
                        break
                if found is not None:
                    break
            if found is None:
                ok = False
                break
            pts.append(found)
        pts.append(P)
        if ok and max(b - a for a, b in zip(pts, pts[1:])) <= max_body + 1e-9:
            return pts
        n += 1
        if n > 12:
            raise GeometryError(f"{ring.name}: cannot split the wall")


def build_wall(ch, outline, depth, tab=TAB_IN, anchor_of=None, ribs=(), reach_check=True):
    """Wall segment pieces for every ring.  Returns (pieces, plan) where plan has the totals
    the tests check."""
    T, D = tab, depth
    pieces = []
    plan = []
    seg_no = 0
    joint_no = 0
    for ri, ring in enumerate(outline.rings):
        breaks = plan_breaks(ring)
        spans = tab_spans(ring, breaks, tab, outline if reach_check else None)
        splits = choose_splits(ring, breaks)
        nseg = len(splits) - 1
        joints0 = joint_no
        ring_info = {"ring": ri, "name": ring.name, "perimeter": ring.perimeter, "segments": [],
                     "tab_length": sum(b1 - b0 for b0, b1, _, _ in spans)}
        for k in range(nseg):
            sa, sb = splits[k], splits[k + 1]
            L = sb - sa
            seg_no += 1
            pid = f"{ch}-W{seg_no}"
            jn = joints0 + k + 1                 # joint at the end of this segment
            jp = joints0 + (k if k > 0 else nseg)   # joint at the start (the previous segment's end)
            # outline: top chain (front tab), overlap tab, bottom chain (back tab), left end
            top, bottom, tabs = [(0.0, T)], [], []
            for b0, b1, f0, f1 in spans:
                quad = [(b0 - sa, T), (f0 - sa, 0.0), (f1 - sa, 0.0), (b1 - sa, T)]
                q = clip_x(quad, 0.0, L)
                if len(q) >= 3 and _tab_ok(q, 0.0):
                    q = _order_tab(q)
                    top += q
                    tabs.append(q)
                qb = [(b0 - sa, T + D), (f0 - sa, 2 * T + D), (f1 - sa, 2 * T + D), (b1 - sa, T + D)]
                q = clip_x(qb, 0.0, L)
                if len(q) >= 3 and _tab_ok(q, 2 * T + D):
                    q = _order_tab(q, back=True)
                    bottom += q
                    tabs.append(q)
            top.append((L, T))
            ov = OVERLAP_IN
            ch_ = 0.18
            m = 0.08
            overlap = [(L, T + m), (L + ov - ch_, T + m), (L + ov, T + m + ch_),
                       (L + ov, T + D - m - ch_), (L + ov - ch_, T + D - m), (L, T + D - m)]
            tabs.append(overlap)
            bottom = sorted(bottom, key=lambda p: p[0])      # back tabs listed left to right
            poly = top + overlap + [(L, T + D)] + _chain_back(bottom, L, T + D) + [(0.0, T + D)]
            poly = dedupe(poly)
            folds = [([(0.0, T), (L, T)], "mountain"), ([(0.0, T + D), (L, T + D)], "mountain")]
            labels = []
            for b in breaks:
                if b.kind == "crease" and sa + 0.02 < b.s < sb - 0.02:
                    kind = "mountain" if b.phi > 0 else "valley"
                    x = b.s - sa
                    folds.append(([(x, T), (x, T + D)], kind))
            if anchor_of:
                for num, s in anchor_of(ri):
                    if sa - 1e-9 <= s < sb - 1e-9:
                        labels.append((s - sa + 0.04, T + 0.17, str(num), 0.17, 0, (60, 60, 60)))
            labels.append((L + ov / 2 - 0.02, T + D / 2, f"J{jn}", 0.17, -90, (40, 40, 40)))
            labels.append((0.12, T + 0.3, f"J{jp}", 0.15, -90, (40, 40, 40)))
            pieces.append(Piece(pid, "wall", [poly], folds, tabs, labels,
                                {"ring": ri, "s0": sa, "s1": sb, "body": L, "joint_end": jn, "joint_start": jp,
                                 "width": 2 * T + D, "title": (f"{pid}", f"{ring.name}, from {sa:.1f} in"),
                                 "marks": []}))
            ring_info["segments"].append({"id": pid, "body": L, "total": L + ov})
        joint_no += nseg
        plan.append(ring_info)
    return pieces, plan


def _s_label(s, ring):
    return f"{s:.1f} in"


def _tab_ok(q, y_free):
    """A clipped tab is kept only if its free edge (on the line y_free) is at least 8 mm long."""
    xs = [p[0] for p in q if abs(p[1] - y_free) < 1e-9]
    return bool(xs) and max(xs) - min(xs) >= MIN_TAB_IN


def _order_tab(q, back=False):
    """Tab corners as a left-to-right path: base-left, free-left, free-right, base-right."""
    ys = [p[1] for p in q]
    ybase = max(ys) if not back else min(ys)
    base = sorted([p for p in q if abs(p[1] - ybase) < 1e-9], key=lambda p: p[0])
    free = sorted([p for p in q if abs(p[1] - ybase) >= 1e-9], key=lambda p: p[0])
    if not base or not free:
        return q
    out = [base[0]] + free + [base[-1]]
    return dedupe(out)


def _chain_back(bottom, L, ybase):
    """The bottom chain walked right to left, from (L, ybase) to (0, ybase)."""
    return list(reversed(bottom))


# ------------------------------------------------------------------ ribs

def scan_intervals(outline, y):
    """Intervals [x0, x1] of material on the horizontal line at y."""
    xs = []
    for r in outline.rings:
        for i in range(r.n):
            a, b = r.pts[i], r.pts[(i + 1) % r.n]
            if (a[1] > y) != (b[1] > y):
                xs.append(a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]))
    xs.sort()
    return [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]


def plan_ribs(outline, depth, n_scans=3, min_len=0.8, max_len=8.4):
    """Rib chords: horizontal scan lines at evenly spread heights (0.1 .. 0.9 of the height).
    Returns [{y, x0, x1, side, tabs...}] in letter space."""
    if n_scans <= 0:
        return []
    fracs = [0.5] if n_scans == 1 else [0.1 + 0.8 * i / (n_scans - 1) for i in range(n_scans)]
    chords = []
    clear = WALL_T_IN + 0.015
    for fr in fracs:
        y = outline.height * fr
        for xa, xb in scan_intervals(outline, y):
            # move each end in until the paper-thickness clearance holds (the wall may run slanted)
            x0, x1 = xa, xb
            while x0 < x1 and outline.clearance((x0, y)) < clear:
                x0 += 0.004
            while x1 > x0 and outline.clearance((x1, y)) < clear:
                x1 -= 0.004
            c = x1 - x0
            if c < min_len or c > max_len:
                continue
            chord = _rib_tabs(outline, y, x0, x1)
            if chord is not None:
                chords.append(chord)
    return chords


def _rib_tabs(outline, y, x0, x1):
    """Pick the side (+y or -y) where all the rib's tabs lie inside the material."""
    c = x1 - x0
    nt = max(1, int(c // 1.6))
    length = max(MIN_TAB_IN * 1.1, min(1.0, 0.6 * c / nt))
    centres = [x0 + c * (k + 0.5) / nt for k in range(nt)]

    def fits(rect):          # rectangle sampled inside the material (shrunk 0.5 mm)
        (ax, ay), (bx, by) = rect
        for fx in (0.0, 0.5, 1.0):
            for fy in (0.0, 0.5, 1.0):
                px = ax + (bx - ax) * (0.04 + 0.92 * fx)
                py = ay + (by - ay) * (0.04 + 0.92 * fy)
                if not outline.inside((px, py), margin=0.0):
                    return False
        return True
    def end_fits(ex, side):
        """The end tab lies on the wall, along its tangent, on the `side` of the chord."""
        ring = min(outline.rings, key=lambda r: r.nearest((ex, y))[0])
        near, sarc = ring.nearest((ex, y))
        (wx, wy), t = ring.at(sarc)
        if abs(t[0]) > math.cos(math.radians(25)):          # wall nearly parallel to the chord
            return False
        direction = 1 if t[1] * side > 0 else -1
        for k in range(1, 9):
            u = RIB_END_IN * k / 8
            (qx, qy), tq = ring.at(sarc + direction * u)       # along the wall (follows a curve)
            q = (qx - tq[1] * 0.02, qy + tq[0] * 0.02)         # 0.5 mm into the material
            if not outline.inside(q):
                return False
        return True
    best = None
    for side in (1, -1):
        if not all(end_fits(ex, side) for ex in (x0, x1)):
            continue
        good = [fits(((cx - length / 2, y), (cx + length / 2, y + side * RIB_TAB_IN))) for cx in centres]
        if best is None or sum(good) > sum(best[1]):
            best = (side, good)
    if best is None:
        return None
    side, good = best
    kept = [cx for cx, g in zip(centres, good) if g]
    if not kept:
        return None
    return {"y": y, "x0": x0, "x1": x1, "side": side, "tab_len": length, "tab_x": kept}


def build_rib(ch, k, rib, depth, outline):
    """Flat rib: end tab | body | end tab, face tabs above and below the body."""
    D = depth - 0.02
    c = rib["x1"] - rib["x0"]
    Te, Tr = RIB_END_IN, RIB_TAB_IN
    h = D
    x0 = Te
    x1 = Te + c
    y0 = Tr
    y1 = Tr + h
    m = 0.08
    he = min(h - 2 * m, h)
    ch_ = 0.07
    top, bottom = [], []
    for cx in rib["tab_x"]:
        u = cx - rib["x0"] + Te
        ln = rib["tab_len"]
        top += [(u - ln / 2, y0), (u - ln / 2 + ch_, 0.0), (u + ln / 2 - ch_, 0.0), (u + ln / 2, y0)]
        bottom += [(u - ln / 2, y1), (u - ln / 2 + ch_, y1 + Tr), (u + ln / 2 - ch_, y1 + Tr), (u + ln / 2, y1)]
    ym = (y0 + y1) / 2
    left_tab = [(x0, ym - he / 2), (x0 - Te + 0.1, ym - he / 2), (0.0, ym - he / 2 + 0.1),
                (0.0, ym + he / 2 - 0.1), (x0 - Te + 0.1, ym + he / 2), (x0, ym + he / 2)]
    right_tab = [(x1, ym - he / 2), (x1 + Te - 0.1, ym - he / 2), (x1 + Te, ym - he / 2 + 0.1),
                 (x1 + Te, ym + he / 2 - 0.1), (x1 + Te - 0.1, ym + he / 2), (x1, ym + he / 2)]
    poly = ([(x0, y0)] + top + [(x1, y0), (x1, ym - he / 2)] + right_tab[1:-1] + [(x1, ym + he / 2), (x1, y1)]
            + list(reversed(bottom)) + [(x0, y1), (x0, ym + he / 2)] + left_tab[1:-1][::-1] + [(x0, ym - he / 2)])
    poly = dedupe(poly)
    pid = f"{ch}-R{k}"
    tabs = [[(u - rib["tab_len"] / 2, y0), (u - rib["tab_len"] / 2 + ch_, 0.0), (u + rib["tab_len"] / 2 - ch_, 0.0),
             (u + rib["tab_len"] / 2, y0)] for u in [cx - rib["x0"] + Te for cx in rib["tab_x"]]]
    tabs += [[(u - rib["tab_len"] / 2, y1), (u - rib["tab_len"] / 2 + ch_, y1 + Tr),
              (u + rib["tab_len"] / 2 - ch_, y1 + Tr), (u + rib["tab_len"] / 2, y1)]
             for u in [cx - rib["x0"] + Te for cx in rib["tab_x"]]]
    tabs += [left_tab, right_tab]
    folds = [([(x0, y0), (x1, y0)], "mountain"), ([(x0, y1), (x1, y1)], "mountain"),
             ([(x0, ym - he / 2), (x0, ym + he / 2)], "mountain"),
             ([(x1, ym - he / 2), (x1, ym + he / 2)], "mountain")]
    face = "top" if rib["side"] > 0 else "bottom"       # the side the face tabs point to, in the letter
    labels = [(Te + c / 2, ym - 0.05, f"{pid}", 0.24, 0, (90, 90, 90)),
              (Te + c / 2, ym + 0.2, f"tabs toward the {face}", 0.11, 0, (120, 120, 120))]
    if c >= 3.0:
        labels.append((Te + c / 2, ym + 0.38, f"{c:.1f} in long, {rib['y']:.1f} in from the bottom", 0.11, 0,
                       (120, 120, 120)))
    return Piece(pid, "rib", [poly], folds, tabs, labels, {"rib": rib, "length": c, "height": h})


# ------------------------------------------------------------------ faces

def face_polys(outline, mirror=False):
    """Front (or mirrored back) cut paths in page coordinates (y down, min corner 0, 0)."""
    H, W = outline.height, outline.width
    out = []
    for r in outline.rings:
        pts = [((W - x) if mirror else x, H - y) for x, y in r.pts]
        out.append(pts)
    return out


def pole(outline):
    """Point of the material farthest from every contour (for a label), and that distance."""
    best = (0.0, (outline.width / 2, outline.height / 2))
    step = 0.1
    nx, ny = int(outline.width / step) + 1, int(outline.height / step) + 1
    for i in range(nx):
        for j in range(ny):
            p = (i * step, j * step)
            if outline.inside(p):
                d = outline.clearance(p)
                if d > best[0]:
                    best = (d, p)
    return best[1], best[0]


# ------------------------------------------------------------------ the letter

class Letter:
    """All pieces of one letter at one size."""

    def __init__(self, ch, height=8.5, depth=1.5, ribs=3, scale=1.0, outline=None, tag=None):
        """The Poppins letter `ch` at `height`, or a ready `outline` (a font glyph part, see
        letters.Word): then `ch` is the character as typed and `tag` the piece id prefix."""
        if outline is None:
            ch = ch.upper()
        self.ch, self.depth, self.n_ribs, self.scale = ch, float(depth), ribs, scale
        self.tag = tag or ch
        self.requested_height = float(height)
        self.outline = outline if outline is not None else Outline(ch, height * scale)
        o = self.outline
        self.height, self.width = o.height, o.width
        self.anchors = self._anchors()
        by_ring = {}
        for num, ri, s in self.anchors:
            by_ring.setdefault(ri, []).append((num, s))
        self.wall, self.wall_plan = build_wall(self.tag, o, self.depth, TAB_IN, lambda ri: by_ring.get(ri, []))
        self.rib_plan = plan_ribs(o, self.depth, ribs)
        self.rib_pieces = [build_rib(self.tag, k + 1, r, self.depth, o) for k, r in enumerate(self.rib_plan)]
        self._mark_rib_ends()
        self.front = self._face("front")
        self.back = self._face("back")
        self.pieces = [self.front, self.back] + self.wall + self.rib_pieces

    # anchors: numbered points on the contours, printed on the faces and on the wall
    def _anchors(self):
        out = []
        num = 0
        for ri, ring in enumerate(self.outline.rings):
            breaks = plan_breaks(ring)
            last = 0.0
            num += 1
            out.append((num, ri, 0.0))
            for b in breaks:
                if b.kind == "crease" or b.s - last >= ANCHOR_SPACING_IN:
                    if b.s - last > 0.5 or b.kind == "crease":
                        num += 1
                        out.append((num, ri, b.s))
                        last = b.s
        return out

    def _face(self, which):
        o = self.outline
        mirror = which == "back"
        polys = face_polys(o, mirror)
        pid = f"{self.tag}-{'F' if which == 'front' else 'B'}"
        labels = []
        (px, py), clear = pole(o)
        py_page = o.height - py
        px_page = (o.width - px) if mirror else px
        size = max(0.34, min(0.55, clear * 0.7))
        title = "FRONT" if which == "front" else "BACK"
        sub = "print side = outside" if which == "front" else "mirror image, print side = outside"
        labels.append((px_page, py_page, f"{self.tag}  {title}", size * 0.5, 0, (100, 100, 100)))
        labels.append((px_page, py_page + size * 0.55, sub, size * 0.24, 0, (140, 140, 140)))
        for num, ri, s in self.anchors:
            ring = o.rings[ri]
            (x, y), _ = ring.at(s)
            i = max(k for k in range(ring.n) if ring.s[k] <= s + 1e-9)
            ix, iy = ring.inward(i) if abs(ring.s[i] - s) < 1e-6 else _left_normal(ring.at(s)[1])
            lx, ly = x + ix * 0.2, y + iy * 0.2
            labels.append(((o.width - lx) if mirror else lx, o.height - ly, str(num), 0.17, 0, (60, 60, 60)))
        piece = Piece(pid, which, polys, [], [], labels, {"mirror": mirror})
        return piece

    def _mark_rib_ends(self):
        """Printed rectangles on the wall where each rib end tab is glued."""
        o = self.outline
        index = {p.meta["ring"]: [] for p in self.wall}
        for p in self.wall:
            index[p.meta["ring"]].append(p)
        for rp in self.rib_pieces:
            rib = rp.meta["rib"]
            for x in (rib["x0"] - WALL_T_IN - 0.02, rib["x1"] + WALL_T_IN + 0.02):
                pt = (x, rib["y"])
                ri = min(range(len(o.rings)), key=lambda i: o.rings[i].nearest(pt)[0])
                s = o.rings[ri].nearest(pt)[1]
                for p in index[ri]:
                    if p.meta["s0"] <= s < p.meta["s1"]:
                        xl = s - p.meta["s0"]
                        T, D = TAB_IN, self.depth
                        hw = RIB_TAB_IN * 0.0 + 0.2
                        x0, x1 = max(0.02, xl - hw), min(p.meta["body"] - 0.02, xl + hw)
                        y0, y1 = T + 0.2, T + D - 0.2
                        p.folds.append(([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], "score"))
                        p.labels.append((xl, (y0 + y1) / 2, rp.id.split("-")[1], 0.15, -90, (40, 40, 40)))
                        p.meta["marks"].append(xl)
                        break
        for p in self.wall:                    # the title where no rib box or joint label is
            L = p.meta["body"]
            cands = [L * f / 20 for f in range(3, 18)]
            near = p.meta["marks"] + [0.0, L]
            x = max(cands, key=lambda c: min(abs(c - m) for m in near))
            title, sub = p.meta["title"]
            T, D = TAB_IN, self.depth
            p.labels.append((x, T + D / 2 - 0.12, title, 0.24, 0, (90, 90, 90)))
            p.labels.append((x, T + D / 2 + 0.17, sub, 0.12, 0, (120, 120, 120)))
            p.labels.append((x, T + 0.1, "FRONT side (read this upright)", 0.1, 0, (150, 150, 150)))
            p.labels.append((x, T + D - 0.1, "BACK side", 0.1, 0, (150, 150, 150)))

    # ----- checks

    def verify(self):
        """The test-fit: raises GeometryError if the pieces would not make this letter."""
        o = self.outline
        # 1. wall segments add up to each contour plus the overlap allowances
        for info, ring in zip(self.wall_plan, o.rings):
            body = sum(s["body"] for s in info["segments"])
            total = sum(s["total"] for s in info["segments"])
            if abs(body - ring.perimeter) > 1e-6:
                raise GeometryError(f"{ring.name}: wall segments {body:.4f} in, contour {ring.perimeter:.4f} in")
            want = ring.perimeter + OVERLAP_IN * len(info["segments"])
            if abs(total - want) > 1e-6:
                raise GeometryError(f"{ring.name}: segments with overlaps {total:.4f} in, expected {want:.4f} in")
            if info["tab_length"] < MIN_TAB_COVER * ring.perimeter:
                raise GeometryError(f"{ring.name}: glue tabs cover only {info['tab_length']:.1f} of "
                                    f"{ring.perimeter:.1f} in of the contour")
        if TAB_IN < 8 * MM or RIB_TAB_IN < 8 * MM or RIB_END_IN < 8 * MM:
            raise GeometryError("tabs narrower than 8 mm")
        # 2. every rib chord lies inside the outline offset by the wall thickness, with its tabs
        for rp in self.rib_pieces:
            r = rp.meta["rib"]
            n = max(2, int((r["x1"] - r["x0"]) / 0.05))
            for i in range(n + 1):
                p = (r["x0"] + (r["x1"] - r["x0"]) * i / n, r["y"])
                if not o.inside(p, margin=WALL_T_IN):
                    raise GeometryError(f"{rp.id}: chord leaves the letter (inset {WALL_T_IN / MM:.1f} mm) at {p}")
        # 3. the wall stands on simple contours that do not cross, and no glue tab reaches across a stroke
        problems = wall_problems(o, self.depth)
        if problems:
            raise GeometryError(problems[0])
        # 4. nothing finer than 1.5 mm in any cut
        for p in self.pieces:
            bad = thin_features(p.cuts)
            if bad:
                raise GeometryError(f"{p.id}: material or gap finer than 1.5 mm near {bad[0]}")
        return True

    def notes(self):
        """Things the builder should know that are not errors: contours with few glue tabs."""
        out = []
        for info, ring in zip(self.wall_plan, self.outline.rings):
            share = info["tab_length"] / ring.perimeter
            if share < LOW_TAB_COVER:
                out.append(f"glue tabs cover {share:.0%} of the {ring.name} (narrow stroke or tight curves): "
                           f"run a bead of glue along the join there")
        return out

    def tight_spots(self):
        """[(ring name, x, y, radius in)] of tight inside curves (tab left out, fold line on the wall)."""
        out = []
        for r in self.outline.rings:
            for z0, z1, st, rad, v in tight_zones(r):
                out.append((r.name, r.pts[v][0], r.pts[v][1], rad))
        return out

    def summary(self):
        return {"letter": self.ch, "height_in": round(self.height, 2), "width_in": round(self.width, 2),
                "depth_in": self.depth, "scale": round(self.scale, 3),
                "wall_segments": len(self.wall), "ribs": len(self.rib_pieces),
                "perimeter_in": round(self.outline.perimeter(), 2)}


def _segments_cross(p1, p2, p3, p4):
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = orient(p3, p4, p1), orient(p3, p4, p2)
    d3, d4 = orient(p1, p2, p3), orient(p1, p2, p4)
    return d1 * d2 < 0 and d3 * d4 < 0


def contour_crossings(outline):
    """Pairs of contour segments that cross (a self-intersecting wall): [(ring a, i, ring b, j)]."""
    segs = []
    for ri, r in enumerate(outline.rings):
        for i in range(r.n):
            segs.append((ri, i, r.pts[i], r.pts[(i + 1) % r.n]))
    arr = np.array([[min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])] for _, _, a, b in segs])
    out = []
    for k, (ri, i, a, b) in enumerate(segs):
        lo = arr[k + 1:]
        cand = np.nonzero((lo[:, 0] <= arr[k, 2]) & (lo[:, 2] >= arr[k, 0]) & (lo[:, 1] <= arr[k, 3])
                          & (lo[:, 3] >= arr[k, 1]))[0] + k + 1
        for m in cand:
            rj, j, c, d = segs[m]
            if rj == ri and (abs(i - j) <= 1 or abs(i - j) == outline.rings[ri].n - 1):
                continue
            if _segments_cross(a, b, c, d):
                out.append((ri, i, rj, j))
    return out


def wall_problems(outline, depth, tab=TAB_IN):
    """Why a wall of this depth would not stand: contours that cross (the wall would run through
    itself), and glue tabs whose free edge leaves the material (they would poke through the wall on
    the other side of a stroke).  Depth itself never makes the wall intersect: it stands square on
    the face; it is checked only to be positive."""
    out = []
    if depth <= 0:
        out.append("depth must be positive")
    for ra, i, rb, j in contour_crossings(outline)[:3]:
        out.append(f"contours cross: {outline.rings[ra].name} segment {i} and {outline.rings[rb].name} segment {j}")
    for ring in outline.rings:
        for b0, b1, f0, f1 in tab_spans(ring, plan_breaks(ring), tab, outline):
            for k in range(5):
                s = f0 + (f1 - f0) * k / 4
                (x, y), d = ring.at(s)
                q = (x - d[1] * tab, y + d[0] * tab)
                if not outline.inside(q):
                    out.append(f"{ring.name}: glue tab at {s:.2f} in reaches out of the letter")
                    break
    return out


def _left_normal(d):
    return (-d[1], d[0])


def thin_features(cuts, min_in=MIN_FEATURE_IN, step=0.02, near_arc=0.25):
    """Points where a closed cut path has material thinner than min_in: two boundary points of the
    same path closer than min_in whose midpoint is inside the paper and which are not just the two
    sides of one corner.  (A narrow V notch is air, not a sliver, and is allowed.)  Returns [(x, y)]."""
    bad = []
    for poly in cuts:
        n = len(poly)
        total = sum(math.dist(poly[i], poly[(i + 1) % n]) for i in range(n))
        st = max(step, total / 2800)
        pts, cum, acc = [], [], 0.0
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            ln = math.dist(a, b)
            k = max(1, int(ln / st))
            for j in range(k):
                pts.append((a[0] + (b[0] - a[0]) * j / k, a[1] + (b[1] - a[1]) * j / k))
                cum.append(acc + ln * j / k)
            acc += ln
        arr = np.array(pts)
        s = np.array(cum)
        d = np.hypot(arr[:, None, 0] - arr[None, :, 0], arr[:, None, 1] - arr[None, :, 1])
        sep = np.abs(s[:, None] - s[None, :])
        sep = np.minimum(sep, total - sep)
        ii, jj = np.nonzero(np.triu((d < min_in) & (sep > near_arc)))
        for i, j in zip(ii[:4000], jj[:4000]):
            mid = ((arr[i][0] + arr[j][0]) / 2, (arr[i][1] + arr[j][1]) / 2)
            if point_in_poly(mid, poly):
                bad.append((round(float(mid[0]), 3), round(float(mid[1]), 3)))
                break
        if bad:
            break
    return bad
