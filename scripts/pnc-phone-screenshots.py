#!/usr/bin/env python3
"""390 px phone screenshots of vevor-pnc on the demo library, for PRs and docs.

    uv run --no-project --with playwright --with pillow --with numpy --with opencv-python-headless python scripts/pnc-phone-screenshots.py OUT_DIR

Simulated cutter only, the USB presence check is faked (no device is looked
at or opened), and printing is a dry run: nothing reaches the cutter or the
printer.  Config and state go to a temporary folder; the library is
test-svg/jobs (made-up demo jobs) plus the built-in projects.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FAKE = "rot=1.5,dx=20,dy=15,mx=1.006,my=0.992,mskew=0.004"
PHONE = {"width": 390, "height": 844}


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp()
    # the demo library: test-svg/jobs plus a made-up multi-page project (3 label styles)
    jobs = Path(tmp) / "jobs"
    shutil.copytree(ROOT / "test-svg" / "jobs", jobs)
    from stickers import jarlabels
    jarlabels.make_project(["Lentils:lentil", "Chickpeas:chickpea", "Black Beans:bean", "White Rice:rice",
                            "Oats:oat", "Quinoa:quinoa", "Flour:flour", "Sugar:sugar"],
                           ["classic", "pill", "chamfer"], "Pantry labels", "pantry-labels", jobs,
                           "2026-12-28", log=lambda *_: None)
    os.environ["VEVOR_JOBS_DIR"] = str(jobs)
    os.environ["VEVOR_PNC_CONFIG_DIR"] = tmp + "/cfg"
    os.environ["VEVOR_PNC_STATE_DIR"] = tmp + "/state"
    from pnc import config, server
    from pnc.session import Session
    cfg = config.load()
    cfg["sim_fake"] = FAKE
    usb = {"present": False}
    sess = Session(cfg, None, presence=lambda: usb["present"])
    printer = server.Printer(cfg, runner=lambda cmd: (0, "MediaType/Media Type: *Stationery\n", ""),
                             spawner=lambda cmd: None, dry_run=True)
    httpd = server.make_server(sess, 0, printer=printer)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body=None):
        req = urllib.request.Request(base + path, json.dumps(body or {}).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            return json.load(e)

    def put(n):
        x, y = sess.cutter.true_affine.apply(*sess.job.marks[n - 1])
        post("/api/goto", {"x": x, "y": y})

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        ph = b.new_page(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True)
        desk = b.new_page(viewport={"width": 1280, "height": 900})

        def shot(name, pg=None, full=True, wait=1200):
            pg = pg or ph
            pg.wait_for_timeout(wait)
            pg.screenshot(path=str(out / name), full_page=full)
            print("wrote", out / name)

        def step(pg, name):
            pg.locator("#stepper button", has_text=name).click()

        # library: no cutter plugged in -> the banner
        ph.goto(base + "/#/")
        ph.wait_for_selector(".jobcard img")
        shot("01-library-390.png")
        # a multi-page project: its library card, then the page picker (page 2 picked)
        ph.locator(".jobcard", has_text="Pantry labels").scroll_into_view_if_needed()
        shot("09-library-multipage-card-390.png", full=False, wait=300)
        ph.goto(base + "/#/project/2026-12-28-pantry-labels")
        ph.wait_for_selector(".pagebtn")
        ph.locator(".pagebtn", has_text="Pill").click()
        ph.wait_for_timeout(500)
        ph.locator("#pPagesCard").scroll_into_view_if_needed()
        shot("10-page-picker-390.png", full=True, wait=500)
        # a job page
        ph.goto(base + "/#/project/2026-12-25-pnc-demo-4-marks")
        ph.wait_for_selector("#pName:not(:empty)")
        shot("02-job-390.png")
        # the guided flow: plugged in, not connected yet
        usb["present"] = True
        ph.click("#btnCutProj")
        ph.wait_for_selector("#vFlow", state="visible")
        step(ph, "Connect")
        shot("03-flow-connect-390.png")
        post("/api/connect", {"backend": "sim"})
        post("/api/confirm-directions")
        step(ph, "Register")
        post("/api/mode", {"mode": "quick"})
        put(1)
        post("/api/mark", {"n": 1})
        shot("04-flow-register-390.png")
        # cut step before the registration is complete: Cut is off, the page says why
        step(ph, "Cut")
        shot("05-flow-cut-not-registered-390.png", full=False)
        put(4)
        post("/api/mark", {"n": 4})
        ph.wait_for_timeout(900)
        ph.click("#btnCut")
        ph.wait_for_selector("#dlg[open]")
        shot("06-cut-confirm-390.png", full=False)
        ph.click("#dlgCancel")
        # cutting: hold the first line so the stop bar can be photographed
        gate = threading.Event()
        real = sess._send

        def gated(text):
            gate.wait(10)
            return real(text)
        sess._send = gated
        post("/api/cut", {"confirm": True, "expect": sess.cut_key()})
        ph.goto(base + "/#/")
        shot("07-cutting-stop-bar-library-390.png", full=False, wait=1500)
        desk.goto(base + "/#/flow")
        desk.wait_for_selector("#vFlow", state="visible")
        step(desk, "Cut")
        shot("08-desktop-cutting-1280.png", desk, full=False, wait=1500)
        post("/api/stop")
        gate.set()
        sess.wait(10)
        sess._send = real
        b.close()
    httpd.shutdown()
    sess.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/img/pnc-phone")
