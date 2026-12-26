"""Sticker styles: plain, oval, climb, corner."""
import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .geometry import (ALPHA_ON, alpha_mask, crop_content, finish, margin_px,
                       new_canvas)
from .layout import DPI, MM

BIG = 10 ** 6


def _need_alpha(im, what):
    if im.mode != "RGBA" or np.array(im.getchannel("A")).min() > 250:
        raise ValueError(f"{what} needs a cutout with a transparent background "
                         "(run `vevor-stickers cutout` first), or use style 'oval' for a photo")


def _size(im, height_in, width_in, max_w_in):
    if height_in is None and width_in is None:
        raise ValueError("give height_in (or width_in)")
    if height_in is not None:
        h = int(round(height_in * DPI))
        w = int(round(im.width * h / im.height))
    else:
        w = int(round(width_in * DPI))
        h = int(round(im.height * w / im.width))
    if max_w_in and w > max_w_in * DPI:
        h = int(round(h * max_w_in * DPI / w))
        w = int(round(max_w_in * DPI))
    return max(w, 1), max(h, 1)


def plain(im, height_in=None, width_in=None, max_w_in=3.6, border_in=0.07, label="", **outline):
    """The cutout with a white border and a smooth outline."""
    _need_alpha(im, "style 'plain'")
    im = crop_content(im.convert("RGBA"))
    w, h = _size(im, height_in, width_in, max_w_in)
    im = im.resize((w, h), Image.LANCZOS)
    pad = int(round(border_in * DPI))
    m = margin_px(pad)
    big = new_canvas(w, h, m)
    big.paste(im, (m, m), im)
    return finish(big, alpha_mask(big), pad, label=label, style="plain", **outline)


def oval(im, box=(0.0, 0.0, 1.0, 1.0), height_in=None, width_in=None, max_w_in=3.6,
         border_in=0.07, label="", **outline):
    """An oval crop of a photo region (box = x0, y0, x1, y1 as fractions)."""
    im = im.convert("RGBA")
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError(f"box {list(box)} must be fractions with x0<x1, y0<y1 inside 0..1")
    w0, h0 = im.size
    im = im.crop((int(x0 * w0), int(y0 * h0), int(x1 * w0), int(y1 * h0)))
    w, h = _size(im, height_in, width_in, max_w_in)
    im = im.resize((w, h), Image.LANCZOS)
    ss = 4                                           # supersampled mask: smooth edge
    big_m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(big_m).ellipse([0, 0, w * ss - 1, h * ss - 1], fill=255)
    im.putalpha(big_m.resize((w, h), Image.LANCZOS))
    pad = int(round(border_in * DPI))
    m = margin_px(pad)
    big = new_canvas(w, h, m)
    big.paste(im, (m, m), im)
    return finish(big, alpha_mask(big), pad, label=label, style="oval", **outline)


def _first_x(alpha):
    """Per row, the first and last art column (BIG / -1 for empty rows)."""
    first = np.full(alpha.shape[0], BIG)
    last = np.full(alpha.shape[0], -1)
    for y, row in enumerate(alpha):
        xs = np.flatnonzero(row)
        if len(xs):
            first[y], last[y] = xs[0], xs[-1]
    return first, last


def _median_x(first, rows, what):
    v = [first[y] for y in rows if first[y] < BIG]
    if not v:
        raise ValueError(f"climb: no art in the {what} rows; set {what}_rows or {what}_x")
    return float(np.median(v))


def climb(im, rod_mm, border_in=0.07, knuckle_gap_mm=3.0, feet_loop_mm=4.0, wrap_extra_mm=0.5,
          hand_rows=(0.08, 0.25), feet_rows=(0.70, 0.90), hand_x=None, feet_x=None,
          hand_bridge=None, feet_y=None, hand_tol=0.25, hand_max=0.4, feet_tol=0.08,
          feet_min=0.6, side="left", label="", **outline):
    """Two mirrored copies of a climbing figure that wrap round a rod.

    The cutout shows the figure holding a pole on one side (side = "left" or
    "right"). Hands are on the pole edge in the hand rows, feet in the feet
    rows; the distance between those two edges is the visible half of the pole.
    Each copy is scaled so that this is half the rod's circumference (less half
    the knuckle gap), the mirrored copy goes on the other side of the band, and
    the two are joined across the hands and by a thin loop at the feet. What is
    between them is cut out as a hole.

    Detection (tuned on one photo, so every part can be overridden; all are
    fractions of the cutout's height, x ones of its width):
      hand_rows, feet_rows  rows used to find the pole edge at the hands / feet
      hand_x, feet_x        the pole edge x itself
      hand_bridge           (y0, y1) rows joined across at the hands
      feet_y                centre row of the feet loop
    """
    _need_alpha(im, "style 'climb'")
    if rod_mm <= 0:
        raise ValueError("rod_mm must be positive")
    src = crop_content(im.convert("RGBA"))
    if side == "right":
        src = ImageOps.mirror(src)
    elif side != "left":
        raise ValueError("side must be 'left' or 'right'")
    A = np.array(src.getchannel("A")) > ALPHA_ON
    h0, w0 = A.shape
    first, _ = _first_x(A)
    rng = lambda ab: range(int(ab[0] * h0), max(int(ab[1] * h0), int(ab[0] * h0) + 1))
    hx = hand_x * w0 if hand_x is not None else _median_x(first, rng(hand_rows), "hand")
    fx = feet_x * w0 if feet_x is not None else _median_x(first, rng(feet_rows), "feet")
    D0 = fx - hx                                       # pole width in source px
    if D0 <= 0:
        raise ValueError(f"climb: feet edge ({fx:.0f}px) is not right of the hand edge ({hx:.0f}px); "
                         "set hand_x / feet_x, or side")
    pad = int(round(border_in * DPI))
    circ = math.pi * rod_mm
    s = ((circ + wrap_extra_mm - knuckle_gap_mm) / 2 * MM) / D0
    h, w = int(h0 * s), int(w0 * s)
    r = src.resize((w, h), Image.LANCZOS)
    l = ImageOps.mirror(r)
    ra = np.array(r.getchannel("A")) > ALPHA_ON
    mrow, _ = _first_x(ra)
    L = int(circ * MM + wrap_extra_mm * MM)            # band between the feet lines
    f = int(fx * s)                                    # feet line in the right copy
    m = margin_px(pad)
    big = new_canvas(2 * (w - f) + L, h, m)
    bl = m + (w - f)
    br = bl + L
    xr = bl + L - f
    big.paste(l, (m, m), l)
    big.paste(r, (xr, m), r)
    mask = alpha_mask(big)

    def bridge(y0, y1):
        y0, y1 = max(int(y0), 0), min(int(y1), h - 1)
        cv2.rectangle(mask, (bl - pad, m + y0), (br + pad, m + y1), 255, -1)

    if hand_bridge is not None:
        bridge(hand_bridge[0] * h, hand_bridge[1] * h)
    else:
        hr = [y for y in range(h) if y < hand_max * h and mrow[y] < hx * s + hand_tol * D0 * s]
        if not hr:
            raise ValueError("climb: no hand rows found; set hand_bridge or hand_x")
        bridge(min(hr), max(hr))
    if feet_y is not None:
        fc = feet_y * h
    else:
        fr = [y for y in range(int(feet_min * h), h) if mrow[y] < f + feet_tol * D0 * s]
        if not fr:
            raise ValueError("climb: no feet rows found; set feet_y or feet_x")
        fc = float(np.median(fr))
    half = feet_loop_mm / 2 * MM
    bridge(fc - half, fc + half)
    st = finish(big, mask, pad, label=label, style="climb", **outline)
    if len(st.paths) < 2:
        st.warnings.append("no hole between hands and feet: check hand_bridge / feet_y")
    return st


def corner(im, height_in=None, width_in=None, border_in=0.07, fold_mm=4.0, fold_zone=0.06,
           back="right", max_w_in=None, label="", **outline):
    """Two mirrored copies back to back, joined by a fold strip, to wrap a corner.

    The cutout has its hands on one side and its back on the other (back =
    "right" or "left"). Where the back is within fold_zone (fraction of the
    width) of its furthest point, the two copies are joined across a fold_mm gap.
    """
    _need_alpha(im, "style 'corner'")
    src = crop_content(im.convert("RGBA"))
    if back == "left":
        src = ImageOps.mirror(src)
    elif back != "right":
        raise ValueError("back must be 'left' or 'right'")
    w, h = _size(src, height_in, width_in, max_w_in)
    r = src.resize((w, h), Image.LANCZOS)
    l = ImageOps.mirror(r)
    ra = np.array(r.getchannel("A")) > ALPHA_ON
    _, last = _first_x(ra)
    maxx = int(last.max())
    pad = int(round(border_in * DPI))
    m = margin_px(pad)
    gap = int(round(fold_mm * MM))
    big = new_canvas(2 * (maxx + 1) + gap, h, m)
    xl = m + maxx + 1 + gap                            # inner edge of the mirrored copy
    big.paste(r, (m, m), r)
    big.paste(l, (xl - (w - 1 - maxx), m), l)
    mask = alpha_mask(big)
    for yy in range(h):
        if last[yy] >= maxx - fold_zone * w:           # rows where the back is near the fold
            cv2.line(mask, (m + int(last[yy]), m + yy), (xl + (maxx - int(last[yy])), m + yy), 255, 1)
    outline.setdefault("min_hole_mm2", 1e9)            # the gap between the backs is part of the sticker
    return finish(big, mask, pad, label=label, style="corner", **outline)


STYLES = {
    "plain": plain,
    "oval": oval,
    "climb": climb,
    "corner": corner,
}
