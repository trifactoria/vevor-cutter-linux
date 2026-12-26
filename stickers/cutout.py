"""Background removal: photo to a tight RGBA PNG (rembg needed, imported lazily)."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .geometry import crop_content

CLOSEUP_FRACTION = 0.85


def cutout_image(photo, remove):
    """photo: PIL image. remove(image) -> RGBA image with the background gone.

    Returns (cropped RGBA, fraction of the frame that is opaque).
    """
    im = ImageOps.exif_transpose(photo).convert("RGB")
    out = remove(im).convert("RGBA")
    alpha = np.array(out.getchannel("A"))
    frac = float((alpha > 127).mean())
    return crop_content(out), frac


def make_remover(model):
    from rembg import new_session, remove      # needs `uv run --with 'rembg[cpu]'`
    session = new_session(model)
    return lambda im: remove(im, session=session)


def run(photos, out_dir, model="birefnet-general", remover=None, log=print):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    remover = remover or make_remover(model)
    written = []
    for p in photos:
        p = Path(p)
        cut, frac = cutout_image(Image.open(p), remover)
        dest = out_dir / (p.stem + ".png")
        cut.save(dest)
        written.append(dest)
        log(f"{p.name} -> {dest}  ({cut.width} x {cut.height} px, {frac:.0%} of the frame)")
        if frac > CLOSEUP_FRACTION:
            log(f"  WARNING: the cutout covers {frac:.0%} of the frame (a close-up?). "
                f"A cutout needs background to cut out; use style 'oval' on the photo {p.name} instead.")
    return written
