"""Multi-page projects: one job folder, several pages (variants), pick one to
print and cut.  Simulated cutter and dry-run/injected print runner only; no
USB device, no printer.

Rules under test:
- a job without `pages` is one page and behaves exactly as before (every
  existing job shape is loaded and compared);
- a page's files, paper and steps override the job's; printing sends only
  that page; the cut runs on that page and its key names the page;
- loading another page resets the registration;
- the jar-label maker writes a multi-page project, and the two "Jar labels"
  sheets can be combined into one with 2 pages (the old jobs stay).
"""

import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import pnc_fixtures as fx
from pnc import library, preview, server
from pnc.session import SessionError
from test_pnc_phone import register
from test_pnc_v2 import Env

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "pnc" / "static" / "index.html").read_text()


def svg_with_extra(n):
    """letter4_svg() plus n extra cut squares, so pages differ in their paths."""
    extra = "".join(f'<path fill="none" stroke="red" stroke-width="0.01" d="M{1 + i},5 L{1.5 + i},5 L{1.5 + i},5.5 Z"/>'
                    for i in range(n))
    return fx.letter4_svg().replace("</svg>", extra + "</svg>")


def write_pages_job(root, name="2026-12-28-styles", print_pages=False):
    """A project with 3 pages: A, B (own files, own paper), C (the 3rd page of a shared PDF)."""
    d = Path(root) / name
    for pid, n in (("a", 0), ("b", 1), ("c", 2)):
        pd = d / "pages" / pid
        pd.mkdir(parents=True)
        (pd / "cut.svg").write_text(svg_with_extra(n))
        (pd / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\nfake" + pid.encode())
        if not print_pages or pid != "c":
            (pd / "print.pdf").write_bytes(b"%PDF-1.4 fake " + pid.encode())
    (d / "shared.pdf").write_bytes(b"%PDF-1.4 shared")
    pages = [
        {"id": "a", "title": "Classic", "description": "page a", "cut": "pages/a/cut.svg",
         "print": "pages/a/print.pdf", "preview": "pages/a/preview.png", "stickers": 4,
         "steps": ["a1", "a2"]},
        {"id": "b", "title": "Pill", "cut": "pages/b/cut.svg", "print": "pages/b/print.pdf",
         "preview": "pages/b/preview.png", "stickers": 5, "paper": "plain"},
        {"id": "c", "title": "Chamfer", "cut": "pages/c/cut.svg", "print": "shared.pdf", "print_page": 3,
         "preview": "pages/c/preview.png", "stickers": 6},
    ]
    (d / "job.json").write_text(json.dumps({
        "name": "Styles", "created": "2026-12-28T10:00:00", "labels": "2x-half-letter",
        "paper": "labels-2x-half-letter", "description": "three styles", "steps": ["top-level step"],
        "pages": pages}))
    return d


class PagesFormatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.d = write_pages_job(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_card_counts_pages_and_lists_them(self):
        (card,) = library.list_jobs(self.root)
        self.assertEqual(card["page_count"], 3)
        self.assertEqual([p["id"] for p in card["pages"]], ["a", "b", "c"])
        self.assertEqual(card["name"], "Styles")
        self.assertEqual(card["description"], "three styles")
        self.assertTrue(card["has_preview"] and card["has_cut"])
        self.assertEqual(card["stickers"], 15)
        a, b, c = card["pages"]
        self.assertEqual((a["title"], a["steps"], a["paper"]), ("Classic", ["a1", "a2"], "labels-2x-half-letter"))
        self.assertEqual((b["paper"], b["paper_label"]), ("plain", library.papers.PAPERS["plain"]["label"]))
        self.assertEqual(c["print_page"], 3)

    def test_resolve_picks_a_page_default_first(self):
        first = library.resolve(self.d)
        self.assertEqual((first.page, first.page_title), ("a", "Classic"))
        self.assertTrue(first.svg.endswith("pages/a/cut.svg"))
        b = library.resolve(self.d, "b")
        self.assertTrue(b.svg.endswith("pages/b/cut.svg"))
        self.assertTrue(b.pdf.endswith("pages/b/print.pdf"))
        self.assertEqual(b.pdf_page, 1)
        c = library.resolve(self.d, "c")
        self.assertTrue(c.pdf.endswith("shared.pdf"))
        self.assertEqual(c.pdf_page, 3)
        self.assertEqual(library.papers.paper_of(b.meta), "plain")

    def test_page_groups_pass_through_and_are_optional(self):
        (card,) = library.list_jobs(self.root)
        self.assertTrue(all(p["group"] is None for p in card["pages"]))      # old projects: no groups
        meta = json.loads((self.d / "job.json").read_text())
        for pg, g in zip(meta["pages"], ("L", "L", "A")):
            pg["group"] = g
        meta["pages"][0]["group_title"] = "Letter L"
        (self.d / "job.json").write_text(json.dumps(meta))
        (card,) = library.list_jobs(self.root)
        self.assertEqual([p["group"] for p in card["pages"]], ["L", "L", "A"])
        self.assertEqual([p["group_title"] for p in card["pages"]], ["Letter L", "L", "A"])
        self.assertEqual(library.resolve(self.d, "c").meta["group"], "A")
        meta["pages"][0]["group"] = 7
        (self.d / "job.json").write_text(json.dumps(meta))
        with self.assertRaisesRegex(library.LibraryError, "group must be text"):
            library.resolve(self.d)

    def test_bad_pages_are_errors(self):
        with self.assertRaisesRegex(library.LibraryError, "no page 'zz'"):
            library.resolve(self.d, "zz")
        meta = json.loads((self.d / "job.json").read_text())
        for bad, pat in (([], "non-empty"), ([{"id": "../x"}], "bad page id"),
                         ([{"id": "a"}, {"id": "a"}], "twice"), (["a"], "object"),
                         ([{"id": "a", "print_page": 0}], "print_page")):
            meta["pages"] = bad
            (self.d / "job.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(library.LibraryError, pat):
                library.resolve(self.d)
            self.assertIn(pat.split()[0], str(library.list_jobs(self.root)[0]["error"]))

    def test_page_files_stay_inside_the_job_folder(self):
        meta = json.loads((self.d / "job.json").read_text())
        meta["pages"][0]["cut"] = "../../outside.svg"
        (self.d / "job.json").write_text(json.dumps(meta))
        with self.assertRaisesRegex(library.LibraryError, "outside the job folder"):
            library.resolve(self.d)

    def test_print_command_prints_only_the_page(self):
        cmd = library.print_command("x.pdf", page=3)
        self.assertEqual(cmd[-3:], ["-o", "page-ranges=3", "x.pdf"])
        self.assertNotIn("page-ranges=1", library.print_command("x.pdf"))
        with self.assertRaises(library.LibraryError):
            library.print_command("x.pdf", page=0)

    def test_pdf_page_flag_reaches_pdftoppm(self):
        import inspect
        src = inspect.getsource(preview.pdf_page)
        self.assertIn('"-f", str(page), "-l", str(page)', src)


class ExistingJobShapesTest(unittest.TestCase):
    """Backward compatibility: every job shape that exists today loads and keys exactly as before."""

    def check_one_page(self, path):
        ref = library.resolve(path)
        self.assertIsNone(ref.page)
        self.assertEqual(ref.pdf_page, 1)
        return ref

    def test_test_svg_jobs_and_builtins(self):
        folders = sorted(p for p in (ROOT / "test-svg" / "jobs").iterdir() if p.is_dir())
        self.assertGreaterEqual(len(folders), 3)
        for f in folders + [ROOT / "pnc" / "builtin" / n for n in library.BUILTIN_ORDER]:
            ref = self.check_one_page(f)
            e = library.list_jobs(f.parent)[0] if f.parent.name == "jobs" else None
            self.assertTrue(Path(ref.svg).exists(), f)
        for e in library.list_jobs(ROOT / "test-svg" / "jobs") + library.list_builtin():
            self.assertEqual((e["pages"], e["page_count"], e["error"]), ([], 1, None), e["id"])

    def test_fixture_shapes_and_cut_keys(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shapes = {
            "full": fx.write_job(root, "2026-12-25-full", fx.letter4_svg(), pdf=True),
            "no-pdf-no-preview": fx.write_job(root, "2026-12-25-bare", fx.letter4_svg(), preview=False),
            "three-marks": fx.write_job(root, "2026-12-20-three", fx.letter_svg(), marks=fx.CENTRES_IN),
            "svg-only": fx.write_job(root, "2026-12-19-svgonly", fx.letter4_svg(), meta=False),
        }
        meta_path = shapes["full"] / "job.json"
        m = json.loads(meta_path.read_text())
        m.update(paper="labels-2x-half-letter", description="d", steps=["s"])
        meta_path.write_text(json.dumps(m))
        for name, d in shapes.items():
            ref = self.check_one_page(d)
            self.assertEqual(Path(ref.svg), (d / "cut.svg").resolve(), name)
            self.assertEqual(bool(ref.pdf), (d / "print.pdf").exists(), name)
        cards = {c["id"]: c for c in library.list_jobs(root)}
        self.assertEqual(len(cards), 4)
        for c in cards.values():
            self.assertEqual((c["pages"], c["page_count"]), ([], 1))
        self.assertEqual(cards["2026-12-25-full"]["steps"], ["s"])
        # asking for a page of a job without pages is an error, not a silent first page
        with self.assertRaises(library.LibraryError):
            library.resolve(shapes["full"], "a")

    def test_session_cut_key_has_no_page_part_for_one_page_jobs(self):
        env = Env()
        self.addCleanup(env.close)
        s = env.session()
        self.addCleanup(s.close)
        self.assertIsNone(s.page_id)
        self.assertEqual(s.cut_key().count("|"), 1)
        st = s.state()
        self.assertIsNone(st["job"]["page"])
        self.assertTrue(s.cut_key().endswith("|labels-2x-half-letter") or s.cut_key().endswith("|"))


class PagesSessionTest(unittest.TestCase):
    def setUp(self):
        self.env = Env(fake="rot=1.5,dx=20,dy=15")
        self.d = write_pages_job(self.env.jobs)
        self.env.cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
        self.s = self.env.session(str(self.d))
        self.s.connect("sim")
        self.s.confirm_directions()
        self.s.set_mode("quick")

    def tearDown(self):
        self.s.close()
        self.env.close()

    def test_opens_the_first_page(self):
        self.assertEqual(self.s.page_id, "a")
        self.assertEqual(self.s.state()["job"]["page_title"], "Classic")
        self.assertTrue(self.s.svg_path.endswith("pages/a/cut.svg"))

    def test_load_page_changes_svg_paper_pdf_and_key(self):
        keys = {}
        for pid, n_paths in (("a", None), ("b", None), ("c", None)):
            self.s.load(str(self.d), job_id="2026-12-28-styles", page=pid)
            st = self.s.state()
            keys[pid] = st["cut_key"]
            self.assertEqual(st["job"]["page"], pid)
            self.assertTrue(self.s.svg_path.endswith(f"pages/{pid}/cut.svg"))
        self.assertEqual(len(set(keys.values())), 3)
        self.assertTrue(keys["b"].endswith("|plain|b"))
        self.assertTrue(keys["a"].endswith("|labels-2x-half-letter|a"))
        self.assertEqual((self.s.pdf_page, self.s.state()["job"]["pdf_page"]), (3, 3))
        self.s.load(str(self.d), job_id="2026-12-28-styles", page="a")
        paths_a = self.s.state()["job"]["paths"]
        self.s.load(str(self.d), job_id="2026-12-28-styles", page="b")
        self.assertEqual(self.s.state()["job"]["paths"], paths_a + 1)

    def test_unknown_page_is_refused(self):
        with self.assertRaisesRegex(SessionError, "no page"):
            self.s.load(str(self.d), job_id="2026-12-28-styles", page="nope")

    def test_cut_needs_registration_on_the_chosen_page(self):
        self.s.load(str(self.d), job_id="2026-12-28-styles", page="a")
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        self.assertTrue(self.s.state()["registered"])
        # another page of the same job: each page is its own sheet, register again
        self.s.load(str(self.d), job_id="2026-12-28-styles", page="b")
        self.s.set_mode("quick")
        self.assertFalse(self.s.state()["registered"])
        with self.assertRaisesRegex(SessionError, "register first"):
            self.s.cut(confirm=True, wait=True)
        self.assertNotIn("PD", self.s.cutter.text())

    def test_cut_confirmed_for_one_page_is_refused_on_another(self):
        self.s.load(str(self.d), job_id="2026-12-28-styles", page="a")
        key_a = self.s.state()["cut_key"]
        self.s.load(str(self.d), job_id="2026-12-28-styles", page="b")
        self.s.set_mode("quick")
        register(self.s, [1, 4])
        with self.assertRaisesRegex(SessionError, "changed since you confirmed"):
            self.s.cut(confirm=True, wait=True, expect=key_a)
        self.assertNotIn("PD", self.s.cutter.text())
        self.s.cut(confirm=True, wait=True, expect=self.s.state()["cut_key"])
        self.assertEqual(self.s.last_cut["status"], "done")
        self.assertIn("PD", self.s.cutter.text())


class PagesServerTest(unittest.TestCase):
    def setUp(self):
        self.env = Env(fake="rot=1.5,dx=20,dy=15")
        self.d = write_pages_job(self.env.jobs, print_pages=True)
        self.s = self.env.session()
        self.printed = []
        runner = lambda cmd: (self.printed.append(cmd), (0, "request id is P-1 (1 file(s))\n", ""))[1] \
            if cmd[0] == "lp" else (0, "", "")
        self.httpd = server.make_server(self.s, 0, printer=server.Printer(self.env.cfg, runner=runner,
                                                                          spawner=lambda c: None))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.s.close()
        self.env.close()

    def get(self, path, raw=False):
        with urllib.request.urlopen(self.base + path) as r:
            body = r.read()
            return body if raw else json.loads(body)

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_library_lists_pages_and_previews_per_page(self):
        lib = self.get("/api/library")
        card = next(j for j in lib["jobs"] if j["id"] == "2026-12-28-styles")
        self.assertEqual(card["page_count"], 3)
        self.assertEqual([p["title"] for p in card["pages"]], ["Classic", "Pill", "Chamfer"])
        base = "/api/library/2026-12-28-styles/preview.png"
        self.assertTrue(self.get(base, raw=True).endswith(b"a"))
        self.assertTrue(self.get(base + "?page=b", raw=True).endswith(b"b"))
        self.assertTrue(self.get(base + "?page=c", raw=True).endswith(b"c"))
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get(base + "?page=nope")
        self.assertEqual(cm.exception.code, 404)
        cm.exception.close()

    def test_print_sends_only_the_selected_page(self):
        code, st = self.post("/api/print", {"id": "2026-12-28-styles", "page": "b", "quality": "High",
                                            "media": "Stationery", "copies": 1})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(self.printed[-1][-1].endswith("pages/b/print.pdf"))
        self.assertNotIn("page-ranges=3", self.printed[-1])
        code, st = self.post("/api/print", {"id": "2026-12-28-styles", "page": "c"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(self.printed[-1][-1].endswith("shared.pdf"))
        self.assertIn("page-ranges=3", self.printed[-1])
        # a job without a page choice prints page 1 (the first page's own PDF)
        code, st = self.post("/api/print", {"id": "2026-12-28-styles"})
        self.assertTrue(self.printed[-1][-1].endswith("pages/a/print.pdf"))
        code, st = self.post("/api/print", {"id": "2026-12-28-styles", "page": "nope"})
        self.assertEqual(code, 400)

    def test_print_current_uses_the_loaded_page(self):
        code, st = self.post("/api/load-job", {"id": "2026-12-28-styles", "page": "c"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertEqual(st["job"]["page"], "c")
        code, st = self.post("/api/print", {"current": True})
        self.assertEqual(code, 200, st.get("error"))
        self.assertIn("page-ranges=3", self.printed[-1])

    def test_one_page_job_prints_without_a_page_range(self):
        code, st = self.post("/api/print", {"id": "2026-12-25-four"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertFalse(any(a.startswith("page-ranges") for a in self.printed[-1]))

    def test_load_job_page_over_http_and_cut_key(self):
        code, st = self.post("/api/load-job", {"id": "2026-12-28-styles", "page": "b"})
        self.assertEqual(code, 200, st.get("error"))
        self.assertTrue(st["cut_key"].endswith("|b"))
        self.assertEqual(st["job"]["page_title"], "Pill")
        code, st = self.post("/api/load-job", {"id": "2026-12-28-styles", "page": "zz"})
        self.assertEqual(code, 400)
        self.assertIn("no page", st["error"])


class PageUiTest(unittest.TestCase):
    def test_project_page_has_a_picker_and_sends_the_page(self):
        self.assertIn('id="pPages"', HTML)
        self.assertIn("function renderPagePicker", HTML)
        self.assertIn('api("/api/load-job", {id: project.id, page: projPage})', HTML)
        self.assertIn('api("/api/print-plan", {id: j.id, scope, page: projPage})', HTML)
        self.assertIn('api("/api/print", {id: j.id, pages: b.pages', HTML)

    def test_library_card_shows_page_count_and_strip(self):
        self.assertIn("j.page_count > 1", HTML)
        self.assertIn('class="strip"', HTML)

    def test_cut_confirm_names_the_page(self):
        cf = HTML[HTML.index("async function cutFlow"):]
        cf = cf[:cf.index("\n}\n")]
        self.assertIn("j.page_title", cf)
        self.assertIn("expect: key", cf)


# ---------------------------------------------------------------- makers

try:
    import numpy  # noqa: F401
    import PIL  # noqa: F401
    HAVE_IMG = True
except ImportError:
    HAVE_IMG = False


@unittest.skipUnless(HAVE_IMG, "jar label tests need numpy and Pillow")
class JarProjectTest(unittest.TestCase):
    ITEMS = ["Lentils:lentil", "Chickpeas:chickpea", "Black Beans:bean", "White Rice:rice", "Oats:oat"]

    def test_one_project_one_page_per_style(self):
        from stickers import jarlabels as JL
        with tempfile.TemporaryDirectory() as td:
            folder = JL.make_project(self.ITEMS, ["classic", "pill", "chamfer"], jobs_dir=td,
                                     date="2026-12-28", log=lambda *_: None)
            self.assertEqual(folder.name, "2026-12-28-jar-labels")
            meta = json.loads((folder / "job.json").read_text())
            self.assertEqual([p["id"] for p in meta["pages"]], ["classic", "pill", "chamfer"])
            for p in meta["pages"]:
                for k in ("cut", "print", "preview"):
                    self.assertTrue((folder / p[k]).exists(), p[k])
                self.assertEqual(p["stickers"], 5)
            (card,) = library.list_jobs(td)
            self.assertEqual(card["page_count"], 3)
            self.assertEqual(card["pages"][1]["title"], "Pill")
            # every page is a loadable, checked sheet with 5 labels and 4 marks
            from pnc import svgjob
            for pid in ("classic", "pill", "chamfer"):
                ref = library.resolve(folder, pid)
                job = svgjob.load_svg(ref.svg, labels="2x-half-letter")
                self.assertEqual((len(job.paths), len(job.marks)), (5, 4), pid)
            with self.assertRaises(FileExistsError):
                JL.make_project(self.ITEMS, ["classic"], jobs_dir=td, date="2026-12-28", log=lambda *_: None)
            with self.assertRaises(ValueError):
                JL.make_project(self.ITEMS, ["classic", "classic"], jobs_dir=td, date="2026-12-29")
            with self.assertRaises(ValueError):
                JL.make_project(self.ITEMS, ["blob"], jobs_dir=td, date="2026-12-29")

    def test_more_labels_than_a_sheet_make_more_pages_per_style(self):
        from stickers import jarlabels as JL
        items = self.ITEMS + ["Flour:flour", "Sugar:sugar", "Pasta:pasta", "Spelt"]
        with tempfile.TemporaryDirectory() as td:
            folder = JL.make_project(items, ["classic", "pill"], jobs_dir=td, date="2026-12-28",
                                     log=lambda *_: None)
            ids = [p["id"] for p in json.loads((folder / "job.json").read_text())["pages"]]
            self.assertEqual(ids, ["classic-1", "classic-2", "pill-1", "pill-2"])

    def test_styles_keep_the_cut_inside_the_art(self):
        import numpy as np
        from stickers import jarlabels as JL
        from stickers.layout import DPI
        W, H = round(3.25 * DPI), round(1.75 * DPI)
        for style in JL.STYLES:
            o = JL.cut_outline(style=style)
            self.assertEqual((o.min(axis=0).tolist(), o.max(axis=0).tolist()), ([0, 0], [W, H]), style)
            st = JL.label_sticker("Oats", "oat", style=style)
            a = np.array(st.image)
            self.assertEqual(a[0, 0, 3], 0, style)               # the corner is cut away
            self.assertGreater(a[H // 2, 3, 3], 250, style)      # paper right to the cut edge, mid-height

    def test_combine_the_two_jar_label_sheets_into_one_project(self):
        from stickers import jarlabels as JL
        items = self.ITEMS + ["Flour:flour", "Sugar:sugar", "Pasta:pasta", "Spelt", "Quinoa:quinoa"]
        with tempfile.TemporaryDirectory() as td:
            old = JL.make_jobs(items, jobs_dir=td, date="2026-12-28", log=lambda *_: None)
            self.assertEqual([f.name for f in old], ["2026-12-28-jar-labels-1", "2026-12-28-jar-labels-2"])
            from stickers import job as J
            folder = Path(td) / "2026-12-28-jar-labels"
            J.combine_jobs(folder, "Jar labels", old)
            for f in old:                                      # the old jobs are untouched
                self.assertTrue((f / "job.json").exists() and (f / "cut.svg").exists())
            cards = {c["id"]: c for c in library.list_jobs(td)}
            self.assertEqual(len(cards), 3)
            card = cards["2026-12-28-jar-labels"]
            self.assertEqual((card["page_count"], card["name"]), (2, "Jar labels"))
            self.assertEqual([p["title"] for p in card["pages"]], ["Jar labels 1", "Jar labels 2"])
            self.assertEqual(card["paper"], "labels-2x-half-letter")
            self.assertEqual([p["stickers"] for p in card["pages"]], [8, 2])
            from pnc import svgjob
            for n, f in enumerate(old, 1):
                ref = library.resolve(folder, f"page-{n}")
                same = library.resolve(f)
                self.assertEqual(Path(ref.svg).read_text(), Path(same.svg).read_text())
                self.assertEqual(Path(ref.pdf).read_bytes(), Path(same.pdf).read_bytes())
                self.assertEqual(len(svgjob.load_svg(ref.svg, labels="2x-half-letter").marks), 4)
            with self.assertRaisesRegex(ValueError, "already has pages"):
                J.combine_jobs(Path(td) / "again", "x", [folder])

    def test_cli_styles_and_combine(self):
        from stickers.__main__ import main
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(main(["jars", *self.ITEMS, "--styles", "classic,pill", "--jobs-dir", td,
                                   "--date", "2026-12-28", "--slug", "multi"]), 0)
            self.assertEqual(library.list_jobs(td)[0]["page_count"], 2)
            self.assertEqual(main(["jars", *self.ITEMS, "--jobs-dir", td, "--date", "2026-12-28",
                                   "--slug", "single"]), 0)
            self.assertEqual(main(["combine", "2026-12-28-single", "--name", "One", "--slug", "wrapped",
                                   "--jobs-dir", td, "--date", "2026-12-28"]), 0)
            self.assertEqual({c["id"]: c["page_count"] for c in library.list_jobs(td)},
                             {"2026-12-28-multi": 2, "2026-12-28-single": 1, "2026-12-28-wrapped": 1})


if __name__ == "__main__":
    unittest.main()
