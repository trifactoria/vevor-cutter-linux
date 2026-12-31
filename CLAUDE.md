# vevor-linux-cutter

Drives a VEVOR SK720T USB vinyl cutter (VID:PID `0483:5750`, HPGL, no
optical eye, no contour-cut support) from Linux.

- `vevor-cut/src/vevor-cut.c`: C libusb sender. Writes HPGL to bulk OUT
  endpoint 0x02 in 16-byte chunks. It wraps every file in a prelude
  (`PU0,0; IN; PA;`) and a trailer (`PU0,0;`), so each call starts and ends
  at the origin. OUT only: it never reads from the device.
- The Inkcut route (`vevor-cut`, the Inkcut patches, the wizard) is legacy:
  it still works, new work goes into `pnc/`.
- `inkcut-patches/device/`: modules copied into a pip-installed Inkcut 2.1.7
  by `scripts/patch-inkcut-calibration.sh` (three-cut calibration wizard).
  `scripts/patch-inkcut-vevor-transport.sh` adds the `VEVOR USB` transport,
  which spools HPGL and runs `vevor-cut --force FILE`.
- `docs/calibration-audit.md`: what works and what does not in the wizard.
- `docs/print-and-cut.md`: design for print-then-cut with manual 3-point
  registration. `docs/hardware-test-script.md`: a guide for checking your own
  cutter (results from the tested SK720T are in the design's status note).
- `pnc/`: `vevor-pnc`, the print-and-cut tool (stdlib Python, plus pyusb for
  the cutter). `svgjob` (SVG to page-mm polylines, marks, seam check),
  `affine`, `toolpath` (order, overcut, blade offset), `hpgl`, `usbcutter`
  (`Cutter` interface, `UsbCutter` on pyusb, `SimulatedCutter`), `session`
  (tracked position, marks, jog, cut thread), `server` + `static/index.html`
  (local page on 127.0.0.1:8765), `simulate`, `preview` (PNG without
  libraries), `library` (job folders in `~/Stickers/jobs/` or
  `$VEVOR_JOBS_DIR`, `lp` print command, `xdg-open`; runners injectable).
  Registration: 4 corner marks (1 TL, 2 TR, 3 BL, 4 BR; old 3-mark sheets
  work), quick (marks 1+4, similarity + saved `machine_calibration`) or full
  (least squares, residuals, saves the calibration). v3: `papers` (job.json
  `paper`, old `labels` mapped; seam check on label sheets only), project
  cards (`description`, `steps`, `instructions.pdf`), a step-by-step cutting
  flow in the page, vinyl jobs (`Session(vinyl=True)` / `paper: vinyl` /
  `serve FILE.svg --vinyl`: no marks, true size, offset, weed box) and the
  true-size calibration (`affine.true_size_*`, saved as
  `true_size_calibration` by a full registration of the built-in Calibrate
  size sheet; `calsheet` writes `pnc/builtin/`, ids `builtin-*`). Demo jobs
  in `test-svg/jobs/`. Launcher `scripts/vevor-pnc` (runs `uv run --with pyusb`),
  installed by `scripts/install-pnc.sh` as a symlink in `~/.local/bin`.
  Config `~/.config/vevor-pnc/config.json`, logs
  `~/.local/state/vevor-pnc/` (`VEVOR_PNC_CONFIG_DIR`/`VEVOR_PNC_STATE_DIR`
  override them, as the tests do).
- Multi-page projects: a job folder may list `pages` in job.json (`id`,
  `title`, `description`, `cut`, `print`, `print_page`, `preview`, `paper`,
  `stickers`, `steps`, `marks_in`); a page's keys override the job's, files
  are relative to the folder (`pages/<id>/cut.svg`), and a job without
  `pages` is one page, unchanged. `library.resolve(path, page)`,
  `Session.load(..., page=)`, `/api/load-job` and `/api/print` take the page;
  `cut_key` gets a `|<page>` part; loading a page resets the registration.
  Makers: `stickers.job.write_project` / `combine_jobs`,
  `vevor-stickers jars --styles classic,pill,chamfer`,
  `vevor-stickers combine JOB... --name N --slug S`. How-to:
  `docs/multi-page-projects.md`.
- Phone access: `scripts/install-pnc-phone.sh` writes the systemd user unit
  `vevor-pnc.service` (`serve --no-open --port 3170 --allow-host <tailnet
  name>`, 127.0.0.1 only) and runs `tailscale serve --bg --https=8460
  http://127.0.0.1:3170` (tailnet only, never funnel). `server` answers only
  localhost and `--allow-host` names (Host header, and Origin on POSTs).
- Cut safety (server-side, tested in `tests/test_pnc_phone.py`): `Session.cut`
  needs `registration_complete()` (every required mark set with `set_mark`
  since the job was loaded, tracked in `registered_marks`; vinyl exempt) and,
  when the page sends `expect`, a matching `cut_key()` (job + paper). The page
  has a fixed stop bar on every view while busy, and a "Cutter not connected"
  banner from `usbcutter.device_present()` (sysfs only, never opens the
  device; `$VEVOR_PNC_SYSFS` overrides). 390 px shots:
  `scripts/pnc-phone-screenshots.py`.
- `stickers/`: `vevor-stickers`, images to print-and-cut sticker job folders
  (cutout, outlines, nesting) and `vevor-stickers jars` (pantry jar labels,
  8 per sheet). The tests need numpy, Pillow and opencv and skip without them.
  `stickers/artlabels.py`: ten shaped jar-label styles (`jars --styles art`), Pacifico bundled in
  `stickers/fonts/`; geometry rules in `tests/test_artlabels.py`, picture from
  `scripts/jar-art-contact-sheet.py`.
- `stickers/nouveau.py`: `vevor-stickers nouveau labels|tags`: Art Nouveau jar labels (6 pages,
  label sheet, Fondamento font bundled) and cardstock hang tags (6 pages, 2.85 x 1.8 in, plus the upright leaf 1.8 x 2.85 in with a 4 mm hole, `--add-to FOLDER` adds pages in place; slots
  5 x 10 mm, `cardstock-65lb`, no seam check: `layout.check_paths(seam=False)`,
  `write_project(paper=)`). `docs/hang-tags.md`, tests `tests/test_nouveau.py`, picture
  `scripts/nouveau-contact-sheet.py`.
- `stickers/trace.py`: `vevor-stickers trace IMAGE... [--copies N] [--width-in W] [--paper labels|cardstock|vinyl]
  [--border MM]`: a picture of flat art on a white background to a multi-page project (one page per picture):
  the art is everything not background-coloured and joined to the picture's edge (OpenCV, no models), islands
  filled (real holes >= 6 mm wide and 60 mm2 kept), smoothed, grown by the border, Douglas-Peucker. Detached pieces:
  `Traced.n_outer` (nest.footprint fills them all). Vinyl pages: no marks, no print.pdf. `docs/image-stickers.md`,
  tests `tests/test_trace.py` (synthetic pictures; the six sample pictures from `$VEVOR_TRACE_PICTURES` if present),
  before/after pictures `scripts/trace-pictures.py IMAGE_DIR OUT_DIR`.
- `stickers/leaves.py`: `vevor-stickers leaves SHEET.png... --names "A,B,.." [--leaf-names] [--width-in 1.8]
  [--max-height-in 3] [--font] [--paper cardstock-65lb]`: leaf-shaped hang tags from sheets of leaf pictures
  (3 x 2, cream plate in each, stem hole): split into leaves, find the plate ellipse, paint it clean, fit the
  name, trace with `trace_image(keep_holes_near_top=True, bg_tol=10)` (the stem hole is cut, enlarged to 4 mm
  if under 3.5 mm, 2 mm of paper round it). One page per leaf type. `docs/leaf-labels.md`, tests
  `tests/test_leaves.py`, pictures `scripts/leaf-pictures.py OUT_DIR SHEET...`.
- `stickers/collection.py`: `vevor-stickers collection SHEET.png [--names] [--paper labels|cardstock-65lb] [--font marcellus|fondamento|FILE]`:
  a sheet of separate decorative pieces to three new projects: `nouveau-labels-by-shape` (a page per label shape, all names),
  `nouveau-labels-mixed-set` (page A/B: every name its own shape, one sheet each, scaled together), `nouveau-lid-stickers`
  (ornaments, flourishes, medallions). Split = paper colour flooded from the edge + watershed; plate by cream colour
  (ellipse/pill/rounded-rect/lens/free); `trace_image(art_mask=)`; `quality_check` (no crossing, 1.5 mm margin, no tip under
  1.5 mm). Marcellus bundled (OFL), ink #183E2E. `docs/collection-labels.md`, tests `tests/test_collection.py` (drawn sheet; the real
  one from `$VEVOR_COLLECTION_SHEET` if present), pictures `scripts/collection-pictures.py OUT_DIR SHEET`.
- Clean cut lines and twine holes (`trace.py`, `collection.py`): `trace_image(clean=True)` / `refine_art_mask` (Lab
  distance from the paper colour, 0.5 x Otsu on the edge band, specks, close 0.4 mm, fill, erode 0.2 mm),
  `smooth_closed` / `smooth_mask` (1 mm resample, gaussian 1.2 mm, corners over 60 degrees kept), 0.9 mm border for
  the collection (`collection.BORDER_MM`), simplify 0.12 mm; leaves use it too. `collection.plan_twine` /
  `make_sticker(twine=True)` / `vevor-stickers collection --hole|--no-hole`: 4 mm hole 2.5 mm from plate and cut edge,
  a 9 mm ear when there is no room; four projects now (by shape, mixed set with extra "with twine holes" pages,
  lid stickers, `nouveau-hang-tags` on cardstock). Tests `tests/test_collection.py` (CleanOutline, Twine),
  pictures `scripts/collection-clean-pictures.py`, `docs/collection-labels.md`.
- `photos/`: `vevor-photos LAYOUT.json | --image F --size WxH [--bleed IN]`: cropped pictures at true size (print.pdf written by
  `photos/pdfimg.py`, JPEG embedded as-is) + rectangle/rounded cut lines (+ a 1 x 1 in test square only with `--test-square` / `"test_square": true`; no room = warning; convenience checks are stderr warnings, `--no-test-square` is a no-op), the sticker crosshairs
  (`stickers.layout`), paper `photo-glossy` (pnc/papers.py, not cut-tested). Tests `tests/test_photos.py`, pictures
  `scripts/photos-pictures.py`. `--tabs` / `"tabs"` (`--tab-gap` 0.02 in = 0.5 mm, `--tab-cut` 0.5 in, `--tabs-off` / `--closed-cuts`; on by default, see the perforation rule below): photos cut as a
  perforation (`stickers/perforate.py`, `Piece.cut_paths`, open paths in cut.svg via `stickers.job.cut_svg(closed=)`; a bridge
  centred on each straight side, none inside the corner radius; the test square comes closed + perforated). `--carrier WxH
  [--carrier-offset X,Y]` / `"carrier"`: sheet taped on a carrier, cut.svg and marks in carrier coordinates, paper
  `photo-glossy-carrier`, cuts only inside the sheet, grip warning under 1 in (not measured). Pictures
  `scripts/photos-tabs-pictures.py`.
- `photos/pack.py` + `vevor-photos --plan LAYOUT.json`: MaxRects packer (90 degree turns, several orders/heuristics,
  `keep_order`), shared by the plan (JSON only: placements, not fitted, free rects, standard frames that still fit)
  and the job maker (`job.place`, `add_test_square`, `Setup`). `--registration corners` (default; no crosshairs, the
  sheet's corners are marks 1-4, margin 0.15 in, `--sheet WxH`) or `crosshairs`. pnc `corners` mode (`Session.skip_mark`,
  `mark_status`, `/api/skip-mark`): points 1 and 4 required, 2 and 3 predicted/set/skipped; tests
  `tests/test_photos_plan.py`, `tests/test_pnc_corners.py`, pictures `scripts/photos-fit-pictures.py`,
  `scripts/pnc-corners-screenshots.py`.
  A photos job folder is a normal pnc job (library card, preview, Corners registration, print, cut, also
  with `--tabs` and `--carrier`): tests `tests/test_photos_pnc.py` (over HTTP, simulated cutter, dry-run print).
- `crafts/`: `vevor-crafts`, paper crafts as print-and-cut jobs (see
  `crafts/README.md`). Images and texts come from the user's own config
  directory, never from the repo.
- `crafts/letters.py` + `letterparts.py` + `fontglyphs.py` + `thinfeat.py`: `vevor-crafts letters TEXT
  [--font F.ttf]`, large 3D paper letters from any font (fontTools reads the outlines; no `--font` = the
  bundled Poppins Bold capitals in `letter_glyphs.json` from `scripts/make-letter-glyphs.py`; Shrikhand
  OFL also in `crafts/fonts/`). `letters.Word`: one scale for the whole word (descender to top =
  `--height`, shrinks as a whole to fit a sheet), case kept, glyph parts (`group_parts`). Thin parts
  below `--min-feature` (7 mm at final size) are thickened, trimmed or listed (`--thin`, raster
  morphology on OpenCV, no shapely). Per glyph a page group (`group` / `group_title` page keys: the
  page grid picks a group first): front, mirrored back (`cardstock-80lb`), wall strips (segments <=
  8.7 in, V-notch tabs; tight inside curves < 0.2 in: no tab, a fold) and ribs (`cardstock-100lb`).
  Depth default 1.5 in. Job folder also has `word-preview.png`, `word-assembled.png`,
  `thin-features.png`, `warnings` in job.json. `docs/paper-letters.md`, tests
  `tests/test_crafts_letters.py` and `tests/test_crafts_fontletters.py` (neutral word "Hay"),
  pictures `scripts/letters-font-pictures.py [WORD] [OUT]` and `scripts/letters-contact-sheet.py`.
- `crafts/pattern.py`: `vevor-crafts letters TEXT --pattern IMAGE [--pattern-scale 3]`: the picture printed on the
  faces (back = mirror) and the wall strips (continuing over the front edge) in one word-wide coordinate system,
  mirrored tiles, halo on labels and white underlay on folds; glue tabs and ribs plain; cut files unchanged
  (byte-identical). `demo_pattern()` is the drawn stand-in for tests and docs pictures (never commit a
  user's picture). `docs/paper-letters.md`, tests `tests/test_crafts_pattern.py`, pictures
  `scripts/letters-pattern-pictures.py`.
- `crafts/duplex.py`: guides on the back. `letters --guides back|front` (back is the default with
  `--pattern`) `--duplex long|short`: `print.pdf` = clean front (pattern + 4 marks only),
  `print-duplex.pdf` = front + back page (outlines, hatched tabs, folds with mountain/valley swapped,
  labels, "behind mark N"); flip long = (8.5 - x, y), short = (x, 11 - y); cut.svg unchanged.
  job.json `duplex`, `guides`, page `print_duplex`. `write_job(duplex=)` / `vevor-crafts dodeca|card-xmas
  --duplex long`. If a real print's back comes out turned 180 degrees, switch the edge (the page's "Flip on",
  config `duplex_edge`). `docs/duplex-and-printing.md`, tests `tests/test_crafts_duplex.py`, pictures
  `scripts/letters-duplex-pictures.py` (word "Lucky").
- `crafts/assembly.py`: per-letter assembly pages in `instructions.pdf` and `instructions-<tag>.pdf` (job.json
  `letter_instructions`, also `text`, `font_file`): parts drawn as their guide side looks (mirrored, names as printed)
  + checklist, a map (face pattern side down = mirrored; numbered points, strip bands with order arrows, joints, ribs,
  3/4 view, tricky spots from the checks), steps with pictures (tray views). `letters --instructions-only FOLDER`
  rewrites only the PDFs after checking every cut.svg is byte-identical. Rib backs say "tabs toward the top/bottom".
  `docs/paper-letters.md`, tests `tests/test_crafts_assembly.py`, pictures `scripts/letters-assembly-pictures.py`.
- Glue layout of the letters: `letters --tabs v` (default; job.json `"tabs"`, a job without it is classic, also
  for `--instructions-only`) puts flaps on both faces along straight runs (>= 0.8 in, `letterparts.straight_runs`,
  `plan_flaps`; face cut with flaps = `face_with_flaps`, flaps in `Piece.tabs`, folds mountain) and V-cut teeth on
  the wall strip along curves (`v_tab_spans`: width from the local radius, chord sag <= 0.5 mm; V cut 2T tan(phi/2)
  + 1 mm on convex curves, 1.5 mm on concave; shortened teeth >= 4 mm). Spans are `(b0, b1, f0, f1, h, kind)`;
  `Letter.v_plan` ([TabPlan]), `Letter.strip_lengths()` (strip fold = outline per segment, checked in `verify`
  for both layouts), `coverage` (glued once), `bent_overlaps` / `bent_gaps` (teeth folded as rigid paper on their
  chords). `--tabs classic` is byte-identical to before (`Letter` defaults to classic; `Word`/`build_project`
  default to v; a face too big with flaps falls back to `flaps=False`). Pictures `crafts/tabviews.py`,
  `scripts/letters-tabs-pictures.py`; tests `tests/test_crafts_vtabs.py`; `docs/paper-letters.md`.
- Flat bottoms: `letters --flat-base [IN]` (default 0.35; `crafts/flatbase.py`, job.json `flat_base_in`,
  `standing`). Each part is cut flat (`cut_part`: a flat bar >= 1 in only trued up 1 mm, else IN up, deeper
  to 1 in wide, max 1 in); `Outline(flats=)` starts the outer ring at the base's left corner, `bases` holds the
  arc spans; the base is its own wall segment W1 (`meta["base"]`, `Letter.base_pieces`, no face flaps there,
  J tabs fold at the corners, `choose_splits_bases` never splits inside a tooth). 2D standing check
  `flatbase.stability` (face centroid over the contact span); a FOOT (`kind "foot"`, folded double plate,
  `Letter(foot="auto"|False|span)`) when the margin is under 0.15 in. Without `--flat-base` nothing changes.
  `docs/paper-letters.md`, tests `tests/test_crafts_flatbase.py`, pictures `scripts/letters-flatbase-pictures.py`.
- pnc printing by part and state: `library.print_plan(folder, scope=page|group|unprinted|all, page)`
  (batches by paper in first-appearance order), `print_runs` (duplex files with `sides=two-sided-*-edge`,
  several files in one lp job, shared-PDF pages as a page list), `/api/print-plan`, `/api/print` with
  `pages` + `side` (duplex|front), `/api/page-state`, `/api/duplex-edge`. `pnc-state.json` in the job
  folder (printed/cut ISO times per page, `_job` for one-page jobs; never in the repo:
  `library.state_writable`): a print marks printed (not a dry run), a finished cut marks cut. Tests
  `tests/test_pnc_printstate.py`.
- `pnc/mark4.py`: "Move to expected mark 4". Completed, unrefused registrations with marks 1 and 4 record
  the mark 1 -> mark 4 head movement, paper and page distance in `mark4-history.json` beside the config
  (none without `cfg["_path"]`); prediction = per-axis median of the last 5 on the same paper (any paper
  else), scaled by the page distance ratio, nominal layout without history. `Session.expected_mark4()`
  (state `expected_mark4`, needs mark 1 set in this run + arrows confirmed), `goto_expected` /
  `/api/goto-expected` (goto's bounds). Tests `tests/test_pnc_mark4.py`, screenshots
  `scripts/pnc-duplex-screenshots.py`.
- Perforation rule (`stickers/perforate.py`, `pnc/papers.py` `backed`): material without an adhesive backing (plain,
  cardstock, photo paper, carrier; unknown paper keys count as not backed) is cut as a perforation by default, backed
  material (vinyl, label sheets) keeps closed cuts, byte-identical to before. ONE helper: `wants_perforation(paper,
  forced)`; `perforate_paths(paths, folds)` / `perforate_outline` for makers that hold polylines (straight runs >= 1 in get
  1/2/3 bridges of 0.02 in, none within 0.25 in of a corner; no bridge at all -> two on the longest corner-to-corner
  stretch; fold lines, flaps (outline stretches leaving a fold line and returning to it), edges on a fold, holes and open
  paths stay as they are; unsafe pieces stay closed and are listed in `Report.left_closed`). Callers: `stickers.job.
  write_page_files/write_project(paper, perforate)` (flags `--tabs` / `--tabs-off|--closed-cuts` via
  `perforate.set_forced`), `crafts.common.CutSheet.svg(perforate=)` + `write_job(perforate=)` + `letters.build_project(
  perforate=)` (`--perforate` / `--closed-cuts`; job/page key `"perforated"`, `--instructions-only` honours it),
  `photos` (default `Tabs()` when the paper is not backed). Tests `tests/test_perforation.py`, pictures
  `scripts/perforation-pictures.py`. README section "Perforated cuts on material without a backing".
- `stencils/`: `vevor-stencils SHEET.png --list|--pick 3,7|--all [--invert] [--width-in 4] [--tie-mm 1.0] [--ties N] [--sheet 12x12]`
  and `--tie-test`: paint stencils on stencil film from a picture of black shapes on white. `split.py` (clusters of ink with a merge
  distance, specks dropped, reading-order numbers, contact sheet), `ties.py` (cut mask at 16 px/mm, islands = enclosed film, ties =
  film strips painted across the narrowest straight spot of the band, 1-3 by size, relaxed in levels; own corner-keeping smoothing;
  `Stencil`, `Tie`, `Island`), `job.py` (`Piece`, packing with photos' MaxRects + `Setup` in corners mode, margins 0.25 in,
  job.json `kind: stencils`, paper `stencil-film`, `tie_mm`, no print, closed paths only), `render.py`, `synthetic.py` (drawn Art Deco
  sheet for tests and pictures). Paper `stencil-film` (`pnc/papers.py`): not backed and `"perforate": false`;
  `papers.perforates_by_default` is what `stickers.perforate.wants_perforation` asks. Tests `tests/test_stencils.py`, pictures
  `scripts/stencils-pictures.py`, README section "Paint stencils on stencil film".
- Cutter facts used by pnc: usblp (`/dev/usb/lp*`) gives EIO, so raw libusb
  is used (interface 0, bulk OUT 0x02). There's no position readback, and the
  position survives reconnects. Machine +X is paper feed (down the page) and
  +Y is across the page: the axes are swapped against the SVG.

## Build, install, test

- Build the sender: `./scripts/build-vevor-cut.sh` (needs
  `libusb-1.0-0-dev`; it also copies the binary to `~/.local/bin`).
- Inkcut venv: `./scripts/setup-inkcut.sh` then the two patch scripts
  (`./scripts/install.sh` does everything, including sudo steps).
- Unit tests, pure Python, no Qt or Inkcut (calibration, pnc, stickers, crafts, ~5 min; pnc
  tests use `SimulatedCutter` and a fake `usb` module, never the device):
  `python3 -m unittest discover -s tests -v`
- pnc demo job (made-up stickers): `scripts/generate-pnc-demo.py` writes
  `test-svg/pnc-demo-letter*` (the PDF needs weasyprint).
- Patch check in a throwaway venv (fresh Inkcut 2.1.7 from PyPI, patches
  applied twice, imports, Cut 1 generation, `check-install.sh --no-hardware`,
  headless Inkcut start): `./scripts/check-inkcut-patch.sh`
- `scripts/check-install.sh` without `--no-hardware` rebuilds and overwrites
  `~/.local/bin/vevor-cut` and runs `vevor-cut --info` (opens the USB
  device). Automated runs should pass `--no-hardware`.

## Conventions

- Automated tests and tooling never talk to a real cutter or printer: use
  `--sim` / `SimulatedCutter`, `vevor-cut --dry-run`, and an injected print
  runner (`server.Printer(runner=...)`) or `serve --print-dry-run`.
- Automated runs use `install-pnc-phone.sh --dry-run` only (with a fake
  `tailscale` on PATH in tests): the real run changes systemd and tailscale.
- Keep Inkcut settings (`~/.config/inkcut/`) out of tests: use a temporary
  `HOME` when starting Inkcut, as `check-inkcut-patch.sh` does.
- PyQt5 is pinned to 5.15.11 in `setup-inkcut.sh`: 5.15.12 segfaults when
  the QApplication is created, so Inkcut never starts.
- New print-and-cut work does not build on the Inkcut patches (see
  `docs/print-and-cut.md`).
- Keep the repo generic: no personal files, names, paths or photos. Example
  paths use `~/Stickers/...` or `examples/...`.

Machine-specific notes, if present, are in `.hyperbeam/notes/` (not tracked).
