"""A collection sheet of decorative label pieces to labels, a mixed set and lid stickers
(`vevor-stickers collection SHEET.png`).

A sheet is a picture of ~25 separate pieces (tall pointed labels, horizontal labels, medallions, small
ornaments, curly dividers) on a cream paper background with a faint halo round each piece.  Per piece:

  split_sheet     background = cream paper joined to the picture's edge (colour tolerance, the paper's
                  texture and gradient are inside it), pieces = what is left, touching pieces told apart
                  by watershed on their eroded cores, specks dropped
  find_plate      the largest blank cream region inside the piece, its shape (ellipse, pill, rounded
                  rectangle, or free) and size
  classify        label (a plate), ornament (small, no plate), divider (long and thin, no plate), medallion
                  (big, no plate)
  render_piece    the piece at its final size, the plate painted clean, the name fitted in the plate
  make_sticker    trace.trace_image(art_mask=...): the cut line round the whole piece plus the border,
                  tips rounded by the offset, and quality_check() on the result

The four projects (by_shape, mixed, lids, tags) are written by make_projects().
"""
import dataclasses
import datetime
import shutil
import types
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import job as J
from . import nest
from . import trace as T
from .geometry import disk, odd
from .layout import DPI, MM

BG_TOL = 24                   # split: a pixel this far (per channel) from the paper colour is not paper
MARKER_R = 4                  # split: pieces are told apart by their cores eroded by this many px
DIVIDER_ASPECT = 2.5          # width / height of a divider (the flourishes are 3 and more, a pill label is 1.5)
SMALL_PX = 120                # a piece whose long side is under this (sheet px) is an ornament
MIN_PIECE_PX = 1500           # split: smaller pieces are specks (sheet px)
CREAM_MIN = (230, 212, 165)   # plate: R, G, B at least this (gold lines are darker in blue), R - B >= CREAM_RB
CREAM_RB = 8
PLATE_TOL = 16                # plate: a pixel within this of the plate colour is plate
PLATE_OPEN_PX = 4             # plate: opening that cuts the plate off thin cream lines
PLATE_MIN_FRAC = 0.04         # plate: at least this fraction of the piece's area
TEXT_MARGIN_MM = 1.6          # the name stays this far inside the plate
MAX_EM_IN, MIN_EM_IN = 0.6, 0.12
INK = (24, 62, 46)            # #183E2E, a shade darker than the art's #1F4D3A
INK_HEX = "#183E2E"
WHITE = (255, 255, 255)
SMALL_TEXT_IN = 0.17          # letters smaller than this (12 pt) warn
MIN_PLATE_IN = 0.9            # a label's plate is at least this wide at final size, else it warns
MIN_TIP_MM = 1.5              # no feature of the cut line (or the art) thinner than this
NEEDLE_MM = 1.5               # a tip thinner than MIN_TIP_MM and longer than this is a needle
BORDER_MM = 0.9               # cream margin between the art and the cut line (was 1.5 mm with the halo in the mask)
EDGE_WHITE_MM = 0.4           # print: everything farther than this from the tight art is painted white

TWINE_MM = 4.0                # twine hole diameter (cut, never printed)
TWINE_CLEAR_MM = 2.5          # paper between the hole and the plate, and between the hole and the cut edge
EAR_MM = 9.0                  # a round tab for the hole when the shape has no room at the top
EAR_LIFT_MM = 2.8             # the ear's (and hole's) centre is this far above the art's top edge
TWINE_ZONE = 0.35             # a hole inside the art must have its centre in this top fraction of the piece
TWINE_BAND_MM = 6.0           # wide labels: the hole goes in the widest run within this of the topmost spot
RING_GOLD = (205, 165, 70)    # the printed ring round the hole
RING_GAP_MM, RING_W_MM = 0.6, 0.5

TALL_IN = 3.4                 # default sizes: a tall label is this high ...
WIDE_IN = 3.2                 # ... a horizontal one this wide
ORNAMENT_IN = 1.4             # lid stickers: the long side
MEDALLION_IN = 2.2
DIVIDER_IN = 2.8
ENLARGE_TO_IN = 1.0           # a label whose plate is narrower is enlarged until it is this wide ...
ENLARGE_CAP = 1.15            # ... but at most by this factor
FONT_DIR = Path(__file__).parent / "fonts"
FONTS = {"marcellus": FONT_DIR / "Marcellus-Regular.ttf", "fondamento": FONT_DIR / "Fondamento-Regular.ttf"}
FONT_FILE = FONTS["marcellus"]

NAMES = ["Lentils", "Chickpeas", "Black Beans", "White Rice", "Basmati Rice", "Quinoa", "Oats", "Flour",
         "Sugar", "Pasta", "Coffee"]

SHAPES = ("ellipse", "pill", "rounded-rect", "lens", "free")
RAGGED = 1.2                  # a plate whose outline is this much longer than its convex hull is ragged
MIN_PLATE_FIT = 0.7           # a plate this unlike any simple shape (a gap between sprigs) is not a plate

LABEL_STEPS = [
    "Print on the half-letter label sheet, actual size (no scaling).",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Cut: the blade runs in the cream margin round each piece, never through the art.",
    "Peel the labels off the backing and stick them on the jars.",
]
CARD_STEPS = [
    "Print on letter cardstock (65 lb), actual size (no scaling).",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Through-cut: all the way through the cardstock, with a backing sheet under it.",
    "Pop out the pieces.",
]

CARD_STEPS_TAGS = CARD_STEPS[:-1] + ["Pop out the tags (and the twine holes), thread twine or ribbon through the hole."]


@dataclass
class Plate:
    mask: np.ndarray             # bool, piece crop size: the plate filled (marks inside included)
    color: tuple                 # RGB, the plate's own cream
    bbox: tuple                  # x, y, w, h in piece px
    shape: str = "free"          # ellipse | pill | rounded-rect | lens | free
    fit: float = 0.0             # IoU of the best simple shape with the plate
    rough: float = 1.0           # outline length / convex hull outline length


@dataclass
class Piece:
    index: int                   # 1-based, reading order on the sheet
    image: Image.Image           # RGB, tight crop, everything outside the piece flattened to bg
    mask: np.ndarray             # bool, the piece filled (no holes)
    bg: tuple
    bbox: tuple                  # x, y, w, h on the sheet
    plate: Plate = None
    cls: str = ""                # label | ornament | divider | medallion
    long_in: float = 0.0         # final size of the long side (set by classify)
    warnings: list = field(default_factory=list)
    unusable: str = ""           # why this piece is not used as what it looks like, if so
    rejected_plate: Plate = None  # a region that looked like a plate but is not one
    cache: dict = field(default_factory=dict, repr=False)   # tight masks and twine spots per final size

    @property
    def tall(self):
        return self.image.height >= 1.6 * self.image.width

    @property
    def aspect(self):
        return self.image.width / self.image.height

    def scale_in(self):
        """inches per sheet px at the piece's final size"""
        return self.long_in / max(self.image.size)

    def size_in(self):
        k = self.scale_in()
        return self.image.width * k, self.image.height * k

    def plate_in(self):
        """(width, height) of the plate's bounding box at final size, inches"""
        if self.plate is None:
            return 0.0, 0.0
        k = self.scale_in()
        return self.plate.bbox[2] * k, self.plate.bbox[3] * k

    def name(self):
        return f"{self.index:02d}-{self.cls}" + (f"-{self.plate.shape}" if self.plate else "")


# --- split ------------------------------------------------------------------------------------------

def background(rgb):
    a = np.asarray(rgb)
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    return tuple(int(v) for v in np.median(edge, axis=0))


def _row_order(boxes):
    """Reading order.  Rows come from the big pieces (centre heights more than 120 px apart start a new
    row); a small piece (an ornament or divider in the margin of the sheet) joins the row nearest to it.
    Inside a row: left to right, then top to bottom."""
    area = [w * h for _, _, w, h in boxes]
    big = [i for i in range(len(boxes)) if area[i] >= 0.25 * max(area)] or list(range(len(boxes)))
    cy = lambda i: boxes[i][1] + boxes[i][3] / 2
    rows = []
    for i in sorted(big, key=cy):
        if rows and cy(i) - np.mean([cy(j) for j in rows[-1]]) <= 120:
            rows[-1].append(i)
        else:
            rows.append([i])
    spans = [(min(boxes[j][1] for j in r), max(boxes[j][1] + boxes[j][3] for j in r)) for r in rows]
    row_of = {}
    for ri, r in enumerate(rows):
        for j in r:
            row_of[j] = ri
    for i in range(len(boxes)):
        if i not in row_of:
            row_of[i] = min(range(len(rows)), key=lambda r: max(spans[r][0] - cy(i), cy(i) - spans[r][1], 0))
    return sorted(range(len(boxes)), key=lambda i: (row_of[i], boxes[i][0] + boxes[i][2] / 2, boxes[i][1]))


def split_sheet(src, bg_tol=BG_TOL, marker_r=MARKER_R, min_px=MIN_PIECE_PX):
    """The pieces of one sheet in reading order.  Paper = near the border colour AND joined to the
    picture's edge (a blank plate, enclosed, is part of its piece)."""
    im = Image.open(src) if not isinstance(src, Image.Image) else src
    rgb = np.array(im.convert("RGB"))
    bg = background(rgb)
    isbg = (np.abs(rgb.astype(np.int16) - np.array(bg, np.int16)).max(axis=2) <= bg_tol).astype(np.uint8)
    n, lab = cv2.connectedComponents(isbg, connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    nonbg = (~np.isin(lab, list(border))).astype(np.uint8)
    nonbg = cv2.morphologyEx(nonbg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # touching pieces (halos in contact): markers = eroded cores, then a watershed inside the art
    cores = cv2.erode(nonbg, disk(2 * marker_r + 1))
    nm, markers = cv2.connectedComponents(cores, connectivity=8)
    ws_in = np.dstack([nonbg * 255] * 3).astype(np.uint8)
    mk = markers.astype(np.int32) + 1
    mk[nonbg == 0] = 1                                   # label 1 = paper
    unknown = (nonbg > 0) & (markers == 0)
    mk[unknown] = 0
    cv2.watershed(ws_in, mk)
    pieces_raw = []
    for k in range(1, nm):
        m = (mk == k + 1) & (nonbg > 0)
        if m.sum() < min_px:
            continue
        # filled, and joined with watershed seam pixels (-1) that belong to this piece's outline
        m = cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        m &= nonbg > 0
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        fill = np.zeros(m.shape, np.uint8)
        cv2.drawContours(fill, cs, -1, 1, -1)
        x, y, w, h = cv2.boundingRect(max(cs, key=cv2.contourArea))
        pieces_raw.append((fill > 0, (x, y, w, h)))
    if not pieces_raw:
        raise ValueError(f"{src}: no pieces found")
    order = _row_order([b for _, b in pieces_raw])
    pieces = []
    for n_, i in enumerate(order, 1):
        fill, (x, y, w, h) = pieces_raw[i]
        pad = 6
        x0, y0 = max(x - pad, 0), max(y - pad, 0)
        x1, y1 = min(x + w + pad, rgb.shape[1]), min(y + h + pad, rgb.shape[0])
        own = cv2.dilate(fill.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0   # keep the anti-aliased edge
        crop = rgb[y0:y1, x0:x1].copy()
        crop[~own[y0:y1, x0:x1]] = bg
        p = Piece(n_, Image.fromarray(crop), fill[y0:y1, x0:x1].copy(), bg, (x0, y0, x1 - x0, y1 - y0), warnings=[])
        p.plate = find_plate(p)
        pieces.append(p)
    return pieces


# --- plate ------------------------------------------------------------------------------------------

def _shape_iou(mask, bbox):
    """Best simple shape for a plate and its IoU: ellipse, pill, rounded rectangle."""
    x, y, w, h = bbox
    best = ("free", 0.0)
    for name, rr in (("ellipse", None), ("pill", 0.5), ("rounded-rect", 0.25), ("lens", -1)):
        s = np.zeros(mask.shape, np.uint8)
        if rr == -1:                       # two arcs meeting in points at top and bottom (or left and right)
            vert = h >= w
            a, b = (w / 2, h / 2) if vert else (h / 2, w / 2)      # a: half width across the points, b: half length
            R = (a * a + b * b) / (2 * a)
            d = R - a
            t = np.linspace(-1, 1, 60)
            ang = np.arcsin(np.clip(b / R, -1, 1)) * t
            right = np.stack([R * np.cos(ang) - d, R * np.sin(ang)], 1)          # arc bulging to +x
            pts = np.concatenate([right, right[::-1] * [-1, 1]])
            pts = pts[:, ::-1] if not vert else pts
            pts = pts + [x + w / 2, y + h / 2]
            cv2.fillPoly(s, [np.round(pts).astype(np.int32)], 1)
        elif rr is None:
            cv2.ellipse(s, (x + w // 2, y + h // 2), (w // 2, h // 2), 0, 0, 360, 1, -1)
        else:
            r = int(min(w, h) * rr)
            cv2.rectangle(s, (x + r, y), (x + w - 1 - r, y + h - 1), 1, -1)
            cv2.rectangle(s, (x, y + r), (x + w - 1, y + h - 1 - r), 1, -1)
            for cx, cy in ((x + r, y + r), (x + w - 1 - r, y + r), (x + r, y + h - 1 - r), (x + w - 1 - r, y + h - 1 - r)):
                cv2.circle(s, (cx, cy), r, 1, -1)
        s = s > 0
        iou = float((s & mask).sum()) / max(int((s | mask).sum()), 1)
        if iou > best[1]:
            best = (name, iou)
    return best


def find_plate(piece):
    """The blank plate: the largest near-cream region inside the piece (light, red clearly above blue),
    grown to everything within PLATE_TOL of its colour, opened to cut thin cream lines, holes filled.
    None if there is no region of at least PLATE_MIN_FRAC of the piece."""
    a = np.array(piece.image).astype(np.int16)
    inner = cv2.erode(piece.mask.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    cand = (inner & (a[:, :, 0] >= CREAM_MIN[0]) & (a[:, :, 1] >= CREAM_MIN[1]) & (a[:, :, 2] >= CREAM_MIN[2])
            & (a[:, :, 0] - a[:, :, 2] >= CREAM_RB)).astype(np.uint8)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, disk(2 * PLATE_OPEN_PX + 1))
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=4)
    if n < 2:
        return None
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    color = np.median(a[lab == k], axis=0)
    close = (inner & (np.abs(a - color).max(axis=2) <= PLATE_TOL)).astype(np.uint8)
    close = cv2.morphologyEx(close, cv2.MORPH_OPEN, disk(2 * PLATE_OPEN_PX + 1))
    n, lab, st, _ = cv2.connectedComponentsWithStats(close, connectivity=4)
    if n < 2:
        return None
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    comp = (lab == k).astype(np.uint8)
    cs, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    big = max(cs, key=cv2.contourArea)
    filled = np.zeros_like(comp)
    cv2.drawContours(filled, [big], -1, 1, -1)
    area = int(filled.sum())
    if area < PLATE_MIN_FRAC * int(piece.mask.sum()):
        return None
    bbox = cv2.boundingRect(big)
    shape, iou = _shape_iou(filled > 0, bbox)
    if iou < 0.88:
        shape = "free"
    hull = cv2.convexHull(big)
    rough = cv2.arcLength(big, True) / max(cv2.arcLength(hull, True), 1)
    return Plate(filled > 0, tuple(int(v) for v in color), bbox, shape, iou, float(rough))


# --- classes and sizes -----------------------------------------------------------------------------

def classify(pieces, tall_in=TALL_IN, wide_in=WIDE_IN, ornament_in=ORNAMENT_IN, medallion_in=MEDALLION_IN,
             divider_in=DIVIDER_IN, min_plate_in=MIN_PLATE_IN):
    """Set cls, long_in and warnings.  A piece with a plate is a label (tall ones tall_in high, the
    others wide_in wide; a label whose plate would be narrower than ENLARGE_TO_IN is enlarged up to
    ENLARGE_CAP times); without a plate: a long thin piece (width/height >= 3) is a divider, a small one
    an ornament, the rest a medallion."""
    for p in pieces:
        p.warnings = [w for w in p.warnings if not w.startswith("plate")]
        w, h = p.image.size
        if w / h >= DIVIDER_ASPECT:
            p.cls, p.long_in = "divider", divider_in
            p.plate = None                    # the cream in a flourish is not a plate
        elif max(w, h) < SMALL_PX:
            p.cls, p.long_in = "ornament", ornament_in
            p.plate = None                    # nor is the cream of a petal
        elif p.plate:
            p.cls = "label"
            p.long_in = tall_in if p.tall else wide_in
            pw = p.plate.bbox[2] * p.scale_in()
            if pw < ENLARGE_TO_IN:
                p.long_in *= min(ENLARGE_TO_IN / pw, ENLARGE_CAP)
            if p.plate.fit < MIN_PLATE_FIT:
                p.cls, p.long_in = "medallion", medallion_in
                p.rejected_plate, p.plate = p.plate, None
                p.unusable = ("no blank plate: the pale centre is a gap between sprigs (it looks nothing like a "
                              "plate), the name would sit on the art; used as a medallion")
                continue
            if p.plate.rough > RAGGED:
                p.warnings.append("plate is a pale patch with a ragged edge, not an outlined plate")
            pw = p.plate.bbox[2] * p.scale_in()
            if pw < min_plate_in:
                p.warnings.append(f"plate is only {pw:.2f} in wide (under {min_plate_in} in): small text")
        else:
            p.cls, p.long_in = "medallion", medallion_in
    return pieces


def table(pieces):
    """The classification as text: index, class, plate shape and size at the chosen sizes."""
    rows = [("#", "class", "piece in", "plate", "plate in", "note")]
    for p in pieces:
        w, h = p.size_in()
        if p.plate:
            pw, ph = p.plate_in()
            pl, pls = p.plate.shape, f"{pw:.2f} x {ph:.2f}"
        else:
            pl, pls = "-", "-"
        rows.append((str(p.index), p.cls + (" (unusable)" if p.unusable else ""), f"{w:.2f} x {h:.2f}", pl, pls,
                     "; ".join(p.warnings + ([p.unusable] if p.unusable else []))))
    wd = [max(len(r[i]) for r in rows) for i in range(6)]
    return "\n".join("  ".join(c.ljust(wd[i]) for i, c in enumerate(r)).rstrip() for r in rows)


# --- the name on the plate --------------------------------------------------------------------------

def _font(path, px):
    for p in (path, FONT_FILE):
        if p:
            try:
                return ImageFont.truetype(str(p), px)
            except OSError:
                continue
    return ImageFont.load_default(px)


def resolve_font(font):
    """'marcellus' / 'fondamento' (bundled), a TTF path, or None (Marcellus)."""
    if not font:
        return FONT_FILE
    if str(font).lower() in FONTS:
        return FONTS[str(font).lower()]
    if not Path(font).exists():
        raise ValueError(f"font not found: {font}")
    return Path(font)


def _configs(name):
    words = name.split()
    out = [[name]]
    if len(words) > 1:
        best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
        out.append([" ".join(words[:best]), " ".join(words[best:])])
    return out


def stroke_px(em):
    """Extra stroke that thickens the hairlines of a display face a little (0 under 40 px)."""
    return int(em // 60)


def fit_name_mask(name, mask, font=None, margin_px=0.0, max_em_px=None, min_em_px=None):
    """Biggest size at which the name's ink lies inside `mask` (bool, the plate at final resolution)
    shrunk by margin_px.  One line, or two balanced lines when there is a space.
    Returns (em_px, lines, cx, cy): draw each line centred ('mm') at (cx, cy + (i - (n-1)/2) * 1.05 em).
    ValueError if even min_em does not fit."""
    m = mask.astype(np.uint8)
    dt = cv2.distanceTransform(np.pad(m, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    inside = dt >= max(margin_px, 0.5)
    ys, xs = np.where(inside)
    if not len(ys):
        raise ValueError(f"{name}: the plate is smaller than its margin")
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    pad = int(0.7 * DPI)
    win = np.pad(inside[y0:y1, x0:x1], pad)
    H, W = win.shape
    centres = [(W / 2, H / 2)]
    cyx = np.argwhere(win).mean(axis=0)
    centres.append((float(cyx[1]), float(cyx[0])))
    max_em = int(max_em_px or MAX_EM_IN * DPI)
    min_em = int(min_em_px or MIN_EM_IN * DPI)
    best = None
    for lines in _configs(name):
        for cx, cy in centres:
            lo, hi, ok = min_em, max_em, None
            while lo <= hi:                       # biggest em that fits (fits get easier as em shrinks)
                em = (lo + hi) // 2
                f = _font(font, em)
                lh = 1.05 * em
                im = Image.new("L", (W, H), 0)
                dr = ImageDraw.Draw(im)
                for i, ln in enumerate(lines):
                    dr.text((cx, cy + (i - (len(lines) - 1) / 2) * lh), ln, font=f, fill=255, anchor="mm",
                            stroke_width=stroke_px(em), stroke_fill=255)
                ink = np.array(im) > 100
                yy, xx = np.where(ink)
                fit = False
                if len(yy):
                    dx = cx - (xx.min() + xx.max()) / 2
                    dy = cy - (yy.min() + yy.max()) / 2
                    sh = np.roll(np.roll(ink, int(round(dy)), axis=0), int(round(dx)), axis=1)
                    fit = not (sh & ~win).any()
                if fit:
                    ok, lo = (em, lines, cx + int(round(dx)), cy + int(round(dy))), em + 1
                else:
                    hi = em - 1
            if ok and (best is None or ok[0] > best[0]):
                best = ok
    if best is None:
        raise ValueError(f"{name}: the name does not fit the plate at {MIN_EM_IN} in")
    em, lines, cx, cy = best
    return em, lines, cx - pad + x0, cy - pad + y0


# --- one piece at its final size -------------------------------------------------------------------

def final_size_px(piece, scale=1.0):
    k = piece.scale_in() * scale * DPI
    return max(int(round(piece.image.width * k)), 8), max(int(round(piece.image.height * k)), 8)


def _plate_final(piece, W, H):
    pm = cv2.resize(piece.plate.mask.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
    return pm


def tight_mask(piece, scale=1.0):
    """The strong part of the piece at its final size (uint8 0/1): trace.refine_art_mask on the picture
    resized to final size, within the loose piece mask; a plate is always part of it.  Cached."""
    W, H = final_size_px(piece, scale)
    key = ("tight", W, H)
    if key not in piece.cache:
        arr = np.array(piece.image.resize((W, H), Image.LANCZOS))
        mk = cv2.resize(piece.mask.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA) >= 0.5
        info = {}
        t = T.refine_art_mask(arr, piece.bg, mk, MM, info)
        if piece.plate:
            t = T.fill_outer(t | ((_plate_final(piece, W, H) >= 0.5) & mk))
        piece.cache[key] = (t.astype(np.uint8), info["threshold"])
    return piece.cache[key][0]


def render_piece(piece, text=None, scale=1.0, font=None, twine=None):
    """The piece at its final size (300 dpi) with everything outside it white (the print margin), the
    plate painted clean and `text` fitted inside it.  twine: a plan from plan_twine, whose gold ring is
    printed (the hole itself is cut by the cut line).  Returns (PIL RGB, mask uint8 at that size, em in
    inches or 0, lines); the mask is the tight art mask."""
    W, H = final_size_px(piece, scale)
    im = piece.image.resize((W, H), Image.LANCZOS)
    arr = np.array(im)
    mask = tight_mask(piece, scale)
    edge = cv2.dilate(mask, disk(odd(2 * EDGE_WHITE_MM * MM))) > 0     # keeps the anti-aliased edge of the art
    arr[~edge] = WHITE
    em_in, lines = 0.0, []
    if piece.plate:
        pm = cv2.resize(piece.plate.mask.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
        arr[pm >= 0.97] = piece.plate.color
        near = np.abs(arr.astype(np.int16) - np.array(piece.plate.color, np.int16)).max(axis=2) <= 40
        arr[(pm >= 0.5) & (pm < 0.97) & near] = piece.plate.color
        im = Image.fromarray(arr)
        if text:
            fpath = resolve_font(font)
            em, lines, cx, cy = fit_name_mask(text, pm >= 0.5, fpath, margin_px=TEXT_MARGIN_MM * MM)
            f = _font(fpath, em)
            d = ImageDraw.Draw(im)
            lh = 1.05 * em
            for i, ln in enumerate(lines):
                d.text((cx, cy + (i - (len(lines) - 1) / 2) * lh), ln, font=f, fill=INK, anchor="mm",
                       stroke_width=stroke_px(em), stroke_fill=INK)
            em_in = em / DPI
    else:
        im = Image.fromarray(arr)
    if twine is not None and twine.get("ring"):
        ss = 4                                       # a smooth ring: drawn at 4x, shrunk
        r0 = (twine["d_mm"] / 2 + RING_GAP_MM) * MM
        r1 = r0 + RING_W_MM * MM
        x, y = twine["x"], twine["y"]
        pad = int(r1 + 3)
        box = (int(x) - pad, int(y) - pad, int(x) + pad + 1, int(y) + pad + 1)
        big = Image.new("L", ((2 * pad + 1) * ss, (2 * pad + 1) * ss), 0)
        cx, cy = (x - box[0] + 0.5) * ss, (y - box[1] + 0.5) * ss
        ImageDraw.Draw(big).ellipse([cx - r1 * ss, cy - r1 * ss, cx + r1 * ss, cy + r1 * ss], fill=255)
        ImageDraw.Draw(big).ellipse([cx - r0 * ss, cy - r0 * ss, cx + r0 * ss, cy + r0 * ss], fill=0)
        a = big.resize((2 * pad + 1, 2 * pad + 1), Image.LANCZOS)
        im.paste(Image.new("RGB", a.size, RING_GOLD), box[:2], a)
    return im, mask, em_in, lines


# --- the twine hole ---------------------------------------------------------------------------------

def plan_twine(piece, scale=1.0, border_mm=BORDER_MM, d_mm=TWINE_MM):
    """Where the twine hole goes, at the piece's final size: a dict with x, y (px in the piece's picture),
    d_mm, ear (None, or the ear's diameter in mm: the cut line is grown by a round tab there), ring
    (print a gold ring), why (text), warn (list).

    A hole in the art: its edge at least TWINE_CLEAR_MM from the plate and from the cut edge (the art's
    edge plus border_mm), centre in the top TWINE_ZONE of the piece.  Tall labels: the spot nearest the
    top centre.  Others: the middle of the widest run of such spots within TWINE_BAND_MM of the topmost one.
    No such spot: an ear (EAR_MM round tab), its centre EAR_LIFT_MM above the art's top edge at the
    middle of the piece, with the hole in its centre."""
    W, H = final_size_px(piece, scale)
    key = ("twine", W, H, border_mm, d_mm)
    if key in piece.cache:
        return piece.cache[key]
    art = tight_mask(piece, scale).astype(np.uint8)
    ys, xs = np.where(art > 0)
    top, bot, left, right = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    cx = (left + right) / 2
    ok = cv2.distanceTransform(np.pad(art, 1), cv2.DIST_L2, 5)[1:-1, 1:-1] >= (d_mm / 2 + TWINE_CLEAR_MM - border_mm) * MM
    plate = None
    if piece.plate:
        plate = _plate_final(piece, W, H) >= 0.5
        dp = cv2.distanceTransform(np.pad((~plate).astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        ok &= dp >= (d_mm / 2 + TWINE_CLEAR_MM) * MM
    ok[int(top + TWINE_ZONE * (bot - top)):] = False
    plan = None
    if ok.any():
        cy_, cx_ = np.where(ok)
        if piece.tall:
            k = int(np.argmin((cy_ - top) + np.abs(cx_ - cx)))
            plan = (float(cx_[k]), float(cy_[k]), "top centre of the tall label")
        else:
            y0 = cy_.min()
            best = None
            for y in range(int(y0), int(y0 + TWINE_BAND_MM * MM) + 1):
                row = np.concatenate([[0], ok[y].astype(np.int8), [0]])
                d = np.diff(row)
                for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
                    if best is None or b - a > best[0]:
                        best = (b - a, y, (a + b - 1) / 2)
            plan = (float(best[2]), float(best[1]), "middle of the widest top-edge area")
    warn = []
    if plan is not None:
        x, y, why = plan
        out = dict(x=x, y=y, d_mm=d_mm, ear=None, ring=True, why=why, warn=warn)
    else:
        cols = art[:, max(int(cx) - int(MM), 0):int(cx) + int(MM) + 1].any(axis=1)
        ytop = int(np.argmax(cols)) if cols.any() else top
        y = ytop - EAR_LIFT_MM * MM
        out = dict(x=float(cx), y=float(y), d_mm=d_mm, ear=EAR_MM, ring=True,
                   why="ear (a round tab) at the top: no room in the art", warn=warn)
        if plate is not None:                # the ear's hole stays clear of the plate
            yy, xx = np.ogrid[:H, :W]
            hole = (xx - out["x"]) ** 2 + (yy - out["y"]) ** 2 <= ((d_mm / 2 + TWINE_CLEAR_MM) * MM) ** 2
            if (hole & plate).any():
                warn.append("the twine hole is closer than 2.5 mm to the plate")
    piece.cache[key] = out
    return out


def make_sticker(piece, text=None, scale=1.0, font=None, border_mm=BORDER_MM, base=None, twine=False):
    """One sticker: a Traced with the cut line round the whole piece.  tr.em_in is the name's size.
    base: the same piece and scale made without a name; the cut line does not depend on the name, so
    only the picture is made again (the quality check is not repeated).
    twine: cut a 4 mm twine hole (plan_twine): in the art, or in an ear grown on the cut line."""
    plan = plan_twine(piece, scale, border_mm) if twine else None
    im, mask, em_in, lines = render_piece(piece, text, scale, font, twine=plan)
    if base is not None:
        ox, oy = base.offset
        canvas = Image.new("RGB", base.image.size, WHITE)
        canvas.paste(im, (-ox, -oy))
        rgba = canvas.convert("RGBA")
        rgba.putalpha(base.image.getchannel("A"))
        tr = dataclasses.replace(base, image=rgba, label=text or base.label)
        tr.tips, tr.art_gap_mm, tr.problems = base.tips, base.art_gap_mm, []
    else:
        kw = {}
        if plan:
            kw["twine"] = (plan["x"], plan["y"], plan["d_mm"])
            if plan["ear"]:
                kw["ear"] = (plan["x"], plan["y"], plan["ear"])
        tr = T.trace_image(im, im.width / DPI, border_mm, label=text or piece.name(), art_mask=mask, clean=True, **kw)
        tr.style = piece.name()
        tr.warnings = [w for w in tr.warnings if "speck" not in w] + list((plan or {}).get("warn", []))
        tr.problems = quality_check(tr, border_mm)
        if tr.problems:
            raise ValueError(f"{piece.name()}: " + "; ".join(tr.problems))
    tr.em_in, tr.lines, tr.piece = em_in, lines, piece
    return tr


# --- quality rules ----------------------------------------------------------------------------------

def _filled(tr):
    f = np.zeros((tr.height, tr.width), np.uint8)
    for p in tr.paths[:tr.n_outer]:
        cv2.fillPoly(f, [p.astype(np.int32)], 1)
    return f


def needles(art, min_tip_mm=MIN_TIP_MM, needle_mm=NEEDLE_MM):
    """Tips of the art thinner than min_tip_mm that run at least needle_mm: [(x, y, length_mm)] in px."""
    a = (art > 0).astype(np.uint8)
    thin = a & (1 - cv2.morphologyEx(a, cv2.MORPH_OPEN, disk(odd(min_tip_mm * MM))))
    n, lab, st, cen = cv2.connectedComponentsWithStats(thin, connectivity=8)
    out = []
    for k in range(1, n):
        pts = np.column_stack(np.where(lab == k))[:, ::-1].astype(np.float32)
        if len(pts) < 5:
            continue
        (cx, cy), (rw, rh), _ = cv2.minAreaRect(pts)
        length = max(rw, rh) / MM
        if length >= needle_mm:
            out.append((float(cen[k][0]), float(cen[k][1]), float(length)))
    return out


def quality_check(tr, border_mm=BORDER_MM):
    """Problems with a traced sticker (empty = fine): the cut line crosses itself, runs closer to the art
    than the border margin allows (never through the art), or has a tip thinner than MIN_TIP_MM.
    Also sets tr.tips = {'needles': [...], 'tip_loss': fraction of the cut shape an opening by
    MIN_TIP_MM would remove}."""
    problems = []
    if T.segments_cross(tr.paths):
        problems.append("the cut line crosses itself")
    cut = _filled(tr)
    art = tr.art.astype(np.uint8)
    if art.shape == cut.shape:
        if (art & (1 - cut)).any():
            problems.append("the cut line runs through the art")
        dt = cv2.distanceTransform(np.pad(cut, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        gap = float(dt[art > 0].min()) / MM if (art > 0).any() else 99.0
        tr.art_gap_mm = gap
        if gap < border_mm - 0.4:
            problems.append(f"the cut line is only {gap:.2f} mm from the art (margin {border_mm} mm)")
    opened = cv2.morphologyEx(cut, cv2.MORPH_OPEN, disk(odd(MIN_TIP_MM * MM)))
    loss = 1 - float(opened.sum()) / max(float(cut.sum()), 1)
    tr.tips = {"needles": needles(art), "tip_loss": loss}
    if loss > 0.002:
        problems.append(f"the cut shape has tips thinner than {MIN_TIP_MM} mm ({loss:.2%} of its area)")
    return problems


# --- names to shapes --------------------------------------------------------------------------------

def fit_em_in(piece, name, scale=1.0, font=None):
    """Size (inches) the name gets on this piece's plate, 0 if it does not fit or there is no plate."""
    if not piece.plate:
        return 0.0
    W, H = final_size_px(piece, scale)
    pm = cv2.resize(piece.plate.mask.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA) >= 0.5
    try:
        return fit_name_mask(name, pm, resolve_font(font), margin_px=TEXT_MARGIN_MM * MM)[0] / DPI
    except ValueError:
        return 0.0


def assign_shapes(names, pieces, em, avoid=None, cap_in=0.45):
    """One shape per name, all different (while there are enough shapes): the longest names first, each
    takes the unused shape where it gets the biggest letters (capped at cap_in: past that a bigger plate
    gains nothing), ties to the bigger plate.  avoid: {name: piece index} shapes a name must not get.
    Returns {name: piece}."""
    avoid = avoid or {}
    order = sorted(names, key=lambda n: (-len(n), n))
    free = list(pieces)
    out = {}
    for n in order:
        ok = [p for p in free if em[(n, p.index)] > 0 and p.index != avoid.get(n)]
        if not ok:
            ok = [p for p in (free or pieces) if em[(n, p.index)] > 0] or list(pieces)
        best = max(ok, key=lambda p: (round(min(em[(n, p.index)], cap_in), 3), p.plate.mask.sum() * p.scale_in() ** 2))
        out[n] = best
        if best in free:
            free.remove(best)
    return out


def rotate_assignment(names, first, em, cap_in=0.45):
    """A second assignment of the same shapes in which no name keeps its shape: the shapes, in the order
    of the names (longest first), turned by r places; the r with the best letters (sum of em capped at
    cap_in).  With one shape or one name nothing can change and the first assignment is returned."""
    order = sorted(names, key=lambda n: (-len(n), n))
    shapes = [first[n] for n in order]
    if len(set(p.index for p in shapes)) < 2:
        return dict(first)
    best = None
    for r in range(1, len(order)):
        cand = {n: shapes[(i + r) % len(order)] for i, n in enumerate(order)}
        if any(cand[n].index == first[n].index for n in names):
            continue
        score = sum(min(em[(n, cand[n].index)], cap_in) if em[(n, cand[n].index)] > 0 else -1 for n in names)
        if best is None or score > best[0]:
            best = (score, cand)
    return best[1] if best else dict(first)


def labels_in(pieces):
    return [p for p in pieces if p.cls == "label" and not p.unusable]


# --- pages ------------------------------------------------------------------------------------------

def _paper_key(paper):
    if paper in ("labels", "labels-2x-half-letter"):
        return "labels-2x-half-letter"
    if paper in ("cardstock", "cardstock-65lb"):
        return "cardstock-65lb"
    raise ValueError(f"--paper is labels or cardstock-65lb, not {paper!r}")


def _pack(stickers, key):
    return nest.pack(stickers, marks=J.L.MARKS_IN, seam=key.startswith("labels"))


def fill_page(stickers, key, limit=400):
    """The most stickers that still make one page, equal numbers of each kind (then extra ones in turn
    while they fit): [Placed].  The upper bound for the search comes from the stickers' areas."""
    def seq(r, extra=0):
        return [st for st in stickers] * r + stickers[:extra]
    if len(_pack(seq(1), key)) > 1:
        raise ValueError("not even one of each fits on a page")
    area = sum(cv2.contourArea(st.paths[0].astype(np.float32)) for st in stickers) / len(stickers)
    usable = (J.L.W - 2 * 0.35 * DPI) * (J.L.H - 2 * 0.35 * DPI)
    lo, hi = 1, min(max(int(usable / max(area, 1) / len(stickers)) + 1, 2), limit)
    best = 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if len(_pack(seq(mid), key)) == 1:
            best, lo = mid, mid + 1
        else:
            hi = mid - 1
    extra = 0
    for i in range(1, len(stickers)):
        if len(_pack(seq(best, i), key)) == 1:
            extra = i
        else:
            break
    return _pack(seq(best, extra), key)[0]


def mixed_scale(pieces_by_page, key, font, cache=None, border_mm=BORDER_MM, lo=0.5, step=0.01, twine=False):
    """Largest scale (<= 1) at which every page of the mixed set is one letter sheet.  The cut shapes do
    not depend on the names, so the test uses the pieces without text (cache: {(piece index, scale): Traced}).
    A first guess comes from the full-size cut lines scaled down (cheap); it is then checked with real
    cut lines and lowered by `step` until it holds."""
    cache = {} if cache is None else cache

    def real(p, f):
        k = (p.index, round(f, 4), twine)
        if k not in cache:
            cache[k] = make_sticker(p, None, f, font, border_mm, twine=twine)
        return cache[k]

    def proxy(p, f):
        b = real(p, 1.0)
        return types.SimpleNamespace(width=int(np.ceil(b.width * f)) + 1, height=int(np.ceil(b.height * f)) + 1,
                                     n_outer=b.n_outer, paths=[(q * f).astype(np.int64) for q in b.paths])

    def fits(f, mk):
        return all(len(_pack([mk(p, f) for p in page], key)) == 1 for page in pieces_by_page)

    if fits(1.0, real):
        return 1.0
    if not fits(lo, proxy):
        raise ValueError(f"the mixed set does not fit one page even at {lo:.0%} size")
    a, b = lo, 1.0
    for _ in range(10):
        mid = (a + b) / 2
        a, b = (mid, b) if fits(mid, proxy) else (a, mid)
    f = round(a, 2)
    while f > lo and not fits(f, real):
        f = round(f - step, 2)
    if f <= lo and not fits(f, real):
        raise ValueError(f"the mixed set does not fit one page even at {lo:.0%} size")
    return f


def _unique_pid(base, used):
    pid, n = base, 2
    while pid in used:
        pid, n = f"{base}-{n}", n + 1
    used.add(pid)
    return pid


def make_projects(sheet, names=None, paper="labels", font=None, tall_in=TALL_IN, wide_in=WIDE_IN,
                  ornament_in=ORNAMENT_IN, divider_in=DIVIDER_IN, medallion_in=MEDALLION_IN,
                  slug_prefix="nouveau", jobs_dir=None, date=None, overwrite=False, blank_preview=False,
                  log=print, hole=None):
    """Split the sheet and write four projects (new folders; an existing one is an error unless
    overwrite): by shape, mixed set, lid stickers, hang tags (the mixed set on cardstock with twine holes).
    hole: a twine hole in every label of by-shape and mixed (default: on for cardstock, off for labels;
    off, the mixed set gets a second pair of pages "with twine holes").
    Returns {'by-shape': folder, 'mixed': ..., 'lids': ..., 'tags': ...}."""
    key = _paper_key(paper)
    names = list(names or NAMES)
    if not names:
        raise ValueError("give at least one name")
    steps = LABEL_STEPS if key.startswith("labels") else CARD_STEPS
    hole = (not key.startswith("labels")) if hole is None else bool(hole)
    date = date or datetime.date.today().isoformat()
    base = J.jobs_dir(jobs_dir)
    folders = {"by-shape": base / f"{date}-{slug_prefix}-labels-by-shape",
               "mixed": base / f"{date}-{slug_prefix}-labels-mixed-set",
               "lids": base / f"{date}-{slug_prefix}-lid-stickers",
               "tags": base / f"{date}-{slug_prefix}-hang-tags"}
    for f in folders.values():
        if f.exists() and not overwrite:
            raise FileExistsError(f"{f} exists (use --overwrite, or --slug for a new job)")
    pieces = classify(split_sheet(sheet), tall_in, wide_in, ornament_in, medallion_in, divider_in)
    log(table(pieces))
    labels = labels_in(pieces)
    if not labels:
        raise ValueError("no label with a blank plate found on this sheet")
    for p in pieces:
        for w in p.warnings:
            log(f"WARNING piece {p.index} ({p.cls}): {w}")
        if p.unusable:
            log(f"NOTE piece {p.index}: {p.unusable}")
    made = datetime.datetime.now().replace(microsecond=0)
    used = set()

    # 1. one shape per page, every name on it
    pages = []
    for p in labels:
        sts = []
        base = make_sticker(p, None, 1.0, font, twine=hole)
        for nm in names:
            st = make_sticker(p, nm, 1.0, font, base=base, twine=hole)
            if st.em_in < SMALL_TEXT_IN:
                log(f"WARNING piece {p.index}: {nm!r} is only {st.em_in:.2f} in tall on this plate (small text)")
            sts.append(st)
        sheets = _pack(sts, key)
        pid0 = _unique_pid(f"label-{p.index:02d}", used)
        w, h = p.size_in()
        title0 = f"Label {p.index:02d}: {p.plate.shape}, {w:.1f} x {h:.1f} in"
        for k, placed in enumerate(sheets):
            pid = pid0 if len(sheets) == 1 else f"{pid0}-{k + 1}"
            title = title0 if len(sheets) == 1 else f"{title0} ({k + 1}/{len(sheets)})"
            pages.append((pid, title, placed, f"{len(placed)} labels of shape {p.index}"))
    _write(folders["by-shape"], "Nouveau labels: one shape per page", pages, made, key, steps,
           "One page for every label shape on the collection sheet, filled with all the names: pick the shape, "
           "print the page, cut it.", blank_preview, log)

    # 2. the mixed set: every name its own shape, two assignments
    em = {(n, p.index): fit_em_in(p, n, 1.0, font) for n in names for p in labels}
    if len(names) > len(labels):
        log(f"WARNING {len(names)} names but only {len(labels)} label shapes: some shapes are used twice")
    pool = sorted(labels, key=lambda p: -p.plate.mask.sum() * p.scale_in() ** 2)[:max(len(names), 1)]
    left_out = [p.index for p in labels if p not in pool]
    if left_out:
        log(f"NOTE mixed set: the shapes with the smallest plates ({', '.join(map(str, left_out))}) are left out")
    a1 = assign_shapes(names, pool, em)
    a2 = rotate_assignment(names, a1, em)
    cache = {}

    def mixed_pages(with_hole, suffix="", key=key):
        f = mixed_scale([[a1[n] for n in names], [a2[n] for n in names]], key, font, cache, twine=with_hole)
        if f < 1.0:
            log(f"NOTE the mixed set{' with twine holes' if with_hole else ''} is printed at {f:.0%} of the other "
                "pages' size so that each page is one sheet")
        out = []
        for tag, a in (("a", a1), ("b", a2)):
            sts, small = [], []
            for n in names:
                k = (a[n].index, round(f, 4), with_hole)
                if k not in cache:
                    cache[k] = make_sticker(a[n], None, f, font, twine=with_hole)
                st = make_sticker(a[n], n, f, font, base=cache[k], twine=with_hole)
                pw = a[n].plate_in()[0] * f
                if st.em_in < SMALL_TEXT_IN or pw < MIN_PLATE_IN:
                    small.append(f"{n} (shape {a[n].index}: plate {pw:.2f} in, letters {st.em_in:.2f} in)")
                sts.append(st)
            if small:
                log(f"WARNING mixed set {tag.upper()}{suffix}: small plates or letters: " + "; ".join(small))
            desc = "; ".join(f"{n}: shape {a[n].index}" for n in names)
            for placed in _pack(sts, key):
                out.append((tag, placed, desc))
        return out

    pages, used = [], set()
    for tag, placed, desc in mixed_pages(hole):
        pages.append((_unique_pid(f"mixed-{tag}" + ("-holes" if hole else ""), used),
                      f"Mixed set {tag.upper()}" + (" (with twine holes)" if hole else ""), placed, desc))
    if not hole:
        for tag, placed, desc in mixed_pages(True, " with twine holes"):
            pages.append((_unique_pid(f"mixed-{tag}-holes", used), f"Mixed set {tag.upper()} (with twine holes)",
                          placed, desc))
    _write(folders["mixed"], "Nouveau labels: the mixed set", pages, made, key, steps,
           "One page where every name has its own shape, long names on the biggest plates, so every jar is "
           "different and the set is still one family; page B is the same set with another assignment."
           + ("" if hole else " The pages \"with twine holes\" are the same set with a 4 mm hole at the top of "
              "every label (a small round tab where the shape has no room): print them for hang tags."),
           blank_preview, log)

    # 2b. hang tags: the mixed set with twine holes on cardstock
    ckey = "cardstock-65lb"
    if key == ckey and hole:
        tag_pages = [(pid, title.replace("Mixed set", "Hang tags"), placed, desc) for pid, title, placed, desc in pages]
    else:
        tag_pages, used = [], set()
        for tag, placed, desc in mixed_pages(True, " (hang tags)", key=ckey):
            tag_pages.append((_unique_pid(f"tags-{tag}", used), f"Hang tags {tag.upper()}", placed, desc))
    _write(folders["tags"], "Nouveau hang tags (with twine holes)", tag_pages, made, ckey, CARD_STEPS_TAGS,
           "The mixed set on cardstock with a 4 mm twine hole at the top of every tag: each name its own shape, "
           "page B another assignment. Thread twine or ribbon through the hole.", blank_preview, log)

    # 3. lid stickers: ornaments, flourishes, medallions
    pages, used = [], set()
    for cls, title, desc in (("ornament", "Ornaments", "small round, flower, diamond and leaf stickers for lids"),
                             ("divider", "Flourishes", "curly dividers, one under or beside each label"),
                             ("medallion", "Medallions", "bigger decorative pieces without a plate: lids and jar fronts")):
        group = [p for p in pieces if p.cls == cls]
        if not group:
            continue
        sts = [make_sticker(p, None, 1.0, font) for p in group]
        placed = fill_page(sts, key)
        pages.append((_unique_pid(cls, used), title, placed, f"{len(placed)} stickers: {desc}"))
    _write(folders["lids"], "Nouveau lid stickers", pages, made, key, steps,
           "The collection's small ornaments, curly flourishes and medallions as decorative stickers, no text.",
           blank_preview, log)
    return folders


def _write(folder, name, pages, made, key, steps, description, blank_preview, log):
    if folder.exists():
        shutil.rmtree(folder)
    job = J.write_project(folder, name, pages, created=made, description=description,
                          blank_preview=blank_preview, steps=steps, paper=key)
    log(f"{folder}  ({len(job['pages'])} pages)")
    return job
