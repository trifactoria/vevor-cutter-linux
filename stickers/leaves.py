"""Leaf-shaped hang tags from sheets of leaf pictures (`vevor-stickers leaves`).

A sheet is a picture of separate leaves on a plain background (3 columns x 2 rows, flat colours, a
dark outline, a small round hole at the stem tip, a blank cream oval plate in the middle).  Per leaf:

  split_sheet   connected components of non-background, sorted row-major
  find_plate    the largest near-cream region inside the leaf, as an axis-aligned ellipse
  render_leaf   the leaf at its final size, the plate painted clean, the name fitted inside the
                ellipse (one line, or two for long names)
  trace.trace_image(keep_holes_near_top=True)  the cut line, with the stem hole cut (>= 3.5 mm,
                else 4 mm)

make_project writes one multi-page cardstock project, one page (or more) per leaf type.
"""
import datetime
import shutil
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import job as J
from . import nest
from . import trace as T
from .layout import DPI, MM

WIDTH_IN = 1.8
MAX_HEIGHT_IN = 3.0          # a narrow leaf is scaled down until it is no taller than this
BG_TOL = 12                  # split: a pixel this far from the background colour is leaf
JOIN_PX = 5                  # split: pieces closer than this belong to one leaf (olive sprigs)
MIN_LEAF_PX = 4000           # split: smaller pieces are specks
TRACE_BG_TOL = 10            # tracing: the cream plate (24 off white) must not count as background
CREAM_MIN = (235, 228, 200)  # plate: R, G, B at least this, and R - B >= CREAM_RB
CREAM_RB = 10
PLATE_TOL = 14               # plate: a pixel within this of the plate colour is plate
TEXT_MARGIN_MM = 1.6         # the name stays this far inside the plate ellipse
MAX_EM_IN, MIN_EM_IN = 0.6, 0.1
INK = (42, 34, 48)
FONT_FILE = Path(__file__).parent / "fonts" / "Fondamento-Regular.ttf"
PAPER = "cardstock-65lb"

DEFAULT_LEAF_NAMES = {
    "leaves-a.png": ["oak", "maple", "ginkgo", "birch", "holly", "magnolia"],
    "leaves-b.png": ["willow", "aspen", "beech", "bay-laurel", "eucalyptus", "olive"],
}
SINGLE_NAMES = {"baylaurel": "bay-laurel"}     # file stem -> leaf type, for single-leaf files
SINGLE_MAX_HEIGHT_IN = 3.2   # single-leaf tags: never taller than this
MIN_PLATE_IN = 0.9           # warn when the plate (its narrow side) is smaller than this
# shapes that did not come out well in the sample sheets (the contact sheet shows why)
WEAK = {"ginkgo": "the shape is more a fan with a fork than a ginkgo leaf",
        "olive": "the olive leaf is a pointed spike with loose sprigs, the sprigs are cut as one piece"}

TAG_STEPS = [
    "Print on letter cardstock (65 lb), actual size (no scaling), single-sided: the back stays plain.",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Through-cut: all the way through the cardstock, with a backing sheet under it.",
    "Pop out the tags and the small round hole at each stem; thread twine through it.",
]


@dataclass
class Leaf:
    name: str                    # leaf type, "oak"
    image: Image.Image           # RGB, tight crop, other leaves and the background flattened to bg
    bg: tuple                    # background colour
    source: str = ""
    plate: tuple = None          # (cx, cy, a, b) in image px, a and b the half axes
    plate_mask: np.ndarray = None  # bool, the plate region filled (marks inside included)
    plate_color: tuple = (254, 248, 231)
    warnings: list = None


def background(rgb):
    a = np.asarray(rgb)
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    return tuple(int(v) for v in np.median(edge, axis=0))


def default_leaf_names(path, n):
    base = Path(str(path)).name.lower()
    names = DEFAULT_LEAF_NAMES.get(base)
    if names and len(names) == n:
        return list(names)
    stem = Path(base).stem
    if n == 1:
        return [SINGLE_NAMES.get(stem, stem)]
    return [f"{stem}-{i + 1}" for i in range(n)]


def split_sheet(src, names=None, cols=3, bg_tol=BG_TOL, single=None):
    """The separate leaves of one sheet, sorted row-major (rows by centre height, then left to right).
    names: leaf type per leaf in that order (default: the table for this file name)."""
    im = Image.open(src) if not isinstance(src, Image.Image) else src
    rgb = np.array(im.convert("RGB"))
    bg = background(rgb)
    nonbg = (np.abs(rgb.astype(np.int16) - np.array(bg, np.int16)).max(axis=2) > bg_tol).astype(np.uint8)
    joined = cv2.dilate(nonbg, np.ones((JOIN_PX, JOIN_PX), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(joined, connectivity=8)
    keep = [k for k in range(1, n) if st[k, cv2.CC_STAT_AREA] >= MIN_LEAF_PX]
    if not keep:
        raise ValueError(f"{src}: no leaves found")
    if single and len(keep) > 1:           # --single: the biggest piece is the leaf, the rest is halo or dust
        keep = [max(keep, key=lambda k: st[k, cv2.CC_STAT_AREA])]
    cols = max(1, min(cols, len(keep)))
    keep.sort(key=lambda k: cen[k][1])
    rows = [sorted(keep[i:i + cols], key=lambda k: cen[k][0]) for i in range(0, len(keep), cols)]
    order = [k for r in rows for k in r]
    if names is None:
        names = default_leaf_names(src if not isinstance(src, Image.Image) else "", len(order))
    if len(names) != len(order):
        raise ValueError(f"{src}: found {len(order)} leaves but {len(names)} leaf names")
    leaves = []
    for k, nm in zip(order, names):
        x, y, w, h = st[k, :4]
        own = cv2.dilate((lab == k).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        pad = 6
        x0, y0, x1, y1 = max(x - pad, 0), max(y - pad, 0), min(x + w + pad, rgb.shape[1]), min(y + h + pad, rgb.shape[0])
        crop = rgb[y0:y1, x0:x1].copy()
        crop[~own[y0:y1, x0:x1]] = bg
        leaf = Leaf(nm, Image.fromarray(crop), bg, source=str(src) if not isinstance(src, Image.Image) else "",
                    warnings=[])
        find_plate(leaf)
        leaves.append(leaf)
    return leaves


def find_plate(leaf):
    """The plate: the largest near-cream region of the leaf (R, G, B light, R well above B: cream, not
    white).  Sets leaf.plate (centre and half axes of the bounding ellipse), plate_mask and plate_color."""
    a = np.array(leaf.image).astype(np.int16)
    cand = ((a[:, :, 0] >= CREAM_MIN[0]) & (a[:, :, 1] >= CREAM_MIN[1]) & (a[:, :, 2] >= CREAM_MIN[2])
            & (a[:, :, 0] - a[:, :, 2] >= CREAM_RB)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=4)
    if n < 2:
        raise ValueError(f"{leaf.name}: no cream plate found")
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    color = np.median(a[lab == k], axis=0)
    close = (np.abs(a - color).max(axis=2) <= PLATE_TOL).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(close, connectivity=4)
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    comp = (lab == k).astype(np.uint8)
    cs, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    big = max(cs, key=cv2.contourArea)
    filled = np.zeros_like(comp)
    cv2.drawContours(filled, [big], -1, 1, -1)
    x, y, w, h = cv2.boundingRect(big)
    leaf.plate = (x + w / 2 - 0.5, y + h / 2 - 0.5, w / 2, h / 2)
    leaf.plate_mask = filled > 0
    leaf.plate_color = tuple(int(v) for v in color)
    ell = np.zeros_like(comp)
    cv2.ellipse(ell, (int(round(leaf.plate[0])), int(round(leaf.plate[1]))), (int(w / 2), int(h / 2)), 0, 0, 360, 1, -1)
    frac = float((ell & filled).sum()) / max(int(ell.sum()), 1)
    if frac < 0.9:
        leaf.warnings.append(f"the plate is only {frac:.0%} an ellipse")
    return leaf.plate


def _font(path, px):
    for p in (path, FONT_FILE):
        if p:
            try:
                return ImageFont.truetype(str(p), px)
            except OSError:
                continue
    return ImageFont.load_default(px)


def _configs(name):
    words = name.split()
    out = [[name]]
    if len(words) > 1:
        best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
        out.append([" ".join(words[:best]), " ".join(words[best:])])
    return out


def fit_name(name, a, b, font=None, margin_px=0.0, max_em_px=None, min_em_px=None):
    """Biggest font size at which the name lies inside the ellipse with half axes (a, b) less margin_px.
    Returns (em_px, lines, dx, dy): the text is drawn centred on the ellipse centre plus (dx, dy)
    (its ink is centred in the ellipse).  One line, or two when there is a space.  ValueError if even
    the smallest size does not fit."""
    ra, rb = a - margin_px, b - margin_px
    max_em = max_em_px or MAX_EM_IN * DPI
    min_em = min_em_px or MIN_EM_IN * DPI
    pad = int(max_em * 2)
    W, H = int(2 * ra) + 2 * pad, int(2 * rb) + 2 * pad
    yy, xx = np.mgrid[0:H, 0:W]
    cx, cy = W / 2, H / 2
    inside = ((xx - cx) / ra) ** 2 + ((yy - cy) / rb) ** 2 <= 1.0
    best = None
    for lines in _configs(name):
        em = int(max_em)
        while em >= min_em:
            f = _font(font, em)
            lh = 1.05 * em
            im = Image.new("L", (W, H), 0)
            dr = ImageDraw.Draw(im)
            for i, ln in enumerate(lines):
                dr.text((cx, cy + (i - (len(lines) - 1) / 2) * lh), ln, font=f, fill=255, anchor="mm")
            ink = np.array(im) > 100
            ys, xs = np.where(ink)
            if len(ys):
                dx = cx - (xs.min() + xs.max()) / 2
                dy = cy - (ys.min() + ys.max()) / 2
                m = np.roll(np.roll(ink, int(round(dy)), axis=0), int(round(dx)), axis=1)
                if not (m & ~inside).any():
                    if best is None or em > best[0]:
                        best = (em, lines, int(round(dx)), int(round(dy)))
                    break
            em = int(em * 0.96) if em > 40 else em - 1
    if best is None:
        raise ValueError(f"{name}: the name does not fit the plate at {MIN_EM_IN} in")
    return best


def scale_for(leaf, width_in=WIDTH_IN, max_height_in=MAX_HEIGHT_IN):
    """Final width in inches of the leaf's picture: width_in, less if that would make it taller than
    max_height_in."""
    w, h = leaf.image.size
    return min(width_in, max_height_in * w / h)


def render_leaf(leaf, text, width_in=WIDTH_IN, max_height_in=MAX_HEIGHT_IN, font=None):
    """The leaf picture at its final size (width_in wide, 300 dpi) with the plate painted clean and
    `text` fitted inside it.  Returns (PIL RGB image, width_in used, em in inches)."""
    w_in = scale_for(leaf, width_in, max_height_in)
    W = max(int(round(w_in * DPI)), 8)
    k = W / leaf.image.width
    H = max(int(round(leaf.image.height * k)), 8)
    im = leaf.image.resize((W, H), Image.LANCZOS)
    cx, cy, a, b = leaf.plate
    cx, cy, a, b = cx * k + 0.5 * k, cy * k + 0.5 * k, a * k, b * k
    pm = cv2.resize(leaf.plate_mask.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
    arr = np.array(im)
    arr[pm >= 0.97] = leaf.plate_color
    # the soft edge: pixels over half plate go to the plate colour only where they are not dark ink
    edge = (pm >= 0.5) & (pm < 0.97)
    near = np.abs(arr.astype(np.int16) - np.array(leaf.plate_color, np.int16)).max(axis=2) <= 40
    arr[edge & near] = leaf.plate_color
    im = Image.fromarray(arr)
    em, lines, dx, dy = fit_name(text, a, b, font, margin_px=TEXT_MARGIN_MM * MM)
    f = _font(font, em)
    lh = 1.05 * em
    # fit_name measured on a canvas centred on the ellipse: same offsets here
    d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        d.text((cx + dx, cy + dy + (i - (len(lines) - 1) / 2) * lh), ln, font=f, fill=INK, anchor="mm")
    return im, w_in, em / DPI


def make_sticker(leaf, text, width_in=WIDTH_IN, max_height_in=MAX_HEIGHT_IN, font=None, border_mm=T.BORDER_MM):
    """One tag: a Traced sticker with the stem hole.  Its label is the name."""
    im, w_in, em = render_leaf(leaf, text, width_in, max_height_in, font)
    tr = T.trace_image(im, w_in, border_mm, label=text, bg_tol=TRACE_BG_TOL, keep_holes_near_top=True,
                      clean=True)
    tr.style = leaf.name
    tr.warnings = [w for w in tr.warnings if "speck" not in w]    # the halo round the AI pictures
    if tr.top_hole is None:
        raise ValueError(f"{leaf.name}: no stem hole found at the top of the leaf")
    return tr


# --- pictures -----------------------------------------------------------------------------------------

def plate_picture(leaves, cols=3, panel_w=420):
    """The split leaves side by side with the detected plate ellipse (red) and its name."""
    panels = []
    for lf in leaves:
        im = lf.image.copy()
        d = ImageDraw.Draw(im)
        cx, cy, a, b = lf.plate
        d.ellipse([cx - a, cy - b, cx + a, cy + b], outline=(230, 0, 0), width=3)
        d.text((6, 4), lf.name, fill=(0, 0, 0), font=ImageFont.load_default(18))
        k = panel_w / max(im.size)
        panels.append(im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS))
    rows = [panels[i:i + cols] for i in range(0, len(panels), cols)]
    ph = max(p.height for p in panels)
    out = Image.new("RGB", (cols * (panel_w + 8) + 8, len(rows) * (ph + 8) + 8), (255, 255, 255))
    for r, row in enumerate(rows):
        for c, p in enumerate(row):
            out.paste(p, (8 + c * (panel_w + 8) + (panel_w - p.width) // 2, 8 + r * (ph + 8) + (ph - p.height) // 2))
    return out


def contact_sheet(stickers, cols=4, cell=330):
    """The tags on white with the cut line (red) and the stem hole, the leaf type under each."""
    cells = []
    for st in stickers:
        im = Image.new("RGB", st.image.size, "white")
        im.paste(st.image, (0, 0), st.image)
        d = ImageDraw.Draw(im)
        for p in st.paths:
            pts = [tuple(q) for q in p.tolist()]
            d.line(pts + [pts[0]], fill=(230, 0, 0), width=3)
        k = (cell - 40) / max(im.size)
        cells.append((im.resize((max(int(im.width * k), 1), max(int(im.height * k), 1)), Image.LANCZOS), st.style))
    rows = (len(cells) + cols - 1) // cols
    out = Image.new("RGB", (cols * cell, rows * (cell + 24)), "white")
    d = ImageDraw.Draw(out)
    for i, (im, nm) in enumerate(cells):
        x, y = (i % cols) * cell, (i // cols) * (cell + 24)
        out.paste(im, (x + (cell - im.width) // 2, y + 8 + (cell - 40 - im.height) // 2))
        label = nm + (" (weak)" if nm in WEAK else "")
        d.text((x + cell // 2, y + cell - 10), label, fill=(0, 0, 0), font=ImageFont.load_default(18), anchor="mm")
    return out


# --- the project ------------------------------------------------------------------------------------

def read_names(names=None, names_file=None):
    out = []
    if names_file:
        out += [ln.strip() for ln in Path(names_file).read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    if names:
        out += [n.strip() for n in names.split(",") if n.strip()]
    if not out:
        raise ValueError("give the tag names (--names \"A,B,C\" or --names-file FILE)")
    return out


def parse_only(items):
    """['coffee=Coffee*6', 'x=A,B'] -> {'coffee': ['Coffee']*6, 'x': ['A', 'B']}"""
    out = {}
    for it in items or []:
        if "=" not in it:
            raise ValueError(f"--only wants LEAF=NAME[*N],...: {it!r}")
        leaf, rest = it.split("=", 1)
        lst = []
        for n in (x.strip() for x in rest.split(",") if x.strip()):
            n, _, c = n.partition("*")
            lst += [n.strip()] * (int(c) if c else 1)
        out[leaf.strip()] = lst
    return out


def make_project(sheets, names, leaf_names=None, width_in=WIDTH_IN, font=None, paper=PAPER,
                 max_height_in=None, name="Leaf tags (AI sheets)", slug="leaf-tags-ai-sheets",
                 single=None, overrides=None,
                 jobs_dir=None, date=None, overwrite=False, blank_preview=False, description=None, log=print):
    """One project folder: a page per leaf type (more if the names do not fit on one sheet)."""
    from pnc import papers
    if paper not in papers.PAPERS:
        raise ValueError(f"unknown paper {paper!r} (one of {', '.join(papers.PAPERS)})")
    if not names:
        raise ValueError("give at least one name")
    folder = J.jobs_dir(jobs_dir) / f"{date or datetime.date.today().isoformat()}-{slug}"
    if folder.exists() and not overwrite:
        raise FileExistsError(f"{folder} exists (use --overwrite, or --slug for a new job)")
    leaves = []
    for sheet in sheets:
        leaves += split_sheet(sheet, single=True if single else None)
    is_single = len(leaves) == len(sheets)      # one leaf per file
    if max_height_in is None:
        max_height_in = (SINGLE_MAX_HEIGHT_IN - 2 * T.BORDER_MM / 25.4) if is_single else MAX_HEIGHT_IN   # cut line included
    overrides = {J.slugify(k): v for k, v in (overrides or {}).items()}
    if leaf_names:
        if len(leaf_names) != len(leaves):
            raise ValueError(f"{len(leaf_names)} leaf names for {len(leaves)} leaves")
        for lf, nm in zip(leaves, leaf_names):
            lf.name = nm
    marks = () if paper == "vinyl" else J.L.MARKS_IN
    pages, used = [], set()
    for lf in leaves:
        stickers, seen = [], []
        lf_names = overrides.get(J.slugify(lf.name), names)
        k_in = scale_for(lf, width_in, max_height_in) * DPI / lf.image.width
        plate_in = 2 * min(lf.plate[2], lf.plate[3]) * k_in / DPI
        if plate_in < MIN_PLATE_IN:
            lf.warnings.append(f"the plate is only {plate_in:.2f} in across (under {MIN_PLATE_IN} in): small text")
        for nm in lf_names:
            st = make_sticker(lf, nm, width_in, max_height_in, font)
            seen += [w for w in lf.warnings + st.warnings if w not in seen]
            stickers.append(st)
        for w in seen:                      # the same for every name: said once per leaf
            log(f"WARNING {lf.name}: {w}")
        sheets_ = nest.pack(stickers, marks=marks, seam=paper.startswith("labels"))
        pid0 = J.slugify(lf.name)
        base, n = pid0, 2
        while pid0 in used:
            pid0, n = f"{base}-{n}", n + 1
        used.add(pid0)
        title0 = lf.name.replace("-", " ").title()
        for k, placed in enumerate(sheets_):
            pid = pid0 if len(sheets_) == 1 else f"{pid0}-{k + 1}"
            title = title0 if len(sheets_) == 1 else f"{title0} {k + 1}/{len(sheets_)}"
            desc = f"{len(placed)} {title0.lower()} leaf tags, {stickers[0].width / DPI:.2f} x {stickers[0].height / DPI:.2f} in"
            if lf.name in WEAK and not is_single:
                desc += f" (weak shape: {WEAK[lf.name]})"
            pages.append((pid, title, placed, desc))
    if folder.exists():
        shutil.rmtree(folder)
    job = J.write_project(folder, name, pages, created=datetime.datetime.now().replace(microsecond=0),
                          description=description or "Cardstock hang tags shaped like leaves, the name printed on the blank plate, "
                                      "a 4 mm hole at the stem for twine. One page per leaf type.",
                          blank_preview=blank_preview, steps=TAG_STEPS, paper=paper)
    log(f"{folder}  ({len(job['pages'])} pages)")
    return folder
