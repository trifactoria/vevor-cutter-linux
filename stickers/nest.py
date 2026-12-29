"""Nest stickers on letter pages by their real outline.

Works on a coarse grid (G px per cell). A sticker's footprint is every cell
its filled outline touches, so it is never smaller than the sticker, and
stickers are kept apart by growing each footprint by GAP_CELLS. The page
margin, the seam band and the crosshair keep-outs are blocked the same way.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from . import layout as L

G = 6                     # px per grid cell (50 cells per inch)
GAP_CELLS = 3             # footprints grow by this much: >= 0.06 in between cut lines


class TooBig(ValueError):
    pass


@dataclass
class Placed:
    sticker: object
    x: int                # page px of the sticker's top-left
    y: int


def _pool(mask):
    """Cell grid: a cell is set if any px in it is."""
    h, w = mask.shape
    ph, pw = -h % G, -w % G
    if ph or pw:
        mask = np.pad(mask, ((0, ph), (0, pw)))
    hh, ww = mask.shape
    return mask.reshape(hh // G, G, ww // G, G).max(axis=(1, 3)).astype(np.uint8)


def blocked_cells(marks=L.MARKS_IN, seam=True):
    """Cells a cut path must not touch: margins, seam band (label sheets), mark keep-outs."""
    f = np.zeros((L.H, L.W), np.uint8)
    m = int(round(L.MARGIN_IN * L.DPI)) + 2
    f[:m] = 1
    f[L.H - m:] = 1
    f[:, :m] = 1
    f[:, L.W - m:] = 1
    if seam:
        sm = int(round(L.SEAM_IN * L.DPI))
        s = int(round(L.SEAM_CLEAR_IN * L.DPI)) + 2
        f[sm - s:sm + s + 1, :] = 1
    for mx, my in marks:
        cv2.circle(f, (int(round(mx * L.DPI)), int(round(my * L.DPI))),
                   int(round(L.MARK_CLEAR_IN * L.DPI)) + 2, 1, -1)
    return _pool(f)


def footprint(sticker):
    f = np.zeros((sticker.height, sticker.width), np.uint8)
    # a sticker made of several detached pieces lists them first (n_outer)
    for o in sticker.paths[:getattr(sticker, "n_outer", 1)]:
        cv2.fillPoly(f, [o.astype(np.int32)], 1)
        cv2.polylines(f, [o.astype(np.int32)], True, 1, 3)
    return _pool(f)


def pack(stickers, marks=L.MARKS_IN, seam=True):
    """First-fit, biggest first, top to bottom; returns a list of pages (lists of Placed)."""
    base = blocked_cells(marks, seam)
    gh, gw = base.shape
    grow = np.ones((2 * GAP_CELLS + 1,) * 2, np.uint8)
    order = sorted(range(len(stickers)), key=lambda i: -(stickers[i].width * stickers[i].height))
    pages, occs = [], []
    for i in order:
        st = stickers[i]
        fp = footprint(st)
        fh, fw = fp.shape
        fpf = fp.astype(np.float32)
        spot = None
        for pi, occ in enumerate(occs + [base.copy()]):
            if fh > gh or fw > gw:
                break
            bad = cv2.filter2D(occ.astype(np.float32), -1, fpf, anchor=(0, 0),
                               borderType=cv2.BORDER_CONSTANT)[:gh - fh + 1, :gw - fw + 1]
            ys, xs = np.where(bad < 0.5)
            if len(ys):
                k = np.lexsort((xs, ys))[0]
                spot = (pi, int(ys[k]), int(xs[k]))
                break
        if spot is None:
            raise TooBig(f"{st.label or st.style} ({st.width / L.DPI:.2f} x {st.height / L.DPI:.2f} in) "
                         "does not fit on an empty page: make it smaller")
        pi, y, x = spot
        if pi == len(occs):
            occs.append(base.copy())
            pages.append([])
        big = cv2.dilate(np.pad(fp, GAP_CELLS), grow)
        y0, x0 = max(y - GAP_CELLS, 0), max(x - GAP_CELLS, 0)
        y1, x1 = min(y + fh + GAP_CELLS, gh), min(x + fw + GAP_CELLS, gw)
        by, bx = y0 - (y - GAP_CELLS), x0 - (x - GAP_CELLS)
        occs[pi][y0:y1, x0:x1] |= big[by:by + (y1 - y0), bx:bx + (x1 - x0)]
        pages[pi].append(Placed(st, x * G, y * G))
    return pages
