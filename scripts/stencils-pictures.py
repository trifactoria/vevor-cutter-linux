#!/usr/bin/env python3
"""Pictures for the vevor-stencils README, from a drawn Art Deco-like sheet (never a user's picture):
python3 scripts/stencils-pictures.py OUT_DIR

  stencils-sheet.png    the drawn sheet
  stencils-contact.png  the contact sheet with the design numbers (vevor-stencils SHEET --list)
  stencils-design.png   one traced design (the lotus): cut-out area dark, film white, cut lines red, ties as green
                        strips with a green ring round each
  stencils-job.png      the packed job's preview (the sheet of film, 12 x 12 in)
  stencils-tie-test.png the tie test strip's preview (ties of 0.4 0.6 0.8 1.0 1.5 2.0 mm)
  stencils-tie-zoom.png a tie at 1.0 mm, enlarged"""
import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
from PIL import Image, ImageDraw

from stencils import cli, job as J, render, split as SP, synthetic, ties as TI


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    sheet = synthetic.deco_sheet()
    sheet.save(out / "stencils-sheet.png")
    gray = np.asarray(sheet)
    designs = SP.split_designs(gray)
    SP.contact_sheet(gray, designs).save(out / "stencils-contact.png")
    lotus = designs[3]
    st = TI.build(J.crop_design(gray, lotus), 101.6, 1.0)
    render.design_picture(st, 7.0).save(out / "stencils-design.png")
    # a tie, enlarged
    t = st.ties[0]
    cx, cy = t.centre()
    k = 40.0
    pic = render.design_picture(st, k)
    r = 5 * k
    pic.crop((int(cx * k - r), int(cy * k - r), int(cx * k + r), int(cy * k + r))).save(out / "stencils-tie-zoom.png")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "sheet.png"
        sheet.save(src)
        jobs = Path(tmp) / "jobs"
        for args, slug, png in ((["--all", "--width-in", "3.5"], "a", "stencils-job.png"), (["--tie-test"], "t", "stencils-tie-test.png")):
            argv = ([str(src)] if "--tie-test" not in args else []) + args + ["--jobs-dir", str(jobs), "--slug", slug, "--date", "2026-12-31"]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                assert cli.main(argv) == 0
            Image.open(jobs / f"2026-12-31-{slug}" / "preview.png").save(out / png)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/img")
