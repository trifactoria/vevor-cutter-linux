#!/usr/bin/env python3
"""Pictures for the 3D paper letters in the bundled Poppins Bold: assembled-view diagrams of L, A and O
(docs/img/letters-assembled.png) and the sheets of the A (docs/img/letters-sheets-a.png).  Pictures from a
font file: scripts/letters-font-pictures.py.  No cutter, no printer."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from crafts import letters  # noqa: E402
from crafts.common import font  # noqa: E402


def assembled(out):
    cols = [("1  wall glued to the front", "wall"), ("2  ribs inside (front shown dashed)", "ribs"),
            ("3  back glued on", "assembled")]
    W, H = 520, 560
    sheet = Image.new("RGB", (W * 3 + 40, H * 3 + 90), "white")
    d = ImageDraw.Draw(sheet)
    d.text((20, 14), f"3D paper letters: L, A, O  (Poppins Bold, depth {letters.DEFAULT_DEPTH:g} in; cabinet view, "
                     "back shifted up and right)",
           font=font("bold", 22), fill=(30, 30, 30))
    for c, (t, _) in enumerate(cols):
        d.text((20 + c * W + 10, 52), t, font=font("sans", 20), fill=(70, 70, 70))
    for r, ch in enumerate("LAO"):
        L = letters.make_letter(ch)
        for c, (_, mode) in enumerate(cols):
            im = letters.oblique_view(L, W - 60, mode)
            im.thumbnail((W - 40, H - 70))
            sheet.paste(im, (20 + c * W + 10, 84 + r * H))
        d.text((20, 84 + r * H + H - 56),
               f"{ch}: {L.height:.1f} x {L.width:.1f} in, {len(L.wall)} wall segments, {len(L.rib_pieces)} ribs",
               font=font("sans", 18), fill=(90, 90, 90))
    sheet.save(out / "letters-assembled.png", optimize=True)


def sheets_of(ch, out):
    L = letters.make_letter(ch)
    with tempfile.TemporaryDirectory() as d:
        folder, _ = letters.build_project(ch, out_dir=d, date="2026-01-01")
        import json
        job = json.loads((folder / "job.json").read_text())
        ims = [Image.open(folder / p["preview"]).convert("RGB") for p in job["pages"]]
        titles = [p["title"] for p in job["pages"]]
    w = 520
    ims = [i.resize((w, int(i.height * w / i.width)), Image.LANCZOS) for i in ims]
    sheet = Image.new("RGB", (len(ims) * (w + 12) + 12, ims[0].height + 52), (235, 235, 232))
    dr = ImageDraw.Draw(sheet)
    for n, (im, t) in enumerate(zip(ims, titles)):
        sheet.paste(im, (12 + n * (w + 12), 40))
        dr.text((16 + n * (w + 12), 10), t, font=font("bold", 18), fill=(30, 30, 30))
    sheet.save(out / f"letters-sheets-{ch.lower()}.png", optimize=True)


def main(out=ROOT / "docs" / "img"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    assembled(out)
    sheets_of("A", out)
    print("wrote", out / "letters-assembled.png", out / "letters-sheets-a.png")


if __name__ == "__main__":
    main(*sys.argv[1:2])
