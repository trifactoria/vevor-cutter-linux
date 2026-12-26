"""Dodecahedron net (stdlib): the solid's faces unfolded along a spanning
tree into the plane, seen from outside (the printed side is the outside).

The tree is the classic two-flower net: the top face with its five
neighbours, the bottom face with its five, and one edge joining the rings.
Edges not in the tree are glued: each such 3D edge appears twice on the net
outline, and gets one glue tab, on alternate edges round the outline.
"""

import math
from itertools import combinations

PHI = (1 + 5 ** 0.5) / 2


def _sub(a, b): return tuple(x - y for x, y in zip(a, b))
def _add(a, b): return tuple(x + y for x, y in zip(a, b))
def _mul(a, k): return tuple(x * k for x in a)
def _dot(a, b): return sum(x * y for x, y in zip(a, b))
def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def _norm(a): return math.sqrt(_dot(a, a))
def _unit(a): return _mul(a, 1 / _norm(a))


def solid():
    """(vertices, faces): 20 points with edge length 1; 12 faces as vertex
    index lists, counter-clockwise seen from outside; and face normals."""
    v = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    for a in (-1, 1):
        for b in (-1, 1):
            v += [(0, a / PHI, b * PHI), (a / PHI, b * PHI, 0), (a * PHI, 0, b / PHI)]
    s = 1 / (2 / PHI)
    v = [_mul(p, s) for p in v]
    normals = []
    for a in (-1, 1):
        for b in (-1, 1):
            normals += [(0, a * PHI, b), (a * PHI, b, 0), (a, 0, b * PHI)]
    faces, ns = [], []
    for n in normals:
        n = _unit(n)
        d = sorted(range(20), key=lambda i: -_dot(v[i], n))[:5]
        c = _mul(tuple(map(sum, zip(*[v[i] for i in d]))), 1 / 5)
        u = _unit(_sub(v[d[0]], c))
        w = _cross(n, u)
        d.sort(key=lambda i: math.atan2(_dot(_sub(v[i], c), w), _dot(_sub(v[i], c), u)))
        faces.append(d)
        ns.append(n)
    return v, faces, ns


def face_edges(f):
    return [(f[k], f[(k + 1) % len(f)]) for k in range(len(f))]


def adjacency(faces):
    """{frozenset(edge): [face, face]}"""
    out = {}
    for fi, f in enumerate(faces):
        for e in face_edges(f):
            out.setdefault(frozenset(e), []).append(fi)
    return out


def two_flower_tree(faces, normals, top_dir=(0.0, 1.0, PHI)):
    """Tree edges [(parent, child, 3D edge)] and the top face index."""
    adj = adjacency(faces)
    top = max(range(12), key=lambda i: _dot(normals[i], _unit(top_dir)))
    bot = min(range(12), key=lambda i: _dot(normals[i], _unit(top_dir)))
    def nbrs(f):
        return [g for e, fs in adj.items() if f in fs for g in fs if g != f]
    ring_t, ring_b = nbrs(top), nbrs(bot)
    tree = []
    for g in ring_t:
        tree.append((top, g, _shared(faces, top, g)))
    for g in ring_b:
        tree.append((bot, g, _shared(faces, bot, g)))
    # join the flowers through one ring-ring edge
    for a in sorted(ring_t):
        for b in sorted(ring_b):
            if b in nbrs(a):
                tree.append((a, b, _shared(faces, a, b)))
                return tree, top, bot
    raise ValueError("no edge between the rings")


def _shared(faces, a, b):
    e = set(faces[a]) & set(faces[b])
    assert len(e) == 2
    return frozenset(e)


def _basis(verts, face, n):
    c = _mul(tuple(map(sum, zip(*[verts[i] for i in face]))), 1 / len(face))
    u = _unit(_sub(verts[face[0]], c))
    w = _cross(n, u)
    return c, u, w


def _local(verts, face, n):
    c, u, w = _basis(verts, face, n)
    return {i: (_dot(_sub(verts[i], c), u), _dot(_sub(verts[i], c), w)) for i in face}


class Net:
    def __init__(self, edge=1.0):
        self.verts, self.faces, self.normals = solid()
        self.edge = edge
        tree, self.top, self.bottom = two_flower_tree(self.faces, self.normals)
        self.tree_edges = {e for _, _, e in tree}
        links = {}
        for a, b, e in tree:
            links.setdefault(a, []).append((b, e))
            links.setdefault(b, []).append((a, e))
        self.parent = {}
        children = {}
        seen, todo = {self.top}, [self.top]
        while todo:
            f = todo.pop(0)
            for g, e in sorted(links.get(f, []), key=lambda t: t[0]):
                if g not in seen:
                    seen.add(g)
                    todo.append(g)
                    children.setdefault(f, []).append((g, e))
                    self.parent[g] = (f, e)
        # place faces: pos[f][vertex] = 2D point (edge length `edge`)
        self.pos = {}
        root = self.top
        loc = _local(self.verts, self.faces[root], self.normals[root])
        self.pos[root] = {i: _mul(p, edge) for i, p in loc.items()}
        self.xform = {root: (1.0, 0.0, 0.0, 0.0)}          # cos, sin, tx, ty: local -> net
        order = [root]
        for f in order:
            for c, e in children.get(f, []):
                self._place(c, e, f)
                order.append(c)
        if len(self.pos) != 12:
            raise ValueError("tree does not reach every face")

    def _place(self, child, e, parent):
        a, b = sorted(e)
        P = self.pos[parent]
        loc = {i: _mul(p, self.edge) for i, p in _local(self.verts, self.faces[child], self.normals[child]).items()}
        la, lb = loc[a], loc[b]
        ta, tb = P[a], P[b]
        ang = math.atan2(tb[1] - ta[1], tb[0] - ta[0]) - math.atan2(lb[1] - la[1], lb[0] - la[0])
        c, s = math.cos(ang), math.sin(ang)
        rot = lambda p: (c * p[0] - s * p[1], s * p[0] + c * p[1])
        ra = rot(la)
        tx, ty = ta[0] - ra[0], ta[1] - ra[1]
        self.pos[child] = {i: (rot(p)[0] + tx, rot(p)[1] + ty) for i, p in loc.items()}
        self.xform[child] = (c, s, tx, ty)

    # ------------------------------------------------------------ queries

    def polygon(self, f):
        return [self.pos[f][i] for i in self.faces[f]]

    def centroid(self, f):
        pts = self.polygon(f)
        return (sum(p[0] for p in pts) / 5, sum(p[1] for p in pts) / 5)

    def fold_edges(self):
        """Tree edges as 2D segments [(edge, p, q)] (11 of them)."""
        out = []
        for c, (p, e) in self.parent.items():
            a, b = sorted(e)
            out.append((e, self.pos[c][a], self.pos[c][b]))
        return out

    def outline(self):
        """Net outline as directed edges in order round the net:
        [(face, (a, b) 3D vertex ids, p2d, q2d)].  38 edges."""
        bnd = []
        for f, face in enumerate(self.faces):
            for a, b in face_edges(face):
                if frozenset((a, b)) not in self.tree_edges:
                    bnd.append((f, (a, b), self.pos[f][a], self.pos[f][b]))
        key = lambda p: (round(p[0], 6), round(p[1], 6))
        start = {}
        for k, e in enumerate(bnd):
            start.setdefault(key(e[2]), []).append(k)
        if any(len(v) != 1 for v in start.values()):
            raise ValueError("the net outline touches itself")
        out = [bnd[0]]
        used = {0}
        while len(out) < len(bnd):
            k = start[key(out[-1][3])][0]
            if k in used:
                raise ValueError("outline is not one loop")
            used.add(k)
            out.append(bnd[k])
        return out

    def glue_pairs(self):
        """{frozenset(3D edge): [outline index, outline index]}"""
        pairs = {}
        for k, (_, e, _, _) in enumerate(self.outline()):
            pairs.setdefault(frozenset(e), []).append(k)
        return pairs

    def tabs(self):
        """Outline indices that carry a tab: alternate edges round the
        outline, as long as that gives each glued pair exactly one tab."""
        pairs = self.glue_pairs()
        n = len(self.outline())
        for parity in (0, 1):
            chosen = [k for k in range(n) if k % 2 == parity]
            if all(sum(1 for k in ks if k in chosen) == 1 for ks in pairs.values()):
                return chosen
        # fallback: one tab per pair, the first edge of each
        return sorted(ks[0] for ks in pairs.values())

    def up_dir(self, f):
        """Picture 'up' for face f in net coords: towards the top face on the
        solid (the ornament hangs from the top face)."""
        n = self.normals[f]
        top_n = self.normals[self.top]
        up3 = _sub(top_n, _mul(n, _dot(top_n, n)))
        if _norm(up3) < 1e-6:
            # top or bottom face: point at its first tree neighbour
            c = self.centroid(f)
            q = self.polygon(f)[0]
            v = (q[0] - c[0], q[1] - c[1])
            ln = math.hypot(*v)
            return (v[0] / ln, v[1] / ln)
        c3, u, w = _basis(self.verts, self.faces[f], n)
        lx, ly = _dot(up3, u), _dot(up3, w)
        cs, sn, _, _ = self.xform[f]
        v = (cs * lx - sn * ly, sn * lx + cs * ly)
        ln = math.hypot(*v)
        return (v[0] / ln, v[1] / ln)


def tab_polygon(p, q, centre, height, angle_p=50.0, angle_q=50.0):
    """Trapezoid tab on edge p-q, on the side away from `centre`; its ends
    leave the edge at angle_p / angle_q degrees."""
    ex, ey = q[0] - p[0], q[1] - p[1]
    ln = math.hypot(ex, ey)
    ux, uy = ex / ln, ey / ln
    nx, ny = -uy, ux
    mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
    if (mx - centre[0]) * nx + (my - centre[1]) * ny < 0:
        nx, ny = -nx, -ny
    ip = min(height / math.tan(math.radians(angle_p)), ln * 0.42)
    iq = min(height / math.tan(math.radians(angle_q)), ln * 0.42)
    return [p, q, (q[0] + nx * height - ux * iq, q[1] + ny * height - uy * iq),
            (p[0] + nx * height + ux * ip, p[1] + ny * height + uy * ip)]


def outside_angle(prev_dir, next_dir):
    """Angle (deg) outside the net between the outline edge arriving at a
    vertex (direction prev_dir) and the one leaving it (next_dir)."""
    a_in = math.atan2(-prev_dir[1], -prev_dir[0])      # back along the arriving edge
    a_out = math.atan2(next_dir[1], next_dir[0])
    inside = math.degrees(a_in - a_out) % 360           # the faces' corners (outline runs counter-clockwise)
    return 360.0 - inside


def tab_shapes(net, height, max_angle=50.0, notch_margin=8.0):
    """{outline index: polygon} for the tabs; a tab end next to a narrow
    notch (36 degrees between ring faces) is made steep enough to clear the
    neighbouring face."""
    ol = net.outline()
    n = len(ol)
    out = {}
    def d(k):
        _, _, p, q = ol[k % n]
        return (q[0] - p[0], q[1] - p[1])
    angles = []
    for k in range(n):
        angles.append(outside_angle(d(k - 1), d(k)))        # at the start vertex of edge k
    for k in net.tabs():
        f, _, p, q = ol[k]
        ap_ = min(max_angle, angles[k] - notch_margin)
        aq_ = min(max_angle, angles[(k + 1) % n] - notch_margin)
        out[k] = tab_polygon(p, q, net.centroid(f), height, ap_, aq_)
    return out


def convex_overlap(A, B, eps=1e-7):
    """True if the interiors of convex polygons A and B overlap."""
    for poly in (A, B):
        n = len(poly)
        for k in range(n):
            p, q = poly[k], poly[(k + 1) % n]
            nx, ny = -(q[1] - p[1]), q[0] - p[0]
            pa = [nx * x + ny * y for x, y in A]
            pb = [nx * x + ny * y for x, y in B]
            if max(pa) <= min(pb) + eps * math.hypot(nx, ny) or max(pb) <= min(pa) + eps * math.hypot(nx, ny):
                return False
    return True


def pieces(net, tab_h):
    """All convex pieces (faces and tabs) for overlap checks."""
    out = [("face", f, net.polygon(f)) for f in range(12)]
    for k, poly in sorted(tab_shapes(net, tab_h).items()):
        out.append(("tab", k, poly))
    return out


def overlaps(net, tab_h):
    ps = pieces(net, tab_h)
    return [(a[:2], b[:2]) for a, b in combinations(ps, 2) if convex_overlap(a[2], b[2])]
