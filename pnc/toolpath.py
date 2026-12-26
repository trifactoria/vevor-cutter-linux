"""Cut order, overcut and blade offset, in page mm (docs/print-and-cut.md, 6.3-6.4).

The blade offset is a port of the line handling of Inkcut 2.1.7's
BladeOffsetFilter (process_move, process_line, the continuity arc, 5 degree
cutoff).  Inkcut: Copyright (c) 2018-2019 Jairus Martin, GPLv3, like this repo.
Curves are flattened before this runs, so only lines are needed.

Overcut is applied before the blade offset, so the offset arcs are computed on
the extended path and the overcut is not lost (Inkcut does the reverse).
"""

import math

CUTOFF_DEG = 5.0
ARC_TOL_MM = 0.005


def _bbox(pts):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _inside(inner, outer):
    return (inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]
            and inner != outer)


def order_paths(paths, start=(0.0, 0.0)):
    """Inner before outer (by bounding box), otherwise nearest neighbour from
    `start` (page mm).  Each path keeps its own direction and start point.
    `paths` are objects with .points; returns them reordered."""
    boxes = [_bbox(p.points) for p in paths]
    n = len(paths)
    # inner_of[j] = indices of paths that must be cut before j
    must_first = [{i for i in range(n) if i != j and _inside(boxes[i], boxes[j])} for j in range(n)]
    done = set()
    out = []
    pos = start
    while len(out) < n:
        ready = [j for j in range(n) if j not in done and must_first[j] <= done]
        if not ready:  # cannot happen with strict containment, but stay safe
            ready = [j for j in range(n) if j not in done]
        j = min(ready, key=lambda k: (math.dist(pos, paths[k].points[0]), k))
        done.add(j)
        out.append(paths[j])
        pos = paths[j].points[-1]
    return out


def add_overcut(points, closed, overcut_mm):
    """Closed paths: continue past the start by overcut_mm along the path."""
    if not closed or overcut_mm <= 0 or len(points) < 3:
        return list(points)
    out = list(points)
    left = overcut_mm
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        seg = math.dist(a, b)
        if seg <= 0:
            continue
        if seg >= left:
            t = left / seg
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            return out
        out.append(b)
        left -= seg
    return out


class BladeOffset:
    """Holder path for a trailing drag knife.

    The tip trails the holder axis by `offset` along the last direction of
    travel.  The state (last direction) carries over between paths, as the
    blade's swivel does.  Angles are in page coordinates (y down).
    """

    def __init__(self, offset_mm, cutoff_deg=CUTOFF_DEG):
        self.r = offset_mm
        self.cutoff = cutoff_deg
        self.last_dir = None   # unit vector of the tip's last move
        self.tip = None

    def _off(self, p, d):
        if d is None:
            d = (0.0, 1.0)   # unknown swivel: Inkcut uses (0, r)
        return (p[0] + self.r * d[0], p[1] + self.r * d[1])

    def move(self, p):
        self.tip = p
        return self._off(p, self.last_dir)

    def line(self, p):
        """Returns holder points for a tip line from the current tip to p."""
        out = []
        dx, dy = p[0] - self.tip[0], p[1] - self.tip[1]
        ln = math.hypot(dx, dy)
        if ln < 1e-9:
            return out
        nd = (dx / ln, dy / ln)
        if self.last_dir is not None:
            a0 = math.atan2(self.last_dir[1], self.last_dir[0])
            a1 = math.atan2(nd[1], nd[0])
            diff = math.degrees(a1 - a0)
            diff = (diff + 180.0) % 360.0 - 180.0
            if abs(diff) > self.cutoff:
                out.extend(self._arc(self.tip, a0, math.radians(diff)))
        self.last_dir = nd
        self.tip = p
        out.append(self._off(p, nd))
        return out

    def _arc(self, c, a0, da):
        r = self.r
        step = 2 * math.acos(max(-1.0, 1 - ARC_TOL_MM / r)) if r > ARC_TOL_MM else math.pi / 4
        n = max(2, int(math.ceil(abs(da) / step)))
        return [(c[0] + r * math.cos(a0 + da * i / n), c[1] + r * math.sin(a0 + da * i / n))
                for i in range(1, n + 1)]

    def path(self, points):
        out = [self.move(points[0])]
        for p in points[1:]:
            out.extend(self.line(p))
        return out


def build(paths, start=(0.0, 0.0), blade_offset_mm=0.24, overcut_mm=0.02):
    """paths -> list of holder polylines in page mm, in cut order.

    For pen-test mode pass blade_offset_mm=0 and overcut_mm=0: the pen draws
    the paths exactly.
    """
    ordered = order_paths(paths, start)
    bo = BladeOffset(blade_offset_mm) if blade_offset_mm > 0 else None
    out = []
    for p in ordered:
        pts = add_overcut(p.points, p.closed, overcut_mm)
        out.append(bo.path(pts) if bo else list(pts))
    return ordered, out
