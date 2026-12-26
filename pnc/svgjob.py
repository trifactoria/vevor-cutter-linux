"""Read a cut SVG into polylines in page mm, find the registration marks,
and check the seam (docs/print-and-cut.md, sections 5 and 6.2).

Stdlib only.  The SVG is the user's own file.
"""

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

SVG_NS = "http://www.w3.org/2000/svg"
MM_PER = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": 25.4 / 96, "": 25.4 / 96}
CHORD_TOL_MM = 0.02
LETTER_MM = (215.9, 279.4)
SKIP_CONTAINERS = {"defs", "clipPath", "mask", "symbol", "marker", "metadata", "title", "desc", "style"}
SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


class JobError(ValueError):
    pass


@dataclass
class CutPath:
    points: list            # [(x_mm, y_mm), ...] page mm
    closed: bool
    index: int = 0          # order in the SVG (0-based)
    source: str = ""        # element tag / id

    def bbox(self):
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass
class Job:
    width_mm: float
    height_mm: float
    paths: list
    marks: list                     # [(x, y)] page mm, by corner: 1 TL, 2 TR, 3 BL (, 4 BR)
    marks_source: str
    found: dict = field(default_factory=dict)    # source -> list of centres (diagnostics)
    seam_warnings: list = field(default_factory=list)
    seam_y_mm: float = None
    folds: list = field(default_factory=list)   # fold/score lines found and not cut (CutPath)

    @property
    def is_letter(self):
        return abs(self.width_mm - LETTER_MM[0]) <= 0.5 and abs(self.height_mm - LETTER_MM[1]) <= 0.5


# ---------------------------------------------------------------- units

def parse_length(s, what="length"):
    if s is None:
        return None
    m = re.fullmatch(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([a-z%]*)\s*", s)
    if not m:
        raise JobError(f"cannot read {what} {s!r}")
    unit = m.group(2)
    if unit not in MM_PER:
        raise JobError(f"{what} {s!r}: unit {unit!r} not supported (use in, mm, cm, pt, pc or px)")
    return float(m.group(1)) * MM_PER[unit]


# ---------------------------------------------------------------- transforms
# A transform is a 6-tuple (a, b, c, d, e, f): x' = a x + c y + e, y' = b x + d y + f
# (SVG matrix order).

IDT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def mat_apply(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def parse_transform(s):
    m = IDT
    if not s:
        return m
    for name, args in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", s):
        v = [float(x) for x in NUM_RE.findall(args)]
        if name == "matrix" and len(v) == 6:
            t = tuple(v)
        elif name == "translate":
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0.0)
        elif name == "scale":
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate":
            r = math.radians(v[0])
            t = (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0)
            if len(v) == 3:
                cx, cy = v[1], v[2]
                t = mat_mul(mat_mul((1, 0, 0, 1, cx, cy), t), (1, 0, 0, 1, -cx, -cy))
        elif name == "skewX":
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY":
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            raise JobError(f"transform {name}({args}) not understood")
        m = mat_mul(m, t)
    return m


def mat_scale(m):
    """Largest stretch of a transform (for the flattening tolerance)."""
    return max(math.hypot(m[0], m[1]), math.hypot(m[2], m[3]), 1e-12)


# ---------------------------------------------------------------- path data

CMD_CHARS = "MmLlHhVvCcSsQqTtAaZz"


def _tokens(d):
    """Command letters and number texts (kept as text so arc flags can be split)."""
    for m in re.finditer(r"([MmLlHhVvCcSsQqTtAaZz])|([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)", d):
        yield m.group(1) or m.group(2)


def _bezier_steps(pts, tol):
    # Upper bound on deviation for a polyline of n steps through a Bezier.
    ln = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
    return max(1, min(1000, int(math.ceil(math.sqrt(ln / (8 * tol)) if ln > 0 else 1)) * 2))


def _cubic(p0, p1, p2, p3, tol):
    n = _bezier_steps([p0, p1, p2, p3], tol)
    out = []
    for i in range(1, n + 1):
        t = i / n
        mt = 1 - t
        out.append((mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
                    mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def _quad(p0, p1, p2, tol):
    n = _bezier_steps([p0, p1, p2], tol)
    out = []
    for i in range(1, n + 1):
        t = i / n
        mt = 1 - t
        out.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                    mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
    return out


def _arc(p0, rx, ry, phi_deg, large, sweep, p1, tol):
    """SVG endpoint arc -> points (F.6.5 endpoint-to-centre conversion)."""
    if p0 == p1:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return [p1]
    phi = math.radians(phi_deg % 360)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1p = cp * dx + sp * dy
    y1p = -sp * dx + cp * dy
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp = coef * rx * y1p / ry
    cyp = -coef * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (p0[0] + p1[0]) / 2
    cy = sp * cxp + cp * cyp + (p0[1] + p1[1]) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    th1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dth > 0:
        dth -= 2 * math.pi
    elif sweep and dth < 0:
        dth += 2 * math.pi
    r = max(rx, ry)
    step = 2 * math.acos(max(-1.0, 1 - tol / r)) if r > tol else math.pi / 2
    n = max(2, int(math.ceil(abs(dth) / max(step, 1e-3))))
    out = []
    for i in range(1, n + 1):
        t = th1 + dth * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cp * x - sp * y + cx, sp * x + cp * y + cy))
    out[-1] = p1
    return out


def parse_path_d(d, tol):
    """Path data -> list of (points, closed) subpaths in user units.

    Also returns the raw segment list for crosshair detection: each subpath
    carries a flag saying whether it had only straight segments.
    """
    toks = list(_tokens(d))
    i = 0
    subs = []
    cur = None
    pos = (0.0, 0.0)
    start = (0.0, 0.0)
    cmd = None
    last_ctrl = None
    last_cmd = None
    straight = True

    def nums(k):
        nonlocal i
        vals = toks[i:i + k]
        if len(vals) < k or any(v in CMD_CHARS for v in vals):
            raise JobError(f"bad path data near token {i}: {d[:60]!r}")
        i += k
        return [float(v) for v in vals]

    def flush(closed=False):
        nonlocal cur
        if cur and len(cur) >= 2:
            subs.append((cur, closed, straight))
        cur = None

    while i < len(toks):
        t = toks[i]
        if t in CMD_CHARS:
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur:
                    if cur[-1] != start:
                        cur.append(start)
                    flush(closed=True)
                pos = start
                last_ctrl, last_cmd = None, "Z"
                continue
        elif cmd is None:
            raise JobError("path data must start with M")
        rel = cmd.islower()
        C = cmd.upper()
        ox, oy = pos if rel else (0.0, 0.0)
        if C == "M":
            x, y = nums(2)
            flush()
            straight = True
            pos = (ox + x, oy + y)
            start = pos
            cur = [pos]
            cmd = "l" if rel else "L"   # implicit lineto after moveto
            last_ctrl, last_cmd = None, "M"
            continue
        if cur is None:
            cur = [pos]
            start = pos
            straight = True
        if C == "L":
            x, y = nums(2)
            pos = (ox + x, oy + y)
            cur.append(pos)
            last_ctrl = None
        elif C == "H":
            (x,) = nums(1)
            pos = ((pos[0] + x) if rel else x, pos[1])
            cur.append(pos)
            last_ctrl = None
        elif C == "V":
            (y,) = nums(1)
            pos = (pos[0], (pos[1] + y) if rel else y)
            cur.append(pos)
            last_ctrl = None
        elif C in "CS":
            if C == "C":
                x1, y1, x2, y2, x, y = nums(6)
                c1 = (ox + x1, oy + y1)
            else:
                x2, y2, x, y = nums(4)
                c1 = (2 * pos[0] - last_ctrl[0], 2 * pos[1] - last_ctrl[1]) if last_cmd in "CS" and last_ctrl else pos
            c2 = (ox + x2, oy + y2)
            end = (ox + x, oy + y)
            cur.extend(_cubic(pos, c1, c2, end, tol))
            pos, last_ctrl = end, c2
            straight = False
        elif C in "QT":
            if C == "Q":
                x1, y1, x, y = nums(4)
                c1 = (ox + x1, oy + y1)
            else:
                x, y = nums(2)
                c1 = (2 * pos[0] - last_ctrl[0], 2 * pos[1] - last_ctrl[1]) if last_cmd in "QT" and last_ctrl else pos
            end = (ox + x, oy + y)
            cur.extend(_quad(pos, c1, end, tol))
            pos, last_ctrl = end, c1
            straight = False
        elif C == "A":
            rx, ry, phi = nums(3)
            # Flags can be glued to the next number ("011" = 0, 1, 1).
            flags = []
            while len(flags) < 2:
                if i >= len(toks) or toks[i] in CMD_CHARS or toks[i][0] not in "01":
                    raise JobError(f"bad arc flags in {d[:60]!r}")
                v = toks[i]
                flags.append(int(v[0]))
                if len(v) > 1 and v[1] != ".":
                    toks[i] = v[1:]
                elif len(v) == 1:
                    i += 1
                else:
                    raise JobError(f"bad arc flags in {d[:60]!r}")
            x, y = nums(2)
            end = (ox + x, oy + y)
            cur.extend(_arc(pos, rx, ry, phi, flags[0], flags[1], end, tol))
            pos = end
            last_ctrl = None
            straight = False
        else:
            raise JobError(f"path command {cmd!r} not supported")
        last_cmd = C
    flush()
    return subs


# ---------------------------------------------------------------- shapes

def _f(el, name, default=0.0):
    v = el.get(name)
    if v is None or v == "":
        return default
    m = NUM_RE.match(v.strip())
    if not m:
        raise JobError(f"<{_tag(el)}> {name}={v!r} not a number")
    return float(m.group(0))


def _tag(el):
    return el.tag.split("}")[-1] if isinstance(el.tag, str) else ""


def _ellipse(cx, cy, rx, ry, tol):
    r = max(rx, ry)
    step = 2 * math.acos(max(-1.0, 1 - tol / r)) if r > tol else math.pi / 2
    n = max(8, int(math.ceil(2 * math.pi / step)))
    pts = [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return pts + [pts[0]]


def shape_subpaths(el, tol):
    """Element -> list of (points, closed, straight) in user units."""
    tag = _tag(el)
    if tag == "path":
        return parse_path_d(el.get("d", ""), tol)
    if tag == "rect":
        x, y, w, h = _f(el, "x"), _f(el, "y"), _f(el, "width"), _f(el, "height")
        if w <= 0 or h <= 0:
            return []
        rx = el.get("rx"); ry = el.get("ry")
        rx = _f(el, "rx") if rx else None
        ry = _f(el, "ry") if ry else None
        if rx is None and ry is None:
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
            return [(pts, True, True)]
        rx = rx if rx is not None else ry
        ry = ry if ry is not None else rx
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        d = (f"M{x + rx},{y} H{x + w - rx} A{rx},{ry} 0 0 1 {x + w},{y + ry} V{y + h - ry} "
             f"A{rx},{ry} 0 0 1 {x + w - rx},{y + h} H{x + rx} A{rx},{ry} 0 0 1 {x},{y + h - ry} "
             f"V{y + ry} A{rx},{ry} 0 0 1 {x + rx},{y} Z")
        return parse_path_d(d, tol)
    if tag == "circle":
        r = _f(el, "r")
        return [(_ellipse(_f(el, "cx"), _f(el, "cy"), r, r, tol), True, False)] if r > 0 else []
    if tag == "ellipse":
        rx, ry = _f(el, "rx"), _f(el, "ry")
        return [(_ellipse(_f(el, "cx"), _f(el, "cy"), rx, ry, tol), True, False)] if rx > 0 and ry > 0 else []
    if tag == "line":
        return [([(_f(el, "x1"), _f(el, "y1")), (_f(el, "x2"), _f(el, "y2"))], False, True)]
    if tag in ("polyline", "polygon"):
        v = [float(n) for n in NUM_RE.findall(el.get("points", ""))]
        pts = list(zip(v[0::2], v[1::2]))
        if len(pts) < 2:
            return []
        if tag == "polygon":
            pts.append(pts[0])
        return [(pts, tag == "polygon", True)]
    return []


# ---------------------------------------------------------------- marks

def crosshair_centre(subs_mm):
    """Two straight segments, one horizontal and one vertical (0.5 deg),
    each 2-15 mm long, crossing near both midpoints (0.05 mm).
    subs_mm: list of (points, closed, straight) already in page mm."""
    segs = []
    for pts, closed, straight in subs_mm:
        if not straight or closed:
            return None
        # Merge collinear points: a segment drawn as several L's still counts.
        if len(pts) < 2:
            return None
        p, q = pts[0], pts[-1]
        for k in range(1, len(pts) - 1):
            # every intermediate point must be on the line p-q
            if _dist_point_seg(pts[k], p, q) > 0.01:
                return None
        segs.append((p, q))
    if len(segs) != 2:
        return None
    hor = ver = None
    for p, q in segs:
        dx, dy = q[0] - p[0], q[1] - p[1]
        ln = math.hypot(dx, dy)
        if not (2.0 <= ln <= 15.0):
            return None
        ang = abs(math.degrees(math.atan2(dy, dx))) % 180
        if min(ang, 180 - ang) <= 0.5:
            hor = (p, q)
        elif abs(ang - 90) <= 0.5:
            ver = (p, q)
    if not hor or not ver:
        return None
    hm = ((hor[0][0] + hor[1][0]) / 2, (hor[0][1] + hor[1][1]) / 2)
    vm = ((ver[0][0] + ver[1][0]) / 2, (ver[0][1] + ver[1][1]) / 2)
    # Intersection of the two lines (nearly axis aligned): x from the vertical, y from the horizontal.
    ix = _x_at_y(ver, hm[1])
    iy = _y_at_x(hor, vm[0])
    if math.dist((ix, iy), hm) > 0.05 or math.dist((ix, iy), vm) > 0.05:
        return None
    return (ix, iy)


def _x_at_y(seg, y):
    (x0, y0), (x1, y1) = seg
    if y1 == y0:
        return (x0 + x1) / 2
    return x0 + (x1 - x0) * (y - y0) / (y1 - y0)


def _y_at_x(seg, x):
    (x0, y0), (x1, y1) = seg
    if x1 == x0:
        return (y0 + y1) / 2
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def _dist_point_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


COMMENT_RE = re.compile(r"registration crosshair centres\s*\((in|mm)\)\s*:(.*)", re.S)
PAIR_RE = re.compile(r"\(\s*([-+]?[\d.]+)\s*,\s*([-+]?[\d.]+)\s*\)")


MARK_COUNTS = (3, 4)
CORNER_NAMES = {1: "top-left", 2: "top-right", 3: "bottom-left", 4: "bottom-right"}


def order_marks(pts):
    """Number marks by corner: 1 = top-left, 2 = top-right, 3 = bottom-left,
    4 = bottom-right.  Old 3-mark sheets have corners 1, 2 and 3.

    4 marks: 1 = smallest x+y, 4 = largest x+y, 2 = the rest's larger x-y.
    3 marks: 1 = smallest x+y, 2 = larger x of the rest, 3 = last."""
    pts = list(pts)
    m1 = min(pts, key=lambda p: p[0] + p[1])
    rest = [p for p in pts if p is not m1]
    if len(pts) == 4:
        m4 = max(rest, key=lambda p: p[0] + p[1])
        rest = [p for p in rest if p is not m4]
        m2 = max(rest, key=lambda p: p[0] - p[1])
        m3 = [p for p in rest if p is not m2][0]
        return [m1, m2, m3, m4]
    m2 = max(rest, key=lambda p: p[0])
    m3 = [p for p in rest if p is not m2][0]
    return [m1, m2, m3]


def parse_marks_arg(s):
    pairs = [p for p in s.split(";") if p.strip()]
    if len(pairs) not in MARK_COUNTS:
        raise JobError("--marks needs three or four 'x,y' pairs in page mm (corner order 1-4), separated by ';'")
    return [tuple(float(v) for v in p.split(",")) for p in pairs]


# ---------------------------------------------------------------- load

GREEN = {"green", "lime", "#008000", "#00ff00", "#0f0", "rgb(0,128,0)", "rgb(0,255,0)"}


def _stroke(el, inherited):
    """The element's stroke colour (attribute or style), else the inherited one."""
    s = el.get("stroke")
    style = el.get("style") or ""
    m = re.search(r"(?:^|;)\s*stroke\s*:\s*([^;]+)", style)
    if m:
        s = m.group(1)
    if s is None:
        return inherited
    return re.sub(r"\s+", "", s).lower()


def load_svg(path_or_text, marks_override=None, seam_y_in=None, seam_explicit=False,
             seam_clearance_in=0.3, tol_mm=CHORD_TOL_MM, labels=None, require_marks=True):
    """Parse the SVG.  Returns a Job, or raises JobError.

    Fold and score lines are never cut: paths whose stroke is green (green,
    lime, #008000, #00ff00, rgb(0,128,0)) or that carry data-fold (on the
    path or a parent group) go to Job.folds instead of Job.paths.
    labels: the job.json "labels" value; "none" (a plain sheet, no label
    seam) turns the seam check off unless seam_explicit.
    require_marks=False (vinyl): no marks needed, nothing is skipped as a
    mark, and an <svg> without a physical width/height is read at 96 px per
    inch (its size is the viewBox's, or the paths' extent)."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    try:
        if isinstance(path_or_text, str) and path_or_text.lstrip().startswith("<"):
            root = ET.fromstring(path_or_text, parser=parser)
        else:
            with open(path_or_text, "rb") as fh:
                root = ET.fromstring(fh.read(), parser=parser)
    except ET.ParseError as e:
        raise JobError(f"SVG is not valid XML: {e}")
    if _tag(root) != "svg":
        raise JobError("root element is not <svg>")

    w_attr, h_attr = root.get("width"), root.get("height")
    vb = root.get("viewBox")
    no_size = not w_attr or not h_attr or w_attr.strip().endswith("%") or h_attr.strip().endswith("%")
    if no_size and require_marks:
        raise JobError("the <svg> needs width and height with physical units (e.g. 8.5in, 215.9mm)")
    vbv = [float(x) for x in NUM_RE.findall(vb)] if vb else None
    if no_size:
        # No physical size (vinyl): user units are px at 96 per inch, as in
        # Inkscape and browsers.  The size is the viewBox's, if any.
        if vbv and len(vbv) == 4 and vbv[2] > 0 and vbv[3] > 0:
            width_mm, height_mm = vbv[2] * MM_PER["px"], vbv[3] * MM_PER["px"]
        else:
            width_mm = height_mm = None
            vb = None
    else:
        width_mm = parse_length(w_attr, "width")
        height_mm = parse_length(h_attr, "height")
    if vb:
        v = [float(x) for x in NUM_RE.findall(vb)]
        if len(v) != 4 or v[2] <= 0 or v[3] <= 0:
            raise JobError(f"bad viewBox {vb!r}")
        par = (root.get("preserveAspectRatio") or "xMidYMid meet").split()
        sx, sy = width_mm / v[2], height_mm / v[3]
        if par[0] != "none" and abs(sx - sy) > 1e-9 * max(sx, sy):
            s = min(sx, sy) if (len(par) < 2 or par[1] == "meet") else max(sx, sy)
            ex, ey = width_mm - v[2] * s, height_mm - v[3] * s
            al = par[0]
            fx = 0 if "xMin" in al else (1 if "xMax" in al else 0.5)
            fy = 0 if "YMin" in al else (1 if "YMax" in al else 0.5)
            base = (s, 0, 0, s, -v[0] * s + ex * fx, -v[1] * s + ey * fy)
        else:
            base = (sx, 0, 0, sy, -v[0] * sx, -v[1] * sy)
    else:
        k = MM_PER["px"]
        base = (k, 0, 0, k, 0, 0)

    elements = []       # (el, subs_mm, index)
    comments = []
    data_marks = {}
    errors = []
    folds = []

    def walk(el, m, stroke=None, fold=False):
        if el.tag is ET.Comment:
            comments.append(el.text or "")
            return
        tag = _tag(el)
        if tag in SKIP_CONTAINERS:
            return
        if tag in ("use", "text", "image"):
            errors.append(f"<{tag}> is not supported: convert it to paths (Inkscape: Path > Object to Path)")
            return
        m = mat_mul(m, parse_transform(el.get("transform")))
        stroke = _stroke(el, stroke)
        fold = fold or el.get("data-fold") is not None
        if tag in SHAPES:
            tol_user = tol_mm / mat_scale(m)
            subs = shape_subpaths(el, tol_user)
            subs_mm = [([mat_apply(m, *p) for p in pts], closed, straight) for pts, closed, straight in subs]
            dm = el.get("data-pnc-mark")
            if dm in ("1", "2", "3", "4"):
                allp = [p for s in subs_mm for p in s[0]]
                if allp:
                    xs = [p[0] for p in allp]; ys = [p[1] for p in allp]
                    data_marks[int(dm)] = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
                return
            if fold or stroke in GREEN:
                for pts, closed, _ in subs_mm:
                    if len(pts) >= 2:
                        folds.append(CutPath(pts, closed, len(folds), el.get("id") or tag))
                return
            if subs_mm:
                elements.append((el, tag, subs_mm))
            return
        for ch in el:
            walk(ch, m, stroke, fold)

    for ch in root:
        walk(ch, base)
    if errors:
        raise JobError("; ".join(sorted(set(errors))))

    # Crosshairs and legacy squares.
    cross = {}
    squares = {}
    for k, (el, tag, subs) in enumerate(elements):
        if tag == "path" or tag == "line" or tag == "polyline":
            c = crosshair_centre(subs) if tag == "path" else None
            if c is not None:
                cross[k] = c
        if tag == "rect":
            pts = subs[0][0]
            x0, y0, x1, y1 = _bbox(pts)
            w, h = x1 - x0, y1 - y0
            if abs(w - h) < 0.01 and w <= 10.0:
                squares[k] = ((x0 + x1) / 2, (y0 + y1) / 2)

    comment_marks = None
    for text in comments:
        cm = COMMENT_RE.search(text)
        if cm:
            k = MM_PER[cm.group(1)]
            comment_marks = [(float(a) * k, float(b) * k) for a, b in PAIR_RE.findall(cm.group(2))]
            break

    found = {
        "override": list(marks_override) if marks_override else None,
        "data-pnc-mark": [data_marks[i] for i in sorted(data_marks)],
        "crosshair paths": list(cross.values()),
        "comment": comment_marks or [],
        "legacy squares": list(squares.values()),
    }
    skip = set()
    if not require_marks:
        marks, source = [], "none (vinyl)"
    elif marks_override:
        marks = list(marks_override)
        source = "override (--marks)"
    elif sorted(data_marks) in ([1, 2, 3], [1, 2, 3, 4]):
        marks = [data_marks[i] for i in sorted(data_marks)]
        source = "data-pnc-mark"
    elif len(cross) in MARK_COUNTS or (comment_marks and len(comment_marks) in MARK_COUNTS):
        if len(cross) in MARK_COUNTS and comment_marks:
            a = order_marks(list(cross.values()))
            b = order_marks(comment_marks) if len(comment_marks) in MARK_COUNTS else comment_marks
            if len(a) != len(b) or any(math.dist(p, q) > 0.1 for p, q in zip(a, b)):
                raise JobError(
                    "the crosshair paths and the centres comment disagree: crosshairs at "
                    + _fmt_pts(a) + ", comment says " + _fmt_pts(b))
            marks, source = a, "crosshair paths (agree with comment)"
        elif len(cross) in MARK_COUNTS:
            marks, source = order_marks(list(cross.values())), "crosshair paths"
        else:
            marks, source = order_marks(comment_marks), "comment"
        skip = set(cross)
    elif len(squares) == 3:
        marks, source = order_marks(list(squares.values())), "legacy squares"
        skip = set(squares)
    else:
        detail = ", ".join(f"{k}: {len(v) if v else 0}" for k, v in found.items() if k != "override")
        raise JobError(f"need 3 or 4 registration marks; found {detail}")
    if require_marks:
        skip |= set(cross)  # crosshair paths are never cut, whatever the mark source

    paths = []
    for k, (el, tag, subs) in enumerate(elements):
        if k in skip:
            continue
        for pts, closed, _ in subs:
            pts = _dedupe(pts)
            if len(pts) < 2:
                continue
            if not closed and math.dist(pts[0], pts[-1]) <= 0.01 and len(pts) > 2:
                closed = True
                pts[-1] = pts[0]
            paths.append(CutPath(pts, closed, len(paths), el.get("id") or tag))
    if not paths:
        raise JobError("no cut paths in the SVG")
    if width_mm is None:
        x0, y0, x1, y1 = _bbox([p for c in paths for p in c.points])
        width_mm, height_mm = max(x1, 0.0), max(y1, 0.0)

    job = Job(width_mm, height_mm, paths, [tuple(m) for m in marks], source, found, folds=folds)
    if seam_explicit or (job.is_letter and labels != "none"):
        sy = seam_y_in if seam_y_in is not None else 5.5
        job.seam_y_mm = sy * 25.4
        job.seam_warnings = seam_check(paths, job.seam_y_mm, seam_clearance_in * 25.4)
    return job


def _dedupe(pts):
    out = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, out[-1]) > 1e-6:
            out.append(p)
    return out


def _bbox(pts):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _fmt_pts(pts):
    return "; ".join(f"({x:.2f}, {y:.2f}) mm" for x, y in pts)


def seam_check(paths, seam_mm, clearance_mm):
    out = []
    for p in paths:
        x0, y0, x1, y1 = p.bbox()
        box = f"({x0 / 25.4:.2f}, {y0 / 25.4:.2f})-({x1 / 25.4:.2f}, {y1 / 25.4:.2f}) in"
        if y0 < seam_mm < y1:
            out.append({"path": p.index, "kind": "crosses-seam",
                        "message": f"path {p.index + 1} crosses the seam at y = {seam_mm / 25.4:.2f} in; bbox {box}"})
        else:
            gap = min(abs(y0 - seam_mm), abs(y1 - seam_mm))
            if gap < clearance_mm:
                out.append({"path": p.index, "kind": "near-seam",
                            "message": f"path {p.index + 1} is {gap / 25.4:.2f} in from the seam (keep {clearance_mm / 25.4:.2f} in clear); bbox {box}"})
    return out
