"""A printed pattern for the outside of the 3D paper letters (`vevor-crafts letters --pattern IMAGE`).

One picture is tiled over the whole word as if it were one printed sheet.  The tiling is mirrored
(every second tile flipped, left-right and up-down), so the seams between tiles never show.  The
coordinates are word inches (x along the baseline from the first letter's pen position, y up from the
baseline): every letter, face and wall samples the same plane, so the pattern flows from one letter to
the next.

  front face   the pattern at the face's own word position
  back face    the same plane seen from behind: the mirror image of the front print
  wall strip   continues over the front edge: the point at arc length s and depth z sits at
               edge point(s) + outward normal * z, so the strip carries on from the front face
  glue tabs and ribs  not painted here (the hatched glue shading stays visible, ribs stay plain)

Only the print changes; the cut paths are never touched.
"""
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .letterparts import TAB_IN       # the wall's front glue tab depth

MIN_DPI = 150                  # warn when the picture is spread thinner than this
DEFAULT_SCALE_IN = 3.0         # inches per picture (its width)
CREAM = (255, 250, 236)        # halo behind small labels


class PatternError(ValueError):
    pass


class Pattern:
    def __init__(self, image, scale_in=DEFAULT_SCALE_IN):
        if not 0.5 <= scale_in <= 12:
            raise PatternError("--pattern-scale: 0.5 to 12 inches per picture")
        self.path = None
        if not isinstance(image, Image.Image):
            self.path = Path(image)
            try:
                image = Image.open(self.path)
                image.load()
            except (OSError, ValueError) as e:
                raise PatternError(f"--pattern {self.path}: {e}")
        if image.mode in ("RGBA", "LA", "P"):
            im = image.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            image = Image.alpha_composite(bg, im)
        self.image = image.convert("RGB")
        self.scale_in = float(scale_in)
        self.native_dpi = self.image.width / self.scale_in
        self.warnings = []
        if self.native_dpi < MIN_DPI:
            self.warnings.append(
                f"pattern: the picture is {self.image.width} px for {self.scale_in:g} in = "
                f"{self.native_dpi:.0f} dpi (under {MIN_DPI}): it will look soft; use a bigger picture or a "
                f"smaller --pattern-scale")
        self._tiles = {}

    def tile(self, dpi):
        """(2h, 2w, 3) uint8: the picture resized (Lanczos) to scale_in wide at `dpi`, with its three
        mirror images around it, so that wrapping it gives the mirrored tiling."""
        key = round(dpi, 3)
        if key not in self._tiles:
            w = max(8, int(round(self.scale_in * dpi)))
            h = max(8, int(round(w * self.image.height / self.image.width)))
            a = np.asarray(self.image.resize((w, h), Image.LANCZOS))
            top = np.concatenate([a, a[:, ::-1]], axis=1)
            self._tiles[key] = np.ascontiguousarray(np.concatenate([top, top[::-1]], axis=0))
        return self._tiles[key]

    def sample(self, X, Y, dpi):
        """Colours (uint8, shape X.shape + (3,)) at word coordinates X, Y in inches (Y up)."""
        X, Y = np.broadcast_arrays(np.asarray(X, np.float64), np.asarray(Y, np.float64))
        t = self.tile(dpi)
        H, W = t.shape[:2]
        mx = np.mod(X * dpi - 0.5, W).astype(np.float32)
        my = np.mod(-Y * dpi - 0.5, H).astype(np.float32)
        shape = mx.shape
        out = cv2.remap(t, mx.reshape(-1, 1) if mx.ndim < 2 else mx, my.reshape(-1, 1) if my.ndim < 2 else my,
                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        return out.reshape(shape + (3,))

    def tile_in(self):
        """(width, height) in inches of one picture."""
        return self.scale_in, self.scale_in * self.image.height / self.image.width


# ---------------------------------------------------------------------------- painting sheets

def _region(pl, dpi, page_size):
    w, h = pl.size()
    x0 = max(0, int(math.floor(pl.tx * dpi)) - 2)
    y0 = max(0, int(math.floor(pl.ty * dpi)) - 2)
    x1 = min(page_size[0], int(math.ceil((pl.tx + w) * dpi)) + 2)
    y1 = min(page_size[1], int(math.ceil((pl.ty + h) * dpi)) + 2)
    return x0, y0, x1, y1


def word_coords(pl, letter, pen_x, region, dpi):
    """Word inches (X, Y up), arrays of the region's shape, for each pixel of a placed face or wall."""
    piece = pl.piece
    bx0, by0, bx1, by1 = piece.bbox()
    rx0, ry0, rx1, ry1 = region
    cols = (np.arange(rx0, rx1) + 0.5) / dpi
    rows = (np.arange(ry0, ry1) + 0.5) / dpi
    if pl.rot == 0:
        lx1 = cols - pl.tx + bx0          # local x per column
        ly1 = rows - pl.ty + by0          # local y per row
        LX, LY = np.broadcast_arrays(lx1[None, :], ly1[:, None])
        lx_axis = 1
    else:
        ly1 = cols - pl.tx + by0
        lx1 = bx1 - (rows - pl.ty)
        LX, LY = np.broadcast_arrays(lx1[:, None], ly1[None, :])
        lx_axis = 0
    o = letter.outline
    ox, oy = o.origin
    if piece.kind in ("front", "back"):
        x = (o.width - LX) if piece.kind == "back" else LX
        y = o.height - LY
        return pen_x + ox + x, oy + y
    # wall: the strip continues over the front edge
    ring = o.rings[piece.meta["ring"]]
    s = piece.meta["s0"] + lx1
    P = np.empty((len(s), 4))
    for i, sv in enumerate(s):
        (px, py), (dx, dy) = ring.at(float(sv))
        P[i] = (px, py, dy, -dx)         # outward normal: right of the direction (material on the left)
    z = np.clip(LY - TAB_IN, 0.0, letter.depth)
    shp = (-1, 1) if lx_axis == 0 else (1, -1)
    px_, py_, nx_, ny_ = (P[:, k].reshape(shp) for k in range(4))
    return pen_x + ox + px_ + nx_ * z, oy + py_ + ny_ * z


def paint_piece(page, pl, letter, pen_x, pattern, dpi):
    """Paint the pattern onto the print page inside the piece's cut outline (faces) or inside it less
    the glue tabs (walls).  Pieces of other kinds are left alone."""
    piece = pl.piece
    if piece.kind not in ("front", "back", "wall"):
        return
    region = _region(pl, dpi, page.size)
    rx0, ry0, rx1, ry1 = region
    if rx1 <= rx0 or ry1 <= ry0:
        return
    X, Y = word_coords(pl, letter, pen_x, region, dpi)
    colours = pattern.sample(X, Y, dpi)
    ss = 2                                     # the outline edge, anti-aliased (2 x 2 supersampling)
    mask = Image.new("L", ((rx1 - rx0) * ss, (ry1 - ry0) * ss), 0)
    md = ImageDraw.Draw(mask)

    def poly(pts):
        return [((x * dpi - rx0) * ss, (y * dpi - ry0) * ss) for x, y in pts]
    cuts = pl.cuts()
    md.polygon(poly(cuts[0]), fill=255)
    if piece.kind != "wall":
        for hole in cuts[1:]:
            md.polygon(poly(hole), fill=0)
    for t in piece.tabs:                       # glue tabs and face flaps stay plain (they go inside)
        md.polygon(poly([pl.xf(p) for p in t]), fill=0)
    mask = mask.resize((rx1 - rx0, ry1 - ry0), Image.BOX)
    page.paste(Image.fromarray(colours), (rx0, ry0), mask)


def paint_sheet(page, placed, owners, pattern, dpi):
    """owners: id(piece) -> (Letter, pen_x)."""
    for pl in placed:
        own = owners.get(id(pl.piece))
        if own is not None:
            paint_piece(page, pl, own[0], own[1], pattern, dpi)


def demo_pattern(size=1024, seed=7):
    """A drawn stand-in picture (cream ground, leaves, berries and flowers in plum, teal, mustard,
    terracotta and sage) for tests and the pictures in the docs: not a photo, not from a model, and
    deliberately not symmetric, so a mirrored tile is easy to see."""
    import random
    rnd = random.Random(seed)
    ss = 2
    N = size * ss
    im = Image.new("RGB", (N, N), (248, 238, 214))
    d = ImageDraw.Draw(im)
    cols = [(112, 48, 84), (44, 104, 108), (222, 168, 48), (196, 90, 52), (128, 148, 98)]

    def blob(cx, cy, a, b, ang, col):
        pts = []
        for i in range(36):
            t = 2 * math.pi * i / 36
            x, y = a * math.cos(t), b * math.sin(t) * (1 + 0.25 * math.cos(t))      # a pointed leaf, not an ellipse
            pts.append((cx + x * math.cos(ang) - y * math.sin(ang), cy + x * math.sin(ang) + y * math.cos(ang)))
        d.polygon(pts, fill=col)
    for _ in range(34):
        cx, cy = rnd.uniform(0, N), rnd.uniform(0, N)
        ang = rnd.uniform(0, 2 * math.pi)
        a = rnd.uniform(0.04, 0.09) * N
        col = rnd.choice(cols[1:] + cols[4:])
        blob(cx, cy, a, a * 0.38, ang, col)
        d.line([(cx, cy), (cx + a * math.cos(ang + math.pi), cy + a * math.sin(ang + math.pi))], fill=cols[4], width=ss * 3)
    for _ in range(18):
        cx, cy = rnd.uniform(0, N), rnd.uniform(0, N)
        r = rnd.uniform(0.02, 0.05) * N
        col = rnd.choice([cols[0], cols[2], cols[3]])
        for k in range(5):
            ang = 2 * math.pi * k / 5
            blob(cx + r * 0.7 * math.cos(ang), cy + r * 0.7 * math.sin(ang), r * 0.7, r * 0.45, ang, col)
        d.ellipse([cx - r * 0.3, cy - r * 0.3, cx + r * 0.3, cy + r * 0.3], fill=(248, 238, 214))
    return im.resize((size, size), Image.LANCZOS)
