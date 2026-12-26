"""Nest stickers by their outline on a grid (first fit, top to bottom)."""

import cv2
import numpy as np

from .common import MARKS_IN, MARK_CLEAR_IN


def allowed_grid(page_w, page_h, region_in, dpi, cell, keep_out=()):
    """1 where a sticker may go: inside region_in (x0, y0, x1, y1 in), away
    from the marks and from keep_out boxes (inches)."""
    gw, gh = page_w // cell, page_h // cell
    g = np.zeros((gh, gw), np.uint8)
    x0, y0, x1, y1 = [int(round(v * dpi / cell)) for v in region_in]
    g[y0:y1, x0:x1] = 1
    for mx, my in MARKS_IN:
        cv2.circle(g, (int(mx * dpi / cell), int(my * dpi / cell)), int(MARK_CLEAR_IN * dpi / cell) + 1, 0, -1)
    for bx0, by0, bx1, by1 in keep_out:
        g[int(by0 * dpi / cell):int(by1 * dpi / cell) + 1, int(bx0 * dpi / cell):int(bx1 * dpi / cell) + 1] = 0
    return g


def pack(items, allowed, cell, gap_cells=1):
    """items: [(rgba, outline_px)].  Returns [(index, x_px, y_px)] for the
    items that fit, biggest first."""
    gh, gw = allowed.shape
    occ = (1 - allowed).astype(np.uint8)
    order = sorted(range(len(items)), key=lambda i: -(items[i][0].width * items[i][0].height))
    placed = []
    for i in order:
        im, pts = items[i]
        f = np.zeros((im.height // cell + 2 * gap_cells + 2, im.width // cell + 2 * gap_cells + 2), np.uint8)
        poly = (np.array(pts) / cell).astype(np.int32) + gap_cells + 1
        cv2.fillPoly(f, [poly], 1)
        f = cv2.dilate(f, np.ones((2 * gap_cells + 1, 2 * gap_cells + 1), np.uint8))
        fh, fw = f.shape
        if fh > gh or fw > gw:
            continue
        bad = cv2.filter2D(occ.astype(np.float32), -1, f.astype(np.float32), anchor=(0, 0),
                           borderType=cv2.BORDER_CONSTANT)
        bad[gh - fh + 1:, :] = 1
        bad[:, gw - fw + 1:] = 1
        ys, xs = np.where(bad < 0.5)
        if not len(ys):
            continue
        k = np.lexsort((xs, ys))[0]
        y, x = int(ys[k]), int(xs[k])
        occ[y:y + fh, x:x + fw] |= f
        placed.append((i, (x + gap_cells + 1) * cell, (y + gap_cells + 1) * cell))
    return placed
