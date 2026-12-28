"""`vevor-pnc simulate`: the whole cut pipeline with no cutter
(docs/print-and-cut.md, section 9)."""

import json
import math
import random
from pathlib import Path

from . import affine, config as cfgmod, hpgl, preview, toolpath

DPI = 150
BLUE = (30, 90, 230)
RED = (220, 20, 20)
GREY = (150, 150, 150)
SEAM = (230, 160, 0)
BAND = (255, 220, 80)


def picked_from_log(path):
    marks = {}
    with open(path) as fh:
        for line in fh:
            ev = json.loads(line)
            if ev.get("event") == "mark":
                marks[ev["n"]] = tuple(ev["units"])
            elif ev.get("event") == "clear-mark":
                marks.pop(ev["n"], None)
    if not marks or 1 not in marks:
        raise ValueError(f"the log has marks {sorted(marks)}, need at least mark 1")
    # A list by mark number, None for marks not set (quick mode sets 1 and 4).
    return [marks.get(n) for n in range(1, max(marks) + 1)]


def solve_mode(job, picked, cfg, mode="full", cal=None):
    """(transform, metrics) for a mode, as the session does it."""
    upm = float(cfg["units_per_mm"])
    pr, pd = cfgmod.page_vectors(cfg)
    n = len(job.marks)
    picked = list(picked) + [None] * (n - len(picked))
    if mode == "quick":
        if n != 4:
            raise ValueError("quick mode needs a 4-mark sheet")
        if picked[0] is None or picked[3] is None:
            raise ValueError("quick mode needs marks 1 and 4")
        cal = cal if cal is not None else (cfg.get("machine_calibration") or affine.CAL_DEFAULT)
        t = affine.quick_fit(job.marks[0], job.marks[3], picked[0], picked[3], pr, pd, cal)
        met = affine.metrics(t, upm, pr, pd, orientation_confirmed=True)
        met["residuals_mm"] = None
        return t, met
    if any(p is None for p in picked):
        raise ValueError(f"full mode needs all {n} marks")
    t = affine.fit_lsq(job.marks, picked)
    met = affine.metrics(t, upm, pr, pd, orientation_confirmed=True)
    res = affine.residuals_mm(t, job.marks, picked)
    met["residuals_mm"] = res
    msg = affine.residual_refusal(res, float(cfg.get("residual_limit_mm", 0.5)))
    if msg:
        met["refusals"].append(msg)
    return t, met


def run(job, cfg, out_dir, pdf=None, fake=None, picked=None, pen_test=False, seed=1, dpi=DPI,
        mode="full", cal=None, pdf_page_no=1):
    """Write job.hpgl, preview.png and report.json into out_dir.  Returns the report."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    upm = float(cfg["units_per_mm"])
    pr, pd = cfgmod.page_vectors(cfg)
    true = None
    if fake is not None:
        f = cfgmod.parse_fake(fake) if isinstance(fake, str) else fake
        true = affine.from_params(f["rot"], f["dx"], f["dy"], f["sx"], f["sy"], upm, pr, pd,
                                  f.get("mx", 1.0), f.get("mskew", 0.0), f.get("my", 1.0))
        rng = random.Random(seed)
        picked = []
        for m in job.marks:
            X, Y = true.apply(*m)
            if f["noise"] > 0:
                r = f["noise"] * math.sqrt(rng.random())
                a = rng.random() * 2 * math.pi
                X += r * math.cos(a) * upm
                Y += r * math.sin(a) * upm
            picked.append((int(round(X)), int(round(Y))))
    if picked is None:
        raise ValueError("need fake or picked marks")
    if mode == "quick" and len(picked) == 2 and len(job.marks) == 4:
        picked = [picked[0], None, None, picked[1]]
    solved, met = solve_mode(job, picked, cfg, mode, cal)
    calibration = None
    if mode == "full" and len(job.marks) == 4 and not met["refusals"]:
        try:
            calibration = affine.calibration_from_fit(solved, pr, pd)
        except affine.RegistrationError as e:
            met["warnings"].append(str(e))
    back = (true or solved).inverse()     # cutter units -> page mm for drawing

    start = solved.inverse().apply(0, 0)
    bo = 0.0 if pen_test else float(cfg["blade_offset_mm"])
    oc = 0.0 if pen_test else float(cfg["overcut_mm"])
    ordered, polys = toolpath.build(job.paths, start, bo, oc)
    units = [[hpgl.to_units(solved, p) for p in poly] for poly in polys]
    warnings = [w["message"] for w in job.seam_warnings] + list(met["warnings"])
    errors = list(met["refusals"])
    k = upm
    bounds = (math.floor(cfg["min_x_mm"] * k), math.floor(cfg["min_y_mm"] * k),
              math.ceil(cfg["max_x_mm"] * k), math.ceil(cfg["max_y_mm"] * k))
    try:
        hpgl.check_bounds(units, bounds, [f"path {p.index + 1}" for p in ordered])
    except hpgl.BoundsError as e:
        errors.append(str(e))
    park = (0, 0) if cfg.get("park_after_cut", "origin") == "origin" else None
    lines = hpgl.emit_lines(units, park=park)
    text = "".join(lines)
    (out / "job.hpgl").write_text(text)

    strokes, _ = hpgl.parse(text)
    cut_len = 0.0
    for down, pts in strokes:
        if down:
            mm = [back.apply(*p) for p in pts]
            cut_len += sum(math.dist(a, b) for a, b in zip(mm, mm[1:]))

    # Registration error: where the intended line really lands on the page.
    max_dev = None
    if true is not None:
        inv_true = true.inverse()
        max_dev = 0.0
        for p in job.paths:
            for pt in p.points:
                q = inv_true.apply(*solved.apply(*pt))
                max_dev = max(max_dev, math.dist(q, pt))
    # Per mark: how far the registration's spot for the mark is from the
    # printed cross (true placement), page mm.  For quick mode, marks 2 and 3
    # are the check.
    mark_err = None
    if true is not None:
        mark_err = [round(math.dist(true.inverse().apply(*solved.apply(*m)), m), 3) for m in job.marks]

    # Preview.
    pv_warn = []
    c = preview.page_canvas(job.width_mm, job.height_mm, dpi, pdf, pv_warn, pdf_page_no)
    warnings += pv_warn
    s = c.w / job.width_mm

    def px(p):
        return (p[0] * s, p[1] * s)

    flagged = {w["path"] for w in job.seam_warnings}
    if job.seam_y_mm is not None:
        cl = cfg.get("seam_clearance_in", 0.3) * 25.4
        c.rect_fill(0, (job.seam_y_mm - cl) * s, c.w, (job.seam_y_mm + cl) * s, BAND, 0.25)
        c.line((0, job.seam_y_mm * s), (c.w, job.seam_y_mm * s), SEAM, 2, dash=12)
    for p in job.paths:
        c.polyline([px(q) for q in p.points], BLUE, 3.0 if p.index in flagged else 1.0)
    for down, pts in strokes:
        mm = [px(back.apply(*q)) for q in pts]
        if down:
            c.polyline(mm, RED, 1.6)
        else:
            c.polyline(mm, GREY, 1.0, dash=6)
    for m, pk in zip(job.marks, picked):
        c.cross(px(m), 0.15 * 25.4 * s, BLUE, 1.5)
        if pk is not None:
            c.circle(px(back.apply(*pk)), 0.04 * 25.4 * s, RED, 2.0)
    (out / "preview.png").write_bytes(c.png())

    report = {
        "svg_marks_mm": job.marks,
        "marks_source": job.marks_source,
        "picked_units": picked,
        "transform": solved.to_dict(),
        "true_transform": true.to_dict() if true else None,
        "metrics": {k2: v for k2, v in met.items() if k2 not in ("warnings", "refusals")},
        "warnings": warnings,
        "errors": errors,
        "seam_warnings": job.seam_warnings,
        "paths": len(job.paths),
        "hpgl_commands": len(lines),
        "cut_length_mm": round(cut_len, 1),
        "max_registration_error_mm": None if max_dev is None else round(max_dev, 3),
        "mode": mode,
        "calibration_used": (cal if cal is not None else (cfg.get("machine_calibration") or affine.CAL_DEFAULT))
        if mode == "quick" else None,
        "residuals_mm": None if met.get("residuals_mm") is None else [round(r, 3) for r in met["residuals_mm"]],
        "calibration_to_save": calibration,
        "mark_errors_mm": mark_err,
        "pen_test": pen_test,
        "blade_offset_mm": bo,
        "overcut_mm": oc,
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report
