#!/usr/bin/env python3
"""390 px phone screenshots of the Corners calibration flow (no crosshairs: the sheet's corners are points 1-4).

    uv run --no-project --with playwright --with pillow --with numpy \
        python scripts/pnc-corners-screenshots.py OUT_DIR

Makes the three-piece photo job (placeholder pictures, drawn here) in a temporary jobs folder and walks the flow
with the simulated cutter: nothing reaches a cutter or a printer, the head never goes down.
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
SIZES = [(4, 5.125), (4, 6.125), (3.5, 5)]


def placeholder(path, w_in, h_in, hue):
    from PIL import Image, ImageDraw
    w, h = round(w_in * 150), round(h_in * 150)
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = ((x * 200 // w + hue) % 256, 80 + y * 120 // h, 170)
    ImageDraw.Draw(im).ellipse([w * .25, h * .3, w * .75, h * .7], outline="white", width=6)
    im.save(path)
    return path


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp()
    jobs = Path(tmp) / "jobs"
    pieces = [{"file": str(placeholder(Path(tmp) / f"p{i}.png", w, h, i * 60)), "w_in": w, "h_in": h}
              for i, (w, h) in enumerate(SIZES)]
    lay = Path(tmp) / "layout.json"
    lay.write_text(json.dumps({"pieces": pieces}))
    from photos import cli
    cli.main(["--jobs-dir", str(jobs), "--date", "2026-12-31", "--name", "Three photos", "--slug", "three-photos", str(lay)])
    job_id = "2026-12-31-three-photos"
    os.environ["VEVOR_JOBS_DIR"] = str(jobs)
    os.environ["VEVOR_PNC_CONFIG_DIR"] = tmp + "/cfg"
    os.environ["VEVOR_PNC_STATE_DIR"] = tmp + "/state"
    from pnc import config, server
    from pnc.session import Session
    cfg = config.load()
    cfg["sim_fake"] = FAKE
    cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
    config.save(cfg)
    sess = Session(cfg, None, presence=lambda: True)
    httpd = server.make_server(sess, 0, printer=server.Printer(cfg, runner=lambda c: (0, "", ""), spawner=lambda c: None, dry_run=True))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body=None):
        req = urllib.request.Request(base + path, json.dumps(body or {}).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    def put(n, off=(0.0, 0.0)):
        x, y = sess.cutter.true_affine.apply(*sess.job.marks[n - 1])
        post("/api/goto", {"x": x + off[0] * 40, "y": y + off[1] * 40})

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        ph = b.new_page(viewport=PHONE, device_scale_factor=2, is_mobile=True, has_touch=True)

        def flow():
            ph.goto(base + "/?flow=1#/flow")
            ph.wait_for_selector("#vFlow", state="visible")
            ph.locator("#stepper button", has_text="Register").click()
            ph.wait_for_timeout(500)

        def shot(name, sel):
            ph.locator(sel).scroll_into_view_if_needed()
            ph.wait_for_timeout(500)
            ph.screenshot(path=str(out / name))
            print("wrote", out / name)

        post("/api/load-job", {"id": job_id})
        post("/api/connect", {"backend": "sim"})
        post("/api/confirm-directions")
        flow()
        shot("corners-01-choose-mode-390.png", "#btnCorners")
        post("/api/mode", {"mode": "corners"})
        flow()
        shot("corners-02-set-point-1-390.png", "#btnSetMark")
        put(1)
        post("/api/mark", {"n": 1})
        flow()
        shot("corners-03-move-to-expected-point-4-390.png", "#expect4")
        post("/api/goto-expected")
        put(4, (0.8, -0.6))
        post("/api/mark", {"n": 4})
        flow()
        shot("corners-04-points-2-and-3-predicted-390.png", "#marks")
        post("/api/goto-predicted", {"n": 2})
        post("/api/skip-mark", {"n": 2})
        put(3, (0.4, 0.3))
        post("/api/mark", {"n": 3})
        flow()
        shot("corners-05-one-set-one-skipped-390.png", "#marks")
        b.close()
    httpd.shutdown()
    sess.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/img/pnc-corners")
