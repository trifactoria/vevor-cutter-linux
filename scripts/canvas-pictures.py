#!/usr/bin/env python3
"""Pictures for `vevor-stickers canvas` (docs/img/canvas-*.png).

usage: scripts/canvas-pictures.py OUT_DIR [DRAWING [MOCKUP]]

Without DRAWING the drawn stand-in (canvas.demo_drawing) is used: the docs pictures come from it, never from
a user's photo.  Writes OUT_DIR/canvas-overlay-left.png, -middle.png, -right.png (the traced, smoothed
outlines in red on the pencil drawing), canvas-left.png, -middle.png, -right.png (the painted canvases,
rendered from the cut windows), canvas-foam-continuity.png (the three side by side, 1 in apart, the foam
heights at the seams marked) and canvas-stencil-<page>.png (each stencil page's preview).  The project itself
goes to a temporary folder.
"""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stickers import canvas as C                   # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("drawing", nargs="?")
    ap.add_argument("mockup", nargs="?")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    drawing = a.drawing or C.demo_drawing()
    with tempfile.TemporaryDirectory() as tmp:
        folder, *_ = C.write_project(drawing, Path(tmp) / "job", mockup=a.mockup, log=lambda *x: None)
        names = [f"canvas-{n}" for n in ("left", "middle", "right", "foam-continuity")]
        names += [f"canvas-overlay-{n}" for n in ("left", "middle", "right")]
        for n in names:
            shutil.copy2(folder / f"{n}.png", out / f"{n}.png")
        for d in sorted((folder / "pages").iterdir()):
            shutil.copy2(d / "preview.png", out / f"canvas-stencil-{d.name}.png")
    print(out)


if __name__ == "__main__":
    main()
