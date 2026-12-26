#!/usr/bin/env python3
"""Write a made-up letter sticker sheet for trying vevor-pnc without a real job:

    test-svg/pnc-demo-letter-cutlines.svg   cut lines (red) + 3 blue crosshairs + centres comment
    test-svg/pnc-demo-letter.svg            print artwork (stickers, crosshairs)
    test-svg/pnc-demo-letter.pdf            the same, as PDF (needs weasyprint; skipped if missing)

and two demo job folders in the library format (job.json, print.pdf, cut.svg,
preview.png), for `VEVOR_JOBS_DIR=test-svg/jobs vevor-pnc serve --sim`:

    test-svg/jobs/2026-12-25-pnc-demo-4-marks/   4 crosshairs, the v2 standard
    test-svg/jobs/2026-12-20-pnc-demo-3-marks/   the old 3-crosshair layout

Same layout convention as typical sticker sheets: 8.5 x 11 in, viewBox in inches,
two half-letter labels (seam at 5.5 in).  Old sheets: crosshairs 0.25 in from
three corners.  v2: four corners, the bottom ones about 1 in up from the
bottom edge (0.25 in is past where the rollers hold the paper).
"""

import json
import math
import sys
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "test-svg"
CENTRES = [(0.25, 0.25), (8.25, 0.25), (0.25, 10.75)]


def star(cx, cy, r_out, r_in, n=5, rot=-90):
    pts = []
    for i in range(2 * n):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(rot + 180 * i / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def poly_d(pts):
    return "M" + " L".join(f"{x:.4f},{y:.4f}" for x, y in pts) + " Z"


def rounded_rect_d(x, y, w, h, r):
    return (f"M{x + r},{y} H{x + w - r} A{r},{r} 0 0 1 {x + w},{y + r} V{y + h - r} "
            f"A{r},{r} 0 0 1 {x + w - r},{y + h} H{x + r} A{r},{r} 0 0 1 {x},{y + h - r} "
            f"V{y + r} A{r},{r} 0 0 1 {x + r},{y} Z")


def circle_d(cx, cy, r):
    return f"M{cx - r},{cy} A{r},{r} 0 1 1 {cx + r},{cy} A{r},{r} 0 1 1 {cx - r},{cy} Z"


def offset_star(cx, cy, r_out, r_in, pad, n=5):
    # A simple cut outline: the star grown by `pad` (scaled about its centre).
    k = (r_out + pad) / r_out
    return star(cx, cy, r_out * k, r_in * k, n=n)


def stickers():
    """(artwork svg, cut path d) pairs, in inches."""
    items = []
    # top label
    items.append((f'<path d="{poly_d(star(2.3, 2.6, 1.5, 0.65))}" fill="#f5b700"/>'
                  f'<circle cx="2.3" cy="2.7" r="0.35" fill="#fff6d0"/>',
                  poly_d(offset_star(2.3, 2.6, 1.5, 0.65, 0.12))))
    items.append(('<rect x="4.6" y="1.2" width="3.0" height="1.6" rx="0.3" fill="#2a9d8f"/>'
                  '<rect x="4.9" y="1.55" width="2.4" height="0.25" rx="0.1" fill="#e9f5f3"/>'
                  '<rect x="4.9" y="2.05" width="1.6" height="0.25" rx="0.1" fill="#e9f5f3"/>',
                  rounded_rect_d(4.5, 1.1, 3.2, 1.8, 0.4)))
    items.append(('<circle cx="6.1" cy="4.0" r="0.75" fill="#e76f51"/>'
                  '<circle cx="6.1" cy="4.0" r="0.35" fill="#fbe3dc"/>',
                  circle_d(6.1, 4.0, 0.87)))
    # bottom label
    items.append(('<rect x="0.9" y="6.5" width="3.2" height="2.4" rx="1.2" fill="#264653"/>'
                  '<circle cx="1.9" cy="7.7" r="0.45" fill="#e9c46a"/><circle cx="3.1" cy="7.7" r="0.45" fill="#e9c46a"/>',
                  rounded_rect_d(0.78, 6.38, 3.44, 2.64, 1.3)))
    items.append((f'<path d="{poly_d(star(6.1, 7.9, 1.6, 0.8, n=7))}" fill="#8338ec"/>',
                  poly_d(offset_star(6.1, 7.9, 1.6, 0.8, 0.12, n=7))))
    items.append(('<rect x="1.3" y="9.3" width="2.4" height="0.9" rx="0.45" fill="#ff006e"/>',
                  rounded_rect_d(1.18, 9.18, 2.64, 1.14, 0.57)))
    return items


def crosshair(x, y, colour):
    return (f'<path fill="none" stroke="{colour}" stroke-width="0.01" '
            f'd="M{x - 0.15:.3f},{y:.3f} H{x + 0.15:.3f} M{x:.3f},{y - 0.15:.3f} V{y + 0.15:.3f}"/>')


CENTRES_4 = [(0.60, 0.45), (7.87, 0.45), (0.60, 9.98), (7.87, 9.98)]
HEAD = '<svg xmlns="http://www.w3.org/2000/svg" width="8.5in" height="11in" viewBox="0 0 8.5 11">'


def cut_svg(centres):
    comment = ("<!-- registration crosshair centres (in): "
               + ", ".join(f"({x},{y})" for x, y in centres) + " -->")
    cut = [HEAD, comment]
    cut += [f'<path fill="none" stroke="red" stroke-width="0.01" d="{d}"/>' for _, d in stickers()]
    cut += [crosshair(x, y, "blue") for x, y in centres]
    cut.append("</svg>")
    return "\n".join(cut) + "\n"


def art_svg(centres, label="vevor-pnc demo sheet (made-up stickers)"):
    art = [HEAD, '<rect width="8.5" height="11" fill="#fff"/>']
    art += [a for a, _ in stickers()]
    art += [crosshair(x, y, "black").replace('stroke-width="0.01"', 'stroke-width="0.012"') for x, y in centres]
    art.append(f'<text x="4.25" y="10.6" font-size="0.14" text-anchor="middle" fill="#999" '
               f'font-family="sans-serif">{label}</text>')
    art.append("</svg>")
    return "\n".join(art) + "\n"


def to_pdf(svg_path, pdf_path):
    wp = shutil.which("weasyprint")
    if not wp:
        return False
    html = svg_path.with_suffix(".html")
    html.write_text('<html><head><style>@page { size: 8.5in 11in; margin: 0 } body { margin: 0 }'
                    ' img { display: block; width: 8.5in; height: 11in }</style></head>'
                    f'<body><img src="{svg_path.name}"></body></html>')
    try:
        subprocess.run([wp, str(html), str(pdf_path)], check=True)
    finally:
        html.unlink()
    return True


def preview_png(cut_path, pdf_path, out_path):
    """The print with the cut lines drawn over it (pnc's own PNG writer)."""
    sys.path.insert(0, str(ROOT))
    from pnc import preview, svgjob
    job = svgjob.load_svg(str(cut_path))
    dpi = 60
    c = preview.page_canvas(job.width_mm, job.height_mm, dpi, str(pdf_path) if pdf_path.exists() else None)
    s = c.w / job.width_mm
    for p in job.paths:
        c.polyline([(x * s, y * s) for x, y in p.points], (220, 20, 20), 1.5)
    out_path.write_bytes(c.png())


def job_folder(folder, centres, name, created, notes):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cut.svg").write_text(cut_svg(centres))
    art = folder / "print-art.svg"
    art.write_text(art_svg(centres))
    try:
        has_pdf = to_pdf(art, folder / "print.pdf")
    finally:
        art.unlink()
    preview_png(folder / "cut.svg", folder / "print.pdf", folder / "preview.png")
    meta = {"name": name, "created": created, "page": "letter", "labels": "2x-half-letter",
            "marks_in": [list(c) for c in centres], "print": "print.pdf", "cut": "cut.svg",
            "preview": "preview.png", "stickers": len(stickers()), "notes": notes,
            "paper": "labels-2x-half-letter",
            "description": "Made-up demo stickers: six shapes on two half-letter labels.",
            "steps": ["Print on a letter sheet of 2 half-letter labels, actual size.",
                      "Load it face up, panel origin at the top-left corner.",
                      "Register the crosshairs, then kiss cut."]}
    (folder / "job.json").write_text(json.dumps(meta, indent=2) + "\n")
    return has_pdf


def star_points(cx, cy, r_out, r_in, n=5):
    pts = []
    for i in range(2 * n):
        r = r_out if i % 2 == 0 else r_in
        a = math.pi * i / n - math.pi / 2
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def vinyl_job(folder):
    """A made-up vinyl job (no print, no marks): a star and a ring, in px
    user units at 96/in, as an Inkscape drawing would be."""
    folder.mkdir(parents=True, exist_ok=True)
    star = star_points(150, 150, 140, 60)
    d = "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in star) + " Z"
    (folder / "cut.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="420" height="300" viewBox="0 0 420 300">\n'
        f'<path fill="none" stroke="black" d="{d}"/>\n'
        '<circle cx="340" cy="150" r="70" fill="none" stroke="black"/>\n'
        '<circle cx="340" cy="150" r="45" fill="none" stroke="black"/>\n</svg>\n')
    from pnc.preview import Canvas
    c = Canvas(420, 300)
    c.polyline(star + [star[0]], (30, 30, 30), 3)
    for r in (70, 45):
        ring = [(340 + r * math.cos(t / 30 * math.pi), 150 + r * math.sin(t / 30 * math.pi)) for t in range(61)]
        c.polyline(ring, (30, 30, 30), 3)
    (folder / "preview.png").write_bytes(c.png())
    (folder / "job.json").write_text(json.dumps({
        "name": "Demo vinyl star", "created": "2026-12-24T12:00:00", "paper": "vinyl",
        "cut": "cut.svg", "preview": "preview.png",
        "description": "A made-up vinyl decal: a star and a ring, about 11 x 8 cm.",
        "steps": ["Load vinyl, backing down; panel origin at its top-left corner.",
                  "Kiss cut, then weed the waste vinyl.",
                  "Transfer tape on top, then apply."]}, indent=2) + "\n")


def main():
    (OUT / "pnc-demo-letter-cutlines.svg").write_text(cut_svg(CENTRES))
    art = OUT / "pnc-demo-letter.svg"
    art.write_text(art_svg(CENTRES))
    has_pdf = to_pdf(art, OUT / "pnc-demo-letter.pdf")
    jobs = OUT / "jobs"
    job_folder(jobs / "2026-12-25-pnc-demo-4-marks", CENTRES_4, "Demo stickers (4 marks)",
               "2026-12-25T18:00:00", "made-up demo sheet")
    job_folder(jobs / "2026-12-20-pnc-demo-3-marks", CENTRES, "Demo stickers (old 3-mark sheet)",
               "2026-12-20T10:00:00", "made-up demo sheet, old layout")
    vinyl_job(jobs / "2026-12-24-pnc-demo-vinyl-star")
    print("wrote pnc-demo-letter-cutlines.svg, pnc-demo-letter.svg"
          + (", pnc-demo-letter.pdf" if has_pdf else " (weasyprint not found, so no PDFs)")
          + " and test-svg/jobs/")


if __name__ == "__main__":
    main()
