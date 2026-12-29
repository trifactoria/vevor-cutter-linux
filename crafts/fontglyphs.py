"""Glyph outlines for the 3D paper letters: from any TrueType/OpenType font file (fontTools), or from
the bundled Poppins Bold polylines (crafts/letter_glyphs.json, capitals and digits only).

A source gives, per character, closed polylines in font units (y up, baseline at y = 0) and the
advance width.  Curves are flattened here; nothing is scaled to inches (see letters.Word).
"""

import io
import json
import math
from pathlib import Path

FONTS_DIR = Path(__file__).with_name("fonts")
GLYPHS_FILE = Path(__file__).with_name("letter_glyphs.json")


class GlyphError(ValueError):
    pass


def signed_area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


class JsonGlyphs:
    """The bundled Poppins Bold outlines (A-Z, 0-9), in cap-height units.  Lower case is folded to
    capitals, as the letters always did with this source."""

    name = "Poppins Bold"
    fold_case = True

    def __init__(self, path=GLYPHS_FILE):
        self.glyphs = json.loads(Path(path).read_text())["glyphs"]
        self.units_per_em = 1.0

    def has(self, ch):
        return ch.upper() in self.glyphs

    def contours(self, ch):
        g = self.glyphs.get(ch.upper())
        if g is None:
            raise GlyphError(f"no outline for {ch!r} in {self.name} (A-Z and 0-9)")
        return [[tuple(p) for p in c] for c in g["contours"]]

    def advance(self, ch):
        cs = self.contours(ch)
        xs = [p[0] for c in cs for p in c]
        return max(xs) + 0.08


class FontGlyphs:
    """Outlines straight from a .ttf/.otf file.  Case is kept; any glyph in the font's cmap works."""

    fold_case = False

    def __init__(self, path):
        try:
            from fontTools.ttLib import TTFont
        except ImportError as e:            # pragma: no cover - fontTools is a dependency of --font
            raise GlyphError("reading a font file needs fontTools (pip install fonttools)") from e
        self.path = Path(path).expanduser()
        if not self.path.exists():
            raise GlyphError(f"font not found: {self.path}")
        try:
            self.font = TTFont(io.BytesIO(self.path.read_bytes()))      # no file handle left open
            self.cmap = self.font.getBestCmap() or {}
            self.glyphset = self.font.getGlyphSet()
        except Exception as e:  # noqa: BLE001 - any parse failure is a bad font file
            raise GlyphError(f"cannot read the font {self.path.name}: {e}") from e
        self.units_per_em = float(self.font["head"].unitsPerEm)
        try:
            names = self.font["name"]
            self.name = str(names.getBestFullName() or self.path.stem)
        except Exception:  # noqa: BLE001
            self.name = self.path.stem
        self._cache = {}

    def has(self, ch):
        return ord(ch) in self.cmap and bool(self.contours(ch, check=False))

    def contours(self, ch, check=True):
        if ch in self._cache:
            out = self._cache[ch]
        else:
            gname = self.cmap.get(ord(ch))
            out = []
            if gname is not None:
                pen = _FlatPen(self.glyphset, step=self.units_per_em * 0.006)
                self.glyphset[gname].draw(pen)
                out = [c for c in pen.contours if len(c) >= 3 and abs(signed_area(c)) > 1e-6 * self.units_per_em ** 2]
            self._cache[ch] = out
        if check and not out:
            raise GlyphError(f"the font {self.name} has no outline for {ch!r}")
        return [list(c) for c in out]

    def advance(self, ch):
        gname = self.cmap.get(ord(ch))
        if gname is None:
            raise GlyphError(f"the font {self.name} has no glyph for {ch!r}")
        return float(self.glyphset[gname].width)


def _pen_base():
    from fontTools.pens.basePen import BasePen
    return BasePen


class _FlatPenMixin:
    """Flattens curves to polylines: about one point per `step` font units of control polygon."""

    def _init(self, step):
        self.contours, self.cur, self.step = [], None, step

    def _n(self, pts):
        ln = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        return max(4, min(64, math.ceil(ln / self.step)))

    def _moveTo(self, p):
        self.cur = [tuple(p)]

    def _lineTo(self, p):
        self.cur.append(tuple(p))

    def _curveToOne(self, p1, p2, p3):          # cubic
        p0 = self.cur[-1]
        n = self._n([p0, p1, p2, p3])
        for i in range(1, n + 1):
            t = i / n
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                             a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))

    def _qCurveToOne(self, p1, p2):             # quadratic
        p0 = self.cur[-1]
        n = self._n([p0, p1, p2])
        for i in range(1, n + 1):
            t = i / n
            a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t * t
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))

    def _closePath(self):
        if self.cur:
            c = self.cur
            if len(c) > 1 and math.dist(c[0], c[-1]) < 1e-9:
                c = c[:-1]
            self.contours.append(c)
        self.cur = None

    def _endPath(self):
        self._closePath()


def _FlatPen(glyphset, step):
    cls = type("FlatPen", (_FlatPenMixin, _pen_base()), {})
    pen = cls(glyphset)
    pen._init(step)
    return pen


def open_source(font=None):
    """A glyph source: None = the bundled Poppins Bold polylines, else a font file path."""
    if font is None:
        return JsonGlyphs()
    return FontGlyphs(font)
