"""Page mm -> cutter units affine transform (docs/print-and-cut.md, section 4).

C = M.P + t with M = [[a, b], [c, d]].  Any orientation is allowed, including
a reflection: on the SK720T the page axes are swapped against the machine
axes (machine X = page y, machine Y = page x), which has det(M) < 0.
"""

import math
from dataclasses import dataclass


class CollinearMarksError(ValueError):
    pass


@dataclass(frozen=True)
class Affine:
    a: float
    b: float
    c: float
    d: float
    tx: float
    ty: float

    def apply(self, x, y):
        return (self.a * x + self.b * y + self.tx, self.c * x + self.d * y + self.ty)

    @property
    def det(self):
        return self.a * self.d - self.b * self.c

    def inverse(self):
        det = self.det
        if abs(det) < 1e-12:
            raise ValueError("transform is not invertible")
        ia, ib = self.d / det, -self.b / det
        ic, id_ = -self.c / det, self.a / det
        return Affine(ia, ib, ic, id_, -(ia * self.tx + ib * self.ty), -(ic * self.tx + id_ * self.ty))

    def compose(self, other):
        """self after other: x -> self(other(x))."""
        return Affine(
            self.a * other.a + self.b * other.c,
            self.a * other.b + self.b * other.d,
            self.c * other.a + self.d * other.c,
            self.c * other.b + self.d * other.d,
            self.a * other.tx + self.b * other.ty + self.tx,
            self.c * other.tx + self.d * other.ty + self.ty,
        )

    def to_dict(self):
        return {"a": self.a, "b": self.b, "c": self.c, "d": self.d, "tx": self.tx, "ty": self.ty}

    @classmethod
    def from_dict(cls, d):
        return cls(d["a"], d["b"], d["c"], d["d"], d["tx"], d["ty"])


IDENTITY = Affine(1, 0, 0, 1, 0, 0)


def _solve3(rows, rhs):
    """Gaussian elimination with partial pivoting on a 3x3 system."""
    m = [list(r) + [v] for r, v in zip(rows, rhs)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-9:
            raise CollinearMarksError("marks are collinear (or repeated): pick three corners")
        m[col], m[piv] = m[piv], m[col]
        for r in range(3):
            if r != col:
                f = m[r][col] / m[col][col]
                for k in range(col, 4):
                    m[r][k] -= f * m[col][k]
    return [m[i][3] / m[i][i] for i in range(3)]


def solve(page_pts, cutter_pts):
    """Exact affine from three (page, cutter) point pairs."""
    if len(page_pts) != 3 or len(cutter_pts) != 3:
        raise ValueError("need exactly three marks")
    (x1, y1), (x2, y2), (x3, y3) = page_pts
    # Area check in page space, scale-free: reject near-collinear marks.
    area2 = (x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1)
    span = max(math.dist(page_pts[0], page_pts[1]), math.dist(page_pts[0], page_pts[2]),
               math.dist(page_pts[1], page_pts[2]), 1e-9)
    if abs(area2) < 1e-3 * span * span:
        raise CollinearMarksError("marks are collinear (or repeated): pick three corners")
    rows = [(x, y, 1.0) for x, y in page_pts]
    a, b, tx = _solve3(rows, [p[0] for p in cutter_pts])
    c, d, ty = _solve3(rows, [p[1] for p in cutter_pts])
    return Affine(a, b, c, d, tx, ty)


def from_params(rot_deg=0.0, dx_mm=0.0, dy_mm=0.0, sx=1.0, sy=1.0, units_per_mm=40.0,
                page_right=(1, 0), page_down=(0, 1), mx=1.0, mskew=0.0, my=1.0):
    """A 'true' page->cutter transform for simulation.

    Page x maps to machine vector page_right and page y to page_down (the
    nominal orientation), each scaled by sx/sy, then rotated by rot_deg in
    machine space and offset by (dx, dy) mm (machine axes).  mx/mskew add a
    machine distortion on top: machine X scaled by mx and sheared by mskew
    against Y (what the saved machine calibration corrects), and my scales
    machine Y (with mx, the machine's absolute size error: what the true-size
    calibration corrects).
    """
    k = units_per_mm
    base = Affine(page_right[0] * sx * k, page_down[0] * sy * k,
                  page_right[1] * sx * k, page_down[1] * sy * k, 0, 0)
    r = math.radians(rot_deg)
    rot = Affine(math.cos(r), -math.sin(r), math.sin(r), math.cos(r), dx_mm * k, dy_mm * k)
    out = rot.compose(base)
    if mx != 1.0 or mskew != 0.0 or my != 1.0:
        out = Affine(mx, mskew, 0, my, 0, 0).compose(out)
    return out


def _angle(v):
    return math.degrees(math.atan2(v[1], v[0]))


def _wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


DEFAULT_LIMITS = {
    "scale_warn": 0.01,
    "scale_refuse": 0.03,
    "skew_warn_deg": 0.5,
    "skew_refuse_deg": 3.0,
    "rot_warn_deg": 3.0,
    "rot_refuse_deg": 15.0,
}


def metrics(aff, units_per_mm=40.0, page_right=None, page_down=None,
            orientation_confirmed=False, limits=None):
    """Sanity metrics, with warnings and refusals (section 4 table).

    page_right/page_down: the machine unit vectors page +x/+y are expected to
    map to. Rotation and mirror are checked against them. They refuse a cut
    only when orientation_confirmed (the user checked the arrow directions on
    the machine this session); otherwise they only warn.
    """
    lim = dict(DEFAULT_LIMITS)
    lim.update(limits or {})
    colx = (aff.a, aff.c)
    coly = (aff.b, aff.d)
    sx = math.hypot(*colx) / units_per_mm
    sy = math.hypot(*coly) / units_per_mm
    between = abs(_wrap(_angle(coly) - _angle(colx)))
    skew = abs(between - 90.0)
    out = {
        "scale_x": sx,
        "scale_y": sy,
        "skew_deg": skew,
        "det_sign": 1 if aff.det > 0 else -1,
        "mirrored": aff.det < 0,
        "rotation_deg": None,
        "expected_det_sign": None,
        "warnings": [],
        "refusals": [],
    }
    w, r = out["warnings"], out["refusals"]
    for name, s in (("X", sx), ("Y", sy)):
        dev = abs(s - 1.0)
        if dev > lim["scale_refuse"]:
            r.append(f"page {name} scale {s:.4f} is outside {1 - lim['scale_refuse']:.2f}-{1 + lim['scale_refuse']:.2f}: marks set on the wrong crosshairs?")
        elif dev > lim["scale_warn"]:
            w.append(f"page {name} scale {s:.4f} is outside {1 - lim['scale_warn']:.2f}-{1 + lim['scale_warn']:.2f}")
    if skew > lim["skew_refuse_deg"]:
        r.append(f"skew {skew:.2f} deg: the marks were probably set in the wrong order")
    elif skew > lim["skew_warn_deg"]:
        w.append(f"skew {skew:.2f} deg")
    if page_right is not None and page_down is not None:
        rot = _wrap(_angle(colx) - _angle(page_right))
        out["rotation_deg"] = rot
        exp_det = page_right[0] * page_down[1] - page_right[1] * page_down[0]
        exp_sign = 1 if exp_det > 0 else -1
        out["expected_det_sign"] = exp_sign
        target = r if orientation_confirmed else w
        if out["det_sign"] != exp_sign:
            target.append("the page comes out mirrored compared with the arrow directions: marks in the wrong order, or arrows not confirmed")
        if abs(rot) > lim["rot_refuse_deg"]:
            target.append(f"rotation {rot:.1f} deg from the expected orientation: marks on the wrong crosshairs?")
        elif abs(rot) > lim["rot_warn_deg"]:
            w.append(f"rotation {rot:.1f} deg: is the sheet loaded straight?")
    return out


# ---------------------------------------------------------------- v2: 4 marks

class RegistrationError(ValueError):
    pass


def fit_lsq(page_pts, cutter_pts):
    """Least-squares affine through n >= 3 (page, cutter) pairs.

    With exactly three pairs this is the exact solve (residuals are zero)."""
    n = len(page_pts)
    if n != len(cutter_pts) or n < 3:
        raise ValueError("need at least three marks")
    if n == 3:
        return solve(page_pts, cutter_pts)
    # Normal equations, rows (x, y, 1); centred for conditioning.
    mx = sum(p[0] for p in page_pts) / n
    my = sum(p[1] for p in page_pts) / n
    cx = sum(c[0] for c in cutter_pts) / n
    cy = sum(c[1] for c in cutter_pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in page_pts)
    syy = sum((p[1] - my) ** 2 for p in page_pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in page_pts)
    det = sxx * syy - sxy * sxy
    span = max(sxx, syy, 1e-9)
    if abs(det) < 1e-6 * span * span:
        raise CollinearMarksError("marks are collinear (or repeated)")

    def row(k):
        sx = sum((p[0] - mx) * (c[k] - (cx, cy)[k]) for p, c in zip(page_pts, cutter_pts))
        sy = sum((p[1] - my) * (c[k] - (cx, cy)[k]) for p, c in zip(page_pts, cutter_pts))
        u = (syy * sx - sxy * sy) / det
        v = (sxx * sy - sxy * sx) / det
        return u, v

    a, b = row(0)
    c, d = row(1)
    return Affine(a, b, c, d, cx - a * mx - b * my, cy - c * mx - d * my)


def residuals_mm(aff, page_pts, cutter_pts):
    """Per mark: how far the picked spot is from where the fit puts the mark,
    in page mm (the picked cutter point mapped back onto the page)."""
    inv = aff.inverse()
    return [math.dist(inv.apply(*c), p) for p, c in zip(page_pts, cutter_pts)]


def residual_refusal(res, limit_mm):
    """The refusal text when any residual is over the limit, else None.

    With four marks on a rectangle's corners, the affine leaves one degree of
    freedom per axis, so one bad pick by e shows as e/4 on all four marks:
    the residuals can't say which mark is off."""
    over = [n for n, r in enumerate(res, 1) if r > limit_mm]
    if not over:
        return None
    worst = max(res)
    marks = ", ".join(str(n) for n in over)
    hint = (f" The picks disagree by about {4 * worst:.1f} mm; with 4 corner marks one bad pick "
            "shows on all four, so check each." if len(res) == 4 else "")
    return (f"residual {worst:.2f} mm at mark{'s' if len(over) > 1 else ''} {marks} is over "
            f"{limit_mm:.1f} mm: probably a bad pick or the paper slipped.{hint} Go to each mark: if "
            "the tip is off the cross, Clear it and set it again; if the paper moved, reload the "
            "sheet and start over")


def nominal(page_right, page_down, units_per_mm=1.0):
    """The axis mapping from the arrow check: page +x -> page_right, +y -> page_down."""
    k = units_per_mm
    return Affine(page_right[0] * k, page_down[0] * k, page_right[1] * k, page_down[1] * k, 0, 0)


def similarity(p1, p2, c1, c2, mirror):
    """Offset + rotation + uniform scale through two pairs; mirror=True for the
    reflected (axes-swapped) orientation."""
    (x1, y1), (x2, y2) = p1, p2
    if mirror:   # reflect page y, solve a direct similarity, reflect back
        y1, y2 = -y1, -y2
    pz1, pz2, cz1, cz2 = complex(x1, y1), complex(x2, y2), complex(*c1), complex(*c2)
    if abs(pz2 - pz1) < 1e-9:
        raise CollinearMarksError("the two marks are at the same page spot")
    s = (cz2 - cz1) / (pz2 - pz1)
    t = cz1 - s * pz1
    a, c = s.real, s.imag
    if mirror:
        return Affine(a, c, c, -a, t.real, t.imag)   # [[a,-c],[c,a]] @ diag(1,-1)
    return Affine(a, -c, c, a, t.real, t.imag)


# Machine calibration: the part of page->cutter that is not offset, paper
# rotation or uniform scale.  A full fit's linear part is A = M R B, with B
# the nominal axis mapping, R a rotation (the paper on the bed) and M upper
# triangular in machine axes.  Calibration C = M / M[1][1] = [[ratio, skew],
# [0, 1]]: ratio = machine X scale / machine Y scale, skew = shear of X
# against Y.  It also lumps in the printer's x/y scale difference, which is
# fine as long as sheets go in the same way round.

CAL_DEFAULT = {"ratio": 1.0, "skew": 0.0}
CAL_LIMITS = {"ratio": 0.03, "skew": math.tan(math.radians(3.0))}


def calibration_from_fit(aff, page_right, page_down):
    """Full-fit affine -> {"ratio", "skew"}.  Raises RegistrationError when the
    fit is mirrored against the arrows or the values are implausible."""
    B = nominal(page_right, page_down)
    N = aff.compose(B.inverse())    # linear part only matters; t is ignored below
    n11, n12, n21, n22 = N.a, N.b, N.c, N.d
    if n11 * n22 - n12 * n21 <= 0:
        raise RegistrationError("the fit is mirrored against the arrow directions: calibration not saved")
    m22 = math.hypot(n21, n22)
    r2 = (n21 / m22, n22 / m22)
    r1 = (r2[1], -r2[0])
    m11 = n11 * r1[0] + n12 * r1[1]
    m12 = n11 * r2[0] + n12 * r2[1]
    cal = {"ratio": m11 / m22, "skew": m12 / m22}
    if abs(cal["ratio"] - 1) > CAL_LIMITS["ratio"] or abs(cal["skew"]) > CAL_LIMITS["skew"]:
        raise RegistrationError(f"calibration ratio {cal['ratio']:.4f}, skew {cal['skew']:.4f} is implausible: not saved")
    return cal


def cal_affine(cal):
    cal = cal or CAL_DEFAULT
    return Affine(float(cal.get("ratio", 1.0)), float(cal.get("skew", 0.0)), 0.0, 1.0, 0, 0)


def quick_fit(p1, p2, c1, c2, page_right, page_down, cal=None):
    """Two-mark registration: a similarity (with the arrow-check mirror),
    corrected by the saved machine calibration.  T = C o S."""
    B = nominal(page_right, page_down)
    mirror = B.det < 0
    C = cal_affine(cal)
    Ci = C.inverse()
    sim = similarity(p1, p2, Ci.apply(*c1), Ci.apply(*c2), mirror)
    return C.compose(sim)


# ---------------------------------------------------------------- v3: true size
# The same decomposition as the machine calibration, but absolute: with a
# sheet printed at actual size, page mm are real mm, so the triangular part M
# of a full fit (A = M R B) is the machine's own scale per axis, in units per
# mm, plus its skew.  M = [[x_upm, xy], [0, y_upm]] in machine axes: machine
# X units = x_upm * X mm + xy * Y mm, machine Y units = y_upm * Y mm.  The
# machine Y axis (the carriage) is the reference direction.

TRUE_SIZE_LIMITS = {"scale": 0.05, "skew": math.tan(math.radians(3.0))}


def machine_part(aff, page_right, page_down):
    """(m11, m12, m22) of A = M R B, with M upper triangular in machine axes."""
    B = nominal(page_right, page_down)
    N = aff.compose(B.inverse())
    n11, n12, n21, n22 = N.a, N.b, N.c, N.d
    if n11 * n22 - n12 * n21 <= 0:
        raise RegistrationError("the fit is mirrored against the arrow directions")
    m22 = math.hypot(n21, n22)
    r2 = (n21 / m22, n22 / m22)
    r1 = (r2[1], -r2[0])
    return n11 * r1[0] + n12 * r1[1], n11 * r2[0] + n12 * r2[1], m22


def true_size_dict(m11, m12, m22, units_per_mm=40.0):
    """The saved form, with the values people read alongside."""
    return {"x_upm": m11, "xy": m12, "y_upm": m22,
            "x_scale": m11 / units_per_mm, "y_scale": m22 / units_per_mm,
            "skew_deg": math.degrees(math.atan2(m12, m22))}


def check_true_size(ts, units_per_mm=40.0):
    for name in ("x_upm", "y_upm"):
        if abs(ts[name] / units_per_mm - 1) > TRUE_SIZE_LIMITS["scale"]:
            raise RegistrationError(f"true-size {name} {ts[name]:.3f} units/mm is more than 5 % from "
                                    f"{units_per_mm}: not saved (wrong marks, or the sheet was not "
                                    "printed at actual size?)")
    if abs(ts["xy"] / ts["y_upm"]) > TRUE_SIZE_LIMITS["skew"]:
        raise RegistrationError(f"true-size skew {ts['skew_deg']:.2f} deg is over 3 deg: not saved")
    return ts


def true_size_from_fit(aff, page_right, page_down, units_per_mm=40.0):
    """Full fit on a sheet printed at actual size -> the true-size calibration."""
    m11, m12, m22 = machine_part(aff, page_right, page_down)
    return check_true_size(true_size_dict(m11, m12, m22, units_per_mm), units_per_mm)


def true_size_affine(ts, page_right, page_down, units_per_mm=40.0):
    """Real mm (design x right, y down, as on the page) -> cutter units, at the
    origin.  No calibration: the nominal units_per_mm on both axes."""
    if ts:
        M = Affine(float(ts["x_upm"]), float(ts["xy"]), 0.0, float(ts["y_upm"]), 0, 0)
    else:
        M = Affine(units_per_mm, 0, 0, units_per_mm, 0, 0)
    return M.compose(nominal(page_right, page_down))


def refine_true_size(ts, width_mm, height_mm, diag_tlbr_mm=None, diag_trbl_mm=None,
                     page_right=(0, 1), page_down=(1, 0), units_per_mm=40.0, nominal_mm=100.0):
    """Ruler check: a nominal_mm square drawn with `ts` measured width (left to
    right on the design), height, and optionally both diagonals (top-left to
    bottom-right, top-right to bottom-left).  Returns the corrected calibration.

    The drawn square is G = E B times the design, with E = M_true^-1 M_used
    upper triangular.  The measures give G^T G; E^T E = B G^T G B^T, and E
    comes from that by a Cholesky step.  M_true = M_used E^-1."""
    n = float(nominal_mm)
    w, h = float(width_mm) / n, float(height_mm) / n
    if not (0.9 < w < 1.1 and 0.9 < h < 1.1):
        raise RegistrationError(f"measured {width_mm} x {height_mm} mm is too far from {n:g} mm: "
                                "measure again (in mm)")
    g = 0.0
    if diag_tlbr_mm and diag_trbl_mm:
        g = (float(diag_tlbr_mm) ** 2 - float(diag_trbl_mm) ** 2) / (4 * n * n)
    # G^T G in design axes
    q11, q12, q22 = w * w, g, h * h
    B = nominal(page_right, page_down)
    # P = B Q B^T (B orthonormal)
    b = ((B.a, B.b), (B.c, B.d))
    Q = ((q11, q12), (q12, q22))
    P = [[sum(b[i][k] * Q[k][l] * b[j][l] for k in range(2) for l in range(2)) for j in range(2)]
         for i in range(2)]
    e11 = math.sqrt(P[0][0])
    e12 = P[0][1] / e11
    e22sq = P[1][1] - e12 * e12
    if e22sq <= 0:
        raise RegistrationError("the measured diagonals don't fit the sides: measure again")
    e22 = math.sqrt(e22sq)
    used = Affine(float(ts["x_upm"]), float(ts["xy"]), 0.0, float(ts["y_upm"]), 0, 0) if ts else \
        Affine(units_per_mm, 0, 0, units_per_mm, 0, 0)
    M = used.compose(Affine(e11, e12, 0, e22, 0, 0).inverse())
    return check_true_size(true_size_dict(M.a, M.b, M.d, units_per_mm), units_per_mm)
