"""Pictures: a traced design with its ties highlighted, and fills for the job preview."""
import numpy as np
from PIL import Image, ImageDraw

from . import ties as TI

CUTOUT = (60, 60, 70)          # paint goes through
FILM = (255, 255, 255)
ISLAND = (255, 244, 200)       # film that needs ties
RED = (230, 0, 0)
GREEN = (0, 170, 70)


def depth_color(depth):
    return (CUTOUT, FILM)[depth % 2]


def fill_polygons(draw, paths, tx, depth_colors=(CUTOUT, FILM), outline=None, depths=None):
    """Fill closed paths with even-odd nesting: shapes dark, holes light, shapes inside holes dark again.
    tx maps (x, y) mm -> pixel."""
    depth = depths if depths is not None else TI.nesting_depth(paths)
    for i in sorted(range(len(paths)), key=lambda i: depth[i]):
        pts = [tx(p) for p in paths[i]]
        draw.polygon(pts, fill=depth_colors[depth[i] % 2], outline=outline)
    return depth


def design_picture(st, px_per_mm=6.0, title=None):
    """A Stencil as a picture: cut-out area dark, film white, island film cream, cut lines red, ties as green
    strips with a green ring round each."""
    W, H = round(st.size[0] * px_per_mm), round(st.size[1] * px_per_mm)
    k = px_per_mm
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    tx = lambda p: (p[0] * k, p[1] * k)
    depth = fill_polygons(d, st.paths, tx) if not st.depth else st.depth
    if st.depth:
        fill_polygons(d, st.paths, tx, depths=depth)
    for p, dp in zip(st.paths, depth):
        pts = [tx(q) for q in p]
        d.line(pts + [pts[0]], fill=RED, width=1)
    for t in st.ties:
        quad = [tx(c) for c in t.corners()]
        d.polygon(quad, fill=(255, 255, 255), outline=GREEN)
        cx, cy = tx(t.centre())
        r = max(10.0, 2.2 * t.width * k)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=GREEN, width=3)
    if title:
        d.rectangle([0, 0, 8 + 7 * len(title), 20], fill=(255, 255, 255))
        d.text((4, 4), title, fill=(0, 0, 0))
    return im
