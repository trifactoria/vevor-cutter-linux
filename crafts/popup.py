"""Step (box) pop-up geometry for a card folded across y = 5.5 in (stdlib).

Flat sheet, page inches (y down).  The top half (y < 5.5) is the back wall,
the bottom half the base.  A step is two parallel slits at x0 and x1 that
cross the fold: `rise` above it and `depth` below it.  Between the slits:

    y_top = 5.5 - rise          valley fold (wall -> tread)
    y_mid = 5.5 - rise + depth  mountain fold (tread -> riser, front edge of the step)
    y_bot = 5.5 + depth         valley fold (riser -> base)

With the card open at 90 degrees the strip is a box `rise` tall and `depth`
deep: the tread is the top, the riser the front.  The card fold between the
steps is a valley fold.

The figure is printed on the tread with its base on y_mid and cut out except
along that base, which is not creased.  It stays in the plane of the riser,
so it stands up from the front edge of the step, parallel to the back wall.

In a cross-section (x fixed) with the hinge at O, base direction e_b, wall
direction e_w (opening angle theta): W = rise e_w, B = depth e_b and the
front edge M = W + B.  Tread W..M, riser B..M, figure M + t e_w for
t in [0, fig_h].  Every point is a e_b + b e_w with a, b >= 0, so it stays
between the two halves; closed (theta = 0) the farthest point is at
rise + depth + fig_h from the fold, which must fit in the 5.5 in half.
Everything turns about lines parallel to x, so steps whose x ranges do not
overlap cannot touch each other.
"""

import math
from dataclasses import dataclass

FOLD_Y = 5.5
HALF = 5.5           # fold to card edge
CARD_W = 8.5

MARGIN = 0.3         # closed: keep this far inside the card edge
BACK_CLEAR = 0.2     # figure top to the tread's back fold
SIDE_CLEAR = 0.2     # figure to the slits
MIN_ATTACH = 0.2     # mountain fold left on each side of the figure base
MIN_GAP = 0.25       # between neighbouring steps
EDGE = 0.35          # slits from the paper edge
MIN_RISE = 0.3


@dataclass
class Step:
    name: str
    x0: float           # left slit
    x1: float           # right slit
    rise: float         # slit length above the fold = box height
    depth: float        # slit length below the fold = tread depth
    fig_x0: float       # figure extent on paper
    fig_x1: float
    fig_h: float        # from the base (y_mid) up
    base_x0: float      # attached base (uncut, on y_mid)
    base_x1: float

    @property
    def y_top(self):
        return FOLD_Y - self.rise

    @property
    def y_mid(self):
        return FOLD_Y - self.rise + self.depth

    @property
    def y_bot(self):
        return FOLD_Y + self.depth

    def closed_reach(self):
        """Distance from the fold of the farthest point when the card is closed."""
        return self.rise + self.depth + self.fig_h


def slits(steps):
    out = []
    for s in steps:
        out.append((f"{s.name}-slit-left", [(s.x0, s.y_top), (s.x0, s.y_bot)]))
        out.append((f"{s.name}-slit-right", [(s.x1, s.y_top), (s.x1, s.y_bot)]))
    return out


def folds(steps, x_min=0.15, x_max=CARD_W - 0.15):
    """[(id, kind, [(x, y), (x, y)])]: the card fold between the steps and
    the three folds of each step."""
    out = []
    xs = sorted(steps, key=lambda s: s.x0)
    x = x_min
    for k, s in enumerate(xs):
        if s.x0 > x:
            out.append((f"card-fold-{k}", "valley", [(x, FOLD_Y), (s.x0, FOLD_Y)]))
        x = s.x1
    if x < x_max:
        out.append((f"card-fold-{len(xs)}", "valley", [(x, FOLD_Y), (x_max, FOLD_Y)]))
    for s in steps:
        out.append((f"{s.name}-back", "valley", [(s.x0, s.y_top), (s.x1, s.y_top)]))
        out.append((f"{s.name}-front-l", "mountain", [(s.x0, s.y_mid), (s.base_x0, s.y_mid)]))
        out.append((f"{s.name}-front-r", "mountain", [(s.base_x1, s.y_mid), (s.x1, s.y_mid)]))
        out.append((f"{s.name}-bottom", "valley", [(s.x0, s.y_bot), (s.x1, s.y_bot)]))
    return out


# ---------------------------------------------------------------- 3D model

def basis(theta_deg):
    """Cross-section unit vectors (u forward along the base, z up)."""
    t = math.radians(theta_deg)
    return (1.0, 0.0), (math.cos(t), math.sin(t))


def section(step, theta_deg, n=12):
    """Named point lists of the strip and figure in the (u, z) section."""
    eb, ew = basis(theta_deg)
    def P(a, b):  # a e_b + b e_w
        return (a * eb[0] + b * ew[0], a * eb[1] + b * ew[1])
    W = P(0, step.rise)
    M = P(step.depth, step.rise)
    tread = [P(step.depth * k / n, step.rise) for k in range(n + 1)]
    riser = [P(step.depth, step.rise * k / n) for k in range(n + 1)]
    figure = [P(step.depth, step.rise + step.fig_h * k / n) for k in range(n + 1)]
    return {"W": W, "M": M, "tread": tread, "riser": riser, "figure": figure,
            "coeffs": [(step.depth * k / n, step.rise) for k in range(n + 1)]
            + [(step.depth, step.rise * k / n) for k in range(n + 1)]
            + [(step.depth, step.rise + step.fig_h * k / n) for k in range(n + 1)]}


def _seg_cross(p, q, r, s):
    """Proper intersection of segments pq and rs (touching ends excluded)."""
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = orient(r, s, p), orient(r, s, q)
    d3, d4 = orient(p, q, r), orient(p, q, s)
    eps = 1e-9
    return (d1 * d2 < -eps) and (d3 * d4 < -eps)


def check_motion(step, margin=MARGIN, angles=range(0, 181, 2)):
    """Problems found by moving the card from closed to flat."""
    problems = []
    for th in angles:
        sec = section(step, th)
        eb, ew = basis(th)
        for a, b in sec["coeffs"]:
            if a < -1e-9 or b < -1e-9:
                problems.append(f"{step.name}: leaves the space between the halves at {th} deg")
                break
            if th <= 90:
                # inside both halves' footprint (nothing sticks out of the card)
                if a + b * math.cos(math.radians(th)) > HALF - margin + 1e-9 or \
                        a * math.cos(math.radians(th)) + b > HALF - margin + 1e-9:
                    problems.append(f"{step.name}: sticks out of the card at {th} deg")
                    break
        if 0 < th < 180:
            wall = [(0.0, 0.0), (HALF * ew[0], HALF * ew[1])]
            base = [(0.0, 0.0), (HALF, 0.0)]
            fig = [sec["M"], sec["figure"][-1]]
            for name, seg in (("back wall", wall), ("base", base)):
                if _seg_cross(fig[0], fig[1], *seg):
                    problems.append(f"{step.name}: figure hits the {name} at {th} deg")
            for a0, a1 in zip(sec["tread"], sec["tread"][1:]):
                if _seg_cross(fig[0], fig[1], a0, a1):
                    problems.append(f"{step.name}: figure hits its tread at {th} deg")
                    break
    return sorted(set(problems))


def check(steps, margin=MARGIN):
    """All rules; returns a list of problems (empty = good)."""
    problems = []
    for s in steps:
        if s.rise < MIN_RISE:
            problems.append(f"{s.name}: rise {s.rise:.2f} in is below {MIN_RISE} in")
        if s.depth <= 0 or s.x1 <= s.x0:
            problems.append(f"{s.name}: empty step")
            continue
        if s.fig_h > s.depth - BACK_CLEAR + 1e-9:
            problems.append(f"{s.name}: figure {s.fig_h:.2f} in tall does not fit on a "
                            f"{s.depth:.2f} in tread (keep {BACK_CLEAR} in to the back fold)")
        if s.closed_reach() > HALF - margin + 1e-9:
            problems.append(f"{s.name}: reaches {s.closed_reach():.2f} in from the fold when closed "
                            f"(card half {HALF} in, margin {margin} in)")
        if s.fig_x0 < s.x0 + SIDE_CLEAR - 1e-9 or s.fig_x1 > s.x1 - SIDE_CLEAR + 1e-9:
            problems.append(f"{s.name}: figure is closer than {SIDE_CLEAR} in to a slit")
        if s.base_x0 < s.fig_x0 - 1e-9 or s.base_x1 > s.fig_x1 + 1e-9 or s.base_x1 <= s.base_x0:
            problems.append(f"{s.name}: figure base outside the figure")
        if s.base_x0 - s.x0 < MIN_ATTACH - 1e-9 or s.x1 - s.base_x1 < MIN_ATTACH - 1e-9:
            problems.append(f"{s.name}: less than {MIN_ATTACH} in of front fold beside the figure base")
        if s.x0 < EDGE - 1e-9 or s.x1 > CARD_W - EDGE + 1e-9:
            problems.append(f"{s.name}: slit closer than {EDGE} in to the paper edge")
        problems += check_motion(s, margin)
    xs = sorted(steps, key=lambda s: s.x0)
    for a, b in zip(xs, xs[1:]):
        if b.x0 - a.x1 < MIN_GAP - 1e-9:
            problems.append(f"{a.name} and {b.name}: steps overlap or are closer than {MIN_GAP} in")
    return problems
