"""Sticker data and the cut-outline pipeline (everything in px at 300 dpi)."""
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

from .layout import DPI, MM

ALPHA_ON = 100          # alpha above this counts as art


def odd(n):
    n = int(round(n))
    return max(n + 1 if n % 2 == 0 else n, 1)


def disk(d):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))


@dataclass
class Sticker:
    image: Image.Image                 # RGBA, exactly the outline's bounding box
    paths: list                        # closed paths, (N, 2) int arrays; outer first, then holes
    label: str = ""
    style: str = ""
    warnings: list = field(default_factory=list)

    @property
    def width(self):
        return self.image.width

    @property
    def height(self):
        return self.image.height

    @property
    def outer(self):
        return self.paths[0]

    def size_in(self):
        return self.width / DPI, self.height / DPI


def crop_content(im, thresh=10):
    """Crop an RGBA image to where alpha is above thresh."""
    a = np.array(im.getchannel("A")) > thresh
    if not a.any():
        raise ValueError("image has no visible content (alpha is empty)")
    ys, xs = np.where(a)
    return im.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))


def margin_px(pad_px, close_mm=3.4, min_feature_mm=1.5):
    """Transparent margin a canvas needs so dilate, close and open don't hit its edge."""
    return pad_px + odd(close_mm * MM) + odd(min_feature_mm * MM) + 8


def alpha_mask(im):
    return (np.array(im.getchannel("A")) > ALPHA_ON).astype(np.uint8) * 255


def finish(big, mask, pad_px, label="", style="", close_mm=3.4, min_feature_mm=1.5,
           min_hole_mm2=20.0, smooth_mm=0.3, simplify_px=1.0):
    """Turn art plus a solid mask into a Sticker with a cut outline.

    big      RGBA canvas with margin_px() of empty space around the art
    mask     uint8 0/255, same size: the art, plus anything that joins it
    pad_px   white border to add around the mask

    The outline is the mask grown by the border, opened (nothing narrower than
    min_feature_mm is left, so no spikes that tear), closed (bays narrower
    than close_mm fill in), then smoothed. Only the largest piece is kept,
    plus its holes that are at least min_hole_mm2 (those are cut as inner paths).
    """
    m = cv2.dilate(mask, disk(2 * pad_px + 1))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, disk(odd(min_feature_mm * MM)))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, disk(odd(close_mm * MM)))
    if smooth_mm > 0:
        m = (cv2.GaussianBlur(m, (0, 0), smooth_mm * MM) > 127).astype(np.uint8) * 255
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        raise ValueError(f"{label or style}: nothing left after outlining (shape too small?)")
    hier = hier[0]
    outers = [i for i in range(len(cs)) if hier[i][3] == -1]
    top = max(outers, key=lambda i: cv2.contourArea(cs[i]))
    warnings = []
    if len(outers) > 1:
        warnings.append(f"{len(outers) - 1} detached piece(s) dropped (only the largest is kept)")
    holes = [i for i in range(len(cs)) if hier[i][3] == top
             and cv2.contourArea(cs[i]) >= min_hole_mm2 * MM * MM]

    def simp(c):
        return cv2.approxPolyDP(c, simplify_px, True)[:, 0, :]

    outer = simp(cs[top])
    hole_paths = [simp(cs[i]) for i in holes]
    x, y, bw, bh = cv2.boundingRect(cs[top])
    clip = np.zeros(m.shape, np.uint8)
    cv2.fillPoly(clip, [outer.astype(np.int32)], 255)
    for hp in hole_paths:
        cv2.fillPoly(clip, [hp.astype(np.int32)], 0)
    art = np.array(big)
    art[:, :, 3] = (art[:, :, 3].astype(np.uint16) * (clip > 0)).astype(np.uint8)
    img = Image.fromarray(art, "RGBA").crop((x, y, x + bw, y + bh))
    off = np.array([x, y])
    paths = [outer - off] + [hp - off for hp in hole_paths]
    return Sticker(img, paths, label=label, style=style, warnings=warnings)


def new_canvas(w, h, margin):
    return Image.new("RGBA", (w + 2 * margin, h + 2 * margin), (0, 0, 0, 0))
