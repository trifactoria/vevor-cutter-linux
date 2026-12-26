"""vevor-pnc: fold/score lines are never cut, and plain sheets (job.json
labels "none") get no seam warning."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import pnc_fixtures as fx
from pnc import config, svgjob
from pnc.session import Session

CROSS_SEAM = "M4,5 L4,6"          # a red slit across y = 5.5 in


def svg_with(extra):
    base = fx.letter4_svg()
    return base.replace("</svg>", "\n".join(extra) + "\n</svg>")


def line(attrs, d="M1,7 L7,7"):
    return f'<path fill="none" stroke-width="0.01" {attrs} d="{d}"/>'


class FoldLines(unittest.TestCase):
    def test_green_strokes_are_folds(self):
        greens = ['stroke="green"', 'stroke="#008000"', 'stroke="#00FF00"', 'stroke="lime"',
                  'stroke="rgb(0, 128, 0)"', 'style="stroke:#008000;fill:none"']
        job = svgjob.load_svg(svg_with([line(a) for a in greens]))
        self.assertEqual(len(job.folds), len(greens))
        self.assertEqual(len(job.paths), len(fx.STICKERS))

    def test_data_fold_on_path_or_group(self):
        job = svgjob.load_svg(svg_with([
            line('stroke="red" data-fold="valley"'),
            '<g data-fold="mountain" stroke="black">' + line("") + line("", "M1,8 L7,8") + "</g>",
        ]))
        self.assertEqual(len(job.folds), 3)
        self.assertEqual(len(job.paths), len(fx.STICKERS))

    def test_group_stroke_is_inherited(self):
        job = svgjob.load_svg(svg_with(['<g stroke="green">' + line("") + "</g>",
                                        '<g stroke="green">' + line('stroke="red"', "M1,8 L7,8") + "</g>"]))
        self.assertEqual(len(job.folds), 1)
        self.assertEqual(len(job.paths), len(fx.STICKERS) + 1)    # the red child is cut

    def test_red_and_other_colours_still_cut(self):
        job = svgjob.load_svg(svg_with([line('stroke="red"'), line('stroke="#00a000"', "M1,8 L7,8")]))
        self.assertEqual(job.folds, [])
        self.assertEqual(len(job.paths), len(fx.STICKERS) + 2)

    def test_check_svg_prints_the_count(self):
        from pnc import __main__ as cli
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "x.svg"
            p.write_text(svg_with([line('stroke="green"'), line('data-fold="score"', "M1,8 L7,8")]))
            out = io.StringIO()
            with redirect_stdout(out):
                rc = cli.main(["check-svg", str(p)])
        self.assertEqual(rc, 0)
        self.assertIn("2 fold lines (not cut)", out.getvalue())


class SeamAndLabels(unittest.TestCase):
    def test_labels_none_skips_the_seam_check(self):
        text = svg_with([line('stroke="red"', CROSS_SEAM)])
        self.assertTrue(svgjob.load_svg(text).seam_warnings)
        self.assertTrue(svgjob.load_svg(text, labels="2x-half-letter").seam_warnings)
        job = svgjob.load_svg(text, labels="none")
        self.assertEqual(job.seam_warnings, [])
        self.assertIsNone(job.seam_y_mm)
        # an explicit seam still wins
        self.assertTrue(svgjob.load_svg(text, labels="none", seam_explicit=True, seam_y_in=5.5).seam_warnings)

    def session_for(self, labels):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d = fx.write_job(t.name, "card-job", svg_with([line('stroke="red"', CROSS_SEAM), line('stroke="green"')]))
        meta = json.loads((d / "job.json").read_text())
        meta["labels"] = labels
        (d / "job.json").write_text(json.dumps(meta))
        cfg = config.load(Path(t.name) / "cfg" / "config.json")
        s = Session(cfg, str(d), state_dir=Path(t.name) / "state")
        self.addCleanup(s.close)
        return s

    def test_session_uses_job_json_labels(self):
        s = self.session_for("none")
        st = s.state()
        self.assertEqual(st["job"]["seam_warnings"], [])
        self.assertEqual(st["job"]["folds"], 1)
        s2 = self.session_for("2x-half-letter")
        self.assertTrue(s2.state()["job"]["seam_warnings"])

    def test_page_shows_fold_count(self):
        html = (Path(svgjob.__file__).parent / "static" / "index.html").read_text()
        self.assertIn("fold lines (not cut)", html)


if __name__ == "__main__":
    unittest.main()
