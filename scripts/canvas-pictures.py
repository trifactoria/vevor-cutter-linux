#!/usr/bin/env python3
"""Pictures for `vevor-stickers canvas` (docs/img/canvas-*.png).

usage: scripts/canvas-pictures.py OUT_DIR [MOCKUP]

Without MOCKUP the drawn stand-in (canvas.demo_mockup) is used.  Writes
OUT_DIR/canvas-left.png, -middle.png, -right.png (the painted canvases,
rendered from the cut windows), canvas-foam-continuity.png (side by side,
1 in apart, the edge heights marked) and canvas-stencil-<page>.png (each
stencil page's preview).  The project itself goes to a temporary folder.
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
    ap.add_argument("mockup", nargs="?")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder, *_ = C.write_project(a.mockup or C.demo_mockup(), Path(tmp) / "job", log=lambda *x: None)
        for n in ("left", "middle", "right", "foam-continuity"):
            shutil.copy2(folder / f"canvas-{n}.png", out / f"canvas-{n}.png")
        for d in sorted((folder / "pages").iterdir()):
            shutil.copy2(d / "preview.png", out / f"canvas-stencil-{d.name}.png")
    print(out)


if __name__ == "__main__":
    main()
