"""The print-and-cut session: job, cutter, tracked position, marks, transform,
jog, poke, cut and stop.  The HTTP server is a thin layer over this.
"""

import json
import math
import threading
import time
from pathlib import Path

from . import affine, config as cfgmod, hpgl, library, svgjob, toolpath
from .usbcutter import CutterError, SimulatedCutter, UsbCutter

NEAR_STOP_MM = 2.0
CORNER_INSET_MM = 2.0
DRIFT_CROSS_MM = 1.0
MODES = ("quick", "full")


class SessionError(ValueError):
    pass


def find_pdf(svg_path):
    """JOB-cutlines.svg -> JOB.pdf, or JOB.svg -> JOB.pdf, if it exists."""
    p = Path(svg_path)
    stem = p.stem
    for cand in ([stem[: -len("-cutlines")]] if stem.endswith("-cutlines") else []) + [stem]:
        q = p.with_name(cand + ".pdf")
        if q.exists():
            return str(q)
    return None


class Session:
    def __init__(self, cfg, svg_path=None, pdf_path=None, marks_override=None, state_dir=None,
                 usb_factory=None, log=True):
        """svg_path: a cut SVG, a job folder, or None (start at the library)."""
        self.cfg = cfg
        self.svg_path = None
        self.pdf_path = pdf_path
        self.job_folder = None
        self.job_meta = {}
        self.marks_override = marks_override
        self.state_dir = Path(state_dir) if state_dir else cfgmod.state_dir()
        self.usb_factory = usb_factory or (lambda: UsbCutter(chunk=cfg.get("usb_chunk", 16),
                                                              chunk_delay_s=cfg.get("usb_chunk_delay_s", 0.01)))
        self.lock = threading.RLock()
        self.cutter = None
        self.position = (0, 0)       # tracked, units; survives reconnects
        self.marks_units = [None, None, None]
        self.mode = None             # "quick" (marks 1+4) or "full" (all marks)
        self.residual_limit = float(cfg.get("residual_limit_mm", 0.5))
        self.last_drift = None
        self.calibration_note = None
        self.orientation_confirmed = False
        self.poke_confirmed = False
        self.busy = None             # "cut" / "pen-test" while streaming
        self.progress = (0, 0)
        self.stop_flag = threading.Event()
        self.cut_thread = None
        self.messages = []           # recent events for the UI
        self.last_cut = None
        self.job = None
        self.job_error = None
        self._log_fh = None
        if log:
            d = self.state_dir / "sessions"
            d.mkdir(parents=True, exist_ok=True)
            self.log_path = d / time.strftime("%Y%m%d-%H%M%S.jsonl")
            self._log_fh = open(self.log_path, "a")
        else:
            self.log_path = None
        self.resume_position = self._load_position()
        if svg_path:
            self._set_paths(svg_path, pdf_path)
        self.reload()

    # ------------------------------------------------------------ helpers
    def _log(self, event, **kw):
        if self._log_fh:
            kw.update(t=time.time(), event=event)
            self._log_fh.write(json.dumps(kw) + "\n")
            self._log_fh.flush()

    def _say(self, text, level="info"):
        self.messages.append({"t": time.time(), "level": level, "text": text})
        del self.messages[:-20]

    @property
    def upm(self):
        return float(self.cfg["units_per_mm"])

    def bounds_units(self):
        k = self.upm
        return (math.floor(self.cfg["min_x_mm"] * k), math.floor(self.cfg["min_y_mm"] * k),
                math.ceil(self.cfg["max_x_mm"] * k), math.ceil(self.cfg["max_y_mm"] * k))

    def _pos_file(self):
        return self.state_dir / "position.json"

    def _load_position(self):
        try:
            with open(self._pos_file()) as fh:
                p = json.load(fh)
            pos = (int(p["x"]), int(p["y"]))
            return pos if pos != (0, 0) else None
        except (OSError, ValueError, KeyError):
            return None

    def _save_position(self):
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            with open(self._pos_file(), "w") as fh:
                json.dump({"x": self.position[0], "y": self.position[1], "t": time.time()}, fh)
        except OSError:
            pass

    # ------------------------------------------------------------ job
    def _set_paths(self, path, pdf_path=None):
        """A job folder or an SVG -> svg/pdf/folder (raises LibraryError)."""
        ref = library.resolve(path)
        self.svg_path = ref.svg
        self.pdf_path = pdf_path or ref.pdf
        self.job_folder = ref.folder
        self.job_meta = ref.meta

    def load(self, path, pdf_path=None):
        """Switch to another job (from the library).  Marks and mode reset."""
        with self.lock:
            self._require_idle()
            try:
                self._set_paths(path, pdf_path)
            except library.LibraryError as e:
                raise SessionError(str(e))
            self.marks_override = None
            self.marks_units = []
            self.mode = None
            self.last_drift = None
            self.calibration_note = None
            self.reload()
            if self.job_error:
                raise SessionError(self.job_error)

    def reload(self):
        with self.lock:
            if not self.svg_path:
                self.job, self.job_error = None, None
                return
            try:
                self.job = svgjob.load_svg(
                    self.svg_path, marks_override=self.marks_override,
                    seam_y_in=self.cfg.get("seam_y_in", 5.5),
                    seam_clearance_in=self.cfg.get("seam_clearance_in", 0.3),
                    labels=(self.job_meta or {}).get("labels"))
                self.job_error = None
            except (svgjob.JobError, OSError) as e:
                self.job = None
                self.job_error = str(e)
            n = len(self.job.marks) if self.job else 3
            if len(self.marks_units) != n:
                self.marks_units = [None] * n
            if self.job and n == 3:
                self.mode = "full"          # old 3-mark sheets: full only
            elif self.mode == "quick" and n != 4:
                self.mode = None
            self._log("job", svg=str(self.svg_path), pdf=self.pdf_path, folder=self.job_folder,
                      error=self.job_error, marks=self.job.marks if self.job else None)

    # ------------------------------------------------------------ connect
    def connect(self, backend):
        with self.lock:
            self._require_idle()
            if self.cutter is not None:
                self.cutter.close()
                self.cutter = None
            if backend == "sim":
                fake = cfgmod.parse_fake(self.cfg.get("sim_fake", ""))
                pr, pd = cfgmod.page_vectors(self.cfg)
                true = affine.from_params(fake["rot"], fake["dx"], fake["dy"], fake["sx"], fake["sy"],
                                          self.upm, pr, pd, fake["mx"], fake["mskew"])
                c = SimulatedCutter(true_affine=true)
            elif backend in ("usb", "vevor"):
                c = self.usb_factory()
            else:
                raise SessionError(f"unknown backend {backend!r}")
            c.open()            # may raise CutterPermissionError with the udev hint
            c.position = self.position
            c.listeners.append(lambda text: self._log("send", text=text))
            self.cutter = c
            self._log("connect", backend=c.name, position=self.position)
            self._say(f"Connected ({'simulated' if c.name == 'sim' else 'USB cutter'}).")

    def disconnect(self):
        with self.lock:
            self._require_idle()
            if self.cutter:
                self.cutter.close()
                self.cutter = None

    def resume(self):
        """Take the position the last session left the head at."""
        with self.lock:
            self._require_idle()
            if self.resume_position is None:
                raise SessionError("no saved position")
            self.position = self.resume_position
            if self.cutter:
                self.cutter.position = self.position
            self.resume_position = None
            self._log("resume", position=self.position)

    def forget_resume(self):
        self.resume_position = None

    def _require_cutter(self):
        if self.cutter is None or not self.cutter.connected:
            raise SessionError("not connected: press Connect first")

    def _require_idle(self):
        if self.busy:
            raise SessionError(f"busy ({self.busy}): press Stop or wait")

    def _send(self, text):
        self.cutter.send(text)
        self.position = self.cutter.position
        self._save_position()

    def goto(self, x, y):
        with self.lock:
            self._require_cutter()
            self._require_idle()
            x, y = int(round(x)), int(round(y))
            b = self.bounds_units()
            if not (b[0] <= x <= b[2] and b[1] <= y <= b[3]):
                raise SessionError(f"({x}, {y}) units is outside the allowed area "
                                   f"X {b[0]}..{b[2]}, Y {b[1]}..{b[3]}")
            self._send(f"PU{x},{y};")

    # ------------------------------------------------------------ jog
    def jog(self, right_mm=0.0, up_mm=0.0):
        jr, ju = self.cfg["jog_right"], self.cfg["jog_up"]
        dx = (right_mm * jr[0] + up_mm * ju[0]) * self.upm
        dy = (right_mm * jr[1] + up_mm * ju[1]) * self.upm
        self.goto(self.position[0] + dx, self.position[1] + dy)

    def flip(self, axis):
        with self.lock:
            key = {"right": "jog_right", "up": "jog_up"}[axis]
            self.cfg[key] = [-v for v in self.cfg[key]]
            self._arrows_changed()

    def swap_axes(self):
        with self.lock:
            jr, ju = self.cfg["jog_right"], self.cfg["jog_up"]
            # What the down arrow did becomes the right arrow, and what the
            # right arrow did becomes the down arrow.  The signs may still
            # need a flip afterwards.
            self.cfg["jog_right"], self.cfg["jog_up"] = [-v for v in ju], [-v for v in jr]
            self._arrows_changed()

    def _arrows_changed(self):
        self.orientation_confirmed = False
        cfgmod.save(self.cfg)
        self._log("arrows", jog_right=self.cfg["jog_right"], jog_up=self.cfg["jog_up"])

    def confirm_directions(self):
        self.orientation_confirmed = True
        self._log("arrows-confirmed", jog_right=self.cfg["jog_right"], jog_up=self.cfg["jog_up"])

    # ------------------------------------------------------------ marks
    @property
    def n_marks(self):
        return len(self.job.marks) if self.job else 0

    def quick_available(self):
        return self.n_marks == 4

    def set_mode(self, mode):
        """'quick' (marks 1 and 4, similarity + saved calibration) or 'full'
        (all marks, least squares, residual check, saves the calibration)."""
        with self.lock:
            self._require_idle()
            if mode not in MODES:
                raise SessionError(f"mode must be one of {', '.join(MODES)}")
            if not self.job:
                raise SessionError(self.job_error or "no job loaded")
            if mode == "quick" and not self.quick_available():
                raise SessionError("quick mode needs a 4-mark sheet; this one has 3 marks, so use full")
            self.mode = mode
            self.calibration_note = None
            self._log("mode", mode=mode, calibration=self.calibration())

    def required_marks(self):
        if not self.job or not self.mode:
            return []
        if self.mode == "quick":
            return [1, 4]
        return list(range(1, self.n_marks + 1))

    def calibration(self):
        return dict(self.cfg.get("machine_calibration") or affine.CAL_DEFAULT)

    def _mark_ok(self, n):
        if not self.job:
            raise SessionError(self.job_error or "no job loaded")
        if not isinstance(n, int) or not 1 <= n <= self.n_marks:
            raise SessionError(f"mark must be 1-{self.n_marks}")

    def set_mark(self, n):
        with self.lock:
            self._require_cutter()
            self._require_idle()
            self._mark_ok(n)
            if not self.mode:
                raise SessionError("choose Quick or Full first")
            if n not in self.required_marks():
                raise SessionError(f"quick mode uses marks 1 and 4; mark {n} is only a check "
                                   "(Go to mark {n}). Switch to Full to set it.".replace("{n}", str(n)))
            self.marks_units[n - 1] = self.position
            self.calibration_note = None
            self._log("mark", n=n, units=self.position, mode=self.mode,
                      page_mm=self.job.marks[n - 1] if self.job else None)
            t = self.transform()
            if t is not None:
                met = self.metrics()
                self._log("transform", mode=self.mode, affine=t.to_dict(),
                          residuals_mm=met.get("residuals_mm"), refusals=met["refusals"])
                if self.mode == "full":
                    self._save_calibration(t, met)

    def _save_calibration(self, t, met):
        """After a good full registration on a 4-mark sheet, keep the machine
        calibration (X/Y ratio, skew) for quick mode."""
        if self.n_marks != 4:
            self.calibration_note = ("Old 3-mark sheet: the calibration is not saved "
                                     "(it needs 4 marks to check the picks).")
            return
        if met["refusals"]:
            self.calibration_note = "Calibration not saved: fix the refusals first."
            return
        pr, pd = cfgmod.page_vectors(self.cfg)
        try:
            cal = affine.calibration_from_fit(t, pr, pd)
        except affine.RegistrationError as e:
            self.calibration_note = str(e)
            self._log("calibration-refused", reason=str(e))
            return
        cal.update(saved=time.strftime("%Y-%m-%dT%H:%M:%S"),
                   max_residual_mm=round(max(met["residuals_mm"]), 3),
                   job=str(self.job_folder or self.svg_path))
        self.cfg["machine_calibration"] = cal
        cfgmod.save(self.cfg)
        self.calibration_note = (f"Saved the machine calibration for quick mode: X/Y ratio "
                                 f"{cal['ratio']:.4f}, skew {math.degrees(math.atan(cal['skew'])):.3f} deg.")
        self._log("calibration-saved", **cal)
        self._say(self.calibration_note)

    def clear_mark(self, n):
        with self.lock:
            self._mark_ok(n)
            self.marks_units[n - 1] = None
            self.calibration_note = None
            self._log("clear-mark", n=n)

    def goto_mark(self, n):
        self._mark_ok(n)
        m = self.marks_units[n - 1]
        if m is None:
            raise SessionError(f"mark {n} is not set")
        self.goto(*m)

    def predicted(self, n):
        """Where the current registration puts mark n (cutter units)."""
        t = self.transform()
        if t is None or not self.job or not 1 <= n <= self.n_marks:
            return None
        x, y = t.apply(*self.job.marks[n - 1])
        return (int(round(x)), int(round(y)))

    def goto_predicted(self, n):
        self._mark_ok(n)
        p = self.predicted(n)
        if p is None:
            raise SessionError("register first: the prediction needs the marks set")
        self._log("goto-predicted", n=n, units=p)
        self.goto(*p)

    def near_target(self, n):
        """Where 'Go near mark n' would move: NEAR_STOP_MM short of the
        nominal page position, along the confirmed page directions."""
        if not self.job or not 2 <= n <= self.n_marks or self.marks_units[0] is None:
            return None
        if self.marks_units[n - 1] is not None or not self.orientation_confirmed:
            return None
        page = self.job.marks
        p1 = page[0]
        target_page = page[n - 1]
        # Back off toward mark 1 by NEAR_STOP_MM.
        dist = math.dist(p1, target_page)
        f = max(0.0, (dist - NEAR_STOP_MM) / dist)
        stop_page = (p1[0] + (target_page[0] - p1[0]) * f, p1[1] + (target_page[1] - p1[1]) * f)
        m1 = self.marks_units[0]
        pr, pd = cfgmod.page_vectors(self.cfg)
        others = [i for i in range(1, self.n_marks) if self.marks_units[i] is not None]
        if others:
            # Two marks set: a similarity through mark 1 and the farthest other
            # set mark also corrects rotation (and the saved calibration).
            i = max(others, key=lambda i: math.dist(p1, page[i]))
            sim = affine.quick_fit(p1, page[i], m1, self.marks_units[i], pr, pd, self.calibration())
            x, y = sim.apply(*stop_page)
            return (int(round(x)), int(round(y)))
        dxp, dyp = stop_page[0] - p1[0], stop_page[1] - p1[1]
        k = self.upm
        return (int(round(m1[0] + (dxp * pr[0] + dyp * pd[0]) * k)),
                int(round(m1[1] + (dxp * pr[1] + dyp * pd[1]) * k)))

    def go_near(self, n):
        t = self.near_target(n)
        if t is None:
            raise SessionError("Go near needs mark 1 set and the arrow directions confirmed")
        self.goto(*t)

    def transform(self):
        """Page mm -> cutter units, from the marks the mode needs."""
        if not self.job or not self.mode:
            return None
        req = self.required_marks()
        if any(self.marks_units[n - 1] is None for n in req):
            return None
        page = [self.job.marks[n - 1] for n in req]
        units = [self.marks_units[n - 1] for n in req]
        try:
            if self.mode == "quick":
                pr, pd = cfgmod.page_vectors(self.cfg)
                return affine.quick_fit(page[0], page[1], units[0], units[1], pr, pd, self.calibration())
            return affine.fit_lsq(page, units)
        except (affine.CollinearMarksError, ValueError):
            return None

    def residuals(self):
        """Full mode: each mark's distance from the fit, page mm."""
        t = self.transform()
        if t is None or self.mode != "full":
            return None
        return affine.residuals_mm(t, self.job.marks, self.marks_units)

    def metrics(self):
        t = self.transform()
        if t is None:
            req = self.required_marks()
            if self.job and req and all(self.marks_units[n - 1] for n in req):
                return {"refusals": ["the marks are collinear or repeated"], "warnings": [],
                        "residuals_mm": None, "mode": self.mode}
            return None
        pr, pd = cfgmod.page_vectors(self.cfg)
        out = affine.metrics(t, self.upm, pr, pd, self.orientation_confirmed)
        out["mode"] = self.mode
        out["residuals_mm"] = None
        if self.mode == "full":
            res = self.residuals()
            out["residuals_mm"] = res
            msg = affine.residual_refusal(res, self.residual_limit)
            if msg:
                out["refusals"].append(msg)
            if self.n_marks == 3:
                out["warnings"].append("old 3-mark sheet: three marks fit exactly, so picks can't be checked")
        else:
            cal = self.cfg.get("machine_calibration")
            if not cal:
                out["warnings"].append("no saved machine calibration yet (ratio 1, skew 0): "
                                       "run Full once on a 4-mark sheet")
        return out

    def head_on_page(self):
        t = self.transform()
        if t is None:
            return None
        return t.inverse().apply(*self.position)

    def goto_page(self, x_mm, y_mm):
        t = self.transform()
        if t is None:
            raise SessionError("register first: choose Quick or Full and set the marks")
        self.goto(*t.apply(x_mm, y_mm))

    def check_corner(self):
        j = self.job
        self.goto_page(j.width_mm - CORNER_INSET_MM, j.height_mm - CORNER_INSET_MM)

    def go_origin(self):
        self.goto(0, 0)

    # ------------------------------------------------------------ poke
    def poke(self, confirm=False):
        with self.lock:
            self._require_cutter()
            self._require_idle()
            if not self.poke_confirmed and not confirm:
                raise SessionError("confirm the first poke: the blade goes down at the current position")
            self.poke_confirmed = True
            x, y = self.position
            self._send(f"PD{x},{y};PU{x},{y};")
            self._log("poke", units=self.position)

    # ------------------------------------------------------------ cut
    def plan(self, pen_test=False):
        """Build the HPGL lines for a cut (or pen test).  Raises SessionError."""
        if not self.job:
            raise SessionError(self.job_error or "no job")
        t = self.transform()
        if t is None:
            raise SessionError("register first: choose Quick or Full and set the marks")
        met = self.metrics()
        if met["refusals"]:
            raise SessionError("refusing to cut: " + "; ".join(met["refusals"]))
        start = t.inverse().apply(*self.position)
        bo = 0.0 if pen_test else float(self.cfg["blade_offset_mm"])
        oc = 0.0 if pen_test else float(self.cfg["overcut_mm"])
        ordered, polys = toolpath.build(self.job.paths, start, bo, oc)
        units = [[hpgl.to_units(t, p) for p in poly] for poly in polys]
        try:
            hpgl.check_bounds(units, self.bounds_units(), [f"path {p.index + 1}" for p in ordered])
        except hpgl.BoundsError as e:
            raise SessionError(str(e))
        park = (0, 0) if self.cfg.get("park_after_cut", "origin") == "origin" else None
        return hpgl.emit_lines(units, park=park)

    def cut(self, confirm=False, pen_test=False, wait=False):
        with self.lock:
            self._require_cutter()
            self._require_idle()
            if not confirm:
                raise SessionError("cut needs confirm")
            lines = self.plan(pen_test)
            kind = "pen-test" if pen_test else "cut"
            self._log("cut-start", kind=kind, lines=len(lines),
                      seam_warnings=[w["message"] for w in self.job.seam_warnings],
                      affine=self.transform().to_dict())
            self.stop_flag.clear()
            self.progress = (0, len(lines))
            self.busy = kind
            self.cut_thread = threading.Thread(target=self._stream, args=(lines, kind), daemon=True)
            self.cut_thread.start()
        if wait:
            self.cut_thread.join()

    # ------------------------------------------------------------ drift test
    def drift_marks(self):
        """(mark 1, far mark): mark 4 on 4-mark sheets, else the set mark
        farthest from mark 1 on the page."""
        if not self.job or self.marks_units[0] is None:
            return None
        if self.n_marks == 4 and self.marks_units[3] is not None:
            return 1, 4
        page = self.job.marks
        cands = [i for i in range(1, self.n_marks) if self.marks_units[i] is not None]
        if not cands:
            return None
        return 1, 1 + max(cands, key=lambda i: math.dist(page[0], page[i]))

    def drift_lines(self, passes, pen_cross=False):
        dm = self.drift_marks()
        if dm is None:
            raise SessionError("drift test: register first (marks 1 and 4 set)")
        a = self.marks_units[dm[0] - 1]
        b = self.marks_units[dm[1] - 1]
        lines = [f"PU{a[0]},{a[1]};"]
        for _ in range(passes):
            lines += [f"PU{b[0]},{b[1]};", f"PU{a[0]},{a[1]};"]
        if pen_cross:
            h = int(round(DRIFT_CROSS_MM / 2 * self.upm))

            def cross(p):
                x, y = p
                return [f"PU{x - h},{y};", f"PD{x + h},{y};", f"PU{x},{y - h};", f"PD{x},{y + h};", f"PU{x},{y};"]
            lines += cross(a) + [f"PU{b[0]},{b[1]};"] + cross(b) + [f"PU{a[0]},{a[1]};"]
        return lines

    def drift_test(self, passes=None, pen_cross=False, confirm=False, wait=False):
        """Pen-up from mark 1 to the far mark and back `passes` times, stop
        over mark 1.  pen_cross draws a 1 mm cross at both marks at the end."""
        with self.lock:
            self._require_cutter()
            self._require_idle()
            passes = int(passes if passes is not None else self.cfg.get("drift_passes", 5))
            if not 1 <= passes <= 50:
                raise SessionError("drift test: passes must be 1-50")
            if pen_cross and not confirm:
                raise SessionError("the crosses go down with the tool: confirm a pen is loaded")
            lines = self.drift_lines(passes, pen_cross)
            dm = self.drift_marks()
            self.last_drift = {"passes": passes, "pen_cross": pen_cross, "marks": list(dm),
                               "result": None, "t": time.time()}
            self._log("drift-start", passes=passes, pen_cross=pen_cross, marks=list(dm),
                      units=[self.marks_units[dm[0] - 1], self.marks_units[dm[1] - 1]], mode=self.mode)
            self.stop_flag.clear()
            self.progress = (0, len(lines))
            self.busy = "drift"
            self.cut_thread = threading.Thread(target=self._stream, args=(lines, "drift"), daemon=True)
            self.cut_thread.start()
        if wait:
            self.cut_thread.join()

    def drift_result(self, result, note=""):
        """The user's answer after looking: 'still' (on the cross) or 'moved'."""
        if result not in ("still", "moved"):
            raise SessionError("drift result must be 'still' or 'moved'")
        if self.last_drift is None:
            raise SessionError("run the drift test first")
        self.last_drift["result"] = result
        self.last_drift["note"] = str(note)[:500]
        self._log("drift-result", result=result, note=self.last_drift["note"],
                  passes=self.last_drift["passes"], pen_cross=self.last_drift["pen_cross"],
                  position=self.position)
        self._say("Drift test: still on the cross." if result == "still" else
                  "Drift test: the paper moved. Reload the sheet (rollers on the grit, paper flat) and register again.",
                  "info" if result == "still" else "warn")

    def _stream(self, lines, kind):
        status = "done"
        try:
            for i, line in enumerate(lines):
                if self.stop_flag.is_set():
                    status = "stopped"
                    break
                self._send(line)
                self.progress = (i + 1, len(lines))
            if status == "stopped":
                self._send("PU;")
                if kind != "drift" and self.cfg.get("park_after_cut", "origin") == "origin":
                    self._send("PU0,0;")
        except CutterError as e:
            status = f"error: {e}"
        finally:
            self.busy = None
            self.last_cut = {"kind": kind, "status": status, "sent": self.progress[0], "total": len(lines)}
            self._log("cut-end", **self.last_cut)
            self._say(f"{kind}: {status}", "info" if status == "done" else "warn")

    def stop(self):
        self.stop_flag.set()
        self._log("stop")

    def wait(self, timeout=None):
        if self.cut_thread:
            self.cut_thread.join(timeout)

    # ------------------------------------------------------------ state
    def state(self):
        j = self.job
        t = self.transform()
        c = self.cutter
        head_true = None
        if c is not None and c.name == "sim" and c.true_affine is not None:
            head_true = c.true_affine.inverse().apply(*self.position)
        pr, pd = cfgmod.page_vectors(self.cfg)
        k = self.upm
        req = self.required_marks()
        nxt = next((n for n in req if self.marks_units[n - 1] is None), None)
        n_marks = self.n_marks
        return {
            "job": None if not j else {
                "svg": str(self.svg_path),
                "pdf": self.pdf_path,
                "folder": self.job_folder,
                "name": self.job_meta.get("name") or (Path(self.job_folder).name if self.job_folder
                                                      else Path(self.svg_path).name),
                "stickers": self.job_meta.get("stickers"),
                "width_mm": j.width_mm,
                "height_mm": j.height_mm,
                "marks": j.marks,
                "marks_source": j.marks_source,
                "paths": len(j.paths),
                "folds": len(j.folds),
                "seam_y_mm": j.seam_y_mm,
                "seam_clearance_mm": self.cfg.get("seam_clearance_in", 0.3) * 25.4,
                "seam_warnings": j.seam_warnings,
            },
            "job_error": self.job_error,
            "cutter": None if c is None else {"backend": c.name, "connected": c.connected},
            "position": {"x": self.position[0], "y": self.position[1],
                         "x_mm": self.position[0] / k, "y_mm": self.position[1] / k},
            "resume_position": self.resume_position,
            "head_on_page": self.head_on_page(),
            "head_true_on_page": head_true,
            "marks_units": self.marks_units,
            "mode": self.mode,
            "quick_available": self.quick_available(),
            "required_marks": req,
            "next_mark": nxt,
            "near_targets": {str(n): self.near_target(n) for n in range(2, n_marks + 1)},
            "predicted": {str(n): self.predicted(n) for n in range(1, n_marks + 1)} if t else {},
            "transform": t.to_dict() if t else None,
            "metrics": self.metrics(),
            "calibration": self.cfg.get("machine_calibration"),
            "calibration_note": self.calibration_note,
            "drift_marks": self.drift_marks() if t else None,
            "last_drift": self.last_drift,
            "orientation_confirmed": self.orientation_confirmed,
            "poke_confirmed": self.poke_confirmed,
            "busy": self.busy,
            "progress": self.progress,
            "last_cut": self.last_cut,
            "messages": self.messages[-5:],
            "page_right": pr,
            "page_down": pd,
            "config": {k2: v for k2, v in self.cfg.items() if not k2.startswith("_")},
            "log": str(self.log_path) if self.log_path else None,
        }

    def job_geometry(self):
        if not self.job:
            return None
        return {"width_mm": self.job.width_mm, "height_mm": self.job.height_mm,
                "paths": [{"points": [[round(x, 3), round(y, 3)] for x, y in p.points], "closed": p.closed}
                          for p in self.job.paths],
                "marks": self.job.marks}

    def close(self):
        if self.cutter:
            self.stop()
            self.wait(5)
            self.cutter.close()
        if self._log_fh:
            self._log_fh.close()
            self._log_fh = None
