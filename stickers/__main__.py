"""vevor-stickers CLI: cutout, sheet."""
import argparse
import sys

from . import cutout as C
from . import spec as S


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vevor-stickers", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("cutout", help="remove the background of photos (rembg, birefnet-general)")
    c.add_argument("photos", nargs="+")
    c.add_argument("--out", required=True, help="folder for the cutout PNGs")
    c.add_argument("--portrait", action="store_true", help="use the birefnet-portrait model")
    c.add_argument("--model", help="any other rembg model name")

    s = sub.add_parser("sheet", help="nest stickers on letter sheets and write job folders")
    s.add_argument("inputs", nargs="+", help="SPEC.toml, or images (all the same style, set by the flags)")
    s.add_argument("--name", help="job name (default: the spec's, or 'Stickers')")
    s.add_argument("--slug", help="folder name part (default: from the name)")
    s.add_argument("--notes", default="")
    s.add_argument("--style", default="plain", choices=sorted(S.STYLES))
    s.add_argument("--height-in", type=float, help="sticker height in inches")
    s.add_argument("--rod-mm", type=float, help="climb: rod diameter")
    s.add_argument("--box", type=float, nargs=4, metavar=("X0", "Y0", "X1", "Y1"), help="oval: photo region as fractions")
    s.add_argument("--copies", type=int, default=1)
    s.add_argument("--jobs-dir", help="library folder (default $VEVOR_JOBS_DIR or ~/Stickers/jobs)")
    s.add_argument("--date", help="YYYY-MM-DD for the folder name (default today)")
    s.add_argument("--overwrite", action="store_true")
    s.add_argument("--blank-preview", action="store_true", help="preview.png over a white page, without the art")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "cutout":
            model = a.model or ("birefnet-portrait" if a.portrait else "birefnet-general")
            C.run(a.photos, a.out, model=model)
            return 0
        if len(a.inputs) == 1 and a.inputs[0].endswith(".toml"):
            spec = S.load_spec(a.inputs[0])
            if a.name:
                spec.name = a.name
        else:
            spec = S.spec_from_flags(a.name or "Stickers", a.inputs, a.style, a.copies, a.notes,
                                     height_in=a.height_in, rod_mm=a.rod_mm, box=a.box)
        if a.slug:
            spec.slug = a.slug
        S.make_jobs(spec, a.jobs_dir, a.date, a.overwrite, a.blank_preview)
        return 0
    except (ValueError, OSError) as e:
        print(f"vevor-stickers: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
