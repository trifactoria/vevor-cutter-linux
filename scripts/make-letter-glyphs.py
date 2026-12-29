#!/usr/bin/env python3
"""Convert the bundled Poppins Bold outlines (A-Z, 0-9) to flattened closed
polylines in crafts/letter_glyphs.json.  Needs fontTools; the crafts code only
reads the JSON.  Units: fractions of the cap height, y up, baseline at 0.

    python3 scripts/make-letter-glyphs.py
"""
import json
import math
import string
import sys
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "crafts" / "fonts" / "Poppins-Bold.ttf"
OUT = ROOT / "crafts" / "letter_glyphs.json"
FLAT_TOL = 0.0012      # curve flattening, fraction of the cap height
RDP_TOL = 0.0010       # polyline simplification, same unit


class FlatPen(BasePen):
    def __init__(self, glyphset, n=24):
        super().__init__(glyphset)
        self.contours, self.cur, self.n = [], None, n

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):          # cubic
        p0 = self.cur[-1]
        for i in range(1, self.n + 1):
            t = i / self.n
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                             a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))

    def _qCurveToOne(self, p1, p2):             # quadratic
        p0 = self.cur[-1]
        for i in range(1, self.n + 1):
            t = i / self.n
            a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t * t
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))

    def _closePath(self):
        if self.cur:
            self.contours.append(self.cur)
        self.cur = None

    _endPath = _closePath


def rdp(pts, tol):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1e-12
    best, k = -1.0, 0
    for i in range(1, len(pts) - 1):
        d = abs(dy * (pts[i][0] - a[0]) - dx * (pts[i][1] - a[1])) / ln
        if d > best:
            best, k = d, i
    if best <= tol:
        return [a, b]
    return rdp(pts[:k + 1], tol)[:-1] + rdp(pts[k:], tol)


def simplify_closed(pts, tol):
    # drop a duplicated closing point, then split at the two points farthest apart
    if math.dist(pts[0], pts[-1]) < 1e-9:
        pts = pts[:-1]
    i = max(range(len(pts)), key=lambda k: math.dist(pts[0], pts[k]))
    a = rdp(pts[:i + 1], tol)
    b = rdp(pts[i:] + [pts[0]], tol)
    return a[:-1] + b[:-1]


def main():
    font = TTFont(str(FONT))
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    cap = None
    pen = FlatPen(gs)
    gs[cmap[ord("H")]].draw(pen)
    ys = [p[1] for c in pen.contours for p in c]
    cap = max(ys) - min(ys)
    out = {"unit": "cap height", "font": "Poppins Bold (SIL OFL 1.1)", "glyphs": {}}
    for ch in string.ascii_uppercase + string.digits:
        pen = FlatPen(gs)
        gs[cmap[ord(ch)]].draw(pen)
        contours = [simplify_closed([(x / cap, y / cap) for x, y in c], RDP_TOL) for c in pen.contours]
        out["glyphs"][ch] = {"contours": [[[round(x, 5), round(y, 5)] for x, y in c] for c in contours]}
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n")
    n = sum(len(c) for g in out["glyphs"].values() for c in g["contours"])
    print(f"wrote {OUT} ({len(out['glyphs'])} glyphs, {n} points)")


if __name__ == "__main__":
    sys.exit(main())
