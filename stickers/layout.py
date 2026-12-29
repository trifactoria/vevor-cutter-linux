"""The letter page with two half-letter labels, and the hard checks on it.

All geometry here is in inches unless a name says px (300 dpi).
"""
import math

import numpy as np

DPI = 300
MM = DPI / 25.4
PAGE_W_IN, PAGE_H_IN = 8.5, 11.0
W, H = int(PAGE_W_IN * DPI), int(PAGE_H_IN * DPI)
SEAM_IN = 5.5                # the labels meet here
SEAM_CLEAR_IN = 0.3          # no cut path closer than this to the seam
MARGIN_IN = 0.35             # no cut path closer than this to the page edge
MARK_CLEAR_IN = 0.4          # no cut path closer than this to a crosshair centre
MARK_ARM_IN = 0.15
MARK_LINE_PX = 4
# 1 top-left, 2 top-right, 3 bottom-left, 4 bottom-right (about 1 in from the
# bottom: the rollers lose the paper near the edge)
MARKS_IN = [(0.60, 0.45), (7.87, 0.45), (0.60, 9.98), (7.87, 9.98)]


def check_paths(paths_in, marks=MARKS_IN, seam=True):
    """Hard checks on closed paths (lists of (x, y) in inches).

    Returns a list of problems; empty means the page is fine.
    """
    problems = []
    for n, p in enumerate(paths_in):
        a = np.asarray(p, float)
        if len(a) < 3:
            problems.append(f"path {n}: fewer than 3 points")
            continue
        x0, y0 = a.min(axis=0)
        x1, y1 = a.max(axis=0)
        if x0 < MARGIN_IN - 1e-9 or y0 < MARGIN_IN - 1e-9 or \
           x1 > PAGE_W_IN - MARGIN_IN + 1e-9 or y1 > PAGE_H_IN - MARGIN_IN + 1e-9:
            problems.append(f"path {n}: outside the {MARGIN_IN} in margins "
                            f"(x {x0:.3f}..{x1:.3f}, y {y0:.3f}..{y1:.3f})")
        # A path is connected, so it meets the band iff its y range does.
        if seam and y0 < SEAM_IN + SEAM_CLEAR_IN - 1e-9 and y1 > SEAM_IN - SEAM_CLEAR_IN + 1e-9:
            problems.append(f"path {n}: crosses the seam band "
                            f"(y {y0:.3f}..{y1:.3f}, band {SEAM_IN - SEAM_CLEAR_IN:.2f}..{SEAM_IN + SEAM_CLEAR_IN:.2f})")
        for k, (mx, my) in enumerate(marks, 1):
            d = _dist_to_polyline(a, mx, my)
            if d < MARK_CLEAR_IN - 1e-9:
                problems.append(f"path {n}: {d:.3f} in from crosshair {k} (keep-out {MARK_CLEAR_IN} in)")
    return problems


def _dist_to_polyline(a, px, py):
    """Smallest distance from (px, py) to the closed polyline a."""
    b = np.roll(a, -1, axis=0)
    d = b - a
    L2 = (d ** 2).sum(axis=1)
    L2[L2 == 0] = 1e-18
    t = np.clip(((px - a[:, 0]) * d[:, 0] + (py - a[:, 1]) * d[:, 1]) / L2, 0, 1)
    qx = a[:, 0] + t * d[:, 0]
    qy = a[:, 1] + t * d[:, 1]
    return float(np.sqrt((qx - px) ** 2 + (qy - py) ** 2).min())
