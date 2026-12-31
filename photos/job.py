"""Layout, checks and files of a photo print-and-cut job.

A piece is an already-cropped picture at its true size.  The cut line is the
rectangle (optionally rounded) at x, y, w, h; with a bleed the printed picture
extends that far past the cut line on every side (it is scaled by
(w + 2 bleed) / w, about 1.5 % at 0.03 in on a 4 in photo, so the picture's own
edge lands on the bleed edge and nothing is cropped away).
Registration is either "corners" (the default: nothing printed, the sheet's own corners are the reference, so
photos may use the sheet down to a small margin) or "crosshairs" (the four printed marks of the sticker sheets,
stickers.layout, which keep the top and bottom 0.85 in clear).  Positions come from the MaxRects packer (pack.py).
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
from . import pack as PK
from . import pdfimg

DPI = L.DPI
TEST_SIZE_IN = 1.0
GAP_IN = 0.15                # clear space between pieces (and their bleed)
DEFAULT_MARGIN_IN = 0.15     # corners registration: pieces may come this close to the sheet edge
REG_CORNERS, REG_CROSSHAIRS = "corners", "crosshairs"
REGISTRATIONS = (REG_CORNERS, REG_CROSSHAIRS)
MIN_MARGIN_IN, MAX_MARGIN_IN = 0.0, 2.0
PRINTER_EDGE_IN = 0.12       # below this most printers cannot print (a warning, not a refusal)
ASPECT_TOL = 0.01            # a file whose shape differs from w x h by more than 1 % is refused
MIN_DPI = 150                # below this a warning (never an upscale)

PHOTO_NOTE = ("Glossy photo paper is thicker and heavier than sticker stock: it has not been cut-tested. "
              "Blade depth and force are set on the machine.")
STEPS = [
    "Print print.pdf on glossy photo paper at actual size (100 %, no fit to page), photo quality; let the ink dry.",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "{REGISTER}",
    "Set blade depth and force on the machine for photo paper, then cut the 1 x 1 in test square first (not printed, in the margin) and check it came out clean.",
    "Cut the photos.",
]


CARRIER_STEPS = [
    "Print print.pdf on glossy photo paper at actual size (100 %, no fit to page), photo quality; let the ink dry.",
    "Tape the printed sheet face up flat on the {cw:g} x {ch:g} in carrier (poster board or cardstock): its left edge "
    "{x:g} in and its top edge {y:g} in from the carrier's left and top edges. Use low-tack tape on all four edges, "
    "pressed flat without bubbles or ripples, tape only the outer 0.3 in of the sheet (the cut lines {AND_MARKS}"
    "are further in).",
    "Load the CARRIER face up, top edge first, so the rollers grip the carrier and never the photo paper. "
    "Set the panel origin at the carrier's top-left corner.",
    "{REGISTER}",
    "Set blade depth and force on the machine for photo paper, then cut the 1 x 1 in test squares first (not printed, "
    "in the margin) and check them: the blade also scores the carrier, so use the lightest force that cuts through.",
    "Cut the photos.",
]
TABS_STEP = ("The photos are cut as a perforation (tiny uncut bridges, about 0.5 mm; photo paper has no backing sheet): "
             "the bridges keep each photo in the sheet so it cannot slide under it and be cut again. Release each "
             "photo by hand along the perforation after the sheet is off the machine.")

# Rollers and the carrier.  Not measured: the SK720T's pinch rollers grip the loaded material near its edges, and the
# crosshair layout already keeps the last mark 1 in from the bottom because the rollers lose the paper there.  So the
# sheet is kept at least this far from every carrier edge (a warning, not a refusal).
GRIP_MIN_IN = 1.0


class LayoutError(Exception):
    pass


class Tabs:
    """Perforation: bridge width (uncut, inches) and how many bridges a side gets.

    Default: a handful by side length (under 1.5 in 1, 1.5 to 4 in 2, over 4 in 3), `bridges` = a fixed number per
    side.  `cut_in` (optional, the old model): the longest cut segment; bridges are added until none is longer."""
    def __init__(self, gap_in=PF.DEFAULT_GAP_IN, cut_in=PF.DEFAULT_CUT_IN, bridges=None):
        self.gap = float(gap_in)
        self.cut = None if cut_in is None else float(cut_in)
        self.bridges = None if bridges is None else int(bridges)
        if not 0.01 <= self.gap <= 0.25:
            raise LayoutError("tab gap (bridge) must be between 0.01 and 0.25 in")
        if self.cut is not None and not 0.15 <= self.cut <= 4:
            raise LayoutError("tab cut segment must be between 0.15 and 4 in")
        if self.bridges is not None and not 1 <= self.bridges <= 8:
            raise LayoutError("bridges per side must be between 1 and 8")

    def as_dict(self):
        d = {"gap_in": self.gap}
        if self.cut is not None:
            d["cut_in"] = self.cut
        if self.bridges is not None:
            d["bridges"] = self.bridges
        return d

    def side(self, spans, corner=0.0):
        return PF.side_bridges(spans, self.gap, self.cut, self.bridges, corner)


class Sheet:
    """The printed sheet: w x h in (default Letter)."""
    def __init__(self, w_in=L.PAGE_W_IN, h_in=L.PAGE_H_IN):
        self.w, self.h = float(w_in), float(h_in)
        if not (1 <= self.w <= 60 and 1 <= self.h <= 60):
            raise LayoutError("the sheet must be between 1 and 60 in on each side")

    def is_letter(self):
        return abs(self.w - L.PAGE_W_IN) < 1e-9 and abs(self.h - L.PAGE_H_IN) < 1e-9

    def corners(self):
        """The four points the corners registration uses: 1 TL, 2 TR, 3 BL, 4 BR."""
        return [(0.0, 0.0), (self.w, 0.0), (0.0, self.h), (self.w, self.h)]

    def as_dict(self):
        return {"w_in": self.w, "h_in": self.h}


LETTER = Sheet()


def parse_sheet(v):
    """layout "sheet": absent = Letter, "letter", [w, h] or {"w_in": .., "h_in": ..}."""
    if v in (None, "", "letter"):
        return LETTER
    try:
        if isinstance(v, dict):
            return Sheet(v["w_in"], v["h_in"])
        if isinstance(v, (list, tuple)) and len(v) == 2:
            return Sheet(*v)
        if isinstance(v, str) and "x" in v.lower():
            return Sheet(*(float(t) for t in v.lower().split("x")))
    except (KeyError, ValueError, TypeError):
        pass
    raise LayoutError('"sheet" must be "letter", [8.5, 11] or {"w_in": 8.5, "h_in": 11}')


class Setup:
    """How the sheet is registered and how tightly it is packed.
    registration: "corners" (nothing printed; the sheet's corners are points 1-4) or "crosshairs".
    margin_in: corners only (crosshairs keep the sticker sheets' 0.35 in).  gap_in: clear space between pieces.
    keep_order: pack in the order given (no reordering)."""
    def __init__(self, registration=REG_CORNERS, margin_in=None, gap_in=GAP_IN, sheet=None, keep_order=False):
        if registration not in REGISTRATIONS:
            raise LayoutError(f'"registration" must be one of {", ".join(REGISTRATIONS)}')
        self.registration = registration
        self.sheet = sheet or LETTER
        self.gap = float(gap_in)
        if not 0 <= self.gap <= 2:
            raise LayoutError("gap_in must be between 0 and 2 in")
        if registration == REG_CROSSHAIRS:
            if not self.sheet.is_letter():
                raise LayoutError("crosshairs registration is laid out for Letter only; use registration corners")
            self.margin = L.MARGIN_IN
        else:
            self.margin = DEFAULT_MARGIN_IN if margin_in is None else float(margin_in)
            if not MIN_MARGIN_IN <= self.margin <= MAX_MARGIN_IN:
                raise LayoutError(f"margin_in must be between {MIN_MARGIN_IN:g} and {MAX_MARGIN_IN:g} in")
        self.keep_order = bool(keep_order)

    def marks(self):
        return list(L.MARKS_IN) if self.registration == REG_CROSSHAIRS else self.sheet.corners()

    def warnings(self):
        if self.registration == REG_CORNERS and self.margin < PRINTER_EDGE_IN - 1e-9:
            return [f"margin {self.margin:g} in: most printers cannot print closer than about {PRINTER_EDGE_IN:g} in to "
                    "the sheet edge (unless borderless), so a picture there may print clipped"]
        return []

    def as_dict(self):
        return {"registration": self.registration, "margin_in": self.margin, "gap_in": self.gap,
                "sheet": self.sheet.as_dict(), "keep_order": self.keep_order}


def setup_from(data, **over):
    """A Setup from the layout dict (registration, margin_in, gap_in, sheet, keep_order); keyword overrides
    that are not None win."""
    data = data or {}
    pick = lambda k: over[k] if over.get(k) is not None else data.get(k)
    return Setup(pick("registration") or REG_CORNERS, pick("margin_in"),
                 GAP_IN if pick("gap_in") is None else pick("gap_in"),
                 parse_sheet(over["sheet"]) if over.get("sheet") is not None else parse_sheet(data.get("sheet")),
                 bool(pick("keep_order")))


class Carrier:
    """The sheet taped on a larger carrier of w x h in.  x, y = the sheet's top-left corner on the carrier
    (default: centred).  The job's material, cut.svg and marks are in carrier coordinates."""
    def __init__(self, w_in, h_in, x_in=None, y_in=None, sheet=None):
        self.sheet = sheet or LETTER
        sw, sh = self.sheet.w, self.sheet.h
        self.w, self.h = float(w_in), float(h_in)
        self.x = (self.w - sw) / 2 if x_in is None else float(x_in)
        self.y = (self.h - sh) / 2 if y_in is None else float(y_in)
        cfg = pnc_config.DEFAULTS
        max_w, max_h = cfg["max_y_mm"] / 25.4, cfg["max_x_mm"] / 25.4      # machine Y runs across the page
        if self.x < -1e-9 or self.y < -1e-9 or self.x + sw > self.w + 1e-9 or self.y + sh > self.h + 1e-9:
            raise LayoutError(f"the {sw:g} x {sh:g} in sheet at ({self.x:g}, {self.y:g}) does not fit "
                              f"on the {self.w:g} x {self.h:g} in carrier")
        if self.w > max_w + 1e-9 or self.h > max_h + 1e-9:
            raise LayoutError(f"the carrier is {self.w:g} x {self.h:g} in but the cutter's area is {max_w:.1f} x {max_h:.1f} in "
                              "(max_y_mm / max_x_mm in the config)")

    def warnings(self):
        out = []
        gaps = {"left": self.x, "top": self.y, "right": self.w - self.x - self.sheet.w,
                "bottom": self.h - self.y - self.sheet.h}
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
    def __init__(self, file, w_in, h_in, x_in=None, y_in=None, corner_radius_in=0.0, tabs=None,
                 rotated=False, can_rotate=True):
        """w_in x h_in is the picture's own shape.  rotated: it lies turned 90 degrees clockwise on the sheet
        (w and h are then the sheet's: the other way round); can_rotate: the packer may turn it."""
        self.file, self.w, self.h = str(file), float(w_in), float(h_in)
        self.src_w, self.src_h = self.w, self.h
        self.rotated = False
        self.can_rotate = bool(can_rotate)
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
        if rotated:
            self.rotate()

    def rotate(self):
        """Turn the piece 90 degrees clockwise on the sheet (the picture too)."""
        self.w, self.h = self.h, self.w
        self.rotated = not self.rotated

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
        (a few bridges per straight side, none inside the corner radius or near a corner, corners cut)."""
        use = self._use(tabs)
        pts, spans = PF.rect_outline(*self.rect(), self.r, steps)
        if not use:
            return [(pts, True)]
        return PF.split_closed(pts, use.side(spans, self.r))

    def bridges(self, tabs=None, steps=12):
        """Bridge centres (x, y) in inches, for the preview."""
        use = self._use(tabs)
        if not use:
            return []
        pts, spans = PF.rect_outline(*self.rect(), self.r, steps)
        cum = PF.cumulative(pts)
        return [PF._point_at(pts, cum, (a + b) / 2) for a, b in use.side(spans, self.r)]


def parse_layout(data, base=None, need_files=True):
    """The layout JSON (a dict) -> (paper, [Piece]).  need_files=False (--plan): "file" may be left out."""
    if not isinstance(data, dict) or not isinstance(data.get("pieces"), list) or not data["pieces"]:
        raise LayoutError('layout needs {"paper": "letter", "pieces": [...]} with at least one piece')
    if data.get("paper", "letter") != "letter":
        raise LayoutError(f'paper {data.get("paper")!r}: only "letter" is supported')
    pieces = []
    for n, d in enumerate(data["pieces"], 1):
        for k in ("file", "w_in", "h_in") if need_files else ("w_in", "h_in"):
            if k not in d:
                raise LayoutError(f"piece {n}: missing {k}")
        f = Path(d.get("file") or "").expanduser()
        if base and d.get("file") and not f.is_absolute():
            f = Path(base) / f
        for _ in range(max(1, int(d.get("copies", 1)))):
            pieces.append(Piece(f if d.get("file") else "", d["w_in"], d["h_in"], d.get("x_in"), d.get("y_in"),
                                d.get("corner_radius_in", 0.0), tabs=d.get("tabs"), rotated=bool(d.get("rotated")),
                                can_rotate=d.get("rotate", True)))
    return "letter", pieces


def parse_tabs(v):
    """layout "tabs": absent/false/null = off, true = defaults, {"gap_in": .., "bridges": .., "cut_in": ..} = those."""
    if not v:
        return None
    if v is True:
        return Tabs()
    if isinstance(v, dict):
        return Tabs(v.get("gap_in", PF.DEFAULT_GAP_IN), v.get("cut_in"), v.get("bridges"))
    raise LayoutError('"tabs" must be true, false or {"gap_in": 0.06, "bridges": 2}')


def parse_carrier(v, sheet=None):
    """layout "carrier": {"w_in": 11, "h_in": 14, "x_in": optional, "y_in": optional} or absent."""
    if not v:
        return None
    if not isinstance(v, dict) or "w_in" not in v or "h_in" not in v:
        raise LayoutError('"carrier" needs {"w_in": 11, "h_in": 14} (x_in / y_in optional: the sheet\'s corner)')
    return Carrier(v["w_in"], v["h_in"], v.get("x_in"), v.get("y_in"), sheet)


def load_pieces(pieces):
    """Open each file; check its shape against w x h.  Returns warnings."""
    warns = []
    for n, p in enumerate(pieces, 1):
        if not Path(p.file).is_file():
            raise LayoutError(f"piece {n}: file not found: {p.file}")
        p.loaded = pdfimg.load_for_pdf(p.file)
        pw, ph = p.loaded[2]
        if abs((pw / ph) / (p.src_w / p.src_h) - 1) > ASPECT_TOL:
            raise LayoutError(f"piece {n}: the picture is {pw}x{ph} px (shape {pw / ph:.4f}) but the piece is "
                              f"{p.src_w} x {p.src_h} in (shape {p.src_w / p.src_h:.4f}); crop it to the shape first")
        dpi = pw / p.src_w
        if dpi < MIN_DPI:
            warns.append(f"piece {n}: only {dpi:.0f} dpi at {p.src_w} x {p.src_h} in (it is not upscaled; it will look soft)")
        if p.loaded[4]:
            warns.append(f"piece {n}: {p.loaded[4]}")
    return warns


def _slack(bleed, setup):
    """A piece's cell reaches this far past its cut rectangle: the bleed and half the gap to a neighbour."""
    return bleed + setup.gap / 2


def _bin_and_obstacles(bleed, setup, fixed):
    """The packer's bin (cell coordinates) and the obstacles: crosshair keep-outs, pieces already placed."""
    sl, m, sh = _slack(bleed, setup), setup.margin, setup.sheet
    bin_rect = (m - sl, m - sl, sh.w - m + sl, sh.h - m + sl)
    obs = [p.rect(sl) for p in fixed]
    if setup.registration == REG_CROSSHAIRS:
        c = L.MARK_CLEAR_IN - setup.gap / 2
        obs += [(mx - c, my - c, mx + c, my + c) for mx, my in L.MARKS_IN]
    return bin_rect, obs


def _pack_pieces(todo, fixed, bleed, setup):
    """Pack the pieces in todo around the placed ones in fixed.  Sets x, y (and a turn) on those that fit.
    Returns (unplaced, free): the pieces that did not fit and the free rectangles (cell coordinates) left."""
    sl = _slack(bleed, setup)
    bin_rect, obs = _bin_and_obstacles(bleed, setup, fixed)
    items = [(i, p.w + 2 * sl, p.h + 2 * sl, p.can_rotate) for i, p in enumerate(todo)]
    placed, unplaced, free = PK.pack(items, bin_rect, obs, keep_order=setup.keep_order)
    for i, ((x0, y0, x1, y1), rot) in placed.items():
        p = todo[i]
        if rot:
            p.rotate()
        p.x, p.y = round(x0 + sl, 4), round(y0 + sl, 4)
    return [todo[i] for i in unplaced], free


def _place_small(t, fixed, bleed, setup):
    """Place one small piece (the test square) where it hurts the leftover space least: at a corner of a free
    rectangle, whichever leaves the biggest free rectangle (then the fewest).  False when there is no room."""
    sl = _slack(bleed, setup)
    free = free_space(fixed, bleed, setup)
    cw, ch = t.w + 2 * sl, t.h + 2 * sl
    best = None
    for f in free:
        if f[2] - f[0] < cw - 1e-9 or f[3] - f[1] < ch - 1e-9:
            continue
        for x0 in (f[0], f[2] - cw):
            for y0 in (f[1], f[3] - ch):
                rest = PK.subtract(free, (x0, y0, x0 + cw, y0 + ch))
                cx, cy = x0 + cw / 2, y0 + ch / 2
                near = min(math.hypot(cx - gx, cy - gy) for gx in (0, setup.sheet.w) for gy in (0, setup.sheet.h))
                score = (round(max((r[2] - r[0]) * (r[3] - r[1]) for r in rest), 3) if rest else 0, -len(rest), -near)
                if best is None or score > best[0]:
                    best = (score, x0, y0)
    if best is None:
        return False
    t.x, t.y = round(best[1] + sl, 4), round(best[2] + sl, 4)
    return True


def free_space(pieces, bleed, setup):
    """Free rectangles (cell coordinates) round the placed pieces."""
    bin_rect, obs = _bin_and_obstacles(bleed, setup, [p for p in pieces if p.x is not None])
    return PK.initial_free(bin_rect, obs)


def place(pieces, bleed, setup=None):
    """Give every piece without x/y a spot with the MaxRects packer (90 degree turns allowed, several orders and
    heuristics tried, the best kept; setup.keep_order packs in the order given).  Pieces with a position stay
    where they are.  Raises when one does not fit."""
    setup = setup or Setup()
    todo = [p for p in pieces if p.x is None]
    if not todo:
        return
    left, _ = _pack_pieces(todo, [p for p in pieces if p.x is not None], bleed, setup)
    if left:
        what = ", ".join(f"piece {pieces.index(p) + 1} ({p.src_w:g} x {p.src_h:g} in)" for p in left)
        where = ("clear of the margins, crosshairs and the other pieces" if setup.registration == REG_CROSSHAIRS
                 else f"inside the {setup.margin:g} in margin, clear of the other pieces")
        raise LayoutError(f"{what} does not fit on the {setup.sheet.w:g} x {setup.sheet.h:g} in sheet {where}")


def add_test_square(pieces, bleed, tabs=None, setup=None, warns=None):
    """The 1 x 1 in test square(s) in the space the photos leave.  With tabs a second one is cut as a perforation,
    so you can compare how well the perforation holds and snaps against a closed cut.  With no room the square is
    left out and a warning is appended to warns (never a failure)."""
    setup = setup or Setup()
    added = []
    for variant in (False, True) if tabs else (False,):
        t = Piece("", TEST_SIZE_IN, TEST_SIZE_IN, tabs=True if variant else False if tabs else None)
        t.test = True
        if not _place_small(t, [p for p in pieces + added if p.x is not None], bleed, setup):
            if warns is not None:
                warns.append("no room for the 1 x 1 in test square" + ("s" if tabs else "") + "; left out")
            break
        added.append(t)
    pieces.extend(added)
    return added


def plan(pieces, bleed, setup, test_square=False, tabs=False):
    """The packing plan as a plain dict (no files): placements, what did not fit, the free rectangles that are
    left and which standard frames could still be added.  Pieces without a position are packed (as place())."""
    setup = setup or Setup()
    pieces = list(pieces)
    todo = [p for p in pieces if p.x is None]
    left, _ = _pack_pieces(todo, [p for p in pieces if p.x is not None], bleed, setup) if todo else ([], None)
    fitted = [p for p in pieces if p.x is not None]
    squares, sq_left = [], 0
    if test_square:
        for variant in (False, True) if tabs else (False,):
            t = Piece("", TEST_SIZE_IN, TEST_SIZE_IN)
            t.test = True
            if not _place_small(t, fitted + squares, bleed, setup):
                sq_left += 1
            else:
                squares.append(t)
    sl = _slack(bleed, setup)
    free = free_space(fitted + squares, bleed, setup)
    free_in = [(f[0] + sl, f[1] + sl, f[2] - sl, f[3] - sl) for f in free]
    free_in = [f for f in free_in if f[2] - f[0] >= 0.05 and f[3] - f[1] >= 0.05]
    sh = setup.sheet
    used = sum(p.w * p.h for p in fitted)
    usable = (sh.w - 2 * setup.margin) * (sh.h - 2 * setup.margin)
    index = {id(p): n for n, p in enumerate(pieces, 1)}

    def rec(p):
        return {"index": index.get(id(p)), "w_in": p.src_w, "h_in": p.src_h, "x_in": p.x, "y_in": p.y,
                "rotated": p.rotated, "placed_w_in": p.w, "placed_h_in": p.h}
    return {"sheet": sh.as_dict(), "registration": setup.registration, "margin_in": setup.margin, "gap_in": setup.gap,
            "bleed_in": bleed, "keep_order": setup.keep_order,
            "fits_all": not left,
            "placements": [rec(p) for p in fitted],
            "not_fitted": [{"index": index[id(p)], "w_in": p.src_w, "h_in": p.src_h} for p in left],
            "test_squares": [{"x_in": t.x, "y_in": t.y, "w_in": t.w, "h_in": t.h} for t in squares],
            "test_squares_not_fitted": sq_left,
            "free_rects": [{"x_in": round(f[0], 4), "y_in": round(f[1], 4), "w_in": round(f[2] - f[0], 4),
                            "h_in": round(f[3] - f[1], 4), "area_sq_in": round((f[2] - f[0]) * (f[3] - f[1]), 3)}
                           for f in free_in],
            "could_add": PK.frames_that_fit(free, extra_w=2 * sl, extra_h=2 * sl),
            "photo_area_sq_in": round(used, 3), "usable_area_sq_in": round(usable, 3),
            "used_pct": round(100 * used / usable, 1) if usable else 0.0}


def check(pieces, bleed, setup=None):
    """Hard checks on the final layout (explicit positions too).  Returns problems."""
    setup = setup or Setup()
    problems = []
    paths = [p.path() for p in pieces]
    if setup.registration == REG_CROSSHAIRS:
        problems += L.check_paths(paths, seam=False)
    else:
        m, sh = setup.margin, setup.sheet
        for n, pts in enumerate(paths):
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            if min(xs) < m - 1e-9 or min(ys) < m - 1e-9 or max(xs) > sh.w - m + 1e-9 or max(ys) > sh.h - m + 1e-9:
                problems.append(f"path {n}: outside the {m:g} in margins (x {min(xs):.3f}..{max(xs):.3f}, "
                                f"y {min(ys):.3f}..{max(ys):.3f})")
    for i, a in enumerate(pieces):
        for j in range(i + 1, len(pieces)):
            b = pieces[j]
            ra, rb = a.rect(bleed), b.rect(bleed)
            if ra[0] < rb[2] and rb[0] < ra[2] and ra[1] < rb[3] and rb[1] < ra[3]:
                problems.append(f"pieces {i + 1} and {j + 1} overlap (bleed included)")
    return problems


def render_print(pieces, bleed, setup=None):
    """print.pdf as bytes: the pictures at true size (plus bleed) and, with crosshairs registration, the four
    crosshairs (corners registration prints nothing else)."""
    setup = setup or Setup()
    pdf = pdfimg.Pdf(setup.sheet.w, setup.sheet.h)
    for p in pieces:
        if p.test:
            continue
        clip = (p.x - bleed, p.y - bleed, p.w + 2 * bleed, p.h + 2 * bleed, p.r + bleed if p.r > 0 else 0) if p.r > 0 else None
        pdf.image(p.loaded, p.x - bleed, p.y - bleed, p.w + 2 * bleed, p.h + 2 * bleed, clip, rotated=p.rotated)
    if setup.registration != REG_CROSSHAIRS:
        return pdf.tobytes()
    arm, lw = L.MARK_ARM_IN, L.MARK_LINE_PX / DPI
    for mx, my in L.MARKS_IN:
        pdf.line(mx - arm, my, mx + arm, my, lw)
        pdf.line(mx, my - arm, mx, my + arm, lw)
    return pdf.tobytes()


def raster_print(pieces, bleed, scale=0.5, setup=None):
    """A PNG-resolution picture of the print page (for preview.png only; the PDF keeps the originals)."""
    setup = setup or Setup()
    k = DPI * scale
    pg = Image.new("RGB", (int(setup.sheet.w * k), int(setup.sheet.h * k)), "white")
    for p in pieces:
        if p.test:
            continue
        with Image.open(p.file) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
        w, h = round((p.w + 2 * bleed) * k), round((p.h + 2 * bleed) * k)
        im = im.resize((h, w) if p.rotated else (w, h), Image.LANCZOS)
        if p.rotated:
            im = im.rotate(-90, expand=True)
        m = Image.new("L", im.size, 0)
        r = (p.r + bleed) * k if p.r > 0 else 0
        ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
        pg.paste(im, (round((p.x - bleed) * k), round((p.y - bleed) * k)), m)
    d = ImageDraw.Draw(pg)
    for mx, my in (L.MARKS_IN if setup.registration == REG_CROSSHAIRS else []):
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


def cut_marks(carrier=None, setup=None):
    """The registration points in the material's coordinates: the crosshairs, or the sheet's four corners."""
    setup = setup or Setup(sheet=carrier.sheet if carrier else None)
    ox, oy = (carrier.x, carrier.y) if carrier else (0.0, 0.0)
    return [(x + ox, y + oy) for x, y in setup.marks()]


def check_carrier(pieces, tabs, carrier, setup=None):
    """Every cut point must lie inside the sheet (and its margins), none on the carrier."""
    if not carrier:
        return []
    setup = setup or Setup(sheet=carrier.sheet)
    paths, _, _ = cut_geometry(pieces, tabs, carrier)
    m = setup.margin
    x0, y0 = carrier.x + m, carrier.y + m
    x1, y1 = carrier.x + carrier.sheet.w - m, carrier.y + carrier.sheet.h - m
    bad = [n + 1 for n, p in enumerate(paths)
           if any(x < x0 - 1e-9 or x > x1 + 1e-9 or y < y0 - 1e-9 or y > y1 + 1e-9 for x, y in p)]
    return [f"cut path {n} leaves the sheet (cuts are only allowed inside the taped sheet)" for n in bad]


def render_cut_preview(pieces, bleed, with_art=True, scale=0.5, tabs=None, carrier=None, setup=None):
    setup = setup or Setup(sheet=carrier.sheet if carrier else None)
    page = raster_print(pieces, bleed, scale, setup) if with_art else None
    if page is None:
        page = Image.new("RGB", (int(setup.sheet.w * scale * DPI), int(setup.sheet.h * scale * DPI)), "white")
    paths, closed, bridges = cut_geometry(pieces, tabs, carrier)
    im = _preview(page, paths, closed, bridges, scale, carrier, setup)
    d = ImageDraw.Draw(im)
    ox, oy = (carrier.x, carrier.y) if carrier else (0.0, 0.0)
    for p in pieces:
        if p.test:
            label = "TEST SQUARE\n+ TABS" if p._use(tabs) else "TEST\nSQUARE"
            d.text(((p.x + ox) * DPI * scale + 4, (p.y + oy) * DPI * scale + 4), label, fill=(230, 0, 0))
    return im


def _preview(page, paths_in, closed, bridges, scale, carrier=None, setup=None):
    """The page (on the carrier, if any) with the cut lines (red), bridges (green dots) and crosshair
    keep-outs (blue) drawn over it; with corners registration the four corner points get a blue bracket."""
    setup = setup or Setup(sheet=carrier.sheet if carrier else None)
    k = DPI * scale
    if carrier:
        base = Image.new("RGB", (round(carrier.w * k), round(carrier.h * k)), (205, 180, 140))   # poster board
        ImageDraw.Draw(base).rectangle([carrier.x * k - 2, carrier.y * k - 2, (carrier.x + carrier.sheet.w) * k + 1,
                                        (carrier.y + carrier.sheet.h) * k + 1], outline=(90, 70, 40), width=1)
        base.paste(page.convert("RGB"), (round(carrier.x * k), round(carrier.y * k)))
        im = base.convert("RGBA")
    else:
        im = page.convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for n, (mx, my) in enumerate(cut_marks(carrier, setup)):
        if setup.registration == REG_CROSSHAIRS:
            c = L.MARK_CLEAR_IN * k
            d.ellipse([mx * k - c, my * k - c, mx * k + c, my * k + c], outline=(0, 90, 255, 120), width=1)
        else:                                   # a bracket just inside the sheet's corner, for points 1-4
            a = 0.3 * k
            sx, sy = (1 if n % 2 == 0 else -1), (1 if n < 2 else -1)
            d.line([(mx * k + sx * a, my * k + sy * 2), (mx * k + sx * 2, my * k + sy * 2), (mx * k + sx * 2, my * k + sy * a)],
                   fill=(0, 90, 255, 255), width=3)
    for p, cl in zip(paths_in, closed):
        pts = [(x * k, y * k) for x, y in p]
        d.line(pts + ([pts[0]] if cl else []), fill=(230, 0, 0, 255), width=2)
    for bx, by in bridges:
        d.ellipse([bx * k - 3, by * k - 3, bx * k + 3, by * k + 3], outline=(0, 160, 60, 255), width=2)
    return Image.alpha_composite(im, ov).convert("RGB")


REGISTER_CROSSHAIRS = "Register the 4 crosshairs (Quick is fine once the machine is calibrated)."
REGISTER_CORNERS = ("Register on the sheet's own corners (nothing is printed there), in vevor-pnc with the Corners mode: "
                    "set point 1 with the tip on the sheet's top-left corner{on_carrier}; tap \"Move to expected point 4\", "
                    "fine tune within a millimetre or two onto the bottom-right corner and set point 4; then \"Go to point 2\" / "
                    "\"Go to point 3\" (top-right, bottom-left), fine tune and set them, or Skip them: skipped points are "
                    "taken from the model. The head only moves when you tap, and nothing is cut while you calibrate.")


def make_steps(setup, carrier, tabs, has_square=True):
    reg = (REGISTER_CROSSHAIRS if setup.registration == REG_CROSSHAIRS else
           REGISTER_CORNERS.format(on_carrier=" (the sheet's, not the carrier's)" if carrier else ""))
    base = CARRIER_STEPS if carrier else STEPS
    steps = [s.format(cw=carrier.w, ch=carrier.h, x=carrier.x, y=carrier.y, REGISTER=reg,
                      AND_MARKS="and the crosshairs " if setup.registration == REG_CROSSHAIRS else "")
             if carrier else s.replace("{REGISTER}", reg) for s in base]
    if setup.registration == REG_CORNERS:
        steps = [s.replace("Print print.pdf on glossy photo paper at actual size (100 %, no fit to page), photo quality; let the ink dry.",
                           "Print print.pdf on glossy photo paper at actual size (100 %, no fit to page), photo quality; let the ink "
                           "dry. There are no crosshairs: the sheet's corners are the reference, so load the sheet square.")
                 for s in steps]
    if not has_square:
        steps = [("Set blade depth and force on the machine for photo paper (the blade also scores the carrier, so use the "
                  "lightest force that cuts through)." if carrier else "Set blade depth and force on the machine for photo paper.")
                 if "test square" in s else s for s in steps]
    if tabs:
        steps.append(TABS_STEP)
    return steps


def write_job(folder, name, pieces, bleed=0.0, notes="", created=None, warnings=(), tabs=None, carrier=None, setup=None):
    """Check and write the job folder.  pieces: placed Piece list (test squares included, flagged).
    tabs: a Tabs (perforated cut) or None (closed cuts); carrier: a Carrier or None; setup: registration, margin,
    gap and sheet (default: corners on Letter)."""
    setup = setup or Setup(sheet=carrier.sheet if carrier else None)
    if carrier and carrier.sheet is not setup.sheet and (carrier.sheet.w, carrier.sheet.h) != (setup.sheet.w, setup.sheet.h):
        raise LayoutError("the carrier was made for another sheet size")
    problems = check(pieces, bleed, setup) + check_carrier(pieces, tabs, carrier, setup)
    if problems:
        raise LayoutError("; ".join(problems))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "print.pdf").write_bytes(render_print(pieces, bleed, setup))
    paths, closed, _ = cut_geometry(pieces, tabs, carrier)
    note = []
    if tabs:
        note.append(f"tabs: bridges of {tabs.gap:g} in, "
                    + (f"cut segments up to {tabs.cut:g} in" if tabs.cut is not None else
                       f"{tabs.bridges} per side" if tabs.bridges else "1 to 3 per side by side length")
                    + "; open paths are the cut segments; perforation applied because the material has no backing sheet")
    if carrier:
        note.append(f"material: the {carrier.w:g} x {carrier.h:g} in carrier; the sheet's top-left corner is at "
                    f"({carrier.x:g}, {carrier.y:g}) in; paths and crosshairs are in carrier coordinates")
    (folder / "cut.svg").write_text(SJ.cut_svg(paths, cut_marks(carrier, setup),
                                               page_in=(carrier.w, carrier.h) if carrier else (None if setup.sheet.is_letter() else (setup.sheet.w, setup.sheet.h)),
                                               closed=closed, comments=note))
    render_cut_preview(pieces, bleed, tabs=tabs, carrier=carrier, setup=setup).save(folder / "preview.png")
    photos = [p for p in pieces if not p.test]
    created = created or datetime.datetime.now().replace(microsecond=0)
    desc = (f"{len(photos)} photo{'s' if len(photos) != 1 else ''} at true size on a {'letter' if setup.sheet.is_letter() else f'{setup.sheet.w:g} x {setup.sheet.h:g} in'} sheet, "
            f"cut on the {'photo edge' if bleed == 0 else f'cut line with {bleed:g} in bleed'}"
            + (f", as a perforation (bridges of {tabs.gap:g} in)" if tabs else "")
            + (f", the sheet taped on a {carrier.w:g} x {carrier.h:g} in carrier" if carrier else "")
            + ". " + PHOTO_NOTE)
    steps = make_steps(setup, carrier, tabs, any(p.test for p in pieces))
    warnings = list(warnings) + (carrier.warnings() if carrier else []) + setup.warnings()
    job = {"name": name, "created": created.isoformat(), "page": "letter" if setup.sheet.is_letter() else "custom",
           "labels": "none", "kind": "photos", "registration": setup.registration, "margin_in": setup.margin,
           "gap_in": setup.gap, "sheet": setup.sheet.as_dict(),
           "marks_in": [list(m) for m in cut_marks(carrier, setup)], "print": "print.pdf", "cut": "cut.svg",
           "preview": "preview.png", "stickers": len(photos), "bleed_in": bleed,
           "pieces": [{"w_in": p.w, "h_in": p.h, "x_in": p.x, "y_in": p.y, "corner_radius_in": p.r,
                       "test_square": p.test, "rotated": p.rotated,
                       **({"tabs": bool(p._use(tabs))} if tabs else {})} for p in pieces],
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
