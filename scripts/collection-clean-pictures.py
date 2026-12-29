#!/usr/bin/env python3
"""Before/after pictures for the clean cut lines: python3 scripts/collection-clean-pictures.py OUT_DIR SHEET.png [LEAF.png...]

Writes OUT_DIR/collection-clean-cut-lines.png (the two pieces of collection-cut-lines.png, old cut line left, clean
right), collection-clean-more.png (two more pieces), collection-clean-holes.png (the labels with twine holes, in the
order of the sheet), leaves-clean-cut.png (a leaf before and after, when leaf pictures are given), and prints, per
label, how far the cut line is from the art and how rough it is (before and after)."""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from stickers import collection as C
from stickers import leaves as LV
from stickers import trace as T
from stickers.layout import DPI, MM

spec = importlib.util.spec_from_file_location("cp", Path(__file__).with_name("collection-pictures.py"))
CP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CP)


def old_sticker(piece, text):
    """The cut line as it was: the loose mask (halo in), 1.5 mm border, no smoothing."""
    W, H = C.final_size_px(piece)
    im = piece.image.resize((W, H), Image.LANCZOS)
    arr = np.array(im)
    mask = (cv2.resize(piece.mask.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA) >= 0.5).astype(np.uint8)
    arr[~(cv2.dilate(mask, np.ones((3, 3), np.uint8)) > 0)] = C.WHITE
    if piece.plate:
        pm = cv2.resize(piece.plate.mask.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
        arr[pm >= 0.97] = piece.plate.color
        im = Image.fromarray(arr)
        em, lines, cx, cy = C.fit_name_mask(text, pm >= 0.5, None, margin_px=C.TEXT_MARGIN_MM * MM)
        d = ImageDraw.Draw(im)
        f = C._font(None, em)
        for i, ln in enumerate(lines):
            d.text((cx, cy + (i - (len(lines) - 1) / 2) * 1.05 * em), ln, font=f, fill=C.INK, anchor="mm",
                   stroke_width=C.stroke_px(em), stroke_fill=C.INK)
    else:
        im = Image.fromarray(arr)
    return T.trace_image(im, im.width / DPI, 1.5, label=text, art_mask=mask)


def roughness(tr):
    P = np.asarray(tr.paths[0], float)
    Q = T._resample_closed(P, MM)
    a, b = Q - np.roll(Q, 1, axis=0), np.roll(Q, -1, axis=0) - Q
    t = np.degrees(np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1))))
    return t.sum() / 360, int((t > 30).sum())


def art_in(tr, tight):
    """The tight art mask (picture px) in the sticker frame of tr (its offset is the sticker's corner)."""
    ox, oy = tr.offset
    out = np.zeros((tr.height, tr.width), bool)
    ys, xs = np.mgrid[:tr.height, :tr.width]
    yy, xx = ys + oy, xs + ox
    ok = (yy >= 0) & (yy < tight.shape[0]) & (xx >= 0) & (xx < tight.shape[1])
    out[ok] = tight[yy[ok], xx[ok]] > 0
    return out


def gap_stats(tr, tight):
    cut = np.zeros((tr.height, tr.width), np.uint8)
    cv2.fillPoly(cut, [tr.paths[0].astype(np.int32)], 1)
    dt = cv2.distanceTransform(np.pad(cut, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    art = art_in(tr, tight)
    # distance of the cut line from the art edge, measured at the cut line's points
    cutedge = (cut > 0) & (cv2.erode(cut, np.ones((3, 3), np.uint8)) == 0)
    d_art = cv2.distanceTransform(np.pad((~art).astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    v = d_art[cutedge] / MM
    return float(v.mean()), float(np.percentile(v, 95)), float(v.max())


def pair(label_a, a, label_b, b, path):
    ims = [CP.cut_picture(a), CP.cut_picture(b)]
    H = max(i.height for i in ims)
    out = Image.new("RGB", (ims[0].width + ims[1].width + 90, H + 90), "white")
    d = ImageDraw.Draw(out)
    f = ImageFont.load_default(22)
    out.paste(ims[0], (30, 60))
    out.paste(ims[1], (60 + ims[0].width, 60))
    d.text((30, 20), label_a, fill=(0, 0, 0), font=f)
    d.text((60 + ims[0].width, 20), label_b, fill=(0, 0, 0), font=f)
    out.save(path)


def stack(rows, path, gap=40):
    W = max(r.width for r in rows)
    out = Image.new("RGB", (W, sum(r.height for r in rows) + gap * (len(rows) - 1)), "white")
    y = 0
    for r in rows:
        out.paste(r, (0, y))
        y += r.height + gap
    out.save(path)


def main(out, sheet, leaves):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pieces = C.classify(C.split_sheet(sheet))
    by = {p.index: p for p in pieces}
    print("label  mean/p95/max gap to art (mm) before -> after      turns/mm-steps>30deg before -> after")
    allrows = []
    for p in C.labels_in(pieces):
        a, b = old_sticker(p, "Quinoa"), C.make_sticker(p, "Quinoa")
        tight = C.tight_mask(p)
        ga, gb = gap_stats(a, tight), gap_stats(b, tight)
        ra, rb = roughness(a), roughness(b)
        print(f"{p.index:3d}  " + " ".join(f"{x:5.2f}" for x in ga) + "  ->  " + " ".join(f"{x:5.2f}" for x in gb)
              + f"      {ra[0]:.2f}/{ra[1]} -> {rb[0]:.2f}/{rb[1]}")
        allrows.append((p, a, b))
    rows = []
    for ids, name in (((17, 3), "collection-clean-cut-lines.png"), ((13, 4), "collection-clean-more.png")):
        ids = [i for i in ids if i in by and by[i].plate] or [allrows[0][0].index, allrows[1][0].index]
        pics = []
        for i in ids:
            a, b = old_sticker(by[i], "Quinoa"), C.make_sticker(by[i], "Quinoa")
            pics.append((a, b))
        ims_a = [CP.cut_picture(a) for a, _ in pics]
        ims_b = [CP.cut_picture(b) for _, b in pics]

        def row(ims):
            H = max(i.height for i in ims)
            r = Image.new("RGB", (sum(i.width for i in ims) + 40 * (len(ims) + 1), H + 40), "white")
            x = 40
            for i in ims:
                r.paste(i, (x, 20))
                x += i.width + 40
            return r
        ra, rb = row(ims_a), row(ims_b)
        W = ra.width + rb.width + 20
        im = Image.new("RGB", (W, max(ra.height, rb.height) + 50), "white")
        d = ImageDraw.Draw(im)
        f = ImageFont.load_default(26)
        d.text((40, 12), "before: halo in the mask, 1.5 mm border", fill=(0, 0, 0), font=f)
        d.text((ra.width + 60, 12), "after: tight mask, smoothed, 0.9 mm border", fill=(0, 0, 0), font=f)
        im.paste(ra, (0, 50))
        im.paste(rb, (ra.width + 20, 50))
        im.save(out / name)
    # holes: every label, with the twine hole
    ims = []
    for p in C.labels_in(pieces):
        tr = C.make_sticker(p, "Quinoa", twine=True)
        ims.append(CP.cut_picture(tr))
    H = 430
    ims = [i.resize((int(i.width * H / i.height), H), Image.LANCZOS) for i in ims]
    rws, cur, w = [], [], 0
    for i in ims:
        if w + i.width > 2000:
            rws.append(cur)
            cur, w = [], 0
        cur.append(i)
        w += i.width + 20
    rws.append(cur)
    im = Image.new("RGB", (2000, len(rws) * (H + 20) + 20), "white")
    for ri, r in enumerate(rws):
        x = 10
        for i in r:
            im.paste(i, (x, 10 + ri * (H + 20)))
            x += i.width + 20
    im.save(out / "collection-clean-holes.png")
    # leaves
    for f in leaves[:2]:
        lf = LV.split_sheet(f, single=True)[0]
        imx, w_in, em = LV.render_leaf(lf, "Quinoa", 1.8, 3.08)
        a = T.trace_image(imx, w_in, T.BORDER_MM, label="q", bg_tol=LV.TRACE_BG_TOL, keep_holes_near_top=True)
        b = LV.make_sticker(lf, "Quinoa", max_height_in=3.08)
        print(f"leaf {lf.name}: roughness {roughness(a)} -> {roughness(b)}")
        pair("before", a, "after", b, out / f"leaves-clean-cut-{lf.name}.png")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
