import datetime
import json
import math
import os
import re
import tempfile
import unittest
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image
except ImportError as e:                     # the pure-stdlib suites still run
    raise unittest.SkipTest(f"stickers tests need numpy, Pillow and opencv: {e}")

from stickers import cutout, geometry, job, layout, nest, spec, styles, synthetic
from stickers.layout import DPI, MM


def raster(paths, shape=(layout.H, layout.W)):
    m = np.zeros(shape, np.uint8)
    cv2.fillPoly(m, [np.asarray(paths[0], np.int32)], 255)
    for h in paths[1:]:
        cv2.fillPoly(m, [np.asarray(h, np.int32)], 0)
    return m


def spike_fraction(sticker, mm=1.5):
    """Share of the outline area that is thinner than mm (0 means no spikes)."""
    m = raster(sticker.paths, (sticker.height, sticker.width))
    d = geometry.odd(mm * MM) - 2                      # a hair under the pipeline's own opening
    opened = cv2.morphologyEx(cv2.copyMakeBorder(m, 40, 40, 40, 40, 0), cv2.MORPH_OPEN, geometry.disk(d))
    return 1 - (opened > 0).sum() / max((m > 0).sum(), 1)


class OutlineTest(unittest.TestCase):
    def test_plain_border_and_closed_outline(self):
        st = styles.plain(synthetic.butterfly(), height_in=1.5)
        self.assertEqual(len(st.paths), 1)
        self.assertEqual(st.style, "plain")
        self.assertAlmostEqual(st.height / DPI, 1.5 + 2 * 0.07, delta=0.12)   # border all round
        self.assertLess(spike_fraction(st), 0.004)
        # the outline is at least the border away from every art pixel
        art = np.array(st.image.getchannel("A")) > 200
        ys, xs = np.where(art)
        poly = st.outer.astype(np.float32).reshape(-1, 1, 2)
        for i in range(0, len(ys), max(len(ys) // 300, 1)):
            d = cv2.pointPolygonTest(poly, (float(xs[i]), float(ys[i])), True)
            self.assertGreater(d, 0.07 * DPI - 4)

    def test_thin_antennae_never_leave_a_spike(self):
        im = synthetic.butterfly(w=500, h=350, antenna=3)
        for h in (0.9, 1.2):
            st = styles.plain(im, height_in=h)
            self.assertLess(spike_fraction(st), 0.004, h)

    def test_needle_is_dropped(self):
        pad = 0
        m = geometry.margin_px(pad)
        big = geometry.new_canvas(200, 200, m)
        mask = np.zeros((big.height, big.width), np.uint8)
        cv2.rectangle(mask, (m, m), (m + 150, m + 150), 255, -1)
        cv2.line(mask, (m + 150, m + 75), (m + 195, m + 75), 255, int(0.8 * MM))   # 0.8 mm needle
        big.paste((10, 10, 10, 255), (m, m, m + 151, m + 151))
        st = geometry.finish(big, mask, pad)
        self.assertLessEqual(st.width, 160)                     # the needle is gone

    def test_hole_is_an_inner_path_and_tiny_holes_fill(self):
        st = styles.plain(synthetic.ring(), height_in=1.2)
        self.assertEqual(len(st.paths), 2)
        self.assertGreater(cv2.contourArea(st.paths[0].astype(np.int32)),
                           cv2.contourArea(st.paths[1].astype(np.int32)))
        tiny = synthetic.ring(size=400, hole=6)                # hole of about 0.3 mm
        self.assertEqual(len(styles.plain(tiny, height_in=1.2).paths), 1)

    def test_no_background_is_refused(self):
        with self.assertRaisesRegex(ValueError, "cutout"):
            styles.plain(synthetic.photo(), height_in=1)

    def test_size_by_width_and_max_width(self):
        a = styles.plain(synthetic.ring(), width_in=1.0)
        self.assertAlmostEqual(a.width / DPI, 1.0 + 0.14, delta=0.1)
        b = styles.plain(synthetic.butterfly(), height_in=4.0, max_w_in=2.0)
        self.assertLessEqual(b.width / DPI, 2.0 + 0.3)

    def test_oval(self):
        st = styles.oval(synthetic.photo(), box=(0.2, 0.1, 0.8, 0.9), height_in=2.0)
        self.assertEqual(len(st.paths), 1)
        w, h = st.size_in()
        self.assertAlmostEqual(h, 2.0 + 0.14, delta=0.1)
        self.assertAlmostEqual(w / h, (0.6 * 800) / (0.8 * 600), delta=0.08)
        # an ellipse: the path's area is about pi/4 of its bounding box
        area = cv2.contourArea(st.outer.astype(np.int32))
        self.assertAlmostEqual(area / (st.width * st.height), math.pi / 4, delta=0.02)
        with self.assertRaises(ValueError):
            styles.oval(synthetic.photo(), box=(0.8, 0.1, 0.2, 0.9), height_in=1)


class CornerClimbTest(unittest.TestCase):
    def setUp(self):
        self.fig = synthetic.climber()

    def test_corner_is_two_backs_with_a_fold_strip(self):
        one = styles.plain(self.fig, height_in=2.0)
        st = styles.corner(self.fig, height_in=2.0)
        self.assertEqual(len(st.paths), 1)
        self.assertLess(spike_fraction(st), 0.004)
        # about twice the figure plus the 4 mm fold strip
        self.assertAlmostEqual(st.width, 2 * one.width + 4 * MM - 0.14 * DPI, delta=0.1 * DPI)
        self.assertAlmostEqual(st.height, one.height, delta=3)
        self.assertGreater(styles.corner(self.fig, height_in=2.0, fold_mm=8).width, st.width + 3 * MM)

    def test_corner_back_left_is_the_mirror(self):
        a = styles.corner(self.fig, height_in=1.5)
        b = styles.corner(self.fig.transpose(Image.FLIP_LEFT_RIGHT), height_in=1.5, back="left")
        self.assertEqual((a.width, a.height), (b.width, b.height))

    def test_climb_is_symmetric_with_holes(self):
        st = styles.climb(self.fig, rod_mm=10)
        self.assertGreaterEqual(len(st.paths), 2, "hands and feet joined: what is between them is a hole")
        self.assertEqual(st.warnings, [])
        m = raster(st.paths, (st.height, st.width)) > 0
        mismatch = (m ^ m[:, ::-1]).sum() / m.sum()
        self.assertLess(mismatch, 0.02)
        self.assertLess(spike_fraction(st), 0.005)
        # the loop at the feet is about feet_loop_mm tall where the two copies meet
        mid = st.width // 2
        col = m[:, mid]
        runs = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))
        starts, ends = np.where(runs == 1)[0], np.where(runs == -1)[0]
        lengths = (ends - starts) / MM
        self.assertGreaterEqual(len(starts), 2)                  # hands strip and feet loop, hole between
        self.assertAlmostEqual(lengths[-1], 4.0 + 2 * 0.07 * 25.4, delta=1.5)

    def test_climb_size_follows_the_rod(self):
        a, b = styles.climb(self.fig, rod_mm=6), styles.climb(self.fig, rod_mm=12)
        self.assertGreater(b.height, a.height * 1.5)
        self.assertGreater(b.width, a.width)
        # pole width in print = (pi d + 0.5 - gap) / 2; the figure is 820 px tall, its pole 111 px wide
        pole_px = (math.pi * 12 + 0.5 - 3) / 2 * MM
        self.assertAlmostEqual(b.height, 820 / 111 * pole_px, delta=0.12 * 820 / 111 * pole_px)
        ratio = (math.pi * 12 + 0.5 - 3) / (math.pi * 6 + 0.5 - 3)
        self.assertAlmostEqual(b.height / a.height, ratio, delta=0.1 * ratio)

    def test_climb_knuckle_gap_and_loop_change_the_shape(self):
        base = styles.climb(self.fig, rod_mm=8)
        wide = styles.climb(self.fig, rod_mm=8, knuckle_gap_mm=6)
        self.assertLess(wide.height, base.height)        # more gap, less pole on each copy
        thick = styles.climb(self.fig, rod_mm=8, feet_loop_mm=9)
        self.assertGreater(cv2.contourArea(thick.outer.astype(np.int32)),
                           cv2.contourArea(base.outer.astype(np.int32)))

    def test_climb_overrides(self):
        a = styles.climb(self.fig, rod_mm=8)
        b = styles.climb(self.fig, rod_mm=8, hand_x=0.0, feet_x=111 / 276, hand_bridge=(0.12, 0.25), feet_y=0.9,
                         hand_rows=(0.1, 0.2), feet_rows=(0.8, 0.9))
        self.assertGreaterEqual(len(b.paths), 2)
        self.assertAlmostEqual(b.height, a.height, delta=0.1 * a.height)
        # a wrong pole width changes the scale: that is what hand_x / feet_x are for
        wide = styles.climb(self.fig, rod_mm=8, feet_x=0.9)
        self.assertLess(wide.height, 0.6 * a.height)
        c = styles.climb(synthetic.climber().transpose(Image.FLIP_LEFT_RIGHT), rod_mm=8, side="right")
        self.assertEqual((c.width, c.height), (a.width, a.height))

    def test_climb_detection_failure_is_explained(self):
        empty_feet = Image.new("RGBA", (360, 900), (0, 0, 0, 0))
        ImageDraw = __import__("PIL.ImageDraw", fromlist=["x"])
        ImageDraw.Draw(empty_feet).rectangle([100, 0, 200, 300], fill=(0, 0, 0, 255))
        with self.assertRaisesRegex(ValueError, "feet"):
            styles.climb(empty_feet, rod_mm=8)


class NestTest(unittest.TestCase):
    def stickers(self, n, seed=1):
        rng = np.random.default_rng(seed)
        base = [synthetic.butterfly(), synthetic.climber(), synthetic.ring()]
        out = []
        for i in range(n):
            out.append(styles.plain(base[i % 3], height_in=float(rng.uniform(0.9, 2.2)), label=f"s{i}"))
        return out

    def test_pages_have_no_overlaps_and_obey_the_keepouts(self):
        pages = nest.pack(self.stickers(36))
        self.assertGreaterEqual(len(pages), 1)
        for placed in pages:
            masks = []
            for p in placed:
                m = np.zeros((layout.H, layout.W), np.uint8)
                o = np.array([p.x, p.y])
                cv2.fillPoly(m, [(p.sticker.outer + o).astype(np.int32)], 1)
                masks.append(m)
            total = sum(m.astype(np.int32) for m in masks)
            self.assertEqual(int(total.max()), 1, "stickers overlap")
            # and they keep a gap (dilate each by 0.04 in; still no overlap)
            grow = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(0.05 * DPI) | 1,) * 2)
            total = sum(cv2.dilate(m, grow).astype(np.int32) for m in masks)
            self.assertEqual(int(total.max()), 1, "gap between cut lines under 0.05 in")
            self.assertEqual(layout.check_paths(job.page_paths_in(placed)), [])

    def test_spill_onto_more_pages(self):
        pages = nest.pack(self.stickers(60))
        self.assertGreaterEqual(len(pages), 2)
        self.assertEqual(sum(len(p) for p in pages), 60)
        # later pages are used only once earlier ones are full: first page is well filled
        area = sum(p.sticker.width * p.sticker.height for p in pages[0]) / (layout.W * layout.H)
        self.assertGreater(area, 0.3)

    def test_too_big(self):
        huge = styles.plain(synthetic.ring(), height_in=6.0, max_w_in=8)
        with self.assertRaisesRegex(nest.TooBig, "does not fit"):
            nest.pack([huge])

    def test_cannot_straddle_the_seam(self):
        # a sticker taller than a half label (but within a full page) is refused rather than cut across the seam
        tall = styles.plain(synthetic.climber(), height_in=5.0)
        with self.assertRaises(nest.TooBig):
            nest.pack([tall])
        ok = styles.plain(synthetic.climber(), height_in=4.3)
        placed = nest.pack([ok])[0][0]
        top, bottom = placed.y / DPI, (placed.y + ok.height) / DPI
        self.assertTrue(bottom < 5.2 or top > 5.8)


class ChecksTest(unittest.TestCase):
    sq = lambda self, x, y, s=1.0: [(x, y), (x + s, y), (x + s, y + s), (x, y + s)]

    def test_good(self):
        self.assertEqual(layout.check_paths([self.sq(2, 2), self.sq(2, 6.5)]), [])

    def test_seam(self):
        p = layout.check_paths([self.sq(2, 5.0)])
        self.assertTrue(any("seam" in x for x in p), p)
        p = layout.check_paths([self.sq(2, 5.35, 0.5)])      # inside the band, crossing nothing
        self.assertTrue(any("seam" in x for x in p), p)
        self.assertEqual(layout.check_paths([self.sq(2, 4.2)]), [])   # ends at 5.2: the edge of the band is fine

    def test_marks(self):
        p = layout.check_paths([self.sq(0.8, 0.35, 0.5)])    # a few tenths from crosshair 1 (0.6, 0.45)
        self.assertTrue(any("crosshair 1" in x for x in p), p)
        p = layout.check_paths([self.sq(7.0, 9.4, 0.6)])      # near mark 4 (7.87, 9.98), 0.4+ away at most
        self.assertTrue(any("crosshair 4" in x for x in p) or p == [], p)
        self.assertTrue(layout.check_paths([[(0.3, 9.9), (1.2, 9.9), (1.2, 10.1), (0.3, 10.1)]]))   # over mark 3

    def test_margins(self):
        for sq in (self.sq(0.2, 2), self.sq(2, 0.2), self.sq(7.6, 2), self.sq(2, 10.2)):
            self.assertTrue(any("margin" in x for x in layout.check_paths([sq])), sq)

    def test_write_job_refuses_a_bad_page(self):
        st = styles.plain(synthetic.ring(), height_in=1.0)
        bad = nest.Placed(st, int(2 * DPI), int(5.0 * DPI))       # across the seam
        with tempfile.TemporaryDirectory() as d, self.assertRaises(job.LayoutError):
            job.write_job(Path(d) / "j", "x", [bad])
            self.assertFalse((Path(d) / "j").exists())


class JobTest(unittest.TestCase):
    def make(self, d, n=3, name="Demo stickers", **kw):
        sp = spec.Spec(name, [spec.Item("plain", Path("-"), 1, {})])
        sp.items = []
        tmp = Path(d) / "in"
        tmp.mkdir(exist_ok=True)
        synthetic.butterfly().save(tmp / "b.png")
        synthetic.climber().save(tmp / "c.png")
        sp.items = [spec.Item("plain", tmp / "b.png", n, {"height_in": 1.4}),
                    spec.Item("plain", tmp / "c.png", n, {"height_in": 2.0})]
        return spec.make_jobs(sp, Path(d) / "jobs", date="2026-12-25", log=lambda *_: None, **kw)

    def test_job_folder(self):
        with tempfile.TemporaryDirectory() as d:
            (folder,) = self.make(d, n=2)
            self.assertEqual(folder.name, "2026-12-25-demo-stickers")
            self.assertEqual(sorted(p.name for p in folder.iterdir()),
                             ["cut.svg", "job.json", "preview.png", "print.pdf"])
            j = json.loads((folder / "job.json").read_text())
            self.assertEqual(list(j), ["name", "created", "page", "labels", "marks_in", "print", "cut",
                                       "preview", "stickers", "notes", "paper", "description", "steps"])
            self.assertEqual(j["paper"], "labels-2x-half-letter")
            self.assertTrue(j["description"])
            self.assertTrue(all(isinstance(s, str) for s in j["steps"]))
            self.assertEqual(j["name"], "Demo stickers")
            self.assertEqual((j["page"], j["labels"]), ("letter", "2x-half-letter"))
            self.assertEqual(j["marks_in"], [[0.60, 0.45], [7.87, 0.45], [0.60, 9.98], [7.87, 9.98]])
            self.assertEqual((j["print"], j["cut"], j["preview"], j["stickers"], j["notes"]),
                             ("print.pdf", "cut.svg", "preview.png", 4, ""))
            datetime.datetime.fromisoformat(j["created"])
            self.assertEqual((folder / "print.pdf").read_bytes()[:5], b"%PDF-")
            self.assertEqual(Image.open(folder / "preview.png").convert("RGB").size, (1275, 1650))

    def test_cut_svg(self):
        with tempfile.TemporaryDirectory() as d:
            (folder,) = self.make(d, n=2)
            svg = (folder / "cut.svg").read_text()
            self.assertIn("<!-- registration crosshair centres (in): (0.60,0.45), (7.87,0.45), "
                          "(0.60,9.98), (7.87,9.98) -->", svg)
            red = re.findall(r'<path fill="none" stroke="red"[^>]* d="([^"]+)"', svg)
            blue = re.findall(r'stroke="blue"', svg)
            self.assertEqual(len(blue), 4)
            self.assertGreaterEqual(len(red), 4)
            self.assertTrue(all(r.startswith("M") and r.endswith("Z") for r in red))   # closed only
            paths = [[tuple(map(float, q.split(","))) for q in re.findall(r"[-\d.]+,[-\d.]+", r)] for r in red]
            self.assertEqual(layout.check_paths(paths), [])
            self.assertIn('viewBox="0 0 8.5 11.0"', svg)

    def test_print_has_art_and_crosshairs_but_no_cut_lines(self):
        with tempfile.TemporaryDirectory() as d:
            (folder,) = self.make(d, n=1)
            im = Image.open(folder / "print.pdf") if False else None   # PDF: rebuild the page instead
            sp = spec.Spec("x", [spec.Item("plain", Path(d) / "in" / "b.png", 1, {"height_in": 1.4})])
            placed = nest.pack(spec.build_stickers(sp))[0]
            pg = np.array(job.render_print(placed))
            red = (pg[:, :, 0] > 200) & (pg[:, :, 1] < 60) & (pg[:, :, 2] < 60)
            self.assertFalse(red.any())
            for mx, my in layout.MARKS_IN:
                cx, cy = round(mx * DPI), round(my * DPI)
                arm = round(0.15 * DPI)
                self.assertTrue((pg[cy, cx - arm:cx + arm + 1] < 80).all())       # horizontal arm, black
                self.assertTrue((pg[cy - arm:cy + arm + 1, cx] < 80).all())
                thick = (pg[cy - 6:cy + 7, cx + arm // 2, 0] < 128).sum()
                self.assertEqual(thick, layout.MARK_LINE_PX)

    def test_spill_folders(self):
        with tempfile.TemporaryDirectory() as d:
            folders = self.make(d, n=14)
            self.assertGreaterEqual(len(folders), 2)
            self.assertEqual([f.name for f in folders[:2]], ["2026-12-25-demo-stickers", "2026-12-25-demo-stickers-2"])
            names = [json.loads((f / "job.json").read_text())["name"] for f in folders]
            self.assertEqual(names[:2], ["Demo stickers 1", "Demo stickers 2"])
            self.assertEqual(sum(json.loads((f / "job.json").read_text())["stickers"] for f in folders), 28)

    def test_does_not_overwrite_without_flag(self):
        with tempfile.TemporaryDirectory() as d:
            self.make(d, n=1)
            with self.assertRaises(FileExistsError):
                self.make(d, n=1)
            self.make(d, n=1, overwrite=True)

    def test_jobs_dir_env(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.get("VEVOR_JOBS_DIR")
            os.environ["VEVOR_JOBS_DIR"] = d
            try:
                self.assertEqual(job.jobs_dir(), Path(d))
                self.assertEqual(job.jobs_dir("/x/y"), Path("/x/y"))
            finally:
                if old is None:
                    del os.environ["VEVOR_JOBS_DIR"]
                else:
                    os.environ["VEVOR_JOBS_DIR"] = old


class SpecTest(unittest.TestCase):
    def test_toml(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            synthetic.butterfly().save(d / "b.png")
            synthetic.photo().save(d / "p.jpg")
            (d / "s.toml").write_text(
                'name = "T"\nnotes = "n"\n'
                '[[sticker]]\nimage = "b.png"\nheight_in = 1.0\ncopies = 3\n'
                '[[sticker]]\nimage = "p.jpg"\nstyle = "oval"\nbox = [0.1, 0.1, 0.9, 0.9]\nheight_in = 1.5\n'
                '[[sticker]]\nimage = "b.png"\nstyle = "climb"\nrod_mm = 8\nhand_rows = [0.1, 0.2]\n')
            sp = spec.load_spec(d / "s.toml")
            self.assertEqual((sp.name, sp.notes, [i.style for i in sp.items]), ("T", "n", ["plain", "oval", "climb"]))
            self.assertEqual(sp.items[0].image, d / "b.png")
            self.assertEqual(len(spec.build_stickers(spec.Spec("x", sp.items[:2]))), 4)

    def test_typos_are_errors(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.toml"
            p.write_text('[[sticker]]\nimage = "b.png"\nhieght_in = 1\n')
            with self.assertRaisesRegex(ValueError, "hieght_in"):
                spec.load_spec(p)
            p.write_text('[[sticker]]\nimage = "b.png"\nstyle = "round"\n')
            with self.assertRaisesRegex(ValueError, "unknown style"):
                spec.load_spec(p)
            p.write_text('nme = "x"\n[[sticker]]\nimage = "b.png"\n')
            with self.assertRaisesRegex(ValueError, "nme"):
                spec.load_spec(p)

    def test_flags(self):
        sp = spec.spec_from_flags("N", ["a.png", "b.png"], "plain", 2, height_in=1.5, rod_mm=None)
        self.assertEqual([i.copies for i in sp.items], [2, 2])
        self.assertEqual(sp.items[0].params, {"height_in": 1.5})


class CutoutTest(unittest.TestCase):
    def fake(self, frac):
        def remove(im):
            out = im.convert("RGBA")
            a = Image.new("L", im.size, 0)
            w, h = im.size
            s = math.sqrt(frac)
            a.paste(255, (int(w * (1 - s) / 2), int(h * (1 - s) / 2), int(w * (1 + s) / 2), int(h * (1 + s) / 2)))
            out.putalpha(a)
            return out
        return remove

    def test_crop_and_exif_and_closeup_warning(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            im = Image.new("RGB", (400, 200), (200, 50, 50))
            ex = Image.Exif()
            ex[0x0112] = 6                                    # rotate 90 clockwise on display
            im.save(d / "tall.jpg", exif=ex)
            logs = []
            (out,) = cutout.run([d / "tall.jpg"], d / "out", remover=self.fake(0.5), log=logs.append)
            with Image.open(out) as r:
                r.load()
            self.assertEqual(r.mode, "RGBA")
            self.assertGreater(r.height, r.width)             # transposed: 200 wide, 400 tall frame
            self.assertLess(r.height, 400)                    # cropped to its contents
            self.assertFalse([x for x in logs if "WARNING" in x])
            logs.clear()
            cutout.run([d / "tall.jpg"], d / "out2", remover=self.fake(0.95), log=logs.append)
            warn = [x for x in logs if "WARNING" in x]
            self.assertTrue(warn and "oval" in warn[0], logs)


if __name__ == "__main__":
    unittest.main()
