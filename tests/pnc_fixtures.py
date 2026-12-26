"""Shared helpers for the vevor-pnc tests: put the repo root on sys.path and
build synthetic letter-page SVGs shaped like typical sticker sheets (no
real user files are copied into the repo)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CENTRES_IN = [(0.25, 0.25), (8.25, 0.25), (0.25, 10.75)]
CENTRES_MM = [(6.35, 6.35), (209.55, 6.35), (6.35, 273.05)]


def crosshair(x, y, colour="blue"):
    return (f'<path fill="none" stroke="{colour}" stroke-width="0.01" '
            f'd="M{x - 0.15:.3f},{y:.3f} H{x + 0.15:.3f} M{x:.3f},{y - 0.15:.3f} V{y + 0.15:.3f}"/>')


def comment(centres=CENTRES_IN):
    pairs = ", ".join(f"({x},{y})" for x, y in centres)
    return f"<!-- registration crosshair centres (in): {pairs} -->"


STICKERS = [
    # top label: an outline with a hole inside it
    "M1,1 L4,1 L4,4 L1,4 Z",
    "M2,2 L3,2 L3,3 L2,3 Z",
    "M5,1 L7.5,1 L7.5,3 L5,3 Z",
    # bottom label
    "M1,7 L4,7 L4,10 L1,10 Z",
    "M5,7 C6,6.5 7,6.5 7.5,7 L7.5,9 L5,9 Z",
]


def letter_svg(crosshairs=True, with_comment=True, comment_centres=CENTRES_IN,
               cross_colour="blue", extra_paths=(), stickers=STICKERS):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="8.5in" height="11in" viewBox="0 0 8.5 11">']
    if with_comment:
        parts.append(comment(comment_centres))
    for d in list(stickers) + list(extra_paths):
        parts.append(f'<path fill="none" stroke="red" stroke-width="0.01" d="{d}"/>')
    if crosshairs:
        for x, y in CENTRES_IN:
            parts.append(crosshair(x, y, cross_colour))
    parts.append("</svg>")
    return "\n".join(parts)


CENTRES4_IN = [(0.60, 0.45), (7.87, 0.45), (0.60, 9.98), (7.87, 9.98)]
CENTRES4_MM = [(x * 25.4, y * 25.4) for x, y in CENTRES4_IN]


def letter4_svg(with_comment=True, comment_centres=CENTRES4_IN, crosshairs=CENTRES4_IN, shuffle=False):
    """The v2 sheet: 4 crosshairs (1 TL, 2 TR, 3 BL, 4 BR), bottom ones ~1 in up."""
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="8.5in" height="11in" viewBox="0 0 8.5 11">']
    if with_comment:
        parts.append(comment(comment_centres))
    for d in STICKERS:
        parts.append(f'<path fill="none" stroke="red" stroke-width="0.01" d="{d}"/>')
    cs = list(crosshairs)
    if shuffle:
        cs = [cs[3], cs[1], cs[0], cs[2]]
    for x, y in cs:
        parts.append(crosshair(x, y))
    parts.append("</svg>")
    return "\n".join(parts)


def write_job(root, name, svg_text, created="2026-12-25T18:00:00", stickers=5, pdf=False, preview=True,
              meta=True, marks=CENTRES4_IN):
    """A job folder in the shared library format (job.json, cut.svg, print.pdf, preview.png)."""
    import json
    d = Path(root) / name
    d.mkdir(parents=True)
    (d / "cut.svg").write_text(svg_text)
    if pdf:
        (d / "print.pdf").write_bytes(b"%PDF-1.4 fake\n")
    if preview:
        (d / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    if meta:
        (d / "job.json").write_text(json.dumps({
            "name": name.replace("-", " "), "created": created, "page": "letter", "labels": "2x-half-letter",
            "marks_in": [list(m) for m in marks], "print": "print.pdf", "cut": "cut.svg",
            "preview": "preview.png", "stickers": stickers, "notes": ""}))
    return d


def legacy_squares_svg():
    sq = "".join(f'<rect x="{x - 0.1}" y="{y - 0.1}" width="0.2" height="0.2" fill="black"/>'
                 for x, y in CENTRES_IN)
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="8.5in" height="11in" viewBox="0 0 8.5 11">'
            + sq + '<path stroke="red" fill="none" d="M1,1 L4,1 L4,4 Z"/></svg>')
