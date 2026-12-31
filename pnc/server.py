"""Local web page for vevor-pnc: ThreadingHTTPServer on 127.0.0.1.

POSTs must be application/json and the Host header must be localhost (or a
name given with --allow-host, the tailnet name for the phone), and a POST's
Origin must be one of those too, so another web site open in the browser
cannot drive the cutter or the printer.
"""

import json
import re
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config as cfgmod, library, papers, preview
from .session import SessionError
from .usbcutter import CutterError

STATIC = Path(__file__).parent / "static"
PREVIEW_RE = re.compile(r"^/api/library/([^/]+)/preview\.png$")
ENTRY_RE = re.compile(r"^/api/library/([^/]+)$")
INSTR_RE = re.compile(r"^/api/library/([^/]+)/instructions\.(pdf|png)$")


class Printer:
    """Printing and folder opening, with injectable command runners (tests and
    --print-dry-run never run lp)."""

    def __init__(self, cfg, runner=None, spawner=None, dry_run=False):
        self.cfg = cfg
        self.runner = runner
        self.spawner = spawner
        self.dry_run = dry_run
        self._media = None

    @property
    def name(self):
        return self.cfg.get("printer") or library.DEFAULT_PRINTER

    def media(self):
        if self._media is None:
            # lpoptions -l only reads the PPD options; it prints nothing.
            self._media = library.media_choices(self.name, self.runner)
        return self._media

    def print_pdf(self, pdf, quality, media, copies, page=None, sides=None):
        if self.dry_run:
            cmd = library.print_command(pdf, self.name, quality, media, copies, page, sides)
            if media not in self.media():
                raise library.LibraryError(f"media type {media!r} is not one of {', '.join(self.media())}")
            return {"job_id": None, "command": cmd, "output": "dry run: lp not run", "dry_run": True}
        return library.print_pdf(pdf, self.name, quality, media, copies, runner=self.runner,
                                 allowed_media=self.media(), page=page, sides=sides)

    def open_folder(self, folder):
        return library.open_folder(folder, self.spawner)


LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def host_allowed(host, extra=()):
    """host: a Host header or URL netloc (name[:port], [v6]:port).  True for
    localhost and for the names in extra (case ignored)."""
    if not host:
        return False
    try:
        name = urllib.parse.urlsplit("//" + host).hostname
    except ValueError:
        return False
    if not name:
        return False
    return name.lower() in LOCAL_HOSTS or name.lower() in {h.lower() for h in extra}


def make_handler(sess, printer, allowed_hosts=()):
    page_cache = {}
    allowed = tuple(h.strip().lower() for h in allowed_hosts if h and h.strip())

    def folder_for(b):
        """{"id": library folder name} or {"current": true} -> job folder."""
        if b.get("current"):
            if not sess.job_folder:
                raise SessionError("this job has no job folder (it was opened from an SVG)")
            return Path(sess.job_folder)
        return library.job_folder(b.get("id"))

    def pdf_for(b):
        """-> (pdf path, 1-based page of it to print: only the chosen page)."""
        if b.get("current"):
            if sess.pdf_path:
                return sess.pdf_path, (sess.pdf_page if sess.page_id else None)
            raise SessionError("this job has no print PDF")
        ref = library.resolve(folder_for(b), b.get("page"))
        if not ref.pdf:
            raise SessionError(f"job {b.get('id')!r} has no print PDF")
        return ref.pdf, (ref.pdf_page if ref.page else None)

    def edge_override():
        e = sess.cfg.get("duplex_edge")
        return e if e in library.DUPLEX_EDGES else None

    def pages_for(b):
        """-> (job folder or None, [page ids]) for a print: an explicit list of pages (one batch of a
        group print), the picked page, or the job loaded for cutting (current)."""
        if b.get("current"):
            if not sess.job_folder:
                return None, None
            try:
                ref = library.resolve(sess.job_folder, sess.page_id)
            except library.LibraryError:
                return None, None
            if ref.pdf != sess.pdf_path:        # a PDF given on the command line: print that one
                return None, None
            return Path(sess.job_folder), [sess.page_id]
        folder = folder_for(b)
        pages = b.get("pages")
        if pages is None:
            return folder, [b.get("page")]
        if not isinstance(pages, list) or not pages or len(pages) > 500 \
                or not all(p is None or isinstance(p, str) for p in pages):
            raise SessionError("pages must be a list of page ids")
        return folder, pages

    def do_print(b):
        """Print a page, or the pages of one batch, as one lp job per run.  side "duplex" (default)
        prints a page's print-duplex.pdf on both sides when it has one; "front" the front only.
        Printing never moves the cutter.  The pages are marked printed after their run (not on a dry
        run)."""
        q, m, c = b.get("quality", "High"), b.get("media", library.DEFAULT_MEDIA), b.get("copies", 1)
        side = b.get("side") or "duplex"
        folder, pages = pages_for(b)
        if folder is None:                      # an SVG opened without a job folder
            pdf, page = pdf_for(b)
            res = printer.print_pdf(pdf, q, m, c, page=page)
            sess._log("print", pdf=pdf, page=page, command=res["command"], job_id=res["job_id"],
                      dry_run=res.get("dry_run", False))
            return {"print": dict(res, commands=[res["command"]])}
        runs = library.print_runs(folder, pages, side, edge_override())
        results, marked = [], []
        for r in runs:
            res = printer.print_pdf(r["files"], q, m, c, page=r["pages"], sides=r["sides"])
            results.append(res)
            sess._log("print", pdf=r["files"], page=r["pages"], sides=r["sides"], pages=r["page_ids"],
                      command=res["command"], job_id=res["job_id"], dry_run=res.get("dry_run", False))
            if not res.get("dry_run") and library.state_writable(folder):
                library.set_state(folder, r["page_ids"], "printed", library.now_iso())
                marked += r["page_ids"]
        dry = any(r.get("dry_run") for r in results)
        ids = [r["job_id"] for r in results if r.get("job_id")]
        return {"print": {"job_id": ", ".join(ids) or None, "command": results[0]["command"],
                          "commands": [r["command"] for r in results], "dry_run": dry,
                          "output": "\n".join(r.get("output") or "" for r in results),
                          "duplex": any(r["sides"] for r in runs), "marked": marked}}

    def do_plan(b):
        folder = folder_for(b)
        plan = library.print_plan(folder, b.get("scope", "page"), b.get("page"))
        plan["edge"] = (edge_override() or plan["duplex"]) if plan["duplex"] else None
        return {"plan": plan}

    def do_page_state(b):
        key = b.get("key")
        folder = folder_for(b)
        library.set_state(folder, [b.get("page")], key, library.now_iso() if b.get("value") else None)
        sess._log("page-state", folder=str(folder), page=b.get("page"), key=key, value=bool(b.get("value")))
        return {"page_state": library.read_state(folder)}

    def do_duplex_edge(b):
        e = b.get("edge")
        if e not in (None, "") + library.DUPLEX_EDGES:
            raise SessionError("edge must be long, short or empty (the job's)")
        sess.cfg["duplex_edge"] = e or None
        cfgmod.save(sess.cfg)
        sess._log("duplex-edge", edge=e or None)
        return {}

    def do_open(b):
        cmd = printer.open_folder(folder_for(b))
        return {"opened": cmd[-1]}

    class Handler(BaseHTTPRequestHandler):
        server_version = "vevor-pnc"

        def log_message(self, fmt, *args):   # quiet
            pass

        def _host_ok(self, post=False):
            """The Host header must name this machine (localhost) or one of
            the --allow-host names (the tailnet name: `tailscale serve`
            proxies the phone's requests to 127.0.0.1 with that Host).  A POST
            with an Origin header must come from one of those names too."""
            if not host_allowed(self.headers.get("Host"), allowed):
                return False
            origin = self.headers.get("Origin")
            if post and origin:
                return host_allowed(urllib.parse.urlparse(origin).netloc, allowed)
            return True

        def _send(self, code, body, ctype="application/json"):
            if isinstance(body, (dict, list)) or body is None:
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            path, _, query = self.path.partition("?")
            qs = urllib.parse.parse_qs(query)
            if path in ("/", "/index.html"):
                return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/state":
                return self._send(200, sess.state())
            if path == "/api/job":
                return self._send(200, sess.job_geometry())
            if path == "/api/library":
                return self._send(200, {"dir": str(library.jobs_dir()), "jobs": library.list_jobs(),
                                        "builtin": library.list_builtin(), "papers": papers.PAPERS,
                                        "printer": printer.name, "media": printer.media(),
                                        "qualities": list(library.QUALITIES), "dry_run": printer.dry_run})
            m = ENTRY_RE.match(path)
            if m:
                try:
                    return self._send(200, library.job_entry(m.group(1)))
                except library.LibraryError as e:
                    return self._send(404, {"error": str(e)})
            m = INSTR_RE.match(path)
            if m:
                try:
                    pdf = library.instructions_pdf(library.job_folder(m.group(1)))
                except library.LibraryError as e:
                    return self._send(404, {"error": str(e)})
                if not pdf:
                    return self._send(404, {"error": "no instructions.pdf"})
                if m.group(2) == "pdf":
                    return self._send(200, Path(pdf).read_bytes(), "application/pdf")
                key = "instr:" + pdf
                if key not in page_cache:
                    try:
                        page_cache[key] = preview.pdf_page(pdf, 80, "png")
                    except (RuntimeError, OSError) as e:
                        return self._send(500, {"error": str(e)})
                if page_cache[key] is None:
                    return self._send(404, {"error": "pdftoppm not installed"})
                return self._send(200, page_cache[key], "image/png")
            m = PREVIEW_RE.match(path)
            if m:
                try:
                    ref = library.resolve(library.job_folder(m.group(1)), (qs.get("page") or [None])[0])
                except library.LibraryError as e:
                    return self._send(404, {"error": str(e)})
                if not ref.preview:
                    return self._send(404, {"error": "no preview"})
                return self._send(200, Path(ref.preview).read_bytes(), "image/png")
            if path == "/api/page.png":
                if not sess.pdf_path:
                    return self._send(404, {"error": "no PDF"})
                key = f"{sess.pdf_path}#{sess.pdf_page}"
                if key not in page_cache:
                    try:
                        page_cache[key] = preview.pdf_page(sess.pdf_path, 100, "png", sess.pdf_page)
                    except (RuntimeError, OSError) as e:
                        return self._send(500, {"error": str(e)})
                if page_cache[key] is None:
                    return self._send(404, {"error": "pdftoppm not installed"})
                return self._send(200, page_cache[key], "image/png")
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok(post=True):
                return self._send(403, {"error": "bad host"})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._send(415, {"error": "send application/json"})
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad JSON"})
            path = self.path.split("?")[0]
            route = ROUTES.get(path)
            if route is None:
                return self._send(404, {"error": "not found"})
            try:
                extra = route(body)
            except (SessionError, CutterError, library.LibraryError, ValueError, KeyError, TypeError) as e:
                st = sess.state()
                st["error"] = str(e)
                return self._send(400, st)
            if path in ("/api/reload", "/api/load-job", "/api/vinyl-open"):
                for k in [k for k in page_cache if not k.startswith("instr:")]:
                    del page_cache[k]
            st = sess.state()
            if isinstance(extra, dict):
                st.update(extra)
            return self._send(200, st)

    def n(b):
        return int(b["n"])

    ROUTES = {
        "/api/connect": lambda b: sess.connect(b.get("backend", "usb")),
        "/api/disconnect": lambda b: sess.disconnect(),
        "/api/jog": lambda b: sess.jog(float(b.get("right_mm", 0)), float(b.get("up_mm", 0))),
        "/api/goto": lambda b: sess.goto(float(b["x"]), float(b["y"])),
        "/api/goto-page": lambda b: sess.goto_page(float(b["x_mm"]), float(b["y_mm"])),
        "/api/go-near": lambda b: sess.go_near(n(b)),
        "/api/goto-mark": lambda b: sess.goto_mark(n(b)),
        "/api/goto-predicted": lambda b: sess.goto_predicted(n(b)),
        "/api/origin": lambda b: sess.go_origin(),
        "/api/check-corner": lambda b: sess.check_corner(),
        "/api/mode": lambda b: sess.set_mode(b["mode"]),
        "/api/mark": lambda b: sess.set_mark(n(b)),
        "/api/clear-mark": lambda b: sess.clear_mark(n(b)),
        "/api/skip-mark": lambda b: sess.skip_mark(n(b)),
        "/api/poke": lambda b: sess.poke(bool(b.get("confirm"))),
        "/api/cut": lambda b: sess.cut(bool(b.get("confirm")), bool(b.get("pen_test")),
                                       expect=b.get("expect")),
        "/api/drift": lambda b: sess.drift_test(int(b.get("passes", sess.cfg.get("drift_passes", 5))),
                                                bool(b.get("pen_cross")), bool(b.get("confirm"))),
        "/api/drift-result": lambda b: sess.drift_result(b["result"], b.get("note", "")),
        "/api/stop": lambda b: sess.stop(),
        "/api/reload": lambda b: sess.reload(),
        "/api/load-job": lambda b: sess.load(str(library.job_folder(b["id"])), job_id=b["id"],
                                             page=b.get("page")),
        "/api/vinyl-open": lambda b: sess.load_upload(b.get("name"), b.get("svg")),
        "/api/vinyl": lambda b: sess.set_vinyl(
            scale=b.get("scale"), width_mm=b.get("width_mm"), offset_mm=b.get("offset_mm"),
            weed_box=b.get("weed_box"), weed_margin_mm=b.get("weed_margin_mm"), mirror=b.get("mirror")),
        "/api/true-size-refine": lambda b: sess.refine_true_size(
            float(b["width_mm"]), float(b["height_mm"]),
            float(b["diag_tlbr_mm"]) if b.get("diag_tlbr_mm") not in (None, "") else None,
            float(b["diag_trbl_mm"]) if b.get("diag_trbl_mm") not in (None, "") else None),
        "/api/open-folder": do_open,
        "/api/print": do_print,
        "/api/print-plan": do_plan,
        "/api/page-state": do_page_state,
        "/api/duplex-edge": do_duplex_edge,
        "/api/goto-expected": lambda b: sess.goto_expected(n(b) if "n" in b else 4),
        "/api/flip": lambda b: sess.flip(b["axis"]),
        "/api/swap-axes": lambda b: sess.swap_axes(),
        "/api/confirm-directions": lambda b: sess.confirm_directions(),
        "/api/resume": lambda b: sess.resume(),
        "/api/forget-resume": lambda b: sess.forget_resume(),
    }
    return Handler


def make_server(sess, port, host="127.0.0.1", printer=None, allowed_hosts=()):
    """Always 127.0.0.1 in use: the phone reaches it only through
    `tailscale serve` (tailnet only), never directly."""
    printer = printer or Printer(sess.cfg)
    return ThreadingHTTPServer((host, port), make_handler(sess, printer, allowed_hosts))


def serve(sess, port, open_browser=True, print_dry_run=False, allowed_hosts=()):
    httpd = make_server(sess, port, printer=Printer(sess.cfg, dry_run=print_dry_run),
                        allowed_hosts=allowed_hosts)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"vevor-pnc: open {url}", flush=True)
    for h in allowed_hosts:
        print(f"also answers as {h} (through tailscale serve)", flush=True)
    print(f"job library: {library.jobs_dir()}", flush=True)
    print("Ctrl+C to quit.", flush=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping", file=sys.stderr)
    finally:
        httpd.server_close()
        sess.close()
    return 0
