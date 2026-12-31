"""Corners calibration: a sheet with no crosshairs, the sheet's own corners are points 1-4.  Set point 1,
Move to expected point 4 (from the sheet size), set 4; then points 2 and 3 are predicted: Go to, fine tune
and set, or Skip (taken from the model).  Simulated cutter only; the head never goes down."""

import json
import threading
import unittest
import urllib.request

import pnc_fixtures as fx
from pnc import affine, server
from pnc import config as cfgmod
from pnc.session import SessionError
from test_pnc_v2 import Env, put

CORNERS = [(0.0, 0.0), (8.5, 0.0), (0.0, 11.0), (8.5, 11.0)]


def corners_svg():
    return fx.letter4_svg(comment_centres=CORNERS, crosshairs=CORNERS)


class CornersTest(unittest.TestCase):
    def setUp(self):
        self.env = Env(svg_text=corners_svg(), fake="rot=1.5,dx=20,dy=15")
        self.env.cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
        self.s = self.env.session()
        self.s.connect("sim")
        self.s.confirm_directions()
        self.s.set_mode("corners")

    def tearDown(self):
        self.s.close()
        self.env.close()

    def err_mm(self, n):
        """How far the head is from the true printed point n (machine mm)."""
        x, y = self.s.cutter.true_affine.apply(*self.s.job.marks[n - 1])
        return ((self.s.position[0] - x) ** 2 + (self.s.position[1] - y) ** 2) ** 0.5 / 40

    def points_1_4(self):
        put(self.s, 1)
        self.s.set_mark(1)
        self.s.goto_expected()
        put(self.s, 4, (0.8, -0.6))                 # fine tuned by a jog of about a millimetre
        self.s.set_mark(4)

    def test_status_flow(self):
        st = self.s.state()
        self.assertEqual(st["required_marks"], [1, 4])
        self.assertEqual(st["optional_marks"], [2, 3])
        self.assertEqual(st["mark_status"], ["pending"] * 4)
        with self.assertRaisesRegex(SessionError, "points 1 and 4 first"):
            self.s.set_mark(2)
        put(self.s, 1)
        self.s.set_mark(1)
        self.assertEqual(self.s.state()["mark_status"], ["set", "pending", "pending", "expected"])
        self.s.goto_expected()
        put(self.s, 4, (0.8, -0.6))
        self.s.set_mark(4)
        self.assertEqual(self.s.state()["mark_status"], ["set", "predicted", "predicted", "set"])
        self.assertTrue(self.s.registration_complete())

    def test_expected_point_4_comes_from_the_sheet_size(self):
        put(self.s, 1)
        self.s.set_mark(1)
        e = self.s.state()["expected_mark4"]
        self.assertAlmostEqual(e["down_mm"], 11 * 25.4, 0)
        self.assertAlmostEqual(e["right_mm"], 8.5 * 25.4, 0)
        self.s.goto_expected()
        self.assertLess(self.err_mm(4), 12)         # the fake machine is rotated 1.5 degrees: a few mm off, then jog

    def test_go_to_predicted_points_2_and_3(self):
        self.points_1_4()
        for n in (2, 3):
            self.s.goto_predicted(n)
            self.assertLess(self.err_mm(n), 1.5, f"point {n}")

    def test_skip_takes_the_points_from_the_model(self):
        self.points_1_4()
        before = self.s.transform().to_dict()
        self.s.skip_mark(2)
        self.s.skip_mark(3)
        st = self.s.state()
        self.assertEqual(st["mark_status"], ["set", "skipped", "skipped", "set"])
        self.assertEqual(st["skipped_marks"], [2, 3])
        self.assertEqual(self.s.transform().to_dict(), before)
        # rigid rectangle through 1 and 4: the same as the Quick (two-point) fit
        q = affine.quick_fit(self.s.job.marks[0], self.s.job.marks[3], self.s.marks_units[0], self.s.marks_units[3],
                             *cfgmod.page_vectors(self.env.cfg), self.s.calibration())
        self.assertEqual(q.to_dict(), before)
        self.assertTrue(any("skipped" in w for w in st["metrics"]["warnings"]))
        self.assertTrue(self.s.registration_complete())

    def test_setting_point_2_or_3_refits(self):
        self.points_1_4()
        before = self.s.transform().to_dict()
        self.s.goto_predicted(2)
        put(self.s, 2, (0.5, 0.5))                  # fine tuned onto the true spot
        self.s.set_mark(2)
        self.assertEqual(self.s.state()["mark_status"][1], "set")
        self.assertNotEqual(self.s.transform().to_dict(), before)
        put(self.s, 3)
        self.s.set_mark(3)
        m = self.s.metrics()
        self.assertEqual(len(m["residuals_mm"]), 4)
        self.assertTrue(all(r is not None for r in m["residuals_mm"]))
        self.assertEqual(m["refusals"], [])

    def test_clear_and_mode_change_forget_the_skips(self):
        self.points_1_4()
        self.s.skip_mark(2)
        self.s.clear_mark(2)
        self.assertEqual(self.s.state()["skipped_marks"], [])
        self.s.skip_mark(3)
        self.s.set_mode("quick")
        self.assertEqual(self.s.state()["skipped_marks"], [])
        self.assertEqual(self.s.state()["optional_marks"], [])

    def test_only_points_2_and_3_skip_and_only_in_corners(self):
        self.points_1_4()
        for n in (1, 4):
            with self.assertRaisesRegex(SessionError, "only points 2 and 3"):
                self.s.skip_mark(n)
        self.s.set_mode("quick")
        with self.assertRaisesRegex(SessionError, "only points 2 and 3"):
            self.s.skip_mark(2)

    def test_cut_needs_points_1_and_4_but_not_2_and_3(self):
        put(self.s, 1)
        self.s.set_mark(1)
        self.assertFalse(self.s.registration_complete())
        with self.assertRaisesRegex(SessionError, "register first"):
            self.s.cut(confirm=True)
        put(self.s, 4)
        self.s.set_mark(4)
        self.assertTrue(self.s.registration_complete())      # 2 and 3 untouched: predicted

    def test_the_head_never_goes_down_while_calibrating(self):
        self.points_1_4()
        self.s.goto_predicted(2)
        self.s.skip_mark(2)
        self.s.goto_predicted(3)
        put(self.s, 3)
        self.s.set_mark(3)
        text = self.s.cutter.text()
        self.assertTrue(text)
        self.assertNotIn("PD", text)

    def test_a_new_job_starts_clean(self):
        self.points_1_4()
        self.s.skip_mark(2)
        self.s.load(str(self.env.job), job_id="2026-12-25-four")
        self.assertEqual(self.s.state()["skipped_marks"], [])
        self.assertEqual(self.s.state()["mark_status"], [])


class CornersServerTest(unittest.TestCase):
    def test_skip_route(self):
        env = Env(svg_text=corners_svg(), fake="rot=1.5,dx=20,dy=15")
        s = env.session()
        httpd = server.make_server(s, 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        def post(path, body):
            r = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(r) as resp:
                    return resp.status
            except urllib.error.HTTPError as e:
                with e:
                    return e.code
        try:
            s.connect("sim")
            s.confirm_directions()
            s.set_mode("corners")
            put(s, 1)
            s.set_mark(1)
            put(s, 4)
            s.set_mark(4)
            self.assertEqual(post("/api/skip-mark", {"n": 3}), 200)
            self.assertEqual(s.state()["skipped_marks"], [3])
            self.assertEqual(post("/api/skip-mark", {"n": 1}), 400)
            self.assertEqual(post("/api/mode", {"mode": "corners"}), 200)
        finally:
            httpd.shutdown()
            httpd.server_close()
            s.close()
            env.close()


if __name__ == "__main__":
    unittest.main()
