"""vevor-photos: cropped photos at true size to a print-and-cut job folder.

  vevor-photos LAYOUT.json [--bleed 0.03]
  vevor-photos --image FILE --size 4x6.125 [--copies N] [--radius IN] [--bleed IN]
  ... [--tabs [--tab-gap IN] [--bridges-per-side N] [--tab-cut IN]] [--carrier 11x14 [--carrier-offset X,Y]]
  ... [--registration corners|crosshairs] [--margin IN] [--gap IN] [--keep-order] [--sheet WxH]
  vevor-photos --plan LAYOUT.json [same options]      # JSON only, no files: what fits, what is left

--registration corners (the default): no crosshairs are printed; the sheet's own four corners are the calibration
points (vevor-pnc, Corners mode), so pieces may use the whole sheet down to --margin (default 0.15 in).
--registration crosshairs: the four printed marks of the sticker sheets (Letter only; margins 0.35 in and the
top and bottom 0.85 in stay clear).  Positions left out are chosen by the MaxRects packer (90 degree turns, several
orderings; --keep-order packs in the order given).  --plan prints the placements, what did not fit, the free
rectangles that are left and the standard frames that could still be added there.

Photo paper has no backing sheet, so every photo is cut as a perforation by default (the general rule, see
stickers/perforate.py): --tabs forces it, --tabs-off / --closed-cuts gives closed cuts ("tabs": false in the layout
does the same).  Perforation = a handful of tiny uncut bridges (--tab-gap, default 0.02 in = 0.5 mm: they only keep
a piece from falling out of the sheet) per straight side: 1 under 1.5 in, 2 up to 4 in, 3 over 4 in (--bridges-per-side N for a fixed number), evenly spaced,
none inside a corner radius or within 0.25 in of a corner, corners cut.  --tab-cut IN (optional, the old model)
adds bridges until no cut segment is longer than IN.
With --test-square the 1 x 1 in test square comes twice: closed and perforated.  --tabs-off overrides "tabs" in the layout.
--carrier WxH: the printed sheet is taped on a W x H in carrier (poster board) that the rollers grip; the job's
material is the carrier, the sheet is centred on it (--carrier-offset X,Y = the sheet's top-left corner).

LAYOUT.json: {"paper": "letter", "pieces": [{"file": "crop.png", "w_in": 4, "h_in": 6.125,
  "x_in": 0.5, "y_in": 0.9, "corner_radius_in": 0}, ...]}; x_in / y_in are optional (the packer).
  Optional: "registration": "corners"|"crosshairs", "margin_in": 0.15, "gap_in": 0.15, "keep_order": false,
  "sheet": [8.5, 11], pieces may say "rotate": false (never turned), "rotated": true (placed turned), "copies": N.
  Optional: "tabs": false | true | {"gap_in": 0.02, "bridges": 2, "cut_in": optional} (a piece may say "tabs": false),
  "carrier": {"w_in": 11, "h_in": 14, "x_in": 1.25, "y_in": 1.5}.
"""
import argparse
import datetime
import json
import sys
import tempfile
from pathlib import Path

from stickers import perforate as PF

from . import job as J


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vevor-photos", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("layout", nargs="?", help="layout JSON file")
    ap.add_argument("--image", help="direct mode: one picture, centre-cropped to --size")
    ap.add_argument("--size", help="WxH in inches, e.g. 4x6.125 (direct mode)")
    ap.add_argument("--copies", type=int, default=1, help="direct mode: copies of the picture")
    ap.add_argument("--radius", type=float, default=0.0, help="direct mode: corner radius in inches")
    ap.add_argument("--bleed", type=float, default=0.0,
                    help="inches the printed picture extends past the cut line (default 0: cut on the photo edge)")
    ap.add_argument("--tabs", action="store_true", help="cut the photos as a perforation (bridges), not a closed line")
    ap.add_argument("--tabs-off", "--closed-cuts", dest="tabs_off", action="store_true",
                    help="closed cuts, whatever the layout file says (default: perforated, photo paper has no backing)")
    ap.add_argument("--tab-gap", type=float, help=f"bridge length in inches (default {J.PF.DEFAULT_GAP_IN})")
    ap.add_argument("--tab-cut", type=float, help="longest cut segment in inches (optional: old model, default: bridges by side length)")
    ap.add_argument("--bridges-per-side", type=int, help="bridges on every straight side (default: 1 / 2 / 3 by side length)")
    ap.add_argument("--carrier", metavar="WxH", help="the sheet is taped on a carrier of W x H inches")
    ap.add_argument("--carrier-offset", metavar="X,Y",
                    help="the sheet's top-left corner on the carrier, inches (default: centred)")
    ap.add_argument("--registration", choices=J.REGISTRATIONS,
                    help="corners (default: nothing printed, the sheet's corners are the reference) or crosshairs")
    ap.add_argument("--margin", type=float, help=f"corners: closest a piece may come to the sheet edge, inches (default {J.DEFAULT_MARGIN_IN})")
    ap.add_argument("--gap", type=float, help=f"clear space between pieces, inches (default {J.GAP_IN})")
    ap.add_argument("--keep-order", action="store_true", help="pack the pieces in the order given")
    ap.add_argument("--sheet", metavar="WxH", help="sheet size in inches (default 8.5x11; not with crosshairs)")
    ap.add_argument("--plan", action="store_true", help="print the packing plan as JSON and write nothing")
    ap.add_argument("--name", default="Photos")
    ap.add_argument("--slug")
    ap.add_argument("--test-square", action="store_true",
                    help='also cut a 1 x 1 in test square in the space the photos leave (layout: "test_square": true)')
    ap.add_argument("--no-test-square", action="store_true", help="no-op: the test square is off unless --test-square")
    ap.add_argument("--jobs-dir", help="library folder (default $VEVOR_JOBS_DIR or ~/Stickers/jobs)")
    ap.add_argument("--date")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    tmp = tempfile.TemporaryDirectory()
    warns = []
    try:
        if a.bleed < 0:
            raise J.LayoutError("--bleed cannot be negative")
        if a.bleed > 0.25:
            warns.append(f"--bleed {a.bleed:g} in is more than 0.25 in")
        data = {}
        if a.image:
            if not a.size or "x" not in a.size.lower():
                raise J.LayoutError("--image needs --size WxH, e.g. 4x6.125")
            w, h = (float(v) for v in a.size.lower().split("x"))
            src = Path(a.image)
            if not src.is_file():
                raise J.LayoutError(f"file not found: {src}")
            f = J.crop_to_aspect(src, w, h, Path(tmp.name) / "crop.png")
            pieces = [J.Piece(f, w, h, corner_radius_in=a.radius) for _ in range(max(1, a.copies))]
        elif a.layout:
            data = json.loads(Path(a.layout).read_text())
            _, pieces = J.parse_layout(data, base=Path(a.layout).resolve().parent, need_files=not a.plan)
        else:
            ap.error("give a LAYOUT.json or --image FILE --size WxH")
        want_square = a.test_square or data.get("test_square") is True
        setup = J.setup_from(data, registration=a.registration, margin_in=a.margin, gap_in=a.gap, sheet=a.sheet,
                             keep_order=True if a.keep_order else None)
        carrier = J.parse_carrier(data.get("carrier"), setup.sheet)
        if a.carrier:
            try:
                cw, ch = (float(v) for v in a.carrier.lower().split("x"))
                ox, oy = (None, None) if not a.carrier_offset else (float(v) for v in a.carrier_offset.split(","))
            except ValueError:
                raise J.LayoutError("--carrier needs WxH (e.g. 11x14) and --carrier-offset X,Y") from None
            carrier = J.Carrier(cw, ch, ox, oy, setup.sheet)
        elif a.carrier_offset:
            raise J.LayoutError("--carrier-offset needs --carrier WxH")
        forced = True if a.tabs else False if (a.tabs_off or data.get("tabs") is False) else None
        paper = "photo-glossy-carrier" if carrier else "photo-glossy"
        tabs = None
        if PF.wants_perforation(paper, forced):
            tabs = J.parse_tabs(data.get("tabs")) or J.Tabs()
            if a.tabs or a.tab_gap is not None or a.tab_cut is not None or a.bridges_per_side is not None:
                base = tabs or J.Tabs()
                tabs = J.Tabs(a.tab_gap if a.tab_gap is not None else base.gap,
                              a.tab_cut if a.tab_cut is not None else base.cut,
                              a.bridges_per_side if a.bridges_per_side is not None else base.bridges)
        if a.plan:
            if not a.layout:
                ap.error("--plan needs a LAYOUT.json")
            bleed = a.bleed
            print(json.dumps(J.plan(pieces, bleed, setup, test_square=bool(want_square),
                                    tabs=bool(tabs)), indent=2))
            return 0
        warns += J.load_pieces(pieces)
        J.place(pieces, a.bleed, setup)
        if want_square:
            J.add_test_square(pieces, a.bleed, tabs, setup, warns)
        folder = J.jobs_folder(a.jobs_dir) / f"{a.date or datetime.date.today().isoformat()}-{a.slug or J.slugify(a.name)}"
        if folder.exists() and not a.overwrite:
            raise J.LayoutError(f"{folder} exists (--overwrite, or another --slug)")
        J.write_job(folder, a.name, pieces, a.bleed, warnings=warns, tabs=tabs, carrier=carrier, setup=setup)
    except (J.LayoutError, OSError, json.JSONDecodeError) as e:
        print(f"vevor-photos: {e}", file=sys.stderr)
        return 1
    finally:
        tmp.cleanup()
    for w in warns + (carrier.warnings() if carrier else []):
        print(f"warning: {w}", file=sys.stderr)
    print(folder)
    return 0
