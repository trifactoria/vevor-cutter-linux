import json
import math
import tempfile
import unittest
from pathlib import Path

try:
    import numpy  # noqa: F401
    from PIL import Image, ImageDraw
except ImportError as e:
    raise unittest.SkipTest(f"photos tests need numpy and Pillow: {e}")

from photos import cli
from photos import job as J
from photos import pdfimg
from pnc import library, papers
from stickers import perforate as PF
from stickers import layout as L


def make_image(path, w_px, h_px, fmt="PNG", hue=0):
    """A drawn placeholder (gradient and shapes): no photo."""
    im = Image.new("RGB", (w_px, h_px))
    px = im.load()
    for y in range(h_px):
        for x in range(0, w_px):
            px[x, y] = ((x * 255 // w_px + hue) % 256, y * 255 // h_px, 140)
    d = ImageDraw.Draw(im)
    d.ellipse([w_px * .3, h_px * .3, w_px * .7, h_px * .7], outline="white", width=max(2, w_px // 60))
    im.save(path, fmt, quality=90) if fmt == "JPEG" else im.save(path, fmt)
    return path


class PhotoJobs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            rc = self._main(["--jobs-dir", str(self.t / "jobs"), "--date", "2026-01-01", *args])
        self.assertEqual(rc, 0)
        return self.t / "jobs" / "2026-01-01-photos"

    _main = staticmethod(cli.main)

    def layout(self, pieces):
        f = self.t / "layout.json"
        f.write_text(json.dumps({"paper": "letter", "pieces": pieces}))
        return str(f)

    def test_jpeg_embedded_byte_for_byte(self):
        jpg = make_image(self.t / "a.jpg", 1200, 1800, "JPEG")
        raw = jpg.read_bytes()
        folder = self.run_cli(self.layout([{"file": str(jpg), "w_in": 4, "h_in": 6}]))
        pdf = (folder / "print.pdf").read_bytes()
        self.assertIn(raw, pdf)
        self.assertIn(b"/DCTDecode", pdf)

    def test_true_size_in_pdf(self):
        png = make_image(self.t / "a.png", 800, 1000)
        pieces = [J.Piece(png, 4, 5, 1.0, 1.5)]
        J.load_pieces(pieces)
        pdf = J.render_print(pieces, 0.0).decode("latin-1")
        # 4 x 5 in = 288 x 360 pt, left edge 72 pt, bottom edge (11 - 6.5) in = 324 pt
        self.assertIn("288.0000 0 0 360.0000 72.0000 324.0000 cm", pdf)
        self.assertIn("/MediaBox [0 0 612.0000 792.0000]", pdf)

    def test_bleed_grows_the_picture_not_the_cut(self):
        png = make_image(self.t / "a.png", 800, 1000)
        p = J.Piece(png, 4, 5, 1.0, 1.5)
        J.load_pieces([p])
        pdf = J.render_print([p], 0.03).decode("latin-1")
        self.assertIn("292.3200 0 0 364.3200 69.8400 321.8400 cm", pdf)   # 4.06 x 5.06 in
        self.assertEqual(p.rect(), (1.0, 1.5, 5.0, 6.5))

    def test_rendered_pdf_is_valid_and_true_size(self):
        import shutil
        import subprocess
        if not shutil.which("pdfinfo"):
            self.skipTest("no pdfinfo")
        png = make_image(self.t / "a.png", 800, 1000)
        folder = self.run_cli("--image", str(png), "--size", "4x5")
        out = subprocess.run(["pdfinfo", str(folder / "print.pdf")], capture_output=True, text=True).stdout
        self.assertIn("612 x 792 pts", out)

    def test_direct_mode_centre_crop_and_test_square(self):
        png = make_image(self.t / "wide.png", 1600, 900)
        folder = self.run_cli("--image", str(png), "--size", "4x6.125", "--test-square", "--closed-cuts")
        job = json.loads((folder / "job.json").read_text())
        self.assertEqual(job["paper"], "photo-glossy")
        self.assertEqual(job["stickers"], 1)
        sq = [p for p in job["pieces"] if p["test_square"]]
        self.assertEqual(len(sq), 1)
        self.assertEqual((sq[0]["w_in"], sq[0]["h_in"]), (1.0, 1.0))
        self.assertIn("cut-test", job["notes"].replace("cut-tested", "cut-test"))
        self.assertTrue(any("test square" in s for s in job["steps"]))
        pdf = (folder / "print.pdf").read_bytes()
        self.assertIn(b"/Width 588 /Height 900", pdf)  # centre crop of 1600x900, not resampled

    def test_no_test_square(self):
        png = make_image(self.t / "a.png", 400, 500)
        for extra in ((), ("--no-test-square",)):
            folder = self.run_cli("--image", str(png), "--size", "4x5", "--overwrite", *extra)
            self.assertFalse(any(p["test_square"] for p in json.loads((folder / "job.json").read_text())["pieces"]))
            self.assertFalse(any("test square" in s for s in json.loads((folder / "job.json").read_text())["steps"]))
        self.assertFalse(any(p["test_square"] for p in json.loads((folder / "job.json").read_text())["pieces"]))

    def test_cut_svg_paths_and_marks(self):
        png = make_image(self.t / "a.png", 400, 500)
        folder = self.run_cli(self.layout([{"file": str(png), "w_in": 4, "h_in": 5, "x_in": 1, "y_in": 1.5}]),
                              "--registration", "crosshairs", "--test-square", "--closed-cuts")
        svg = (folder / "cut.svg").read_text()
        self.assertEqual(svg.count('stroke="red"'), 2)          # photo + test square
        self.assertEqual(svg.count('stroke="blue"'), 4)         # the four crosshairs
        self.assertIn("M1.0000,1.5000 L5.0000,1.5000 L5.0000,6.5000 L1.0000,6.5000 Z", svg)

    def test_rounded_corners(self):
        p = J.Piece("x", 4, 5, 1, 1.5, corner_radius_in=0.25)
        pts = p.path()
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        self.assertAlmostEqual(min(xs), 1.0, 6)
        self.assertAlmostEqual(max(xs), 5.0, 6)
        self.assertAlmostEqual(min(ys), 1.5, 6)
        self.assertAlmostEqual(max(ys), 6.5, 6)
        self.assertNotIn((1.0, 1.5), [(round(a, 6), round(b, 6)) for a, b in pts])
        with self.assertRaises(J.LayoutError):
            J.Piece("x", 1, 1, corner_radius_in=0.6)

    def test_auto_placement_clear_of_marks_and_each_other(self):
        pngs = [make_image(self.t / f"{i}.png", 700, 1000, hue=i * 40) for i in range(2)]
        lay = self.layout([{"file": str(p), "w_in": 3.5, "h_in": 5} for p in pngs])
        folder = self.run_cli(lay, "--bleed", "0.03", "--registration", "crosshairs")
        job = json.loads((folder / "job.json").read_text())
        self.assertEqual(job["stickers"], 2)
        paths = [J.Piece("x", p["w_in"], p["h_in"], p["x_in"], p["y_in"]).path() for p in job["pieces"]]
        self.assertEqual(L.check_paths(paths, seam=False), [])

    def test_hard_checks(self):
        png = make_image(self.t / "a.png", 400, 500)
        for pos in ({"x_in": 0.5, "y_in": 0.5},          # on top of crosshair 1
                    {"x_in": 0.1, "y_in": 2}):           # outside the margin
            with self.assertRaises(J.LayoutError):
                p = J.Piece(png, 4, 5, pos["x_in"], pos["y_in"])
                J.load_pieces([p])
                J.write_job(self.t / "x", "n", [p], setup=J.Setup(J.REG_CROSSHAIRS))
        a, b = J.Piece(png, 4, 5, 1, 1.5), J.Piece(png, 4, 5, 4, 1.5)
        self.assertTrue(any("overlap" in m for m in J.check([a, b], 0.0)))

    def test_shape_mismatch_refused(self):
        png = make_image(self.t / "a.png", 400, 500)
        self.assertEqual(cli.main(["--jobs-dir", str(self.t), self.layout([{"file": str(png), "w_in": 5, "h_in": 5}])]), 1)

    def test_too_big_no_room(self):
        png = make_image(self.t / "a.png", 800, 1000)
        self.assertEqual(cli.main(["--jobs-dir", str(self.t), "--image", str(png), "--size", "9x10"]), 1)

    def test_test_square_without_room_warns_and_continues(self):
        import contextlib
        import io
        png = make_image(self.t / "a.png", 800, 1000)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = cli.main(["--jobs-dir", str(self.t), "--image", str(png), "--size", "8x10", "--test-square"])
        self.assertEqual(rc, 0)
        self.assertIn("no room for the 1 x 1 in test square", err.getvalue())

    def test_exif_rotated_jpeg_not_embedded_raw(self):
        im = Image.new("RGB", (300, 200), "red")
        ex = im.getexif()
        ex[0x0112] = 6
        f = self.t / "r.jpg"
        im.save(f, "JPEG", exif=ex)
        kind, _, size, _, note = pdfimg.load_for_pdf(f)
        self.assertEqual(kind, "flate")
        self.assertEqual(size, (200, 300))
        self.assertTrue(note)

    def test_low_resolution_warns_not_upscales(self):
        png = make_image(self.t / "a.png", 200, 250)
        p = J.Piece(png, 4, 5)
        warns = J.load_pieces([p])
        self.assertTrue(any("dpi" in w for w in warns))
        self.assertEqual(p.loaded[2], (200, 250))

    def test_library_opens_the_job(self):
        png = make_image(self.t / "a.png", 400, 500)
        folder = self.run_cli("--image", str(png), "--size", "4x5")
        ref = library.resolve(str(folder))
        self.assertEqual(papers.paper_of(ref.meta), "photo-glossy")
        self.assertTrue(ref.pdf.endswith("print.pdf") and ref.svg.endswith("cut.svg"))
        listed = library.list_jobs(self.t / "jobs")
        self.assertEqual(listed[0]["paper_label"], "Glossy photo paper")
        self.assertIn("photo-glossy", papers.PAPERS)
        self.assertEqual(papers.PAPERS["photo-glossy"]["cut"], "through")


def seg_len(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


class Perforation(unittest.TestCase):
    def test_square_gets_a_bridge_centred_on_each_side_and_cut_corners(self):
        pts, spans = PF.rect_outline(0, 0, 1, 1)
        br = PF.side_bridges(spans, 0.06, 0.5)
        self.assertEqual(len(br), 4)
        for a, b in br:                                   # centred on each side: sides are 1 long
            self.assertAlmostEqual((a + b) / 2 % 1, 0.5, 9)
            self.assertAlmostEqual(b - a, 0.06, 9)
        pieces = PF.split_closed(pts, br)
        self.assertEqual(len(pieces), 4)
        corners = {(0, 0), (1, 0), (1, 1), (0, 1)}
        self.assertEqual({tuple(round(v, 6) for v in q) for pc, _ in pieces for q in pc} & corners, corners)
        for pc, closed in pieces:                          # every corner is inside a cut segment
            self.assertFalse(closed)

    def test_segments_not_longer_than_cut_and_bridges_exact(self):
        p = J.Piece("x", 4, 6, 1, 1.5)
        pieces = p.cut_paths(J.Tabs(0.06, 0.5))
        total = sum(seg_len(pc) for pc, _ in pieces)
        n_bridges = len(pieces)
        self.assertAlmostEqual(total, 2 * (4 + 6) - 0.06 * n_bridges, 6)
        straight_runs = [seg_len(pc) for pc, _ in pieces]
        self.assertTrue(all(r <= 0.5 + 0.5 * 2 + 1e-6 for r in straight_runs))   # a corner segment bends round
        self.assertEqual(n_bridges % 2, 0)
        self.assertGreaterEqual(n_bridges, 4)

    def test_straight_side_bridge_count_is_odd_and_symmetric(self):
        _, spans = PF.rect_outline(0, 0, 4, 6)
        br = PF.side_bridges(spans, 0.06, 0.5)
        per_side = [[x for x in br if s0 <= (x[0] + x[1]) / 2 <= s1] for s0, s1 in spans]
        for side, (s0, s1) in zip(per_side, spans):
            self.assertEqual(len(side) % 2, 1)
            mid = (s0 + s1) / 2
            self.assertTrue(any(abs((a + b) / 2 - mid) < 1e-9 for a, b in side))
            segs = [side[0][0] - s0] + [side[i + 1][0] - side[i][1] for i in range(len(side) - 1)] + [s1 - side[-1][1]]
            self.assertLessEqual(max(segs[1:-1] or [0]), 0.5 + 1e-9)

    def test_no_bridge_inside_corner_radius(self):
        p = J.Piece("x", 4, 5, 1, 1.5, corner_radius_in=0.5)
        x0, y0, x1, y1 = p.rect()
        for bx, by in p.bridges(J.Tabs()):
            on_v = abs(bx - x0) < 1e-6 or abs(bx - x1) < 1e-6
            on_h = abs(by - y0) < 1e-6 or abs(by - y1) < 1e-6
            self.assertTrue(on_v or on_h, (bx, by))
            if on_v:
                self.assertTrue(y0 + 0.5 - 1e-6 <= by <= y1 - 0.5 + 1e-6)
            else:
                self.assertTrue(x0 + 0.5 - 1e-6 <= bx <= x1 - 0.5 + 1e-6)
        pcs = p.cut_paths(J.Tabs())
        starts_or_ends = [q for pc, _ in pcs for q in (pc[0], pc[-1])]
        self.assertEqual(len(starts_or_ends), 2 * len(pcs))

    def test_no_tabs_is_the_old_closed_path(self):
        p = J.Piece("x", 4, 5, 1, 1.5, corner_radius_in=0.25)
        self.assertEqual(p.cut_paths(None), [(p.path(), True)])

    def test_default_is_a_handful_of_bridges_per_side(self):
        for w, h, per in ((4, 6.125, (2, 3)), (1, 1, (1, 1)), (1.5, 4, (2, 2)), (3, 5, (2, 3))):
            p = J.Piece("x", w, h, 1, 1.5)
            self.assertEqual(len(p.bridges(J.Tabs())), 2 * sum(per), (w, h))
            self.assertEqual(len(p.cut_paths(J.Tabs())), 2 * sum(per))
        self.assertEqual([PF.bridge_count(x) for x in (1.49, 1.5, 4, 4.01)], [1, 2, 2, 3])

    def test_bridges_even_and_clear_of_corners(self):
        _, spans = PF.rect_outline(0, 0, 4, 6.125)
        br = PF.side_bridges(spans, 0.06)
        for (s0, s1) in spans:
            side = [(a + b) / 2 - s0 for a, b in br if s0 <= (a + b) / 2 <= s1]
            n = len(side)
            for k, c in enumerate(side):
                self.assertAlmostEqual(c, (s1 - s0) * (k + 1) / (n + 1), 9)
                self.assertGreaterEqual(c - 0.03, 0.25 - 1e-9)
                self.assertGreaterEqual((s1 - s0) - c - 0.03, 0.25 - 1e-9)

    def test_bridges_override_and_rounded_corner(self):
        p = J.Piece("x", 4, 6, 1, 1.5, corner_radius_in=0.5)
        self.assertEqual(len(p.bridges(J.Tabs(bridges=1))), 4)
        self.assertEqual(len(p.bridges(J.Tabs(bridges=4))), 16)
        with self.assertRaises(J.LayoutError):
            J.Tabs(bridges=0)

    def test_cut_flag_is_the_old_model(self):
        p = J.Piece("x", 4, 6, 1, 1.5)
        self.assertGreater(len(p.bridges(J.Tabs(0.06, 0.5))), 20)

    def test_custom_gap_and_cut(self):
        p = J.Piece("x", 4, 6, 1, 1.5)
        few = p.cut_paths(J.Tabs(0.1, 2.0))
        many = p.cut_paths(J.Tabs(0.1, 0.25))
        self.assertLess(len(few), len(many))
        self.assertAlmostEqual(sum(seg_len(pc) for pc, _ in few), 20 - 0.1 * len(few), 6)
        with self.assertRaises(J.LayoutError):
            J.Tabs(0, 0.5)


class TabsAndCarrierJobs(unittest.TestCase):
    setUp, tearDown, run_cli, layout = PhotoJobs.setUp, PhotoJobs.tearDown, PhotoJobs.run_cli, PhotoJobs.layout
    _main = staticmethod(cli.main)

    def jobj(self, folder):
        return json.loads((folder / "job.json").read_text())

    def test_tabs_cut_svg_open_paths_and_pnc_loads_it(self):
        from pnc import svgjob, toolpath
        png = make_image(self.t / "a.png", 400, 500)
        folder = self.run_cli("--image", str(png), "--size", "4x5", "--tabs", "--test-square")
        svg = (folder / "cut.svg").read_text()
        paths = [l for l in svg.splitlines() if l.startswith("<path") and 'stroke="red"' in l]
        self.assertTrue(paths and any(l.endswith('Z"/>') for l in paths))     # the closed test square
        open_n = sum(1 for l in paths if not l.endswith('Z"/>'))
        self.assertGreater(open_n, 8)
        job = svgjob.load_svg(svg)
        self.assertEqual(len(job.marks), 4)
        _, out = toolpath.build(job.paths)
        self.assertEqual(len(out), len(job.paths))
        self.assertGreater(sum(not p.closed for p in job.paths), 8)
        meta = self.jobj(folder)
        self.assertEqual(meta["tabs"], {"gap_in": 0.02})
        sq = [p for p in meta["pieces"] if p["test_square"]]
        self.assertEqual(sorted(p["tabs"] for p in sq), [False, True])        # closed and perforated test squares
        self.assertTrue(any("perforation" in x for x in meta["steps"]))
        self.assertTrue((folder / "preview.png").stat().st_size > 1000)

    def test_tabs_off_is_byte_identical_to_before(self):
        png = make_image(self.t / "a.png", 400, 500)
        a = self.run_cli("--image", str(png), "--size", "4x5", "--test-square", "--closed-cuts")
        text = (a / "cut.svg").read_text()
        b = self.run_cli("--image", str(png), "--size", "4x5", "--tabs-off", "--overwrite", "--test-square")
        self.assertEqual((b / "cut.svg").read_text(), text)
        self.assertNotIn("tabs", self.jobj(b))
        self.assertEqual(text.count('stroke="red"'), 2)

    def test_photo_paper_is_perforated_by_default_with_tiny_bridges(self):
        png = make_image(self.t / "a.png", 400, 500)
        folder = self.run_cli("--image", str(png), "--size", "4x5")
        job = self.jobj(folder)
        self.assertEqual(job["tabs"], {"gap_in": 0.02})
        svg = (folder / "cut.svg").read_text()
        self.assertIn("perforation applied", svg)
        self.assertTrue(any("perforation" in s for s in job["steps"]))
        # a 4 in side has 2 bridges: the cut segments leave 0.02 in gaps
        import re
        pts = [tuple(map(float, m)) for l in svg.splitlines() if l.startswith("<path") and 'stroke="red"' in l
               for m in re.findall(r"([-\d.]+),([-\d.]+)", l)]
        self.assertTrue(any(abs(math.dist(a, b) - 0.02) < 1e-3 for a in pts for b in pts if a != b))
        # the layout can say tabs false, and --tab-gap still overrides the width
        w = self.run_cli("--image", str(png), "--size", "4x5", "--tab-gap", "0.05", "--overwrite")
        self.assertEqual(self.jobj(w)["tabs"], {"gap_in": 0.05})
        c = self.run_cli("--image", str(png), "--size", "4x5", "--closed-cuts", "--overwrite")
        self.assertNotIn("tabs", self.jobj(c))
        self.assertEqual((c / "cut.svg").read_text().count("Z\"/>"), 1)

    def test_layout_tabs_dict_and_piece_override(self):
        png = make_image(self.t / "a.png", 400, 500)
        f = self.t / "layout.json"
        f.write_text(json.dumps({"paper": "letter", "tabs": {"gap_in": 0.08, "bridges": 2},
                                 "pieces": [{"file": str(png), "w_in": 3, "h_in": 3.75, "x_in": 1, "y_in": 1.5},
                                            {"file": str(png), "w_in": 3, "h_in": 3.75, "x_in": 4.5, "y_in": 1.5,
                                             "tabs": False}]}))
        folder = self.run_cli(str(f), "--tab-cut", "0.75")
        meta = self.jobj(folder)
        self.assertEqual(meta["tabs"], {"gap_in": 0.08, "cut_in": 0.75, "bridges": 2})
        tabs = [p["tabs"] for p in meta["pieces"]]
        self.assertEqual(tabs[:2], [True, False])

    def test_carrier_job(self):
        from pnc import svgjob
        png = make_image(self.t / "a.png", 400, 500)
        folder = self.run_cli("--image", str(png), "--size", "4x5", "--tabs", "--carrier", "11x14",
                              "--registration", "crosshairs")
        meta = self.jobj(folder)
        self.assertEqual(meta["paper"], "photo-glossy-carrier")
        self.assertEqual(meta["carrier"], {"w_in": 11.0, "h_in": 14.0, "x_in": 1.25, "y_in": 1.5})
        self.assertTrue(any("all four edges" in s for s in meta["steps"]) or any("four edges" in s for s in meta["steps"]))
        self.assertTrue(any("CARRIER" in s for s in meta["steps"]))
        job = svgjob.load_svg((folder / "cut.svg").read_text())
        self.assertAlmostEqual(job.width_mm, 11 * 25.4, 3)
        self.assertAlmostEqual(job.height_mm, 14 * 25.4, 3)
        # the crosshairs are the sheet's, shifted by the sheet's place on the carrier
        mm = job.marks[0]
        self.assertAlmostEqual(mm[0] / 25.4, L.MARKS_IN[0][0] + 1.25, 2)
        self.assertAlmostEqual(mm[1] / 25.4, L.MARKS_IN[0][1] + 1.5, 2)
        # every cut point is inside the sheet's margins, none on the carrier
        for p in job.paths:
            for x, y in p.points:
                self.assertGreaterEqual(x / 25.4, 1.25 + L.MARGIN_IN - 1e-3)
                self.assertLessEqual(x / 25.4, 1.25 + 8.5 - L.MARGIN_IN + 1e-3)
                self.assertGreaterEqual(y / 25.4, 1.5 + L.MARGIN_IN - 1e-3)
                self.assertLessEqual(y / 25.4, 1.5 + 11 - L.MARGIN_IN + 1e-3)
        pdf = (folder / "print.pdf").read_bytes().decode("latin-1")
        self.assertIn("/MediaBox [0 0 612.0000 792.0000]", pdf)           # the print stays the letter sheet
        from PIL import Image as PI
        self.assertEqual(PI.open(folder / "preview.png").size, (round(11 * 150), round(14 * 150)))

    def test_carrier_offset_validation_and_grip_warning(self):
        png = make_image(self.t / "a.png", 400, 500)
        base = ["--jobs-dir", str(self.t / "j"), "--image", str(png), "--size", "4x5"]
        self.assertEqual(cli.main(base + ["--carrier", "8x10"]), 1)                       # sheet does not fit
        self.assertEqual(cli.main(base + ["--carrier", "11x14", "--carrier-offset", "3,0"]), 1)
        self.assertEqual(cli.main(base + ["--carrier", "30x14"]), 1)                       # wider than the machine
        self.assertEqual(cli.main(base + ["--carrier-offset", "1,1"]), 1)                  # offset without carrier
        c = J.Carrier(9, 11.5)                                                              # fits, margins tight
        self.assertTrue(c.warnings())
        self.assertFalse(J.Carrier(11, 14).warnings())
        c2 = J.Carrier(11, 14, 0.5, 2.0)
        self.assertEqual((c2.x, c2.y), (0.5, 2.0))
        self.assertTrue(c2.warnings())

    def test_carrier_refuses_paths_off_the_sheet(self):
        png = make_image(self.t / "a.png", 400, 500)
        p = J.Piece(png, 4, 5, 1, 1.5)
        J.load_pieces([p])
        c = J.Carrier(11, 14)
        self.assertEqual(J.check_carrier([p], None, c), [])
        p.x = 5.0                                  # sticks out of the sheet's right margin
        self.assertTrue(J.check_carrier([p], None, c))
        with self.assertRaises(J.LayoutError):
            J.write_job(self.t / "bad", "n", [p], carrier=c)

    def test_layout_carrier_key(self):
        png = make_image(self.t / "a.png", 400, 500)
        f = self.t / "layout.json"
        f.write_text(json.dumps({"paper": "letter", "carrier": {"w_in": 12, "h_in": 15, "x_in": 2, "y_in": 2},
                                 "pieces": [{"file": str(png), "w_in": 4, "h_in": 5}]}))
        meta = self.jobj(self.run_cli(str(f)))
        self.assertEqual(meta["carrier"], {"w_in": 12.0, "h_in": 15.0, "x_in": 2.0, "y_in": 2.0})

    def test_library_knows_the_carrier_paper(self):
        png = make_image(self.t / "a.png", 400, 500)
        folder = self.run_cli("--image", str(png), "--size", "4x5", "--carrier", "11x14")
        ref = library.resolve(str(folder))
        self.assertEqual(papers.paper_of(ref.meta), "photo-glossy-carrier")
        self.assertEqual(papers.PAPERS["photo-glossy-carrier"]["cut"], "through")
        self.assertTrue(papers.PAPERS["photo-glossy-carrier"]["print"])


if __name__ == "__main__":
    unittest.main()
