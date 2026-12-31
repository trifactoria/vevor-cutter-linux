"""vevor-photos: cropped photos at true size to a print-and-cut job folder.

  vevor-photos LAYOUT.json [--bleed 0.03]
  vevor-photos --image FILE --size 4x6.125 [--copies N] [--radius IN] [--bleed IN]
  ... [--tabs [--tab-gap IN] [--tab-cut IN]] [--carrier 11x14 [--carrier-offset X,Y]]

--tabs cuts every photo as a perforation: segments (--tab-cut, default 0.5 in) with small uncut bridges
(--tab-gap, default 0.06 in), one centred on each straight side, none inside a corner radius, corners cut.
The 1 x 1 in test square then comes twice: closed and perforated.  --tabs-off overrides "tabs" in the layout.
--carrier WxH: the printed sheet is taped on a W x H in carrier (poster board) that the rollers grip; the job's
material is the carrier, the sheet is centred on it (--carrier-offset X,Y = the sheet's top-left corner).

LAYOUT.json: {"paper": "letter", "pieces": [{"file": "crop.png", "w_in": 4, "h_in": 6.125,
  "x_in": 0.5, "y_in": 0.9, "corner_radius_in": 0}, ...]}; x_in / y_in are optional (first free spot).
  Optional: "tabs": true | {"gap_in": 0.06, "cut_in": 0.5} (a piece may say "tabs": false),
  "carrier": {"w_in": 11, "h_in": 14, "x_in": 1.25, "y_in": 1.5}.
"""
import argparse
import datetime
import json
import sys
import tempfile
from pathlib import Path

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
    ap.add_argument("--tabs-off", action="store_true", help="closed cuts, whatever the layout file says")
    ap.add_argument("--tab-gap", type=float, help=f"bridge length in inches (default {J.PF.DEFAULT_GAP_IN})")
    ap.add_argument("--tab-cut", type=float, help=f"longest cut segment in inches (default {J.PF.DEFAULT_CUT_IN})")
    ap.add_argument("--carrier", metavar="WxH", help="the sheet is taped on a carrier of W x H inches")
    ap.add_argument("--carrier-offset", metavar="X,Y",
                    help="the sheet's top-left corner on the carrier, inches (default: centred)")
    ap.add_argument("--name", default="Photos")
    ap.add_argument("--slug")
    ap.add_argument("--no-test-square", action="store_true", help="leave out the 1 x 1 in test square")
    ap.add_argument("--jobs-dir", help="library folder (default $VEVOR_JOBS_DIR or ~/Stickers/jobs)")
    ap.add_argument("--date")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    tmp = tempfile.TemporaryDirectory()
    try:
        if a.bleed < 0 or a.bleed > 0.25:
            raise J.LayoutError("--bleed must be between 0 and 0.25 in")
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
            _, pieces = J.parse_layout(data, base=Path(a.layout).resolve().parent)
        else:
            ap.error("give a LAYOUT.json or --image FILE --size WxH")
        tabs = None
        if not a.tabs_off:
            tabs = J.parse_tabs(data.get("tabs"))
            if a.tabs or a.tab_gap is not None or a.tab_cut is not None:
                base = tabs or J.Tabs()
                tabs = J.Tabs(a.tab_gap if a.tab_gap is not None else base.gap,
                              a.tab_cut if a.tab_cut is not None else base.cut)
        carrier = J.parse_carrier(data.get("carrier"))
        if a.carrier:
            try:
                cw, ch = (float(v) for v in a.carrier.lower().split("x"))
                ox, oy = (None, None) if not a.carrier_offset else (float(v) for v in a.carrier_offset.split(","))
            except ValueError:
                raise J.LayoutError("--carrier needs WxH (e.g. 11x14) and --carrier-offset X,Y") from None
            carrier = J.Carrier(cw, ch, ox, oy)
        elif a.carrier_offset:
            raise J.LayoutError("--carrier-offset needs --carrier WxH")
        warns = J.load_pieces(pieces)
        J.place(pieces, a.bleed)
        if not a.no_test_square:
            J.add_test_square(pieces, a.bleed, tabs)
        folder = J.jobs_folder(a.jobs_dir) / f"{a.date or datetime.date.today().isoformat()}-{a.slug or J.slugify(a.name)}"
        if folder.exists() and not a.overwrite:
            raise J.LayoutError(f"{folder} exists (--overwrite, or another --slug)")
        J.write_job(folder, a.name, pieces, a.bleed, warnings=warns, tabs=tabs, carrier=carrier)
    except (J.LayoutError, OSError, json.JSONDecodeError) as e:
        print(f"vevor-photos: {e}", file=sys.stderr)
        return 1
    finally:
        tmp.cleanup()
    for w in warns + (carrier.warnings() if carrier else []):
        print(f"warning: {w}", file=sys.stderr)
    print(folder)
    return 0
