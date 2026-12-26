"""Photo cutouts: load, crop, scale, mirror, sticker border and outline.

Photos are only cropped, scaled and mirrored here.  The image set maps
roles (person_reach, butterfly_blue, ...) to files; the file list lives outside the
repo (~/.config/vevor-crafts/images.json or --images), or the synthetic set
(crafts/synth.py) stands in for it.
"""

import json
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

ROLES = {
    # people
    "person_reach": "reaching to a butterfly (facing left)",
    "person_reach2": "reaching to a butterfly, second photo (facing left)",
    "person_crouch": "crouching",
    "person_beam": "on a balance beam",
    "person_jump": "jumping",
    "person_slide": "sliding",
    "person_climb": "climbing",
    "person_face": "face close-up (oval crop)",
    # butterflies
    "butterfly_open": "butterfly, wings open (e.g. a swallowtail)",
    "butterfly_side": "butterfly, side view",
    "butterfly_side2": "butterfly, side view 2",
    "butterfly_owl": "brown butterfly (e.g. an owl butterfly)",
    "butterfly_owl2": "brown butterfly 2",
    "butterfly_blue": "blue butterfly (e.g. a blue morpho)",
}


def config_path():
    base = os.environ.get("VEVOR_CRAFTS_CONFIG_DIR") or (Path.home() / ".config" / "vevor-crafts")
    return Path(base) / "images.json"


def crop_alpha(im):
    im = im.convert("RGBA")
    box = im.getchannel("A").point(lambda a: 255 if a > 20 else 0).getbbox()
    return im.crop(box) if box else im


def load_cutout(path):
    return crop_alpha(ImageOps.exif_transpose(Image.open(path)))


def oval_crop(path, box):
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    w, h = im.size
    im = im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse([0, 0, im.width - 1, im.height - 1], fill=255)
    im.putalpha(m)
    return im


class ImageSet:
    """role -> RGBA cutout (cropped to its alpha), loaded on first use."""

    def __init__(self, loaders, synthetic=False):
        self._loaders = loaders
        self._cache = {}
        self.synthetic = synthetic

    def __getitem__(self, role):
        if role not in self._cache:
            if role not in self._loaders:
                raise KeyError(f"image role {role!r} is not in the image set")
            self._cache[role] = crop_alpha(self._loaders[role]())
        return self._cache[role]

    def roles(self):
        return sorted(self._loaders)

    @classmethod
    def from_config(cls, path=None):
        path = Path(path) if path else config_path()
        spec = json.loads(Path(path).read_text())
        loaders = {}
        for role, v in spec.items():
            if role.startswith("_"):
                continue
            if isinstance(v, str):
                p = os.path.expanduser(v)
                loaders[role] = (lambda p=p: load_cutout(p))
            else:
                p = os.path.expanduser(v["path"])
                if "oval" in v:
                    loaders[role] = (lambda p=p, b=v["oval"]: oval_crop(p, b))
                else:
                    loaders[role] = (lambda p=p: load_cutout(p))
                if v.get("mirror"):
                    f = loaders[role]
                    loaders[role] = (lambda f=f: ImageOps.mirror(f()))
        return cls(loaders)

    @classmethod
    def synthetic_set(cls):
        from . import synth
        return cls({r: (lambda r=r: synth.make(r)) for r in ROLES}, synthetic=True)


# ---------------------------------------------------------------- sizing

def scale_to(im, w_px=None, h_px=None):
    """Scale keeping the aspect: to height h, or width w, or to fit both."""
    sw = w_px / im.width if w_px else None
    sh = h_px / im.height if h_px else None
    s = min(x for x in (sw, sh) if x is not None)
    return im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)


def alpha_mask(im, thresh=110):
    return (np.array(im.getchannel("A")) > thresh).astype(np.uint8) * 255


def border_mask(mask, pad_px, close_px=None):
    """Dilate by pad_px and close small gaps (sticker border)."""
    k = 2 * pad_px + 1
    m = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    c = close_px or max(5, pad_px * 2 + 1) | 1
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
    return m


def largest_filled(mask):
    """Keep only the largest outer contour, filled (holes closed)."""
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = np.zeros_like(mask)
    if cs:
        cv2.drawContours(out, [max(cs, key=cv2.contourArea)], -1, 255, thickness=-1)
    return out


def outline(mask, eps_px=1.5):
    """Outer contour of a binary mask as [(x, y), ...] in pixels (closed)."""
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs:
        return []
    c = cv2.approxPolyDP(max(cs, key=cv2.contourArea), eps_px, True)[:, 0, :]
    return [(float(x), float(y)) for x, y in c]


def sticker(im, pad_px, margin_px=None):
    """Image with a white border of pad_px around its alpha shape.
    Returns (rgba, closed outline in px of that image)."""
    m = margin_px or 3 * pad_px
    big = Image.new("RGBA", (im.width + 2 * m, im.height + 2 * m), (0, 0, 0, 0))
    big.alpha_composite(im, (m, m))
    mask = largest_filled(border_mask(alpha_mask(big), pad_px, close_px=max(15, 4 * pad_px + 1)))
    out = Image.new("RGBA", big.size, (0, 0, 0, 0))
    white = Image.new("RGBA", big.size, (255, 255, 255, 255))
    mimg = Image.fromarray(mask)
    out.paste(white, (0, 0), mimg)
    out.alpha_composite(big)
    out.putalpha(mimg)
    pts = outline(mask)
    box = mimg.getbbox()
    out = out.crop(box)
    pts = [(x - box[0], y - box[1]) for x, y in pts]
    return out, pts
