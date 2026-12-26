#!/usr/bin/env python3
"""Screenshots of the vevor-pnc page on the demo library, for PRs and docs.

    uv run --no-project --with playwright python scripts/pnc-screenshots.py OUT_DIR

Simulated cutter only, and a fake printer runner: nothing is sent to the
cutter or the printer.  Config and state go to a temporary folder.
"""

import json
import os
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LPOPTIONS = ("MediaType/Media Type: *Stationery PhotographicHighGloss Photographic PhotographicSemiGloss "
             "PhotographicGlossy PhotographicMatte StationeryLetterhead Envelope StationeryCoated\n")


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
    cfg["sim_fake"] = "rot=1.5,dx=20,dy=15,mx=1.006,mskew=0.004"
    sess = Session(cfg, None)
    printer = server.Printer(cfg, runner=fake_runner, spawner=lambda cmd: None)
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

        def shot(name, full=True, wait=1500):
            page.wait_for_timeout(wait)
            page.screenshot(path=str(out / name), full_page=full)
            print("wrote", out / name)

        page.goto(base + "/")
        page.wait_for_selector(".jobcard img")
        page.locator(".jobcard [data-a=print]").first.click()
        shot("01-library.png")

        post("/api/load-job", {"id": "2026-12-25-pnc-demo-4-marks"})
        post("/api/connect", {"backend": "sim"})
        post("/api/confirm-directions")
        page.goto(base + "/")
        shot("02-registration-choose.png")

        post("/api/mode", {"mode": "quick"})
        for n in (1, 4):
            put(n)
            post("/api/mark", {"n": n})
        post("/api/goto-predicted", {"n": 2})
        shot("03-registration-quick.png")

        post("/api/mode", {"mode": "full"})
        for n in (2, 3):
            put(n)
            post("/api/mark", {"n": n})
        shot("04-registration-full-saved.png")

        post("/api/clear-mark", {"n": 3})
        put(3, (2.4, 0))
        post("/api/mark", {"n": 3})
        shot("05-registration-full-refused.png")

        post("/api/clear-mark", {"n": 3})
        put(3)
        post("/api/mark", {"n": 3})
        post("/api/drift", {"passes": 5})
        sess.wait(10)
        shot("06-drift-test.png")
        b.close()
    httpd.shutdown()
    sess.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "screenshots/pnc-v2")
