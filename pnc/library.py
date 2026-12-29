"""The job library (~/Stickers/jobs, or $VEVOR_JOBS_DIR), opening a job's
folder, and printing its PDF.

One folder per job, <YYYY-MM-DD>-<slug>/, holding job.json, print.pdf,
cut.svg and preview.png (the format the sticker-sheet maker writes).

A job may also hold several pages (variants, e.g. one sheet per style):
job.json `pages: [{id, title, description, group, group_title, cut, print, print_page, preview,
paper, stickers, steps, marks_in}]`.  Every key of a page overrides the same
key of the job; files are named relative to the job folder
(pages/<id>/cut.svg), or `print_page` picks one page of a shared PDF.  A job
without `pages` is one page and works as it always did.  An optional `group`
(+ `group_title`) puts pages in a group (one letter's sheets): the page picks a
group first, then a page of it; pages without it show all together.

Commands are run through an injectable runner, so the tests build the `lp`
command without running it.
"""

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import papers

BUILTIN_DIR = Path(__file__).parent / "builtin"
BUILTIN_PREFIX = "builtin-"
BUILTIN_ORDER = ("calibrate-size", "test-square-100mm")
DEFAULT_PRINTER = "EPSON_ET_4850_Series"
QUALITIES = ("High", "Normal")
DEFAULT_MEDIA = "Stationery"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
OPTION_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class LibraryError(ValueError):
    pass


def jobs_dir():
    d = os.environ.get("VEVOR_JOBS_DIR")
    return Path(d).expanduser() if d else Path.home() / "Stickers" / "jobs"


@dataclass
class JobRef:
    svg: str
    pdf: str = None
    folder: str = None
    preview: str = None
    meta: dict = field(default_factory=dict)   # job.json with the chosen page merged in
    page: str = None                           # id of the chosen page (None: job has no pages)
    page_title: str = None
    pdf_page: int = 1                          # 1-based page of `pdf` to print
    pdf_duplex: str = None                     # front + back (guides) PDF, printed on both sides
    duplex: str = None                         # the edge it is made for: long | short


def _read_meta(folder):
    p = Path(folder) / "job.json"
    if not p.exists():
        return None
    try:
        with open(p) as fh:
            meta = json.load(fh)
    except (OSError, ValueError) as e:
        raise LibraryError(f"{p}: {e}")
    if not isinstance(meta, dict):
        raise LibraryError(f"{p}: not a JSON object")
    return meta


def _in_folder(folder, name, default):
    """A file named in job.json, kept inside the job folder."""
    name = name or default
    p = (Path(folder) / name).resolve()
    if Path(folder).resolve() not in p.parents:
        raise LibraryError(f"job.json names {name!r}, which is outside the job folder")
    return p


DUPLEX_EDGES = ("long", "short")


def _duplex_of(folder, meta):
    """(print_duplex path or None, edge or None) of a merged page meta: a job written with the guides
    on the back has print_duplex (front + back PDF) and duplex (long | short)."""
    name = meta.get("print_duplex")
    if not name:
        return None, None
    p = _in_folder(folder, name, "print-duplex.pdf")
    if not p.exists():
        return None, None
    edge = meta.get("duplex") if meta.get("duplex") in DUPLEX_EDGES else "long"
    return p, edge


def pages_of(meta):
    """job.json -> its pages [dict, ...] (validated), or [] for a one-page job."""
    pages = (meta or {}).get("pages")
    if pages is None:
        return []
    if not isinstance(pages, list) or not pages:
        raise LibraryError("job.json: pages must be a non-empty list")
    seen = set()
    for pg in pages:
        if not isinstance(pg, dict):
            raise LibraryError("job.json: each page must be an object")
        pid = pg.get("id")
        if not isinstance(pid, str) or not NAME_RE.match(pid):
            raise LibraryError(f"job.json: bad page id {pid!r}")
        if pid in seen:
            raise LibraryError(f"job.json: page id {pid!r} is used twice")
        seen.add(pid)
        for key in ("group", "group_title"):
            if pg.get(key) is not None and not isinstance(pg[key], str):
                raise LibraryError(f"job.json: page {pid!r}: {key} must be text")
        n = pg.get("print_page")
        if n is not None and not (isinstance(n, int) and not isinstance(n, bool) and n >= 1):
            raise LibraryError(f"job.json: page {pid!r}: print_page must be a whole number from 1")
    return pages


def page_meta(meta, page=None):
    """The job's meta with one page merged over it: (merged, page id or None).
    page None picks the first page.  Unknown page ids are an error."""
    meta = meta or {}
    pages = pages_of(meta)
    if not pages:
        if page not in (None, ""):
            raise LibraryError(f"this job has no pages (asked for {page!r})")
        return meta, None
    pg = next((x for x in pages if x["id"] == page), None) if page not in (None, "") else pages[0]
    if pg is None:
        raise LibraryError(f"no page {page!r} in this job (pages: {', '.join(x['id'] for x in pages)})")
    merged = {k: v for k, v in meta.items() if k != "pages"}
    merged.update({k: v for k, v in pg.items() if k != "id"})
    merged["page_id"] = pg["id"]
    return merged, pg["id"]


def resolve(path, page=None):
    """A job folder (with job.json, or with cut.svg), or an SVG file -> JobRef.
    For a job with pages, `page` picks one (default: the first)."""
    from .session import find_pdf
    p = Path(path).expanduser()
    if p.is_dir():
        full = _read_meta(p) or {}
        meta, pid = page_meta(full, page)
        svg = _in_folder(p, meta.get("cut"), "cut.svg")
        if not svg.exists():
            raise LibraryError(f"{p}: no {svg.name}")
        pdf = _in_folder(p, meta.get("print"), "print.pdf")
        prev = _in_folder(p, meta.get("preview"), "preview.png")
        dup, edge = _duplex_of(p, meta)
        return JobRef(str(svg), str(pdf) if pdf.exists() else None, str(p),
                      str(prev) if prev.exists() else None, meta, pid,
                      meta.get("title") if pid else None, int(meta.get("print_page") or 1),
                      str(dup) if dup else None, edge)
    if not p.exists():
        raise LibraryError(f"{p}: not found")
    folder = p.parent if (p.parent / "job.json").exists() else None
    meta = (_read_meta(folder) or {}) if folder else {}
    pdf = find_pdf(p)
    if folder and not pdf:
        cand = _in_folder(folder, meta.get("print"), "print.pdf")
        pdf = str(cand) if cand.exists() else None
    return JobRef(str(p), pdf, str(folder) if folder else None, None, meta)


def _entry(d, job_id):
    """One library card, or None if the folder is not a job."""
    entry = {"id": job_id, "path": str(d), "name": d.name, "created": None, "stickers": None,
             "labels": None, "paper": None, "paper_label": None, "kind": None, "description": "",
             "steps": [], "notes": "", "has_preview": False, "has_print": False, "has_cut": False,
             "has_instructions": False, "marks": None, "pages": [], "page_count": 1, "builtin": job_id.startswith(BUILTIN_PREFIX),
             "error": None}
    try:
        meta = _read_meta(d)
        if meta is None and not (d / "cut.svg").exists():
            return None
        full = meta or {}
        meta, _ = page_meta(full)            # a job with pages: the first page fills the card
        paper = papers.paper_of(meta)
        steps = meta.get("steps")
        entry.update(created=meta.get("created"),
                     stickers=meta.get("stickers"), labels=meta.get("labels"), paper=paper,
                     paper_label=papers.PAPERS[paper]["label"] if paper else None,
                     kind=meta.get("kind"), notes=meta.get("notes") or "",
                     name=str(full.get("name") or d.name),
                     description=str(full.get("description") or full.get("notes") or ""),
                     steps=[str(s) for s in steps] if isinstance(steps, list) else [],
                     marks=len(meta["marks_in"]) if isinstance(meta.get("marks_in"), list) else None)
        entry["has_preview"] = _in_folder(d, meta.get("preview"), "preview.png").exists()
        entry["has_print"] = _in_folder(d, meta.get("print"), "print.pdf").exists()
        entry["has_cut"] = _in_folder(d, meta.get("cut"), "cut.svg").exists()
        entry["has_instructions"] = _in_folder(d, meta.get("instructions"), "instructions.pdf").exists()
        entry["duplex"] = _duplex_of(d, meta)[1]
        state = read_state(d)
        entry["state_writable"] = state_writable(d)
        entry.update(_state_of(state, None))
        pages = pages_of(full)
        if pages:
            entry["pages"] = [_page_entry(d, full, pg["id"], state) for pg in pages]
            entry["page_count"] = len(pages)
            entry["stickers"] = sum(x["stickers"] or 0 for x in entry["pages"]) or None
    except LibraryError as e:
        entry["error"] = str(e)
    if not entry["created"]:
        # No date in job.json: the folder name's date, else its mtime.
        m = re.match(r"(\d{4}-\d{2}-\d{2})", d.name)
        entry["created"] = m.group(1) if m else _iso_mtime(d)
    return entry


def _page_entry(d, full, pid, state=None):
    """One page of a job as the page picker shows it."""
    m, _ = page_meta(full, pid)
    paper = papers.paper_of(m)
    steps = m.get("steps")
    group = m.get("group")
    return {"id": pid, "title": str(m.get("title") or pid), "description": str(m.get("description") or ""),
            "duplex": _duplex_of(d, m)[1], **_state_of(state or {}, pid),
            "group": str(group) if group else None,
            "group_title": str(m.get("group_title") or group) if group else None,
            "paper": paper, "paper_label": papers.PAPERS[paper]["label"] if paper else None,
            "stickers": m.get("stickers"), "print_page": int(m.get("print_page") or 1),
            "steps": [str(x) for x in steps] if isinstance(steps, list) else [],
            "marks": len(m["marks_in"]) if isinstance(m.get("marks_in"), list) else None,
            "has_preview": _in_folder(d, m.get("preview"), "preview.png").exists(),
            "has_print": _in_folder(d, m.get("print"), "print.pdf").exists(),
            "has_cut": _in_folder(d, m.get("cut"), "cut.svg").exists()}


def list_jobs(root=None):
    """Job folders, newest first: [{id, name, created, paper, description, ...}]."""
    root = Path(root) if root else jobs_dir()
    out = []
    if not root.is_dir():
        return out
    for d in root.iterdir():
        if not d.is_dir() or not NAME_RE.match(d.name):
            continue
        entry = _entry(d, d.name)
        if entry:
            out.append(entry)
    out.sort(key=lambda e: (str(e["created"]), e["id"]), reverse=True)
    return out


def list_builtin():
    """The projects shipped with the tool (calibrate size, test square)."""
    out = []
    for name in BUILTIN_ORDER:
        d = BUILTIN_DIR / name
        if d.is_dir():
            e = _entry(d, BUILTIN_PREFIX + name)
            if e:
                out.append(e)
    return out


def job_entry(job_id):
    """The library card of one job (for the project page)."""
    d = job_folder(job_id)
    e = _entry(d, job_id)
    if e is None:
        raise LibraryError(f"{d}: not a job folder")
    return e


def instructions_pdf(folder):
    meta = _read_meta(folder) or {}
    p = _in_folder(folder, meta.get("instructions"), "instructions.pdf")
    return str(p) if p.exists() else None


def _iso_mtime(p):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime))


def job_folder(job_id, root=None):
    """Library id (a folder name) -> folder path; no path tricks allowed."""
    if not isinstance(job_id, str) or not NAME_RE.match(job_id):
        raise LibraryError(f"bad job id {job_id!r}")
    if job_id.startswith(BUILTIN_PREFIX) and job_id[len(BUILTIN_PREFIX):] in BUILTIN_ORDER:
        return BUILTIN_DIR / job_id[len(BUILTIN_PREFIX):]
    root = Path(root) if root else jobs_dir()
    d = root / job_id
    if not d.is_dir():
        raise LibraryError(f"no job {job_id!r} in {root}")
    return d


# ---------------------------------------------------------------- printed / cut state

STATE_FILE = "pnc-state.json"
STATE_KEYS = ("printed", "cut")
JOB_KEY = "_job"                     # the state key of a job without pages
REPO_ROOT = Path(__file__).resolve().parents[1]


def state_writable(folder):
    """The state lives in the job folder; never in the repo (built-in projects, demo jobs)."""
    try:
        f = Path(folder).resolve()
    except OSError:
        return False
    return f != REPO_ROOT and REPO_ROOT not in f.parents


def read_state(folder):
    """<job>/pnc-state.json -> {"pages": {page id or "_job": {"printed": ISO time, "cut": ISO time}}}.
    A missing or broken file is an empty state."""
    try:
        with open(Path(folder) / STATE_FILE) as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return {"pages": {}}
    if not isinstance(st, dict) or not isinstance(st.get("pages"), dict):
        return {"pages": {}}
    return st


def _state_of(state, pid):
    rec = (state.get("pages") or {}).get(pid or JOB_KEY) or {}
    return {k: rec.get(k) if isinstance(rec.get(k), str) else None for k in STATE_KEYS}


def set_state(folder, page_ids, key, when):
    """Mark pages printed or cut (`when`: an ISO time) or not (`when` None).  page_ids: page ids, or
    [None] for a job without pages.  Unknown page ids are an error.  Written atomically."""
    if key not in STATE_KEYS:
        raise LibraryError(f"state must be one of {', '.join(STATE_KEYS)}")
    folder = Path(folder)
    if not state_writable(folder):
        raise LibraryError("this project is part of the tool: its printed/cut state is not kept")
    full = _read_meta(folder) or {}
    known = {pg["id"] for pg in pages_of(full)}
    st = read_state(folder)
    for pid in page_ids:
        if known and pid not in known:
            raise LibraryError(f"no page {pid!r} in this job")
        if not known and pid not in (None, ""):
            raise LibraryError(f"this job has no pages (asked for {pid!r})")
        rec = st["pages"].setdefault(pid or JOB_KEY, {})
        if when:
            rec[key] = when
        else:
            rec.pop(key, None)
    st["pages"] = {k: v for k, v in st["pages"].items() if v}
    tmp = folder / (STATE_FILE + ".tmp")
    with open(tmp, "w") as fh:
        json.dump(st, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, folder / STATE_FILE)
    return st


def now_iso():
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ---------------------------------------------------------------- print plans

SCOPES = ("page", "group", "unprinted", "all")


def print_plan(folder, scope="page", page=None):
    """What a Print button prints, in order: {"scope", "group", "group_title", "pages": [page entries],
    "batches": [{"paper", "paper_label", "pages": [ids], "sheets"}], "duplex"}.

    page: the picked page (scope page; scope group takes its group).  unprinted: every page without a
    printed date.  Pages are batched by paper, in the order each paper first appears (faces on 80 lb,
    then walls on 100 lb), keeping the page order inside a batch: one lp job per batch, with a pause
    between batches to load the other paper."""
    if scope not in SCOPES:
        raise LibraryError(f"scope must be one of {', '.join(SCOPES)}")
    folder = Path(folder)
    full = _read_meta(folder) or {}
    state = read_state(folder)
    pages = pages_of(full)
    if not pages:
        entries = [dict(_one_page_entry(folder, full, state), id=None)]
        group = None
    else:
        entries = [_page_entry(folder, full, pg["id"], state) for pg in pages]
        cur = next((e for e in entries if e["id"] == page), None) if page not in (None, "") else entries[0]
        if cur is None:
            raise LibraryError(f"no page {page!r} in this job")
        group = cur["group"] if scope == "group" else None
        if scope == "page":
            entries = [cur]
        elif scope == "group":
            entries = [e for e in entries if e["group"] == cur["group"]] if cur["group"] else [cur]
        elif scope == "unprinted":
            entries = [e for e in entries if not e["printed"]]
    entries = [e for e in entries if e["has_print"]]
    batches = []
    for e in entries:
        b = next((b for b in batches if b["paper"] == e["paper"]), None)
        if b is None:
            b = {"paper": e["paper"], "paper_label": e["paper_label"], "pages": [], "sheets": 0}
            batches.append(b)
        b["pages"].append(e["id"])
        b["sheets"] += 1
    group_title = next((e["group_title"] for e in entries if e.get("group") == group), None) if group else None
    edges = {e["duplex"] for e in entries}
    return {"scope": scope, "group": group, "group_title": group_title, "pages": entries, "batches": batches,
            "duplex": edges.pop() if len(edges) == 1 else None, "sheets": len(entries)}


def _one_page_entry(d, meta, state):
    paper = papers.paper_of(meta)
    return {"title": str(meta.get("name") or d.name), "group": None, "group_title": None,
            "paper": paper, "paper_label": papers.PAPERS[paper]["label"] if paper else None,
            "has_print": _in_folder(d, meta.get("print"), "print.pdf").exists(),
            "duplex": _duplex_of(d, meta)[1], **_state_of(state, None)}


def print_runs(folder, page_ids, side="duplex", edge=None):
    """The lp runs for these pages, in order: [{"files": [pdf, ...], "pages": [n, ...] or None,
    "sides": CUPS sides value or None, "page_ids": [...]}].

    side "duplex": a page with a print-duplex.pdf prints it on both sides (`edge` overrides the edge the
    job was made for: the switch for a printer that turns the sheet the other way); "front": the
    front-only print.pdf.  Pages of one shared PDF (print_page) go as one run with a page list;
    whole files in a row with the same sides go as one run of several files (one lp job)."""
    if side not in ("duplex", "front"):
        raise LibraryError("side must be duplex or front")
    if edge is not None and edge not in DUPLEX_EDGES:
        raise LibraryError("duplex edge must be long or short")
    folder = Path(folder)
    items = []
    for pid in page_ids:
        ref = resolve(folder, pid)
        if side == "duplex" and ref.pdf_duplex:
            items.append((ref.pdf_duplex, None, "two-sided-" + (edge or ref.duplex) + "-edge", pid))
        elif ref.pdf:
            # a page range only for a page of a shared PDF (print_page); a page's own PDF prints whole
            items.append((ref.pdf, ref.pdf_page if ref.page and ref.meta.get("print_page") else None, None, pid))
        else:
            raise LibraryError(f"page {pid!r} has no print PDF" if pid else "this job has no print PDF")
    runs = []
    for pdf, n, sides, pid in items:
        last = runs[-1] if runs else None
        if last and last["sides"] == sides:
            if n is None and last["pages"] is None:
                last["files"].append(pdf)
                last["page_ids"].append(pid)
                continue
            if n is not None and last["pages"] is not None and last["files"] == [pdf]:
                last["pages"].append(n)
                last["page_ids"].append(pid)
                continue
        runs.append({"files": [pdf], "pages": None if n is None else [n], "sides": sides, "page_ids": [pid]})
    return runs


# ---------------------------------------------------------------- commands

def default_runner(cmd, timeout=30):
    """Run a command and capture its output: (returncode, stdout, stderr)."""
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def default_spawner(cmd):
    """Start a command and don't wait (xdg-open)."""
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def open_folder(folder, spawner=None):
    folder = Path(folder)
    if not folder.is_dir():
        raise LibraryError(f"{folder}: not a folder")
    cmd = ["xdg-open", str(folder)]
    try:
        (spawner or default_spawner)(cmd)
    except OSError as e:
        raise LibraryError(f"xdg-open failed: {e}")
    return cmd


def parse_media_types(lpoptions_out):
    """`lpoptions -p P -l` output -> (all MediaType choices, the default)."""
    for line in lpoptions_out.splitlines():
        key, _, choices = line.partition(":")
        if key.split("/")[0].strip() == "MediaType":
            vals = choices.split()
            default = next((v[1:] for v in vals if v.startswith("*")), None)
            return [v.lstrip("*") for v in vals], default
    return [], None


def media_choices(printer, runner=None):
    """Stationery plus the matte/glossy photo types the printer lists."""
    try:
        code, out, _ = (runner or default_runner)(["lpoptions", "-p", printer, "-l"])
    except (OSError, subprocess.SubprocessError):
        return [DEFAULT_MEDIA]
    if code != 0:
        return [DEFAULT_MEDIA]
    vals, _ = parse_media_types(out)
    photo = [v for v in vals if re.search(r"photo|matte|gloss", v, re.I)]
    return [DEFAULT_MEDIA] + [v for v in photo if v != DEFAULT_MEDIA]


SIDES = ("one-sided", "two-sided-long-edge", "two-sided-short-edge")


def print_command(pdf, printer=DEFAULT_PRINTER, quality="High", media=DEFAULT_MEDIA, copies=1,
                  page=None, sides=None):
    """The `lp` command for a label sheet: letter, actual size, colour.
    pdf: one file or a list (one lp job of several documents, printed in order).
    page: print only this (1-based) page of the PDF, or a list of pages.
    sides: two-sided-long-edge / two-sided-short-edge for a duplex PDF (front, back)."""
    if quality not in QUALITIES:
        raise LibraryError(f"quality must be one of {', '.join(QUALITIES)}")
    if not OPTION_RE.match(str(media)):
        raise LibraryError(f"bad media type {media!r}")
    if not OPTION_RE.match(str(printer)):
        raise LibraryError(f"bad printer name {printer!r}")
    try:
        copies = int(copies)
    except (TypeError, ValueError):
        raise LibraryError("copies must be a number")
    if not 1 <= copies <= 10:
        raise LibraryError("copies must be 1-10")
    only = []
    if page is not None:
        pages = page if isinstance(page, (list, tuple)) else [page]
        for n in pages:
            if not isinstance(n, int) or isinstance(n, bool) or n < 1:
                raise LibraryError("page must be a whole number from 1")
        if not pages:
            raise LibraryError("no page to print")
        only = ["-o", "page-ranges=" + ",".join(str(n) for n in pages)]
    two = []
    if sides is not None:
        if sides not in SIDES:
            raise LibraryError(f"sides must be one of {', '.join(SIDES)}")
        two = ["-o", f"sides={sides}"]
    files = [str(p) for p in (pdf if isinstance(pdf, (list, tuple)) else [pdf])]
    if not files:
        raise LibraryError("nothing to print")
    return ["lp", "-d", printer, "-n", str(copies),
            "-o", "PageSize=Letter", "-o", "print-scaling=none",
            "-o", f"cupsPrintQuality={quality}", "-o", "ColorModel=RGB",
            "-o", f"MediaType={media}", *only, *two, *files]


JOB_ID_RE = re.compile(r"request id is (\S+)")


def print_pdf(pdf, printer=DEFAULT_PRINTER, quality="High", media=DEFAULT_MEDIA, copies=1,
              runner=None, allowed_media=None, page=None, sides=None):
    """Send the PDF (or a list of PDFs, one job) to the printer.  Returns {"job_id", "command",
    "output"}; raises LibraryError with lp's message on failure."""
    for f in (pdf if isinstance(pdf, (list, tuple)) else [pdf]):
        if not Path(f).is_file():
            raise LibraryError(f"{f}: no print PDF")
    if allowed_media is not None and media not in allowed_media:
        raise LibraryError(f"media type {media!r} is not one of {', '.join(allowed_media)}")
    cmd = print_command(pdf, printer, quality, media, copies, page, sides)
    try:
        code, out, err = (runner or default_runner)(cmd)
    except (OSError, subprocess.SubprocessError) as e:
        raise LibraryError(f"lp failed: {e}")
    if code != 0:
        raise LibraryError(f"lp failed ({code}): {(err or out).strip()}")
    m = JOB_ID_RE.search(out or "")
    return {"job_id": m.group(1) if m else None, "command": cmd, "output": (out or "").strip()}
