"""vevor-pnc v2: 4 marks, quick/full registration, machine calibration,
drift test, job library and printing.  No cutter, no lp: the SimulatedCutter
and injected command runners only."""

import json
import math
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import pnc_fixtures as fx
from pnc import affine, config, library, server, simulate, svgjob
from pnc.session import Session, SessionError

ROOT = Path(__file__).resolve().parents[1]
PR, PD = (0, 1), (1, 0)          # the hardware defaults: axes swapped (a mirror)
LPOPTIONS = """PageSize/Media Size: 4x6 A4 *Letter Legal
MediaType/Media Type: *Stationery PhotographicHighGloss Photographic PhotographicSemiGloss PhotographicGlossy PhotographicMatte StationeryLetterhead Envelope StationeryCoated
ColorModel/Print Color Mode: *RGB Gray
cupsPrintQuality/Print Quality: Normal *High
print-scaling/Print Scaling: *auto auto-fit fill fit none
"""


def true_affine(rot=1.5, dx=20, dy=15, mx=1.0, mskew=0.0):
    return affine.from_params(rot, dx, dy, 1.0, 1.0, 40.0, PR, PD, mx, mskew)


def picks(true, marks, noise=None):
    out = []
    for i, m in enumerate(marks):
        x, y = true.apply(*m)
        if noise and i in noise:
            x += noise[i][0] * 40
            y += noise[i][1] * 40
        out.append((x, y))
    return out


# ---------------------------------------------------------------- math

class ResidualTest(unittest.TestCase):
    def test_exact_four_marks_fit_with_zero_residuals(self):
        t = true_affine(mx=1.004, mskew=0.003)
        p = picks(t, fx.CENTRES4_MM)
        fit = affine.fit_lsq(fx.CENTRES4_MM, p)
        for k in ("a", "b", "c", "d", "tx", "ty"):
            self.assertAlmostEqual(getattr(fit, k), getattr(t, k), places=6)
        self.assertLess(max(affine.residuals_mm(fit, fx.CENTRES4_MM, p)), 1e-9)

    def test_one_bad_pick_shows_quarter_on_all_four(self):
        t = true_affine()
        p = picks(t, fx.CENTRES4_MM, noise={2: (2.0, 0.0)})     # mark 3 picked 2 mm off (machine X)
        fit = affine.fit_lsq(fx.CENTRES4_MM, p)
        res = affine.residuals_mm(fit, fx.CENTRES4_MM, p)
        for r in res:
            self.assertAlmostEqual(r, 0.5, delta=0.01)          # 2 mm / 4, on every mark
        msg = affine.residual_refusal([0.51, 0.51, 0.51, 0.51], 0.5)
        self.assertIn("bad pick", msg)
        self.assertIn("slipped", msg)
        self.assertIn("2.0 mm", msg)
        self.assertIsNone(affine.residual_refusal([0.49] * 4, 0.5))

    def test_three_marks_is_the_exact_solve(self):
        t = true_affine()
        p = picks(t, fx.CENTRES_MM, noise={1: (1.0, 1.0)})
        self.assertEqual(affine.fit_lsq(fx.CENTRES_MM, p), affine.solve(fx.CENTRES_MM, p))

    def test_collinear(self):
        with self.assertRaises(affine.CollinearMarksError):
            affine.fit_lsq([(0, 0), (1, 1), (2, 2), (3, 3)], [(0, 0), (1, 1), (2, 2), (3, 3)])


class CalibrationTest(unittest.TestCase):
    def test_calibration_recovers_machine_distortion(self):
        t = true_affine(rot=2.0, mx=1.006, mskew=0.004)
        cal = affine.calibration_from_fit(affine.fit_lsq(fx.CENTRES4_MM, picks(t, fx.CENTRES4_MM)), PR, PD)
        self.assertAlmostEqual(cal["ratio"], 1.006, places=6)
        self.assertAlmostEqual(cal["skew"], 0.004, places=6)

    def test_mirrored_fit_not_saved(self):
        t = affine.from_params(0, 0, 0, 1, 1, 40, (1, 0), (0, 1))     # no mirror, but arrows say mirror
        with self.assertRaises(affine.RegistrationError):
            affine.calibration_from_fit(t, PR, PD)

    def _quick_error(self, cal):
        """Machine with ratio 1.006 and skew 0.004; a sheet placed at 1 deg:
        largest error at the printed crosses and over the page, mm."""
        t = true_affine(rot=-1.0, dx=12, dy=30, mx=1.006, mskew=0.004)
        p = picks(t, fx.CENTRES4_MM)
        q = affine.quick_fit(fx.CENTRES4_MM[0], fx.CENTRES4_MM[3], p[0], p[3], PR, PD, cal)
        inv = t.inverse()
        pts = fx.CENTRES4_MM + [(x, y) for x in range(0, 216, 20) for y in range(0, 280, 20)]
        return max(math.dist(inv.apply(*q.apply(*m)), m) for m in pts)

    def test_quick_error_without_and_with_calibration(self):
        # Calibration from a full run on another sheet placement.
        full = true_affine(rot=2.0, dx=5, dy=8, mx=1.006, mskew=0.004)
        cal = affine.calibration_from_fit(affine.fit_lsq(fx.CENTRES4_MM, picks(full, fx.CENTRES4_MM)), PR, PD)
        without = self._quick_error(None)
        with_cal = self._quick_error(cal)
        self.assertGreater(without, 0.3)
        self.assertLess(with_cal, 0.01)

    def test_quick_on_a_perfect_machine_is_exact(self):
        t = true_affine(rot=1.2)
        p = picks(t, fx.CENTRES4_MM)
        q = affine.quick_fit(fx.CENTRES4_MM[0], fx.CENTRES4_MM[3], p[0], p[3], PR, PD)
        for m in fx.CENTRES4_MM:
            self.assertLess(math.dist(q.apply(*m), t.apply(*m)) / 40, 1e-6)


# ---------------------------------------------------------------- 4-mark parsing

class FourMarksTest(unittest.TestCase):
    def close(self, a, b, tol=1e-6):
        return len(a) == len(b) and all(math.dist(p, q) <= tol for p, q in zip(a, b))

    def test_four_crosshairs_with_comment(self):
        job = svgjob.load_svg(fx.letter4_svg())
        self.assertEqual(len(job.marks), 4)
        self.assertTrue(self.close(job.marks, fx.CENTRES4_MM))
        self.assertEqual(job.marks_source, "crosshair paths (agree with comment)")
        self.assertEqual(len(job.paths), len(fx.STICKERS))

    def test_numbered_by_corner_in_any_order(self):
        job = svgjob.load_svg(fx.letter4_svg(with_comment=False, shuffle=True))
        self.assertTrue(self.close(job.marks, fx.CENTRES4_MM))
        self.assertEqual(svgjob.order_marks([(200, 250), (6, 6), (6, 250), (200, 6)]),
                         [(6, 6), (200, 6), (6, 250), (200, 250)])

    def test_comment_only(self):
        job = svgjob.load_svg(fx.letter4_svg(crosshairs=[]))
        self.assertEqual(job.marks_source, "comment")
        self.assertTrue(self.close(job.marks, fx.CENTRES4_MM, 1e-3))

    def test_comment_count_disagrees(self):
        with self.assertRaisesRegex(svgjob.JobError, "disagree"):
            svgjob.load_svg(fx.letter4_svg(comment_centres=fx.CENTRES4_IN[:3]))

    def test_old_three_mark_sheet_still_works(self):
        job = svgjob.load_svg(fx.letter_svg())
        self.assertTrue(self.close(job.marks, fx.CENTRES_MM))

    def test_data_attribute_and_marks_arg(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
               + "".join(f'<circle data-pnc-mark="{n}" cx="{x}" cy="{y}" r="1"/>'
                         for n, (x, y) in enumerate([(5, 5), (95, 5), (5, 80), (95, 80)], 1))
               + '<rect x="20" y="20" width="30" height="30"/></svg>')
        job = svgjob.load_svg(svg)
        self.assertEqual(len(job.marks), 4)
        self.assertEqual(svgjob.parse_marks_arg("1,2;3,4;5,6;7,8"), [(1, 2), (3, 4), (5, 6), (7, 8)])
        with self.assertRaises(svgjob.JobError):
            svgjob.parse_marks_arg("1,2;3,4")

    def test_demo_job_folder(self):
        ref = library.resolve(ROOT / "test-svg" / "jobs" / "2026-12-25-pnc-demo-4-marks")
        job = svgjob.load_svg(ref.svg)
        self.assertEqual(len(job.marks), 4)
        self.assertTrue(self.close(job.marks, fx.CENTRES4_MM, 1e-3))
        self.assertEqual(job.seam_warnings, [])


# ---------------------------------------------------------------- library + print

class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_listing_newest_first(self):
        fx.write_job(self.root, "2026-12-20-older", fx.letter4_svg(), created="2026-12-20T09:00:00", stickers=8)
        fx.write_job(self.root, "2026-12-25-newer", fx.letter4_svg(), created="2026-12-25T18:00:00", stickers=16,
                     pdf=True)
        fx.write_job(self.root, "2026-12-22-no-json", fx.letter_svg(), meta=False, preview=False)
        (self.root / "not-a-job").mkdir()
        (self.root / "2026-12-23-broken").mkdir()
        (self.root / "2026-12-23-broken" / "job.json").write_text("{nope")
        (self.root / "stray.txt").write_text("x")
        jobs = library.list_jobs(self.root)
        self.assertEqual([j["id"] for j in jobs],
                         ["2026-12-25-newer", "2026-12-23-broken", "2026-12-22-no-json", "2026-12-20-older"])
        new = jobs[0]
        self.assertEqual(new["name"], "2026 12 25 newer")
        self.assertEqual(new["stickers"], 16)
        self.assertEqual(new["marks"], 4)
        self.assertTrue(new["has_preview"] and new["has_print"] and new["has_cut"])
        self.assertFalse(jobs[3]["has_print"])
        self.assertIn("job.json", jobs[1]["error"])
        self.assertEqual(jobs[2]["created"], "2026-12-22")

    def test_env_dir_and_ids(self):
        fx.write_job(self.root, "2026-12-25-a", fx.letter4_svg())
        old = os.environ.get("VEVOR_JOBS_DIR")
        os.environ["VEVOR_JOBS_DIR"] = str(self.root)
        try:
            self.assertEqual(library.jobs_dir(), self.root)
            self.assertEqual(library.job_folder("2026-12-25-a"), self.root / "2026-12-25-a")
            for bad in ("..", "../x", "a/b", "", ".hidden", None):
                with self.assertRaises(library.LibraryError):
                    library.job_folder(bad)
        finally:
            if old is None:
                del os.environ["VEVOR_JOBS_DIR"]
            else:
                os.environ["VEVOR_JOBS_DIR"] = old

    def test_resolve_folder_and_svg(self):
        d = fx.write_job(self.root, "2026-12-25-a", fx.letter4_svg(), pdf=True)
        ref = library.resolve(d)
        self.assertEqual(ref.svg, str((d / "cut.svg").resolve()))
        self.assertEqual(ref.pdf, str((d / "print.pdf").resolve()))
        self.assertEqual(ref.folder, str(d))
        ref = library.resolve(d / "cut.svg")       # an SVG inside a job folder finds its PDF
        self.assertEqual(ref.folder, str(d))
        self.assertTrue(ref.pdf.endswith("print.pdf"))
        (d / "job.json").write_text(json.dumps({"cut": "../../etc/passwd"}))
        with self.assertRaisesRegex(library.LibraryError, "outside"):
            library.resolve(d)

    def test_print_command(self):
        cmd = library.print_command("/j/print.pdf")
        self.assertEqual(cmd, ["lp", "-d", "EPSON_ET_4850_Series", "-n", "1",
                               "-o", "PageSize=Letter", "-o", "print-scaling=none",
                               "-o", "cupsPrintQuality=High", "-o", "ColorModel=RGB",
                               "-o", "MediaType=Stationery", "/j/print.pdf"])
        cmd = library.print_command("/j/print.pdf", "Other", "Normal", "PhotographicMatte", 3)
        self.assertIn("cupsPrintQuality=Normal", cmd)
        self.assertIn("MediaType=PhotographicMatte", cmd)
        self.assertEqual(cmd[1:5], ["-d", "Other", "-n", "3"])
        for kw in ({"quality": "Best"}, {"copies": 0}, {"copies": 11}, {"copies": "x"},
                   {"media": "Stationery -o x"}, {"printer": "a b"}):
            with self.assertRaises(library.LibraryError):
                library.print_command("/j/print.pdf", **kw)

    def test_print_pdf_with_injected_runner(self):
        d = fx.write_job(self.root, "2026-12-25-a", fx.letter4_svg(), pdf=True)
        calls = []

        def ok(cmd):
            calls.append(cmd)
            return 0, "request id is EPSON_ET_4850_Series-42 (1 file(s))\n", ""
        res = library.print_pdf(d / "print.pdf", runner=ok, allowed_media=["Stationery"])
        self.assertEqual(res["job_id"], "EPSON_ET_4850_Series-42")
        self.assertEqual(calls[0][0], "lp")
        self.assertEqual(calls[0][-1], str(d / "print.pdf"))

        def fail(cmd):
            return 1, "", "lp: The printer or class does not exist.\n"
        with self.assertRaisesRegex(library.LibraryError, "does not exist"):
            library.print_pdf(d / "print.pdf", runner=fail)
        with self.assertRaisesRegex(library.LibraryError, "not one of"):
            library.print_pdf(d / "print.pdf", media="Envelope", runner=ok, allowed_media=["Stationery"])
        with self.assertRaisesRegex(library.LibraryError, "no print PDF"):
            library.print_pdf(d / "missing.pdf", runner=ok)
        self.assertEqual(len(calls), 1)

    def test_media_choices(self):
        vals, default = library.parse_media_types(LPOPTIONS)
        self.assertEqual(default, "Stationery")
        seen = []
        choices = library.media_choices("P", runner=lambda c: (seen.append(c), (0, LPOPTIONS, ""))[1])
        self.assertEqual(seen, [["lpoptions", "-p", "P", "-l"]])
        self.assertEqual(choices, ["Stationery", "PhotographicHighGloss", "Photographic", "PhotographicSemiGloss",
                                   "PhotographicGlossy", "PhotographicMatte"])
        self.assertEqual(library.media_choices("P", runner=lambda c: (1, "", "no printer")), ["Stationery"])

    def test_open_folder(self):
        d = fx.write_job(self.root, "2026-12-25-a", fx.letter4_svg())
        got = []
        self.assertEqual(library.open_folder(d, spawner=got.append), ["xdg-open", str(d)])
        self.assertEqual(got, [["xdg-open", str(d)]])
        with self.assertRaises(library.LibraryError):
            library.open_folder(d / "nope", spawner=got.append)


# ---------------------------------------------------------------- session

class Env:
    def __init__(self, svg_text=None, fake="rot=1.5,dx=20,dy=15,mx=1.006,mskew=0.004"):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.jobs = self.dir / "jobs"
        self.job = fx.write_job(self.jobs, "2026-12-25-four", svg_text or fx.letter4_svg(), pdf=True)
        fx.write_job(self.jobs, "2026-12-20-three", fx.letter_svg(), created="2026-12-20T10:00:00",
                     marks=fx.CENTRES_IN)
        self.cfg = config.load(self.dir / "cfg" / "config.json")
        self.cfg["sim_fake"] = fake
        self.old_env = os.environ.get("VEVOR_JOBS_DIR")
        os.environ["VEVOR_JOBS_DIR"] = str(self.jobs)

    def session(self, path="default", **kw):
        return Session(self.cfg, str(self.job) if path == "default" else path, state_dir=self.dir / "state", **kw)

    def saved_cfg(self):
        return json.loads(Path(self.cfg["_path"]).read_text())

    def close(self):
        if self.old_env is None:
            os.environ.pop("VEVOR_JOBS_DIR", None)
        else:
            os.environ["VEVOR_JOBS_DIR"] = self.old_env
        self.tmp.cleanup()


def put(s, n, offset_mm=(0.0, 0.0)):
    """Move the simulated head onto printed mark n (plus an offset, machine mm)."""
    x, y = s.cutter.true_affine.apply(*s.job.marks[n - 1])
    s.goto(x + offset_mm[0] * 40, y + offset_mm[1] * 40)


def log_events(s, name):
    return [json.loads(line) for line in Path(s.log_path).read_text().splitlines()
            if json.loads(line)["event"] == name]


class SessionV2Test(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.s = self.env.session()
        self.s.connect("sim")
        self.s.confirm_directions()

    def tearDown(self):
        self.s.close()
        self.env.close()

    def full(self, offsets=None):
        self.s.set_mode("full")
        for n in (1, 2, 3, 4):
            put(self.s, n, (offsets or {}).get(n, (0, 0)))
            self.s.set_mark(n)

    def test_job_folder_loaded(self):
        st = self.s.state()
        self.assertEqual(len(st["job"]["marks"]), 4)
        self.assertTrue(st["job"]["pdf"].endswith("print.pdf"))
        self.assertTrue(st["quick_available"])
        self.assertIsNone(st["mode"])
        self.assertEqual(st["required_marks"], [])
        with self.assertRaisesRegex(SessionError, "Quick or Full"):
            self.s.set_mark(1)

    def test_full_saves_calibration(self):
        self.full()
        m = self.s.metrics()
        self.assertEqual(m["refusals"], [])
        self.assertLess(max(m["residuals_mm"]), 0.05)
        cal = self.env.saved_cfg()["machine_calibration"]
        self.assertAlmostEqual(cal["ratio"], 1.006, delta=0.0005)
        self.assertAlmostEqual(cal["skew"], 0.004, delta=0.0005)
        self.assertIn("Saved", self.s.calibration_note)
        self.assertTrue(log_events(self.s, "calibration-saved"))
        self.s.cut(confirm=True, pen_test=True, wait=True)
        self.assertEqual(self.s.last_cut["status"], "done")

    def test_full_refuses_bad_pick(self):
        self.full(offsets={3: (2.4, 0)})
        m = self.s.metrics()
        self.assertGreater(min(m["residuals_mm"]), 0.5)
        self.assertTrue(any("bad pick" in r for r in m["refusals"]))
        self.assertIsNone(self.env.saved_cfg()["machine_calibration"])
        with self.assertRaisesRegex(SessionError, "refusing"):
            self.s.cut(confirm=True)
        # Re-pick mark 3 properly: accepted and saved.
        self.s.clear_mark(3)
        put(self.s, 3)
        self.s.set_mark(3)
        self.assertEqual(self.s.metrics()["refusals"], [])
        self.assertIsNotNone(self.env.saved_cfg()["machine_calibration"])

    def quick_error(self):
        self.s.set_mode("quick")
        for n in (1, 4):
            put(self.s, n)
            self.s.set_mark(n)
        self.assertIsNone(self.s.state()["next_mark"])
        true = self.s.cutter.true_affine
        errs = []
        for n in (2, 3):
            self.s.goto_predicted(n)
            errs.append(math.dist(true.inverse().apply(*self.s.position), self.s.job.marks[n - 1]))
        return max(errs)

    def test_quick_without_then_with_calibration(self):
        before = self.quick_error()
        self.assertGreater(before, 0.3)
        self.assertTrue(any("no saved machine calibration" in w for w in self.s.metrics()["warnings"]))
        self.full()                                   # saves the calibration
        after = self.quick_error()
        self.assertLess(after, 0.05)
        self.assertEqual(self.s.metrics()["refusals"], [])

    def test_quick_rejects_other_marks(self):
        self.s.set_mode("quick")
        put(self.s, 2)
        with self.assertRaisesRegex(SessionError, "quick mode uses marks 1 and 4"):
            self.s.set_mark(2)
        self.assertEqual(self.s.state()["next_mark"], 1)

    def test_three_mark_sheet_full_only(self):
        self.s.load(str(self.env.jobs / "2026-12-20-three"))
        self.assertEqual(self.s.mode, "full")
        self.assertEqual(len(self.s.marks_units), 3)
        with self.assertRaisesRegex(SessionError, "3 marks"):
            self.s.set_mode("quick")
        for n in (1, 2, 3):
            put(self.s, n)
            self.s.set_mark(n)
        m = self.s.metrics()
        self.assertEqual(m["refusals"], [])
        self.assertTrue(any("3-mark" in w for w in m["warnings"]))
        self.assertIn("not saved", self.s.calibration_note)
        self.assertEqual(self.s.drift_marks(), (1, 3))

    def test_drift_test(self):
        self.s.set_mode("quick")
        for n in (1, 4):
            put(self.s, n)
            self.s.set_mark(n)
        a, b = self.s.marks_units[0], self.s.marks_units[3]
        before = len(self.s.cutter.sent)
        self.s.drift_test(passes=3, wait=True)
        sent = self.s.cutter.sent[before:]
        self.assertEqual(sent, [f"PU{a[0]},{a[1]};"] + [f"PU{b[0]},{b[1]};", f"PU{a[0]},{a[1]};"] * 3)
        self.assertEqual(self.s.position, a)                # stops over mark 1
        self.assertNotIn("PD", "".join(sent))
        self.s.drift_result("still")
        ev = log_events(self.s, "drift-result")
        self.assertEqual(ev[-1]["result"], "still")
        self.assertEqual(ev[-1]["passes"], 3)
        self.assertTrue(log_events(self.s, "drift-start"))

    def test_drift_pen_crosses(self):
        self.full()
        with self.assertRaisesRegex(SessionError, "pen"):
            self.s.drift_test(passes=1, pen_cross=True)
        before = len(self.s.cutter.sent)
        self.s.drift_test(passes=2, pen_cross=True, confirm=True, wait=True)
        sent = "".join(self.s.cutter.sent[before:])
        self.assertEqual(sent.count("PD"), 4)               # two strokes per cross, two crosses
        a = self.s.marks_units[0]
        self.assertIn(f"PD{a[0] + 20},{a[1]};", sent)       # 1 mm cross: +-0.5 mm = 20 units
        self.assertEqual(self.s.position, a)
        self.s.drift_result("moved", "slid 1 mm")
        self.assertEqual(log_events(self.s, "drift-result")[-1]["note"], "slid 1 mm")
        with self.assertRaises(SessionError):
            self.s.drift_result("maybe")

    def test_drift_needs_registration(self):
        with self.assertRaisesRegex(SessionError, "register first"):
            self.s.drift_test()

    def test_load_resets(self):
        self.full()
        self.s.load(str(self.env.job))
        self.assertIsNone(self.s.mode)
        self.assertEqual(self.s.marks_units, [None] * 4)
        with self.assertRaises(SessionError):
            self.s.load(str(self.env.dir / "nope"))

    def test_no_job_start(self):
        s = self.env.session(path=None)
        try:
            st = s.state()
            self.assertIsNone(st["job"])
            self.assertIsNone(st["job_error"])
            self.assertIsNone(s.job_geometry())
        finally:
            s.close()


# ---------------------------------------------------------------- HTTP

class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd[0] == "lpoptions":
            return 0, LPOPTIONS, ""
        return 0, "request id is EPSON_ET_4850_Series-7 (1 file(s))\n", ""


class ServerV2Test(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.s = self.env.session(path=None)
        self.runner = FakeRunner()
        self.opened = []
        printer = server.Printer(self.env.cfg, runner=self.runner, spawner=self.opened.append)
        self.httpd = server.make_server(self.s, 0, printer=printer)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.s.close()
        self.env.close()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.status, r.read()

    def test_library_load_print_open(self):
        _, body = self.get("/api/library")
        lib = json.loads(body)
        self.assertEqual([j["id"] for j in lib["jobs"]], ["2026-12-25-four", "2026-12-20-three"])
        self.assertEqual(lib["printer"], "EPSON_ET_4850_Series")
        self.assertIn("PhotographicMatte", lib["media"])
        _, png = self.get("/api/library/2026-12-25-four/preview.png")
        self.assertTrue(png.startswith(b"\x89PNG"))
        code, _ = self.post("/api/load-job", {"id": "../jobs"})
        self.assertEqual(code, 400)
        code, st = self.post("/api/load-job", {"id": "2026-12-25-four"})
        self.assertEqual(code, 200)
        self.assertEqual(len(st["job"]["marks"]), 4)

        code, st = self.post("/api/print", {"id": "2026-12-25-four", "quality": "Normal",
                                            "media": "PhotographicMatte", "copies": 2})
        self.assertEqual(code, 200, st.get("error"))
        self.assertEqual(st["print"]["job_id"], "EPSON_ET_4850_Series-7")
        lp = [c for c in self.runner.calls if c[0] == "lp"]
        self.assertEqual(len(lp), 1)
        self.assertIn("cupsPrintQuality=Normal", lp[0])
        self.assertIn("MediaType=PhotographicMatte", lp[0])
        self.assertIn("print-scaling=none", lp[0])
        self.assertTrue(lp[0][-1].endswith("2026-12-25-four/print.pdf"))
        code, st = self.post("/api/print", {"current": True})
        self.assertEqual(code, 200)
        code, st = self.post("/api/print", {"id": "2026-12-20-three"})      # no print.pdf
        self.assertEqual(code, 400)
        self.assertIn("no print PDF", st["error"])
        code, st = self.post("/api/print", {"current": True, "media": "Envelope"})
        self.assertEqual(code, 400)

        code, st = self.post("/api/open-folder", {"id": "2026-12-20-three"})
        self.assertEqual(code, 200)
        self.assertEqual(self.opened, [["xdg-open", str(self.env.jobs / "2026-12-20-three")]])

    def test_modes_and_drift_over_http(self):
        self.post("/api/load-job", {"id": "2026-12-25-four"})
        self.post("/api/connect", {"backend": "sim"})
        self.post("/api/confirm-directions", {})
        code, st = self.post("/api/mode", {"mode": "quick"})
        self.assertEqual(st["mode"], "quick")
        self.assertEqual(st["required_marks"], [1, 4])
        true = self.s.cutter.true_affine
        for n in (1, 4):
            x, y = true.apply(*self.s.job.marks[n - 1])
            self.post("/api/goto", {"x": x, "y": y})
            code, st = self.post("/api/mark", {"n": n})
        self.assertIsNone(st["next_mark"])
        self.assertIsNotNone(st["predicted"]["2"])
        code, st = self.post("/api/goto-predicted", {"n": 2})
        self.assertEqual(code, 200)
        code, st = self.post("/api/drift", {"passes": 2})
        self.assertEqual(code, 200)
        self.s.wait(10)
        code, st = self.post("/api/drift-result", {"result": "still"})
        self.assertEqual(st["last_drift"]["result"], "still")
        self.assertEqual(st["drift_marks"], [1, 4])
        code, st = self.post("/api/mode", {"mode": "nope"})
        self.assertEqual(code, 400)


# ---------------------------------------------------------------- simulate

class SimulateV2Test(unittest.TestCase):
    def test_quick_and_full_on_demo_job(self):
        cfg = dict(config.DEFAULTS)
        ref = library.resolve(ROOT / "test-svg" / "jobs" / "2026-12-25-pnc-demo-4-marks")
        job = svgjob.load_svg(ref.svg)
        fake = "rot=1.5,dx=20,dy=15,mx=1.006,mskew=0.004"
        with tempfile.TemporaryDirectory() as d:
            full = simulate.run(job, cfg, d, fake=fake, mode="full", dpi=30)
            self.assertEqual(full["errors"], [])
            cal = full["calibration_to_save"]
            self.assertAlmostEqual(cal["ratio"], 1.006, delta=0.0005)
            q0 = simulate.run(job, cfg, d, fake=fake, mode="quick", dpi=30)
            q1 = simulate.run(job, cfg, d, fake=fake, mode="quick", cal=cal, dpi=30)
            self.assertGreater(q0["max_registration_error_mm"], 0.3)
            self.assertLess(q1["max_registration_error_mm"], 0.05)
            self.assertLess(max(q1["mark_errors_mm"]), 0.05)
            bad = simulate.run(job, cfg, d, picked=[p for p in _true_picks(fake, job, cfg, bump=1)], mode="full", dpi=30)
            self.assertTrue(any("bad pick" in e for e in bad["errors"]))

    def test_log_with_quick_marks(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            p.write_text('{"event": "mark", "n": 1, "units": [1, 2]}\n{"event": "mark", "n": 4, "units": [7, 8]}\n')
            self.assertEqual(simulate.picked_from_log(p), [(1, 2), None, None, (7, 8)])


def _true_picks(fake, job, cfg, bump=None):
    f = config.parse_fake(fake)
    pr, pd = config.page_vectors(cfg)
    t = affine.from_params(f["rot"], f["dx"], f["dy"], 1, 1, 40, pr, pd, f["mx"], f["mskew"])
    out = [tuple(int(round(v)) for v in t.apply(*m)) for m in job.marks]
    if bump is not None:
        out[bump] = (out[bump][0] + 120, out[bump][1])      # 3 mm off
    return out


if __name__ == "__main__":
    unittest.main()
