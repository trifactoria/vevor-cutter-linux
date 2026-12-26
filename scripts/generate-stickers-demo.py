#!/usr/bin/env python3
"""Make-believe sticker job for the README: synthetic cutouts, no photos.

    scripts/generate-stickers-demo.py [OUT_DIR]     (default: ./stickers-demo)

Writes OUT_DIR/cutouts/*.png, OUT_DIR/demo.toml and the job folder under
OUT_DIR/jobs/. Needs numpy, Pillow and opencv (see scripts/vevor-stickers).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stickers import spec, synthetic  # noqa: E402

out = Path(sys.argv[1] if len(sys.argv) > 1 else "stickers-demo").resolve()
(out / "cutouts").mkdir(parents=True, exist_ok=True)
synthetic.butterfly().save(out / "cutouts/butterfly.png")
synthetic.butterfly(wing=(60, 150, 230), body=(20, 20, 60)).save(out / "cutouts/blue-butterfly.png")
synthetic.climber().save(out / "cutouts/climber.png")
synthetic.photo().save(out / "cutouts/photo.jpg")
(out / "demo.toml").write_text('''name = "Demo stickers"

[[sticker]]
image = "cutouts/butterfly.png"
height_in = 1.6
copies = 3

[[sticker]]
image = "cutouts/blue-butterfly.png"
height_in = 1.0
copies = 4

[[sticker]]
image = "cutouts/photo.jpg"
style = "oval"
box = [0.2, 0.1, 0.8, 0.9]
height_in = 1.6
copies = 2

[[sticker]]
image = "cutouts/climber.png"
style = "plain"
height_in = 2.4
copies = 2

[[sticker]]
image = "cutouts/climber.png"
style = "climb"
rod_mm = 8

[[sticker]]
image = "cutouts/climber.png"
style = "corner"
height_in = 1.5
copies = 2
''')
spec.make_jobs(spec.load_spec(out / "demo.toml"), out / "jobs", date="2026-12-25", overwrite=True)
