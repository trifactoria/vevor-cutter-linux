#!/usr/bin/env python3
"""Pictures of a duplex letter sheet for the docs: the clean front (pattern and marks), its back page
(the guides), side by side, and the back turned over again laid on the front (each guide should sit on
its piece).  The word is "Lucky" in the bundled Poppins Bold, the pattern the drawn stand-in.

    uv run --no-project --with pillow --with numpy --with opencv-python-headless python \
        scripts/letters-duplex-pictures.py [OUT_DIR] [LETTER] [SHEET]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from crafts import duplex as dx, letters, pattern as pat  # noqa: E402
from crafts.common import font  # noqa: E402


def labelled(img, text, w):
    s = w / img.width
    im = img.convert("RGB").resize((w, int(img.height * s)), Image.LANCZOS)
    out = Image.new("RGB", (w + 2, im.height + 40), "white")
    out.paste(im, (1, 39))
    d = ImageDraw.Draw(out)
    d.rectangle([0, 38, w + 1, out.height - 1], outline=(170, 170, 170))
    d.text((4, 8), text, font=font("bold", 20), fill=(40, 40, 40))
    return out


def main(out="docs/img", ch="L", sheet=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    word = letters.Word("Lucky", height=8.5)
    g = next(x for x in word.glyphs if x.ch == ch)
    pt = pat.Pattern(pat.demo_pattern(1024), 3.0)
    pages = letters.glyph_pages(g, word.depth, pattern=pt)
    if sheet is None:            # the first wall sheet: folds, numbers and glue tabs
        sheet = 1 + next((i for i, t in enumerate(pages) if t[6] == "structure"), 0)
    _, title, _, front, cs, sh, kind, back = pages[min(sheet, len(pages)) - 1]
    w = 620
    a = labelled(front, f"FRONT: {title}", w)
    b = labelled(back, "BACK: the guides (printed on the other side)", w)
    both = Image.new("RGB", (a.width + b.width + 24, max(a.height, b.height)), "white")
    both.paste(a, (0, 0))
    both.paste(b, (a.width + 24, 0))
    both.save(out / "letters-duplex-front-back.png", optimize=True)
    ov = labelled(dx.overlay(front, back), "The back turned over again, laid on the front: every guide on its piece", 820)
    ov.save(out / "letters-duplex-overlay.png", optimize=True)
    print("wrote", out / "letters-duplex-front-back.png", out / "letters-duplex-overlay.png")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0] if a else "docs/img", a[1] if len(a) > 1 else "L", int(a[2]) if len(a) > 2 else None)
