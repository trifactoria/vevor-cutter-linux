"""Page, marks, cut SVG, preview and job folder shared by the crafts.

Letter portrait, 300 dpi, 4 registration crosshairs, job folders as
docs/crafts.md describes.  Page coordinates are inches with y down.
"""

import datetime as _dt
import json
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DPI = 300
PAGE_IN = (8.5, 11.0)
MARKS_IN = [(0.60, 0.45), (7.87, 0.45), (0.60, 9.98), (7.87, 9.98)]
MARK_ARM_IN = 0.15
MARK_CLEAR_IN = 0.4
SEAM_Y_IN = 5.5
CUT_MAX_Y_IN = 9.98          # the rollers lose the paper below the bottom marks

PERFORATION_STEP = ("This paper has no backing sheet, so the outer cut lines are perforated: tiny uncut bridges (about "
                    "0.5 mm) on the long straight edges keep each piece in the sheet. Tear it out after the cut; the "
                    "fold flaps and slots are cut through.")

RED, GREEN, BLUE = "red", "green", "blue"

FONT_DIRS = ["/usr/share/fonts/truetype", "/usr/share/fonts", "/usr/local/share/fonts",
             str(Path.home() / ".local/share/fonts")]
FONTS = {
    "title": ["gentium-basic/GenBasBI.ttf", "dejavu/DejaVuSerif-BoldItalic.ttf"],
    "serif": ["gentium-basic/GenBasB.ttf", "dejavu/DejaVuSerif-Bold.ttf"],
    "sans": ["lato/Lato-Regular.ttf", "dejavu/DejaVuSans.ttf"],
    "bold": ["lato/Lato-Bold.ttf", "dejavu/DejaVuSans-Bold.ttf"],
}


def px(v_in, dpi=DPI):
    return int(round(v_in * dpi))


def font(kind, size_px):
    for name in FONTS.get(kind, []) + FONTS["sans"]:
        for d in FONT_DIRS:
            p = Path(d) / name
            if p.exists():
                return ImageFont.truetype(str(p), size_px)
    return ImageFont.load_default(size_px)


def new_page(colour="white", dpi=DPI):
    return Image.new("RGB", (px(PAGE_IN[0], dpi), px(PAGE_IN[1], dpi)), colour)


def draw_crosshairs(img, dpi=DPI, clear_disc=True):
    """Black crosshairs, 0.15 in per arm, 4 px lines (at 300 dpi), each on a
    small white disc so it shows on a printed background."""
    d = ImageDraw.Draw(img)
    arm = px(MARK_ARM_IN, dpi)
    w = max(1, round(2 * dpi / 300))
    for mx, my in MARKS_IN:
        cx, cy = px(mx, dpi), px(my, dpi)
        if clear_disc:
            r = px(0.24, dpi)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill="white")
        d.rectangle([cx - arm, cy - w, cx + arm, cy + w - 1], fill="black")
        d.rectangle([cx - w, cy - arm, cx + w - 1, cy + arm], fill="black")


def text_centered(draw, xy, text, fnt, fill, anchor="mm", stroke=0, stroke_fill=None):
    draw.text(xy, text, font=fnt, fill=fill, anchor=anchor,
              stroke_width=stroke, stroke_fill=stroke_fill)


def fit_text(text, kind, max_w_px, start_px, min_px=10):
    size = start_px
    while size > min_px:
        f = font(kind, size)
        if f.getlength(text) <= max_w_px:
            return f
        size -= 2
    return font(kind, min_px)


# ---------------------------------------------------------------- cut sheet

class CutSheet:
    """Cut (red), fold (green) and mark (blue) paths in page inches."""

    def __init__(self):
        self.cuts = []      # (points, closed, id)
        self.folds = []     # (points, kind, id)   kind: valley | mountain | score

    def cut(self, points, closed, ident):
        self.cuts.append(([(float(x), float(y)) for x, y in points], bool(closed), ident))

    def fold(self, points, kind, ident):
        assert kind in ("valley", "mountain", "score")
        self.folds.append(([(float(x), float(y)) for x, y in points], kind, ident))

    @staticmethod
    def _d(points, closed):
        s = "M" + " L".join(f"{x:.4f},{y:.4f}" for x, y in points)
        return s + (" Z" if closed else "")

    def perforated_cuts(self):
        """([(points, closed, id)], Report): the cuts as a perforation (stickers/perforate.py): plain straight
        outer edges get tiny bridges; flaps (they start on a fold line), folds, holes and slits stay as they are.
        A cut that is split gets ids <id>-1, <id>-2 ..."""
        from stickers import perforate as PF
        done, rep = PF.perforate_paths([(p, c) for p, c, _ in self.cuts], folds=[f[0] for f in self.folds])
        count = {}
        for _, _, k in done:
            count[k] = count.get(k, 0) + 1
        seen = {}
        out = []
        for pts, closed, k in done:
            ident = self.cuts[k][2]
            if count[k] > 1:
                seen[k] = seen.get(k, 0) + 1
                ident = f"{ident}-{seen[k]}"
            out.append((pts, closed, ident))
        return out, rep

    def svg(self, folds=True, perforate=False):
        """cut.svg text.  perforate: the cuts as perforated_cuts() (default: closed, as drawn)."""
        cuts = self.cuts
        extra = []
        if perforate:
            cuts, rep = self.perforated_cuts()
            extra = ["<!-- " + rep.note() + " Open paths are the cut segments; the fold lines are not cut. -->"]
        out = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<svg xmlns="http://www.w3.org/2000/svg" width="8.5in" height="11in" viewBox="0 0 8.5 11">',
               "<!-- registration crosshair centres (in): "
               + ", ".join(f"({x:.2f},{y:.2f})" for x, y in MARKS_IN) + " -->",
               "<!-- red = cut (closed or open paths), green = fold/score (do not cut;"
               " solid = valley, dashed = mountain, seen from the printed side),"
               " blue = registration crosshairs 1-4 -->",
               ] + extra + ['<g id="cut">']
        for pts, closed, ident in cuts:
            out.append(f'<path id="{ident}" fill="none" stroke="{RED}" stroke-width="0.01" '
                       f'd="{self._d(pts, closed)}"/>')
        out.append("</g>")
        if folds and self.folds:
            out.append('<g id="fold">')
            for pts, kind, ident in self.folds:
                dash = ' stroke-dasharray="0.08,0.05"' if kind == "mountain" else ""
                out.append(f'<path id="{ident}" data-fold="{kind}" fill="none" stroke="{GREEN}" '
                           f'stroke-width="0.01"{dash} d="{self._d(pts, False)}"/>')
            out.append("</g>")
        out.append('<g id="marks">')
        a = MARK_ARM_IN
        for k, (x, y) in enumerate(MARKS_IN, 1):
            # data-pnc-mark: vevor-pnc takes the marks from these (1 TL, 2 TR, 3 BL, 4 BR).
            out.append(f'<path data-pnc-mark="{k}" fill="none" stroke="{BLUE}" stroke-width="0.01" '
                       f'd="M{x - a:.3f},{y:.3f} H{x + a:.3f} M{x:.3f},{y - a:.3f} V{y + a:.3f}"/>')
        out.append("</g>")
        out.append("</svg>")
        return "\n".join(out) + "\n"

    def bbox(self):
        pts = [p for c in self.cuts for p in c[0]]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))


def rounded_rect(x0, y0, x1, y1, r, step_deg=10):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(0, 91, step_deg):
            a = math.radians(a0 + k)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


# ---------------------------------------------------------------- preview

def preview(page, sheet, width=1100, seam=False):
    """Print image with cut lines red, folds green (dashed = mountain) and
    marks blue, scaled to `width` px."""
    s = width / page.width
    im = page.resize((width, round(page.height * s)), Image.LANCZOS).convert("RGB")
    d = ImageDraw.Draw(im)
    k = width / PAGE_IN[0]
    if seam:
        for x in range(0, width, 16):
            d.line([(x, SEAM_Y_IN * k), (x + 8, SEAM_Y_IN * k)], fill=(150, 150, 150), width=1)
    for pts, kind, _ in sheet.folds:
        P = [(x * k, y * k) for x, y in pts]
        if kind == "mountain":
            for a, b in zip(P, P[1:]):
                _dashed(d, a, b, (0, 150, 0), 9, 5)
        else:
            d.line(P, fill=(0, 150, 0), width=2)
    for pts, closed, _ in sheet.cuts:
        P = [(x * k, y * k) for x, y in pts]
        if closed:
            P = P + [P[0]]
        d.line(P, fill=(230, 0, 0), width=2)
    a = MARK_ARM_IN * k
    for n, (x, y) in enumerate(MARKS_IN, 1):
        d.line([(x * k - a, y * k), (x * k + a, y * k)], fill=(0, 0, 255), width=2)
        d.line([(x * k, y * k - a), (x * k, y * k + a)], fill=(0, 0, 255), width=2)
        d.text((x * k + a + 3, y * k + 3), str(n), fill=(0, 0, 255), font=font("bold", 14))
    return im


def _dashed(d, a, b, fill, on, off):
    ln = math.dist(a, b)
    if ln == 0:
        return
    ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
    t = 0.0
    while t < ln:
        t1 = min(ln, t + on)
        d.line([(a[0] + ux * t, a[1] + uy * t), (a[0] + ux * t1, a[1] + uy * t1)], fill=fill, width=2)
        t = t1 + off


# ---------------------------------------------------------------- job folder

def jobs_dir():
    return Path(os.environ.get("VEVOR_JOBS_DIR") or (Path.home() / "Stickers" / "jobs"))


def save_pdf(path, pages, dpi=DPI):
    pages = [p.convert("RGB") for p in pages]
    pages[0].save(str(path), "PDF", resolution=float(dpi), save_all=True,
                  append_images=pages[1:], quality=92)


def write_job(slug, name, page, sheet, *, kind, labels, stickers, notes, instructions,
              date=None, out_dir=None, dpi=DPI, seam=False, paper=None, description="", steps=(),
              duplex=None, perforate=None):
    """Write job.json, print.pdf, cut.svg, preview.png and instructions.pdf
    into <jobs>/<date>-<slug>/.  Returns the folder.

    cut.svg holds the cuts (red) and the folds (green, data-fold); vevor-pnc
    cuts the red paths and skips the green ones.

    duplex ("long" | "short"): also write print-duplex.pdf, the print and a
    back page with the guides (outlines, fold lines seen from the back) where
    they land after the printer turns the sheet on that edge.

    perforate: True / False forces the cut lines as a perforation / closed; None follows
    stickers.perforate.FORCED (the command-line flags), then the paper (perforated unless it has a backing)."""
    from stickers import perforate as PF
    paper = paper or ("labels-2x-half-letter" if labels == "2x-half-letter" else "plain")
    use_perf = PF.wants_perforation(paper, PF.FORCED if perforate is None else perforate)
    date = date or _dt.date.today().isoformat()
    folder = Path(out_dir or jobs_dir()) / f"{date}-{slug}"
    folder.mkdir(parents=True, exist_ok=True)
    save_pdf(folder / "print.pdf", [page], dpi)
    if duplex:
        from . import duplex as dx
        back = dx.Guides.from_cutsheet(sheet).back_page(duplex, dpi, footer=name)
        dx.write_duplex(folder / "print-duplex.pdf", page, back, dpi)
    else:
        (folder / "print-duplex.pdf").unlink(missing_ok=True)
    (folder / "cut.svg").write_text(sheet.svg(folds=True, perforate=use_perf))
    # older crafts versions wrote a red-only copy for a pnc that cut green; it is stale now
    (folder / "cut-red-only.svg").unlink(missing_ok=True)
    preview(page, sheet, seam=seam).save(folder / "preview.png", optimize=True)
    if instructions is not None:
        pages = instructions if isinstance(instructions, list) else [instructions]
        save_pdf(folder / "instructions.pdf", pages, dpi=pages[0].width / PAGE_IN[0])
    job = {
        "name": name,
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "page": "letter",
        "labels": labels,
        "kind": kind,
        "marks_in": [list(m) for m in MARKS_IN],
        "print": "print.pdf",
        "cut": "cut.svg",
        "preview": "preview.png",
        "instructions": "instructions.pdf" if instructions is not None else None,
        "stickers": len(stickers),
        "pieces": stickers,
        "notes": notes,
        # vevor-pnc v3: what to load and how deep to cut, and the project card
        "paper": paper,
        "description": description or notes,
        "steps": list(steps),
    }
    if use_perf:
        rep = sheet.perforated_cuts()[1]
        job["perforated"] = True
        job["notes"] = (notes + " " if notes else "") + rep.note()
        job["steps"] = list(steps) + [PERFORATION_STEP]
    if duplex:
        job.update(print_duplex="print-duplex.pdf", duplex=duplex, guides="back")
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return folder
