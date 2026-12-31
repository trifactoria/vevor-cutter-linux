#!/usr/bin/env python3
"""Pictures for `vevor-photos --tabs` and `--carrier` from drawn placeholder images (no photos).

usage: scripts/photos-tabs-pictures.py OUT_DIR

OUT_DIR: photos-cut-closed.png and photos-cut-tabs.png (cut.svg drawn as the cutter gets it: closed cut, then
perforation; the second one has two test squares), photos-tabs-zoom.png (the perforation of a rounded photo, enlarged),
photos-carrier-cut.png (cut.svg of a sheet on an 11 x 14 in carrier) and photos-carrier.png (its preview.png).
"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw                    # noqa: E402

from photos import job as J                         # noqa: E402

PX = 80                                             # pixels per inch in the cut.svg drawings


def placeholder(path, w, h, hue):
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = ((x * 200 // w + hue) % 256, 60 + y * 150 // h, 180 - x * 100 // w)
    ImageDraw.Draw(im).ellipse([w * .25, h * .25, w * .75, h * .75], outline="white", width=w // 40)
    im.save(path)


def draw_svg(svg_text, scale=PX, crop=None):
    """cut.svg -> image: red cut paths (open ones stay open: the gaps are the bridges), blue crosshairs."""
    m = re.search(r'width="([\d.]+)in" height="([\d.]+)in"', svg_text)
    w, h = float(m.group(1)), float(m.group(2))
    im = Image.new("RGB", (round(w * scale), round(h * scale)), "white")
    d = ImageDraw.Draw(im)
    for stroke, dd in re.findall(r'stroke="(\w+)"[^>]*d="([^"]+)"', svg_text):
        if stroke == "red":
            pts = [tuple(float(v) * scale for v in a.split(",")) for a in re.findall(r"[ML]([\d.\-]+,[\d.\-]+)", dd)]
            if dd.strip().endswith("Z"):
                pts.append(pts[0])
            d.line(pts, fill=(220, 0, 0), width=max(2, scale // 40))
        else:
            nums = [float(v) for v in re.findall(r"[-\d.]+", dd)]
            cx0, cy, cx1 = nums[0], nums[1], nums[2]
            d.line([(cx0 * scale, cy * scale), (cx1 * scale, cy * scale)], fill=(0, 80, 255), width=2)
            d.line([(((cx0 + cx1) / 2) * scale, (cy - (cx1 - cx0) / 2) * scale),
                    (((cx0 + cx1) / 2) * scale, (cy + (cx1 - cx0) / 2) * scale)], fill=(0, 80, 255), width=2)
    d.rectangle([0, 0, im.width - 1, im.height - 1], outline=(180, 180, 180))
    if crop:
        im = im.crop(tuple(round(v * scale) for v in crop))
    return im


def build(tmp, name, radius, tabs, carrier):
    a, b = Path(tmp) / "a.png", Path(tmp) / "b.png"
    placeholder(a, 1050, 1500, 0)
    placeholder(b, 1050, 1500, 90)
    pieces = [J.Piece(a, 3.5, 5.0, corner_radius_in=radius), J.Piece(b, 3.5, 5.0, corner_radius_in=radius)]
    J.load_pieces(pieces)
    J.place(pieces, 0.0)
    J.add_test_square(pieces, 0.0, tabs)
    out = Path(tmp) / name
    J.write_job(out, "Photos demo", pieces, 0.0, tabs=tabs, carrier=carrier)
    return out


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        closed = build(t, "closed", 0.0, None, None)
        tabs = build(t, "tabs", 0.0, J.Tabs(), None)
        rounded = build(t, "rounded", 0.25, J.Tabs(), None)
        carrier = build(t, "carrier", 0.25, J.Tabs(), J.Carrier(11, 14))
        draw_svg((closed / "cut.svg").read_text()).save(out / "photos-cut-closed.png")
        draw_svg((tabs / "cut.svg").read_text()).save(out / "photos-cut-tabs.png")
        draw_svg((rounded / "cut.svg").read_text(), 200, crop=(0.2, 0.2, 4.4, 2.6)).save(out / "photos-tabs-zoom.png")
        draw_svg((carrier / "cut.svg").read_text(), 60).save(out / "photos-carrier-cut.png")
        Image.open(carrier / "preview.png").save(out / "photos-carrier.png")
    print(out)


if __name__ == "__main__":
    main()
