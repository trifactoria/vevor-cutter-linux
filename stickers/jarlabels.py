"""Pantry jar labels: rounded-corner labels from a name and an icon kind.

Each label is 3.25 x 1.75 in. The cut path is the rounded outline of the
label; the printed frame sits INSET_IN inside it, so the blade runs just
outside the frame and never eats it. Everything is drawn at 300 dpi
(supersampled, so edges are smooth). Four labels fit on a half-letter
label, so a sheet holds 8.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .geometry import Sticker
from .layout import DPI

LABEL_W_IN, LABEL_H_IN = 3.25, 1.75
RADIUS_IN = 0.12            # cut corner radius
INSET_IN = 0.04             # cut line to printed frame
SS = 3                      # supersampling

PLUM = (59, 31, 63)
CREAM = (246, 239, 225)
GRAY = (122, 118, 124)
GOLD = (196, 152, 70)

# kind -> (count, min spacing, shape, size) in units of the icon radius
KINDS = {
    "lentil": 14, "chickpea": 8, "bean": 8, "rice": 11, "oat": 9,
    "grain": 10, "pasta": 8, "quinoa": 34, "flour": 40, "sugar": 14,
}
SPACING = {"quinoa": .12, "flour": .1, "sugar": .2, "lentil": .2, "chickpea": .3,
           "bean": .3, "rice": .28, "oat": .3, "grain": .3, "pasta": .3}

DEFAULT_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"]
SMALL_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
               "/usr/share/fonts/dejavu/DejaVuSans.ttf"]


def _truetype(path, size):
    paths = [path] if path else []
    for p in paths + DEFAULT_FONTS:
        try:
            return ImageFont.truetype(str(p), size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _small(size):
    for p in SMALL_FONTS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def parse_item(text):
    """'Black Beans:bean' -> ('Black Beans', 'bean'); a bare name gets 'grain'."""
    name, _, kind = text.partition(":")
    name, kind = name.strip(), (kind.strip() or "grain")
    if not name:
        raise ValueError(f"empty label name in {text!r}")
    if kind not in KINDS:
        raise ValueError(f"unknown icon kind {kind!r} (use {', '.join(sorted(KINDS))})")
    return name, kind


def icon(d, kind, cx, cy, r, k):
    """Scatter of grains inside a disc; k scales design px to canvas px."""
    rnd = random.Random(kind)

    def ell(x, y, a, b, fill, ang=0.0):
        pts = []
        for i in range(36):
            t = i * math.pi / 18
            pts.append((x + a * math.cos(t) * math.cos(ang) - b * math.sin(t) * math.sin(ang),
                        y + a * math.cos(t) * math.sin(ang) + b * math.sin(t) * math.cos(ang)))
        d.polygon(pts, fill=fill, outline=PLUM)

    sp = SPACING[kind]
    pts, tries = [], 0
    while len(pts) < KINDS[kind] and tries < 4000:
        tries += 1
        x, y = rnd.uniform(-.78, .78), rnd.uniform(-.78, .78)
        if x * x + y * y > .62:
            continue
        if all((x - px) ** 2 + (y - py) ** 2 > sp * sp for px, py in pts):
            pts.append((x, y))
    for px, py in pts:
        x, y, ang = (cx + px * r) * k, (cy + py * r) * k, rnd.uniform(0, math.pi)
        R = r * k
        if kind == "lentil":
            ell(x, y, R * .14, R * .14, (150, 120, 70))
        elif kind == "chickpea":
            ell(x, y, R * .22, R * .22, (222, 190, 130))
        elif kind == "bean":
            ell(x, y, R * .27, R * .16, (40, 32, 40), ang)
        elif kind == "rice":
            ell(x, y, R * .3, R * .07, (250, 246, 236), ang)
        elif kind == "oat":
            ell(x, y, R * .24, R * .14, (214, 190, 150), ang)
        elif kind == "grain":
            ell(x, y, R * .26, R * .09, GOLD, ang)
        elif kind == "quinoa":
            ell(x, y, R * .07, R * .07, (232, 208, 150))
        elif kind == "flour":
            ell(x, y, R * .05, R * .05, (255, 252, 246))
        elif kind == "sugar":
            d.rectangle([x - R * .07, y - R * .07, x + R * .07, y + R * .07],
                        fill=(255, 255, 255), outline=GRAY)
        elif kind == "pasta":
            ell(x, y, R * .3, R * .1, (235, 205, 120), ang)


# Label styles: one page of a project per style.  style -> (title, what it is)
STYLES = {
    "classic": "rounded corners (0.12 in)",
    "pill": "stadium: fully rounded ends",
    "chamfer": "cut corners (0.2 in, 45 degrees)",
}
CHAMFER_IN = 0.2


def shape_points(style, w, h, inset=0.0, per_corner=12):
    """The outline of a label style, `inset` px inside the cut line, as float
    points (closed, no repeated end point)."""
    if style not in STYLES:
        raise ValueError(f"unknown label style {style!r} (use {', '.join(STYLES)})")
    if style == "chamfer":
        c = CHAMFER_IN * DPI - inset * (2 - math.sqrt(2))
        x0, y0, x1, y1 = inset, inset, w - inset, h - inset
        return [(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1),
                (x0, y1 - c), (x0, y0 + c)]
    r = (h / 2 if style == "pill" else RADIUS_IN * DPI) - inset
    x0, y0, x1, y1 = inset, inset, w - inset, h - inset
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(per_corner + 1):
            a = math.radians(a0 + 90 * i / per_corner)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def cut_outline(w=None, h=None, radius=None, per_corner=12, style="classic"):
    """The cut path in px (closed, no repeated end point)."""
    w = w or int(round(LABEL_W_IN * DPI))
    h = h or int(round(LABEL_H_IN * DPI))
    if style != "classic":
        return np.rint(np.array(shape_points(style, w, h, 0, per_corner))).astype(np.int32)
    r = radius if radius is not None else RADIUS_IN * DPI
    pts = []
    for cx, cy, a0 in ((w - r, r, -90), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)):
        for i in range(per_corner + 1):
            a = math.radians(a0 + 90 * i / per_corner)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.rint(np.array(pts)).astype(np.int32)


def label_sticker(name, kind="grain", font=None, style="classic"):
    """One label as a Sticker: art exactly the cut outline's box, rounded cut path."""
    W, H = int(round(LABEL_W_IN * DPI)), int(round(LABEL_H_IN * DPI))
    k = SS
    im = Image.new("RGBA", (W * k, H * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ins = int(round(INSET_IN * DPI))
    rad = int(round(RADIUS_IN * DPI))
    # paper colour to the very edge (the blade trims it), frame just inside
    g = ins + 16
    if style == "classic":
        d.rounded_rectangle([0, 0, W * k - 1, H * k - 1], radius=rad * k, fill=CREAM)
        d.rounded_rectangle([ins * k, ins * k, (W - ins) * k - 1, (H - ins) * k - 1],
                            radius=(rad - ins) * k, outline=PLUM, width=7 * k)
        d.rounded_rectangle([g * k, g * k, (W - g) * k - 1, (H - g) * k - 1],
                            radius=26 * k, outline=GOLD, width=2 * k)
    else:
        def poly(inset):
            return [(x * k, y * k) for x, y in shape_points(style, W, H, inset, 24)]
        d.polygon(poly(0), fill=CREAM)
        d.line(poly(ins) + [poly(ins)[0]], fill=PLUM, width=7 * k, joint="curve")
        d.line(poly(g) + [poly(g)[0]], fill=GOLD, width=2 * k, joint="curve")
    cx, cy, r = 150, int(H * .43), 95
    d.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k],
              fill=(236, 226, 206), outline=PLUM, width=4 * k)
    icon(d, kind, cx, cy, r, k)
    fs = 96
    avail = W - 290 - 30
    f = _truetype(font, fs * k)
    while d.textlength(name, font=f) / k > avail and fs > 40:
        fs -= 4
        f = _truetype(font, fs * k)
    tw = d.textlength(name, font=f) / k
    d.text(((270 + (avail - tw) / 2) * k, (int(H * .43) - fs * 0.62) * k), name, font=f, fill=PLUM)
    sf = _small(25 * k)
    y = H - 92
    fm = 130 if style == "pill" else 60       # the round ends of a pill need the footer moved in
    d.text((fm * k, y * k), "Filled", font=sf, fill=GRAY)
    d.line([((fm + 90) * k, (y + 30) * k), ((W // 2 + 10) * k, (y + 30) * k)], fill=GRAY, width=2 * k)
    d.text(((W // 2 + 30) * k, y * k), "Best by", font=sf, fill=GRAY)
    d.line([((W // 2 + 150) * k, (y + 30) * k), ((W - fm) * k, (y + 30) * k)], fill=GRAY, width=2 * k)
    art = im.resize((W, H), Image.LANCZOS)
    # round the corners with the cut outline itself
    mask = Image.new("L", (W * k, H * k), 0)
    if style == "classic":
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, W * k - 1, H * k - 1], radius=rad * k, fill=255)
    else:
        ImageDraw.Draw(mask).polygon([(x * k, y * k) for x, y in shape_points(style, W, H, 0, 24)], fill=255)
    art.putalpha(mask.resize((W, H), Image.LANCZOS))
    return Sticker(art, [cut_outline(W, H, rad, style=style)], label=name, style="jarlabel")


def build(items, font=None, style="classic"):
    """items: ['Name:kind', ...] -> list of Stickers."""
    return [label_sticker(*parse_item(t), font=font, style=style) for t in items]


# Top-left px of each slot on a letter page: 2 columns x 2 rows on each half
# label (4 per half, 8 per sheet), clear of the seam band and the crosshairs.
COLS_IN = (0.85, 4.40)
ROWS_IN = (1.0, 2.9, 5.95, 7.85)


def grid_pages(stickers):
    """Fill the slots top half first, then the bottom half, then the next sheet."""
    from .nest import Placed
    slots = [(round(x * DPI), round(y * DPI)) for y in ROWS_IN for x in COLS_IN]
    pages = []
    for i, st in enumerate(stickers):
        if i % len(slots) == 0:
            pages.append([])
        x, y = slots[i % len(slots)]
        pages[-1].append(Placed(st, x, y))
    return pages


JAR_STEPS = [
    "Print on a letter sheet of 2 half-letter labels, actual size (no scaling).",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Kiss cut: through the label, not the backing.",
    "Peel the labels.",
]


def make_jobs(items, name="Jar labels", slug="jar-labels", jobs_dir=None, date=None,
              font=None, overwrite=False, blank_preview=False, log=print):
    """Nest the labels on letter sheets and write one job folder per sheet."""
    import datetime
    from . import job as J
    stickers = build(items, font=font)
    pages = grid_pages(stickers)
    base = J.jobs_dir(jobs_dir)
    date = date or datetime.date.today().isoformat()
    folders = [base / f"{date}-{slug}" if len(pages) == 1 else base / f"{date}-{slug}-{n + 1}"
               for n in range(len(pages))]
    if not overwrite:
        clash = [f for f in folders if f.exists()]
        if clash:
            raise FileExistsError(f"{clash[0]} exists (use --overwrite, or --slug for a new job)")
    created = datetime.datetime.now().replace(microsecond=0)
    for n, (placed, folder) in enumerate(zip(pages, folders)):
        title = name if len(pages) == 1 else f"{name} {n + 1}"
        desc = f"{name.lower()}, {len(items)} designs ({len(placed)} on this sheet)"
        J.write_job(folder, title, placed, created=created, blank_preview=blank_preview,
                    description=desc, steps=JAR_STEPS)
        log(f"{folder}  ({len(placed)} labels)")
    return folders


def all_styles():
    """Every label style id -> what it is: the plain ones here and the shaped ones (artlabels)."""
    from . import artlabels
    return {**STYLES, **{k: v.desc for k, v in artlabels.STYLES.items()}}


def make_project(items, styles, name="Jar labels", slug="jar-labels", jobs_dir=None, date=None,
                 font=None, overwrite=False, blank_preview=False, log=print):
    """One project folder, one page per style (and per sheet, when the labels
    need more than one): every page a full letter sheet of the labels in that
    style.  Pick the page you like in the page, print it, cut it.  Style "art"
    stands for all the shaped styles of artlabels."""
    import datetime
    import shutil
    from . import artlabels
    from . import job as J
    known = all_styles()
    styles = [x for st in styles for x in (list(artlabels.STYLES) if st == "art" else [st])]
    if not styles or len(set(styles)) != len(styles):
        raise ValueError("give each style once")
    for st in styles:
        if st not in known:
            raise ValueError(f"unknown label style {st!r} (use {', '.join(known)}, or art)")
    folder = J.jobs_dir(jobs_dir) / f"{date or datetime.date.today().isoformat()}-{slug}"
    if folder.exists():
        if not overwrite:
            raise FileExistsError(f"{folder} exists (use --overwrite, or --slug for a new job)")
        shutil.rmtree(folder)
    pages = []
    for st in styles:
        if st in artlabels.STYLES:
            sheets_ = artlabels.sheets(items, st, font)
            label = artlabels.STYLES[st].title
        else:
            sheets_ = grid_pages(build(items, font=font, style=st))
            label = st.capitalize()
        for n, placed in enumerate(sheets_):
            pid = st if len(sheets_) == 1 else f"{st}-{n + 1}"
            title = label if len(sheets_) == 1 else f"{label} {n + 1}/{len(sheets_)}"
            pages.append((pid, title, placed, f"{known[st]}; {len(placed)} labels on this sheet"))
    job = J.write_project(folder, name, pages, created=datetime.datetime.now().replace(microsecond=0),
                          description=f"{name.lower()}, {len(items)} designs in {len(styles)} styles",
                          blank_preview=blank_preview, steps=JAR_STEPS)
    log(f"{folder}  ({len(job['pages'])} pages)")
    return folder
