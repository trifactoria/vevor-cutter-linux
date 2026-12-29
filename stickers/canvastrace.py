"""Trace a pencil drawing of three canvases into smooth, coloured regions.

The input is a photo of a page with three framed drawings side by side
(pencil lines on paper): stars in the sky, a row of foam bubbles, water arcs
and fan lines.  Steps:

1. Darkness = local paper brightness minus the pixel (a wide blur is the
   paper), so uneven light and shadows on the page don't matter.
2. The three frames are the three biggest closed line drawings; each frame's
   outline is a quadrilateral (the photo is not square on), rectified to
   11 in wide (its own height from the side lengths) at R px per inch.
3. Lines = darkness over a threshold, specks dropped; a line end that stops
   just short of another line (a pencil gap) is carried on to it
   (GAP_IN).
4. Faces = the paper areas between the lines (hairline channels narrower than
   CHANNEL_IN don't join two of them); every pencil pixel goes to the nearest
   face, so neighbouring faces meet along the middle of each stroke.
5. Roles from the structure (what the colour mockup shows each kind of area
   as): the face at the top is the sky, a face only bordered by sky is a
   star, the faces under the sky are foam, the rest is water; a thin, curved
   water face along a bubble's edge (between a double arc) is an accent
   crescent, the bubble's shadow band (blue in the mockup).
6. Every face outline is smoothed (`smooth_outline`: no hand wobble or pixel
   steps, real corners such as star points kept, nowhere more than TOL_MM
   from the traced line) and kept as polygons in frame inches; `deviation()`
   measures them against the middle of the pencil lines (the skeleton).
"""
import math
from dataclasses import dataclass, field

import cv2
import numpy as np



R = 80                     # px per canvas inch in the rectified frames
LINE_DARK = 16             # darkness (0-255) counted as pencil
BORDER_IN = 0.1            # the frame's own line: this band inside the frame edge is not a face
GAP_IN = 0.12              # a line end this close to another line is joined to it
SPECK_IN2 = 0.004          # dark specks smaller than this are not lines
CHANNEL_IN = 0.04          # paper channels narrower than this don't join two faces
MIN_FACE_IN2 = 0.08        # faces smaller than this go to their neighbours
THIN_IN = 1.15             # accent crescent (a bubble's shadow band): a water face narrower than this,
CRESCENT_SOLIDITY = 0.77   # curved (area / convex hull area under this)
CRESCENT_ON_FOAM_IN = 1.5  # and running along a bubble for at least this long
SMOOTH_SIGMA_MM = 8.0      # the strongest gaussian along the outlines (canvas mm), shrink-compensated
SIGMAS_MM = (8.0, 6.0, 4.5, 3.5, 2.5, 1.8, 1.2)   # tried in turn: the first that keeps within TOL_MM
TOL_MM = 1.0               # a smoothed outline stays this close to the traced one
CORNER_DEG = 60.0          # a turn sharper than this over 1.5 mm is a real corner (star points, junctions)
FACE_EXCLUDE_IN = 0.18     # deviation is not measured this close to the frame edge

SKY, WATER, STAR, WHITE, ACCENT = 0, 1, 2, 3, 4
ROLE_NAMES = {SKY: "sky", WATER: "water", STAR: "star", WHITE: "foam", ACCENT: "accent"}


def darkness(gray):
    g = np.asarray(gray, np.float32)
    sigma = 0.006 * max(g.shape)
    return np.clip(cv2.GaussianBlur(g, (0, 0), sigma) - g, 0, 255)


def find_frames(dark, thr=LINE_DARK + 2):
    """The three frame quadrilaterals (TL, TR, BR, BL photo px), left to right."""
    m = (dark > thr).astype(np.uint8)
    k = max(3, int(round(max(dark.shape) / 800)) | 1)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area = dark.shape[0] * dark.shape[1]
    quads = []
    for c in sorted(cs, key=cv2.contourArea, reverse=True)[:8]:
        hull = cv2.convexHull(c)
        a = cv2.contourArea(hull)
        x, y, w, h = cv2.boundingRect(hull)
        if a < 0.03 * area or not 1.1 < h / w < 3.5 or a < 0.8 * w * h:
            continue
        q = cv2.approxPolyDP(hull, 0.02 * cv2.arcLength(hull, True), True)[:, 0].astype(float)
        if len(q) < 4:
            continue
        s, d = q.sum(1), q[:, 0] - q[:, 1]
        quads.append(np.array([q[s.argmin()], q[d.argmax()], q[s.argmax()], q[d.argmin()]]))
        if len(quads) == 3:
            break
    if len(quads) != 3:
        raise ValueError(f"expected three framed drawings side by side, found {len(quads)}")
    # the hull runs along the outer side of the frame line: move the corners in by half a stroke
    raw = (dark > thr).astype(np.uint8)
    dt = cv2.distanceTransform(raw, cv2.DIST_L2, 3)
    sk = skeleton(raw)
    half = float(np.median(dt[sk])) if sk.any() else 0.0
    out = []
    for q in quads:
        c = q.mean(axis=0)
        v = c - q
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        out.append(q + v * half * math.sqrt(2))
    return sorted(out, key=lambda q: q[:, 0].min())


@dataclass
class Frame:
    name: str
    dark: np.ndarray          # rectified darkness (H x W, R px per inch, 11 in wide)
    quad: np.ndarray          # its corners in the photo
    line: np.ndarray = None   # pencil lines (bool), gaps joined
    part: np.ndarray = None   # face id per pixel (every pixel)
    roles: dict = field(default_factory=dict)
    polys: dict = field(default_factory=dict)    # face -> [outline (N x 2 frame inches)]
    skel: np.ndarray = None
    junk: float = 0.0         # stray pencil (in of line that bounds nothing, plus specks): how clean it traces

    @property
    def h_in(self):
        return self.dark.shape[0] / R

    @property
    def w_in(self):
        return self.dark.shape[1] / R


def rectify(dark, quad, name, res=R):
    tl, tr, br, bl = quad
    wpx = (np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)) / 2
    hpx = (np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2
    W = 11 * res
    H = int(round(W * hpx / wpx))
    M = cv2.getPerspectiveTransform(quad.astype(np.float32), np.float32([[0, 0], [W, 0], [W, H], [0, H]]))
    return Frame(name, cv2.warpPerspective(dark, M, (W, H), flags=cv2.INTER_LINEAR), quad)


def skeleton(m):
    m = m.astype(np.uint8)
    if hasattr(cv2, "ximgproc"):
        return cv2.ximgproc.thinning(m * 255) > 0
    k = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    img, out = m.copy(), np.zeros(m.shape, np.uint8)
    while img.any():
        er = cv2.erode(img, k)
        out |= img & ~cv2.dilate(er, k)
        img = er
    return out > 0


def border_mask(shape, b_in=BORDER_IN, res=R):
    m = np.zeros(shape, bool)
    b = int(round(b_in * res))
    m[:b], m[-b:], m[:, :b], m[:, -b:] = True, True, True, True
    return m


def endpoints(skel):
    s = skel.astype(np.uint8)
    n = cv2.filter2D(s, -1, np.ones((3, 3), np.float32), borderType=cv2.BORDER_CONSTANT)
    return np.argwhere((s > 0) & (n == 2))


def join_gaps(line, gap_in=GAP_IN, res=R):
    """Carry each line end on (in the direction it was going) to the next line or the frame edge, if that is
    within gap_in.  Returns (line, number of gaps joined)."""
    line = line.copy()
    wall = line | border_mask(line.shape)
    sk = skeleton(line)
    H, W = line.shape
    joined = 0
    reach = int(round(gap_in * res))
    for y, x in endpoints(sk):
        # walk back along the skeleton ~0.1 in for the direction
        path, seen, cur = [(y, x)], {(y, x)}, (y, x)
        for _ in range(int(0.1 * res)):
            nxt = None
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    p = (cur[0] + dy, cur[1] + dx)
                    if p not in seen and 0 <= p[0] < H and 0 <= p[1] < W and sk[p]:
                        nxt = p
                        break
                if nxt:
                    break
            if not nxt:
                break
            seen.add(nxt)
            path.append(nxt)
            cur = nxt
        if len(path) < 4:
            continue
        d = np.array(path[0], float) - np.array(path[-1], float)
        d /= np.linalg.norm(d) + 1e-9
        # own stroke near the end: skip it
        own = np.zeros(line.shape, np.uint8)
        cv2.circle(own, (int(x), int(y)), int(0.05 * res) + 2, 1, -1)
        best = None
        for spread in (0.0, 0.2, -0.2, 0.4, -0.4):
            c, s = np.cos(spread), np.sin(spread)
            dd = np.array([d[0] * c - d[1] * s, d[0] * s + d[1] * c])
            for t in range(2, reach + 1):
                py, px_ = int(round(y + dd[0] * t)), int(round(x + dd[1] * t))
                if not (0 <= py < H and 0 <= px_ < W):
                    break
                if wall[py, px_] and not own[py, px_]:
                    if best is None or t < best[0]:
                        best = (t, py, px_)
                    break
        if best:
            cv2.line(line.view(np.uint8), (int(x), int(y)), (best[2], best[1]), 1, max(2, int(0.025 * res)))
            joined += 1
    return line, joined


def lines_of(frame, thr=LINE_DARK):
    D = frame.dark
    m = (D > thr).astype(np.uint8)
    n, comp, st, _ = cv2.connectedComponentsWithStats(m, 8)
    small = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] < SPECK_IN2 * R * R]
    specks = float(sum(st[i, cv2.CC_STAT_AREA] for i in small)) / R / R
    m[np.isin(comp, small)] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    line, _ = join_gaps(m.astype(bool))
    return line, specks


def faces_of(frame):
    """Partition of the frame into faces; returns (part, face ids)."""
    line = frame.line | border_mask(frame.line.shape)
    # paper narrower than CHANNEL_IN (a hairline inside a doubled pencil stroke) does not join faces
    free = cv2.erode((~line).astype(np.uint8), cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (2 * int(round(CHANNEL_IN * R / 2)) + 1,) * 2))
    n, comp, st, _ = cv2.connectedComponentsWithStats(free, 4)
    keep = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= MIN_FACE_IN2 * R * R]
    markers = np.zeros(line.shape, np.int32)
    for j, i in enumerate(keep, 1):
        markers[comp == i] = j
    # every other pixel (the pencil, the frame's own line band) goes to the nearest face: faces meet along
    # the middle of each stroke, and the frame band goes straight out to the edge
    ws = markers
    bad = (ws <= 0) | border_mask(ws.shape, BORDER_IN + 0.03)
    if bad.any():
        _, lbl = cv2.distanceTransformWithLabels(bad.astype(np.uint8), cv2.DIST_L2, 5,
                                                 labelType=cv2.DIST_LABEL_PIXEL)
        good = ~bad
        idx = np.zeros(lbl.max() + 1, np.int32)
        idx[lbl[good]] = ws[good]
        ws = np.where(bad, idx[lbl], ws)
    return ws, list(range(1, len(keep) + 1))


def adjacency(part):
    """{(a, b): shared boundary length in px} for a < b."""
    out = {}
    for A, B in ((part[:, :-1], part[:, 1:]), (part[:-1], part[1:])):
        d = A != B
        a, b = np.minimum(A[d], B[d]), np.maximum(A[d], B[d])
        if len(a):
            pairs, cnt = np.unique(np.stack([a, b], 1), axis=0, return_counts=True)
            for (x, y), c in zip(pairs, cnt):
                out[(int(x), int(y))] = out.get((int(x), int(y)), 0) + int(c)
    return out


def assign_roles(part, ids):
    H, W = part.shape
    b = int(round(BORDER_IN * R)) + 1
    top = np.bincount(part[:b].ravel(), minlength=max(ids) + 1)
    sky = int(top.argmax())
    adj = adjacency(part)
    nb = {i: {} for i in ids}
    for (a, c), L in adj.items():
        nb[a][c] = L
        nb[c][a] = L
    edge = set(np.unique(np.concatenate([part[:b].ravel(), part[-b:].ravel(), part[:, :b].ravel(),
                                         part[:, -b:].ravel()])).tolist())
    roles = {}
    for i in ids:
        if i == sky:
            roles[i] = SKY
        elif set(nb[i]) == {sky} and i not in edge:
            roles[i] = STAR
        elif nb[i].get(sky, 0) > 0.3 * R:
            roles[i] = WHITE
        else:
            roles[i] = WATER
    for i in ids:
        if roles[i] == WATER:
            m = (part == i).astype(np.uint8)
            m = np.pad(m, 1)
            wmax = 2 * cv2.distanceTransform(m, cv2.DIST_L2, 5).max() / R
            if wmax >= THIN_IN:
                continue
            on_foam = sum(L for j, L in nb[i].items() if roles.get(j) == WHITE) / R
            cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            c = max(cs, key=cv2.contourArea)
            solid = cv2.contourArea(c) / max(cv2.contourArea(cv2.convexHull(c)), 1e-9)
            # a bubble's shadow band: thin, curved (a crescent, not a straight wedge), along the bubble's edge
            if solid < CRESCENT_SOLIDITY and on_foam >= CRESCENT_ON_FOAM_IN:
                roles[i] = ACCENT
    return roles


def _gauss(P, sigma, closed):
    """Gaussian along a polyline (N x 2), sigma in samples; open: odd reflection at the ends (ends stay put)."""
    r = int(math.ceil(3 * sigma))
    if sigma <= 0 or len(P) < 3:
        return P
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    if closed:
        r = min(r, len(P) - 1)
        k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
        k /= k.sum()
        Q = np.concatenate([P[-r:], P, P[:r]])
    else:
        r = min(r, len(P) - 1)
        k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
        k /= k.sum()
        a, b = P[0], P[-1]
        Q = np.concatenate([2 * a - P[r:0:-1], P, 2 * b - P[-2:-r - 2:-1]])
    out = np.stack([np.convolve(Q[:, j], k, mode="valid") for j in (0, 1)], axis=1)
    if not closed:
        out[0], out[-1] = P[0], P[-1]
    return out


def _resample_open(P, step):
    L = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
    n = max(int(round(L[-1] / step)), 2)
    t = np.linspace(0, L[-1], n + 1)
    return np.stack([np.interp(t, L, P[:, 0]), np.interp(t, L, P[:, 1])], axis=1)


def smooth_outline(P, sigma_mm=SMOOTH_SIGMA_MM, px_per_mm=R / 25.4, step_mm=0.5, corner_deg=CORNER_DEG, tol_mm=TOL_MM,
                   span_mm=1.5):
    """A closed outline (px) without the wobble of the hand and the pixel steps, its shape kept: each stretch
    between real corners (a turn sharper than corner_deg over span_mm, e.g. a star point or where three faces
    meet) is resampled every step_mm and smoothed with a shrink-compensated gaussian (2 G - G G: the wobble,
    a few mm long, goes; curves several times sigma long keep their size), ends fixed."""
    from .trace import _resample_closed
    P = np.asarray(P, float)
    if len(P) < 8:
        return P
    P = _gauss(_resample_closed(P, 1.0), 0.3 * px_per_mm, True)          # pixel steps
    fine = 0.25
    S = _resample_closed(P, fine * px_per_mm)
    n = len(S)
    span = max(int(round(span_mm / fine)), 1)
    D = _gauss(S, 0.5 / fine, True)
    a = D - np.roll(D, span, axis=0)
    b = np.roll(D, -span, axis=0) - D
    turn = np.degrees(np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1))))
    corners = [i for i in range(n) if turn[i] > corner_deg
               and turn[i] >= max(turn[(i + j) % n] for j in range(-span, span + 1))]
    corners = [i for k, i in enumerate(corners) if k == 0 or i - corners[k - 1] > span]
    tol = tol_mm * px_per_mm

    def comp(Q, closed, sig):
        G = _gauss(Q, sig, closed)
        return 2 * G - _gauss(G, sig, closed)

    def best(Q, ref, closed):
        """Point by point the smoothest version (biggest sigma, from sigma_mm down, then none) that stays
        within tol of ref there and along a stretch of 2 sigma round it; the choice itself is blended along
        the outline, so long gentle stretches get the strong smoothing and tight turns the light one."""
        sig = [s for s in SIGMAS_MM if s <= sigma_mm] + [0.0]
        vers, ok = [], []
        n = len(Q)
        for s_mm in sig:
            sm = comp(Q, closed, s_mm / step_mm) if s_mm else Q.copy()
            if not closed:
                sm[0], sm[-1] = Q[0], Q[-1]
            d = np.sqrt(((sm[:, None, :] - ref[None, :, :]) ** 2).sum(-1)).min(axis=1)
            bad = (d > tol).astype(float)
            w = int(round(2 * s_mm / step_mm))
            if w and bad.any():
                k = np.ones(2 * w + 1)
                b = np.concatenate([bad[-w:], bad, bad[:w]]) if closed else np.pad(bad, w, mode="edge")
                bad = np.convolve(b, k, mode="valid") > 0
            vers.append(sm)
            ok.append(bad == 0)
        ok[-1][:] = True
        level = np.array([next(j for j in range(len(sig)) if ok[j][i]) for i in range(n)], float)
        # blend: a little gentler than the choice (max filter), then smooth the level along the outline
        w = int(round(2.0 / step_mm))
        lv = np.concatenate([level[-w:], level, level[:w]]) if closed else np.pad(level, w, mode="edge")
        lv = np.array([lv[i:i + 2 * w + 1].max() for i in range(n)])
        lv = _gauss(np.c_[lv, lv], 1.0 / step_mm, closed)[:, 0] if n > 3 else lv
        lo = np.clip(np.floor(lv).astype(int), 0, len(sig) - 1)
        hi = np.clip(lo + 1, 0, len(sig) - 1)
        t = (lv - lo)[:, None]
        V = np.stack(vers)
        out = (1 - t) * V[lo, np.arange(n)] + t * V[hi, np.arange(n)]
        if not closed:
            out[0], out[-1] = Q[0], Q[-1]
        return out

    if not corners:
        return best(_resample_closed(S, step_mm * px_per_mm), S, True)
    out = []
    for ci, c0 in enumerate(corners):
        c1 = corners[(ci + 1) % len(corners)]
        idx = [(c0 + j) % n for j in range((c1 - c0) % n + 1 if len(corners) > 1 else n + 1)]
        seg = _resample_open(S[idx], step_mm * px_per_mm)
        out.append(best(seg, S[idx], False)[:-1])
    return np.concatenate(out)


def smooth_faces(part, ids, sigma_mm=SMOOTH_SIGMA_MM):
    """face -> [closed outline in frame inches], smoothed (outer outlines only: the faces partition the frame,
    so painting them biggest first fills every hole)."""
    px_mm = R / 25.4
    out = {}
    for i in ids:
        m = (part == i).astype(np.uint8)
        cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        polys = []
        for c in cs:
            if cv2.contourArea(c) < MIN_FACE_IN2 * R * R / 4 or len(c) < 8:
                continue
            q = c[:, 0, :].astype(float) + 0.5
            q = smooth_outline(q, sigma_mm, px_per_mm=px_mm)
            polys.append(q / R)
        out[i] = polys
    return out


def trace_frame(frame):
    frame.line, specks = lines_of(frame)
    frame.part, ids = faces_of(frame)
    frame.roles = assign_roles(frame.part, ids)
    frame.polys = smooth_faces(frame.part, ids)
    frame.skel = skeleton(frame.line) & ~border_mask(frame.line.shape, BORDER_IN + 0.02)
    # stray pencil: skeleton not on a face boundary (lines that bound nothing), plus specks
    bnd = np.zeros(frame.part.shape, bool)
    bnd[:, 1:] |= frame.part[:, 1:] != frame.part[:, :-1]
    bnd[1:] |= frame.part[1:] != frame.part[:-1]
    near = cv2.dilate(bnd.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    frame.junk = float((frame.skel & ~near).sum()) / R + specks * 10
    return frame


def trace_drawing(gray):
    """Photo (grey array) -> [left, middle, right] traced Frames."""
    dark = darkness(gray)
    quads = find_frames(dark)
    return [trace_frame(rectify(dark, q, n)) for q, n in zip(quads, ("left", "middle", "right"))]


def boundary_points(frame, roles=None, rows=None):
    """Smoothed outline points (frame inches) of the faces, away from the frame edge (and within rows=(y0, y1))."""
    pts = []
    for i, ps in frame.polys.items():
        if roles and frame.roles[i] not in roles:
            continue
        for p in ps:
            pts.append(p)
    if not pts:
        return np.zeros((0, 2))
    P = np.concatenate(pts)
    e = FACE_EXCLUDE_IN
    keep = (P[:, 0] > e) & (P[:, 0] < frame.w_in - e) & (P[:, 1] > e) & (P[:, 1] < frame.h_in - e)
    if rows is not None:
        keep &= (P[:, 1] >= rows[0]) & (P[:, 1] <= rows[1])
    return P[keep]


def junctions(skel):
    s = skel.astype(np.uint8)
    n = cv2.filter2D(s, -1, np.ones((3, 3), np.float32), borderType=cv2.BORDER_CONSTANT)
    return np.argwhere((s > 0) & (n >= 4))


def deviation(frame, near_in=0.12, rows=None):
    """How far the smoothed outlines are from the middle of the pencil lines (mm, canvas scale), optionally only
    within rows=(y0, y1) frame inches: {'max', 'p99', 'max_away'}.  Points within near_in of a free line end
    are left out (the seam between two faces there runs over open paper); max_away also leaves out the points within near_in of a junction
    (where two strokes run together into one, e.g. the tips of crescents and wedges)."""
    P = boundary_points(frame, rows=rows)
    zero = {"max": 0.0, "p99": 0.0, "max_away": 0.0}
    if not len(P):
        return zero
    dist = cv2.distanceTransform((~frame.skel).astype(np.uint8), cv2.DIST_L2, 5)
    ij = np.clip(np.round(P * R - 0.5).astype(int), 0, [frame.part.shape[1] - 1, frame.part.shape[0] - 1])
    d = dist[ij[:, 1], ij[:, 0]] / R * 25.4

    def near(pts):
        m = np.zeros(frame.part.shape, np.uint8)
        for y, x in pts:
            cv2.circle(m, (int(x), int(y)), int(near_in * R), 1, -1)
        return m[ij[:, 1], ij[:, 0]] > 0

    ok = ~near(endpoints(frame.skel))
    away = ok & ~near(junctions(frame.skel))
    if not ok.any():
        return zero
    return {"max": float(d[ok].max()), "p99": float(np.percentile(d[ok], 99)),
            "max_away": float(d[away].max()) if away.any() else 0.0}


def seam_span(frame, x_in, roles=(WHITE,)):
    """(top, bottom) frame inches of the foam faces in the column at x_in (from the partition)."""
    col = int(np.clip(round(x_in * R), 0, frame.part.shape[1] - 1))
    keep = [i for i, r in frame.roles.items() if r in roles]
    ys = np.nonzero(np.isin(frame.part[:, col], keep))[0]
    if not len(ys):
        return None
    return float(ys[0] / R), float((ys[-1] + 1) / R)


def overlay(frame, gray_rect, polys_in=None, scale=1.0, colour=(220, 0, 0)):
    """RGB picture: the rectified pencil drawing with the smoothed outlines in red."""
    g = np.asarray(gray_rect)
    img = cv2.cvtColor(g.astype(np.uint8), cv2.COLOR_GRAY2RGB)
    if scale != 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    k = R * scale
    for ps in (polys_in or frame.polys).values():
        for p in ps:
            cv2.polylines(img, [np.round(p * k * 4).astype(np.int32)], True, colour, 1, cv2.LINE_AA, shift=2)
    return img
