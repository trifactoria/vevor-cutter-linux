import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy  # noqa: F401
    from PIL import Image  # noqa: F401
except ImportError as e:
    raise unittest.SkipTest(f"photos tests need numpy and Pillow: {e}")

from photos import cli
from photos import job as J
from photos import pack as PK
from pnc import svgjob
from stickers import layout as L
from tests.test_photos import make_image

THREE = [{"w_in": 4, "h_in": 5.125}, {"w_in": 4, "h_in": 6.125}, {"w_in": 3.5, "h_in": 5}]


class PackerTests(unittest.TestCase):
    def test_subtract_keeps_maximal_rectangles(self):
        free = PK.subtract([(0, 0, 10, 10)], (4, 4, 6, 6))
        self.assertEqual(sorted(free), sorted([(0, 0, 4, 10), (6, 0, 10, 10), (0, 0, 10, 4), (0, 6, 10, 10)]))

    def test_packs_a_perfect_fit(self):
        items = [(i, 5, 5, True) for i in range(4)]
        placed, left, free = PK.pack(items, (0, 0, 10, 10))
        self.assertEqual((len(placed), left, free), (4, [], []))

    def test_rotation_when_needed(self):
        placed, left, _ = PK.pack([("a", 6, 2, True), ("b", 2, 6, True), ("c", 4, 4, True)], (0, 0, 8, 8))
        self.assertEqual(left, [])
        placed, left, _ = PK.pack([("a", 6, 2, False), ("b", 6, 2, False), ("c", 6, 2, False), ("d", 6, 2, False)],
                                  (0, 0, 8, 6))
        self.assertEqual(len(left), 1)          # 8 wide: only one 6-wide piece per row, three rows of 2 in 6

    def test_keep_order_is_respected(self):
        items = [("small", 1, 1, False), ("big", 8, 8, False)]
        placed, left, _ = PK.pack(items, (0, 0, 8, 8), keep_order=True)
        self.assertEqual(left, ["big"])         # the small one went first and took the room
        placed, left, _ = PK.pack(items, (0, 0, 8, 8), keep_order=False)
        self.assertEqual(left, ["small"])       # reordered: the big one first, the better total

    def test_no_overlaps_random(self):
        import random
        rng = random.Random(3)
        for _ in range(20):
            items = [(i, rng.uniform(1, 4), rng.uniform(1, 4), True) for i in range(8)]
            placed, left, free = PK.pack(items, (0, 0, 10, 10), obstacles=[(4, 4, 6, 6)])
            rects = [r for r, _ in placed.values()] + [(4, 4, 6, 6)]
            for i, a in enumerate(rects):
                self.assertTrue(a[0] >= -1e-6 and a[1] >= -1e-6 and a[2] <= 10 + 1e-6 and a[3] <= 10 + 1e-6)
                for b in rects[i + 1:]:
                    self.assertFalse(PK._inter(a, b), (a, b))
            for f in free:
                for r in rects:
                    self.assertFalse(PK._inter(f, r))

    def test_frames_that_fit(self):
        out = PK.frames_that_fit([(0, 0, 4.2, 6.2)])
        names = {f["frame"]: f["count"] for f in out}
        self.assertEqual(names["4x6"], 1)
        self.assertNotIn("5x7", names)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def layout(self, pieces, **extra):
        f = self.t / "layout.json"
        f.write_text(json.dumps({"paper": "letter", "pieces": pieces, **extra}))
        return str(f)

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(list(args))
        return rc, out.getvalue()

    def plan(self, pieces, *args, **extra):
        rc, out = self.run_main("--plan", self.layout(pieces, **extra), *args)
        self.assertEqual(rc, 0)
        return json.loads(out)

    def test_three_photos_fit_with_corners(self):
        self.assertEqual(self.plan(THREE)["test_squares"], [])      # off unless asked
        d = self.plan(THREE, "--test-square", "--closed-cuts")
        self.assertTrue(d["fits_all"])
        self.assertEqual(d["not_fitted"], [])
        self.assertEqual(d["registration"], "corners")
        self.assertEqual(len(d["placements"]), 3)
        self.assertFalse(any(p["rotated"] for p in d["placements"]))
        self.assertEqual(len(d["test_squares"]), 1)
        # inside the margin, none overlapping
        for p in d["placements"]:
            self.assertGreaterEqual(p["x_in"], 0.15 - 1e-9)
            self.assertLessEqual(p["x_in"] + p["placed_w_in"], 8.5 - 0.15 + 1e-9)
            self.assertLessEqual(p["y_in"] + p["placed_h_in"], 11 - 0.15 + 1e-9)

    def test_crosshairs_need_the_margins(self):
        d = self.plan([dict(p, rotate=False) for p in THREE], "--registration", "crosshairs")
        self.assertFalse(d["fits_all"])
        self.assertEqual(len(d["not_fitted"]), 1)
        # turning is allowed by default: the layout then fits
        self.assertTrue(self.plan(THREE, "--registration", "crosshairs")["fits_all"])

    def test_plan_writes_no_files(self):
        jobs = self.t / "jobs"
        self.layout(THREE)
        before = set(Path(self.tmp.name).iterdir())
        self.plan(THREE, "--jobs-dir", str(jobs))
        self.assertFalse(jobs.exists())
        self.assertEqual(set(Path(self.tmp.name).iterdir()), before)

    def test_plan_is_json_only(self):
        rc, out = self.run_main("--plan", self.layout(THREE))
        self.assertEqual(rc, 0)
        json.loads(out)

    def test_free_rects_and_frames(self):
        d = self.plan([{"w_in": 4, "h_in": 6}, {"w_in": 4, "h_in": 6}], "--no-test-square")
        self.assertTrue(d["fits_all"])
        self.assertTrue(d["free_rects"])
        frames = {f["frame"] for f in d["could_add"]}
        self.assertIn("2x3", frames)
        self.assertIn("4x4", frames)
        self.assertNotIn("5x7", frames)
        for f in d["free_rects"]:
            self.assertAlmostEqual(f["area_sq_in"], f["w_in"] * f["h_in"], 2)

    def test_not_fitted_reported(self):
        d = self.plan([{"w_in": 8, "h_in": 10}, {"w_in": 4, "h_in": 6}])
        self.assertFalse(d["fits_all"])
        self.assertEqual([n["index"] for n in d["not_fitted"]], [2])

    def test_keep_order_flag(self):
        pcs = [{"w_in": 2, "h_in": 3}, {"w_in": 8, "h_in": 10.7}]
        d = self.plan(pcs, "--no-test-square", "--keep-order")
        self.assertTrue(d["keep_order"])
        self.assertEqual([n["index"] for n in d["not_fitted"]], [2])
        d = self.plan(pcs, "--no-test-square")
        self.assertEqual([n["index"] for n in d["not_fitted"]], [1])

    def test_gap_and_margin_options(self):
        pcs = [{"w_in": 4, "h_in": 6, "rotate": False}, {"w_in": 4, "h_in": 6, "rotate": False}]
        self.assertTrue(self.plan(pcs, "--margin", "0.2", "--gap", "0.1")["fits_all"])
        self.assertFalse(self.plan(pcs, "--margin", "0.3", "--gap", "0.1")["fits_all"])      # 8 + 0.1 + 0.6 > 8.5

    def test_layout_fields(self):
        d = self.plan(THREE, registration="crosshairs", margin_in=0.1, gap_in=0.2, keep_order=True)
        self.assertEqual((d["registration"], d["gap_in"], d["keep_order"]), ("crosshairs", 0.2, True))
        self.assertEqual(d["margin_in"], L.MARGIN_IN)           # crosshairs keep the sticker margins

    def test_custom_sheet(self):
        d = self.plan([{"w_in": 4, "h_in": 6}], "--sheet", "4.4x6.4", "--no-test-square")
        self.assertTrue(d["fits_all"])
        self.assertEqual(d["sheet"], {"w_in": 4.4, "h_in": 6.4})
        rc, _ = self.run_main("--plan", self.layout(THREE), "--sheet", "5x7", "--registration", "crosshairs")
        self.assertEqual(rc, 1)


class CornerJobs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def pic(self, w, h):
        self.n += 1
        return str(make_image(self.t / f"p{self.n}.png", round(w * 200), round(h * 200), hue=self.n * 30))

    def make(self, pieces, *args, **extra):
        pieces = [dict(p, file=p.get("file") or self.pic(p["w_in"], p["h_in"])) for p in pieces]
        f = self.t / "layout.json"
        f.write_text(json.dumps({"paper": "letter", "pieces": pieces, **extra}))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = cli.main(["--jobs-dir", str(self.t / "jobs"), "--date", "2026-01-01", str(f), *args])
        self.assertEqual(rc, 0)
        return self.t / "jobs" / "2026-01-01-photos"

    def test_corner_job_files(self):
        folder = self.make(self.three_pieces())
        meta = json.loads((folder / "job.json").read_text())
        self.assertEqual(meta["registration"], "corners")
        self.assertEqual(meta["marks_in"], [[0, 0], [8.5, 0], [0, 11], [8.5, 11]])
        self.assertEqual(meta["margin_in"], 0.15)
        self.assertTrue(any("Corners" in s for s in meta["steps"]))
        self.assertFalse(any("4 crosshairs" in s for s in meta["steps"]))
        job = svgjob.load_svg((folder / "cut.svg").read_text())
        self.assertEqual([tuple(round(v / 25.4, 3) for v in m) for m in job.marks],
                         [(0, 0), (8.5, 0), (0, 11), (8.5, 11)])
        pdf = (folder / "print.pdf").read_bytes()
        self.assertNotIn(b" l S Q", pdf)                # no crosshair lines printed

    def three_pieces(self):
        return [{"w_in": w, "h_in": h} for w, h in ((4, 5.125), (4, 6.125), (3.5, 5))]

    def test_job_positions_match_the_plan(self):
        pcs = [{"w_in": w, "h_in": h} for w, h in ((4, 5.125), (4, 6.125), (3.5, 5))]
        f = self.t / "plan.json"
        f.write_text(json.dumps({"pieces": pcs}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--plan", str(f)])
        plan = json.loads(out.getvalue())
        folder = self.make(self.three_pieces())
        meta = json.loads((folder / "job.json").read_text())
        got = [(p["x_in"], p["y_in"], p["test_square"]) for p in meta["pieces"]]
        want = [(p["x_in"], p["y_in"], False) for p in plan["placements"]] + [(t["x_in"], t["y_in"], True) for t in plan["test_squares"]]
        self.assertEqual(got, want)

    def test_rotated_piece_is_drawn_rotated(self):
        pcs = [{"w_in": 4, "h_in": 6.125, "x_in": 0.5, "y_in": 0.5, "rotated": True},
               {"w_in": 4, "h_in": 6.125, "x_in": 0.5, "y_in": 4.7, "rotate": False}]
        folder = self.make(pcs, "--no-test-square")
        meta = json.loads((folder / "job.json").read_text())
        self.assertEqual([p["rotated"] for p in meta["pieces"]], [True, False])
        self.assertEqual((meta["pieces"][0]["w_in"], meta["pieces"][0]["h_in"]), (6.125, 4.0))
        pdf = (folder / "print.pdf").read_bytes()
        self.assertIn(b"0 -288.0000 441.0000 0 36.0000 756.0000 cm", pdf)

    def test_margin_is_enforced(self):
        png = self.pic(4, 5)
        with self.assertRaises(J.LayoutError):
            p = J.Piece(png, 4, 5, 0.1, 1)
            J.load_pieces([p])
            J.write_job(self.t / "x", "n", [p])
        p = J.Piece(png, 4, 5, 0.15, 1)
        J.load_pieces([p])
        J.write_job(self.t / "y", "n", [p], setup=J.Setup(margin_in=0.1))
        self.assertTrue((self.t / "y" / "job.json").is_file())

    def test_tight_margin_warns(self):
        folder = self.make(self.three_pieces()[:1], "--margin", "0.05")
        self.assertTrue(any("cannot print" in w for w in json.loads((folder / "job.json").read_text())["warnings"]))

    def test_corners_with_carrier(self):
        folder = self.make(self.three_pieces()[:1], "--carrier", "11x14")
        meta = json.loads((folder / "job.json").read_text())
        self.assertEqual(meta["marks_in"], [[1.25, 1.5], [9.75, 1.5], [1.25, 12.5], [9.75, 12.5]])
        job = svgjob.load_svg((folder / "cut.svg").read_text())
        self.assertAlmostEqual(job.width_mm, 11 * 25.4, 3)
        self.assertFalse(any("4 crosshairs" in s for s in meta["steps"]))

    def test_custom_sheet_job(self):
        pcs = [{"w_in": 4, "h_in": 6.125}]
        folder = self.make(pcs, "--sheet", "5x7", "--no-test-square")
        meta = json.loads((folder / "job.json").read_text())
        self.assertEqual(meta["sheet"], {"w_in": 5.0, "h_in": 7.0})
        self.assertEqual(meta["marks_in"], [[0, 0], [5, 0], [0, 7], [5, 7]])
        job = svgjob.load_svg((folder / "cut.svg").read_text())
        self.assertAlmostEqual(job.width_mm, 5 * 25.4, 3)

    def test_crosshairs_still_available(self):
        folder = self.make(self.three_pieces()[:1], "--registration", "crosshairs")
        meta = json.loads((folder / "job.json").read_text())
        self.assertEqual(meta["registration"], "crosshairs")
        self.assertEqual(meta["marks_in"], [list(m) for m in L.MARKS_IN])
        self.assertIn(b" l S Q", (folder / "print.pdf").read_bytes())


if __name__ == "__main__":
    unittest.main()
