#!/usr/bin/env python3
"""Pictures of the per-letter assembly instructions for the docs: every page of one letter as a PNG
(letters-assembly-<tag>-1.png is the parts page, -2 the map) and two step pictures (joining the strips,
the wall on the front face).  The word is "Lucky" in the bundled Shrikhand, the pattern the drawn stand-in.

    uv run --no-project --with pillow --with numpy --with opencv-python-headless --with fonttools python \
        scripts/letters-assembly-pictures.py [OUT_DIR] [LETTER] [WORD]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crafts import assembly as asm, letters, pattern as pat  # noqa: E402


def main(out="docs/img", ch="L", text="Lucky"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    word = letters.Word(text, font=ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf")
    g = next(x for x in word.glyphs if x.ch == ch)
    pt = pat.Pattern(pat.demo_pattern(1024), 3.0)
    pages = asm.glyph_pages(g, pattern=pt)
    tag = g.page_tag
    for i, p in enumerate(pages, 1):
        p.save(out / f"letters-assembly-{tag}-{i}.png", optimize=True)
    L = g.parts[0]
    asm.join_picture(L).save(out / "letters-assembly-step-join.png", optimize=True)
    asm.tray_view(L, 60, walls=[L.wall[0].id], strip_names=True, start=True).save(
        out / "letters-assembly-step-wall.png", optimize=True)
    print(out)


if __name__ == "__main__":
    main(*sys.argv[1:])
