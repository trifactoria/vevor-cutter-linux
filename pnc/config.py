"""Config file and state paths for vevor-pnc.

~/.config/vevor-pnc/config.json is created with these defaults on first run.
The defaults carry the 2026-12-25 hardware results for the SK720T with the
sheet loaded like a typewriter:

- machine +X = paper feed = down the page; machine +Y = along the carriage,
  into the sheet = across the page.  So page x ~ machine Y, page y ~ machine X
  (axes swapped, which is a reflection: det < 0).
- 4000 units came out a hair under 100 mm: about 40.2 units/mm.  The affine
  absorbs that; 40 is only used for jog steps and display.
- Negative coordinates work (Y = -40 drew), so a small margin below 0 is allowed.

Screen arrows follow the page as the user sees it: -> is page +x, down is page +y.
The UI has an arrow check that flips or swaps these if the guess about the
side the head starts on is wrong.
"""

import json
import os
from pathlib import Path

DEFAULTS = {
    "units_per_mm": 40.0,
    "blade_offset_mm": 0.24,
    "overcut_mm": 0.02,
    # machine unit vectors for screen -> and screen up
    "jog_right": [0, 1],
    "jog_up": [-1, 0],
    # machine vectors for page +x / +y; null = follow the arrows
    # (page_right = jog_right, page_down = -jog_up)
    "page_right": None,
    "page_down": None,
    "min_x_mm": -50,
    "min_y_mm": -50,
    "max_x_mm": 1000,
    "max_y_mm": 600,
    "seam_y_in": 5.5,
    "seam_clearance_in": 0.3,
    "park_after_cut": "origin",
    "port": 8765,
    "sim_fake": "rot=1.5,dx=20,dy=15",
    "usb_chunk": 16,
    "usb_chunk_delay_s": 0.01,
    # v2: saved by a full (all-marks) registration, used by quick mode.
    # ratio = machine X scale / Y scale, skew = shear of X against Y.
    "machine_calibration": None,
    "residual_limit_mm": 0.5,
    "drift_passes": 5,
    "printer": "EPSON_ET_4850_Series",
    # v3: the machine's absolute scale per axis and skew, from the calibrate-size
    # sheet (full registration, printed at actual size).  Used by vinyl jobs.
    "true_size_calibration": None,
    # vinyl jobs: where the design goes, from the origin (mm, right and down)
    "vinyl_offset_mm": [10, 10],
    "weed_margin_mm": 3,
    # duplex prints (guides on the back): null = the edge the job was made for (long for
    # portrait letter); "long"/"short" overrides it, for a printer that turns the sheet
    # the other way (the guides then come out upside down behind the pieces)
    "duplex_edge": None,
}


def config_dir():
    base = os.environ.get("VEVOR_PNC_CONFIG_DIR")
    if base:
        return Path(base)
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "vevor-pnc"


def state_dir():
    base = os.environ.get("VEVOR_PNC_STATE_DIR")
    if base:
        return Path(base)
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "vevor-pnc"


def load(path=None):
    path = Path(path) if path else config_dir() / "config.json"
    cfg = dict(DEFAULTS)
    if path.exists():
        with open(path) as fh:
            user = json.load(fh)
        cfg.update(user)
    else:
        save(cfg, path)
    cfg["_path"] = str(path)
    return cfg


def save(cfg, path=None):
    path = Path(path or cfg.get("_path") or config_dir() / "config.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {k: v for k, v in cfg.items() if not k.startswith("_")}
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def page_vectors(cfg):
    right = cfg.get("page_right") or cfg["jog_right"]
    down = cfg.get("page_down") or [-v for v in cfg["jog_up"]]
    return tuple(right), tuple(down)


def parse_fake(s):
    """'rot=1.5,dx=20,dy=15,sx=1.01,sy=0.99,mx=1.004,my=0.99,mskew=0.002,noise=0.2' -> dict.

    sx/sy: the printed page's scale; mx/my/mskew: the machine's own scale per
    axis and its shear (vinyl true size)."""
    out = {"rot": 0.0, "dx": 0.0, "dy": 0.0, "sx": 1.0, "sy": 1.0, "mx": 1.0, "my": 1.0, "mskew": 0.0,
           "noise": 0.0}
    for part in (s or "").split(","):
        if not part.strip():
            continue
        k, _, v = part.partition("=")
        k = k.strip()
        if k not in out:
            raise ValueError(f"--fake: unknown key {k!r} (rot, dx, dy, sx, sy, mx, my, mskew, noise)")
        out[k] = float(v)
    return out
