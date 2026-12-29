"""Trace a picture (flat-colour art on a plain white background) into sticker jobs.

`vevor-stickers trace IMAGE...`: the artwork is everything that is not the
plain background colour joined to the picture's edge (threshold plus connected
components, OpenCV only; no network, no models).  The outline is that shape,
with its background islands filled, smoothed, grown by the border (the blade
runs in the white margin, never through the art), and simplified.

Everything is in px at 300 dpi of the final sticker, like the rest of
stickers/.  One closed path per detached piece (outers first), then the real
holes (cut-outs wider than HOLE_MIN_MM and larger than HOLE_MIN_MM2).
"""
import datetime
import shutil
from pathlib import Path
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import job as J
from . import nest
from .geometry import Sticker, disk, odd
from .layout import DPI, MM

WIDTH_IN = 2.5
BORDER_MM = 1.5          # white margin between the art and the cut line
BG_TOL = 30              # a pixel within this (per channel) of the background colour is background
CLOSE_MM = 1.5           # bays and gaps narrower than this are filled: no finer detail than this
SMOOTH_MM = 0.5          # gaussian sigma for rounding the staircase
SIMPLIFY_MM = 0.25       # Douglas-Peucker tolerance (the border is grown by this much more)
HOLE_MIN_MM = 6.0        # a background island is a real cut-out only if this wide ...
HOLE_MIN_MM2 = 60.0      # ... and at least this large (a thin white ring is not)
DUST_MM2 = 0.3           # specks of art smaller than this are dropped (with a warning)
TOP_HOLE_MIN_MM = 3.5    # keep_holes_near_top: a cut hole narrower than this is enlarged to ...
TOP_HOLE_MM = 4.0        # ... this diameter (a stem hole for twine)
TOP_HOLE_RING_MM = 2.0   # paper kept around that hole (the cut line is pushed out to leave this much)
TOP_HOLE_ZONE = 0.25     # the hole's centre must be in this top fraction of the art's height
TOP_HOLE_MIN_MM2 = 0.5   # smaller enclosed specks are not holes

PAPER_KEYS = {"labels": "labels-2x-half-letter", "cardstock": "cardstock-65lb", "vinyl": "vinyl"}

STEPS = {
    "labels": J.STICKER_STEPS,
    "cardstock": [
        "Print on letter cardstock, actual size.",
        "Load the printed sheet face up, set the panel origin at its top-left corner.",
        "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
        "Cut through the cardstock (the blade runs in the white margin around each picture).",
        "Take the pieces out.",
    ],
    "vinyl": [
        "Load the vinyl, set the panel origin at its top-left corner.",
        "Cut: the vinyl job has no marks and cuts at true size from the origin.",
        "Weed the vinyl around each shape.",
    ],
}


@dataclass
class Traced(Sticker):
    n_outer: int = 1                 # paths[:n_outer] are detached pieces, the rest holes
    art: np.ndarray = None           # bool, sticker image size: the non-background pixels
    offset: tuple = (0, 0)           # sticker (0, 0) in the resized source image, px
    scale: float = 1.0               # final px per source px
    border_px: float = 0.0
    top_hole: tuple = None           # (x, y, diameter_mm) in sticker px, when keep_holes_near_top found one


def _background(rgb):
    """Colour of the plain background: the median of the picture's edge pixels."""
    a = np.asarray(rgb)
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    return np.median(edge, axis=0).astype(np.uint8)


def segments_cross(paths):
    """Number of crossing pairs among the segments of closed paths (touching at a shared vertex of
    neighbouring segments of one path does not count)."""
    segs, owner, idx = [], [], []
    for pi, p in enumerate(paths):
        p = np.asarray(p, float)
        q = np.roll(p, -1, axis=0)
        segs.append(np.stack([p, q], axis=1))
        owner += [pi] * len(p)
        idx += list(range(len(p)))
    S = np.concatenate(segs)
    owner, idx = np.array(owner), np.array(idx)
    count = 0
    n = len(S)
    sizes = {pi: len(p) for pi, p in enumerate(paths)}
    for i in range(n):
        a, b = S[i, 0], S[i, 1]
        c, d = S[i + 1:, 0], S[i + 1:, 1]
        d1 = (b[0] - a[0]) * (c[:, 1] - a[1]) - (b[1] - a[1]) * (c[:, 0] - a[0])
        d2 = (b[0] - a[0]) * (d[:, 1] - a[1]) - (b[1] - a[1]) * (d[:, 0] - a[0])
        d3 = (d[:, 0] - c[:, 0]) * (a[1] - c[:, 1]) - (d[:, 1] - c[:, 1]) * (a[0] - c[:, 0])
        d4 = (d[:, 0] - c[:, 0]) * (b[1] - c[:, 1]) - (d[:, 1] - c[:, 1]) * (b[0] - c[:, 0])
        hit = (d1 * d2 < 0) & (d3 * d4 < 0)
        if hit.any():
            j = np.where(hit)[0] + i + 1
            same = owner[j] == owner[i]
            gap = np.abs(idx[j] - idx[i])
            adj = same & ((gap == 1) | (gap == sizes[owner[i]] - 1))
            count += int((~adj).sum())
    return count


def _simplify(c, eps):
    return cv2.approxPolyDP(c, eps, True)[:, 0, :]


def trace_image(src, width_in=WIDTH_IN, border_mm=BORDER_MM, label="", bg_tol=BG_TOL,
                close_mm=CLOSE_MM, smooth_mm=SMOOTH_MM, simplify_mm=SIMPLIFY_MM,
                hole_min_mm=HOLE_MIN_MM, hole_min_mm2=HOLE_MIN_MM2, keep_holes_near_top=False,
                top_hole_min_mm=TOP_HOLE_MIN_MM, top_hole_mm=TOP_HOLE_MM, top_hole_ring_mm=TOP_HOLE_RING_MM,
                art_mask=None):
    """src: a path or a PIL image.  Returns a Traced sticker, width_in wide before the border is added
    (the picture's width), with the outline (paths, px at 300 dpi) around the art.

    keep_holes_near_top: the small enclosed background island in the top quarter of the art (a stem or
    hanging hole) is cut as a hole too, which the size rules above would drop.  Its diameter is the
    picture's if that is at least top_hole_min_mm, else top_hole_mm; the cut line is pushed out to leave
    top_hole_ring_mm of paper round it.  Traced.top_hole = (x, y, diameter_mm) in sticker px.

    art_mask: optional array of the picture's size, non-zero where the art is (islands filled): used
    instead of the colour test, for pictures whose blank plates are the background colour."""
    im = Image.open(src) if not isinstance(src, Image.Image) else src
    if not label and not isinstance(src, Image.Image):
        label = Path(str(src)).stem
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        flat = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(flat, im)
    rgb0 = im.convert("RGB")
    bgc = _background(rgb0)
    W = max(int(round(width_in * DPI)), 8)
    scale = W / rgb0.width
    H = max(int(round(rgb0.height * scale)), 8)
    rgb0 = rgb0.resize((W, H), Image.LANCZOS)

    eps = simplify_mm * MM
    grow = border_mm * MM + eps
    pad = int(grow + odd(close_mm * MM) + 6 * smooth_mm * MM + 12)
    canvas = Image.new("RGB", (W + 2 * pad, H + 2 * pad), tuple(int(v) for v in bgc))
    canvas.paste(rgb0, (pad, pad))
    rgb = np.array(canvas)
    warnings = []

    # background = colour close to the edge colour AND joined to the picture's edge
    isbg = (np.abs(rgb.astype(np.int16) - bgc.astype(np.int16)).max(axis=2) <= bg_tol).astype(np.uint8)
    if art_mask is not None:       # the caller knows where the art is (a cream plate is not background)
        mk = Image.fromarray((np.asarray(art_mask) > 0).astype(np.uint8) * 255).resize((W, H), Image.BILINEAR)
        mc = np.zeros(isbg.shape, np.uint8)
        mc[pad:pad + H, pad:pad + W] = np.array(mk) > 127
        isbg = (mc == 0).astype(np.uint8)
    n, lab = cv2.connectedComponents(isbg, connectivity=4)
    border_labels = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    outside = np.isin(lab, list(border_labels))
    nonbg = ~outside                                  # art with every enclosed island filled
    if not nonbg.any():
        raise ValueError(f"{label}: no artwork found (is the picture all background?)")

    # real cut-outs: enclosed background wide enough and large enough
    enclosed = (isbg > 0) & ~outside
    holes = np.zeros_like(enclosed)
    if enclosed.any():
        core = cv2.morphologyEx(enclosed.astype(np.uint8), cv2.MORPH_OPEN, disk(odd(hole_min_mm * MM)))
        nh, hl, st, _ = cv2.connectedComponentsWithStats(core, connectivity=4)
        for k in range(1, nh):
            if st[k, cv2.CC_STAT_AREA] >= hole_min_mm2 * MM * MM:
                holes |= hl == k
    art = (nonbg & ~holes).astype(np.uint8)

    # a small hole near the top (stem hole): found here, cut as a circle later
    top = None
    if keep_holes_near_top:
        small = (enclosed & ~holes).astype(np.uint8)
        ys = np.where(nonbg.any(axis=1))[0]
        zone_y = ys.min() + TOP_HOLE_ZONE * (ys.max() - ys.min())
        nh, hl, st, cen = cv2.connectedComponentsWithStats(small, connectivity=4)
        cands = [k for k in range(1, nh) if st[k, cv2.CC_STAT_AREA] >= TOP_HOLE_MIN_MM2 * MM * MM
                 and cen[k][1] <= zone_y]
        if cands:
            k = max(cands, key=lambda k: st[k, cv2.CC_STAT_AREA])
            d_meas = 2 * np.sqrt(st[k, cv2.CC_STAT_AREA] / np.pi) / MM
            d = d_meas if d_meas >= top_hole_min_mm else top_hole_mm
            top = (float(cen[k][0]), float(cen[k][1]), float(d))
            if d != d_meas:
                warnings.append(f"hole near the top is {d_meas:.1f} mm wide in the picture: cut as {d:g} mm")
        else:
            warnings.append("no hole found near the top of the picture")

    # dust
    nc, cl, st, _ = cv2.connectedComponentsWithStats(art, connectivity=8)
    dust = [k for k in range(1, nc) if st[k, cv2.CC_STAT_AREA] < DUST_MM2 * MM * MM]
    if dust:
        art[np.isin(cl, dust)] = 0
        warnings.append(f"{len(dust)} speck(s) of art smaller than {DUST_MM2} mm2 ignored")
        if not art.any():
            raise ValueError(f"{label}: no artwork found")

    if top:                                   # the printed ring round the hole is cut away with it
        cv2.circle(art, (int(round(top[0])), int(round(top[1]))), int(np.ceil(top[2] / 2 * MM)), 0, -1)

    # smooth: close, round the staircase, never smaller than the art itself; then the border
    m = cv2.morphologyEx(art, cv2.MORPH_CLOSE, disk(odd(close_mm * MM)))
    if smooth_mm > 0:
        m = ((cv2.GaussianBlur(m * 255, (0, 0), smooth_mm * MM) > 127)).astype(np.uint8)
    m = m | art
    m = cv2.dilate(m, disk(odd(2 * grow)))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, disk(odd(close_mm * MM)))
    hole_poly = None
    if top:
        r_ring = int(round((top[2] / 2 + top_hole_ring_mm + simplify_mm) * MM))
        cv2.circle(m, (int(round(top[0])), int(round(top[1]))), r_ring, 1, -1)
        t = np.linspace(0, 2 * np.pi, 48, endpoint=False)
        hole_poly = np.stack([top[0] + top[2] / 2 * MM * np.cos(t), top[1] + top[2] / 2 * MM * np.sin(t)], 1)
        hole_poly = np.round(hole_poly).astype(np.int64)

    cs, hier = cv2.findContours(m * 255, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    hier = hier[0]
    outers = sorted([i for i in range(len(cs)) if hier[i][3] == -1],
                    key=lambda i: -cv2.contourArea(cs[i]))
    holes_i = [i for i in range(len(cs)) if hier[i][3] != -1
               and cv2.contourArea(cs[i]) >= hole_min_mm2 * MM * MM * 0.25]
    e = eps
    while True:
        o = [_simplify(cs[i], e) for i in outers]
        h = [_simplify(cs[i], e) for i in holes_i]
        o = [p for p in o if len(p) >= 3]
        h = [p for p in h if len(p) >= 3]
        if hole_poly is not None:
            h.append(hole_poly)
        paths = o + h
        if segments_cross(paths) == 0:
            break
        if e <= 0.5:
            raise ValueError(f"{label}: the outline crosses itself and cannot be simplified safely")
        e = max(e / 2, 0.5)
    if len(o) > 1:
        warnings.append(f"{len(o)} separate pieces: each is cut out on its own")

    # the sticker image: the picture inside the outline, transparent outside
    clip = np.zeros(m.shape, np.uint8)
    for p in o:
        cv2.fillPoly(clip, [p.astype(np.int32)], 255)
    for p in h:
        cv2.fillPoly(clip, [p.astype(np.int32)], 0)
    allp = np.concatenate(o)
    x0, y0 = allp.min(axis=0)
    x1, y1 = allp.max(axis=0) + 1
    rgba = np.dstack([rgb, clip])[y0:y1, x0:x1]
    off = np.array([x0, y0])
    sticker_paths = [p - off for p in paths]
    art_crop = (art > 0)[y0:y1, x0:x1]
    # art that was filled in (enclosed islands that are not real holes) is part of the picture too
    return Traced(Image.fromarray(rgba, "RGBA"), sticker_paths, label=label, style="trace",
                  warnings=warnings, n_outer=len(o), art=art_crop,
                  top_hole=None if top is None else (top[0] - x0, top[1] - y0, top[2]),
                  offset=(int(x0 - pad), int(y0 - pad)), scale=scale, border_px=border_mm * MM)


def outline_on_original(src, tr, out_w=None, color=(230, 0, 0), width=3):
    """The original picture with the traced cut line drawn on it (red)."""
    im = Image.open(src) if not isinstance(src, Image.Image) else src
    im = im.convert("RGB")
    k = 1.0 if out_w is None else out_w / im.width
    ss = 2
    big = im.resize((int(im.width * k) * ss, int(im.height * k) * ss), Image.LANCZOS)
    d = ImageDraw.Draw(big)
    for p in tr.paths:
        pts = [((x + tr.offset[0]) / tr.scale * k * ss, (y + tr.offset[1]) / tr.scale * k * ss)
               for x, y in p.tolist()]
        d.line(pts + [pts[0]], fill=color, width=width * ss, joint="curve")
    return big.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)


def before_after(src, tr, panel_w=512):
    """Two panels side by side: the original, then the original with the cut line."""
    im = Image.open(src).convert("RGB")
    k = panel_w / im.width
    a = im.resize((panel_w, int(im.height * k)), Image.LANCZOS)
    b = outline_on_original(src, tr, out_w=panel_w, width=2)
    out = Image.new("RGB", (2 * panel_w + 6, a.height), (200, 200, 200))
    out.paste(a, (0, 0))
    out.paste(b, (panel_w + 6, 0))
    return out


def make_project(images, copies=1, width_in=WIDTH_IN, paper="labels", border_mm=BORDER_MM,
                 name="Image stickers", slug="image-stickers", jobs_dir=None, date=None,
                 overwrite=False, blank_preview=False, log=print):
    """One project folder, one page per picture (more if the copies need more sheets)."""
    if paper not in PAPER_KEYS:
        raise ValueError(f"paper must be one of {', '.join(PAPER_KEYS)}")
    if copies < 1:
        raise ValueError("copies must be at least 1")
    if not images:
        raise ValueError("give at least one picture")
    key = PAPER_KEYS[paper]
    vinyl = paper == "vinyl"
    marks = () if vinyl else J.L.MARKS_IN
    folder = J.jobs_dir(jobs_dir) / f"{date or datetime.date.today().isoformat()}-{slug}"
    if folder.exists() and not overwrite:
        raise FileExistsError(f"{folder} exists (use --overwrite, or --slug for a new job)")
    pages, used = [], set()
    for src in images:
        stem = J.slugify(str(src).rsplit("/", 1)[-1].rsplit(".", 1)[0])
        tr = trace_image(str(src), width_in, border_mm, label=stem)
        for w in tr.warnings:
            log(f"WARNING {stem}: {w}")
        sheets = nest.pack([tr] * copies, marks=marks, seam=paper == "labels")
        base, n = stem, 2
        while stem in used:
            stem, n = f"{base}-{n}", n + 1
        used.add(stem)
        for k, placed in enumerate(sheets):
            pid = stem if len(sheets) == 1 else f"{stem}-{k + 1}"
            title = stem if len(sheets) == 1 else f"{stem} {k + 1}/{len(sheets)}"
            pages.append((pid, title, placed,
                          f"{len(placed)} cop{'y' if len(placed) == 1 else 'ies'}, "
                          f"{width_in:g} in wide, {border_mm:g} mm margin"))
    if folder.exists():
        shutil.rmtree(folder)
    job = J.write_project(folder, name, pages, created=datetime.datetime.now().replace(microsecond=0),
                          description=f"{len(images)} picture(s) traced into print-and-cut stickers: "
                                      "pick a page, print it, cut it.",
                          blank_preview=blank_preview, steps=STEPS[paper], paper=key)
    log(f"{folder}  ({len(job['pages'])} pages)")
    return folder
