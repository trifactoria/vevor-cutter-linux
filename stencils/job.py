"""Layout and files of a stencil job: traced designs packed on a sheet of stencil film.

The packer, sheet, margins and corners registration are the ones of vevor-photos (photos/pack.py, photos/job.py
Setup); nothing is printed and the outlines are NOT perforated (a stencil is a cut-out shape held by its ties).
Every design is a Piece: its cut paths in inches relative to its box, so a 90 degree turn is a coordinate swap.
"""
import datetime
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from photos import job as PJ
from pnc import config as pnc_config
from stickers import job as SJ
from stickers import layout as L

from . import render
from . import split as SP
from . import ties as TI

PAPER = "stencil-film"
MM = 25.4
DEFAULT_SHEET = (12.0, 12.0)
DEFAULT_MARGIN_IN = 0.25
DEFAULT_GAP_IN = 0.25
DEFAULT_WIDTH_IN = 4.0
DEFAULT_TIE_MM = 1.0
TIE_TEST_MM = (0.4, 0.6, 0.8, 1.0, 1.5, 2.0)
TIE_TEST_WIDTH_IN = 1.6
LayoutError = PJ.LayoutError
slugify = PJ.slugify

NOTE = ("Stencil film (clear polypropylene or PET, about 0.15 to 0.25 mm) is not printed: black areas of the picture are "
        "cut out (the paint goes through), white stays. Blade depth and force are set on the machine. Nothing is "
        "perforated: the design is held in the film by its ties.")
STEPS = [
    "Nothing is printed. Cut the tie test strip first (vevor-stencils --tie-test) if you have not tested this film: "
    "the smallest tie that survives painting is the one to use (--tie-mm).",
    "Load the sheet of stencil film flat and square, top edge first, with the pinch rollers on its edges; set the panel "
    "origin at its top-left corner. The sheet's four corners are the registration points.",
    "{REGISTER}",
    "Set blade depth and force on the machine: the blade just through the film (0.15 to 0.25 mm), force high enough to "
    "cut it clean without tearing at the ties. Cut one small design or a corner first.",
    "Cut the stencils.",
    "Lift the cut-out pieces (the areas that were black) off the film with tweezers and keep the film: the ties hold the "
    "islands. Tape the stencil down flat, dab (do not brush) the paint, lift it straight off and wash it after use.",
]


class Piece:
    """One traced design on the sheet.  x, y: the top-left of its box on the sheet (inches); w, h: the box as placed."""

    def __init__(self, number, st, label=None, can_rotate=True):
        self.number = number
        self.st = st
        self.label = label or f"#{number}"
        self.can_rotate = bool(can_rotate)
        x0, y0, x1, y1 = st.box
        self.u = [[((x - x0) / MM, (y - y0) / MM) for x, y in p] for p in st.paths]      # unrotated, inches
        self.src_w, self.src_h = (x1 - x0) / MM, (y1 - y0) / MM
        self.w, self.h = self.src_w, self.src_h
        self.rotated = False
        self.x = self.y = None
        self.test = False
        self.r = 0.0

    def rotate(self):
        self.w, self.h = self.h, self.w
        self.rotated = not self.rotated

    def rect(self, bleed=0.0):
        return (self.x - bleed, self.y - bleed, self.x + self.w + bleed, self.y + self.h + bleed)

    def path(self, steps=12):
        x0, y0, x1, y1 = self.rect()
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def _map(self, p):
        u, v = p
        if self.rotated:                          # a quarter turn clockwise on the sheet
            u, v = self.src_h - v, u
        return (self.x + u, self.y + v)

    def paths(self):
        """The cut paths on the sheet, closed polylines in inches."""
        return [[self._map(p) for p in path] for path in self.u]

    def ties(self):
        """Tie strips on the sheet: [(centre x, centre y, width in)]."""
        x0, y0 = self.st.box[:2]
        out = []
        for t in self.st.ties:
            cx, cy = t.centre()
            out.append(self._map(((cx - x0) / MM, (cy - y0) / MM)) + (t.width / MM,))
        return out

    def as_dict(self):
        return {"design": self.number, "label": self.label, "x_in": round(self.x, 4), "y_in": round(self.y, 4),
                "w_in": round(self.w, 4), "h_in": round(self.h, 4), "rotated": self.rotated,
                "islands": len(self.st.islands), "ties": len(self.st.ties)}


def parse_pick(text, count):
    """"3,7,12" or "2-5,9" -> sorted design numbers; raises LayoutError for numbers that do not exist."""
    out = set()
    for part in str(text).replace(" ", "").split(","):
        if not part:
            continue
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                out.update(range(int(a), int(b) + 1))
            else:
                out.add(int(part))
        except ValueError:
            raise LayoutError(f"--pick: {part!r} is not a number or a range like 3-5") from None
    bad = sorted(n for n in out if not 1 <= n <= count)
    if bad:
        raise LayoutError(f"--pick: no design {', '.join(map(str, bad))} (the sheet has 1 to {count})")
    if not out:
        raise LayoutError("--pick is empty")
    return sorted(out)


def crop_design(gray, d, pad_px=1):
    x0, y0, x1, y1 = d.box
    return gray[max(0, y0 - pad_px):y1 + pad_px, max(0, x0 - pad_px):x1 + pad_px]


def usable(setup):
    m, sh = setup.margin, setup.sheet
    return sh.w - 2 * m, sh.h - 2 * m


def build_piece(number, gray_crop, width_in, tie_mm, invert, setup, ties_per_island=None, label=None,
                can_rotate=True, warns=None):
    """Trace one design at width_in wide (smaller if it would not fit the sheet) and return a Piece."""
    warns = warns if warns is not None else []
    width_in = float(width_in)
    uw, uh = usable(setup)
    for attempt in range(4):
        st = TI.build(gray_crop, width_in * MM, tie_mm, invert, ties_per_island)
        p = Piece(number, st, label, can_rotate)
        fits = (p.w <= uw + 1e-9 and p.h <= uh + 1e-9) or (can_rotate and p.h <= uw + 1e-9 and p.w <= uh + 1e-9)
        if fits:
            break
        f = min(1.0, uw / p.w, uh / p.h) if not can_rotate else max(min(1, uw / p.w, uh / p.h), min(1, uw / p.h, uh / p.w))
        new = width_in * f * 0.995
        warns.append(f"design {number} is {p.w:.1f} x {p.h:.1f} in at {width_in:g} in wide: too big for the sheet's "
                     f"{uw:.1f} x {uh:.1f} in usable area, scaled to {new:g} in wide")
        width_in = new
    else:
        raise LayoutError(f"design {number} does not fit the sheet")
    for w in st.warnings:
        warns.append(f"design {number}: {w}")
    return p


def check_machine(setup):
    cfg = pnc_config.DEFAULTS
    max_w, max_h = cfg["max_y_mm"] / MM, cfg["max_x_mm"] / MM         # machine Y runs across the page
    if setup.sheet.w > max_w + 1e-9 or setup.sheet.h > max_h + 1e-9:
        raise LayoutError(f"the sheet is {setup.sheet.w:g} x {setup.sheet.h:g} in but the cutter's area is "
                          f"{max_w:.1f} x {max_h:.1f} in (max_y_mm / max_x_mm in the config)")


def make_setup(sheet=None, margin_in=None, gap_in=None, keep_order=False):
    return PJ.Setup(PJ.REG_CORNERS, DEFAULT_MARGIN_IN if margin_in is None else margin_in,
                    DEFAULT_GAP_IN if gap_in is None else gap_in,
                    PJ.parse_sheet(sheet if sheet is not None else list(DEFAULT_SHEET)), keep_order)


def place(pieces, setup):
    check_machine(setup)
    PJ.place(pieces, 0.0, setup)
    problems = PJ.check(pieces, 0.0, setup)
    if problems:
        raise LayoutError("; ".join(problems))


def grid_place(pieces, setup, cols=3):
    """Put the pieces on a left-to-right, top-to-bottom grid (the tie test: the order is the point)."""
    cw = max(p.w for p in pieces) + setup.gap
    ch = max(p.h for p in pieces) + setup.gap
    for n, p in enumerate(pieces):
        p.x = round(setup.margin + (n % cols) * cw, 4)
        p.y = round(setup.margin + (n // cols) * ch, 4)
    check_machine(setup)
    problems = PJ.check(pieces, 0.0, setup)
    if problems:
        raise LayoutError("the tie test does not fit the sheet: " + "; ".join(problems))


def geometry(pieces):
    paths = [p for pc in pieces for p in pc.paths()]
    return paths


def render_preview(pieces, setup, scale=0.5):
    """preview.png: cut-out areas dark, cut lines red, ties as green rings, design numbers in blue, corner brackets."""
    k = PJ.DPI * scale
    sh = setup.sheet
    page = Image.new("RGB", (round(sh.w * k), round(sh.h * k)), "white")
    d = ImageDraw.Draw(page)
    tx = lambda p: (p[0] * k, p[1] * k)
    for pc in pieces:
        paths = pc.paths()
        depth = pc.st.depth
        for i in sorted(range(len(paths)), key=lambda i: depth[i]):
            d.polygon([tx(q) for q in paths[i]], fill=render.depth_color(depth[i]))
    bridges = [(x, y) for pc in pieces for x, y, _ in pc.ties()]
    im = PJ._preview(page, geometry(pieces), [True] * len(geometry(pieces)), bridges, scale, None, setup)
    d = ImageDraw.Draw(im)
    for pc in pieces:
        d.text((pc.x * k + 2, max(2, pc.y * k - 14)), pc.label, fill=(0, 70, 220))
    return im


def make_steps(setup):
    return [s.replace("{REGISTER}", PJ.REGISTER_CORNERS.format(on_carrier="")) for s in STEPS]


def write_job(folder, name, pieces, setup, tie_mm, warnings=(), kind="stencils", contact=None, source=None,
              invert=False, notes="", created=None, extra=None):
    """Check and write the job folder: cut.svg, preview.png, job.json (and contact-sheet.png when given)."""
    folder = Path(folder)
    problems = PJ.check(pieces, 0.0, setup)
    if problems:
        raise LayoutError("; ".join(problems))
    folder.mkdir(parents=True, exist_ok=True)
    paths = geometry(pieces)
    marks = list(setup.marks())
    tie_note = (f"{len(paths)} closed cut paths; ties of {tie_mm:g} mm are uncut strips of film across the cut-out area "
                f"({sum(len(p.st.ties) for p in pieces)} in all); no perforation")
    (folder / "cut.svg").write_text(SJ.cut_svg(paths, marks, page_in=None if setup.sheet.is_letter() else
                                               (setup.sheet.w, setup.sheet.h), closed=None, comments=[tie_note]))
    render_preview(pieces, setup).save(folder / "preview.png")
    if contact is not None:
        contact.save(folder / "contact-sheet.png")
    created = created or datetime.datetime.now().replace(microsecond=0)
    n_ties = sum(len(p.st.ties) for p in pieces)
    n_isl = sum(len(p.st.islands) for p in pieces)
    desc = (f"{len(pieces)} stencil{'s' if len(pieces) != 1 else ''} on a {setup.sheet.w:g} x {setup.sheet.h:g} in sheet of "
            f"stencil film: black is cut out, {n_isl} island{'s' if n_isl != 1 else ''} held by {n_ties} ties of "
            f"{tie_mm:g} mm. Nothing to print.")
    listing = "; ".join(f"{p.label}: {p.w:.1f} x {p.h:.1f} in at ({p.x:.2f}, {p.y:.2f})"
                        f"{', turned' if p.rotated else ''}, {len(p.st.ties)} ties" for p in pieces)
    warnings = list(warnings) + setup.warnings()
    job = {"name": name, "created": created.isoformat(), "page": "letter" if setup.sheet.is_letter() else "custom",
           "labels": "none", "kind": kind, "registration": setup.registration, "margin_in": setup.margin,
           "gap_in": setup.gap, "sheet": setup.sheet.as_dict(), "marks_in": [list(m) for m in marks],
           "cut": "cut.svg", "preview": "preview.png", "stickers": len(pieces), "paper": PAPER,
           "perforated": False, "tie_mm": tie_mm, "invert": bool(invert),
           "pieces": [p.as_dict() for p in pieces],
           "notes": (notes + " " if notes else "") + NOTE + " Design numbers (not cut; the preview shows them): " + listing,
           "description": desc, "steps": make_steps(setup), "warnings": warnings}
    if source:
        job["source"] = source
    if extra:
        job.update(extra)
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return job


# ---------------------------------------------------------------------------------------------- tie test

def tie_test_image(size=800):
    """The tie test shape as a grey picture: a black ring (40 mm across, 7 mm band) round a white disc that holds
    a black dot, so the island is a ring of film hanging in the cut-out ring."""
    s = size
    im = Image.new("L", (s, s), 255)
    d = ImageDraw.Draw(im)
    c = s / 2
    d.ellipse([0, 0, s - 1, s - 1], fill=0)
    r1 = c * (1 - 7 / 20)
    d.ellipse([c - r1, c - r1, c + r1, c + r1], fill=255)
    r2 = c * (4 / 20)
    d.ellipse([c - r2, c - r2, c + r2, c + r2], fill=0)
    return np.asarray(im)


def build_tie_test(setup, widths=TIE_TEST_MM, width_in=TIE_TEST_WIDTH_IN, ties_per_island=2, warns=None):
    warns = warns if warns is not None else []
    img = tie_test_image()
    pieces = []
    for n, t in enumerate(widths, 1):
        pieces.append(build_piece(n, img, width_in, t, False, setup, ties_per_island, label=f"{t:g} mm", warns=warns))
    return pieces
