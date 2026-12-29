#!/usr/bin/env python3
"""390 px phone screenshots of the duplex / print-by-group / expected mark 4 features, for PRs and docs.

    uv run --no-project --with playwright --with pillow --with numpy --with opencv-python-headless \
        python scripts/pnc-duplex-screenshots.py OUT_DIR

Builds a "Lucky" 3D letters project with the drawn stand-in pattern (guides on the back) in a temporary
jobs folder, marks a few pages printed and cut, and seeds a made-up mark 4 history.  Simulated cutter
only, the USB presence check is faked, printing is a dry run: nothing reaches the cutter or the printer.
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

FAKE = "rot=1.5,dx=20,dy=15"
PHONE = {"width": 390, "height": 844}


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp()
    jobs = Path(tmp) / "jobs"
    from crafts import letters, pattern as pat
    pic = Path(tmp) / "pattern.png"
    pat.demo_pattern(512).save(pic)
    folder, _ = letters.build_project("Lucky", out_dir=jobs, date="2026-12-29", pattern=str(pic), slug="lucky-letters",
                                      name="3D paper letters: Lucky", dpi=100)
    os.environ["VEVOR_JOBS_DIR"] = str(jobs)
    os.environ["VEVOR_PNC_CONFIG_DIR"] = tmp + "/cfg"
    os.environ["VEVOR_PNC_STATE_DIR"] = tmp + "/state"
    from pnc import config, library, mark4, server
    from pnc.session import Session
    job_id = folder.name
    meta = json.loads((folder / "job.json").read_text())
    ids = [p["id"] for p in meta["pages"]]
    l_pages = [p for p in ids if p.startswith("l-")]
    library.set_state(folder, l_pages, "printed", "2026-12-29T09:12:00")
    library.set_state(folder, l_pages[:2], "cut", "2026-12-29T09:40:00")
    cfg = config.load()
    cfg["sim_fake"] = FAKE
    cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
    config.save(cfg)
    # a made-up history: five earlier sheets on 80 lb cardstock
    hist = mark4.history_path(cfg)
    p41 = (7.27 * 25.4, 9.53 * 25.4)
    for dxu, dyu in ((9590, 7420), (9602, 7411), (9586, 7425), (9597, 7416), (9611, 7409)):
        mark4.record(hist, "cardstock-80lb", p41, (dxu, dyu), mode="quick")
    usb = {"present": True}
    sess = Session(cfg, None, presence=lambda: usb["present"])
    printer = server.Printer(cfg, runner=lambda cmd: (0, "MediaType/Media Type: *Stationery\n", ""),
                             spawner=lambda cmd: None, dry_run=True)
    httpd = server.make_server(sess, 0, printer=printer)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body=None):
        req = urllib.request.Request(base + path, json.dumps(body or {}).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        ph = b.new_page(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True)

        def shot(name, full=False, wait=700, clip=None):
            ph.wait_for_timeout(wait)
            if clip is not None:
                clip.screenshot(path=str(out / name))
            else:
                ph.screenshot(path=str(out / name), full_page=full)
            print("wrote", out / name)

        ph.goto(base + f"/#/project/{job_id}")
        ph.wait_for_selector(".pagebtn")
        ph.locator(".pagebtn").nth(2).click()
        ph.wait_for_timeout(600)
        shot("duplex-01-page-picker-badges-390.png", clip=ph.locator("#pPagesCard"))
        ph.locator("#pActions").scroll_into_view_if_needed()
        shot("duplex-02-print-buttons-390.png", clip=ph.locator("#pActions"))
        ph.click("#btnPrintGroup")
        ph.wait_for_selector("#dlg[open]")
        shot("duplex-03-print-letter-confirm-390.png")
        ph.click("#dlgCancel")
        # the cutting flow: mark 1 set, the head moves to where mark 4 should be
        post("/api/load-job", {"id": job_id, "page": l_pages[0]})
        post("/api/connect", {"backend": "sim"})
        post("/api/confirm-directions")
        post("/api/mode", {"mode": "quick"})
        x, y = sess.cutter.true_affine.apply(*sess.job.marks[0])
        post("/api/goto", {"x": x, "y": y})
        post("/api/mark", {"n": 1})
        ph.goto(base + "/?flow=1#/flow")         # a fresh load: the page reads the loaded job first
        ph.wait_for_selector("#vFlow", state="visible")
        ph.locator("#stepper button", has_text="Register").click()
        ph.wait_for_selector("#expect4", state="visible")
        ph.locator("#expect4").scroll_into_view_if_needed()
        shot("duplex-04-move-to-expected-mark4-390.png")
        b.close()
    httpd.shutdown()
    sess.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/img/pnc-duplex")
