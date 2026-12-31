"""Split a sheet of black designs into numbered designs, and draw the contact sheet.

A design is a cluster of ink: the ink mask is dilated by the merge distance, connected clusters of that are
the designs, clusters smaller than the speck size are noise and dropped.  Numbers run in reading order
(rows top to bottom, left to right inside a row).  Everything here is in source pixels.
"""
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

MERGE_FRAC = 0.008        # default merge distance: this fraction of the sheet's longer side (>= 2 px)
SPECK_FRAC = 0.02         # a cluster whose longer side is under this fraction of the sheet's longer side is a speck
INK_LEVEL = 128           # grey level below which a pixel is ink (after flattening alpha on white)


@dataclass
class Design:
    number: int
    box: tuple            # x0, y0, x1, y1 in the source, exclusive end
    area: int             # ink pixels

    @property
    def w(self):
        return self.box[2] - self.box[0]

    @property
    def h(self):
        return self.box[3] - self.box[1]


def load_gray(src):
    """src: a path or a PIL image -> uint8 grey array, white behind any transparency."""
    im = Image.open(src) if not isinstance(src, Image.Image) else src
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        flat = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(flat, im)
    return np.asarray(im.convert("L"))


def ink_mask(gray, level=INK_LEVEL):
    """1 where the sheet is ink (dark).  A sheet that is mostly dark (white shapes on black) is a mistake the
    caller should hear about: the ink fraction is returned by `ink_fraction`."""
    return (gray < level).astype(np.uint8)


def ink_fraction(gray, level=INK_LEVEL):
    return float((gray < level).mean())


def _reading_order(boxes):
    """Indices of boxes in reading order: rows by vertical centre (a row = within half the median height)."""
    if not boxes:
        return []
    cy = [(b[1] + b[3]) / 2 for b in boxes]
    hs = sorted(b[3] - b[1] for b in boxes)
    tol = hs[len(hs) // 2] * 0.5
    order = sorted(range(len(boxes)), key=lambda i: cy[i])
    rows, cur = [], [order[0]]
    for i in order[1:]:
        if abs(cy[i] - np.mean([cy[j] for j in cur])) <= tol:
            cur.append(i)
        else:
            rows.append(cur)
            cur = [i]
    rows.append(cur)
    out = []
    for r in rows:
        out += sorted(r, key=lambda i: boxes[i][0])
    return out


def split_designs(gray, merge_px=None, speck_frac=SPECK_FRAC, level=INK_LEVEL):
    """The designs on the sheet, numbered from 1 in reading order: [Design]."""
    ink = ink_mask(gray, level)
    h, w = ink.shape
    big = max(h, w)
    merge = max(2, int(round(MERGE_FRAC * big))) if merge_px is None else int(merge_px)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * merge + 1, 2 * merge + 1))
    grown = cv2.dilate(ink, k) if merge > 0 else ink
    n, lab, stats, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
    found = []
    for i in range(1, n):
        x, y, bw, bh, _ = stats[i]
        # the box of the ink itself, not of its merge halo
        ys, xs = np.nonzero((lab[y:y + bh, x:x + bw] == i) & (ink[y:y + bh, x:x + bw] > 0))
        if len(xs) == 0:
            continue
        box = (int(x + xs.min()), int(y + ys.min()), int(x + xs.max()) + 1, int(y + ys.max()) + 1)
        found.append([box, int(len(xs))])
    # a piece lying inside another piece's box (the dot in the middle of a ring) belongs to it
    found.sort(key=lambda f: -(f[0][2] - f[0][0]) * (f[0][3] - f[0][1]))
    kept = []
    for box, area in found:
        for k in kept:
            kb = k[0]
            if kb[0] <= box[0] and kb[1] <= box[1] and kb[2] >= box[2] and kb[3] >= box[3]:
                k[1] += area
                break
        else:
            kept.append([box, area])
    found = [(b, a) for b, a in kept if max(b[2] - b[0], b[3] - b[1]) >= speck_frac * big]
    order = _reading_order([b for b, _ in found])
    return [Design(n + 1, found[i][0], found[i][1]) for n, i in enumerate(order)]


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                      # Pillow before 10.1: a fixed small font
        return ImageFont.load_default()


def contact_sheet(gray, designs, picked=None, max_side=1800):
    """The sheet with a coloured box and a big number on every design (the chosen ones in green, the rest in
    orange when `picked` is given).  Returns a PIL image."""
    im = Image.fromarray(gray).convert("RGB")
    scale = min(1.0, max_side / max(im.size))
    if scale < 1:
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    size = max(14, round(min(im.size) / 28))
    f = _font(size)
    for ds in designs:
        on = picked is None or ds.number in picked
        col = (0, 150, 70) if on else (200, 200, 200)
        x0, y0, x1, y1 = (round(v * scale) for v in ds.box)
        pad = 3
        d.rectangle([x0 - pad, y0 - pad, x1 + pad, y1 + pad], outline=col, width=2)
        txt = str(ds.number)
        tb = d.textbbox((0, 0), txt, font=f)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        bx, by = x0 - pad, max(0, y0 - pad - th - 8)
        d.rectangle([bx, by, bx + tw + 8, by + th + 8], fill=col)
        d.text((bx + 4 - tb[0], by + 4 - tb[1]), txt, fill="white", font=f)
    return im
