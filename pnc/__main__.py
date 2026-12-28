"""vevor-pnc command line.

    vevor-pnc serve [JOB] [--pdf PRINT.pdf] [--marks ...] [--sim] [--port N] [--no-open]
                    [--jobs DIR] [--print-dry-run] [--vinyl] [--allow-host NAME]
        JOB: a job folder (job.json, cut.svg, print.pdf) or a cut SVG.
        No JOB: the page opens on the job library (~/Stickers/jobs).
        --vinyl: JOB is any SVG, cut at true size with no marks.
    vevor-pnc simulate JOB [--pdf ...] (--fake SPEC | --picked ... | --log FILE) [--mode quick|full]
                       [--cal RATIO,SKEW] --out DIR
    vevor-pnc check-svg JOB
    vevor-pnc jobs [--jobs DIR]
"""

import argparse
import os
import sys

from . import config as cfgmod, library, papers, svgjob


def _ref(args):
    return library.resolve(args.svg)


def _job(args, cfg):
    marks = svgjob.parse_marks_arg(args.marks) if args.marks else None
    ref = _ref(args)
    paper = papers.paper_of(ref.meta)
    return svgjob.load_svg(ref.svg, marks_override=marks, seam_y_in=cfg.get("seam_y_in", 5.5),
                           seam_clearance_in=cfg.get("seam_clearance_in", 0.3),
                           labels=papers.labels_arg(paper) if paper else None)


def _pdf(args):
    if getattr(args, "pdf", None):
        return args.pdf
    return None if getattr(args, "no_pdf", False) else _ref(args).pdf


def cmd_check(args, cfg):
    if args.vinyl:
        try:
            job = svgjob.load_svg(args.svg, labels="none", require_marks=False)
        except svgjob.JobError as e:
            print(f"error: {e}")
            return 1
        xs = [p[0] for path in job.paths for p in path.points]
        ys = [p[1] for path in job.paths for p in path.points]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        print(f"svg size: {job.width_mm:.2f} x {job.height_mm:.2f} mm")
        print(f"design (cut paths): {w:.2f} x {h:.2f} mm = {w / 25.4:.3f} x {h / 25.4:.3f} in, "
              f"{len(job.paths)} paths")
        return 0
    try:
        job = _job(args, cfg)
    except svgjob.JobError as e:
        print(f"error: {e}")
        return 1
    print(f"page: {job.width_mm:.2f} x {job.height_mm:.2f} mm "
          f"({job.width_mm / 25.4:.3f} x {job.height_mm / 25.4:.3f} in)")
    print(f"marks ({job.marks_source}):")
    for n, (x, y) in enumerate(job.marks, 1):
        print(f"  {n} {svgjob.CORNER_NAMES[n]}: ({x:.2f}, {y:.2f}) mm = ({x / 25.4:.3f}, {y / 25.4:.3f}) in")
    if len(job.marks) == 3:
        print("  3-mark sheet: full registration only (quick needs marks 1 and 4)")
    xs = [p[0] for path in job.paths for p in path.points]
    ys = [p[1] for path in job.paths for p in path.points]
    print(f"cut paths: {len(job.paths)} ({sum(p.closed for p in job.paths)} closed); "
          f"bbox ({min(xs):.1f}, {min(ys):.1f})-({max(xs):.1f}, {max(ys):.1f}) mm")
    if job.folds:
        print(f"{len(job.folds)} fold lines (not cut)")
    if job.seam_y_mm is not None:
        if job.seam_warnings:
            for w in job.seam_warnings:
                print(f"seam warning: {w['message']}")
        else:
            print(f"seam: no path within {cfg.get('seam_clearance_in', 0.3)} in of y = {job.seam_y_mm / 25.4:.2f} in")
    return 0


def _parse_cal(s):
    if not s:
        return None
    r, _, k = s.partition(",")
    return {"ratio": float(r), "skew": float(k or 0)}


def cmd_simulate(args, cfg):
    from . import simulate
    job = _job(args, cfg)
    if sum(bool(x) for x in (args.fake, args.picked, args.log)) != 1:
        print("simulate needs exactly one of --fake, --picked, --log", file=sys.stderr)
        return 2
    picked = None
    if args.picked:
        picked = [tuple(int(round(float(v))) for v in p.split(",")) if p.strip() else None
                  for p in args.picked.split(";")]
    elif args.log:
        picked = simulate.picked_from_log(args.log)
    try:
        rep = simulate.run(job, cfg, args.out, pdf=_pdf(args), fake=args.fake, picked=picked,
                           pen_test=args.pen_test, dpi=args.dpi, mode=args.mode, cal=_parse_cal(args.cal))
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for w in rep["warnings"]:
        print(f"warning: {w}")
    for e in rep["errors"]:
        print(f"error: {e}")
    m = rep["metrics"]
    print(f"mode {rep['mode']}: scale x {m['scale_x']:.4f}, y {m['scale_y']:.4f}, skew {m['skew_deg']:.3f} deg, "
          f"rotation {m['rotation_deg']:.2f} deg, mirrored {m['mirrored']}")
    if rep["residuals_mm"] is not None:
        print("residuals (mm): " + ", ".join(f"mark {n} {r:.3f}" for n, r in enumerate(rep["residuals_mm"], 1)))
    if rep["calibration_used"]:
        c = rep["calibration_used"]
        print(f"calibration used: ratio {c['ratio']:.4f}, skew {c['skew']:.4f}")
    if rep["calibration_to_save"]:
        c = rep["calibration_to_save"]
        print(f"calibration a full run would save: ratio {c['ratio']:.5f}, skew {c['skew']:.5f}")
    if rep["mark_errors_mm"] is not None:
        print("error at each printed cross (mm): "
              + ", ".join(f"mark {n} {r:.3f}" for n, r in enumerate(rep["mark_errors_mm"], 1)))
    print(f"{rep['paths']} paths, {rep['hpgl_commands']} HPGL commands, cut length {rep['cut_length_mm']} mm")
    if rep["max_registration_error_mm"] is not None:
        print(f"largest registration error: {rep['max_registration_error_mm']} mm")
    print(f"wrote {args.out}/job.hpgl, preview.png, report.json")
    return 1 if rep["errors"] else 0


def cmd_jobs(args, cfg):
    jobs = library.list_jobs()
    print(f"jobs in {library.jobs_dir()}:")
    for j in jobs:
        print(f"  {j['id']}: {j['name']} ({j['created']}, {j['stickers'] if j['stickers'] is not None else '?'} stickers)"
              + (f"  ERROR {j['error']}" if j["error"] else ""))
    if not jobs:
        print("  (none)")
    return 0


def cmd_serve(args, cfg):
    from . import server
    from .session import Session
    if args.port:
        cfg["port"] = args.port
    marks = svgjob.parse_marks_arg(args.marks) if args.marks else None
    if args.vinyl and not args.svg:
        print("--vinyl needs an SVG (or open one from the page's Vinyl card)", file=sys.stderr)
        return 2
    sess = Session(cfg, args.svg, None if args.vinyl else (_pdf(args) if args.svg else None), marks,
                   vinyl=args.vinyl)
    if sess.job_error:
        print(f"warning: {sess.job_error}", file=sys.stderr)
    if args.sim:
        sess.connect("sim")
    return server.serve(sess, cfg["port"], open_browser=not args.no_open, print_dry_run=args.print_dry_run,
                        allowed_hosts=args.allow_host or ())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vevor-pnc", description="Print-and-cut for the VEVOR SK720T")
    ap.add_argument("--config", help="config file (default ~/.config/vevor-pnc/config.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def job_args(p, optional=False):
        p.add_argument("svg", metavar="JOB", nargs="?" if optional else None,
                       help="job folder (job.json + cut.svg + print.pdf) or cut SVG")
        p.add_argument("--pdf", help="print PDF for previews (default: the job's print.pdf, or JOB.pdf "
                                     "next to JOB-cutlines.svg)")
        p.add_argument("--no-pdf", action="store_true", help="don't look for a PDF")
        p.add_argument("--marks", help="override marks: 'x1,y1;x2,y2;x3,y3[;x4,y4]' in page mm, corner order")

    p = sub.add_parser("serve", help="serve the library, registration and cut page on 127.0.0.1")
    job_args(p, optional=True)
    p.add_argument("--sim", action="store_true", help="start connected to the simulated cutter")
    p.add_argument("--port", type=int)
    p.add_argument("--no-open", action="store_true", help="don't open a browser")
    p.add_argument("--jobs", help="job library folder (default ~/Stickers/jobs or $VEVOR_JOBS_DIR)")
    p.add_argument("--print-dry-run", action="store_true",
                   help="Print shows the lp command instead of running it")
    p.add_argument("--vinyl", action="store_true",
                   help="JOB is any SVG: cut it at true size from the origin (no print, no marks)")
    p.add_argument("--allow-host", action="append", metavar="NAME",
                   help="also answer requests that name this host (repeatable), e.g. the tailnet name "
                        "that `tailscale serve` proxies from; the server still listens on 127.0.0.1 only")

    p = sub.add_parser("simulate", help="cut with no cutter: write job.hpgl, preview.png, report.json")
    job_args(p)
    p.add_argument("--fake", help="'rot=1.5,dx=20,dy=15,sx=1.01,sy=0.99,mx=1.004,mskew=0.002[,noise=0.2]'")
    p.add_argument("--picked", help="'X1,Y1;X2,Y2;X3,Y3[;X4,Y4]' cutter units (quick: 'X1,Y1;X4,Y4')")
    p.add_argument("--log", help="session log (.jsonl) to take the marks from")
    p.add_argument("--mode", choices=("full", "quick"), default="full",
                   help="full: all marks, least squares; quick: marks 1 and 4 + saved calibration")
    p.add_argument("--cal", help="quick mode: machine calibration 'RATIO,SKEW' (default: the saved one)")
    p.add_argument("--pen-test", action="store_true", help="no blade offset or overcut (pen)")
    p.add_argument("--dpi", type=int, default=150, help="preview resolution (default 150)")
    p.add_argument("--out", required=True)

    p = sub.add_parser("check-svg", help="print what the tool finds in the SVG")
    p.add_argument("svg", metavar="JOB")
    p.add_argument("--marks")
    p.add_argument("--vinyl", action="store_true", help="any SVG, no marks: print its true size")

    p = sub.add_parser("jobs", help="list the job library")
    p.add_argument("--jobs", help="job library folder")

    args = ap.parse_args(argv)
    if getattr(args, "jobs", None):
        os.environ["VEVOR_JOBS_DIR"] = args.jobs
    cfg = cfgmod.load(args.config)
    try:
        return {"serve": cmd_serve, "simulate": cmd_simulate, "check-svg": cmd_check,
                "jobs": cmd_jobs}[args.cmd](args, cfg)
    except (svgjob.JobError, library.LibraryError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
