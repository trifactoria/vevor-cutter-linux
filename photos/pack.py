"""Rectangle packer for photo sheets: MaxRects with 90 degree rotation, several heuristics and orderings.

Everything is in inches.  An item is the *cell* a piece needs (cut size + bleed on both sides + the gap
to its neighbours); the bin is the usable sheet grown by the same slack at its edges, so a photo can sit
right at the margin.  Obstacles (crosshair keep-outs, pieces already placed) are removed from the free
space before packing.  The free rectangles that are left are exact: a rectangle fits in the leftover space
if and only if it fits in one of them.
"""
import itertools
import random

EPS = 1e-6
FRAMES = [("2x3", 2, 3), ("wallet 2.5x3.5", 2.5, 3.5), ("3x5", 3, 5), ("3.5x5", 3.5, 5), ("4x4", 4, 4), ("4x5", 4, 5),
          ("4x5.125", 4, 5.125), ("4x6", 4, 6), ("4x6.125", 4, 6.125), ("5x7", 5, 7), ("8x10", 8, 10)]
HEURISTICS = ("bssf", "baf", "bl", "blsf")
MAX_RANDOM = 300
MAX_PERMUTE = 6


def _inter(a, b):
    return a[0] < b[2] - EPS and b[0] < a[2] - EPS and a[1] < b[3] - EPS and b[1] < a[3] - EPS


def _contains(a, b):
    """a contains b"""
    return a[0] <= b[0] + EPS and a[1] <= b[1] + EPS and a[2] >= b[2] - EPS and a[3] >= b[3] - EPS


def _prune(rects):
    out = []
    for i, r in enumerate(rects):
        if any(i != j and _contains(o, r) and (not _contains(r, o) or j < i) for j, o in enumerate(rects)):
            continue
        out.append(r)
    return out


def subtract(free, cut):
    """The free rectangles (x0, y0, x1, y1) minus the rectangle cut; maximal rectangles only."""
    out = []
    for f in free:
        if not _inter(f, cut):
            out.append(f)
            continue
        if cut[0] > f[0] + EPS:
            out.append((f[0], f[1], cut[0], f[3]))
        if cut[2] < f[2] - EPS:
            out.append((cut[2], f[1], f[2], f[3]))
        if cut[1] > f[1] + EPS:
            out.append((f[0], f[1], f[2], cut[1]))
        if cut[3] < f[3] - EPS:
            out.append((f[0], cut[3], f[2], f[3]))
    return _prune(out)


def initial_free(bin_rect, obstacles=()):
    free = [tuple(bin_rect)]
    for o in obstacles:
        free = subtract(free, o)
    return free


def _score(h, f, w, hh):
    fw, fh = f[2] - f[0], f[3] - f[1]
    if h == "bssf":
        return (min(fw - w, fh - hh), max(fw - w, fh - hh))
    if h == "blsf":
        return (max(fw - w, fh - hh), min(fw - w, fh - hh))
    if h == "baf":
        return (fw * fh - w * hh, min(fw - w, fh - hh))
    return (f[1] + hh, f[0])                        # bl: lowest bottom edge, then leftmost


def _place_one(free, w, hh, rotate_ok, h):
    best = None
    for f in free:
        for rot, (cw, ch) in ((False, (w, hh)), (True, (hh, w))) if rotate_ok and abs(w - hh) > EPS else ((False, (w, hh)),):
            if cw <= f[2] - f[0] + EPS and ch <= f[3] - f[1] + EPS:
                s = (_score(h, f, cw, ch), rot)
                if best is None or s < best[0]:
                    best = (s, (f[0], f[1], f[0] + cw, f[1] + ch), rot)
    return None if best is None else (best[1], best[2])


def _run(items, free, order, h, allow_rot=True):
    free = list(free)
    placed, unplaced = {}, []
    for i in order:
        key, w, hh, rot_ok = items[i]
        r = _place_one(free, w, hh, rot_ok and allow_rot, h)
        if r is None:
            unplaced.append(key)
            continue
        rect, rot = r
        placed[key] = (rect, rot)
        free = subtract(free, rect)
    return placed, unplaced, free


def _quality(items, placed, free):
    dims = {k: (w, hh) for k, w, hh, _ in items}
    area = sum(dims[k][0] * dims[k][1] for k in placed)
    biggest = max(((f[2] - f[0]) * (f[3] - f[1]) for f in free), default=0)
    return (round(area, 6), len(placed), -sum(1 for _, r in placed.values() if r), round(biggest, 6))


def pack(items, bin_rect, obstacles=(), keep_order=False, seed=1):
    """items: [(key, w, h, rotate_ok)] (cell sizes).  Returns (placed, unplaced, free):
    placed = {key: ((x0, y0, x1, y1), rotated)}, unplaced = [key], free = [rect]."""
    free0 = initial_free(bin_rect, obstacles)
    n = len(items)
    given = list(range(n))
    if keep_order or n <= 1:
        orders = [given]
    else:
        sorts = [lambda i: -items[i][1] * items[i][2], lambda i: -max(items[i][1:3]), lambda i: -min(items[i][1:3]),
                 lambda i: -items[i][1], lambda i: -items[i][2], lambda i: -(items[i][1] + items[i][2])]
        orders = [given] + [sorted(given, key=s) for s in sorts]
        if n <= MAX_PERMUTE:
            orders += [list(p) for p in itertools.permutations(given)]
        else:
            rng = random.Random(seed)
            for _ in range(MAX_RANDOM):
                p = given[:]
                rng.shuffle(p)
                orders.append(p)
    seen, best = set(), None
    for o in orders:
        if tuple(o) in seen:
            continue
        seen.add(tuple(o))
        for h in HEURISTICS:
            for allow in (False, True) if any(it[3] for it in items) else (False,):
                placed, unplaced, free = _run(items, free0, o, h, allow)
                q = _quality(items, placed, free)
                if best is None or q > best[0]:
                    best = (q, placed, unplaced, free)
    _, placed, unplaced, free = best
    return placed, unplaced, sorted(free, key=lambda f: (f[1], f[0]))


def frames_that_fit(free, extra_w=0.0, extra_h=0.0, frames=FRAMES):
    """Standard frames that still fit in the leftover space and how many of each (placed greedily, rotation
    allowed).  extra_w / extra_h: the slack a cell needs beyond the frame (bleed and gap)."""
    out = []
    for name, w, h in frames:
        f, n = list(free), 0
        while True:
            r = _place_one(f, w + extra_w, h + extra_h, True, "bssf")
            if r is None:
                break
            f = subtract(f, r[0])
            n += 1
        if n:
            out.append({"frame": name, "w_in": w, "h_in": h, "count": n})
    return out
