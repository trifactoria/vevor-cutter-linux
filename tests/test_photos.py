import json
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
        folder = self.run_cli("--image", str(png), "--size", "4x6.125")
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
        folder = self.run_cli("--image", str(png), "--size", "4x5", "--no-test-square")
        self.assertFalse(any(p["test_square"] for p in json.loads((folder / "job.json").read_text())["pieces"]))

    def test_cut_svg_paths_and_marks(self):
        png = make_image(self.t / "a.png", 400, 500)
        folder = self.run_cli(self.layout([{"file": str(png), "w_in": 4, "h_in": 5, "x_in": 1, "y_in": 1.5}]))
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
        folder = self.run_cli(lay, "--bleed", "0.03")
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
                J.write_job(self.t / "x", "n", [p])
        a, b = J.Piece(png, 4, 5, 1, 1.5), J.Piece(png, 4, 5, 4, 1.5)
        self.assertTrue(any("overlap" in m for m in J.check([a, b], 0.0)))

    def test_shape_mismatch_refused(self):
        png = make_image(self.t / "a.png", 400, 500)
        self.assertEqual(cli.main(["--jobs-dir", str(self.t), self.layout([{"file": str(png), "w_in": 5, "h_in": 5}])]), 1)

    def test_too_big_no_room(self):
        png = make_image(self.t / "a.png", 800, 1000)
        self.assertEqual(cli.main(["--jobs-dir", str(self.t), "--image", str(png), "--size", "8x10"]), 1)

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


if __name__ == "__main__":
    unittest.main()
