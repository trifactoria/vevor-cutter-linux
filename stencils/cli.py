"""vevor-stencils: a sheet of black designs to paint stencils on stencil film, with small ties.

  vevor-stencils SHEET.png --list [--out DIR] [--json]     # number the designs, write a contact sheet, nothing else
  vevor-stencils SHEET.png --pick 3,7,12 [--width-in 4] [--tie-mm 1.0]
  vevor-stencils SHEET.png --all
  vevor-stencils --tie-test [--sheet 8.5x11]             # one shape with ties of 0.4 0.6 0.8 1.0 1.5 2.0 mm

SHEET.png: black shapes on white.  Clusters of ink (shapes closer than --merge px belong together) are the designs,
numbered in reading order; specks are dropped.  BLACK is cut out (the paint goes through), white stays;
--invert swaps that.  Every design is scaled to --width-in wide (default 4), traced to smooth closed outlines
(real corners kept) and packed on the sheet (default 12 x 12 in, margins 0.25 in) with the MaxRects packer of
vevor-photos; the sheet's four corners are the registration points (vevor-pnc, Corners mode).  Nothing is printed
and nothing is perforated.

Islands: white that is completely enclosed by cut-out area (the middle of an O, a petal) would fall out.  Where a
design joins them to the film with its own thin white lines, nothing is added.  Any other island gets 1 to 3 ties
by size: strips of film --tie-mm wide (default 1.0) left uncut across the cut-out band, where the band is
narrowest and the island's edge straight, never on a tight curve or near a sharp corner.
"""
import argparse
import datetime
import json
import sys
import tempfile
from pathlib import Path

from PIL import Image

from . import job as J
from . import split as SP


def _sheet_arg(a):
    return a.sheet if a.sheet else None


def _jobs_folder(a, slug):
    return J.SJ.jobs_dir(a.jobs_dir) / f"{a.date or datetime.date.today().isoformat()}-{slug}"


DEFAULT_LIST_DIR = Path("~/Stickers/stencil-lists").expanduser()


def _done(a, folder, warns):
    if a.json:
        print(json.dumps({"job": Path(folder).name, "folder": str(folder), "warnings": warns}))
        return 0
    for w in warns:
        print(f"warning: {w}", file=sys.stderr)
    print(folder)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vevor-stencils", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", nargs="?", help="a picture of black designs on white")
    ap.add_argument("--list", action="store_true", help="number the designs, write a contact sheet PNG and stop")
    ap.add_argument("--contact", metavar="FILE", help="--list: exact file for the contact sheet (default OUT/STEM-designs.png)")
    ap.add_argument("--out", metavar="DIR", help="--list: folder for the contact sheet (default ~/Stickers/stencil-lists/, created)")
    ap.add_argument("--json", action="store_true", help="print one JSON object on stdout and nothing else (for front ends)")
    ap.add_argument("--pick", metavar="N,N-N", help="design numbers to cut, e.g. 3,7,12 or 2-5")
    ap.add_argument("--all", action="store_true", help="cut every design")
    ap.add_argument("--invert", action="store_true", help="white is cut out and black stays (default: black is cut out)")
    ap.add_argument("--width-in", type=float, default=J.DEFAULT_WIDTH_IN, help="width of every design in inches (default 4)")
    ap.add_argument("--tie-mm", type=float, default=J.DEFAULT_TIE_MM,
                    help="tie width in mm (default 1.0; see the README: 0.5 is too thin for stencil film)")
    ap.add_argument("--ties", type=int, help="ties per island (default: 1 to 3 by the island's size)")
    ap.add_argument("--tie-test", action="store_true",
                    help="a small job: one shape with ties of 0.4, 0.6, 0.8, 1.0, 1.5 and 2.0 mm (no picture needed)")
    ap.add_argument("--sheet", metavar="WxH", help="sheet size in inches (default 12x12; --tie-test: 8.5x11)")
    ap.add_argument("--margin", type=float, help=f"closest a design may come to the sheet edge, inches (default {J.DEFAULT_MARGIN_IN})")
    ap.add_argument("--gap", type=float, help=f"clear space between designs, inches (default {J.DEFAULT_GAP_IN})")
    ap.add_argument("--no-rotate", action="store_true", help="never turn a design 90 degrees to pack it")
    ap.add_argument("--keep-order", action="store_true", help="pack in the order of the numbers")
    ap.add_argument("--merge", type=int, metavar="PX", help=f"shapes closer than this many source pixels are one design (default {SP.DEFAULT_MERGE_PX})")
    ap.add_argument("--min-size", type=float, default=SP.SPECK_FRAC, metavar="FRAC",
                    help=f"clusters smaller than this fraction of the sheet's longer side are specks (default {SP.SPECK_FRAC})")
    ap.add_argument("--name", help="job name")
    ap.add_argument("--slug")
    ap.add_argument("--jobs-dir", help="library folder (default $VEVOR_JOBS_DIR or ~/Stickers/jobs)")
    ap.add_argument("--date")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    warns = []
    try:
        if not 0.2 <= a.tie_mm <= 10:
            raise J.LayoutError("--tie-mm must be between 0.2 and 10")
        if a.tie_mm < 0.8 and not a.tie_test:
            warns.append(f"ties of {a.tie_mm:g} mm are thinner than 0.8 mm: on stencil film they tear at the tie or the "
                         "blade lifts there; cut the tie test strip first (--tie-test)")
        if not 1 <= a.width_in <= 60:
            raise J.LayoutError("--width-in must be between 1 and 60")
        if a.tie_test:
            setup = J.make_setup(a.sheet or "8.5x11", a.margin, a.gap, True)
            pieces = J.build_tie_test(setup, ties_per_island=a.ties or 2, warns=warns)
            J.grid_place(pieces, setup)
            name = a.name or "Stencil tie test"
            folder = _jobs_folder(a, a.slug or J.slugify(name))
            if folder.exists() and not a.overwrite:
                raise J.LayoutError(f"{folder} exists (--overwrite, or another --slug)")
            notes = ("Tie test: the same ring cut with ties of " + ", ".join(f"{t:g}" for t in J.TIE_TEST_MM) +
                     " mm (labelled on the preview, not cut). Paint through it, then peel it off: the smallest tie that "
                     "survives is the one to use with --tie-mm.")
            J.write_job(folder, name, pieces, setup, 0.0, warns, kind="stencil-tie-test", notes=notes,
                        extra={"tie_mm": None, "tie_widths_mm": list(J.TIE_TEST_MM)})
            return _done(a, folder, warns)
        if not a.image:
            ap.error("give a picture (or --tie-test)")
        src = Path(a.image)
        if not src.is_file():
            raise J.LayoutError(f"file not found: {src}")
        gray = SP.load_gray(src)
        frac = SP.ink_fraction(gray)
        if frac > 0.5:
            warns.append(f"{frac:.0%} of the picture is dark: it should be black shapes on white (use an inverted copy of "
                         "the picture, or --invert to swap what is cut)")
        designs = SP.split_designs(gray, a.merge, a.min_size)
        if not designs:
            raise J.LayoutError("no designs found (nothing dark enough, or all of it smaller than --min-size)")
        if a.list or not (a.pick or a.all):
            if a.contact:
                out = Path(a.contact)
            else:
                out = Path(a.out).expanduser() if a.out else DEFAULT_LIST_DIR
                out = out / f"{src.stem}-designs.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            SP.contact_sheet(gray, designs).save(out)
            if a.json:
                print(json.dumps({"designs": [{"number": d.number, "w_px": d.w, "h_px": d.h,
                                               "aspect": round(d.w / d.h, 4), "bbox": list(d.box)} for d in designs],
                                  "contact_sheet": str(out.resolve()), "warnings": warns}))
                return 0
            print(f"{len(designs)} designs; contact sheet: {out}")
            for d in designs:
                print(f"  {d.number:3d}  {d.w} x {d.h} px  (aspect {d.w / d.h:.2f})")
            if not a.list:
                print("choose with --pick 3,7,12 or --all", file=sys.stderr)
            return 0
        nums = [d.number for d in designs] if a.all else J.parse_pick(a.pick, len(designs))
        setup = J.make_setup(_sheet_arg(a), a.margin, a.gap, a.keep_order)
        pieces = []
        for n in nums:
            d = designs[n - 1]
            pieces.append(J.build_piece(n, J.crop_design(gray, d), a.width_in, a.tie_mm, a.invert, setup, a.ties,
                                        can_rotate=not a.no_rotate, warns=warns))
        J.place(pieces, setup)
        name = a.name or f"Stencils {src.stem}"
        folder = _jobs_folder(a, a.slug or J.slugify(name))
        if folder.exists() and not a.overwrite:
            raise J.LayoutError(f"{folder} exists (--overwrite, or another --slug)")
        contact = SP.contact_sheet(gray, designs, picked=set(nums))
        J.write_job(folder, name, pieces, setup, a.tie_mm, warns, contact=contact, invert=a.invert,
                    source={"picked": nums, "designs_on_sheet": len(designs), "file": src.name})
    except (J.LayoutError, OSError, json.JSONDecodeError) as e:
        print(f"vevor-stencils: {e}", file=sys.stderr)
        if a.json:
            print(json.dumps({"error": str(e)}))
        return 1
    return _done(a, folder, warns)
