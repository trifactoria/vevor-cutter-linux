"""vevor-crafts: paper crafts as vevor-pnc print-and-cut jobs.

  vevor-crafts card-xmas   pop-up Christmas card + its cover sticker sheet
  vevor-crafts flexagon    trihexaflexagons (two strips on one sheet)
  vevor-crafts dodeca      dodecahedron ornaments
  vevor-crafts all         all of the above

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


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vevor-crafts", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["card-xmas", "flexagon", "dodeca", "all", "roles"])
    ap.add_argument("--images", help="JSON file: image role -> path (or {path, oval, mirror})")
    ap.add_argument("--synthetic", action="store_true", help="use drawn stand-in images")
    ap.add_argument("--spec", help="TOML file: card texts and figure roles (see crafts/card.example.toml)")
    ap.add_argument("--out", help="jobs folder (default $VEVOR_JOBS_DIR or ~/Stickers/jobs)")
    ap.add_argument("--date", help="date prefix of the job folders (default today)")
    a = ap.parse_args(argv)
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
        made += card.build(images, out_dir=a.out, date=a.date, spec=spec)
    if a.what in ("flexagon", "all"):
        from . import flexagon
        made.append(flexagon.build(images, out_dir=a.out, date=a.date, spec=spec))
    if a.what in ("dodeca", "all"):
        from . import dodeca
        made.append(dodeca.build(images, out_dir=a.out, date=a.date, spec=spec))
    for f in made:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
