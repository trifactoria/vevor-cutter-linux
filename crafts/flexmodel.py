"""A folding model of the trihexaflexagon (stdlib only).

The strip is 9 equilateral triangles t0..t8 plus a glue tab t9, in a row,
alternately pointing up and down (paper coordinates, side 1, t0 at the left).
Hinge i is the edge between triangle i and i+1.  The tab is glued back to back
onto t0, so t0 and the tab move as one leaf ("leaf 0").

A flat state is fixed by which hinges are folded flat (180 degrees): a flat
hinge keeps both triangles on one isometry, a folded hinge reflects the next
triangle across the hinge line.  Each triangle carries an isometry T (paper
-> table plane, seen from above): det(T) > 0 means its front faces up.

The flexagon is built by folding hinges 0, 3 and 6 (state 0).  A pinch flex
"from the top" folds the three alternate radii whose hinges join the top
leaves of neighbouring sectors (they meet top side to top side) and opens the
three folded hinges.  The new hexagon forms around a new centre (a former rim
corner).  Its orientation: the three new pats stay at the azimuth of the
radius they were pinched on, so the state is mirrored if the computed
geometry has them in the opposite cyclic order.  In a new pat the two
touching sides are the sides that were up before the pinch.

docs/crafts.md explains the model and the tests check it (hinge edges meet,
the glue closes, three flexes come back to the start, each picture side is
used once).
"""

import math

H = math.sqrt(3) / 2
NTRI = 10          # t0..t8 and the tab t9
TAB = 9
ID = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


# ---------------------------------------------------------------- geometry

def paper_triangle(i):
    k = i // 2
    if i % 2 == 0:
        return [(float(k), 0.0), (k + 1.0, 0.0), (k + 0.5, H)]
    return [(k + 0.5, H), (k + 1.0, 0.0), (k + 1.5, H)]


def hinge_edge(i):
    a, b = paper_triangle(i), paper_triangle(i + 1)
    return [p for p in a if any(math.dist(p, q) < 1e-9 for q in b)]


def mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2, a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def apply(m, p):
    return (m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5])


def det(m):
    return m[0] * m[3] - m[1] * m[2]


def inverse(m):
    a, b, c, d, e, f = m
    k = a * d - b * c
    ia, ib, ic, id_ = d / k, -b / k, -c / k, a / k
    return (ia, ib, ic, id_, -(ia * e + ic * f), -(ib * e + id_ * f))


def reflection(p, q):
    dx, dy = q[0] - p[0], q[1] - p[1]
    ln = math.hypot(dx, dy)
    ux, uy = dx / ln, dy / ln
    a, b, d = 2 * ux * ux - 1, 2 * ux * uy, 2 * uy * uy - 1
    return (a, b, b, d, p[0] - a * p[0] - b * p[1], p[1] - b * p[0] - d * p[1])


def rotation(theta, about=(0.0, 0.0)):
    c, s = math.cos(theta), math.sin(theta)
    x, y = about
    return (c, s, -s, c, x - c * x + s * y, y - s * x - c * y)


def translation(dx, dy):
    return (1.0, 0.0, 0.0, 1.0, dx, dy)


MIRROR_X = (1.0, 0.0, 0.0, -1.0, 0.0, 0.0)   # reflect across the x axis


def _key(p):
    return (round(p[0], 6) + 0.0, round(p[1], 6) + 0.0)


def place(folded):
    """Isometries of t0..t9 for a set of folded hinges, with T0 = identity."""
    T = [ID]
    for i in range(NTRI - 1):
        t = T[-1]
        if i in folded:
            e = [apply(t, p) for p in hinge_edge(i)]
            t = mul(reflection(*e), t)
        T.append(t)
    return T


# ---------------------------------------------------------------- states

class FlexError(ValueError):
    pass


def side_name(tri, front):
    return f"t{tri}{'F' if front else 'B'}"


class State:
    """One flat hexagon state, seen from above, centred on the origin."""

    def __init__(self, folded, T, stacks):
        self.folded = frozenset(folded)
        self.T = T                      # 10 isometries paper -> table
        self.stacks = stacks            # sector -> [leaf, ...] top to bottom
        self.sector = {}
        for s, leaves in stacks.items():
            for lf in leaves:
                self.sector[lf] = s

    # leaf 0 is t0 + tab; other leaves are triangle numbers 1..8
    def up_side(self, leaf):
        if leaf == 0:
            return side_name(0, True) if det(self.T[0]) > 0 else side_name(TAB, True)
        return side_name(leaf, det(self.T[leaf]) > 0)

    def down_side(self, leaf):
        if leaf == 0:
            return side_name(TAB, True) if det(self.T[0]) > 0 else side_name(0, True)
        return side_name(leaf, det(self.T[leaf]) < 0)

    def side_map(self, side):
        """Isometry paper -> table for the triangle that carries `side`."""
        return self.T[int(side[1:-1])]

    def top_face(self):
        """[(sector, side)] visible from above."""
        return [(s, self.up_side(self.stacks[s][0])) for s in range(6)]

    def bottom_face(self):
        return [(s, self.down_side(self.stacks[s][-1])) for s in range(6)]

    def hidden_sides(self):
        out = []
        for s in range(6):
            st = self.stacks[s]
            for a, b in zip(st, st[1:]):
                out += [self.down_side(a), self.up_side(b)]
        return out


def leaf_of(tri):
    return 0 if tri in (0, TAB) else tri


def corners(T, i):
    return [_key(apply(T[i], p)) for p in paper_triangle(i)]


def sector_of(pts, centre=(0.0, 0.0)):
    others = [p for p in pts if math.dist(p, centre) > 1e-6]
    mx = sum(p[0] for p in others) / 2 - centre[0]
    my = sum(p[1] for p in others) / 2 - centre[1]
    return round(((math.degrees(math.atan2(my, mx)) - 30) % 360) / 60) % 6


def radius_angle(k):
    """Radius k is the boundary between sector k-1 and sector k."""
    return math.radians(60 * k)


def analyse(T):
    """Centre, sectors and leaves of a placement, or raise FlexError."""
    cs = [set(corners(T, i)) for i in range(NTRI)]
    if cs[TAB] != cs[0]:
        raise FlexError("the glue tab does not lie on t0")
    common = set.intersection(*cs[:TAB])
    if len(common) != 1:
        raise FlexError("the triangles do not share one centre corner")
    return common.pop()


def normalise(T, centre):
    """Translate the centre to the origin and turn t0's sector to start at a radius."""
    T = [mul(translation(-centre[0], -centre[1]), t) for t in T]
    return T


def check_hexagon(T, folded):
    """Raise FlexError unless T is a flat hexagon: one centre, 6 sectors of
    1 or 2 leaves alternating, flat hinges on radii between neighbouring
    sectors, folded hinges inside a sector, glue closed."""
    centre = analyse(T)
    if math.dist(centre, (0, 0)) > 1e-6:
        raise FlexError("centre not at the origin")
    sec = [sector_of(corners(T, i)) for i in range(NTRI)]
    if sec[TAB] != sec[0]:
        raise FlexError("tab and t0 in different sectors")
    counts = [len({leaf_of(i) for i in range(NTRI) if sec[i] == s}) for s in range(6)]
    if sorted(counts) != [1, 1, 1, 2, 2, 2] or any(counts[s] == counts[(s + 1) % 6] for s in range(6)):
        raise FlexError(f"sector leaf counts {counts}")
    for h in range(NTRI - 1):
        a, b = h, h + 1
        ea = {_key(apply(T[a], p)) for p in hinge_edge(h)}
        eb = {_key(apply(T[b], p)) for p in hinge_edge(h)}
        if ea != eb:
            raise FlexError(f"hinge {h} edges do not meet")
        if h in folded:
            if sec[a] != sec[b]:
                raise FlexError(f"folded hinge {h} spans two sectors")
        else:
            if (sec[a] - sec[b]) % 6 not in (1, 5):
                raise FlexError(f"flat hinge {h} is not between neighbouring sectors")
    return sec


def make_state(folded, T, stacks):
    st = State(folded, T, stacks)
    check_hexagon(T, folded)
    for s in range(6):
        if sorted(stacks[s]) != sorted({leaf_of(i) for i in range(NTRI)
                                        if sector_of(corners(T, i)) == s}):
            raise FlexError(f"stack of sector {s} does not match the geometry")
    return st


def flat_hinge_radius(T, h):
    """Radius number (0..5) a flat hinge lies on."""
    p, q = [apply(T[h], v) for v in hinge_edge(h)]
    far = p if math.dist(p, (0, 0)) > math.dist(q, (0, 0)) else q
    return round((math.degrees(math.atan2(far[1], far[0])) % 360) / 60) % 6


def hinge_leaves(h):
    return leaf_of(h), leaf_of(h + 1)


def initial_state():
    """Fold hinges 0, 3 and 6, glue the tab to the back of t0.  In each pat
    the leaf whose flat hinge is on the pat's clockwise radius lies on top
    (hinge 0 is a valley fold: t1 over t0)."""
    folded = {0, 3, 6}
    T = place(folded)
    centre = analyse(T)
    T = normalise(T, centre)
    sec = [sector_of(corners(T, i)) for i in range(NTRI)]
    stacks = {}
    for s in range(6):
        leaves = sorted({leaf_of(i) for i in range(NTRI) if sec[i] == s})
        if len(leaves) == 2:
            def on_cw(lf):
                for h in range(NTRI - 1):
                    if h in folded or lf not in hinge_leaves(h):
                        continue
                    if flat_hinge_radius(T, h) == s:
                        return True
                return False
            leaves.sort(key=lambda lf: 0 if on_cw(lf) else 1)
        stacks[s] = leaves
    st = make_state(folded, T, stacks)
    if st.stacks[sec[1]][0] != 1:
        raise FlexError("expected t1 on top of t0 in the first state")
    return st


def flex(st):
    """Pinch flex from the top.  Returns the next State."""
    top = {s: st.stacks[s][0] for s in range(6)}
    spines = {}
    for h in range(NTRI - 1):
        if h in st.folded:
            continue
        a, b = hinge_leaves(h)
        sa, sb = st.sector[a], st.sector[b]
        if top[sa] == a and top[sb] == b:
            spines[flat_hinge_radius(st.T, h)] = h
    if len(spines) != 3 or len({r % 2 for r in spines}) != 1:
        raise FlexError(f"cannot pinch: spines {sorted(spines)}")
    if len(st.folded) != 3:
        raise FlexError("expected three folded hinges")
    new_folded = set(spines.values())
    T = place(new_folded)
    centre = analyse(T)
    T = normalise(T, centre)
    # Orientation: new pat at spine radius r must keep the cyclic order of r.
    sec = [sector_of(corners(T, i)) for i in range(NTRI)]
    order = sorted(spines)                                  # azimuth order, counter-clockwise
    pat_sectors = [sec[spines[r]] for r in order]
    d1 = (pat_sectors[1] - pat_sectors[0]) % 6
    if d1 == 4:                                             # clockwise: mirror
        T = [mul(MIRROR_X, t) for t in T]
    elif d1 != 2:
        raise FlexError("new pats are not two sectors apart")
    sec = [sector_of(corners(T, i)) for i in range(NTRI)]
    stacks = {}
    for s in range(6):
        leaves = sorted({leaf_of(i) for i in range(NTRI) if sec[i] == s})
        if len(leaves) == 2:
            # touching sides = sides that were up before; the leaf whose old
            # up side now faces down is the top leaf.
            def old_up_now_down(lf):
                was_front_up = det(st.T[lf]) > 0
                is_front_up = det(T[lf]) > 0
                return was_front_up != is_front_up
            flags = [old_up_now_down(lf) for lf in leaves]
            if flags.count(True) != 1:
                raise FlexError(f"pat in sector {s} cannot close: {leaves}")
            leaves.sort(key=lambda lf: 0 if old_up_now_down(lf) else 1)
        stacks[s] = leaves
    return make_state(new_folded, T, stacks)


def states(n=3):
    out = [initial_state()]
    for _ in range(n - 1):
        out.append(flex(out[-1]))
    return out


def same_state(a, b):
    """Equal up to a rotation of the whole hexagon."""
    if a.folded != b.folded:
        return False
    for k in range(6):
        R = rotation(radius_angle(k))
        if all(_close(mul(R, ta), tb) for ta, tb in zip(a.T, b.T)):
            return all(a.stacks[s] == b.stacks[(s + k) % 6] for s in range(6))
    return False


def _close(m1, m2):
    return all(abs(x - y) < 1e-6 for x, y in zip(m1, m2))


def face_plan():
    """For the three states reached by flexing from the top: the six sides
    seen on top, each with its paper -> hexagon isometry.  Returns
    [[(side, sector, T), ...] * 3]."""
    sts = states(3)
    plan = []
    for st in sts:
        plan.append([(side, s, st.side_map(side)) for s, side in st.top_face()])
    return plan
