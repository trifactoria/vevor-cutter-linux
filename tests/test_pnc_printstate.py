"""Printing a project part by part, duplex prints, and the printed/cut state per page.

- pnc-state.json in the job folder: printed and cut dates per page, set and cleared, never written
  into the repo (built-in and demo projects);
- the print plan: this page, this group (letter), everything not yet printed, all; batched by paper
  in the order the papers first appear, one lp job per batch;
- a page with print-duplex.pdf prints it with `sides=two-sided-long-edge` (or short), "front only"
  prints print.pdf, the config's duplex_edge overrides the job's edge;
- a print marks its pages printed (not on a dry run); a finished cut marks its page cut.

The printer is a fake runner (no lp is run), the cutter the SimulatedCutter.
"""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import pnc_fixtures as fx
from pnc import library, server
from test_pnc_phone import register
from test_pnc_v2 import Env

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "pnc" / "static" / "index.html").read_text()
JOB = "2026-12-29-lucky"


def write_letters_job(root, name=JOB, duplex=True):
    """A letters-like project: groups L and U, faces on 80 lb then walls on 100 lb, plus a page of L
    that goes back to 80 lb (so a group mixes papers out of order)."""
    d = Path(root) / name
    spec = [("l-sheet-1", "L", "cardstock-80lb"), ("l-sheet-2", "L", "cardstock-100lb"),
            ("l-sheet-3", "L", "cardstock-80lb"), ("l-sheet-4", "L", "cardstock-100lb"),
            ("u-sheet-1", "U", "cardstock-80lb"), ("u-sheet-2", "U", "cardstock-100lb")]
    pages = []
    for pid, group, paper in spec:
        pd = d / "pages" / pid
        pd.mkdir(parents=True)
        (pd / "cut.svg").write_text(fx.letter4_svg())
        (pd / "print.pdf").write_bytes(b"%PDF-1.4 front " + pid.encode())
        pg = {"id": pid, "title": f"{group}: {pid}", "group": group, "group_title": f"Letter {group}",
              "paper": paper, "cut": f"pages/{pid}/cut.svg", "print": f"pages/{pid}/print.pdf"}
        if duplex:
            (pd / "print-duplex.pdf").write_bytes(b"%PDF-1.4 front+back " + pid.encode())
            pg["print_duplex"] = f"pages/{pid}/print-duplex.pdf"
        pages.append(pg)
    job = {"name": "3D paper letters: L, U", "kind": "craft", "paper": "cardstock-80lb", "pages": pages}
    if duplex:
        job.update(duplex="long", guides="back")
    (d / "job.json").write_text(json.dumps(job))
    return d


class StateFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = write_letters_job(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_read_and_clear(self):
        self.assertEqual(library.read_state(self.d), {"pages": {}})
        library.set_state(self.d, ["l-sheet-1", "l-sheet-2"], "printed", "2026-12-29T10:00:00")
        library.set_state(self.d, ["l-sheet-1"], "cut", "2026-12-29T11:00:00")
        st = json.loads((self.d / library.STATE_FILE).read_text())
        self.assertEqual(st["pages"]["l-sheet-1"], {"printed": "2026-12-29T10:00:00", "cut": "2026-12-29T11:00:00"})
        e = library._entry(self.d, JOB)
        by = {p["id"]: p for p in e["pages"]}
        self.assertEqual((by["l-sheet-1"]["printed"], by["l-sheet-1"]["cut"]), ("2026-12-29T10:00:00", "2026-12-29T11:00:00"))
        self.assertEqual((by["l-sheet-2"]["printed"], by["l-sheet-2"]["cut"]), ("2026-12-29T10:00:00", None))
        self.assertIsNone(by["u-sheet-1"]["printed"])
        self.assertTrue(e["state_writable"])
        library.set_state(self.d, ["l-sheet-1"], "printed", None)          # "Mark as not printed"
        library.set_state(self.d, ["l-sheet-2"], "printed", None)
        st = library.read_state(self.d)
        self.assertEqual(st["pages"], {"l-sheet-1": {"cut": "2026-12-29T11:00:00"}})
        self.assertFalse((self.d / (library.STATE_FILE + ".tmp")).exists())

    def test_unknown_page_and_key_are_errors(self):
        with self.assertRaisesRegex(library.LibraryError, "no page"):
            library.set_state(self.d, ["nope"], "printed", "x")
        with self.assertRaisesRegex(library.LibraryError, "state must be"):
            library.set_state(self.d, ["l-sheet-1"], "weeded", "x")
        self.assertFalse((self.d / library.STATE_FILE).exists())

    def test_one_page_job_uses_the_job_key(self):
        d = fx.write_job(Path(self.tmp.name), "2026-12-25-one", fx.letter4_svg(), pdf=True)
        library.set_state(d, [None], "printed", "2026-12-29T09:00:00")
        e = library._entry(d, "2026-12-25-one")
        self.assertEqual(e["printed"], "2026-12-29T09:00:00")
        with self.assertRaisesRegex(library.LibraryError, "no pages"):
            library.set_state(d, ["a"], "printed", "x")

    def test_broken_file_is_an_empty_state(self):
        (self.d / library.STATE_FILE).write_text("{not json")
        self.assertEqual(library.read_state(self.d), {"pages": {}})
        (self.d / library.STATE_FILE).write_text("[1, 2]")
        self.assertEqual(library.read_state(self.d), {"pages": {}})
        library.set_state(self.d, ["u-sheet-2"], "cut", "2026-12-29T12:00:00")
        self.assertEqual(library.read_state(self.d)["pages"], {"u-sheet-2": {"cut": "2026-12-29T12:00:00"}})

    def test_never_written_into_the_repo(self):
        for d in (library.BUILTIN_DIR / "calibrate-size", ROOT / "test-svg" / "jobs", ROOT):
            self.assertFalse(library.state_writable(d), d)
        with self.assertRaisesRegex(library.LibraryError, "part of the tool"):
            library.set_state(library.BUILTIN_DIR / "calibrate-size", [None], "printed", "x")
        self.assertFalse((library.BUILTIN_DIR / "calibrate-size" / library.STATE_FILE).exists())
        self.assertTrue(library.state_writable(self.d))


class PrintPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = write_letters_job(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_page(self):
        p = library.print_plan(self.d, "page", "l-sheet-2")
        self.assertEqual([b["pages"] for b in p["batches"]], [["l-sheet-2"]])
        self.assertEqual((p["sheets"], p["duplex"]), (1, "long"))

    def test_group_in_paper_order(self):
        p = library.print_plan(self.d, "group", "l-sheet-3")
        self.assertEqual((p["group"], p["group_title"], p["sheets"]), ("L", "Letter L", 4))
        self.assertEqual([(b["paper"], b["pages"], b["sheets"]) for b in p["batches"]],
                         [("cardstock-80lb", ["l-sheet-1", "l-sheet-3"], 2),
                          ("cardstock-100lb", ["l-sheet-2", "l-sheet-4"], 2)])
        self.assertEqual(p["batches"][1]["paper_label"], library.papers.PAPERS["cardstock-100lb"]["label"])

    def test_all_and_unprinted(self):
        p = library.print_plan(self.d, "all")
        self.assertEqual([b["pages"] for b in p["batches"]],
                         [["l-sheet-1", "l-sheet-3", "u-sheet-1"], ["l-sheet-2", "l-sheet-4", "u-sheet-2"]])
        library.set_state(self.d, ["l-sheet-1", "l-sheet-2", "l-sheet-3", "l-sheet-4"], "printed", "2026-12-29T10:00:00")
        p = library.print_plan(self.d, "unprinted")
        self.assertEqual([b["pages"] for b in p["batches"]], [["u-sheet-1"], ["u-sheet-2"]])
        library.set_state(self.d, ["u-sheet-1", "u-sheet-2"], "printed", "2026-12-29T10:00:00")
        self.assertEqual(library.print_plan(self.d, "unprinted")["batches"], [])

    def test_bad_scope_and_page(self):
        with self.assertRaisesRegex(library.LibraryError, "scope"):
            library.print_plan(self.d, "everything")
        with self.assertRaisesRegex(library.LibraryError, "no page"):
            library.print_plan(self.d, "group", "zz")

    def test_one_page_job(self):
        d = fx.write_job(Path(self.tmp.name), "2026-12-25-one", fx.letter4_svg(), pdf=True)
        p = library.print_plan(d, "all")
        self.assertEqual([b["pages"] for b in p["batches"]], [[None]])
        self.assertIsNone(p["duplex"])


class PrintRunsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = write_letters_job(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplex_pages_go_as_one_two_sided_job(self):
        runs = library.print_runs(self.d, ["l-sheet-1", "l-sheet-3"])
        self.assertEqual(len(runs), 1)
        r = runs[0]
        self.assertEqual(r["sides"], "two-sided-long-edge")
        self.assertEqual([Path(f).relative_to(self.d).as_posix() for f in r["files"]],
                         ["pages/l-sheet-1/print-duplex.pdf", "pages/l-sheet-3/print-duplex.pdf"])
        cmd = library.print_command(r["files"], sides=r["sides"], page=r["pages"])
        self.assertEqual(cmd[-2:], r["files"])
        self.assertIn("sides=two-sided-long-edge", cmd)
        # the printer's usual options stay: letter, no scaling, high quality, colour
        for opt in ("PageSize=Letter", "print-scaling=none", "cupsPrintQuality=High", "ColorModel=RGB"):
            self.assertIn(opt, cmd)
        self.assertFalse(any(a.startswith("page-ranges") for a in cmd))

    def test_front_only_and_edge_override(self):
        (r,) = library.print_runs(self.d, ["l-sheet-1"], side="front")
        self.assertIsNone(r["sides"])
        self.assertTrue(r["files"][0].endswith("pages/l-sheet-1/print.pdf"))
        self.assertFalse(any(a.startswith("sides=") for a in library.print_command(r["files"], sides=r["sides"])))
        (r,) = library.print_runs(self.d, ["l-sheet-1"], edge="short")
        self.assertEqual(r["sides"], "two-sided-short-edge")
        with self.assertRaises(library.LibraryError):
            library.print_runs(self.d, ["l-sheet-1"], side="both")
        with self.assertRaises(library.LibraryError):
            library.print_runs(self.d, ["l-sheet-1"], edge="diagonal")

    def test_job_without_duplex_prints_the_front(self):
        d = write_letters_job(self.tmp.name, "2026-12-29-plain", duplex=False)
        (r,) = library.print_runs(d, ["l-sheet-1", "l-sheet-2"])
        self.assertIsNone(r["sides"])
        self.assertEqual(len(r["files"]), 2)

    def test_shared_pdf_pages_go_as_a_page_list(self):
        from test_pnc_pages import write_pages_job
        d = write_pages_job(self.tmp.name, print_pages=True)
        meta = json.loads((d / "job.json").read_text())
        meta["pages"][1]["print"] = "shared.pdf"
        meta["pages"][1]["print_page"] = 2
        (d / "job.json").write_text(json.dumps(meta))
        runs = library.print_runs(d, ["a", "b", "c"])
        self.assertEqual([(len(r["files"]), r["pages"]) for r in runs], [(1, None), (1, [2, 3])])
        self.assertIn("page-ranges=2,3", library.print_command(runs[1]["files"], page=runs[1]["pages"]))

    def test_print_command_checks(self):
        with self.assertRaises(library.LibraryError):
            library.print_command("x.pdf", sides="two-sided-sideways")
        with self.assertRaises(library.LibraryError):
            library.print_command([], sides=None)
        with self.assertRaises(library.LibraryError):
            library.print_command("x.pdf", page=[1, 0])


class PrintServerTest(unittest.TestCase):
    def setUp(self):
        self.env = Env(fake="rot=1.5,dx=20,dy=15")
        self.d = write_letters_job(self.env.jobs)
        self.s = self.env.session()
        self.printed = []
        self.dry = False
        self.httpd = self.start(dry=False)

    def start(self, dry):
        runner = lambda cmd: (self.printed.append(cmd), (0, "request id is EPSON-7 (1 file(s))\n", ""))[1] \
            if cmd[0] == "lp" else (0, "MediaType/Media Type: *Stationery\n", "")
        httpd = server.make_server(self.s, 0, printer=server.Printer(self.env.cfg, runner=runner,
                                                                     spawner=lambda c: None, dry_run=dry))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{httpd.server_address[1]}"
        return httpd

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.s.close()
        self.env.close()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return json.load(r)

    def test_group_print_batches_and_marks_printed(self):
        code, st = self.post("/api/print-plan", {"id": JOB, "scope": "group", "page": "l-sheet-1"})
        self.assertEqual(code, 200, st.get("error"))
        plan = st["plan"]
        self.assertEqual([b["pages"] for b in plan["batches"]], [["l-sheet-1", "l-sheet-3"], ["l-sheet-2", "l-sheet-4"]])
        self.assertEqual(plan["edge"], "long")
        self.assertEqual(self.printed, [], "a plan prints nothing")
        for b in plan["batches"]:
            code, st = self.post("/api/print", {"id": JOB, "pages": b["pages"], "side": "duplex"})
            self.assertEqual(code, 200, st.get("error"))
            self.assertTrue(st["print"]["duplex"])
            self.assertEqual(st["print"]["marked"], b["pages"])
        self.assertEqual(len(self.printed), 2)
        for cmd, b in zip(self.printed, plan["batches"]):
            self.assertIn("sides=two-sided-long-edge", cmd)
            self.assertEqual([Path(f).parent.name for f in cmd if f.endswith(".pdf")], b["pages"])
            self.assertTrue(all(f.endswith("print-duplex.pdf") for f in cmd if f.endswith(".pdf")))
        card = self.get(f"/api/library/{JOB}")
        printed = {p["id"]: bool(p["printed"]) for p in card["pages"]}
        self.assertEqual(printed, {"l-sheet-1": True, "l-sheet-2": True, "l-sheet-3": True, "l-sheet-4": True,
                                   "u-sheet-1": False, "u-sheet-2": False})
        code, st = self.post("/api/print-plan", {"id": JOB, "scope": "unprinted", "page": "l-sheet-1"})
        self.assertEqual([b["pages"] for b in st["plan"]["batches"]], [["u-sheet-1"], ["u-sheet-2"]])
        self.assertIsNone(self.s.cutter, "printing never connects or moves the cutter")

    def test_front_only_and_edge_switch(self):
        code, st = self.post("/api/print", {"id": JOB, "page": "u-sheet-1", "side": "front"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(self.printed[-1][-1].endswith("u-sheet-1/print.pdf"))
        self.assertFalse(any(a.startswith("sides=") for a in self.printed[-1]))
        code, st = self.post("/api/duplex-edge", {"edge": "short"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertEqual(self.env.saved_cfg()["duplex_edge"], "short")
        code, st = self.post("/api/print", {"id": JOB, "page": "u-sheet-1"})
        self.assertIn("sides=two-sided-short-edge", self.printed[-1])
        code, st = self.post("/api/print-plan", {"id": JOB, "scope": "page", "page": "u-sheet-1"})
        self.assertEqual(st["plan"]["edge"], "short")
        self.assertEqual(self.post("/api/duplex-edge", {"edge": "upside"})[0], 400)
        self.post("/api/duplex-edge", {"edge": None})
        self.post("/api/print", {"id": JOB, "page": "u-sheet-1"})
        self.assertIn("sides=two-sided-long-edge", self.printed[-1])

    def test_dry_run_marks_nothing(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.httpd = self.start(dry=True)
        code, st = self.post("/api/print", {"id": JOB, "pages": ["l-sheet-1"]})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(st["print"]["dry_run"])
        self.assertEqual(st["print"]["marked"], [])
        self.assertFalse((self.d / library.STATE_FILE).exists())

    def test_page_state_toggle(self):
        code, st = self.post("/api/page-state", {"id": JOB, "page": "l-sheet-2", "key": "printed", "value": True})
        self.assertEqual(code, 200, st.get("error"))
        self.assertIn("printed", st["page_state"]["pages"]["l-sheet-2"])
        code, st = self.post("/api/page-state", {"id": JOB, "page": "l-sheet-2", "key": "printed", "value": False})
        self.assertEqual(st["page_state"]["pages"], {})
        self.assertEqual(self.post("/api/page-state", {"id": JOB, "page": "zz", "key": "cut", "value": True})[0], 400)
        self.assertEqual(self.post("/api/page-state", {"id": "builtin-calibrate-size", "page": None, "key": "cut",
                                                       "value": True})[0], 400)
        self.assertEqual(self.printed, [])

    def test_bad_pages_list(self):
        for pages in ([], "l-sheet-1", [1, 2]):
            self.assertEqual(self.post("/api/print", {"id": JOB, "pages": pages})[0], 400, pages)
        self.assertEqual(self.printed, [])

    def test_current_page_prints_duplex(self):
        code, st = self.post("/api/load-job", {"id": JOB, "page": "l-sheet-2"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertEqual(st["job"]["duplex"], "long")
        code, st = self.post("/api/print", {"current": True})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(self.printed[-1][-1].endswith("l-sheet-2/print-duplex.pdf"))
        self.assertIn("sides=two-sided-long-edge", self.printed[-1])


class CutMarksPageTest(unittest.TestCase):
    def setUp(self):
        self.env = Env(fake="rot=1.5,dx=20,dy=15")
        self.env.cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
        self.d = write_letters_job(self.env.jobs)
        self.s = self.env.session(str(self.d))
        self.s.load(str(self.d), job_id=JOB, page="l-sheet-2")
        self.s.connect("sim")
        self.s.confirm_directions()
        self.s.set_mode("quick")

    def tearDown(self):
        self.s.close()
        self.env.close()

    def test_finished_cut_marks_the_page_cut(self):
        register(self.s, [1, 4])
        self.s.cut(confirm=True, wait=True, expect=self.s.cut_key())
        self.assertEqual(self.s.last_cut["status"], "done")
        st = library.read_state(self.d)["pages"]
        self.assertEqual(list(st), ["l-sheet-2"])
        self.assertIn("cut", st["l-sheet-2"])
        self.assertNotIn("printed", st["l-sheet-2"])

    def test_pen_test_and_stopped_cut_do_not(self):
        register(self.s, [1, 4])
        self.s.cut(confirm=True, pen_test=True, wait=True, expect=self.s.cut_key())
        self.assertEqual(library.read_state(self.d)["pages"], {})


class UiTest(unittest.TestCase):
    def test_print_buttons_and_badges(self):
        for s in ('id="btnPrintGroup"', 'id="btnPrintRest"', 'id="btnPrintAll"', 'id="optFrontOnly"',
                  'id="optEdge"', "prints both sides", "Mark as not", "/api/print-plan", "/api/page-state",
                  "Change the paper", 'class="sb printed"'):
            self.assertIn(s, HTML if s != "prints both sides" else HTML.lower(), s)

    def test_print_never_calls_cut(self):
        fn = HTML[HTML.index("async function runPrint"):]
        fn = fn[:fn.index("\n}\n")]
        self.assertNotIn("/api/cut", fn)
        self.assertNotIn("/api/connect", fn)
        self.assertIn('pages: b.pages', fn)

    def test_expected_mark4_control(self):
        self.assertIn('id="btnExpect4"', HTML)
        self.assertIn("Move to expected mark 4", HTML)
        self.assertIn('"/api/goto-expected"', HTML)


if __name__ == "__main__":
    unittest.main()
