"""Guides on the back of the sheet, for duplex printing.

A craft sheet with art on it (the patterned 3D letters) cannot carry text, numbers, fold lines and glue
hatching on the printed side: they would show on the finished piece.  So the print becomes two pages
per sheet: the FRONT has only the art (and the four registration marks the cutter needs), the BACK
carries every guide, drawn where it lands behind its piece once the printer has turned the sheet over.

Turning the sheet over is a reflection.  Page inches, y down, W x H = 8.5 x 11 (portrait letter):

  long edge  (the default for portrait: turned like a book page, about the vertical axis)
             front (x, y)  ->  back (W - x, y)
  short edge (turned like a calendar, about the horizontal axis)
             front (x, y)  ->  back (x, H - y)

Both maps are their own inverse.  The printer prints the back page upright in its own sense, so only
the positions move; text stays readable (its angle changes sign, as a reflection reverses turning).
A fold seen from the other side changes sense: a mountain on the front is a valley on the back.

If a real print comes out with the guides upside down behind the pieces (the back turned the other
way), the printer flips on the other edge than the PDF assumes: print the same PDF with the other
`sides=` option (the cutter page's "Flip on" choice), or rebuild with --duplex short.
"""

import math

from PIL import Image, ImageDraw

from .common import DPI, MARKS_IN, PAGE_IN, font

EDGES = ("long", "short")
DEFAULT_EDGE = "long"
GREEN = (0, 150, 0)
OUTLINE = (165, 165, 165)
INK = (40, 40, 40)
NOTE = (110, 110, 110)


def check_edge(edge):
    if edge not in EDGES:
        raise ValueError(f"duplex edge must be long or short, not {edge!r}")
    return edge


def flip(pt, edge=DEFAULT_EDGE, page=PAGE_IN):
    """A point of the front page (inches) -> the same spot of the paper on the back page."""
    x, y = pt
    if check_edge(edge) == "long":
        return (page[0] - x, y)
    return (x, page[1] - y)


def flip_angle(angle_deg):
    """Text angle (counter-clockwise, degrees) after the reflection."""
    return -angle_deg


def other_side(kind):
    """The fold as seen from the other side of the paper."""
    return {"mountain": "valley", "valley": "mountain"}.get(kind, kind)


def lp_sides(edge):
    """The CUPS `sides` value for this edge."""
    return "two-sided-long-edge" if check_edge(edge) == "long" else "two-sided-short-edge"


def put_text(img, xy_in, text, size_in, angle, colour, dpi=DPI, kind="bold"):
    """Text centred at xy_in (page inches), rotated `angle` degrees counter-clockwise."""
    px = max(8, int(round(size_in * dpi)))
    f = font(kind, px)
    w = int(f.getlength(text)) + 8
    h = int(px * 1.4) + 4
    layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    ImageDraw.Draw(layer).text((w / 2, h / 2), text, font=f, fill=tuple(colour) + (255,), anchor="mm")
    if angle:
        layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.paste(layer, (int(xy_in[0] * dpi - layer.width / 2), int(xy_in[1] * dpi - layer.height / 2)), layer)


def dashed(d, a, b, fill, width, on, off):
    ln = math.dist(a, b)
    if ln == 0:
        return
    ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
    t = 0.0
    while t < ln:
        t1 = min(ln, t + on)
        d.line([(a[0] + ux * t, a[1] + uy * t), (a[0] + ux * t1, a[1] + uy * t1)], fill=fill, width=width)
        t = t1 + off


def draw_fold(d, Q, kind, scale=1.0):
    """A fold line in page pixels, in the crafts' code: solid = valley, dashed = mountain, dotted = score."""
    if kind == "mountain":
        for a, b in zip(Q, Q[1:]):
            dashed(d, a, b, GREEN, max(1, round(4 * scale)), 16 * scale, 9 * scale)
    elif kind == "valley":
        d.line(Q, fill=GREEN, width=max(1, round(4 * scale)))
    else:
        for a, b in zip(Q, Q[1:]):
            dashed(d, a, b, GREEN, max(1, round(3 * scale)), 4 * scale, 7 * scale)


class Guides:
    """The guides of one sheet in FRONT page inches: piece outlines, glue tabs, folds (as seen from the
    printed side) and labels.  back_page() draws them flipped."""

    def __init__(self):
        self.outlines = []      # closed polygons
        self.tabs = []          # closed polygons
        self.folds = []         # (points, kind)
        self.labels = []        # (x, y, text, size_in, angle_deg, colour)

    @classmethod
    def from_cutsheet(cls, cs, tabs=()):
        g = cls()
        for pts, closed, _ in cs.cuts:
            if closed:
                g.outlines.append(list(pts))
            else:
                g.folds.append((list(pts), "cut"))
        for pts, kind, _ in cs.folds:
            g.folds.append((list(pts), kind))
        g.tabs = [list(t) for t in tabs]
        return g

    def back_page(self, edge=DEFAULT_EDGE, dpi=DPI, title=None, footer=None, extra=None):
        """The back page (an RGB image of the whole sheet)."""
        check_edge(edge)
        page = Image.new("RGB", (int(round(PAGE_IN[0] * dpi)), int(round(PAGE_IN[1] * dpi))), "white")
        d = ImageDraw.Draw(page)

        def P(pt):
            x, y = flip(pt, edge)
            return (x * dpi, y * dpi)
        s = dpi / 300.0
        if self.tabs:
            mask = Image.new("L", page.size, 0)
            md = ImageDraw.Draw(mask)
            for t in self.tabs:
                md.polygon([P(p) for p in t], fill=255)
            hatch = Image.new("RGB", page.size, (240, 240, 240))
            hd = ImageDraw.Draw(hatch)
            step = max(4, int(dpi * 0.06))
            for k in range(-page.height, page.width, step):
                hd.line([(k, 0), (k + page.height, page.height)], fill=(205, 205, 205), width=max(1, round(2 * s)))
            page.paste(hatch, (0, 0), mask)
        for poly in self.outlines:
            Q = [P(p) for p in poly]
            d.line(Q + Q[:1], fill=OUTLINE, width=max(1, round(2 * s)))
        for pts, kind in self.folds:
            Q = [P(p) for p in pts]
            if kind == "cut":                    # an open cut (a slit): a light line, like the outlines
                d.line(Q, fill=OUTLINE, width=max(1, round(2 * s)))
            else:
                draw_fold(d, Q, other_side(kind), s)
        for x, y, text, size, ang, col in self.labels:
            put_text(page, flip((x, y), edge), text, size, flip_angle(ang), col, dpi)
        for n, m in enumerate(MARKS_IN, 1):
            put_text(page, flip(m, edge), f"behind mark {n}", 0.08, 0, (150, 150, 150), dpi, kind="sans")
        head = title or "BACK of the sheet: the guides. This side goes inside."
        put_text(page, (PAGE_IN[0] / 2, 0.17), head, 0.11, 0, INK, dpi)
        put_text(page, (PAGE_IN[0] / 2, 10.84),
                 f"Seen from this side: solid green = valley (fold toward you), dashed = mountain (away from you). "
                 f"Printed for flipping on the {edge} edge.", 0.085, 0, NOTE, dpi, kind="sans")
        if extra:
            extra(page)
        if footer:
            put_text(page, (PAGE_IN[0] / 2, 10.66), footer, 0.11, 0, NOTE, dpi, kind="sans")
        return page


def write_duplex(path, front, back, dpi=DPI):
    """One PDF, two pages: the front, then the back (what `lp -o sides=...` prints on one sheet)."""
    front.convert("RGB").save(str(path), "PDF", resolution=float(dpi), save_all=True,
                              append_images=[back.convert("RGB")], quality=92)


def overlay(front, back, edge=DEFAULT_EDGE):
    """A check picture: the back page turned over again (as if seen through the paper) laid on the front,
    so each guide should sit on its piece."""
    from PIL import ImageChops
    b = back.transpose(Image.FLIP_LEFT_RIGHT if edge == "long" else Image.FLIP_TOP_BOTTOM).convert("RGB")
    f = front.convert("RGB").resize(b.size)
    return ImageChops.multiply(f, b)
