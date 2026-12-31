"""Layout, checks and files of a photo print-and-cut job.

A piece is an already-cropped picture at its true size.  The cut line is the
rectangle (optionally rounded) at x, y, w, h; with a bleed the printed picture
extends that far past the cut line on every side (it is scaled by
(w + 2 bleed) / w, about 1.5 % at 0.03 in on a 4 in photo, so the picture's own
edge lands on the bleed edge and nothing is cropped away).
Registration is the same four crosshairs as the sticker sheets (stickers.layout).
"""
import datetime
import json
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from stickers import job as SJ
from stickers import layout as L
from . import pdfimg

DPI = L.DPI
TEST_SIZE_IN = 1.0
GAP_IN = 0.15                # clear space between pieces (and their bleed)
GRID_IN = 0.05
ASPECT_TOL = 0.01            # a file whose shape differs from w x h by more than 1 % is refused
MIN_DPI = 150                # below this a warning (never an upscale)

PHOTO_NOTE = ("Glossy photo paper is thicker and heavier than sticker stock: it has not been cut-tested. "
              "Cut the 1 x 1 in test square first and look at it before cutting the photos; blade depth "
              "and force are set on the machine.")
STEPS = [
    "Print print.pdf on glossy photo paper at actual size (100 %, no fit to page), photo quality; let the ink dry.",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Set blade depth and force on the machine for photo paper, then cut the 1 x 1 in test square first (not printed, in the margin) and check it came out clean.",
    "Cut the photos.",
]


class LayoutError(Exception):
    pass


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "photos"


class Piece:
    def __init__(self, file, w_in, h_in, x_in=None, y_in=None, corner_radius_in=0.0):
        self.file, self.w, self.h = str(file), float(w_in), float(h_in)
        self.x = None if x_in is None else float(x_in)
        self.y = None if y_in is None else float(y_in)
        self.r = float(corner_radius_in or 0.0)
        self.test = False
        self.loaded = None
        if not (self.w > 0 and self.h > 0):
            raise LayoutError(f"{file}: w_in and h_in must be positive")
        if self.r < 0 or self.r > min(self.w, self.h) / 2 + 1e-9:
            raise LayoutError(f"{file}: corner_radius_in must be between 0 and half the shorter side")

    def rect(self, bleed=0.0):
        return (self.x - bleed, self.y - bleed, self.x + self.w + bleed, self.y + self.h + bleed)

    def path(self, steps=12):
        """The cut line as a closed polyline in inches."""
        x0, y0, x1, y1 = self.rect()
        r = self.r
        if r <= 1e-9:
            return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        out = []
        for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
            for i in range(steps + 1):
                a = math.radians(a0 + 90 * i / steps)
                out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        return out


def parse_layout(data, base=None):
    """The layout JSON (a dict) -> (paper, [Piece])."""
    if not isinstance(data, dict) or not isinstance(data.get("pieces"), list) or not data["pieces"]:
        raise LayoutError('layout needs {"paper": "letter", "pieces": [...]} with at least one piece')
    if data.get("paper", "letter") != "letter":
        raise LayoutError(f'paper {data.get("paper")!r}: only "letter" is supported')
    pieces = []
    for n, d in enumerate(data["pieces"], 1):
        for k in ("file", "w_in", "h_in"):
            if k not in d:
                raise LayoutError(f"piece {n}: missing {k}")
        f = Path(d["file"]).expanduser()
        if base and not f.is_absolute():
            f = Path(base) / f
        pieces.append(Piece(f, d["w_in"], d["h_in"], d.get("x_in"), d.get("y_in"), d.get("corner_radius_in", 0.0)))
    return "letter", pieces


def load_pieces(pieces):
    """Open each file; check its shape against w x h.  Returns warnings."""
    warns = []
    for n, p in enumerate(pieces, 1):
        if not Path(p.file).is_file():
            raise LayoutError(f"piece {n}: file not found: {p.file}")
        p.loaded = pdfimg.load_for_pdf(p.file)
        pw, ph = p.loaded[2]
        if abs((pw / ph) / (p.w / p.h) - 1) > ASPECT_TOL:
            raise LayoutError(f"piece {n}: the picture is {pw}x{ph} px (shape {pw / ph:.4f}) but the piece is "
                              f"{p.w} x {p.h} in (shape {p.w / p.h:.4f}); crop it to the shape first")
        dpi = pw / p.w
        if dpi < MIN_DPI:
            warns.append(f"piece {n}: only {dpi:.0f} dpi at {p.w} x {p.h} in (it is not upscaled; it will look soft)")
        if p.loaded[4]:
            warns.append(f"piece {n}: {p.loaded[4]}")
    return warns


def _dist_point_rect(px, py, r):
    dx = max(r[0] - px, 0, px - r[2])
    dy = max(r[1] - py, 0, py - r[3])
    return math.hypot(dx, dy)


def _fits(rect, bleed, others, marks_clear):
    """rect = the cut rectangle.  Free of the margins, the marks and the other pieces' bleed rects?"""
    x0, y0, x1, y1 = rect
    m = L.MARGIN_IN
    if x0 < m - 1e-9 or y0 < m - 1e-9 or x1 > L.PAGE_W_IN - m + 1e-9 or y1 > L.PAGE_H_IN - m + 1e-9:
        return False
    for mx, my in L.MARKS_IN:
        if _dist_point_rect(mx, my, rect) < marks_clear - 1e-9:
            return False
    a = (x0 - bleed - GAP_IN / 2, y0 - bleed - GAP_IN / 2, x1 + bleed + GAP_IN / 2, y1 + bleed + GAP_IN / 2)
    for o in others:
        if a[0] < o[2] and o[0] < a[2] and a[1] < o[3] and o[1] < a[3]:
            return False
    return True


def place(pieces, bleed):
    """Give every piece without x/y the first free spot (rows from the top).  Raises when one doesn't fit."""
    taken = [p.rect(bleed + GAP_IN / 2) for p in pieces if p.x is not None]
    clear = L.MARK_CLEAR_IN + bleed
    for n, p in enumerate(pieces, 1):
        if p.x is not None:
            continue
        spot = None
        steps_y = int((L.PAGE_H_IN - p.h) / GRID_IN) + 1
        steps_x = int((L.PAGE_W_IN - p.w) / GRID_IN) + 1
        for iy in range(steps_y):
            for ix in range(steps_x):
                x, y = ix * GRID_IN, iy * GRID_IN
                r = (x, y, x + p.w, y + p.h)
                if _fits(r, bleed, taken, clear):
                    spot = (x, y)
                    break
            if spot:
                break
        if not spot:
            raise LayoutError(f"piece {n} ({p.w} x {p.h} in) does not fit on the letter page clear of the margins, "
                              "crosshairs and the other pieces")
        p.x, p.y = round(spot[0], 4), round(spot[1], 4)
        taken.append(p.rect(bleed + GAP_IN / 2))


def add_test_square(pieces, bleed):
    t = Piece("", TEST_SIZE_IN, TEST_SIZE_IN)
    t.test = True
    try:
        place(pieces + [t], bleed)
    except LayoutError:
        raise LayoutError("no room for the 1 x 1 in test square; make room or pass --no-test-square") from None
    pieces.append(t)
    return t


def check(pieces, bleed):
    """Hard checks on the final layout (explicit positions too).  Returns problems."""
    problems = []
    paths = [p.path() for p in pieces]
    for msg in L.check_paths(paths, seam=False):
        problems.append(msg)
    for i, a in enumerate(pieces):
        for j in range(i + 1, len(pieces)):
            b = pieces[j]
            ra, rb = a.rect(bleed), b.rect(bleed)
            if ra[0] < rb[2] and rb[0] < ra[2] and ra[1] < rb[3] and rb[1] < ra[3]:
                problems.append(f"pieces {i + 1} and {j + 1} overlap (bleed included)")
    return problems


def render_print(pieces, bleed):
    """print.pdf as bytes: the pictures at true size (plus bleed) and the four crosshairs."""
    pdf = pdfimg.Pdf(L.PAGE_W_IN, L.PAGE_H_IN)
    for p in pieces:
        if p.test:
            continue
        clip = (p.x - bleed, p.y - bleed, p.w + 2 * bleed, p.h + 2 * bleed, p.r + bleed if p.r > 0 else 0) if p.r > 0 else None
        pdf.image(p.loaded, p.x - bleed, p.y - bleed, p.w + 2 * bleed, p.h + 2 * bleed, clip)
    arm, lw = L.MARK_ARM_IN, L.MARK_LINE_PX / DPI
    for mx, my in L.MARKS_IN:
        pdf.line(mx - arm, my, mx + arm, my, lw)
        pdf.line(mx, my - arm, mx, my + arm, lw)
    return pdf.tobytes()


def raster_print(pieces, bleed, scale=0.5):
    """A PNG-resolution picture of the print page (for preview.png only; the PDF keeps the originals)."""
    k = DPI * scale
    pg = Image.new("RGB", (int(L.PAGE_W_IN * k), int(L.PAGE_H_IN * k)), "white")
    for p in pieces:
        if p.test:
            continue
        with Image.open(p.file) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
        w, h = round((p.w + 2 * bleed) * k), round((p.h + 2 * bleed) * k)
        im = im.resize((w, h), Image.LANCZOS)
        m = Image.new("L", im.size, 0)
        r = (p.r + bleed) * k if p.r > 0 else 0
        ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
        pg.paste(im, (round((p.x - bleed) * k), round((p.y - bleed) * k)), m)
    d = ImageDraw.Draw(pg)
    for mx, my in L.MARKS_IN:
        a = L.MARK_ARM_IN * k
        d.line([(mx * k - a, my * k), (mx * k + a, my * k)], fill="black", width=2)
        d.line([(mx * k, my * k - a), (mx * k, my * k + a)], fill="black", width=2)
    return pg


def render_cut_preview(pieces, bleed, with_art=True, scale=0.5):
    page = raster_print(pieces, bleed, scale) if with_art else None
    paths = [p.path() for p in pieces]
    if page is None:
        page = Image.new("RGB", (int(L.PAGE_W_IN * scale * DPI), int(L.PAGE_H_IN * scale * DPI)), "white")
    # J.render_preview resizes the page itself: hand it the page at its own scale
    im = _preview(page, paths, scale)
    d = ImageDraw.Draw(im)
    for p in pieces:
        if p.test:
            d.text((p.x * DPI * scale + 4, p.y * DPI * scale + 4), "TEST\nSQUARE", fill=(230, 0, 0))
    return im


def _preview(page, paths_in, scale):
    """The page with the cut lines (red) and crosshair keep-outs (blue) drawn over it."""
    im = page.convert("RGBA")
    k = DPI * scale
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for mx, my in L.MARKS_IN:
        c = L.MARK_CLEAR_IN * k
        d.ellipse([mx * k - c, my * k - c, mx * k + c, my * k + c], outline=(0, 90, 255, 120), width=1)
    for p in paths_in:
        pts = [(x * k, y * k) for x, y in p]
        d.line(pts + [pts[0]], fill=(230, 0, 0, 255), width=2)
    return Image.alpha_composite(im, ov).convert("RGB")


def write_job(folder, name, pieces, bleed=0.0, notes="", created=None, warnings=()):
    """Check and write the job folder.  pieces: placed Piece list (test square included, flagged)."""
    problems = check(pieces, bleed)
    if problems:
        raise LayoutError("; ".join(problems))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "print.pdf").write_bytes(render_print(pieces, bleed))
    paths = [p.path() for p in pieces]
    (folder / "cut.svg").write_text(SJ.cut_svg(paths, L.MARKS_IN))
    render_cut_preview(pieces, bleed).save(folder / "preview.png")
    photos = [p for p in pieces if not p.test]
    created = created or datetime.datetime.now().replace(microsecond=0)
    desc = (f"{len(photos)} photo{'s' if len(photos) != 1 else ''} at true size on a letter sheet, "
            f"cut on the {'photo edge' if bleed == 0 else f'cut line with {bleed:g} in bleed'}. " + PHOTO_NOTE)
    job = {"name": name, "created": created.isoformat(), "page": "letter", "labels": "none", "kind": "photos",
           "marks_in": [list(m) for m in L.MARKS_IN], "print": "print.pdf", "cut": "cut.svg",
           "preview": "preview.png", "stickers": len(photos), "bleed_in": bleed,
           "pieces": [{"w_in": p.w, "h_in": p.h, "x_in": p.x, "y_in": p.y, "corner_radius_in": p.r,
                       "test_square": p.test} for p in pieces],
           "notes": notes or PHOTO_NOTE, "paper": "photo-glossy", "description": desc, "steps": list(STEPS),
           "warnings": list(warnings)}
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return job


def crop_to_aspect(src, w_in, h_in, dest):
    """Centre-crop src to the w:h shape (no resampling) and save it losslessly as PNG at dest.
    Returns dest, or src itself when the shape already matches (the original is embedded)."""
    with Image.open(src) as raw:
        raw.load()
        orig = raw.size
        im = ImageOps.exif_transpose(raw)
    w, h = im.size
    if abs((w / h) / (w_in / h_in) - 1) <= ASPECT_TOL and im.size == orig:
        return src
    want = w_in / h_in
    if w / h > want:
        nw = round(h * want)
        box = ((w - nw) // 2, 0, (w - nw) // 2 + nw, h)
    else:
        nh = round(w / want)
        box = (0, (h - nh) // 2, w, (h - nh) // 2 + nh)
    im.crop(box).convert("RGB").save(dest, "PNG")
    return dest


def jobs_folder(override=None):
    return SJ.jobs_dir(override)
