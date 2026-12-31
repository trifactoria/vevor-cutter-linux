#!/usr/bin/env python3
"""Pictures for `vevor-photos` from drawn placeholder images (no photos).

usage: scripts/photos-pictures.py OUT_DIR

OUT_DIR/photos-print.png (the print page as the printer gets it), photos-cut.png (cut lines over it) and
photos-bleed.png (cut page with --bleed 0.03 and rounded corners).
"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw                    # noqa: E402

from photos import job as J                         # noqa: E402


def placeholder(path, w, h, hue):
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = ((x * 200 // w + hue) % 256, 60 + y * 150 // h, 180 - x * 100 // w)
    d = ImageDraw.Draw(im)
    d.ellipse([w * .25, h * .25, w * .75, h * .75], outline="white", width=w // 40)
    d.rectangle([0, 0, w - 1, h - 1], outline="white", width=w // 80)
    im.save(path)


def build(tmp, bleed, radius, out):
    a, b = Path(tmp) / "a.png", Path(tmp) / "b.png"
    placeholder(a, 1050, 1500, 0)
    placeholder(b, 1050, 1500, 90)
    pieces = [J.Piece(a, 3.5, 5.0, corner_radius_in=radius), J.Piece(b, 3.5, 5.0, corner_radius_in=radius)]
    J.load_pieces(pieces)
    J.place(pieces, bleed)
    J.add_test_square(pieces, bleed)
    J.write_job(Path(out), "Photos demo", pieces, bleed)
    return out


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        j0 = build(t, 0.0, 0.0, Path(t) / "j0")
        j1 = build(t, 0.03, 0.25, Path(t) / "j1")
        subprocess.run(["pdftoppm", "-png", "-r", "60", "-singlefile", str(j0 / "print.pdf"), str(out / "photos-print")], check=True)
        Image.open(j0 / "preview.png").save(out / "photos-cut.png")
        Image.open(j1 / "preview.png").save(out / "photos-bleed.png")
        subprocess.run(["pdftoppm", "-png", "-r", "60", "-singlefile", str(j1 / "print.pdf"), str(out / "photos-bleed-print")], check=True)
    print(out)


if __name__ == "__main__":
    main()
