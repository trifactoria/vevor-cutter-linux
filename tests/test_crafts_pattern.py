"""`vevor-crafts letters --pattern`: a picture printed on the faces and the wall strips of the 3D paper
letters.  Mirrored tiling, clipping to the outlines, one coordinate system for the whole word, the mirrored
back, the wall continuing over the front edge, and the cut files never changing.  The picture is a drawn
stand-in or a colour ramp, never a real photo.  Nothing touches the cutter, USB or a printer."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from crafts_fixtures import HAVE_IMAGING, ROOT

try:
    import fontTools  # noqa: F401
    HAVE_FONTTOOLS = True
except ImportError:
    HAVE_FONTTOOLS = False

if HAVE_IMAGING:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw

    from crafts import letters
    from crafts import pattern as pat
    from crafts.__main__ import main as crafts_main
    from crafts.common import DPI

FONT = ROOT / "crafts" / "fonts" / "Shrikhand-Regular.ttf"
NEEDS = unittest.skipUnless(HAVE_IMAGING and HAVE_FONTTOOLS, "needs Pillow, numpy, OpenCV and fontTools")


def ramp(size=256):
    """R grows with x, G with y: every position has its own colour (smooth, so a pixel of error is small)."""
    a = np.zeros((size, size, 3), np.uint8)
    a[:, :, 0] = np.linspace(0, 255, size)[None, :]
    a[:, :, 1] = np.linspace(0, 255, size)[:, None]
    a[:, :, 2] = 90
    return Image.fromarray(a)


class TilingTests(unittest.TestCase):
    @NEEDS
    def test_mirrored_tiles_have_no_seams(self):
        p = pat.Pattern(pat.demo_pattern(256), 3.0)
        X = np.array([0.4, 1.1, 2.6, 0.01])
        Y = np.array([-0.3, 1.7, 2.2, -2.9])
        a = p.sample(X, Y, 100)
        # the tile is mirrored in x about 3 in and in y about 0 and -3 in; period 6 in
        for dx, dy, fx, fy in ((6.0, 0, 1, 1), (0, 6.0, 1, 1)):
            b = p.sample(X + dx, Y + dy, 100)
            self.assertLessEqual(int(np.abs(a.astype(int) - b).max()), 2)
        m = p.sample(6.0 - X, Y, 100)
        self.assertLessEqual(int(np.abs(a.astype(int) - m).max()), 6, "x mirrored about the tile edge")
        m = p.sample(X, -6.0 - Y, 100)
        self.assertLessEqual(int(np.abs(a.astype(int) - m).max()), 6, "y mirrored about the tile edge")

    @NEEDS
    def test_a_boundary_is_continuous(self):
        p = pat.Pattern(ramp(), 3.0)
        y = np.full(40, -1.0)
        x = np.linspace(2.9, 3.1, 40)           # across the first mirror line at x = 3 in
        row = p.sample(x, y, 200).astype(int)
        self.assertLessEqual(int(np.abs(np.diff(row, axis=0)).max()), 4)

    @NEEDS
    def test_low_resolution_warns(self):
        self.assertEqual(pat.Pattern(pat.demo_pattern(1024), 3.0).warnings, [])      # 341 dpi
        w = pat.Pattern(pat.demo_pattern(300), 3.0).warnings                          # 100 dpi
        self.assertEqual(len(w), 1)
        self.assertIn("100 dpi", w[0])
        with self.assertRaises(pat.PatternError):
            pat.Pattern(pat.demo_pattern(64), 0.1)
        with self.assertRaises(pat.PatternError):
            pat.Pattern(ROOT / "no-such-picture.png")

    @NEEDS
    def test_transparent_picture_goes_on_white(self):
        im = Image.new("RGBA", (64, 64), (200, 0, 0, 0))
        self.assertEqual(pat.Pattern(im, 3.0).image.getpixel((3, 3)), (255, 255, 255))


@NEEDS
class OnTheLetters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.word = letters.Word("Hay", font=str(FONT), height=5.0)
        cls.by = {g.ch: g for g in cls.word.glyphs}

    def pages(self, ch, pt, guides=None):
        return letters.glyph_pages(self.by[ch], self.word.depth, pattern=pt, guides=guides)

    def sheet(self, ch, pt, kind, guides=None):
        for t in self.pages(ch, pt, guides):
            if t[6] == kind:
                return t[3], t[5]
        self.fail(f"no {kind} sheet for {ch}")

    def face(self, ch, pt, which="front"):
        page, sh = self.sheet(ch, pt, "faces")
        pl = next(p for p in sh.placed if p.piece.kind == which)
        return page, pl

    def test_pattern_stays_inside_the_outline(self):
        red = Image.new("RGB", (32, 32), (200, 0, 0))              # pure red: the only red on a page is pattern
        pt = pat.Pattern(red, 3.0)
        for ch in "Hay":
            page, sh = self.sheet(ch, pt, "faces")
            a = np.asarray(page).astype(int)
            isred = (np.abs(a[:, :, 0] - 200) < 3) & (a[:, :, 1] < 3) & (a[:, :, 2] < 3)
            inside = Image.new("L", page.size, 0)
            d = ImageDraw.Draw(inside)
            for pl in sh.placed:
                cuts = pl.cuts()
                d.polygon([(x * DPI, y * DPI) for x, y in cuts[0]], fill=255)
                for hole in cuts[1:]:
                    d.polygon([(x * DPI, y * DPI) for x, y in hole], fill=0)
                for t in pl.piece.tabs:                            # face flaps (tabs="v") stay plain
                    d.polygon([(x * DPI, y * DPI) for x, y in (pl.xf(p) for p in t)], fill=0)
            inside = np.asarray(inside) > 0
            grown = cv2.dilate(inside.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
            self.assertGreater(int(isred.sum()), 100000, ch)
            self.assertEqual(int((isred & ~grown).sum()), 0, f"{ch}: pattern outside the outline")
            core = cv2.erode(inside.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
            self.assertEqual(int((core & ~isred & (a[:, :, 2] > 250)).sum()), 0, ch)       # no bare paper inside

    def test_wall_tabs_stay_plain_and_ribs_too(self):
        red = pat.Pattern(Image.new("RGB", (32, 32), (200, 0, 0)), 3.0)
        page, sh = self.sheet("H", red, "structure")
        a = np.asarray(page).astype(int)
        isred = (np.abs(a[:, :, 0] - 200) < 3) & (a[:, :, 1] < 3) & (a[:, :, 2] < 3)
        tabs = Image.new("L", page.size, 0)
        d = ImageDraw.Draw(tabs)
        for pl in sh.placed:
            for t in pl.piece.tabs:
                d.polygon([(x * DPI, y * DPI) for x, y in (pl.xf(p) for p in t)], fill=255)
        tabs = cv2.erode((np.asarray(tabs) > 0).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        self.assertEqual(int((isred & tabs).sum()), 0, "glue tabs keep the hatch")
        ribs = Image.new("L", page.size, 0)
        d = ImageDraw.Draw(ribs)
        for pl in sh.placed:
            if pl.piece.kind == "rib":
                d.polygon([(x * DPI, y * DPI) for x, y in pl.cuts()[0]], fill=255)
        self.assertEqual(int((isred & (np.asarray(ribs) > 0)).sum()), 0, "ribs stay plain")
        self.assertGreater(int(isred.sum()), 50000, "the wall bodies carry the pattern")

    def test_back_is_the_mirror_of_the_front(self):
        pt = pat.Pattern(ramp(), 12.0)
        page, pf = self.face("a", pt, "front")
        pb = next(p for p in self.sheet("a", pt, "faces")[1].placed if p.piece.kind == "back")
        w, h = pf.size()
        n = (int(w * DPI) - 8, int(h * DPI) - 8)

        def crop(pl):
            x0, y0 = int(pl.tx * DPI) + 4, int(pl.ty * DPI) + 4
            return np.asarray(page.crop((x0, y0, x0 + n[0], y0 + n[1]))).astype(int)

        def inside(pl):
            m = Image.new("L", page.size, 0)
            ImageDraw.Draw(m).polygon([(x * DPI, y * DPI) for x, y in pl.cuts()[0]], fill=255)
            x0, y0 = int(pl.tx * DPI) + 4, int(pl.ty * DPI) + 4
            m = np.asarray(m.crop((x0, y0, x0 + n[0], y0 + n[1]))) > 0
            return cv2.erode(m.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
        f, b = crop(pf), crop(pb)
        mf, mb = inside(pf), inside(pb)
        both = mb & mf[:, ::-1]
        self.assertGreater(int(both.sum()), 20000)
        # the back, flipped left-right, is the front (a plane seen from behind); only the labels differ
        diff = np.abs(b[:, ::-1] - f).max(axis=2)
        close = (diff[both[:, ::-1]] <= 12).mean()
        self.assertGreater(close, 0.9)

    def test_one_coordinate_system_for_the_word(self):
        pt = pat.Pattern(ramp(), 12.0)
        for ch in "Ha":
            g = self.by[ch]
            L = g.parts[0]
            page, pl = self.face(ch, pt)
            o = L.outline
            ox, oy = o.origin
            ok = tried = 0       # a label (halo, dark text) may sit on a point: most points must match
            for p in [(o.width * f, o.height * h) for f in (0.2, 0.35, 0.5, 0.65, 0.8) for h in (0.2, 0.4, 0.6, 0.8)]:
                if not o.inside(p, 0.15):
                    continue
                qx, qy = pl.xf((p[0], o.height - p[1]))            # the page position of that letter point
                px, py = int(qx * DPI), int(qy * DPI)
                got = np.asarray(page.getpixel((px, py))).astype(int)
                # the same point in the word, from the pen position, sampled straight from the pattern
                X, Y = g.pen_x + ox + (px + 0.5) / DPI - qx + p[0], oy + p[1] - ((py + 0.5) / DPI - qy)
                want = pt.sample(np.array([X]), np.array([Y]), DPI)[0].astype(int)
                tried += 1
                ok += int(np.abs(got - want).max()) <= 10
            self.assertGreaterEqual(tried, 4, ch)
            self.assertGreaterEqual(ok, 0.7 * tried, ch)
        self.assertGreater(self.by["a"].pen_x, self.by["H"].pen_x)          # neighbours sit further along the word

    def test_neighbours_are_one_plane(self):
        pt = pat.Pattern(ramp(), 3.0)
        g = self.by["a"]
        a, _ = self.face("a", pt)
        g.pen_x += 6.0                                  # one full period (2 x 3 in) further along: same print
        try:
            b, _ = self.face("a", pt)
            g.pen_x += 1.0
            c, _ = self.face("a", pt)
        finally:
            g.pen_x -= 7.0
        da = np.asarray(a).astype(int)
        self.assertLessEqual(int(np.abs(da - np.asarray(b).astype(int)).max()), 3)
        self.assertGreater(int(np.abs(da - np.asarray(c).astype(int)).max()), 40)

    def test_wall_continues_the_front_edge(self):
        pt = pat.Pattern(ramp(), 12.0)
        page, sh = self.sheet("H", pt, "structure")
        _, fsh = self.sheet("H", pt, "faces")
        pf = next(p for p in fsh.placed if p.piece.kind == "front")
        fpage = self.sheet("H", pt, "faces")[0]
        L = self.by["H"].parts[0]
        o = L.outline
        T = pat.TAB_IN
        checked = good = 0
        for pl in (p for p in sh.placed if p.piece.kind == "wall"):
            m = pl.piece.meta
            ring = o.rings[m["ring"]]
            for f in (0.1, 0.2, 0.3, 0.7, 0.8, 0.9):
                lx = m["body"] * f
                (px, py), (dx, dy) = ring.at(m["s0"] + lx)
                inw = o.inside((px - dy * 0.05, py + dx * 0.05), 0.0)      # one step into the material
                if not inw:
                    continue
                qx, qy = pl.xf((lx, T + 0.03))                              # on the strip, 0.03 in past the front fold
                wall = np.asarray(page.getpixel((int(qx * DPI), int(qy * DPI)))).astype(int)
                fx, fy = pf.xf((px - dy * 0.04, o.height - (py + dx * 0.04)))                          # the front face just inside that edge point
                face = np.asarray(fpage.getpixel((int(fx * DPI), int(fy * DPI)))).astype(int)
                checked += 1
                good += int(np.abs(wall - face).max()) <= 12        # (a label can sit on a point)
        self.assertGreaterEqual(checked, 6)
        self.assertGreaterEqual(good, 0.7 * checked)

    def test_cut_paths_do_not_depend_on_the_pattern(self):
        pt = pat.Pattern(pat.demo_pattern(256), 3.0)
        for ch in "Ha":
            plain = self.pages(ch, None)
            dressed = self.pages(ch, pt)
            self.assertEqual(len(plain), len(dressed))
            for p, q in zip(plain, dressed):
                self.assertEqual(p[0], q[0])
                self.assertEqual(p[4].svg(folds=True), q[4].svg(folds=True))
                self.assertNotEqual(np.asarray(p[3]).tobytes(), np.asarray(q[3]).tobytes() if q[6] != "x" else b"")

    def test_labels_and_folds_stay_readable(self):
        # --guides front with a dark pattern: the text halo (cream) and the white fold underlay must be on
        # the page (the default with a pattern puts the guides on the back: test_crafts_duplex.py)
        pt = pat.Pattern(Image.new("RGB", (32, 32), (40, 30, 90)), 3.0)
        page, sh = self.sheet("H", pt, "structure", guides="front")
        a = np.asarray(page).astype(int)
        cream = (np.abs(a[:, :, 0] - 255) < 2) & (np.abs(a[:, :, 1] - 250) < 2) & (np.abs(a[:, :, 2] - 236) < 2)
        green = (a[:, :, 1] > 130) & (a[:, :, 0] < 30) & (a[:, :, 2] < 30)
        self.assertGreater(int(cream.sum()), 3000)
        self.assertGreater(int(green.sum()), 3000)
        for pl in (p for p in sh.placed if p.piece.kind == "wall"):
            for pts, kind in pl.piece.folds[:2]:                        # the front and back fold lines
                (x0, y0), (x1, y1) = pl.xf(pts[0]), pl.xf(pts[1])
                mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                px, py = int(mx * DPI), int(my * DPI)
                # just off the line the pixel is the white underlay, not the dark pattern
                win = a[py - 6:py + 7, px - 6:px + 7]
                self.assertTrue(((win > 245).all(axis=2)).any(), pl.piece.id)
            break


@NEEDS
class ProjectTests(unittest.TestCase):
    def test_cut_files_are_byte_identical_with_and_without_a_pattern(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            pic = t / "pic.png"
            pat.demo_pattern(256).save(pic)
            common = ["letters", "Ha", "--font", str(FONT), "--height", "4", "--out", str(t)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(crafts_main(common + ["--date", "2026-01-01", "--slug", "plain"]), 0)
                self.assertEqual(crafts_main(common + ["--date", "2026-01-01", "--slug", "dressed", "--pattern", str(pic),
                                                       "--pattern-scale", "2"]), 0)
            a, b = t / "2026-01-01-plain", t / "2026-01-01-dressed"
            cuts = sorted(p.relative_to(a) for p in a.rglob("cut.svg"))
            self.assertGreaterEqual(len(cuts), 4)
            for rel in cuts:
                self.assertEqual((a / rel).read_bytes(), (b / rel).read_bytes(), str(rel))
            self.assertTrue((b / "pattern.png").exists())
            self.assertFalse((a / "pattern.png").exists())
            ja, jb = json.loads((a / "job.json").read_text()), json.loads((b / "job.json").read_text())
            self.assertNotIn("pattern", ja)
            self.assertEqual(jb["pattern"]["scale_in"], 2.0)
            self.assertEqual([p["id"] for p in ja["pages"]], [p["id"] for p in jb["pages"]])
            self.assertEqual([p["marks_in"] for p in ja["pages"]], [p["marks_in"] for p in jb["pages"]])
            # only the print changes
            self.assertNotEqual((a / "pages" / "h-sheet-1" / "print.pdf").read_bytes(),
                                (b / "pages" / "h-sheet-1" / "print.pdf").read_bytes())

    def test_cli_errors_and_warning(self):
        with tempfile.TemporaryDirectory() as t:
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = crafts_main(["letters", "H", "--font", str(FONT), "--out", t, "--pattern", str(Path(t) / "no.png")])
            self.assertEqual(rc, 2)
            self.assertIn("--pattern", err.getvalue())
            self.assertEqual(list(Path(t).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
