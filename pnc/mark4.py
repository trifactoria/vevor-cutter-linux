"""Where mark 4 should be: learnt from the last registrations.

Each completed registration that set marks 1 and 4 (quick or full) records the head's movement from
mark 1's final position to mark 4's final position (cutter units), the paper and the intended
distance between the two marks on the page (page mm).  The file is mark4-history.json next to the
config (~/.config/vevor-pnc/), never in the repo or a job folder.

The prediction for a new sheet is the median, per axis, of the last 5 runs on the same paper (of the
last 5 runs on any paper when there are none on this one), each scaled by the ratio of the intended
distances when the marks are laid out differently.  With no history at all it falls back to the
nominal geometry: the page distance at the nominal units per mm, along the confirmed page directions.
"""

import json
import math
import os
import statistics
import time
from pathlib import Path

HISTORY_FILE = "mark4-history.json"
KEEP = 50            # entries kept in the file
LAST = 5             # entries the prediction uses


def history_path(cfg):
    """mark4-history.json beside the config file; None for a config that has no file (tests)."""
    p = cfg.get("_path")
    return Path(p).parent / HISTORY_FILE if p else None


_cache = {}


def load(path):
    """The entries, oldest first ([] for a missing or broken file)."""
    if path is None:
        return []
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return []
    key = (str(path), st.st_mtime_ns, st.st_size)
    if _cache.get("key") == key:
        return list(_cache["entries"])
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    entries = [e for e in (data.get("runs") if isinstance(data, dict) else None) or [] if _valid(e)]
    _cache.update(key=key, entries=entries)
    return list(entries)


def _valid(e):
    try:
        return (isinstance(e, dict) and len(e["move_units"]) == 2 and len(e["page_delta_mm"]) == 2
                and all(math.isfinite(float(v)) for v in list(e["move_units"]) + list(e["page_delta_mm"]))
                and math.hypot(*map(float, e["page_delta_mm"])) > 1.0)
    except (KeyError, TypeError, ValueError):
        return False


def record(path, paper, page_delta_mm, move_units, mode=None, job=None, replace=None):
    """Append a run (or replace the entry whose "t" is `replace`: the same sheet registered again).
    Returns the entry.  Without a path nothing is written."""
    entry = {"t": round(time.time(), 3), "when": time.strftime("%Y-%m-%dT%H:%M:%S"), "paper": paper,
             "mode": mode, "job": job,
             "page_delta_mm": [round(float(v), 3) for v in page_delta_mm],
             "move_units": [int(round(float(v))) for v in move_units]}
    if path is None:
        return entry
    path = Path(path)
    runs = load(path)
    if replace is not None:
        runs = [e for e in runs if e.get("t") != replace]
    runs.append(entry)
    runs = runs[-KEEP:]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as fh:
        json.dump({"runs": runs}, fh, indent=1)
        fh.write("\n")
    os.replace(tmp, path)
    return entry


def predict(history, paper, page_delta_mm, nominal_units):
    """-> {"move_units": [dx, dy], "source": "history" | "history-any-paper" | "nominal", "runs": n}.
    page_delta_mm: mark 4 minus mark 1 on this sheet; nominal_units: the movement the nominal geometry
    gives (used when there is no history)."""
    same = [e for e in history if e.get("paper") == paper][-LAST:]
    use, source = (same, "history") if same else (history[-LAST:], "history-any-paper")
    if not use:
        return {"move_units": [int(round(nominal_units[0])), int(round(nominal_units[1]))], "source": "nominal",
                "runs": 0}
    want = math.hypot(*page_delta_mm)
    xs, ys = [], []
    for e in use:
        k = want / math.hypot(*map(float, e["page_delta_mm"]))
        xs.append(float(e["move_units"][0]) * k)
        ys.append(float(e["move_units"][1]) * k)
    return {"move_units": [int(round(statistics.median(xs))), int(round(statistics.median(ys)))],
            "source": source, "runs": len(use)}


def page_components(move_units, page_right, page_down, units_per_mm):
    """A machine movement -> (mm along page right, mm along page down), solving the 2 x 2 system."""
    a, b = page_right
    c, d = page_down
    det = a * d - b * c
    if abs(det) < 1e-12:
        return 0.0, 0.0
    x, y = move_units[0] / units_per_mm, move_units[1] / units_per_mm
    return (x * d - y * c) / det, (a * y - b * x) / det


def describe(right_mm, down_mm):
    """'7.84 in down, 0.02 in left' (inches, as the sheet is seen)."""
    def part(v, pos, neg):
        return f"{abs(v) / 25.4:.2f} in {pos if v >= 0 else neg}"
    return part(down_mm, "down", "up") + ", " + part(right_mm, "right", "left")
