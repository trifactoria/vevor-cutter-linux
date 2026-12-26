"""The built-in projects: "Calibrate size" (a letter sheet with 4 crosshairs at
a known spacing and a 100 mm reference square) and "100 mm test square" (a
vinyl job for the ruler check).

    python3 -m pnc.calsheet          # rewrites pnc/builtin/

The print PDF is written by hand (vector lines, Helvetica), so its sizes are
exact: at actual size the crosshairs are 185 x 240 mm apart.
"""

import json
import sys
from pathlib import Path

from . import preview

BUILTIN = Path(__file__).parent / "builtin"
LETTER_MM = (215.9, 279.4)
MARKS_MM = [(15.0, 15.0), (200.0, 15.0), (15.0, 255.0), (200.0, 255.0)]
SQUARE_MM = (57.95, 95.0, 100.0)          # x, y of the top-left corner, side
ARM_MM = 5.0
PT = 72 / 25.4

CAL_DESCRIPTION = ("Measures your cutter's real size per axis and its skew, so vinyl cuts come out "
                   "at true size and square. Print once, register all 4 marks in Full mode, done.")
CAL_STEPS = [
    "Print the sheet at actual size (no scaling). Check the square with a ruler: it should be 100 mm.",
    "Load it on the cutter like any printed job and set the panel origin at the top-left corner.",
    "Choose Full registration and set all 4 marks carefully, as close to the centres as you can.",
    "When the 4th mark is set, the true-size calibration is saved (shown on this page).",
    "Optional: cut the 100 mm test square on scrap vinyl and type what your ruler says.",
]
SQUARE_DESCRIPTION = ("A 100 x 100 mm square for the ruler check of the true-size calibration. "
                      "Cut it (or draw it with a pen) and measure the sides and diagonals.")
SQUARE_STEPS = [
    "Load scrap vinyl or paper, set the panel origin at its top-left corner.",
    "Cut the square (or draw it with a pen in the holder).",
    "Measure the width, height and both diagonals in mm.",
    "Type them in on the Calibrate size page: Refine.",
]


def _pdf(ops_text):
    """One letter page with the given content stream; Helvetica as F1."""
    content = ops_text.encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


class _Page:
    """mm, y down -> PDF points, y up."""

    def __init__(self):
        self.ops = []

    def p(self, x, y):
        return f"{x * PT:.3f} {(LETTER_MM[1] - y) * PT:.3f}"

    def line(self, a, b, w=0.25):
        self.ops.append(f"{w * PT:.3f} w {self.p(*a)} m {self.p(*b)} l S")

    def rect(self, x, y, s, w=0.3):
        self.ops.append(f"{w * PT:.3f} w {self.p(x, y)} m {self.p(x + s, y)} l {self.p(x + s, y + s)} l "
                        f"{self.p(x, y + s)} l h S")

    def text(self, x, y, size_pt, s):
        s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        self.ops.append(f"BT /F1 {size_pt} Tf {self.p(x, y)} Td ({s}) Tj ET")


def calibration_files():
    """(cut.svg text, print.pdf bytes, preview.png bytes) of the calibrate-size sheet."""
    x, y, s = SQUARE_MM
    pg = _Page()
    for n, (mx, my) in enumerate(MARKS_MM, 1):
        pg.line((mx - ARM_MM, my), (mx + ARM_MM, my))
        pg.line((mx, my - ARM_MM), (mx, my + ARM_MM))
        pg.text(mx + (2 if mx < 100 else -6), my + 9, 10, str(n))
    pg.rect(x, y, s)
    pg.text(x, 40, 16, "vevor-pnc: calibrate size")
    pg.text(x, 48, 9, "Print at ACTUAL SIZE (no scaling). The square must measure 100 x 100 mm.")
    pg.text(x, 54, 9, "Crosshairs 1-2 and 3-4: 185 mm apart. 1-3 and 2-4: 240 mm apart.")
    pg.text(x, 60, 9, "Register all 4 marks in Full mode: the true-size calibration is saved.")
    pg.text(x + 38, y + s / 2, 12, "100 mm")
    pg.text(x, y + s + 8, 8, "The tool assumes the printer is accurate at actual size.")
    pg.text(x, y + s + 13, 8, "If the square is off, fix the print scaling first.")
    pdf = _pdf("\n".join(pg.ops) + "\n")

    marks_comment = ", ".join(f"({mx / 25.4:.4f},{my / 25.4:.4f})" for mx, my in MARKS_MM)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{LETTER_MM[0]}mm" height="{LETTER_MM[1]}mm" '
           f'viewBox="0 0 {LETTER_MM[0]} {LETTER_MM[1]}">',
           f"<!-- registration crosshair centres (in): {marks_comment} -->"]
    for n, (mx, my) in enumerate(MARKS_MM, 1):
        svg.append(f'<path data-pnc-mark="{n}" fill="none" stroke="blue" stroke-width="0.25" '
                   f'd="M{mx - ARM_MM},{my} H{mx + ARM_MM} M{mx},{my - ARM_MM} V{my + ARM_MM}"/>')
    svg.append(f'<path id="reference-square" fill="none" stroke="red" stroke-width="0.25" '
               f'd="M{x},{y} H{x + s} V{y + s} H{x} Z"/>')
    svg.append("</svg>")

    dpi = 60
    k = dpi / 25.4
    c = preview.Canvas(int(LETTER_MM[0] * k), int(LETTER_MM[1] * k))
    for mx, my in MARKS_MM:
        c.cross((mx * k, my * k), ARM_MM * k, (0, 0, 0), 1.5)
    for ty, w in ((40, 70), (48, 95), (54, 90), (60, 95)):
        c.rect_fill(x * k, (ty - 3) * k, (x + w) * k, ty * k, (200, 200, 200))
    sq = [(x, y), (x + s, y), (x + s, y + s), (x, y + s), (x, y)]
    c.polyline([(px * k, py * k) for px, py in sq], (220, 20, 20), 2.0)
    return "\n".join(svg) + "\n", pdf, c.png()


def square_files():
    """(cut.svg, preview.png) of the 100 mm test square (vinyl, no marks)."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">\n'
           '<path fill="none" stroke="red" stroke-width="0.25" d="M0,0 H100 V100 H0 Z"/>\n</svg>\n')
    c = preview.Canvas(200, 200)
    c.polyline([(10, 10), (190, 10), (190, 190), (10, 190), (10, 10)], (220, 20, 20), 2.0)
    return svg, c.png()


def write(root=BUILTIN):
    root = Path(root)
    cal = root / "calibrate-size"
    cal.mkdir(parents=True, exist_ok=True)
    svg, pdf, png = calibration_files()
    (cal / "cut.svg").write_text(svg)
    (cal / "print.pdf").write_bytes(pdf)
    (cal / "preview.png").write_bytes(png)
    (cal / "job.json").write_text(json.dumps({
        "name": "Calibrate size", "kind": "calibrate-size", "page": "letter", "paper": "plain",
        "description": CAL_DESCRIPTION, "steps": CAL_STEPS,
        "marks_in": [[round(mx / 25.4, 4), round(my / 25.4, 4)] for mx, my in MARKS_MM],
        "print": "print.pdf", "cut": "cut.svg", "preview": "preview.png"}, indent=2) + "\n")
    sq = root / "test-square-100mm"
    sq.mkdir(parents=True, exist_ok=True)
    svg, png = square_files()
    (sq / "cut.svg").write_text(svg)
    (sq / "preview.png").write_bytes(png)
    (sq / "job.json").write_text(json.dumps({
        "name": "100 mm test square", "kind": "test-square", "paper": "vinyl",
        "description": SQUARE_DESCRIPTION, "steps": SQUARE_STEPS,
        "cut": "cut.svg", "preview": "preview.png"}, indent=2) + "\n")
    return [cal, sq]


if __name__ == "__main__":
    for d in write(Path(sys.argv[1]) if len(sys.argv) > 1 else BUILTIN):
        print("wrote", d)
