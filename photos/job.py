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
from stickers import perforate as PF
from pnc import config as pnc_config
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


CARRIER_STEPS = [
    "Print print.pdf on glossy photo paper at actual size (100 %, no fit to page), photo quality; let the ink dry.",
    "Tape the printed sheet face up flat on the {cw:g} x {ch:g} in carrier (poster board or cardstock): its left edge "
    "{x:g} in and its top edge {y:g} in from the carrier's left and top edges. Use low-tack tape on all four edges, "
    "pressed flat without bubbles or ripples, tape only the outer 0.3 in of the sheet (the cut lines and the "
    "crosshairs are further in).",
    "Load the CARRIER face up, top edge first, so the rollers grip the carrier and never the photo paper. "
    "Set the panel origin at the carrier's top-left corner.",
    "Register the 4 crosshairs on the printed sheet (Quick is fine once the machine is calibrated).",
    "Set blade depth and force on the machine for photo paper, then cut the 1 x 1 in test squares first (not printed, "
    "in the margin) and check them: the blade also scores the carrier, so use the lightest force that cuts through.",
    "Cut the photos.",
]
TABS_STEP = ("The photos are cut as a perforation (short uncut bridges): release each one by hand along the "
             "perforation after the sheet is off the machine; the bridges keep the sheet strong while it rolls.")

# Rollers and the carrier.  Not measured: the SK720T's pinch rollers grip the loaded material near its edges, and the
# crosshair layout already keeps the last mark 1 in from the bottom because the rollers lose the paper there.  So the
# sheet is kept at least this far from every carrier edge (a warning, not a refusal).
GRIP_MIN_IN = 1.0


class LayoutError(Exception):
    pass


class Tabs:
    """Perforation: bridge (uncut) and the longest cut segment, inches."""
    def __init__(self, gap_in=PF.DEFAULT_GAP_IN, cut_in=PF.DEFAULT_CUT_IN):
        self.gap, self.cut = float(gap_in), float(cut_in)
        if not 0.01 <= self.gap <= 0.25:
            raise LayoutError("tab gap (bridge) must be between 0.01 and 0.25 in")
        if not 0.15 <= self.cut <= 4:
            raise LayoutError("tab cut segment must be between 0.15 and 4 in")

    def as_dict(self):
        return {"gap_in": self.gap, "cut_in": self.cut}


class Carrier:
    """The sheet taped on a larger carrier of w x h in.  x, y = the sheet's top-left corner on the carrier
    (default: centred).  The job's material, cut.svg and marks are in carrier coordinates."""
    def __init__(self, w_in, h_in, x_in=None, y_in=None):
        self.w, self.h = float(w_in), float(h_in)
        self.x = (self.w - L.PAGE_W_IN) / 2 if x_in is None else float(x_in)
        self.y = (self.h - L.PAGE_H_IN) / 2 if y_in is None else float(y_in)
        cfg = pnc_config.DEFAULTS
        max_w, max_h = cfg["max_y_mm"] / 25.4, cfg["max_x_mm"] / 25.4      # machine Y runs across the page
        if self.x < -1e-9 or self.y < -1e-9 or self.x + L.PAGE_W_IN > self.w + 1e-9 or self.y + L.PAGE_H_IN > self.h + 1e-9:
            raise LayoutError(f"the {L.PAGE_W_IN:g} x {L.PAGE_H_IN:g} in sheet at ({self.x:g}, {self.y:g}) does not fit "
                              f"on the {self.w:g} x {self.h:g} in carrier")
        if self.w > max_w + 1e-9 or self.h > max_h + 1e-9:
            raise LayoutError(f"the carrier is {self.w:g} x {self.h:g} in but the cutter's area is {max_w:.1f} x {max_h:.1f} in "
                              "(max_y_mm / max_x_mm in the config)")

    def warnings(self):
        out = []
        gaps = {"left": self.x, "top": self.y, "right": self.w - self.x - L.PAGE_W_IN,
                "bottom": self.h - self.y - L.PAGE_H_IN}
        near = [f"{k} {v:.2f} in" for k, v in gaps.items() if v < GRIP_MIN_IN - 1e-9]
        if near:
            out.append(f"the sheet is closer than {GRIP_MIN_IN:g} in to the carrier edge ({', '.join(near)}): the rollers "
                       "may touch the photo paper or lose the carrier; give the carrier more margin all round")
        return out

    def as_dict(self):
        return {"w_in": self.w, "h_in": self.h, "x_in": round(self.x, 4), "y_in": round(self.y, 4)}


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "photos"


class Piece:
    def __init__(self, file, w_in, h_in, x_in=None, y_in=None, corner_radius_in=0.0, tabs=None):
        self.file, self.w, self.h = str(file), float(w_in), float(h_in)
        self.x = None if x_in is None else float(x_in)
        self.y = None if y_in is None else float(y_in)
        self.r = float(corner_radius_in or 0.0)
        self.test = False
        self.tabs = tabs          # per piece: None = the job's setting, True / False = on / off
        self.loaded = None
        if not (self.w > 0 and self.h > 0):
            raise LayoutError(f"{file}: w_in and h_in must be positive")
        if self.r < 0 or self.r > min(self.w, self.h) / 2 + 1e-9:
            raise LayoutError(f"{file}: corner_radius_in must be between 0 and half the shorter side")

    def rect(self, bleed=0.0):
        return (self.x - bleed, self.y - bleed, self.x + self.w + bleed, self.y + self.h + bleed)

    def path(self, steps=12):
        """The cut line as a closed polyline in inches."""
        return PF.rect_outline(*self.rect(), self.r, steps)[0]

    def _use(self, tabs):
        if self.tabs is None:
            return tabs
        return (tabs or Tabs()) if self.tabs else None

    def cut_paths(self, tabs=None, steps=12):
        """[(points, closed)] as cut: the closed outline, or with tabs the cut segments of the perforation
        (a bridge centred on each straight side, none inside the corner radius, corners cut)."""
        use = self._use(tabs)
        pts, spans = PF.rect_outline(*self.rect(), self.r, steps)
        if not use:
            return [(pts, True)]
        return PF.split_closed(pts, PF.side_bridges(spans, use.gap, use.cut))

    def bridges(self, tabs=None, steps=12):
        """Bridge centres (x, y) in inches, for the preview."""
        use = self._use(tabs)
        if not use:
            return []
        pts, spans = PF.rect_outline(*self.rect(), self.r, steps)
        cum = PF.cumulative(pts)
        return [PF._point_at(pts, cum, (a + b) / 2) for a, b in PF.side_bridges(spans, use.gap, use.cut)]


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
        pieces.append(Piece(f, d["w_in"], d["h_in"], d.get("x_in"), d.get("y_in"), d.get("corner_radius_in", 0.0),
                            tabs=d.get("tabs")))
    return "letter", pieces


def parse_tabs(v):
    """layout "tabs": absent/false/null = off, true = defaults, {"gap_in": .., "cut_in": ..} = those."""
    if not v:
        return None
    if v is True:
        return Tabs()
    if isinstance(v, dict):
        return Tabs(v.get("gap_in", PF.DEFAULT_GAP_IN), v.get("cut_in", PF.DEFAULT_CUT_IN))
    raise LayoutError('"tabs" must be true, false or {"gap_in": 0.06, "cut_in": 0.5}')


def parse_carrier(v):
    """layout "carrier": {"w_in": 11, "h_in": 14, "x_in": optional, "y_in": optional} or absent."""
    if not v:
        return None
    if not isinstance(v, dict) or "w_in" not in v or "h_in" not in v:
        raise LayoutError('"carrier" needs {"w_in": 11, "h_in": 14} (x_in / y_in optional: the sheet\'s corner)')
    return Carrier(v["w_in"], v["h_in"], v.get("x_in"), v.get("y_in"))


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


def add_test_square(pieces, bleed, tabs=None):
    """The 1 x 1 in test square(s) in the margin.  With tabs a second one is cut as a perforation, so you can
    compare how well the perforation holds and snaps against a closed cut."""
    added = []
    for variant in (False, True) if tabs else (False,):
        t = Piece("", TEST_SIZE_IN, TEST_SIZE_IN, tabs=True if variant else False if tabs else None)
        t.test = True
        try:
            place(pieces + added + [t], bleed)
        except LayoutError:
            raise LayoutError("no room for the 1 x 1 in test square(s); make room or pass --no-test-square") from None
        added.append(t)
    pieces.extend(added)
    return added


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


def cut_geometry(pieces, tabs=None, carrier=None):
    """What goes to cut.svg: ([points], [closed], [bridge centres]) in the material's coordinates
    (the carrier's when there is one)."""
    ox, oy = (carrier.x, carrier.y) if carrier else (0.0, 0.0)
    paths, closed, bridges = [], [], []
    for p in pieces:
        for pts, c in p.cut_paths(tabs):
            paths.append([(x + ox, y + oy) for x, y in pts])
            closed.append(c)
        bridges += [(x + ox, y + oy) for x, y in p.bridges(tabs)]
    return paths, closed, bridges


def cut_marks(carrier=None):
    ox, oy = (carrier.x, carrier.y) if carrier else (0.0, 0.0)
    return [(x + ox, y + oy) for x, y in L.MARKS_IN]


def check_carrier(pieces, tabs, carrier):
    """Every cut point must lie inside the sheet (and its margins), none on the carrier."""
    if not carrier:
        return []
    paths, _, _ = cut_geometry(pieces, tabs, carrier)
    m = L.MARGIN_IN
    x0, y0 = carrier.x + m, carrier.y + m
    x1, y1 = carrier.x + L.PAGE_W_IN - m, carrier.y + L.PAGE_H_IN - m
    bad = [n + 1 for n, p in enumerate(paths)
           if any(x < x0 - 1e-9 or x > x1 + 1e-9 or y < y0 - 1e-9 or y > y1 + 1e-9 for x, y in p)]
    return [f"cut path {n} leaves the sheet (cuts are only allowed inside the taped sheet)" for n in bad]


def render_cut_preview(pieces, bleed, with_art=True, scale=0.5, tabs=None, carrier=None):
    page = raster_print(pieces, bleed, scale) if with_art else None
    if page is None:
        page = Image.new("RGB", (int(L.PAGE_W_IN * scale * DPI), int(L.PAGE_H_IN * scale * DPI)), "white")
    paths, closed, bridges = cut_geometry(pieces, tabs, carrier)
    im = _preview(page, paths, closed, bridges, scale, carrier)
    d = ImageDraw.Draw(im)
    ox, oy = (carrier.x, carrier.y) if carrier else (0.0, 0.0)
    for p in pieces:
        if p.test:
            label = "TEST SQUARE\n+ TABS" if p._use(tabs) else "TEST\nSQUARE"
            d.text(((p.x + ox) * DPI * scale + 4, (p.y + oy) * DPI * scale + 4), label, fill=(230, 0, 0))
    return im


def _preview(page, paths_in, closed, bridges, scale, carrier=None):
    """The page (on the carrier, if any) with the cut lines (red), bridges (green dots) and crosshair
    keep-outs (blue) drawn over it."""
    k = DPI * scale
    if carrier:
        base = Image.new("RGB", (round(carrier.w * k), round(carrier.h * k)), (205, 180, 140))   # poster board
        ImageDraw.Draw(base).rectangle([carrier.x * k - 2, carrier.y * k - 2, (carrier.x + L.PAGE_W_IN) * k + 1,
                                        (carrier.y + L.PAGE_H_IN) * k + 1], outline=(90, 70, 40), width=1)
        base.paste(page.convert("RGB"), (round(carrier.x * k), round(carrier.y * k)))
        im = base.convert("RGBA")
    else:
        im = page.convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for mx, my in cut_marks(carrier):
        c = L.MARK_CLEAR_IN * k
        d.ellipse([mx * k - c, my * k - c, mx * k + c, my * k + c], outline=(0, 90, 255, 120), width=1)
    for p, cl in zip(paths_in, closed):
        pts = [(x * k, y * k) for x, y in p]
        d.line(pts + ([pts[0]] if cl else []), fill=(230, 0, 0, 255), width=2)
    for bx, by in bridges:
        d.ellipse([bx * k - 3, by * k - 3, bx * k + 3, by * k + 3], outline=(0, 160, 60, 255), width=2)
    return Image.alpha_composite(im, ov).convert("RGB")


def write_job(folder, name, pieces, bleed=0.0, notes="", created=None, warnings=(), tabs=None, carrier=None):
    """Check and write the job folder.  pieces: placed Piece list (test squares included, flagged).
    tabs: a Tabs (perforated cut) or None (closed cuts); carrier: a Carrier or None."""
    problems = check(pieces, bleed) + check_carrier(pieces, tabs, carrier)
    if problems:
        raise LayoutError("; ".join(problems))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "print.pdf").write_bytes(render_print(pieces, bleed))
    paths, closed, _ = cut_geometry(pieces, tabs, carrier)
    note = []
    if tabs:
        note.append(f"tabs: bridges of {tabs.gap:g} in, cut segments up to {tabs.cut:g} in; open paths are the cut segments")
    if carrier:
        note.append(f"material: the {carrier.w:g} x {carrier.h:g} in carrier; the sheet's top-left corner is at "
                    f"({carrier.x:g}, {carrier.y:g}) in; paths and crosshairs are in carrier coordinates")
    (folder / "cut.svg").write_text(SJ.cut_svg(paths, cut_marks(carrier), page_in=(carrier.w, carrier.h) if carrier else None,
                                               closed=closed, comments=note))
    render_cut_preview(pieces, bleed, tabs=tabs, carrier=carrier).save(folder / "preview.png")
    photos = [p for p in pieces if not p.test]
    created = created or datetime.datetime.now().replace(microsecond=0)
    desc = (f"{len(photos)} photo{'s' if len(photos) != 1 else ''} at true size on a letter sheet, "
            f"cut on the {'photo edge' if bleed == 0 else f'cut line with {bleed:g} in bleed'}"
            + (f", as a perforation (bridges of {tabs.gap:g} in)" if tabs else "")
            + (f", the sheet taped on a {carrier.w:g} x {carrier.h:g} in carrier" if carrier else "")
            + ". " + PHOTO_NOTE)
    steps = list(STEPS)
    if carrier:
        steps = [s.format(cw=carrier.w, ch=carrier.h, x=carrier.x, y=carrier.y) for s in CARRIER_STEPS]
    if tabs:
        steps.append(TABS_STEP)
    warnings = list(warnings) + (carrier.warnings() if carrier else [])
    job = {"name": name, "created": created.isoformat(), "page": "letter", "labels": "none", "kind": "photos",
           "marks_in": [list(m) for m in cut_marks(carrier)], "print": "print.pdf", "cut": "cut.svg",
           "preview": "preview.png", "stickers": len(photos), "bleed_in": bleed,
           "pieces": [{"w_in": p.w, "h_in": p.h, "x_in": p.x, "y_in": p.y, "corner_radius_in": p.r,
                       "test_square": p.test, **({"tabs": bool(p._use(tabs))} if tabs else {})} for p in pieces],
           "notes": notes or PHOTO_NOTE, "paper": "photo-glossy-carrier" if carrier else "photo-glossy",
           "description": desc, "steps": steps, "warnings": warnings}
    if tabs:
        job["tabs"] = tabs.as_dict()
    if carrier:
        job["carrier"] = carrier.as_dict()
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
