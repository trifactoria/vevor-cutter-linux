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

# tabs="v" (letters --tabs v): flaps on the faces along the straight runs, V-cut teeth on the wall strip
# along the curves (see plan_v and docs/paper-letters.md).  tabs="classic" is the layout above, unchanged.
TAB_MODES = ("v", "classic")
STRAIGHT_DEG = 3.0            # a vertex turning less than this can be inside a straight run ...
STRAIGHT_SAG_IN = 0.3 * MM    # ... and no vertex of the run lies further than this from its chord
STRAIGHT_MIN_IN = 0.5         # a shorter straight run counts as part of the curve (teeth)
FLAP_MIN_IN = 0.8             # straight runs at least this long get flaps on the faces (20 mm)
FLAP_IN = TAB_IN              # flap depth: it folds up and glues to the inside of the wall
FLAP_END_GAP_IN = 1.0 * MM    # a flap ends this far before the end of its run
FLAP_TAPER_DEG = 30.0         # flap ends slant in (more where a concave corner needs it)
FLAP_CLEAR_IN = 1.5 * MM      # in the flat a flap keeps this far from the letter and from other flaps
FLAP_MIN_FREE_IN = 8 * MM     # a flap's free edge is at least this long
TOOTH_SAG_IN = 0.5 * MM       # a tooth's straight base strays at most this far from the curve
TOOTH_MIN_IN = 4 * MM         # narrowest tooth aimed for on a tight curve ...
TOOTH_MIN_BASE_IN = 3 * MM    # ... and never narrower than this at the base
TOOTH_MAX_IN = 1.0            # widest tooth, on a gentle curve
TOOTH_MAX_TURN_DEG = (40.0, 25.0)   # the curve turns at most this much under one tooth (convex, concave)
TOOTH_CLOSE_IN = 1.0 * MM     # on an outside curve the V cuts close up to this gap when bent
TOOTH_SLIT_IN = 1.5 * MM      # V cut opening at the free edge where the teeth fan apart (inside curves)
TOOTH_TIP_IN = 2.0 * MM       # narrowest free edge; a tooth that would be narrower is made shorter
TOOTH_MIN_H_IN = 4.0 * MM     # shortest tooth
JOINT_CREASE_IN = 0.45        # tabs="v": a segment joint keeps this far after a crease (the end is not a stub)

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

    def __init__(self, pts, hole=False, name="", start=None):
        """start: a point; the ring then starts at its nearest vertex (a flat base corner, where a
        joint goes on purpose) instead of in the longest stretch between creases."""
        raw = dedupe(list(pts))
        if start is not None:
            k = min(range(len(raw)), key=lambda i: math.dist(raw[i], start))
            self._setup(raw[k:] + raw[:k])
        else:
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

    def __init__(self, ch, height_in=None, simplify_in=0.004, polys=None, flats=None):
        """`ch` at `height_in` from the bundled Poppins outlines, or `polys`: one part of a glyph (an
        outer contour and its holes) already in inches, y up (see letters.Word).  flats: the flat
        bottom edges [(xa, xb)] in the coordinates of `polys` (flatbase.cut_part); the outer ring then
        starts at the first one's left corner and `bases` holds their arc-length spans."""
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
        self.flats = sorted((a - x0, b - x0) for a, b in flats) if flats else []
        rings = []
        for i, p in enumerate(polys):
            hole = i != outer_i
            ccw = areas[i] > 0
            if ccw == hole:                      # outer must be ccw, counters cw
                p = p[::-1]
            start = (self.flats[0][0], 0.0) if self.flats and not hole else None
            rings.append(Ring(p, hole=hole, start=start))
        rings.sort(key=lambda r: r.hole)
        # counters in reading order, top to bottom
        rings[1:] = sorted(rings[1:], key=lambda r: -sum(p[1] for p in r.pts) / r.n)
        for k, r in enumerate(rings):
            r.name = "outer" if k == 0 else f"counter {k}"
        self.rings = rings
        self.bases = {}                          # {ring index: [(s0, s1)]}: the flat base edges
        if self.flats:
            ring = rings[0]
            spans = []
            for a, b in self.flats:
                ia = min(range(ring.n), key=lambda i: math.dist(ring.pts[i], (a, 0.0)))
                ib = min(range(ring.n), key=lambda i: math.dist(ring.pts[i], (b, 0.0)))
                sa, sb = ring.s[ia], ring.s[ib]
                if sb <= sa or math.dist(ring.pts[ia], (a, 0.0)) > 1e-6 or math.dist(ring.pts[ib], (b, 0.0)) > 1e-6:
                    raise GeometryError("flat base: the base corners are not on the outer contour")
                spans.append((sa, sb))
            self.bases = {0: spans}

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


def choose_splits(ring, breaks, max_body=MAX_BODY_IN, overlap=OVERLAP_IN, before=0.15):
    """Arc lengths where the ring is cut into segments: each at most max_body long, with no
    crease within `before` (0.15 in) before a joint, within 0.15 in after it, or under its overlap tab."""
    creases = [b.s for b in breaks if b.kind == "crease"]
    P = ring.perimeter

    def free(s):
        for c in creases:
            # joint at s, the overlap tab covers s .. s + overlap (mod P)
            d = (c - s) % P
            if d <= overlap + 0.15 or d >= P - before:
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


def choose_splits_bases(ring, breaks, bases, max_body=MAX_BODY_IN, overlap=OVERLAP_IN, before=0.15, spans=()):
    """choose_splits for a ring with flat base edges (bases: [(s0, s1)], the first starting at 0): each
    base is one segment of its own (the BASE plate), its joints at its two corners (creases on
    purpose: the overlap tab folds up there); the stretches between are split as choose_splits does,
    and never inside a glue tab (spans: [(b0, b1, ...)]): a joint sits between two teeth or where
    there is no tab, so no sliver of a tooth is left at a segment end."""
    creases = [b.s for b in breaks if b.kind == "crease"]
    P = ring.perimeter
    is_base = {(round(a, 9), round(b, 9)) for a, b in bases}
    tabs = [(sp[0], sp[1]) for sp in spans]
    ends = sorted({e for t in tabs for e in t})

    def free(s):
        for c in creases:
            d = (c - s) % P
            if d <= overlap + 0.15 or d >= P - before:
                return False
        return not any(b0 + 1e-6 < s < b1 - 1e-6 for b0, b1 in tabs)

    def candidates(ideal):
        grid = [ideal + sgn * step * 0.05 for step in range(0, 61) for sgn in (1, -1)]
        near = [e for e in ends if abs(e - ideal) <= 3.0]
        return sorted(grid + near, key=lambda x: abs(x - ideal))

    fixed = sorted({0.0, P} | {a for a, _ in bases} | {b for _, b in bases})
    out = [0.0]
    for a, b in zip(fixed, fixed[1:]):
        if (round(a, 9), round(b, 9)) in is_base:
            if b - a > max_body + 1e-9:
                raise GeometryError(f"{ring.name}: the flat base is {b - a:.1f} in, longer than a strip segment")
            out.append(b)
            continue
        for n in range(max(1, math.ceil((b - a) / max_body - 1e-9)), 13):
            pts, ok = [], True
            for k in range(1, n):
                ideal = a + k * (b - a) / n
                found = None
                for x in candidates(ideal):
                    if (pts[-1] if pts else a) + 0.8 < x < b - 0.8 and free(x):
                        found = x
                        break
                if found is None:
                    ok = False
                    break
                pts.append(found)
            seq = [a] + pts + [b]
            if ok and max(y - x for x, y in zip(seq, seq[1:])) <= max_body + 1e-9:
                out += pts + [b]
                break
        else:
            raise GeometryError(f"{ring.name}: cannot split the wall")
    return out


# ------------------------------------------------------------------ V tabs and face flaps (tabs="v")
#
# Straight runs of a contour at least FLAP_MIN_IN long get a flap on each face: it folds up along the
# straight edge and glues to the inside of the wall, so the wall strip has no tab there.  Everywhere
# else the strip has glue tabs: one long tab on a shorter straight run, and on a curve a row of teeth
# with V cuts between them.  A tooth is rigid paper: its base is a chord of the curve, so it is kept
# short enough that the chord strays at most TOOTH_SAG_IN from the curve (the width follows the local
# radius).  Where the teeth fold toward the centre of the curve (an outside, convex curve) each V cut
# is opened by 2 T tan(phi / 2) (phi: the turn between the two chords) plus TOOTH_CLOSE_IN, so the
# teeth do not overlap and the cuts close to about 1 mm when bent; where they fan apart (an inside,
# concave curve) a narrow V (TOOTH_SLIT_IN) is enough and the turn under one tooth is kept small so the
# gaps stay a few mm.  Spans are (b0, b1, f0, f1, h): base b0..b1 on the fold, free edge f0..f1 at
# depth h (arc lengths along the ring; classic spans are the same with h = T).


def _wrap_turn(ring, s0, s1):
    """Turning of the ring (rad, + left) at the vertices in (s0, s1], s0 <= s1, across the start too."""
    P = ring.perimeter
    tot = 0.0
    for i in range(ring.n):
        s = ring.s[i]
        for off in (-P, 0.0, P):
            if s0 < s + off <= s1:
                tot += ring.turn[i]
    return tot


def straight_runs(ring, min_len=STRAIGHT_MIN_IN):
    """Maximal straight runs of the ring: [(s0, s1)] with s0 in [0, P) and s1 = s0 + length (may pass
    P).  Inside a run every vertex turns less than STRAIGHT_DEG and lies within STRAIGHT_SAG_IN of the
    run's chord."""
    n, P = ring.n, ring.perimeter
    lim = math.radians(STRAIGHT_DEG)
    k0 = max(range(n), key=lambda i: abs(ring.turn[i]))          # a vertex that ends runs
    if abs(ring.turn[k0]) < lim:
        k0 = 0
    S = [0.0]                                                    # arc length from vertex k0, unwrapped
    for j in range(n):
        S.append(S[-1] + ring.edge[(k0 + j) % n])
    pts = [ring.pts[(k0 + j) % n] for j in range(n + 1)]
    runs = []
    a = 0
    while a < n:
        b = a + 1
        while b < n and abs(ring.turn[(k0 + b) % n]) < lim:
            pa, pc = pts[a], pts[b + 1]
            ln = math.dist(pa, pc) or 1e-12
            ok = all(abs((pc[0] - pa[0]) * (pts[m][1] - pa[1]) - (pc[1] - pa[1]) * (pts[m][0] - pa[0])) / ln
                     <= STRAIGHT_SAG_IN for m in range(a + 1, b + 1))
            if not ok:
                break
            b += 1
        if S[b] - S[a] >= min_len:
            s0 = (ring.s[k0] + S[a]) % P
            runs.append((s0, s0 + S[b] - S[a]))
        a = b
    return sorted(runs)


def _in_any(s, spans, P):
    return any(a - 1e-9 <= s <= b + 1e-9 or a - 1e-9 <= s + P <= b + 1e-9 for a, b in spans)


def plan_flaps(outline, rings_runs):
    """Face flaps: {ring index: [flap]} with flap = dict(s0, s1, poly) in letter space (y up): the base
    s0..s1 on a straight run (chord), the free edge FLAP_IN outward, ends slanted.  A flap that would
    touch the letter or another flap in the flat is shortened to its clear part or dropped."""
    out = {}
    accepted = []                                     # flap polygons (letter space), for the clash test
    for ri, ring in enumerate(outline.rings):
        flaps = []
        for r0, r1 in rings_runs[ri]:
            if r1 - r0 < FLAP_MIN_IN:
                continue
            ends = []
            for s in (r0, r1):                        # the turn at each end of the run
                i = min(range(ring.n), key=lambda k: min(abs(ring.s[k] - s % ring.perimeter),
                                                         ring.perimeter - abs(ring.s[k] - s % ring.perimeter)))
                ends.append(ring.turn[i])
            cand = _flap_for(ring, outline, r0 + FLAP_END_GAP_IN, r1 - FLAP_END_GAP_IN, ends, accepted)
            for f in cand:
                flaps.append(f)
                accepted.append(f["poly"])
        out[ri] = flaps
    return out


def _flap_inset(turn):
    """How far a flap's free edge is drawn in at an end where the contour turns by `turn`."""
    base = FLAP_IN * math.tan(math.radians(FLAP_TAPER_DEG))
    if turn < 0:                                     # concave: the neighbour's flap comes this way
        base = max(base, FLAP_IN * math.tan(min(-turn, math.radians(150)) / 2) + FLAP_CLEAR_IN)
    return base


def _flap_poly(ring, sa, sb, ia, ib):
    (pa, _), (pb, _) = ring.at(sa), ring.at(sb)
    ln = math.dist(pa, pb) or 1e-12
    u = ((pb[0] - pa[0]) / ln, (pb[1] - pa[1]) / ln)
    nrm = (u[1], -u[0])                              # outward: right of the direction of travel
    T = FLAP_IN
    fa = (pa[0] + nrm[0] * T + u[0] * ia, pa[1] + nrm[1] * T + u[1] * ia)
    fb = (pb[0] + nrm[0] * T - u[0] * ib, pb[1] + nrm[1] * T - u[1] * ib)
    return [pa, fa, fb, pb], u, nrm, ln


def _flap_for(ring, outline, sa, sb, ends, accepted, step=0.04):
    ia, ib = _flap_inset(ends[0]), _flap_inset(ends[1])
    poly, u, nrm, ln = _flap_poly(ring, sa, sb, ia, ib)
    if ln - ia - ib < FLAP_MIN_FREE_IN:
        return []
    pa = poly[0]
    m = max(2, int(ln / step) + 1)
    ok = []
    for k in range(m):
        t = ln * k / (m - 1)
        good = True
        for frac in (0.3, 0.65, 1.0):
            v = FLAP_IN * frac
            lo, hi = ia * frac, ln - ib * frac           # the slanted ends
            if not (lo - 1e-9 <= t <= hi + 1e-9):
                continue
            q = (pa[0] + u[0] * t + nrm[0] * v, pa[1] + nrm[1] * v + u[1] * t)
            if outline.inside(q) or outline.clearance(q) < v - STRAIGHT_SAG_IN - 1e-4:
                good = False
                break
            if frac == 1.0:
                q2 = (q[0] + nrm[0] * FLAP_CLEAR_IN, q[1] + nrm[1] * FLAP_CLEAR_IN)
                if outline.inside(q2) or outline.clearance(q2) < v + FLAP_CLEAR_IN - STRAIGHT_SAG_IN - 1e-4:
                    good = False
                    break
            if any(point_in_poly(q, A) or _poly_dist(q, A) < FLAP_CLEAR_IN for A in accepted):
                good = False
                break
        ok.append(good)
    if all(ok):
        return [{"s0": sa, "s1": sb, "poly": poly}]
    best, k = None, 0                                 # the longest clear stretch, square ends where cut
    while k < m:
        if not ok[k]:
            k += 1
            continue
        j = k
        while j + 1 < m and ok[j + 1]:
            j += 1
        if best is None or j - k > best[1] - best[0]:
            best = (k, j)
        k = j + 1
    if best is None:
        return []
    k, j = best
    ta = 0.0 if k == 0 else ln * k / (m - 1) + step
    tb = ln if j == m - 1 else ln * j / (m - 1) - step
    na = ia if k == 0 else FLAP_IN * math.tan(math.radians(FLAP_TAPER_DEG))
    nb = ib if j == m - 1 else FLAP_IN * math.tan(math.radians(FLAP_TAPER_DEG))
    if tb - ta - na - nb < FLAP_MIN_FREE_IN or tb - ta < FLAP_MIN_IN * 0.75:
        return []
    s_a, s_b = sa + ta * (sb - sa) / ln, sa + tb * (sb - sa) / ln
    return _flap_for(ring, outline, s_a, s_b, [ends[0] if k == 0 else 1.0, ends[1] if j == m - 1 else 1.0],
                     accepted, step) if (k, j) != (0, m - 1) else []


def _poly_dist(p, poly):
    return min(seg_dist(p, poly[i], poly[(i + 1) % len(poly)])[0] for i in range(len(poly)))


def local_radius(ring, s, w=0.12):
    """Signed radius (+ convex) of the ring around arc length s from the turning within +-w; inf if straight."""
    t = _wrap_turn(ring, s - w, s + w)
    return math.inf if abs(t) < 1e-9 else 2 * w / t


def tooth_pitch(R):
    """Tooth width (base) on a curve of signed radius R: the chord strays at most TOOTH_SAG_IN, the curve
    turns at most TOOTH_MAX_TURN_DEG under it, between TOOTH_MIN_IN and TOOTH_MAX_IN."""
    if math.isinf(R):
        return TOOTH_MAX_IN
    r = abs(R)
    cap = math.radians(TOOTH_MAX_TURN_DEG[0 if R > 0 else 1]) * r
    return max(TOOTH_MIN_IN, min(TOOTH_MAX_IN, math.sqrt(8 * r * TOOTH_SAG_IN), cap))


def _chord_angle(ring, a, b):
    (pa, _), (pb, _) = ring.at(a), ring.at(b)
    return math.atan2(pb[1] - pa[1], pb[0] - pa[0])


def _v_inset(phi, T):
    """How far a tooth side is drawn in at the free edge (depth T) next to a V cut where the chords turn
    by phi: half the cut's opening."""
    if phi > 0:
        return max(TOOTH_SLIT_IN / 2, T * math.tan(min(phi, math.radians(150)) / 2) + TOOTH_CLOSE_IN / 2)
    return TOOTH_SLIT_IN / 2


def v_tab_spans(ring, outline, covered=(), tab=TAB_IN):
    """The wall strip's glue tabs for tabs="v": [(b0, b1, f0, f1, h, kind)] (kind "tooth" | "long"),
    on the parts of the ring not `covered` (face flaps), never across the ring start (a joint), none
    over a tight inside curve.  With the outline, a tab that would reach across the stroke is made
    shorter or dropped."""
    P = ring.perimeter
    corner = math.radians(CORNER_DEG)
    blocked = [(a, b) for a, b in covered] + [(z0, z1) for z0, z1, *_ in tight_zones(ring)]
    # free intervals of [0, P] (blocked spans may pass P: fold them back)
    cuts = []
    for a, b in blocked:
        if b > P:
            cuts += [(a, P), (0.0, b - P)]
        else:
            cuts.append((a, b))
    cuts.sort()
    free, cur = [], 0.0
    for a, b in cuts:
        if a > cur:
            free.append((cur, a))
        cur = max(cur, b)
    if cur < P:
        free.append((cur, P))
    runs = straight_runs(ring)
    creases = [ring.s[i] for i in range(ring.n) if abs(ring.turn[i]) > corner]
    out = []
    for u0, u1 in free:
        if u1 - u0 < TOOTH_MIN_BASE_IN:
            continue
        hard = {u0, u1}
        hard |= {c for c in creases if u0 < c < u1}
        straight = []
        for r0, r1 in runs:
            for off in (0.0, -P, P):
                a, b = max(u0, r0 + off), min(u1, r1 + off)
                if b - a >= STRAIGHT_MIN_IN:
                    straight.append((a, b))
                    hard |= {a, b}
        hard = sorted(hard)
        merged = [hard[0]]
        for h in hard[1:]:                            # points closer than a tooth are one point
            if h - merged[-1] < TOOTH_MIN_BASE_IN:
                if h == u1:
                    merged[-1] = h
                continue
            merged.append(h)
        if merged[-1] != u1:
            merged[-1] = u1
        bounds = []
        for a, b in zip(merged, merged[1:]):
            mid = (a + b) / 2
            if any(x - 1e-9 <= mid <= y + 1e-9 for x, y in straight):
                bounds.append((a, b, "long"))
                continue
            # a curve: teeth spread by the local radius (density 1 / pitch)
            ss = [a + (b - a) * k / 40 for k in range(41)]
            dens = [1.0 / tooth_pitch(local_radius(ring, s)) for s in ss]
            cum = [0.0]
            for k in range(40):
                cum.append(cum[-1] + 0.5 * (dens[k] + dens[k + 1]) * (b - a) / 40)
            nt = max(1, round(cum[-1]))
            while nt > 1 and (b - a) / nt < TOOTH_MIN_IN:
                nt -= 1
            pts = [a]
            for k in range(1, nt):
                target = cum[-1] * k / nt
                j = next(j for j in range(1, 41) if cum[j] >= target)
                f = (target - cum[j - 1]) / ((cum[j] - cum[j - 1]) or 1)
                pts.append(ss[j - 1] + f * (ss[j] - ss[j - 1]))
            pts.append(b)
            bounds += [(x, y, "tooth") for x, y in zip(pts, pts[1:])]
        # V cut at every inner bound, from the turn between the neighbouring chords
        insets = [[0.0, 0.0] for _ in bounds]
        for k in range(len(bounds) - 1):
            a0, b0_, _ = bounds[k]
            a1, b1_, _ = bounds[k + 1]
            phi = (_chord_angle(ring, a1, b1_) - _chord_angle(ring, a0, b0_) + math.pi) % (2 * math.pi) - math.pi
            iv = _v_inset(phi, tab)
            insets[k][1] = iv
            insets[k + 1][0] = iv
        teeth = [_tooth(a, b, i0, i1, tab, kind) for (a, b, kind), (i0, i1) in zip(bounds, insets)]
        for _ in range(6):            # next to a shortened tooth the V must still open TOOTH_SLIT_IN at its tip
            changed = False
            for k in range(len(bounds) - 1):
                A, B = teeth[k], teeth[k + 1]
                if A is None or B is None or min(A[4], B[4]) >= tab - 1e-9:
                    continue
                need = TOOTH_SLIT_IN / 2 * tab / min(A[4], B[4])
                if insets[k][1] < need - 1e-12:
                    insets[k][1] = insets[k + 1][0] = need
                    changed = True
            if not changed:
                break
            teeth = [_tooth(a, b, i0, i1, tab, kind) for (a, b, kind), (i0, i1) in zip(bounds, insets)]
        found = []
        for span in teeth:
            if span is not None:
                found += _reach_v(span, ring, outline, tab)
        out += _drop_narrow_slots(found)
    return out


def _slot(A, B):
    """Opening of the V cut between neighbouring tabs A and B at the shorter one's free edge (inf if
    they do not share a base point)."""
    if abs(A[1] - B[0]) > 1e-9:
        return math.inf
    hm = min(A[4], B[4])
    return (A[1] - A[3]) * hm / A[4] + (B[2] - B[0]) * hm / B[4]


def _drop_narrow_slots(spans):
    """Leave out the shorter of two neighbouring tabs whose V cut would be narrower than TOOTH_SLIT_IN at
    the shorter one's tip (an air slot the blade cannot cut cleanly)."""
    spans = sorted(spans)
    changed = True
    while changed:
        changed = False
        for k in range(len(spans) - 1):
            A, B = spans[k], spans[k + 1]
            if _slot(A, B) < TOOTH_SLIT_IN - 1e-9 and abs(A[4] - B[4]) > 1e-9:
                spans.pop(k if A[4] < B[4] else k + 1)
                changed = True
                break
    return spans


def _tooth(a, b, i0, i1, T, kind):
    """(b0, b1, f0, f1, h, kind) or None: the free edge at depth T, or lower where the sides would meet."""
    if b - a < TOOTH_MIN_BASE_IN - 1e-9:
        return None
    h = T
    if b - a - i0 - i1 < TOOTH_TIP_IN:
        if i0 + i1 <= 0:
            return None
        h = T * (b - a - TOOTH_TIP_IN) / (i0 + i1)
        if h < TOOTH_MIN_H_IN:
            return None
    return (a, b, a + i0 * h / T, b - i1 * h / T, h, kind)


def tab_polygon(ring, span):
    """A tab of the wall folded onto the face, in letter space: rigid paper, its base on the chord."""
    b0, b1, f0, f1, h = span[:5]
    (pa, _), (pb, _) = ring.at(b0), ring.at(b1)
    ln = math.dist(pa, pb) or 1e-12
    u = ((pb[0] - pa[0]) / ln, (pb[1] - pa[1]) / ln)
    nl = (-u[1], u[0])                                # into the material

    def at(s, d):
        t = (s - b0) / ((b1 - b0) or 1e-12) * ln
        return (pa[0] + u[0] * t + nl[0] * d, pa[1] + u[1] * t + nl[1] * d)
    return [at(b0, 0.0), at(f0, h), at(f1, h), at(b1, 0.0)]


def _reach_v(span, ring, outline, T, step=0.05):
    """The tab if its free edge stays in the material (WALL_T_IN clear of every contour); a long tab is
    cut to its good parts (as classic), a tooth is made shorter (0.6 T) or dropped."""
    if outline is None:
        return [span]

    def good(sp):
        poly = tab_polygon(ring, sp)
        n = max(2, int(math.dist(poly[1], poly[2]) / step) + 1)
        for k in range(n):
            q = (poly[1][0] + (poly[2][0] - poly[1][0]) * k / (n - 1), poly[1][1] + (poly[2][1] - poly[1][1]) * k / (n - 1))
            m = ((poly[0][0] + poly[3][0]) / 2 * 0.5 + q[0] * 0.5, (poly[0][1] + poly[3][1]) / 2 * 0.5 + q[1] * 0.5)
            if not outline.inside(q, margin=WALL_T_IN) or not outline.inside(m):
                return False
        return True
    if good(span):
        return [span]
    b0, b1, f0, f1, h, kind = span
    if kind == "long" and b1 - b0 > 0.6:
        out = []
        for c0, c1, g0, g1 in _reach_ok((b0, b1, f0, f1), ring, h, outline, step):
            if c1 - c0 >= MIN_TAB_IN:
                out.append((c0, c1, g0, g1, h, kind))
        return out
    h2 = 0.6 * h
    if h2 >= TOOTH_MIN_H_IN:
        sp = (b0, b1, b0 + (f0 - b0) * 0.6, b1 - (b1 - f1) * 0.6, h2, kind)
        if good(sp):
            return [sp]
    return []


def overlap_area(p, q):
    """Area of the intersection of two convex polygons (Sutherland-Hodgman)."""
    def clip(subject, a, b):
        out = []
        for i, c in enumerate(subject):
            d = subject[(i + 1) % len(subject)]
            ci = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) >= 0
            di = (b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0]) >= 0
            if ci:
                out.append(c)
            if ci != di:
                ex, ey = d[0] - c[0], d[1] - c[1]
                fx, fy = b[0] - a[0], b[1] - a[1]
                den = ex * fy - ey * fx
                if abs(den) > 1e-15:
                    t = ((a[0] - c[0]) * fy - (a[1] - c[1]) * fx) / den
                    out.append((c[0] + ex * t, c[1] + ey * t))
        return out
    if signed_area(q) < 0:
        q = q[::-1]
    res = list(p)
    for i in range(len(q)):
        if not res:
            return 0.0
        res = clip(res, q[i], q[(i + 1) % len(q)])
    return abs(signed_area(res)) if len(res) >= 3 else 0.0


@dataclass
class TabPlan:
    """How one ring is glued (tabs="v"): face flaps and the wall's tabs, all in arc length."""
    flaps: list            # [dict(s0, s1, poly)]
    spans: list            # [(b0, b1, f0, f1, h, kind)]

    def covered(self):
        return [(f["s0"], f["s1"]) for f in self.flaps]


def plan_v(outline, flaps=True, reach_check=True):
    """[TabPlan per ring]: flaps on the straight runs (when `flaps`), teeth and long tabs elsewhere."""
    runs = {ri: straight_runs(r) for ri, r in enumerate(outline.rings)}
    for ri, spans in getattr(outline, "bases", {}).items():
        # a flat base edge has no face flaps: the BASE plate carries its own tabs to both faces
        P = outline.rings[ri].perimeter
        runs[ri] = [(r0, r1) for r0, r1 in runs[ri]
                    if not any(min(r1 + off, b) - max(r0 + off, a) > 1e-6 for a, b in spans for off in (0.0, -P))]
    fl = plan_flaps(outline, runs) if flaps else {ri: [] for ri in runs}
    out = []
    for ri, ring in enumerate(outline.rings):
        cov = [(f["s0"], f["s1"]) for f in fl[ri]]
        spans = v_tab_spans(ring, outline if reach_check else None, cov)
        out.append(TabPlan(fl[ri], spans))
    return out


def coverage(ring, plan):
    """Check that every stretch of the ring is glued at most once (a flap or a wall tab, not both, and
    no two tabs over the same stretch).  Returns (share glued, [problems])."""
    P = ring.perimeter
    iv = []
    for f in plan.flaps:
        a, b = f["s0"], f["s1"]
        iv += [(a, P, "flap"), (0.0, b - P, "flap")] if b > P else [(a, b, "flap")]
    iv += [(sp[0], sp[1], sp[5]) for sp in plan.spans]
    iv.sort()
    problems = []
    for (a0, b0, k0), (a1, b1, k1) in zip(iv, iv[1:]):
        if a1 < b0 - 1e-6:
            problems.append(f"{ring.name}: {k0} and {k1} both glue {a1:.2f}-{min(b0, b1):.2f} in")
    share = sum(b - a for a, b, _ in iv) / P
    return share, problems


def build_wall(ch, outline, depth, tab=TAB_IN, anchor_of=None, ribs=(), reach_check=True, tabs="classic",
               v_plan=None):
    """Wall segment pieces for every ring.  Returns (pieces, plan) where plan has the totals
    the tests check.  tabs="v": the glue tabs come from v_plan (plan_v), none where a face flap is."""
    T, D = tab, depth
    mode = tabs
    pieces = []
    plan = []
    seg_no = 0
    joint_no = 0
    for ri, ring in enumerate(outline.rings):
        breaks = plan_breaks(ring)
        bases = getattr(outline, "bases", {}).get(ri, [])
        if mode == "v":
            spans = [sp[:5] for sp in v_plan[ri].spans]
        else:
            spans = [sp + (T,) for sp in tab_spans(ring, breaks, tab, outline if reach_check else None)]
        if bases:
            try:
                splits = choose_splits_bases(ring, breaks, bases, before=JOINT_CREASE_IN if mode == "v" else 0.15,
                                             spans=spans)
            except GeometryError:
                splits = choose_splits_bases(ring, breaks, bases, spans=spans)
        elif mode == "v":
            try:
                splits = choose_splits(ring, breaks, before=JOINT_CREASE_IN)
            except GeometryError:
                splits = choose_splits(ring, breaks)
        else:
            splits = choose_splits(ring, breaks)
        nseg = len(splits) - 1
        joints0 = joint_no
        glued = sum(sp[1] - sp[0] for sp in spans)
        if mode == "v":
            glued += sum(f["s1"] - f["s0"] for f in v_plan[ri].flaps)
        ring_info = {"ring": ri, "name": ring.name, "perimeter": ring.perimeter, "segments": [],
                     "tab_length": glued}
        for k in range(nseg):
            sa, sb = splits[k], splits[k + 1]
            L = sb - sa
            seg_no += 1
            pid = f"{ch}-W{seg_no}"
            jn = joints0 + k + 1                 # joint at the end of this segment
            jp = joints0 + (k if k > 0 else nseg)   # joint at the start (the previous segment's end)
            # outline: top chain (front tab), overlap tab, bottom chain (back tab), left end
            top, bottom, tabs = [(0.0, T)], [], []
            ok = _tab_ok if mode != "v" else _tooth_ok
            for b0, b1, f0, f1, h in spans:
                if b1 <= sa + 1e-9 or b0 >= sb - 1e-9:
                    continue
                quad = [(b0 - sa, T), (f0 - sa, T - h), (f1 - sa, T - h), (b1 - sa, T)]
                q = clip_x(quad, 0.0, L)
                if len(q) >= 3 and ok(q, T - h):
                    q = _order_tab(q)
                    top += q
                    tabs.append(q)
                yb = 2 * T + D if h == T else T + D + h
                qb = [(b0 - sa, T + D), (f0 - sa, yb), (f1 - sa, yb), (b1 - sa, T + D)]
                q = clip_x(qb, 0.0, L)
                if len(q) >= 3 and ok(q, yb):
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
            corner = [i for i in range(ring.n) if abs(ring.s[i] - sb % ring.perimeter) < 1e-6]
            if bases and corner and any(abs(sb % ring.perimeter - c % ring.perimeter) < 1e-6
                                        for sp in bases for c in sp):
                # a joint on a base corner: the overlap tab folds up there, along the joint
                folds.append(([(L, T + m), (L, T + D - m)], "mountain" if ring.turn[corner[0]] > 0 else "valley"))
            base = any(abs(sa - a) < 1e-6 and abs(sb - b) < 1e-6 for a, b in bases)
            if anchor_of:
                for num, s in anchor_of(ri):
                    if sa - 1e-9 <= s < sb - 1e-9:
                        labels.append((s - sa + 0.04, T + 0.17, str(num), 0.17, 0, (60, 60, 60)))
            labels.append((L + ov / 2 - 0.02, T + D / 2, f"J{jn}", 0.17, -90, (40, 40, 40)))
            labels.append((0.12, T + 0.3, f"J{jp}", 0.15, -90, (40, 40, 40)))
            meta = {"ring": ri, "s0": sa, "s1": sb, "body": L, "joint_end": jn, "joint_start": jp,
                    "width": 2 * T + D, "title": (f"{pid}", f"{ring.name}, from {sa:.1f} in"), "marks": [],
                    "base": base}
            if base:
                meta["title"] = (f"{pid} BASE", f"flat bottom {L:.1f} x {D:.1f} in, ends fold up")
            if mode == "v":
                mine = [sp for sp in v_plan[ri].spans if sp[0] < sb - 1e-9 and sp[1] > sa + 1e-9]
                flap_len = 0.0
                for f in v_plan[ri].flaps:
                    for off in (0.0, -ring.perimeter):
                        flap_len += max(0.0, min(sb, f["s1"] + off) - max(sa, f["s0"] + off))
                meta["glue"] = {"teeth": sum(1 for sp in mine if sp[5] == "tooth"),
                                "long": sum(1 for sp in mine if sp[5] == "long"), "flap_in": flap_len}
            pieces.append(Piece(pid, "wall", [poly], folds, tabs, labels, meta))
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


def _tooth_ok(q, y_free):
    """tabs="v": a clipped tab is kept if its base is at least TOOTH_MIN_BASE_IN wide and it still
    reaches its free edge."""
    ys = [p[1] for p in q]
    free = [p[0] for p in q if abs(p[1] - y_free) < 1e-9]
    ybase = max(ys) if y_free < min(ys) + 1e-9 else min(ys)
    base = [p[0] for p in q if abs(p[1] - ybase) < 1e-9]
    return bool(free) and len(base) >= 2 and max(base) - min(base) >= TOOTH_MIN_BASE_IN - 1e-9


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
        y0 = outline.height * fr
        for dy in (0.0, -0.1, 0.1, -0.2, 0.2, -0.3, 0.3):
            got = _chords_at(outline, y0 + dy, clear, min_len, max_len)
            if got is not None:
                chords += got
                break
    return chords


def _chords_at(outline, y, clear, min_len, max_len):
    """The rib chords on the scan line at y, or None when one would leave the letter (the line grazes a
    contour that runs nearly level, so the chord's middle is closer to it than the paper clearance)."""
    chords = []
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
        n = max(2, int((x1 - x0) / 0.05))
        if not all(outline.inside((x0 + (x1 - x0) * i / n, y), margin=WALL_T_IN) for i in range(n + 1)):
            return None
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


def face_with_flaps(outline, flaps, mirror=False):
    """(cuts, folds, tabs) of a face with its flaps (plan_flaps: {ring: [flap]}), page coordinates as
    face_polys.  A flap replaces the stretch s0..s1 of the contour in the cut by its three outer sides;
    the stretch itself becomes a fold (mountain: the flap folds away from the printed side)."""
    H, W = outline.height, outline.width

    def pg(p):
        return ((W - p[0]) if mirror else p[0], H - p[1])
    cuts, folds, tabs = [], [], []
    for ri, ring in enumerate(outline.rings):
        fl = sorted(flaps.get(ri, []), key=lambda f: f["s0"])
        if not fl:
            cuts.append([pg(p) for p in ring.pts])
            continue
        P = ring.perimeter
        # start at a vertex outside every flap, walk once round
        start = next((i for i in range(ring.n) if not any(f["s0"] < ring.s[i] + off < f["s1"]
                                                          for f in fl for off in (0.0, P))), None)
        if start is None:                     # (a ring that is all flap: cannot happen, runs end at corners)
            cuts.append([pg(p) for p in ring.pts])
            continue
        s_start = ring.s[start]
        events = []                           # (unwrapped s, flap) after the start
        for f in fl:
            s0 = f["s0"] if f["s0"] >= s_start else f["s0"] + P
            if s0 < s_start:
                s0 += P
            events.append((s0, f))
        events.sort(key=lambda e: e[0])
        out = []
        verts =[(ring.s[(start + j) % ring.n] + (P if (start + j) >= ring.n else 0.0), ring.pts[(start + j) % ring.n])
                 for j in range(ring.n)]
        j = 0
        for s0, f in events:
            while j < len(verts) and verts[j][0] < s0 - 1e-9:
                out.append(verts[j][1])
                j += 1
            s1 = s0 + (f["s1"] - f["s0"])
            poly = f["poly"]
            out += [poly[0], poly[1], poly[2], poly[3]]
            fold = [poly[0]] + [v for sv, v in verts if s0 + 1e-9 < sv < s1 - 1e-9] + [poly[3]]
            folds.append(([pg(p) for p in fold], "mountain"))
            tabs.append([pg(p) for p in poly])
            while j < len(verts) and verts[j][0] <= s1 + 1e-9:
                j += 1
        out += [v for _, v in verts[j:]]
        cuts.append([pg(p) for p in dedupe(out)])
    return cuts, folds, tabs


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

    def __init__(self, ch, height=8.5, depth=1.5, ribs=3, scale=1.0, outline=None, tag=None, tabs="classic",
                 flaps=True, foot="auto"):
        """The Poppins letter `ch` at `height`, or a ready `outline` (a font glyph part, see
        letters.Word): then `ch` is the character as typed and `tag` the piece id prefix.
        tabs: "classic" (glue tabs on the wall strip all round) or "v" (flaps on the faces along the
        straight runs, V-cut teeth on the strip along the curves; flaps=False: teeth and long tabs only).
        An outline with flat base edges (flatbase.cut_part) gets the BASE plate (a strip segment) and,
        with foot="auto", a FOOT plate when its centre of mass is not well inside the flat edges
        (foot=False: never; foot=(x0, x1): that span)."""
        if tabs not in TAB_MODES:
            raise ValueError(f"tabs must be one of {', '.join(TAB_MODES)}")
        if outline is None:
            ch = ch.upper()
        self.ch, self.depth, self.n_ribs, self.scale = ch, float(depth), ribs, scale
        self.tag = tag or ch
        self.tabs = tabs
        self.requested_height = float(height)
        self.outline = outline if outline is not None else Outline(ch, height * scale)
        o = self.outline
        self.height, self.width = o.height, o.width
        self.anchors = self._anchors()
        by_ring = {}
        for num, ri, s in self.anchors:
            by_ring.setdefault(ri, []).append((num, s))
        self.v_plan = plan_v(o, flaps=flaps) if tabs == "v" else None
        self.wall, self.wall_plan = build_wall(self.tag, o, self.depth, TAB_IN, lambda ri: by_ring.get(ri, []),
                                               tabs=tabs, v_plan=self.v_plan)
        self.rib_plan = plan_ribs(o, self.depth, ribs)
        self.rib_pieces = [build_rib(self.tag, k + 1, r, self.depth, o) for k, r in enumerate(self.rib_plan)]
        self._mark_rib_ends()
        self.front = self._face("front")
        self.back = self._face("back")
        self.foot = None
        self.standing = None
        if o.flats:
            from . import flatbase
            own = flatbase.stability(o)
            span = None
            if foot == "auto" and not own["ok"]:
                span = flatbase.foot_span(o)
            elif foot not in ("auto", False, None):
                span = tuple(foot)
            if span is not None:
                self.foot = flatbase.build_foot(self.tag, span, own["contact"], self.depth)
            self.standing = {"own": own, "with_foot": flatbase.stability(o, foot=span) if span else None}
        self.pieces = [self.front, self.back] + self.wall + self.rib_pieces + ([self.foot] if self.foot else [])

    @property
    def base_pieces(self):
        """The BASE plate(s): the wall segments along the flat bottom edges."""
        return [p for p in self.wall if p.meta.get("base")]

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
        folds, tabs = [], []
        if self.v_plan is not None and any(p.flaps for p in self.v_plan):
            polys, folds, tabs = face_with_flaps(o, {ri: p.flaps for ri, p in enumerate(self.v_plan)}, mirror)
        else:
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
        piece = Piece(pid, which, polys, folds, tabs, labels, {"mirror": mirror})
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
        # 1b. each strip, measured along its fold line, is as long as the stretch of outline it covers
        for row in self.strip_lengths():
            if row["strip_in"] < row["outline_in"] - 0.5 * MM:
                raise GeometryError(f"{row['id']}: strip {row['strip_in'] / MM:.1f} mm, outline "
                                    f"{row['outline_in'] / MM:.1f} mm")
        # 1c. tabs="v": nothing glued twice, and the teeth do not overlap when folded onto the face
        if self.v_plan is not None:
            for ring, plan in zip(o.rings, self.v_plan):
                _, problems = coverage(ring, plan)
                if problems:
                    raise GeometryError(problems[0])
                bad = bent_overlaps(ring, plan.spans)
                if bad:
                    raise GeometryError(f"{ring.name}: teeth overlap when folded at {bad[0]:.2f} in")
        # 2. every rib chord lies inside the outline offset by the wall thickness, with its tabs
        for rp in self.rib_pieces:
            r = rp.meta["rib"]
            n = max(2, int((r["x1"] - r["x0"]) / 0.05))
            for i in range(n + 1):
                p = (r["x0"] + (r["x1"] - r["x0"]) * i / n, r["y"])
                if not o.inside(p, margin=WALL_T_IN):
                    raise GeometryError(f"{rp.id}: chord leaves the letter (inset {WALL_T_IN / MM:.1f} mm) at {p}")
        # 3. the wall stands on simple contours that do not cross, and no glue tab reaches across a stroke
        problems = wall_problems(o, self.depth, v_plan=self.v_plan)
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

    def strip_lengths(self):
        """[{id, ring, strip_in, outline_in}] per wall segment: the strip's fold line (the front fold, from
        the piece) against the length of the contour polyline from the segment's start to its end."""
        out = []
        for p in self.wall:
            ring = self.outline.rings[p.meta["ring"]]
            sa, sb = p.meta["s0"], p.meta["s1"]
            pts = [ring.at(sa)[0]] + [ring.pts[i] for i in range(ring.n) if sa + 1e-9 < ring.s[i] < sb - 1e-9]
            pts.append(ring.at(sb)[0] if sb < ring.perimeter - 1e-9 else ring.pts[0])
            fold = p.folds[0][0]
            out.append({"id": p.id, "ring": p.meta["ring"],
                        "strip_in": sum(math.dist(a, b) for a, b in zip(fold, fold[1:])),
                        "outline_in": sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))})
        return out

    def glue_summary(self):
        """tabs="v": per ring {flap_in, flap_count, teeth, long, share}; None for classic."""
        if self.v_plan is None:
            return None
        out = []
        for ring, plan in zip(self.outline.rings, self.v_plan):
            share, _ = coverage(ring, plan)
            out.append({"ring": ring.name, "flaps": len(plan.flaps),
                        "flap_in": sum(f["s1"] - f["s0"] for f in plan.flaps),
                        "teeth": sum(1 for sp in plan.spans if sp[5] == "tooth"),
                        "long": sum(1 for sp in plan.spans if sp[5] == "long"), "share": share})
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


def bent_overlaps(ring, spans, tol=0.05 * MM * MM):
    """Arc lengths where two neighbouring tabs overlap once folded flat onto the face (rigid teeth on
    the chords, tab_polygon), with more than `tol` square inches in common."""
    out = []
    srt = sorted(spans)
    for a, b in zip(srt, srt[1:]):
        if b[0] - a[1] > 0.05:
            continue
        if overlap_area(tab_polygon(ring, a), tab_polygon(ring, b)) > tol:
            out.append(a[1])
    return out


def bent_gaps(ring, spans):
    """[(arc length, gap in, radius)] between the free corners of neighbouring tabs once folded."""
    out = []
    srt = sorted(spans)
    for a, b in zip(srt, srt[1:]):
        if b[0] - a[1] > 1e-6:
            continue
        pa, pb = tab_polygon(ring, a), tab_polygon(ring, b)
        out.append((a[1], math.dist(pa[2], pb[1]), local_radius(ring, a[1])))
    return out


def wall_problems(outline, depth, tab=TAB_IN, v_plan=None):
    """Why a wall of this depth would not stand: contours that cross (the wall would run through
    itself), and glue tabs whose free edge leaves the material (they would poke through the wall on
    the other side of a stroke).  Depth itself never makes the wall intersect: it stands square on
    the face; it is checked only to be positive.  v_plan (tabs="v"): its teeth instead of the classic
    tabs, placed as rigid paper on their chords."""
    out = []
    if depth <= 0:
        out.append("depth must be positive")
    for ra, i, rb, j in contour_crossings(outline)[:3]:
        out.append(f"contours cross: {outline.rings[ra].name} segment {i} and {outline.rings[rb].name} segment {j}")
    if v_plan is not None:
        for ring, plan in zip(outline.rings, v_plan):
            for sp in plan.spans:
                poly = tab_polygon(ring, sp)
                for k in range(5):
                    q = (poly[1][0] + (poly[2][0] - poly[1][0]) * k / 4, poly[1][1] + (poly[2][1] - poly[1][1]) * k / 4)
                    if not outline.inside(q):
                        out.append(f"{ring.name}: glue tab at {sp[0]:.2f} in reaches out of the letter")
                        break
        return out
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
