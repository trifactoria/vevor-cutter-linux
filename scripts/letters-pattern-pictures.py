#!/usr/bin/env python3
"""Pictures for `vevor-crafts letters --pattern`: the front faces of two letters, one wall-strip sheet and
the assembled word in cabinet view, all with the drawn stand-in pattern (crafts.pattern.demo_pattern, not a
photo and not from a model).  No cutter, no printer.

    scripts/letters-pattern-pictures.py [WORD] [OUT_DIR] [--pattern IMAGE] [--font FILE]

Defaults: the word "Lucky" in the bundled Shrikhand, into docs/img (letters-pattern-*.png).
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from crafts import letters  # noqa: E402
from crafts import pattern as pat  # noqa: E402
from crafts.common import DPI  # noqa: E402


def face_crop(word, glyph, pt, kind="front"):
    """The printed face of one glyph, cut out of its first sheet (RGBA, outside the outline clear, so the
    marks and labels of the page stay out), and the word x, y (inches) of its top-left corner."""
    for t in letters.glyph_pages(glyph, word.depth, pattern=pt):
        page, sh = t[3], t[5]
        for pl in sh.placed:
            if pl.piece.kind == kind:
                w, h = pl.size()
                x0, y0 = int(pl.tx * DPI), int(pl.ty * DPI)
                box = (x0, y0, int((pl.tx + w) * DPI) + 1, int((pl.ty + h) * DPI) + 1)
                mask = Image.new("L", page.size, 0)
                md = ImageDraw.Draw(mask)
                cuts = pl.cuts()
                md.polygon([(x * DPI, y * DPI) for x, y in cuts[0]], fill=255)
                for hole in cuts[1:]:
                    md.polygon([(x * DPI, y * DPI) for x, y in hole], fill=0)
                im = page.crop(box).convert("RGBA")
                im.putalpha(mask.crop(box))
                L = pl.piece
                o = [l for l in glyph.parts if l.front is L][0].outline
                return im, glyph.pen_x + o.origin[0], o.origin[1] + o.height
    raise SystemExit(f"no {kind} face for {glyph.ch}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("word", nargs="?", default="Lucky")
    ap.add_argument("out", nargs="?", default=str(ROOT / "docs" / "img"))
    ap.add_argument("--pattern", help="a picture to print (default: the drawn stand-in)")
    ap.add_argument("--font", default=str(ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"))
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pt = pat.Pattern(a.pattern or pat.demo_pattern(), 3.0)
    word = letters.Word(a.word, font=a.font)
    by = {g.ch: g for g in word.glyphs}
    pair = [by[c] for c in (a.word[0], a.word[1]) if c in by][:2]
    # 1. two neighbouring faces at their true relative position: one printed sheet, the pattern flows on
    faces = [face_crop(word, g, pt) for g in pair]
    k = 0.4                                    # picture px per sheet px
    x0 = min(x for _, x, _ in faces)
    top = max(y for _, _, y in faces)
    bot = min(y - im.height / DPI for im, _, y in faces)
    right = max(x + im.width / DPI for im, x, _ in faces)
    sheet = Image.new("RGB", (int((right - x0) * DPI * k) + 40, int((top - bot) * DPI * k) + 40), "white")
    for im, x, y in faces:
        im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
        sheet.paste(im, (20 + int((x - x0) * DPI * k), 20 + int((top - y) * DPI * k)), im)
    sheet.save(out / "letters-pattern-faces.png", optimize=True)
    # 2. one wall-strip sheet (the first sheet of the first letter with walls)
    for g in word.glyphs:
        for t in letters.glyph_pages(g, word.depth, pattern=pt):
            if t[6] == "structure":
                page = t[3]
                page.resize((int(page.width * 0.4), int(page.height * 0.4)), Image.LANCZOS).save(
                    out / "letters-pattern-walls.png", optimize=True)
                break
        else:
            continue
        break
    # 3. the assembled word
    letters.word_oblique(word, ppi=48, pattern=pt).save(out / "letters-pattern-assembled.png", optimize=True)
    print(out)
    for w in pt.warnings:
        print("WARNING", w)


if __name__ == "__main__":
    main()
