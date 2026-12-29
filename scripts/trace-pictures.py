#!/usr/bin/env python3
"""Before/after pictures for `vevor-stickers trace`.

usage: scripts/trace-pictures.py IMAGE_DIR OUT_DIR [--copies N]

For every PNG/JPG in IMAGE_DIR: OUT_DIR/trace-<name>.png (the original, then the
original with the traced cut line in red), and OUT_DIR/trace-sheet.png (a nested
page of copies of the first pictures, with the cut lines).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stickers import job as J                      # noqa: E402
from stickers import nest, trace                   # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images")
    ap.add_argument("out")
    ap.add_argument("--copies", type=int, default=2)
    ap.add_argument("--sheet-of", type=int, default=3, help="how many pictures go on the sheet picture")
    a = ap.parse_args()
    files = sorted(p for p in Path(a.images).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")
                   and p.stem.startswith("t"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    traced = []
    for p in files:
        tr = trace.trace_image(str(p))
        trace.before_after(p, tr).save(out / f"trace-{p.stem}.png", optimize=True)
        traced.append(tr)
        print(p.name, f"{len(tr.paths[0])} points", tr.warnings)
    sel = traced[::max(len(traced) // a.sheet_of, 1)][:a.sheet_of]
    placed = nest.pack([t for t in sel for _ in range(a.copies)], seam=False)[0]
    paths = J.page_paths_in(placed)
    J.render_preview(J.render_print(placed), paths, seam=False).save(out / "trace-sheet.png", optimize=True)


if __name__ == "__main__":
    main()
