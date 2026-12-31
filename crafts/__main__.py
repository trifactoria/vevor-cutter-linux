"""vevor-crafts: paper crafts as vevor-pnc print-and-cut jobs.

  vevor-crafts card-xmas   pop-up Christmas card + its cover sticker sheet
  vevor-crafts flexagon    trihexaflexagons (two strips on one sheet)
  vevor-crafts dodeca      dodecahedron ornaments
  vevor-crafts all         all of the above
  vevor-crafts letters TEXT   big 3D paper letters from any font (--font), a page group per letter

Images: --images FILE (role -> path JSON), default
~/.config/vevor-crafts/images.json; --synthetic uses drawn stand-ins.
Texts and card figures: --spec FILE (TOML), default
~/.config/vevor-crafts/card.toml; without one, generic texts.
Jobs go to $VEVOR_JOBS_DIR or ~/Stickers/jobs (--out overrides).
"""

import argparse
import sys

from . import spec as specmod
from .images import ROLES, ImageSet, config_path


def _perforate_args(ap):
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--perforate", action="store_true",
                   help="cut the plain straight outer edges as a perforation (tiny bridges) whatever the paper")
    g.add_argument("--closed-cuts", action="store_true",
                   help="closed cuts whatever the paper (default: perforated on paper without a backing; "
                        "the fold/glue flaps are never perforated)")


def _perforate_set(a):
    from stickers import perforate as PF
    PF.set_forced(True if a.perforate else False if a.closed_cuts else None)


def letters_main(argv):
    ap = argparse.ArgumentParser(prog="vevor-crafts letters",
                                 description="Big 3D paper letters from any font: front, back, wall strips and ribs "
                                             "on cardstock sheets, the word at its true proportions.")
    ap.add_argument("text", help="the word (each distinct character once; case kept with --font)")
    ap.add_argument("--font", help="a .ttf or .otf file (default: the bundled Poppins Bold capitals, A-Z and 0-9)")
    ap.add_argument("--height", type=float, default=8.5,
                    help="height of the tallest part of the word, descenders included, in inches (default 8.5; "
                         "the whole word shrinks if a letter is too wide for a sheet)")
    ap.add_argument("--depth", type=float, default=1.5, help="depth in inches (default 1.5)")
    ap.add_argument("--ribs", type=int, default=3, help="rib scan lines per letter (default 3)")
    ap.add_argument("--min-feature", type=float, default=7.0, metavar="MM",
                    help="thinnest paper part at the final size, mm (default 7)")
    ap.add_argument("--thin", choices=["thicken", "trim", "none"], default="thicken",
                    help="what to do with parts thinner than --min-feature (default thicken; none only warns)")
    ap.add_argument("--pattern", metavar="IMAGE",
                    help="a picture printed on the outside (faces and wall strips): tiled over the whole word as one "
                         "sheet with mirrored tiles, so the letters need no painting; the cut files do not change")
    ap.add_argument("--pattern-scale", type=float, default=3.0, metavar="IN",
                    help="inches across one picture (default 3); under 150 dpi effective there is a warning")
    ap.add_argument("--guides", choices=["back", "front"],
                    help="where the piece names, numbers, fold lines and glue tabs are printed: back (a clean "
                         "front with only the pattern and the marks, the guides on the back: print-duplex.pdf, "
                         "printed on both sides) or front (on top of the print, one page). Default: back with "
                         "--pattern, front without")
    ap.add_argument("--duplex", choices=["long", "short"], default="long",
                    help="the edge the printer turns the sheet on for the back page (default long, the usual "
                         "for portrait letter; switch if the guides come out upside down behind the pieces)")
    ap.add_argument("--tabs", choices=["v", "classic"], default="v",
                    help="glue layout: v (default: flaps on the faces along the straight edges, V-cut teeth on the "
                         "wall strip along the curves, sized from the curve) or classic (long glue tabs on the wall "
                         "strip all round, as before). --instructions-only takes it from the job")
    ap.add_argument("--flat-base", type=float, nargs="?", const=0.35, default=None, metavar="IN",
                    help="cut every letter flat at the bottom so it stands on a desk: IN inches above its lowest "
                         "point (default 0.35; a bottom that is already a flat bar is only trued up, a narrow one is "
                         "trimmed deeper to 1 in). The wall gets a BASE plate there, and a letter whose centre of "
                         "mass is not well inside the base gets a FOOT plate under it. --instructions-only takes it "
                         "from the job")
    ap.add_argument("--name", help="project name (default '3D paper letters: ...')")
    ap.add_argument("--slug", help="job folder name after the date (default paper-letters-<letters>)")
    ap.add_argument("--out", help="jobs folder (default $VEVOR_JOBS_DIR or ~/Stickers/jobs)")
    ap.add_argument("--date", help="date prefix of the job folder (default today)")
    ap.add_argument("--template-dir", help="also write every sheet as NAME.svg + NAME.pdf here")
    ap.add_argument("--instructions-only", metavar="FOLDER",
                    help="rewrite only the instruction PDFs of this existing job (same TEXT and options; every "
                         "cut file must come out identical, else nothing is written)")
    _perforate_args(ap)
    a = ap.parse_args(argv)
    _perforate_set(a)
    if not 3.0 <= a.height <= 9.0:
        ap.error("--height: 3 to 9 inches (a sheet is 11 in with the marks)")
    if not 0.5 <= a.depth <= 3.0:
        ap.error("--depth: 0.5 to 3 inches")
    if not 1.0 <= a.min_feature <= 30.0:
        ap.error("--min-feature: 1 to 30 mm")
    from . import fontglyphs, letters
    if a.instructions_only:
        try:
            files = letters.rewrite_instructions(a.instructions_only, a.text, font=a.font, height=a.height,
                                                 depth=a.depth, ribs=a.ribs, min_feature=a.min_feature, thin=a.thin,
                                                 pattern=a.pattern, pattern_scale=a.pattern_scale)
        except (ValueError, OSError, letters.LayoutError, fontglyphs.GlyphError) as e:
            print(f"vevor-crafts letters: {e}", file=sys.stderr)
            return 2
        for ch, f in files.items():
            print(f"{ch}: {f}")
        print(a.instructions_only)
        return 0
    try:
        folder, made = letters.build_project(a.text, out_dir=a.out, date=a.date, height=a.height, depth=a.depth,
                                             ribs=a.ribs, name=a.name, template_dir=a.template_dir, font=a.font,
                                             min_feature=a.min_feature, thin=a.thin, slug=a.slug,
                                             pattern=a.pattern, pattern_scale=a.pattern_scale,
                                             guides=a.guides, duplex=a.duplex, tabs=a.tabs,
                                             flat_base=a.flat_base)
    except (ValueError, letters.LayoutError, fontglyphs.GlyphError) as e:   # PatternError is a ValueError
        print(f"vevor-crafts letters: {e}", file=sys.stderr)
        return 2
    word = letters.build_project.word
    note = f" (whole word scaled to {word.scale:.0%} to fit the sheets)" if word.scale < 1 else ""
    print(f"{word.source.name}: {word.height:.1f} in tall overall{note}")
    for g in word.glyphs:
        segs = sum(len(L.wall) for L in g.parts)
        ribs = sum(len(L.rib_pieces) for L in g.parts)
        print(f"{g.ch}: {g.height:.1f} x {g.width:.1f} in, {segs} wall segments, {ribs} ribs")
    for r in word.standing():
        foot = f", FOOT {r['foot_in']:.1f} in (margin {r['margin_foot_in']:.2f} in)" if r["foot"] else ""
        print(f"{r['tag']} stands: base {r['contact_in']:.1f} in ({r['cut']}, {r['trim_in']:.2f} in), centre of "
              f"mass {abs(r['margin_in']):.2f} in {'inside' if r['margin_in'] >= 0 else 'OUTSIDE'} it{foot}")
    warns = word.warnings() + letters.build_project.pattern_warnings
    if warns:
        print(f"{len(warns)} warnings:")
        for w in warns:
            print("  " + w)
    print(folder)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "letters":
        return letters_main(argv[1:])
    ap = argparse.ArgumentParser(prog="vevor-crafts", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["card-xmas", "flexagon", "dodeca", "all", "roles"])
    ap.add_argument("--images", help="JSON file: image role -> path (or {path, oval, mirror})")
    ap.add_argument("--synthetic", action="store_true", help="use drawn stand-in images")
    ap.add_argument("--spec", help="TOML file: card texts and figure roles (see crafts/card.example.toml)")
    ap.add_argument("--out", help="jobs folder (default $VEVOR_JOBS_DIR or ~/Stickers/jobs)")
    ap.add_argument("--date", help="date prefix of the job folders (default today)")
    ap.add_argument("--duplex", choices=["long", "short"],
                    help="card-xmas and dodeca: also write print-duplex.pdf, the print plus a back page with the "
                         "fold lines (seen from the back) and outlines, for printing on both sides")
    _perforate_args(ap)
    a = ap.parse_args(argv)
    _perforate_set(a)
    if a.what == "roles":
        for r, desc in ROLES.items():
            print(f"{r:16s} {desc}")
        return 0
    try:
        # --synthetic makes shareable demos: the private card.toml is only read with --spec
        spec = specmod.CardSpec() if a.synthetic and not a.spec else specmod.load(a.spec, missing_ok=False)
    except (FileNotFoundError, ValueError) as e:
        print(f"vevor-crafts: spec: {e}", file=sys.stderr)
        return 2
    for role in spec.figures:
        if role not in ROLES:
            print(f"vevor-crafts: spec: unknown figure role {role!r} (roles: vevor-crafts roles)", file=sys.stderr)
            return 2
    if a.synthetic:
        images = ImageSet.synthetic_set()
    else:
        path = a.images or config_path()
        try:
            images = ImageSet.from_config(path)
        except FileNotFoundError:
            print(f"vevor-crafts: no image list at {path}; pass --images FILE or --synthetic "
                  f"(roles: vevor-crafts roles)", file=sys.stderr)
            return 2
    made = []
    if a.what in ("card-xmas", "all"):
        from . import card
        made += card.build(images, out_dir=a.out, date=a.date, spec=spec, duplex=a.duplex)
    if a.what in ("flexagon", "all"):
        from . import flexagon
        made.append(flexagon.build(images, out_dir=a.out, date=a.date, spec=spec))
    if a.what in ("dodeca", "all"):
        from . import dodeca
        made.append(dodeca.build(images, out_dir=a.out, date=a.date, spec=spec, duplex=a.duplex))
    for f in made:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
