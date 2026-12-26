#!/usr/bin/env python3
"""Screenshots of the vevor-pnc page on the demo library, for PRs and docs.

    uv run --no-project --with playwright python scripts/pnc-screenshots.py OUT_DIR

Simulated cutter only, and a fake printer runner: nothing is sent to the
cutter or the printer.  Config and state go to a temporary folder; the
library is test-svg/jobs (made-up demo jobs) plus the built-in projects.
"""

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LPOPTIONS = ("MediaType/Media Type: *Stationery PhotographicHighGloss Photographic PhotographicSemiGloss "
             "PhotographicGlossy PhotographicMatte StationeryLetterhead Envelope StationeryCoated\n")
FAKE = "rot=1.5,dx=20,dy=15,mx=1.006,my=0.992,mskew=0.004"


def fake_runner(cmd):
    if cmd[0] == "lpoptions":
        return 0, LPOPTIONS, ""
    return 0, "request id is EPSON_ET_4850_Series-12 (1 file(s))\n", ""


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp()
    os.environ["VEVOR_JOBS_DIR"] = str(ROOT / "test-svg" / "jobs")
    os.environ["VEVOR_PNC_CONFIG_DIR"] = tmp + "/cfg"
    os.environ["VEVOR_PNC_STATE_DIR"] = tmp + "/state"
    from pnc import config, server
    from pnc.session import Session
    cfg = config.load()
    cfg["sim_fake"] = FAKE
    sess = Session(cfg, None)
    printer = server.Printer(cfg, runner=fake_runner, spawner=lambda cmd: None, dry_run=True)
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

    def put(n, off=(0, 0)):
        x, y = sess.cutter.true_affine.apply(*sess.job.marks[n - 1])
        post("/api/goto", {"x": x + off[0] * 40, "y": y + off[1] * 40})

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1320, "height": 1000})
        phone = b.new_page(viewport={"width": 384, "height": 800})

        def shot(name, pg=None, wait=1200):
            pg = pg or page
            pg.wait_for_timeout(wait)
            pg.screenshot(path=str(out / name), full_page=True)
            print("wrote", out / name)

        def step(name):
            page.locator("#stepper button", has_text=name).click()

        # library and a project page
        page.goto(base + "/#/")
        page.wait_for_selector(".jobcard img")
        shot("01-library.png")
        phone.goto(base + "/#/")
        phone.wait_for_selector(".jobcard img")
        shot("01-library-phone.png", phone)
        page.goto(base + "/#/project/2026-12-25-pnc-demo-4-marks")
        page.wait_for_selector("#pName:not(:empty)")
        page.click("#btnPrint")
        shot("02-project.png")

        # the guided flow of a printed job
        page.click("#btnCutProj")
        page.wait_for_selector("#vFlow", state="visible")
        shot("03-flow-1-load.png")
        step("Connect")
        post("/api/connect", {"backend": "sim"})
        shot("04-flow-2-connect.png")
        step("Arrows")
        shot("05-flow-3-arrows.png")
        post("/api/confirm-directions")
        step("Register")
        post("/api/mode", {"mode": "quick"})
        put(1)
        post("/api/mark", {"n": 1})
        put(4, (0.6, -0.4))
        shot("06-flow-4-register.png")
        phone.goto(base + "/#/flow")
        phone.locator("#stepper button", has_text="Register").click()
        shot("06-flow-4-register-phone.png", phone)
        put(4)
        post("/api/mark", {"n": 4})
        post("/api/drift", {"passes": 5})
        sess.wait(10)
        step("Drift")
        shot("07-flow-5-drift.png")
        post("/api/drift-result", {"result": "still"})
        step("Pen")
        shot("08-flow-6-pen.png")
        step("Cut")
        post("/api/cut", {"confirm": True})
        sess.wait(10)
        shot("09-flow-7-cut.png")

        # vinyl
        post("/api/load-job", {"id": "2026-12-24-pnc-demo-vinyl-star"})
        post("/api/vinyl", {"weed_box": True, "offset_mm": [15, 10]})
        page.goto(base + "/#/vinyl")
        page.wait_for_selector("#vinylMain", state="visible")
        shot("10-vinyl.png")
        page.click("#btnVinylNext")
        step("Cut")
        shot("11-vinyl-flow-cut.png")

        # calibrate size: the project page, full registration, the result
        page.goto(base + "/#/project/builtin-calibrate-size")
        page.wait_for_selector("#pName:not(:empty)")
        shot("12-calibrate-size-project.png")
        post("/api/load-job", {"id": "builtin-calibrate-size"})
        post("/api/mode", {"mode": "full"})
        for n in (1, 2, 3, 4):
            put(n)
            post("/api/mark", {"n": n})
        page.goto(base + "/#/flow")
        step("Register")
        shot("13-calibrate-size-registered.png")
        page.goto(base + "/#/project/builtin-calibrate-size")
        page.wait_for_selector("#pName:not(:empty)")
        page.click("#pRuler summary")
        shot("14-calibrate-size-saved.png")
        b.close()
    httpd.shutdown()
    sess.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "screenshots/pnc-v3")
