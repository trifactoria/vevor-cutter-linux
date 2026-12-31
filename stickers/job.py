"""Render a page and write a job folder (job.json, print.pdf, cut.svg, preview.png)."""
import datetime
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw

from . import layout as L
from . import perforate as PF


STICKER_STEPS = [
    "Print on a letter sheet of 2 half-letter labels, actual size.",
    "Load the printed sheet face up, set the panel origin at its top-left corner.",
    "Register the 4 crosshairs (Quick is fine once the machine is calibrated).",
    "Kiss cut: through the label, not the backing.",
    "Peel the stickers.",
]


PERFORATION_STEP = ("This paper has no backing sheet, so the cuts are perforated: tiny uncut bridges (about 0.5 mm) keep "
                    "each piece in the sheet. Leave the sheet where it is until the cut is done, then tear the pieces out.")


class LayoutError(Exception):
    pass


def jobs_dir(override=None):
    import os
    return Path(override or os.environ.get("VEVOR_JOBS_DIR") or "~/Stickers/jobs").expanduser()


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "stickers"


def page_paths_in(placed):
    """All cut paths of a page in inches, outer paths before the holes of each sticker."""
    out = []
    for p in placed:
        for path in p.sticker.paths:
            out.append([((x + p.x) / L.DPI, (y + p.y) / L.DPI) for x, y in path.tolist()])
    return out


def draw_cross(d, cx, cy):
    arm = int(round(L.MARK_ARM_IN * L.DPI))
    d.line([(cx - arm, cy), (cx + arm, cy)], fill="black", width=L.MARK_LINE_PX)
    d.line([(cx, cy - arm), (cx, cy + arm)], fill="black", width=L.MARK_LINE_PX)


def render_print(placed, marks=L.MARKS_IN):
    """The letter page to print: art, white borders and the crosshairs; no cut lines."""
    pg = Image.new("RGB", (L.W, L.H), "white")
    for p in placed:
        pg.paste(p.sticker.image, (p.x, p.y), p.sticker.image)
    d = ImageDraw.Draw(pg)
    for mx, my in marks:
        draw_cross(d, int(round(mx * L.DPI)), int(round(my * L.DPI)))
    return pg


def render_preview(page, paths_in, scale=0.5, seam=True, marks=L.MARKS_IN):
    """The print (or a white page, if page is None) with the cut lines and the seam drawn on it."""
    w, h = int(L.W * scale), int(L.H * scale)
    if page is None:
        im = Image.new("RGB", (L.W, L.H), "white")
        d0 = ImageDraw.Draw(im)
        for mx, my in marks:
            draw_cross(d0, int(round(mx * L.DPI)), int(round(my * L.DPI)))
        page = im
    im = page.resize((w, h), Image.LANCZOS).convert("RGBA")
    k = L.DPI * scale
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    sy = L.SEAM_IN * k
    band = L.SEAM_CLEAR_IN * k
    if seam:
        d.rectangle([0, sy - band, w, sy + band], fill=(255, 220, 0, 55))
        for x in range(0, w, 12):
            d.line([(x, sy), (x + 6, sy)], fill=(200, 130, 0, 255), width=1)
        d.text((6, sy - band + 2), "seam 5.5 in (no cuts within 0.3 in)", fill=(160, 100, 0, 255))
    for mx, my in marks:
        d.ellipse([mx * k - L.MARK_CLEAR_IN * k, my * k - L.MARK_CLEAR_IN * k,
                   mx * k + L.MARK_CLEAR_IN * k, my * k + L.MARK_CLEAR_IN * k],
                  outline=(0, 90, 255, 120), width=1)
    for p in paths_in:
        pts = [(x * k, y * k) for x, y in p]
        d.line(pts + [pts[0]], fill=(230, 0, 0, 255), width=2)
    return Image.alpha_composite(im, ov).convert("RGB")


def cut_svg(paths_in, marks_in=L.MARKS_IN, page_in=None, closed=None, comments=()):
    """cut.svg text.  page_in = (w, h) in inches when the material is not the letter page (a carrier);
    closed = one bool per path (default all closed; an open path is a cut segment of a perforation);
    comments = extra lines for XML comments."""
    f = lambda v: f"{v:.4f}"
    pw, ph = page_in or (L.PAGE_W_IN, L.PAGE_H_IN)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{pw}in" height="{ph}in" '
           f'viewBox="0 0 {pw} {ph}">']
    if marks_in:
        out.append("<!-- registration crosshair centres (in): "
                   + ", ".join(f"({a:.2f},{b:.2f})" for a, b in marks_in) + " -->")
    for c in comments:
        out.append(f"<!-- {c} -->")
    for n, p in enumerate(paths_in):
        z = " Z" if closed is None or closed[n] else ""
        out.append('<path fill="none" stroke="red" stroke-width="0.01" d="M'
                   + " L".join(f"{f(x)},{f(y)}" for x, y in p) + z + '"/>')
    arm = L.MARK_ARM_IN
    for mx, my in marks_in:
        out.append(f'<path fill="none" stroke="blue" stroke-width="0.01" d="M{mx - arm:.3f},{my:.3f} '
                   f'H{mx + arm:.3f} M{mx:.3f},{my - arm:.3f} V{my + arm:.3f}"/>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def write_page_files(folder, name, placed, blank_preview=False, seam=True, marks=L.MARKS_IN, paper=None,
                     perforate=None, reports=None):
    """Check one page and write print.pdf, cut.svg and preview.png into folder.
    Raises LayoutError if a hard check fails.  Returns the paths (inches).
    marks=() is a vinyl page: no crosshairs and no print.pdf.
    paper (a pnc/papers.py key, default a label sheet) decides the cut lines: material with a backing keeps closed
    cuts (byte-identical to before), material without one is cut as a perforation (perforate.perforate_paths);
    perforate True / False forces it, None follows `perforate.FORCED` (the command-line flags) and then the paper.
    reports: a list; the perforation Report is appended when the page was perforated."""
    paths = page_paths_in(placed)
    problems = L.check_paths(paths, marks=marks, seam=seam)
    if problems:
        raise LayoutError(f"{name}: " + "; ".join(problems))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    page = render_print(placed, marks)
    if marks:
        page.save(folder / "print.pdf", "PDF", resolution=float(L.DPI))
    if PF.wants_perforation(paper or "labels-2x-half-letter", PF.FORCED if perforate is None else perforate):
        cuts, rep = PF.perforate_paths([(p, True) for p in paths])
        if reports is not None:
            reports.append(rep)
        (folder / "cut.svg").write_text(cut_svg([c[0] for c in cuts], marks, closed=[c[1] for c in cuts],
                                                comments=[rep.note().rstrip(".") + "; open paths are the cut segments"]))
    else:
        (folder / "cut.svg").write_text(cut_svg(paths, marks))
    render_preview(None if blank_preview else page, paths, seam=seam, marks=marks).save(folder / "preview.png")
    return paths


def write_job(folder, name, placed, notes="", created=None, blank_preview=False,
              description=None, steps=None):
    """Check and write one page as a job folder. Raises LayoutError if a hard check fails."""
    write_page_files(folder, name, placed, blank_preview)
    folder = Path(folder)
    created = created or datetime.datetime.now().replace(microsecond=0)
    job = {"name": name, "created": created.isoformat(), "page": "letter",
           "labels": "2x-half-letter", "marks_in": [list(m) for m in L.MARKS_IN],
           "print": "print.pdf", "cut": "cut.svg", "preview": "preview.png",
           "stickers": len(placed), "notes": notes,
           "paper": "labels-2x-half-letter",
           "description": description or notes or f"Sticker sheet: {len(placed)} stickers on two half-letter labels.",
           "steps": list(steps or STICKER_STEPS)}
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return job


def page_entry(pid, title, files, stickers, description="", steps=None, paper="labels-2x-half-letter"):
    """One `pages` item of job.json; files are relative to the project folder."""
    e = {"id": pid, "title": title, "description": description, "paper": paper,
         "cut": f"{files}/cut.svg", "print": f"{files}/print.pdf", "preview": f"{files}/preview.png",
         "stickers": stickers, "marks_in": [list(m) for m in L.MARKS_IN],
         "steps": list(steps or STICKER_STEPS)}
    if paper == "vinyl":                     # nothing to print, no marks
        del e["print"], e["marks_in"]
    return e


def write_project(folder, name, pages, description="", notes="", created=None, blank_preview=False,
                  steps=None, paper="labels-2x-half-letter", perforate=None):
    """Write a multi-page project: one letter sheet per page.

    pages: [(page id, title, placed, description)].  Each page's files go in
    <folder>/pages/<id>/ (print.pdf, cut.svg, preview.png); job.json lists
    them under `pages`.  Every page passes the same hard checks as write_job
    (the seam band only on label sheets: `paper` is a key of pnc/papers.py).
    A job.json without `pages` is one page; this is the multi-page form.
    """
    folder = Path(folder)
    created = created or datetime.datetime.now().replace(microsecond=0)
    entries = []
    perforated = PF.wants_perforation(paper, PF.FORCED if perforate is None else perforate)
    reports = []
    steps = list(steps or STICKER_STEPS) + ([PERFORATION_STEP] if perforated else [])
    for pid, title, placed, desc in pages:
        write_page_files(folder / "pages" / pid, f"{name} / {title}", placed, blank_preview,
                         seam=paper.startswith("labels"), marks=() if paper == "vinyl" else L.MARKS_IN,
                         paper=paper, perforate=perforated, reports=reports)
        entries.append(page_entry(pid, title, f"pages/{pid}", len(placed), desc, steps, paper))
    if perforated:
        notes = (notes + " " if notes else "") + PF.Report.total(reports).note()
    job = {"name": name, "created": created.isoformat(), "page": "letter",
           "labels": "2x-half-letter" if paper.startswith("labels") else "none",
           "paper": paper, "notes": notes,
           "description": description or f"{len(entries)} pages: pick one, print it, cut it.",
           "steps": steps, "pages": entries}
    if perforated:
        job["perforated"] = True
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return job


def combine_jobs(folder, name, sources, description="", created=None, titles=None):
    """Copy existing one-page job folders into one project, one page each.
    The sources are left as they are.  Returns the new job.json."""
    import shutil
    folder = Path(folder)
    created = created or datetime.datetime.now().replace(microsecond=0)
    entries = []
    for n, src in enumerate(sources):
        src = Path(src)
        meta = json.loads((src / "job.json").read_text())
        if meta.get("pages"):
            raise ValueError(f"{src}: already has pages")
        pid = f"page-{n + 1}"
        dest = folder / "pages" / pid
        dest.mkdir(parents=True, exist_ok=True)
        e = {k: v for k, v in meta.items() if k not in ("name", "created", "print", "cut", "preview")}
        for key, default in (("print", "print.pdf"), ("cut", "cut.svg"), ("preview", "preview.png")):
            f = src / (meta.get(key) or default)
            if f.exists():
                shutil.copy2(f, dest / f.name)
                e[key] = f"pages/{pid}/{f.name}"
        e.update(id=pid, title=(titles[n] if titles else meta.get("name") or src.name))
        entries.append(e)
    job = {"name": name, "created": created.isoformat(), "description": description or
           f"{len(entries)} pages: pick one, print it, cut it.", "pages": entries}
    (folder / "job.json").write_text(json.dumps(job, indent=2) + "\n")
    return job
