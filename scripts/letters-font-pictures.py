#!/usr/bin/env python3
"""Pictures for 3D paper letters from a font: the thin-feature treatment (font outline vs treated
outline, at the default 7 mm and at a stricter limit with both treatments), the word in cabinet view
(wall, ribs, assembled), the flat word preview, the sheets of the first letter, and a table of
sheets per letter (printed).  No cutter, no printer.

    scripts/letters-font-pictures.py [WORD] [OUT_DIR] [--font FILE] [--strict MM]

Defaults: the word "Lucky" in the bundled Shrikhand, into docs/img (letters-font-*.png).
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from crafts import letters  # noqa: E402
from crafts.common import font  # noqa: E402

INK = (30, 30, 30)


def stack(rows, title, width=None):
    """[(caption, image)] one under the other, scaled to a common width."""
    width = width or max(im.width for _, im in rows)
    rows = [(c, im.resize((width, int(im.height * width / im.width)), Image.LANCZOS)) for c, im in rows]
    H = 50 + sum(im.height + 36 for _, im in rows)
    out = Image.new("RGB", (width + 40, H), "white")
    d = ImageDraw.Draw(out)
    d.text((20, 12), title, font=font("bold", 22), fill=INK)
    y = 50
    for cap, im in rows:
        d.text((20, y), cap, font=font("sans", 19), fill=(70, 70, 70))
        out.paste(im, (20, y + 28))
        y += im.height + 36
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("word", nargs="?", default="Lucky")
    ap.add_argument("out", nargs="?", default=str(ROOT / "docs" / "img"))
    ap.add_argument("--font", default=str(ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"))
    ap.add_argument("--strict", type=float, default=12.0, help="the stricter limit for the treatment rows (mm)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    w7 = letters.Word(a.word, font=a.font)
    name = w7.source.name
    thick = letters.Word(a.word, font=a.font, min_feature_mm=a.strict, thin="thicken")
    trim = letters.Word(a.word, font=a.font, min_feature_mm=a.strict, thin="trim")
    stack([(f"limit 7 mm (default), thicken: {sum(len([c for c in g.thin.changes if c.kind != 'narrow gap']) for g in w7.glyphs)} changes",
            letters.thin_picture(w7)),
           (f"limit {a.strict:g} mm, thicken (red = added)", letters.thin_picture(thick)),
           (f"limit {a.strict:g} mm, trim (blue = removed)", letters.thin_picture(trim))],
          f"Thin features in {name}: font outline (black line) and treated outline (grey)", 1500) \
        .save(out / "letters-font-thin.png", optimize=True)

    stack([("1  wall glued to the front face", letters.word_oblique(w7, 40, "wall")),
           ("2  ribs inside (front shown dashed)", letters.word_oblique(w7, 40, "ribs")),
           ("3  back glued on", letters.word_oblique(w7, 40, "assembled"))],
          f"3D paper letters in {name}: depth {w7.depth:g} in, {w7.height:.1f} in tall overall, cabinet view", 1500) \
        .save(out / "letters-font-assembled.png", optimize=True)
    stack([("true proportions, one baseline, kerning ignored (the letters are separate pieces)",
            letters.word_preview(w7, 60, show_font=False))], f"Word preview: {name}", 1500) \
        .save(out / "letters-font-word.png", optimize=True)

    with tempfile.TemporaryDirectory() as d:
        folder, _ = letters.build_project(a.word, out_dir=d, date="2026-01-01", font=a.font)
        job = json.loads((folder / "job.json").read_text())
        first = job["pages"][0]["group"]
        pages = [p for p in job["pages"] if p["group"] == first]
        ims = [Image.open(folder / p["preview"]).convert("RGB") for p in pages]
        titles = [f"{p['title']}  [{p['paper']}]" for p in pages]
        table = job["sheets"]
    pw = 520
    ims = [i.resize((pw, int(i.height * pw / i.width)), Image.LANCZOS) for i in ims]
    sheet = Image.new("RGB", (len(ims) * (pw + 12) + 12, ims[0].height + 52), (235, 235, 232))
    dr = ImageDraw.Draw(sheet)
    for n, (im, t) in enumerate(zip(ims, titles)):
        sheet.paste(im, (12 + n * (pw + 12), 40))
        dr.text((16 + n * (pw + 12), 10), t, font=font("bold", 15), fill=INK)
    sheet.save(out / "letters-font-sheets.png", optimize=True)

    print("| letter | faces (80 lb) | walls and ribs (100 lb) | sheets |")
    print("|---|---|---|---|")
    for ch, n in table.items():
        print(f"| {ch} | {n['faces']} | {n['structure']} | {n['total']} |")
    print(f"| total | {sum(n['faces'] for n in table.values())} | {sum(n['structure'] for n in table.values())} | "
          f"{sum(n['total'] for n in table.values())} |")
    print("warnings:")
    for wn in w7.warnings():
        print("  " + wn)
    print("wrote", *(out / f for f in ("letters-font-thin.png", "letters-font-assembled.png", "letters-font-word.png",
                                       "letters-font-sheets.png")))


if __name__ == "__main__":
    main()
