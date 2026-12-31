#!/usr/bin/env python3
"""Pictures of the photo fit planner: the three-piece layout (4 x 5 1/8, 4 x 6 1/8, 3.5 x 5) before and after.

    python3 scripts/photos-fit-pictures.py OUT_DIR

fit-before.png: crosshairs registration, pieces never turned (the old way): the third piece has no room.
fit-after.png: corners registration (margin 0.15 in): all three fit, the free rectangles and the frames that
could still be added are drawn.  Both come from `vevor-photos --plan` (photos.job.plan); no pictures are used.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from photos import job as J            # noqa: E402
from stickers import layout as L       # noqa: E402

K = 60                                  # px per inch
COLOURS = [(120, 170, 230), (240, 170, 110), (140, 200, 140), (200, 150, 210)]
SIZES = [(4, 5.125), (4, 6.125), (3.5, 5)]


def draw(plan, title, out):
    sh = plan["sheet"]
    W, H = round(sh["w_in"] * K), round(sh["h_in"] * K)
    im = Image.new("RGB", (W + 40, H + 70), "white")
    d = ImageDraw.Draw(im)
    d.text((20, 8), title, fill="black")
    d.rectangle([20, 30, 20 + W, 30 + H], fill=(250, 250, 247), outline="black")
    X = lambda v: 20 + v * K
    Y = lambda v: 30 + v * K
    m = plan["margin_in"]
    d.rectangle([X(m), Y(m), X(sh["w_in"] - m), Y(sh["h_in"] - m)], outline=(150, 150, 150))
    for f in plan["free_rects"]:
        d.rectangle([X(f["x_in"]), Y(f["y_in"]), X(f["x_in"] + f["w_in"]), Y(f["y_in"] + f["h_in"])],
                    outline=(60, 170, 90))
    if plan["registration"] == "crosshairs":
        for mx, my in L.MARKS_IN:
            c = L.MARK_CLEAR_IN
            d.ellipse([X(mx - c), Y(my - c), X(mx + c), Y(my + c)], outline=(0, 90, 255))
            d.line([X(mx - .15), Y(my), X(mx + .15), Y(my)], fill=(0, 90, 255))
            d.line([X(mx), Y(my - .15), X(mx), Y(my + .15)], fill=(0, 90, 255))
    for n, p in enumerate(plan["placements"]):
        r = [X(p["x_in"]), Y(p["y_in"]), X(p["x_in"] + p["placed_w_in"]), Y(p["y_in"] + p["placed_h_in"])]
        d.rectangle(r, fill=COLOURS[n % 4], outline=(200, 0, 0), width=2)
        d.text((r[0] + 6, r[1] + 6), f"{p['w_in']:g} x {p['h_in']:g}" + (" (turned)" if p["rotated"] else ""), fill="black")
    for t in plan["test_squares"]:
        d.rectangle([X(t["x_in"]), Y(t["y_in"]), X(t["x_in"] + t["w_in"]), Y(t["y_in"] + t["h_in"])], outline=(200, 0, 0))
        d.text((X(t["x_in"]) + 3, Y(t["y_in"]) + 3), "test", fill=(200, 0, 0))
    note = ("fits all" if plan["fits_all"] else "NO ROOM for " + ", ".join(f"{n['w_in']:g} x {n['h_in']:g}" for n in plan["not_fitted"]))
    note += f"   used {plan['used_pct']} %   could add: " + (", ".join(f"{f['count']} x {f['frame']}" for f in plan["could_add"]) or "nothing")
    d.text((20, H + 40), note, fill=(0, 100, 40) if plan["fits_all"] else (200, 0, 0))
    im.save(out)
    print("wrote", out)


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    def pieces(rotate):
        return [J.Piece("", w, h, can_rotate=rotate) for w, h in SIZES]
    before = J.plan(pieces(False), 0.0, J.Setup(J.REG_CROSSHAIRS))
    draw(before, "before: crosshairs, margins 0.35 in, nothing turned", out / "fit-before.png")
    after = J.plan(pieces(True), 0.0, J.Setup(J.REG_CORNERS))
    draw(after, "after: corners, margin 0.15 in (free space in green)", out / "fit-after.png")
    job_picture(out / "fit-after-job.png")


def job_picture(dest):
    """The real job's preview.png (cut lines red, blue brackets at the corner points) from drawn placeholders."""
    import json
    import tempfile
    from photos import cli
    with tempfile.TemporaryDirectory() as tmp:
        pcs = []
        for i, (w, h) in enumerate(SIZES):
            im = Image.new("RGB", (round(w * 150), round(h * 150)), COLOURS[i])
            ImageDraw.Draw(im).ellipse([w * 40, h * 45, w * 110, h * 105], outline="white", width=6)
            im.save(Path(tmp) / f"p{i}.png")
            pcs.append({"file": f"p{i}.png", "w_in": w, "h_in": h})
        (Path(tmp) / "layout.json").write_text(json.dumps({"pieces": pcs}))
        cli.main(["--jobs-dir", tmp, "--date", "2026-12-31", "--slug", "x", str(Path(tmp) / "layout.json")])
        Image.open(Path(tmp) / "2026-12-31-x" / "preview.png").save(dest)
    print("wrote", dest)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/img")
