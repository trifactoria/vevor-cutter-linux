"""One design to stencil cut paths: threshold, islands, ties, smooth closed outlines.

Stencil convention: BLACK (ink) is cut out, so the paint goes through it; white stays as film.  A white area
that is completely enclosed by cut-out area (the centre of an O, a petal, a gap between branches) is an
island: cut all round it would fall out.  Many designs already join their islands to the film with thin
white lines; those are not islands.  For each real island this module adds ties.

A tie is a strip of film, `tie_mm` wide, left uncut across the cut-out band between the island and the
film round it.  On the mask that is a white rectangle painted over the black band, from the island's edge
across to the neighbouring white area; the cut lines are then traced from the finished mask, so the cut
line stops on both sides of the strip and runs along its two long edges (the result is one closed outline
with a notch, not a gap in a line: a gap in the cut line alone would leave the cut-out piece joined to the
film).  The spot is chosen where the band is narrowest and the island's edge is straight, never on a tight
curve or near a sharp corner, and the strip must hit the far edge square on.

Everything works on a raster mask at `ppm` pixels per mm (the designs are small, 12 to 16 px/mm), the final
outlines are traced from it and smoothed (stickers.trace.smooth_closed, real corners kept).
"""
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from stickers import trace as T

PPM = 16.0                 # raster resolution, pixels per mm (lowered for very large designs)
MAX_SIDE_PX = 3200         # a design's raster is at most this many px on its longer side
LEVEL = 128                # grey level below which the source is ink
SPECK_MM2 = 0.6            # ink (or, inverted, paper) smaller than this is noise and dropped
MIN_ISLAND_MM2 = 1.2       # an island smaller than this is cut out instead of tied
ISLAND_WIDTH_X = 1.5       # ... and so is one narrower than this many tie widths
SMOOTH_SIGMA_MM = 0.2      # outline smoothing (gaussian along the outline)
STEP_MM = 0.25             # outline resampling
SIMPLIFY_MM = 0.03         # Douglas-Peucker tolerance on the smoothed outline
CORNER_DEG = 50.0          # a turn sharper than this is a real corner, kept
CORNER_SPAN_MM = 0.8
PAD_MM = 1.0               # clear film round the art (more when inverted: the frame)
INVERT_PAD_MM = 4.0
INVERT_FRAME_MM = 2.0

# where a tie may go.  (turn over +-2 mm, sharpest turn within +-2.5 mm, how far the strip may meet the far
# edge off square (degrees), longest strip in mm); the later levels are only used when nothing fits.
LEVELS = [(30.0, 35.0, 30.0, 10.0), (60.0, 70.0, 55.0, 25.0), (180.0, 180.0, 80.0, 80.0)]
SAMPLE_MM = 0.5            # spacing of the places tried along an island's edge


@dataclass
class Tie:
    """A tie strip in mm, design coordinates: from (x0, y0) on the island side to (x1, y1) on the far side."""
    x0: float
    y0: float
    x1: float
    y1: float
    width: float
    island: int = 0
    level: int = 0            # 0 = a good spot, 1 and 2 = relaxed rules (a warning)

    def centre(self):
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def corners(self):
        dx, dy = self.x1 - self.x0, self.y1 - self.y0
        n = math.hypot(dx, dy) or 1.0
        px, py = -dy / n * self.width / 2, dx / n * self.width / 2
        return [(self.x0 + px, self.y0 + py), (self.x1 + px, self.y1 + py),
                (self.x1 - px, self.y1 - py), (self.x0 - px, self.y0 - py)]


@dataclass
class Island:
    index: int
    area_mm2: float
    width_mm: float                     # the widest circle that fits (diameter)
    centre: tuple
    n_ties: int = 0
    filled: bool = False                # too small: cut out instead of tied
    unresolved: bool = False


@dataclass
class Stencil:
    """A traced design in mm, y down, origin at the top-left of the mask (pad included)."""
    paths: list                         # closed polylines [(x, y)], holes and shapes alike
    size: tuple                         # (w, h) mm of the mask
    ties: list = field(default_factory=list)
    islands: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    ppm: float = PPM
    tie_mm: float = 1.0
    invert: bool = False
    box: tuple = None                   # x0, y0, x1, y1 of the cut paths
    depth: list = field(default_factory=list)   # nesting depth of each path: even = cut-out area, odd = film


def choose_ppm(w_mm, h_mm, ppm=PPM):
    return min(ppm, MAX_SIDE_PX / max(w_mm, h_mm, 1e-6))


def make_mask(gray, width_mm, invert=False, ppm=PPM, level=LEVEL):
    """The cut mask (1 = cut out, 0 = film) of a design from its grey crop, scaled to width_mm wide (the ink's
    width), plus the pixel/mm used.  The mask has a clear film border; inverted, white is cut and ink stays,
    inside a film frame.  Returns (mask, ppm, ink_box_px)."""
    h0, w0 = gray.shape
    w_mm = float(width_mm)
    h_mm = w_mm * h0 / w0
    ppm = choose_ppm(w_mm + 2 * INVERT_PAD_MM, h_mm + 2 * INVERT_PAD_MM, ppm)
    W, H = max(8, round(w_mm * ppm)), max(8, round(h_mm * ppm))
    interp = cv2.INTER_AREA if W < w0 else cv2.INTER_CUBIC
    g = cv2.resize(gray, (W, H), interpolation=interp)
    ink = (g < level).astype(np.uint8)
    # specks of noise: ink dots (or, inverted, paper dots) below SPECK_MM2 are dropped
    for want in (1, 0) if invert else (1,):
        part = (ink == want).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(part, connectivity=8)
        for i in range(1, n):
            if st[i, cv2.CC_STAT_AREA] < SPECK_MM2 * ppm * ppm:
                ink[lab == i] = 1 - want
    pad = round((INVERT_PAD_MM if invert else PAD_MM) * ppm)
    ink = cv2.copyMakeBorder(ink, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    if invert:
        cut = 1 - ink
        f = round(INVERT_FRAME_MM * ppm)
        cut[:f, :] = 0
        cut[-f:, :] = 0
        cut[:, :f] = 0
        cut[:, -f:] = 0
    else:
        cut = ink
    return np.ascontiguousarray(cut), ppm, (pad, pad, pad + W, pad + H)


def _white_labels(cut):
    n, lab = cv2.connectedComponents((cut == 0).astype(np.uint8), connectivity=4)
    return n, lab


def _fill_small_islands(cut, ppm, tie_mm, report):
    """Cut out the islands that are too small to hold a tie.  Returns how many."""
    n, lab = _white_labels(cut)
    main = lab[0, 0]
    dt = cv2.distanceTransform((lab > 0).astype(np.uint8), cv2.DIST_L2, 5)
    filled = 0
    for i in range(1, n):
        if i == main:
            continue
        m = lab == i
        area = m.sum() / (ppm * ppm)
        width = 2 * dt[m].max() / ppm
        if area < MIN_ISLAND_MM2 or width < ISLAND_WIDTH_X * tie_mm:
            cut[m] = 1
            filled += 1
            report.append(f"an island of {area:.1f} mm2 ({width:.1f} mm wide) is too small for a {tie_mm:g} mm tie: cut out")
    return filled


def _resample(P, step):
    """Closed polyline resampled at an even spacing (px)."""
    seg = np.hypot(*np.diff(np.vstack([P, P[:1]]), axis=0).T)
    L = np.concatenate([[0], np.cumsum(seg)])
    m = max(int(round(L[-1] / step)), 8)
    t = np.linspace(0, L[-1], m, endpoint=False)
    Q = np.vstack([P, P[:1]])
    return np.stack([np.interp(t, L, Q[:, 0]), np.interp(t, L, Q[:, 1])], axis=1)


def _turn(t, i, k):
    """Angle in degrees between the tangents k samples before and after i."""
    a, b = t[(i - k) % len(t)], t[(i + k) % len(t)]
    c = np.clip(a[0] * b[0] + a[1] * b[1], -1, 1)
    return math.degrees(math.acos(c))


def _edge_samples(m, ppm):
    """Points along the outer edge of the island mask m: (points px, unit tangents, step px) or None."""
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs:
        return None
    c = max(cs, key=len)[:, 0, :].astype(float)
    if len(c) < 12:
        return None
    step = SAMPLE_MM * ppm
    P = _resample(T._smooth_wrap(_resample(c, 1.0), 0.4 * ppm), step)
    t = np.roll(P, -1, axis=0) - np.roll(P, 1, axis=0)
    t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
    return P, t, step


def _candidates(cut, lab, label, targets, grad, ppm, level):
    """Possible tie strips for one island: [(score, P_start, direction, length_px, arc_index)] best first, plus
    the number of samples and the island's perimeter in px."""
    m = lab == label
    es = _edge_samples(m, ppm)
    if es is None:
        return [], 0, 0.0
    P, t, step = es
    n = len(P)
    turn_max, corner_max, obl_max, len_max = LEVELS[level]
    k2 = max(1, round(2.0 / SAMPLE_MM))
    k1 = max(1, round(1.0 / SAMPLE_MM))
    norm = np.stack([t[:, 1], -t[:, 0]], axis=1)
    H, W = cut.shape
    # the side that is cut-out: look 1.6 px out each way
    def at(Q):
        x = np.clip(np.round(Q[:, 0]).astype(int), 0, W - 1)
        y = np.clip(np.round(Q[:, 1]).astype(int), 0, H - 1)
        return cut[y, x]
    plus, minus = at(P + 1.6 * norm), at(P - 1.6 * norm)
    sign = np.where(plus == 1, 1.0, np.where(minus == 1, -1.0, 0.0))
    d = norm * sign[:, None]
    # local geometry: curvature and corners
    turn2 = np.array([_turn(t, i, k2) for i in range(n)])
    single = np.array([_turn(t, i, 1) for i in range(n)])
    corner = np.array([max(single[(i + j) % n] for j in range(-k2 - 1, k2 + 2)) for i in range(n)])
    ok = (sign != 0) & (turn2 <= turn_max) & (corner <= corner_max)
    idx = np.nonzero(ok)[0]
    if len(idx) == 0:
        return [], n, n * step
    max_px = len_max * ppm
    steps = np.arange(1.0, max_px, 0.5)
    out = []
    for i in idx:
        Q = P[i][None, :] + d[i][None, :] * steps[:, None]
        x = np.round(Q[:, 0]).astype(int)
        y = np.round(Q[:, 1]).astype(int)
        inside = (x >= 0) & (x < W) & (y >= 0) & (y < H)
        if not inside.all():
            last = np.argmin(inside) if not inside.all() else len(steps)
            x, y = x[:last], y[:last]
        v = lab[y, x]
        hit = np.nonzero(v != 0)[0]
        if len(hit) == 0:
            continue
        j = hit[0]
        if v[j] not in targets:
            continue
        gx, gy = grad[0][y[j], x[j]], grad[1][y[j], x[j]]
        gn = math.hypot(gx, gy)
        if gn < 1e-6:
            continue
        cosang = abs((gx * d[i][0] + gy * d[i][1]) / gn)
        obl = math.degrees(math.acos(min(1.0, cosang)))
        if obl > obl_max:
            continue
        length = steps[j]
        score = length / ppm + 0.08 * turn2[i] + 0.05 * obl + 0.02 * corner[i]
        out.append((score, P[i], d[i], length, int(i)))
    out.sort(key=lambda r: r[0])
    return out, n, n * step


def _paint_strip(img, p, d, length, width_px, extend_px, value):
    """Set the pixels whose centres lie in the strip to value.  The strip runs from extend_px inside the island
    (p - d * extend) to extend_px past the far edge, and is width_px - 1 pixels wide by centres: the traced
    outline runs through the centres of the cut pixels beside it, one pixel further out, so the film between the
    two cut lines comes out width_px wide.  Returns the mask of the pixels touched (bbox, slices)."""
    t0, t1 = -extend_px, length + extend_px
    half = max(0.5, (width_px - 1.0) / 2)
    nx, ny = -d[1], d[0]
    xs = [p[0] + d[0] * t + nx * s_ * half for t in (t0, t1) for s_ in (-1, 1)]
    ys = [p[1] + d[1] * t + ny * s_ * half for t in (t0, t1) for s_ in (-1, 1)]
    H, W = img.shape
    x0, x1 = max(0, int(math.floor(min(xs))) - 1), min(W, int(math.ceil(max(xs))) + 2)
    y0, y1 = max(0, int(math.floor(min(ys))) - 1), min(H, int(math.ceil(max(ys))) + 2)
    gy, gx = np.mgrid[y0:y1, x0:x1]
    dx, dy = gx - p[0], gy - p[1]
    along = dx * d[0] + dy * d[1]
    across = dx * nx + dy * ny
    m = (along >= t0) & (along <= t1) & (np.abs(across) <= half)
    if value is not None:
        img[y0:y1, x0:x1][m] = value
    return (slice(y0, y1), slice(x0, x1)), m


def _n_ties(width_mm, area_mm2, override=None):
    if override:
        return int(override)
    de = 2 * math.sqrt(area_mm2 / math.pi)
    return 1 if de < 6 else 2 if de < 20 else 3


def add_ties(cut, ppm, tie_mm, ties_per_island=None, report=None):
    """Paint ties into the cut mask (in place) until no island is left.  Returns (ties, islands) in px / Island."""
    report = report if report is not None else []
    ties, islands, tied = [], {}, set()
    width_px = tie_mm * ppm
    extend = max(1.0, 0.6 * ppm)
    level = 0
    guard = 0
    while guard < 60:
        guard += 1
        n, lab = _white_labels(cut)
        main = lab[0, 0]
        left = [i for i in range(1, n) if i != main]
        if not left:
            break
        blur = cv2.GaussianBlur(cut.astype(np.float32), (0, 0), 0.6 * ppm)
        grad = (cv2.Sobel(blur, cv2.CV_32F, 1, 0), cv2.Sobel(blur, cv2.CV_32F, 0, 1))
        dt = cv2.distanceTransform((lab > 0).astype(np.uint8), cv2.DIST_L2, 5)
        progress = False
        for label in left:
            cands, n_edge, perim = _candidates(cut, lab, label, {main}, grad, ppm, level)
            if not cands:
                continue
            m = lab == label
            area = m.sum() / (ppm * ppm)
            ys, xs = np.nonzero(m)
            key = (round(xs.mean() / ppm, 1), round(ys.mean() / ppm, 1), round(area))
            isl = islands.setdefault(key, Island(len(islands) + 1, area, 2 * dt[m].max() / ppm,
                                                 (xs.mean() / ppm, ys.mean() / ppm)))
            want = _n_ties(isl.width_mm, area, ties_per_island)
            chosen = []
            for score, p, d, length, ai in cands:
                if len(chosen) >= want:
                    break
                far = max(perim * 0.6 / want, 4 * width_px) if want > 1 else 0
                if any(min(abs(ai - c[4]), n_edge - abs(ai - c[4])) * SAMPLE_MM * ppm < far
                       or np.hypot(*(p - c[1])) < max(3.0 * ppm, 4 * width_px) for c in chosen):
                    continue
                sl, m = _paint_strip(cut, p, d, length, width_px, extend, None)
                touched = np.unique(lab[sl][m])
                if any(v not in (0, label, main) for v in touched):
                    continue
                chosen.append((score, p, d, length, ai))
            if not chosen:
                continue
            for score, p, d, length, ai in chosen:
                _paint_strip(cut, p, d, length, width_px, extend, 0)
                a, b = p, p + d * length
                ties.append(Tie(a[0] / ppm, a[1] / ppm, b[0] / ppm, b[1] / ppm, tie_mm, isl.index, level))
            isl.n_ties += len(chosen)
            tied.add(isl.index)
            progress = True
        if progress:
            continue
        if level < len(LEVELS) - 1:
            level += 1
            continue
        for label in left:
            m = lab == label
            ys, xs = np.nonzero(m)
            area = m.sum() / (ppm * ppm)
            key = (round(xs.mean() / ppm, 1), round(ys.mean() / ppm, 1), round(area))
            isl = islands.setdefault(key, Island(len(islands) + 1, area, 2 * dt[m].max() / ppm,
                                                 (xs.mean() / ppm, ys.mean() / ppm)))
            isl.unresolved = True
            report.append(f"island at ({isl.centre[0]:.0f}, {isl.centre[1]:.0f}) mm could not be tied "
                          "(no clear path to the film round it): it will fall out")
        break
    return ties, sorted(islands.values(), key=lambda i: i.index)


def _simplify(P, eps):
    return cv2.approxPolyDP(P.astype(np.float32).reshape(-1, 1, 2), eps, True).reshape(-1, 2)


def _gauss_pad(seg, sigma):
    """Gaussian smoothing of an open polyline (n x 2) with its ends held (mirrored padding), sigma in samples."""
    r = min(int(np.ceil(3 * sigma)), len(seg) - 1)
    if r < 1:
        return seg
    left = 2 * seg[0] - seg[1:r + 1][::-1]
    right = 2 * seg[-1] - seg[-r - 1:-1][::-1]
    pad = np.concatenate([left, seg, right])
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / max(sigma, 1e-6)) ** 2)
    k /= k.sum()
    return np.stack([np.convolve(pad[:, i], k, mode="valid") for i in (0, 1)], axis=1)


def smooth_outline(pts, ppm, sigma_mm=SMOOTH_SIGMA_MM, step_mm=STEP_MM, corner_deg=CORNER_DEG, span_mm=CORNER_SPAN_MM):
    """A closed outline from the raster (N x 2 px) to smooth points: resampled every step_mm, gaussian sigma_mm,
    but real corners (a turn over corner_deg within span_mm) stay exactly at the raw corner pixel and each
    stretch between corners is smoothed with its ends held, so a square stays square and a tie notch keeps its
    width.  No pre-smoothing: at 16 px/mm the staircase is 0.06 mm and the gaussian removes it."""
    P = np.asarray(pts, float)
    R = T._resample_closed(P, 1.0)
    n = len(R)
    if n < 16:
        return R
    D = T._smooth_wrap(R, 0.25 * ppm)                 # only for finding corners
    span = max(int(round(span_mm * ppm)), 2)
    a = D - np.roll(D, span, axis=0)
    b = np.roll(D, -span, axis=0) - D
    turn = np.degrees(np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1))))
    peaks = [i for i in range(n) if turn[i] > corner_deg and turn[i] >= max(turn[(i + j) % n] for j in range(-span, span + 1))]
    peaks = [i for k, i in enumerate(peaks) if k == 0 or i - peaks[k - 1] > span]
    if len(peaks) > 1 and peaks[0] + n - peaks[-1] <= span:
        peaks = peaks[1:]
    corners = []
    w = max(2, span // 2)
    for i in peaks:                                   # snap to the apex of the raw outline near the smoothed corner
        idx = [(i + j) % n for j in range(-w, w + 1)]
        p0, p1 = R[(i - 2 * w) % n], R[(i + 2 * w) % n]
        ch = p1 - p0
        nn = math.hypot(*ch) or 1.0
        dist = [abs((R[j][0] - p0[0]) * ch[1] - (R[j][1] - p0[1]) * ch[0]) / nn for j in idx]
        corners.append(idx[int(np.argmax(dist))])
    corners = sorted(set(corners))
    step = step_mm * ppm
    sigma = sigma_mm / step_mm
    if not corners:
        S = T._resample_closed(R, step)
        return T._smooth_wrap(S, sigma)
    out = []
    for ci, c0 in enumerate(corners):
        c1 = corners[(ci + 1) % len(corners)]
        cnt = (c1 - c0) % n or n
        seg = R[[(c0 + j) % n for j in range(cnt + 1)]]
        L = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(seg, axis=0).T))])
        m = max(int(round(L[-1] / step)), 2)
        t = np.linspace(0, L[-1], m + 1)
        seg = np.stack([np.interp(t, L, seg[:, 0]), np.interp(t, L, seg[:, 1])], axis=1)
        out.append(_gauss_pad(seg, sigma)[:-1])
    return np.concatenate(out)


def trace_mask(cut, ppm, sigma_mm=SMOOTH_SIGMA_MM, min_area_mm2=SPECK_MM2):
    """Closed smoothed outlines of the cut mask, in mm: [[(x, y)]] (shapes and holes alike).  The outline runs
    through the centres of the edge pixels, so a cut-out is 0.5 px (0.03 mm) small all round."""
    cs, _ = cv2.findContours(cut.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    paths = []
    for c in cs:
        pts = c[:, 0, :].astype(float)
        if len(pts) < 8 or cv2.contourArea(c) / (ppm * ppm) < min_area_mm2:
            continue
        q = smooth_outline(pts, ppm, sigma_mm)
        q = _simplify(q, SIMPLIFY_MM * ppm)
        if len(q) >= 3:
            paths.append([(float(x) / ppm, float(y) / ppm) for x, y in q])
    return paths


def build(gray, width_mm, tie_mm=1.0, invert=False, ties_per_island=None, ppm=PPM, level=LEVEL):
    """A grey crop of one design -> Stencil: cut paths in mm with the ties in place.  width_mm: the art's width."""
    cut, ppm, _ = make_mask(gray, width_mm, invert, ppm, level)
    warns = []
    filled = _fill_small_islands(cut, ppm, tie_mm, warns)
    ties, islands = add_ties(cut, ppm, tie_mm, ties_per_island, warns)
    odd = [t for t in ties if t.level]
    if odd:
        longest = max(math.hypot(t.x1 - t.x0, t.y1 - t.y0) for t in odd)
        warns.append(f"{len(odd)} of {len(ties)} ties are long (up to {longest:.0f} mm) or on a curved edge, "
                     "because the cut-out area there is wide: they are the weak spots, check them (--tie-mm wider)")
    paths = trace_mask(cut, ppm)
    H, W = cut.shape
    allp = np.array([p for path in paths for p in path]) if paths else np.zeros((1, 2))
    st = Stencil(paths, (W / ppm, H / ppm), ties, islands, warns, ppm, tie_mm, invert)
    st.depth = nesting_depth(paths)
    st.box = (float(allp[:, 0].min()), float(allp[:, 1].min()), float(allp[:, 0].max()), float(allp[:, 1].max()))
    return st


def nesting_depth(paths):
    """How many other paths contain each path (even = cut-out area, odd = film island): for pictures."""
    out = []
    polys = [np.array(p, np.float32).reshape(-1, 1, 2) for p in paths]
    for i, p in enumerate(paths):
        pt = (float(p[0][0]), float(p[0][1]))
        # a vertex lies on its own outline; use the polygon's centroid-ish interior test on another path's vertex
        d = 0
        for j, q in enumerate(polys):
            if i != j and cv2.pointPolygonTest(q, pt, False) > 0:
                d += 1
        out.append(d)
    return out
