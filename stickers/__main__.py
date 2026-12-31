"""vevor-stickers CLI: cutout, sheet, jars, nouveau, trace, leaves, collection, canvas, combine."""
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

    j = sub.add_parser("jars", help="jar labels (3.25 x 1.75 in, rounded) from NAME:KIND items")
    j.add_argument("items", nargs="*", help="'Black Beans:bean' (kinds: see stickers/jarlabels.py; default grain); none with --styles: the ten pantry names")
    j.add_argument("--name", default="Jar labels")
    j.add_argument("--slug", default="jar-labels")
    j.add_argument("--styles", help="comma-separated label styles (classic, pill, chamfer, or the shaped ones in "
                   "stickers/artlabels.py; 'art' = all ten shaped styles): one project with one page per "
                   "style (and per sheet), instead of one job per sheet")
    j.add_argument("--font", help="TTF file for the label names (default DejaVu Sans Bold)")
    j.add_argument("--jobs-dir")
    j.add_argument("--date")
    j.add_argument("--overwrite", action="store_true")
    j.add_argument("--blank-preview", action="store_true")

    n = sub.add_parser("nouveau", help="Art Nouveau jar labels (label sheet) or cardstock hang tags: "
                                       "one project, one page per style, the ten pantry names")
    n.add_argument("project", choices=["labels", "tags"])
    n.add_argument("--slug", help="folder name part (default pantry-labels-nouveau / pantry-hang-tags)")
    n.add_argument("--jobs-dir")
    n.add_argument("--date")
    n.add_argument("--overwrite", action="store_true")
    n.add_argument("--blank-preview", action="store_true")
    n.add_argument("--add-to", metavar="FOLDER", help="tags only: add the pages of --styles to this existing "
                   "project folder (other pages are left alone)")
    n.add_argument("--styles", default="leafup", help="with --add-to: tag styles to add (default leafup)")

    t = sub.add_parser("trace", help="pictures (flat art on a white background) to print-and-cut sticker "
                                     "jobs: the cut line is traced from the picture")
    t.add_argument("images", nargs="+")
    t.add_argument("--copies", type=int, default=1, help="copies of each picture nested on its sheet")
    t.add_argument("--width-in", type=float, default=2.5, help="printed width of the picture (default 2.5)")
    t.add_argument("--paper", default="labels", choices=["labels", "cardstock", "vinyl"])
    t.add_argument("--border", type=float, default=1.5, metavar="MM",
                   help="white margin between the art and the cut line (default 1.5)")
    t.add_argument("--name", default="Image stickers")
    t.add_argument("--slug", default="image-stickers")
    t.add_argument("--jobs-dir")
    t.add_argument("--date")
    t.add_argument("--overwrite", action="store_true")
    t.add_argument("--blank-preview", action="store_true")

    lv = sub.add_parser("leaves", help="leaf-shaped cardstock hang tags from sheets of leaf pictures "
                                       "(split, find the blank plate, name on it, stem hole)")
    lv.add_argument("sheets", nargs="+", help="leaf sheet pictures (3 columns x 2 rows)")
    lv.add_argument("--names", help="tag names, comma-separated")
    lv.add_argument("--names-file", help="one tag name per line")
    lv.add_argument("--leaf-names", help="leaf types in sheet order, row-major, comma-separated "
                    "(default: a table for leaves-a.png / leaves-b.png)")
    lv.add_argument("--width-in", type=float, default=1.8, help="printed width of a leaf (default 1.8)")
    lv.add_argument("--max-height-in", type=float, default=None,
                    help="narrow leaves shrink to this height (default 3, or 3.2 for single-leaf files)")
    lv.add_argument("--single", action="store_true",
                    help="each file is ONE leaf tag (also auto-detected when a file holds one leaf); "
                         "specks and halo pieces are ignored")
    lv.add_argument("--only", action="append", default=[], metavar="LEAF=N1,N2",
                    help="this leaf type gets only these names (repeatable), e.g. --only \"coffee=Coffee*6\" "
                         "(NAME*N repeats a name)")
    lv.add_argument("--description", help="project description")
    lv.add_argument("--font", help="TTF file for the names (default Fondamento)")
    lv.add_argument("--paper", default="cardstock-65lb", help="paper type (default cardstock-65lb)")
    lv.add_argument("--name", default="Leaf tags (AI sheets)")
    lv.add_argument("--slug", default="leaf-tags-ai-sheets")
    lv.add_argument("--jobs-dir")
    lv.add_argument("--date")
    lv.add_argument("--overwrite", action="store_true")
    lv.add_argument("--blank-preview", action="store_true")

    co = sub.add_parser("collection", help="a sheet of decorative label pieces to three projects: one shape per "
                                           "page, a mixed set (every name its own shape) and lid stickers")
    co.add_argument("sheet", help="the collection picture (pieces on a plain paper background)")
    co.add_argument("--names", help="label names, comma-separated (default: the eleven pantry names)")
    co.add_argument("--names-file", help="one name per line")
    co.add_argument("--paper", default="labels", choices=["labels", "cardstock-65lb"],
                    help="half-letter label sheets (seam rule) or cardstock (default labels)")
    co.add_argument("--font", help="marcellus (default), fondamento, or a TTF file")
    co.add_argument("--hole", action=argparse.BooleanOptionalAction, default=None,
                    help="a 4 mm twine hole in every label (default: on for cardstock-65lb, off for labels, where "
                         "the mixed set gets extra pages with holes); the hang-tags project always has them")
    co.add_argument("--tall-in", type=float, default=3.4, help="height of a tall label (default 3.4)")
    co.add_argument("--wide-in", type=float, default=3.2, help="width of a horizontal label (default 3.2)")
    co.add_argument("--slug", default="nouveau", help="folder name part: DATE-SLUG-labels-by-shape etc.")
    co.add_argument("--jobs-dir")
    co.add_argument("--date")
    co.add_argument("--overwrite", action="store_true")
    co.add_argument("--blank-preview", action="store_true")

    cn = sub.add_parser("canvas", help="painting stencils (vinyl, 11 x 14 in) for three canvases traced from a "
                                       "photo of the pencil drawing: stars over a foam wave")
    cn.add_argument("drawing", help="photo of the outline drawing: three pencil frames side by side")
    cn.add_argument("--mockup", help="flat-colour picture of the canvases (its colours go in the report)")
    cn.add_argument("--side", choices=("auto", "left", "right"), default="auto",
                    help="the side canvas to trace (the other is its mirror); auto: the one that traces cleaner")
    cn.add_argument("--name", default="Canvases: stars on waves")
    cn.add_argument("--slug", default="canvases-stars-on-waves")
    cn.add_argument("--jobs-dir")
    cn.add_argument("--date")
    cn.add_argument("--overwrite", action="store_true")

    m = sub.add_parser("combine", help="copy existing job folders into one multi-page project "
                                       "(the originals stay)")
    m.add_argument("jobs", nargs="+", help="job folders, one page each")
    m.add_argument("--name", required=True)
    m.add_argument("--slug", required=True)
    m.add_argument("--jobs-dir")
    m.add_argument("--date")
    m.add_argument("--description", default="")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "cutout":
            model = a.model or ("birefnet-portrait" if a.portrait else "birefnet-general")
            C.run(a.photos, a.out, model=model)
            return 0
        if a.cmd == "trace":
            from . import trace
            trace.make_project(a.images, a.copies, a.width_in, a.paper, a.border, a.name, a.slug,
                               a.jobs_dir, a.date, a.overwrite, a.blank_preview)
            return 0
        if a.cmd == "canvas":
            from . import canvas
            canvas.make(a.drawing, a.name, a.slug, a.jobs_dir, a.date, a.overwrite, mockup=a.mockup, side=a.side)
            return 0
        if a.cmd == "leaves":
            from . import leaves
            leaves.make_project(a.sheets, leaves.read_names(a.names, a.names_file),
                                [x.strip() for x in a.leaf_names.split(",") if x.strip()] if a.leaf_names else None,
                                width_in=a.width_in, font=a.font, paper=a.paper, max_height_in=a.max_height_in,
                                name=a.name, slug=a.slug, jobs_dir=a.jobs_dir, date=a.date,
                                overwrite=a.overwrite, blank_preview=a.blank_preview, single=a.single,
                                overrides=leaves.parse_only(a.only), description=a.description)
            return 0
        if a.cmd == "collection":
            from . import collection, leaves
            names = leaves.read_names(a.names, a.names_file) if (a.names or a.names_file) else None
            collection.make_projects(a.sheet, names, paper=a.paper, font=a.font, tall_in=a.tall_in,
                                     wide_in=a.wide_in, slug_prefix=a.slug, jobs_dir=a.jobs_dir, date=a.date,
                                     overwrite=a.overwrite, blank_preview=a.blank_preview, hole=a.hole)
            return 0
        if a.cmd == "combine":
            import datetime
            from . import job as J
            folder = J.jobs_dir(a.jobs_dir) / f"{a.date or datetime.date.today().isoformat()}-{a.slug}"
            if folder.exists():
                raise FileExistsError(f"{folder} exists")
            J.combine_jobs(folder, a.name, [J.jobs_dir(a.jobs_dir) / j if "/" not in j else j for j in a.jobs],
                           a.description)
            print(folder)
            return 0
        if a.cmd == "nouveau":
            from . import nouveau
            if a.add_to:
                if a.project != "tags":
                    raise SystemExit("--add-to works for tags only")
                nouveau.add_tag_pages(a.add_to, a.styles.split(","), None, a.blank_preview)
                return 0
            nouveau.make_project(a.project, None, a.jobs_dir, a.date, a.slug, a.overwrite, a.blank_preview)
            return 0
        if a.cmd == "jars":
            from . import jarlabels
            if not a.items:
                if not a.styles:
                    raise ValueError("give label items (or --styles, for the ten pantry names)")
                from .artlabels import DEFAULT_ITEMS
                a.items = DEFAULT_ITEMS
            if a.styles:
                jarlabels.make_project(a.items, [x.strip() for x in a.styles.split(",") if x.strip()],
                                       a.name, a.slug, a.jobs_dir, a.date, a.font, a.overwrite,
                                       a.blank_preview)
                return 0
            jarlabels.make_jobs(a.items, a.name, a.slug, a.jobs_dir, a.date, a.font,
                                a.overwrite, a.blank_preview)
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
