"""vevor-stencils: splitting a sheet, islands and ties, clean outlines, the packed job, the portal.
Synthetic pictures only (stencils/synthetic.py and a few drawn here)."""
import contextlib
import io
import json
import math
import re
import tempfile
import unittest
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError as e:
    raise unittest.SkipTest(f"stencil tests need numpy, Pillow and opencv: {e}")

from pnc import papers
from stencils import cli, job as J, split as SP, synthetic, ties as TI
from stickers import perforate as PF

SHEET = synthetic.deco_sheet()


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main(list(argv))
    return rc, out.getvalue(), err.getvalue()


def plate(window_mm=10.0, size_mm=60.0, scale=10, open_channel=False, windows=1):
    """A black square with white window(s); optional channel from the first window to the edge.  px = scale per mm."""
    n = round(size_mm * scale)
    im = Image.new("L", (n, n), 255)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, n - 1, n - 1], fill=0)
    w = window_mm * scale
    for k in range(windows):
        cx = n * (k + 1) / (windows + 1)
        d.rectangle([cx - w / 2, n / 2 - w / 2, cx + w / 2, n / 2 + w / 2], fill=255)
    if open_channel:
        cx = n / (windows + 1)
        d.rectangle([cx - 2 * scale, 0, cx + 2 * scale, n / 2], fill=255)
    return np.asarray(im)


def rasterise(paths, depth, ppm, size):
    """An independent raster of the final paths: 1 = cut out, 0 = film (even-odd by nesting depth)."""
    W, H = round(size[0] * ppm), round(size[1] * ppm)
    img = np.zeros((H, W), np.uint8)
    for i in sorted(range(len(paths)), key=lambda i: depth[i]):
        pts = np.round(np.array(paths[i]) * ppm * 16).astype(np.int32)
        cv2.fillPoly(img, [pts], 1 if depth[i] % 2 == 0 else 0, shift=4)
    return img


def film_islands(st, ppm=10):
    img = rasterise(st.paths, st.depth, ppm, st.size)
    n, _ = cv2.connectedComponents((img == 0).astype(np.uint8), connectivity=4)
    return n - 2                       # the film region itself and the cut-out label 0


def film_width(st, tie, ppm=40):
    """Width of the film across a tie at its centre, mm, measured on the final outlines."""
    img = rasterise(st.paths, st.depth, ppm, st.size)
    dx, dy = tie.x1 - tie.x0, tie.y1 - tie.y0
    n = math.hypot(dx, dy)
    px, py = -dy / n, dx / n
    cx, cy = tie.centre()
    ts = np.arange(-4, 4, 0.01)
    pts = [(cx + px * t, cy + py * t) for t in ts]
    vals = [img[min(img.shape[0] - 1, int(y * ppm)), min(img.shape[1] - 1, int(x * ppm))] for x, y in pts]
    i0 = len(ts) // 2
    if vals[i0] != 0:
        return 0.0
    a = i0
    while a > 0 and vals[a - 1] == 0:
        a -= 1
    b = i0
    while b < len(ts) - 1 and vals[b + 1] == 0:
        b += 1
    return (b - a + 1) * 0.01


class SplitTest(unittest.TestCase):
    def setUp(self):
        self.gray = np.asarray(SHEET)
        self.designs = SP.split_designs(self.gray)

    def test_eight_designs_specks_dropped(self):
        self.assertEqual(len(self.designs), 8)
        self.assertEqual([d.number for d in self.designs], list(range(1, 9)))

    def test_reading_order(self):
        top = [d for d in self.designs if d.number <= 4]
        self.assertTrue(all(b.box[0] > a.box[0] for a, b in zip(top, top[1:])))
        self.assertTrue(all(d.box[1] > 300 for d in self.designs if d.number > 4))

    def test_dot_inside_a_ring_belongs_to_the_ring(self):
        ring = self.designs[1]
        self.assertGreater(ring.w, 250)
        self.assertEqual(len([d for d in self.designs if d.box[0] >= ring.box[0] and d.box[2] <= ring.box[2]
                              and d.box[1] >= ring.box[1] and d.box[3] <= ring.box[3]]), 1)

    def test_merge_distance(self):
        im = Image.new("L", (600, 300), 255)
        d = ImageDraw.Draw(im)
        d.rectangle([50, 100, 150, 200], fill=0)
        d.rectangle([158, 100, 258, 200], fill=0)           # 8 px apart
        d.rectangle([400, 100, 500, 200], fill=0)
        g = np.asarray(im)
        self.assertEqual(len(SP.split_designs(g, merge_px=2)), 3)
        self.assertEqual(len(SP.split_designs(g, merge_px=8)), 2)

    def test_tight_sheet_default_merge_and_range(self):
        # 28 designs (7 x 4) only 10 px apart (the merge grows each side): merge 2, 3 and 4 all find 28
        im = Image.new("L", (1400, 800), 255)
        d = ImageDraw.Draw(im)
        for r in range(4):
            for c in range(7):
                x, y = 20 + c * 199, 20 + r * 199
                d.rectangle([x, y, x + 189, y + 189], fill=0)
                d.rectangle([x + 60, y + 60, x + 129, y + 129], fill=255)
        g = np.asarray(im)
        for m in (None, 2, 3, 4):
            self.assertEqual(len(SP.split_designs(g, merge_px=m)), 28, m)
        self.assertEqual(SP.DEFAULT_MERGE_PX, 3)
        self.assertLess(len(SP.split_designs(g, merge_px=8)), 28)

    def test_contact_sheet_marks_every_design(self):
        c = SP.contact_sheet(self.gray, self.designs)
        self.assertEqual(c.size, SHEET.size)
        self.assertGreater(np.asarray(c)[..., 1].astype(int).sum() - np.asarray(c)[..., 0].astype(int).sum(), 0)


class TieTest(unittest.TestCase):
    def test_closed_window_gets_a_tie_open_one_does_not(self):
        closed = TI.build(plate(), 60)
        self.assertEqual(len(closed.islands), 1)
        self.assertGreaterEqual(len(closed.ties), 1)
        self.assertEqual(film_islands(closed), 0)
        opened = TI.build(plate(open_channel=True), 60)
        self.assertEqual(opened.ties, [])
        self.assertEqual(opened.islands, [])

    def test_tie_count_by_island_size(self):
        def n(win):
            return len(TI.build(plate(win, size_mm=90), 90).ties)
        self.assertEqual(n(4), 1)
        self.assertEqual(n(12), 2)
        self.assertEqual(n(30), 3)

    def test_ties_not_near_corners_and_short(self):
        st = TI.build(plate(12, size_mm=26), 26)          # a 12 mm window, 7 mm of black all round
        self.assertEqual(len(st.ties), 2)
        for t in st.ties:
            self.assertEqual(t.level, 0)
            # the strip leaves the window edge at least 2 mm from the window's corners (window 8..20 mm in mask coordinates: 1 mm of film border)
            x, y = t.x0, t.y0
            along = y if abs(x - 8) < 1 or abs(x - 20) < 1 else x
            self.assertTrue(10.0 <= along <= 18.0, (x, y))
            self.assertLess(math.hypot(t.x1 - t.x0, t.y1 - t.y0), 10.0)

    def test_tie_is_square_to_the_band(self):
        st = TI.build(plate(12, size_mm=60), 60)
        for t in st.ties:
            ang = abs(math.degrees(math.atan2(t.y1 - t.y0, t.x1 - t.x0))) % 90
            self.assertTrue(ang < 8 or ang > 82, ang)

    def test_every_design_ends_without_islands(self):
        g = np.asarray(SHEET)
        for d in SP.split_designs(g):
            st = TI.build(J.crop_design(g, d), 80)
            self.assertEqual(film_islands(st), 0, f"design {d.number}")
            self.assertFalse([i for i in st.islands if i.unresolved], d.number)

    def test_existing_white_lines_are_not_ties(self):
        # design 3 (ziggurat) has one door open to the outside: it is not an island
        g = np.asarray(SHEET)
        d = SP.split_designs(g)[2]
        st = TI.build(J.crop_design(g, d), 80)
        self.assertEqual(len(st.islands), 6)                  # the six windows only

    def test_tie_widths_on_the_final_outlines(self):
        img = J.tie_test_image()
        for w in (0.4, 0.6, 0.8, 1.0, 1.5, 2.0):
            st = TI.build(img, 40, w, ties_per_island=2)
            self.assertEqual(len(st.ties), 2)
            for t in st.ties:
                got = film_width(st, t)
                self.assertLess(abs(got - w), 0.1, (w, got))

    def test_tie_mm_default_is_one(self):
        self.assertEqual(J.DEFAULT_TIE_MM, 1.0)
        st = TI.build(plate(), 60)
        self.assertEqual({t.width for t in st.ties}, {1.0})
        self.assertAlmostEqual(film_width(st, st.ties[0]), 1.0, delta=0.12)

    def test_tiny_island_is_cut_out_with_a_warning(self):
        st = TI.build(plate(window_mm=1.2), 60, tie_mm=1.0)
        self.assertEqual(st.ties, [])
        self.assertTrue(any("too small" in w for w in st.warnings))
        self.assertEqual(film_islands(st), 0)

    def test_nested_island_ties_chain_outwards(self):
        im = Image.new("L", (800, 800), 255)
        d = ImageDraw.Draw(im)
        for i, (r, c) in enumerate(((380, 0), (300, 255), (210, 0), (130, 255))):
            d.rectangle([400 - r, 400 - r, 400 + r, 400 + r], fill=c)
        st = TI.build(np.asarray(im), 80)
        self.assertEqual(len(st.islands), 2)
        self.assertEqual(film_islands(st), 0)

    def test_invert_swaps_what_is_cut(self):
        im = Image.new("L", (400, 400), 255)
        ImageDraw.Draw(im).ellipse([40, 40, 360, 360], fill=0)
        g = np.asarray(im)
        plain = TI.build(g, 40)
        self.assertEqual((len(plain.paths), plain.ties), (1, []))
        inv = TI.build(g, 40, invert=True)
        self.assertGreaterEqual(len(inv.ties), 1)              # the disc is film inside a cut-out ring
        self.assertEqual(film_islands(inv), 0)
        # the disc is film now: the point at its centre is film, a point in the ring is cut out
        img = rasterise(inv.paths, inv.depth, 10, inv.size)
        cx, cy = inv.size[0] / 2, inv.size[1] / 2
        self.assertEqual(img[int(cy * 10), int(cx * 10)], 0)


class OutlineTest(unittest.TestCase):
    def test_circle_within_a_tenth_of_a_mm(self):
        im = Image.new("L", (800, 800), 255)
        ImageDraw.Draw(im).ellipse([0, 0, 799, 799], fill=0)
        st = TI.build(np.asarray(im), 40)
        self.assertEqual(len(st.paths), 1)
        pts = np.array(st.paths[0])
        c = (st.size[0] / 2, st.size[1] / 2)
        r = np.hypot(pts[:, 0] - c[0], pts[:, 1] - c[1])
        self.assertLess(abs(r - 20).max(), 0.1)

    def test_square_corners_are_kept(self):
        im = Image.new("L", (600, 600), 255)
        ImageDraw.Draw(im).rectangle([0, 0, 599, 599], fill=0)
        st = TI.build(np.asarray(im), 30)
        pts = np.array(st.paths[0])
        x0, y0, x1, y1 = pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()
        for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            self.assertLess(np.hypot(pts[:, 0] - cx, pts[:, 1] - cy).min(), 0.1)
        self.assertAlmostEqual(x1 - x0, 30, delta=0.15)

    def test_specks_are_dropped(self):
        im = Image.new("L", (600, 600), 255)
        d = ImageDraw.Draw(im)
        d.rectangle([100, 100, 500, 500], fill=0)
        d.point([(50, 50), (51, 50)], fill=0)
        st = TI.build(np.asarray(im), 60)
        self.assertEqual(len(st.paths), 1)


class PaperTest(unittest.TestCase):
    def test_stencil_film_is_not_backed_and_not_perforated(self):
        info = papers.info("stencil-film")
        self.assertFalse(info["backed"])
        self.assertIs(info["perforate"], False)
        self.assertFalse(info["print"])
        self.assertFalse(PF.wants_perforation("stencil-film"))
        self.assertTrue(PF.wants_perforation("stencil-film", True))      # an explicit force still wins
        self.assertFalse(PF.wants_perforation("stencil-film", False))

    def test_the_other_papers_are_unchanged(self):
        for p in ("plain", "cardstock-65lb", "photo-glossy", "photo-glossy-carrier", "cardstock-100lb"):
            self.assertTrue(PF.wants_perforation(p), p)
        for p in ("vinyl", "labels-2x-half-letter"):
            self.assertFalse(PF.wants_perforation(p), p)
        self.assertTrue(PF.wants_perforation("no-such-paper"))
        self.assertTrue(PF.wants_perforation(None))


class JobTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.png = t / "sheet.png"
        SHEET.save(self.png)
        self.jobs = t / "jobs"

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *a):
        return run_cli(*a, "--jobs-dir", str(self.jobs), "--date", "2026-12-31")

    def folder(self, slug):
        return self.jobs / f"2026-12-31-{slug}"

    def test_list_writes_a_contact_sheet_and_no_job(self):
        out = Path(self.tmp.name) / "c.png"
        rc, o, e = run_cli(str(self.png), "--list", "--contact", str(out))
        self.assertEqual(rc, 0, e)
        self.assertTrue(out.exists())
        self.assertIn("8 designs", o)
        self.assertEqual(len(re.findall(r"^\s+\d+\s+\d+ x \d+ px", o, re.M)), 8)
        self.assertFalse(self.jobs.exists())

    def test_list_default_dir_is_not_cwd(self):
        out = Path(self.tmp.name) / "lists"
        rc, o, e = run_cli(str(self.png), "--list", "--out", str(out))
        self.assertEqual(rc, 0, e)
        self.assertTrue((out / f"{self.png.stem}-designs.png").exists())

    def test_list_json_only_json_on_stdout(self):
        out = Path(self.tmp.name) / "lists2"
        rc, o, e = run_cli(str(self.png), "--list", "--json", "--out", str(out))
        self.assertEqual(rc, 0, e)
        j = json.loads(o)
        self.assertEqual(len(j["designs"]), 8)
        self.assertEqual(set(j["designs"][0]), {"number", "w_px", "h_px", "aspect", "bbox"})
        self.assertTrue(Path(j["contact_sheet"]).exists())

    def test_job_json(self):
        rc, o, e = self.cli(str(self.png), "--pick", "2", "--slug", "js", "--json")
        self.assertEqual(rc, 0, e)
        j = json.loads(o)
        self.assertEqual(j["job"], self.folder("js").name)
        self.assertIsInstance(j["warnings"], list)

    def test_pick_writes_a_job(self):
        rc, o, e = self.cli(str(self.png), "--pick", "2,3,6", "--slug", "pick", "--width-in", "3")
        self.assertEqual(rc, 0, e)
        f = self.folder("pick")
        meta = json.loads((f / "job.json").read_text())
        self.assertEqual(meta["paper"], "stencil-film")
        self.assertEqual(meta["kind"], "stencils")
        self.assertEqual(meta["registration"], "corners")
        self.assertEqual(len(meta["marks_in"]), 4)
        self.assertEqual(meta["sheet"], {"w_in": 12.0, "h_in": 12.0})
        self.assertEqual(meta["tie_mm"], 1.0)
        self.assertEqual([p["design"] for p in meta["pieces"]], [2, 3, 6])
        self.assertTrue(all(p["ties"] >= 1 for p in meta["pieces"]))
        self.assertIn("#6", meta["notes"])
        self.assertNotIn("print", meta)
        for name in ("cut.svg", "preview.png", "contact-sheet.png"):
            self.assertTrue((f / name).exists(), name)
        self.assertFalse((f / "print.pdf").exists())

    def test_width_is_the_designs_width(self):
        self.assertEqual(self.cli(str(self.png), "--pick", "2", "--slug", "w", "--width-in", "3")[0], 0)
        meta = json.loads((self.folder("w") / "job.json").read_text())
        p = meta["pieces"][0]
        self.assertAlmostEqual(max(p["w_in"], p["h_in"]), 3.0, delta=0.08)       # the ring: round, 3 in across

    def test_cut_svg_is_closed_paths_only_inside_the_margins(self):
        self.assertEqual(self.cli(str(self.png), "--all", "--slug", "all", "--width-in", "3.5")[0], 0)
        svg = (self.folder("all") / "cut.svg").read_text()
        red = re.findall(r'<path fill="none" stroke="red"[^>]* d="([^"]+)"', svg)
        self.assertGreater(len(red), 20)
        self.assertTrue(all(d.endswith(" Z") for d in red), "an open path means a perforation")
        for d in red:
            for x, y in re.findall(r"(-?\d+\.\d+),(-?\d+\.\d+)", d):
                self.assertTrue(0.25 - 1e-3 <= float(x) <= 11.75 + 1e-3 and 0.25 - 1e-3 <= float(y) <= 11.75 + 1e-3)
        self.assertIn('width="12.0in"', svg)

    def test_pieces_do_not_overlap_and_the_numbers_are_kept(self):
        self.assertEqual(self.cli(str(self.png), "--all", "--slug", "all", "--width-in", "3.5", "--no-rotate")[0], 0)
        meta = json.loads((self.folder("all") / "job.json").read_text())
        rects = [(p["x_in"], p["y_in"], p["x_in"] + p["w_in"], p["y_in"] + p["h_in"]) for p in meta["pieces"]]
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])
        self.assertEqual(sorted(p["design"] for p in meta["pieces"]), list(range(1, 9)))
        self.assertTrue(all(not p["rotated"] for p in meta["pieces"]))

    def test_tie_mm_override_and_thin_warning(self):
        rc, _, e = self.cli(str(self.png), "--pick", "2", "--slug", "t", "--tie-mm", "0.5")
        self.assertEqual(rc, 0, e)
        self.assertIn("thinner than 0.8", e)
        self.assertEqual(json.loads((self.folder("t") / "job.json").read_text())["tie_mm"], 0.5)

    def test_too_big_a_design_is_scaled_down(self):
        rc, _, e = self.cli(str(self.png), "--pick", "6", "--slug", "big", "--width-in", "30", "--sheet", "8.5x11")
        self.assertEqual(rc, 0, e)
        self.assertIn("scaled to", e)
        meta = json.loads((self.folder("big") / "job.json").read_text())
        p = meta["pieces"][0]
        self.assertLessEqual(p["w_in"], 8.0 + 1e-6)
        self.assertLessEqual(p["h_in"], 10.5 + 1e-6)

    def test_too_many_for_the_sheet_is_refused(self):
        rc, _, e = self.cli(str(self.png), "--all", "--slug", "x", "--width-in", "5", "--sheet", "8x8")
        self.assertEqual(rc, 1)
        self.assertIn("does not fit", e)

    def test_bad_pick_and_missing_file(self):
        self.assertEqual(self.cli(str(self.png), "--pick", "99", "--slug", "a")[0], 1)
        self.assertEqual(self.cli(str(self.png), "--pick", "x", "--slug", "a")[0], 1)
        self.assertEqual(self.cli(str(self.png) + ".nope", "--all")[0], 1)

    def test_existing_job_needs_overwrite(self):
        self.assertEqual(self.cli(str(self.png), "--pick", "2", "--slug", "o")[0], 0)
        self.assertEqual(self.cli(str(self.png), "--pick", "2", "--slug", "o")[0], 1)
        self.assertEqual(self.cli(str(self.png), "--pick", "2", "--slug", "o", "--overwrite")[0], 0)

    def test_invert_job(self):
        rc, _, e = self.cli(str(self.png), "--pick", "2", "--slug", "inv", "--invert", "--width-in", "3")
        self.assertEqual(rc, 0, e)
        self.assertTrue(json.loads((self.folder("inv") / "job.json").read_text())["invert"])

    def test_tie_test_job(self):
        rc, o, e = self.cli("--tie-test")
        self.assertEqual(rc, 0, e)
        meta = json.loads((self.folder("stencil-tie-test") / "job.json").read_text())
        self.assertEqual(meta["tie_widths_mm"], [0.4, 0.6, 0.8, 1.0, 1.5, 2.0])
        self.assertEqual([p["label"] for p in meta["pieces"]], ["0.4 mm", "0.6 mm", "0.8 mm", "1 mm", "1.5 mm", "2 mm"])
        self.assertEqual(meta["sheet"], {"w_in": 8.5, "h_in": 11.0})
        ys = [p["y_in"] for p in meta["pieces"]]
        self.assertEqual(ys[:3], [ys[0]] * 3)                    # a grid, in order
        self.assertTrue(all(p["ties"] == 2 for p in meta["pieces"]))
        svg = (self.folder("stencil-tie-test") / "cut.svg").read_text()
        self.assertEqual(len(re.findall(r'stroke="red"', svg)), 6 * 3)

    def test_tie_test_needs_no_picture_and_makes_the_same_shape(self):
        pieces = J.build_tie_test(J.make_setup("8.5x11"))
        sizes = {(round(p.w, 2), round(p.h, 2)) for p in pieces}
        self.assertEqual(len({(round(w * 10), round(h * 10)) for w, h in sizes}), 1)   # within 0.1 in (a tie notch trims the edge)


class PortalTest(unittest.TestCase):
    """The job folder is a normal pnc job: listed, loaded, registered on the sheet's corners, cut (simulated)."""

    def test_library_session_and_simulated_cut(self):
        from pnc import config as cfgmod, library
        from pnc.session import Session
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            png = t / "s.png"
            SHEET.save(png)
            jobs = t / "jobs"
            rc, _, e = run_cli(str(png), "--pick", "3,5", "--slug", "p", "--jobs-dir", str(jobs), "--date", "2026-12-31")
            self.assertEqual(rc, 0, e)
            entries = library.list_jobs(jobs)
            self.assertEqual(len(entries), 1)
            ent = entries[0]
            self.assertIsNone(ent["error"])
            self.assertEqual((ent["paper"], ent["kind"], ent["marks"], ent["has_print"], ent["has_cut"]),
                             ("stencil-film", "stencils", 4, False, True))
            cfg = cfgmod.load(t / "cfg" / "config.json")
            cfg["sim_fake"] = "rot=1.0,dx=10,dy=5"
            s = Session(cfg, None, state_dir=t / "state")
            try:
                s.load(str(jobs / "2026-12-31-p"))
                self.assertIsNone(s.job_error)
                self.assertEqual(s.paper, "stencil-film")
                self.assertEqual(len(s.job.marks), 4)
                s.connect("sim")
                s.confirm_directions()
                s.set_mode("corners")
                for n in (1, 4):
                    x, y = s.cutter.true_affine.apply(*s.job.marks[n - 1])
                    s.goto(x, y)
                    s.set_mark(n)
                s.skip_mark(2)
                s.skip_mark(3)
                self.assertTrue(s.registration_complete())
                s.cut(confirm=True, expect=s.cut_key())
                s.cut_thread.join(60)
                self.assertEqual(s.last_cut["status"], "done")
                self.assertIn("PD", "".join(s.cutter.sent))
            finally:
                s.close()


if __name__ == "__main__":
    unittest.main()
