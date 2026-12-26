"""HPGL emit and parse-back (docs/print-and-cut.md, 6.5-6.7).

No IN;, SP, VS or FS: speed and force come from the panel.  Units are
round()ed, not truncated.  One command per point.
"""

import re


class BoundsError(ValueError):
    pass


def to_units(aff, pt):
    x, y = aff.apply(*pt)
    return (int(round(x)), int(round(y)))


def check_bounds(polys_units, bounds, labels=None):
    """bounds = (min_x, min_y, max_x, max_y) in units."""
    x0, y0, x1, y1 = bounds
    for k, poly in enumerate(polys_units):
        for x, y in poly:
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                name = labels[k] if labels else f"path {k + 1}"
                raise BoundsError(
                    f"{name} goes to ({x}, {y}) units, outside the allowed area "
                    f"X {x0}..{x1}, Y {y0}..{y1}: is the sheet registered right? "
                    "(allow_negative / max_x_mm / max_y_mm in the config)")


def emit_lines(polys_units, park=(0, 0)):
    """List of HPGL commands (each ending in ';'): PU to each path start,
    PD per point, then PU; and the park move."""
    lines = []
    for poly in polys_units:
        if len(poly) < 2:
            continue
        lines.append(f"PU{poly[0][0]},{poly[0][1]};")
        prev = poly[0]
        for p in poly[1:]:
            if p == prev:
                continue
            lines.append(f"PD{p[0]},{p[1]};")
            prev = p
    lines.append("PU;")
    if park is not None:
        lines.append(f"PU{park[0]},{park[1]};")
    return lines


CMD_RE = re.compile(r"([A-Z]{2})([^;A-Z]*);?")


def parse(text, start=(0, 0)):
    """HPGL -> list of (pen_down, [(x, y), ...]) strokes, absolute PU/PD/PA.

    Pen-up travel comes back as strokes with pen_down False, so a preview can
    draw it.  IN resets to (0, 0) (we never emit it; it is parsed for logs).
    """
    strokes = []
    pos = start
    pen = False
    for cmd, args in CMD_RE.findall(text):
        nums = [int(round(float(v))) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", args)]
        pts = list(zip(nums[0::2], nums[1::2]))
        if cmd in ("PU", "PD"):
            pen = cmd == "PD"
        elif cmd == "IN":
            pos, pen = (0, 0), False
            continue
        elif cmd != "PA":
            continue
        for p in pts:
            if strokes and strokes[-1][0] == pen and strokes[-1][1][-1] == pos:
                strokes[-1][1].append(p)
            else:
                strokes.append((pen, [pos, p]))
            pos = p
    return strokes, pos
