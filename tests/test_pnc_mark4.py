"""'Move to expected mark 4': the head movement from mark 1 to mark 4 is learnt from the last
registrations (median of the last 5 on the same paper, scaled by the intended mark distance), with the
nominal page geometry as the fallback.  The history is in the config folder (a temporary one here).
Simulated cutter only."""

import json
import tempfile
import unittest
from pathlib import Path

import pnc_fixtures as fx
from pnc import mark4
from pnc.session import SessionError
from test_pnc_phone import register
from test_pnc_v2 import Env, put

P41 = (7.27 * 25.4, 9.53 * 25.4)          # mark 4 - mark 1 on the crafts/sticker sheets, page mm


def run(move, paper="cardstock-80lb", delta=P41):
    return {"t": 0, "paper": paper, "page_delta_mm": list(delta), "move_units": list(move)}


class PredictTest(unittest.TestCase):
    def test_no_history_is_the_nominal_geometry(self):
        p = mark4.predict([], "plain", P41, (9681.2, 7386.3))
        self.assertEqual(p, {"move_units": [9681, 7386], "source": "nominal", "runs": 0})

    def test_median_of_the_last_five_on_the_same_paper(self):
        hist = [run((1, 1))] * 3                                         # old runs: not used
        hist += [run((9700, 7400)), run((9710, 7390)), run((9900, 7000)),  # an outlier in the middle
                 run((9705, 7395)), run((9690, 7410))]
        hist += [run((5000, 5000), paper="plain")]                       # another paper: not used
        p = mark4.predict(hist, "cardstock-80lb", P41, (0, 0))
        self.assertEqual(p["source"], "history")
        self.assertEqual(p["runs"], 5)
        self.assertEqual(p["move_units"], [9705, 7395])                   # per-axis median

    def test_other_papers_when_none_on_this_one(self):
        hist = [run((9700, 7400), paper="plain"), run((9720, 7380), paper="labels-2x-half-letter")]
        p = mark4.predict(hist, "cardstock-100lb", P41, (0, 0))
        self.assertEqual((p["source"], p["runs"], p["move_units"]), ("history-any-paper", 2, [9710, 7390]))

    def test_scaled_by_the_ratio_of_the_intended_distances(self):
        hist = [run((10000, 8000), delta=(100.0, 0.0))]
        p = mark4.predict(hist, "cardstock-80lb", (0.0, 150.0), (0, 0))
        self.assertEqual(p["move_units"], [15000, 12000])

    def test_page_components_and_text(self):
        # the default arrows: page right = machine +Y, page down = machine +X (40 units/mm)
        r, d = mark4.page_components((int(7.84 * 25.4 * 40), int(-0.02 * 25.4 * 40)), (0, 1), (1, 0), 40.0)
        self.assertAlmostEqual(d / 25.4, 7.84, 2)
        self.assertAlmostEqual(r / 25.4, -0.02, 2)
        self.assertEqual(mark4.describe(r, d), "7.84 in down, 0.02 in left")

    def test_record_load_replace_and_keep(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "cfg" / mark4.HISTORY_FILE
            e = mark4.record(path, "plain", P41, (9700, 7400), mode="quick", job="j")
            self.assertEqual(len(mark4.load(path)), 1)
            e2 = mark4.record(path, "plain", P41, (9710, 7410), replace=e["t"])
            runs = mark4.load(path)
            self.assertEqual([r["move_units"] for r in runs], [[9710, 7410]])
            self.assertEqual(runs[0]["t"], e2["t"])
            for k in range(mark4.KEEP + 5):
                mark4.record(path, "plain", P41, (k, k))
            self.assertEqual(len(mark4.load(path)), mark4.KEEP)
            path.write_text("{broken")
            self.assertEqual(mark4.load(path), [])
            self.assertEqual(mark4.load(None), [])
            # no config file (a cfg dict without _path): nothing is written
            mark4.record(None, "plain", P41, (1, 1))


class SessionMark4Test(unittest.TestCase):
    def setUp(self):
        self.env = Env(fake="rot=1.5,dx=20,dy=15")
        self.env.cfg["machine_calibration"] = {"ratio": 1.0, "skew": 0.0}
        self.hist = Path(self.env.cfg["_path"]).parent / mark4.HISTORY_FILE

    def tearDown(self):
        self.env.close()

    def session(self):
        s = self.env.session()
        s.connect("sim")
        s.confirm_directions()
        s.set_mode("quick")
        return s

    def true_move(self, s):
        a = s.cutter.true_affine
        p1, p4 = a.apply(*s.job.marks[0]), a.apply(*s.job.marks[3])
        return round(p4[0]) - round(p1[0]), round(p4[1]) - round(p1[1])

    def test_nothing_before_mark_1_and_nominal_without_history(self):
        s = self.session()
        try:
            self.assertIsNone(s.state()["expected_mark4"])
            with self.assertRaisesRegex(SessionError, "mark 1 set in this run"):
                s.goto_expected()
            self.assertEqual(s.cutter.text(), "", "no move before mark 1")
            put(s, 1)
            s.set_mark(1)
            e = s.state()["expected_mark4"]
            self.assertEqual((e["source"], e["runs"]), ("nominal", 0))
            self.assertIn("no history yet", e["text"])
            self.assertAlmostEqual(e["down_mm"], 9.53 * 25.4, 0)
            self.assertAlmostEqual(e["right_mm"], 7.27 * 25.4, 0)
            self.assertIn("9.53 in down, 7.27 in right", e["text"])
            m1 = s.marks_units[0]
            s.goto_expected()
            self.assertEqual(s.position, (m1[0] + e["move_units"][0], m1[1] + e["move_units"][1]))
        finally:
            s.close()

    def test_learns_from_a_registration_and_predicts_the_next_sheet(self):
        s = self.session()
        try:
            register(s, [1, 4])
            true = self.true_move(s)
            self.assertIsNone(s.state()["expected_mark4"], "mark 4 is set: nothing to predict")
        finally:
            s.close()
        runs = json.loads(self.hist.read_text())["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(tuple(runs[0]["move_units"]), true)
        self.assertEqual(runs[0]["paper"], "labels-2x-half-letter")
        self.assertEqual(runs[0]["mode"], "quick")
        # the next sheet: after mark 1, the prediction lands on mark 4 (the fake rotation included)
        s = self.session()
        try:
            put(s, 1)
            s.set_mark(1)
            e = s.state()["expected_mark4"]
            self.assertEqual((e["source"], e["runs"]), ("history", 1))
            self.assertIn("based on the last 1 run on this paper", e["text"])
            s.goto_expected()
            want = s.cutter.true_affine.apply(*s.job.marks[3])
            self.assertLessEqual(abs(s.position[0] - want[0]), 2)
            self.assertLessEqual(abs(s.position[1] - want[1]), 2)
            # fine tune and set: the same sheet's entry is replaced when mark 4 is set again
            put(s, 4)
            s.set_mark(4)
            s.clear_mark(4)
            put(s, 4, (0.1, 0))
            s.set_mark(4)
        finally:
            s.close()
        self.assertEqual(len(json.loads(self.hist.read_text())["runs"]), 2)

    def test_full_mode_records_after_all_marks_and_load_resets(self):
        s = self.session()
        try:
            s.set_mode("full")
            register(s, [1, 4])
            self.assertFalse(self.hist.exists(), "full: not complete until every mark is set")
            register(s, [2, 3])
            self.assertEqual(len(json.loads(self.hist.read_text())["runs"]), 1)
            # loading the job again is a new sheet: mark 1 must be set again before any move
            s.load(str(self.env.job))
            s.set_mode("quick")
            self.assertIsNone(s.expected_mark4())
            with self.assertRaises(SessionError):
                s.goto_expected()
        finally:
            s.close()

    def test_refused_registration_is_not_recorded(self):
        s = self.session()
        try:
            s.set_mode("full")
            register(s, [1, 2, 3])
            put(s, 4, (3.0, 0))                 # 3 mm off: the residual check refuses it
            s.set_mark(4)
            self.assertTrue(s.metrics()["refusals"])
            self.assertFalse(self.hist.exists())
        finally:
            s.close()

    def test_needs_the_arrows_and_respects_the_limits(self):
        s = self.env.session()
        try:
            s.connect("sim")
            s.set_mode("quick")
            put(s, 1)
            s.set_mark(1)
            self.assertIsNone(s.expected_mark4(), "arrows not confirmed")
            s.confirm_directions()
            self.assertIsNotNone(s.expected_mark4())
            s.cfg["max_x_mm"] = 50                  # the allowed area ends before mark 4
            e = s.expected_mark4()
            self.assertFalse(e["in_bounds"])
            before = s.position
            with self.assertRaisesRegex(SessionError, "outside the allowed area"):
                s.goto_expected()
            self.assertEqual(s.position, before)
        finally:
            s.close()

    def test_over_http(self):
        import threading
        import urllib.request
        from pnc import server
        s = self.session()
        httpd = server.make_server(s, 0, printer=server.Printer(s.cfg, runner=lambda c: (0, "", ""),
                                                                spawner=lambda c: None))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{httpd.server_address[1]}"

            def post(path, body):
                req = urllib.request.Request(base + path, json.dumps(body).encode(),
                                             {"Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req) as r:
                        return r.status, json.load(r)
                except urllib.error.HTTPError as e:
                    return e.code, json.load(e)
            code, st = post("/api/goto-expected", {"n": 4})
            self.assertEqual(code, 400)
            put(s, 1)
            s.set_mark(1)
            code, st = post("/api/goto-expected", {"n": 4})
            self.assertEqual(code, 200, st.get("error"))
            self.assertEqual([st["position"]["x"], st["position"]["y"]], st["expected_mark4"]["units"])
            self.assertEqual(post("/api/goto-expected", {"n": 2})[0], 400)
        finally:
            httpd.shutdown()
            httpd.server_close()
            s.close()


if __name__ == "__main__":
    unittest.main()
