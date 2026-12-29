#!/usr/bin/env python3
"""Pictures for the collection labels: python3 scripts/collection-pictures.py OUT_DIR SHEET.png

Writes OUT_DIR/collection-split.png (the pieces with their numbers and plates), collection-contact-sheet.png
(every label shape with a sample name in two fonts, cut line red), collection-mixed-a.png / -b.png (the
mixed set pages as they print, cut lines red), collection-cut-lines.png (the cut line on two pieces) and
collection-tips.png (a pointed label: the art's tip, and the cut line that rounds it)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from stickers import collection as C
from stickers import job as J
from stickers.layout import DPI, MM

SAMPLE = "Basmati Rice"
RED = (230, 0, 0)


def split_picture(sheet, pieces):
    im = np.array(Image.open(sheet).convert("RGB"))
    for p in pieces:
        x, y, w, h = p.bbox
        for m, col, t in ((p.mask, (230, 0, 0), 2), (p.plate.mask if p.plate else None, (0, 70, 230), 3)):
            if m is None:
                continue
            cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            cv2.drawContours(im[y:y + h, x:x + w], cs, -1, col, t)
        if p.rejected_plate:
            cs, _ = cv2.findContours(p.rejected_plate.mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            cv2.drawContours(im[y:y + h, x:x + w], cs, -1, (255, 140, 0), 3)
        txt = f"{p.index}"
        cx, cy = x + w // 2, y + h // 2
        cv2.putText(im, txt, (cx - 14, cy + 10), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 6)
        cv2.putText(im, txt, (cx - 14, cy + 10), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (180, 0, 0), 2)
    return Image.fromarray(im)


def cut_picture(tr, scale=1):
    """The sticker on white with its cut line in red."""
    im = Image.new("RGB", tr.image.size, "white")
    im.paste(tr.image, (0, 0), tr.image)
    ss = 2
    big = im.resize((im.width * scale * ss, im.height * scale * ss), Image.LANCZOS)
    d = ImageDraw.Draw(big)
    for p in tr.paths:
        pts = [(x * scale * ss, y * scale * ss) for x, y in p.tolist()]
        d.line(pts + [pts[0]], fill=RED, width=3 * ss, joint="curve")
    return big.resize((im.width * scale, im.height * scale), Image.LANCZOS)


def contact_sheet(labels, cols=4, cell_w=520, cell_h=470):
    """Each label shape twice (Marcellus, Fondamento), cut line red, its number under it."""
    cells = []
    for p in labels:
        pair = []
        for font in ("marcellus", "fondamento"):
            tr = C.make_sticker(p, SAMPLE, font=font)
            pair.append(cut_picture(tr))
        cells.append((p, pair))
    rows = (len(cells) + cols - 1) // cols
    out = Image.new("RGB", (cols * cell_w, rows * cell_h), "white")
    d = ImageDraw.Draw(out)
    f = ImageFont.load_default(18)
    for i, (p, pair) in enumerate(cells):
        x0, y0 = (i % cols) * cell_w, (i // cols) * cell_h
        k = min((cell_h - 50) / max(im.height for im in pair), (cell_w / 2 - 10) / max(im.width for im in pair))
        for j, im in enumerate(pair):
            r = im.resize((max(int(im.width * k), 1), max(int(im.height * k), 1)), Image.LANCZOS)
            out.paste(r, (x0 + j * cell_w // 2 + (cell_w // 2 - r.width) // 2, y0 + 8 + (cell_h - 50 - r.height) // 2))
        w, h = p.size_in()
        pw = p.plate_in()[0]
        d.text((x0 + cell_w // 2, y0 + cell_h - 34), f"{p.index}  {p.plate.shape}  {w:.1f} x {h:.1f} in", fill=(0, 0, 0),
               font=f, anchor="mm")
        d.text((x0 + cell_w // 2, y0 + cell_h - 14), f"plate {pw:.2f} in wide   Marcellus | Fondamento", fill=(90, 90, 90),
               font=ImageFont.load_default(15), anchor="mm")
    return out


def page_picture(folder, page_id):
    from pnc import svgjob  # noqa: F401  (only to make sure the repo root is importable)
    pdf = Path(folder) / "pages" / page_id / "preview.png"
    return Image.open(pdf).convert("RGB")


def tips_picture(piece):
    """Two panels on the top tip of a pointed label: the art with the parts thinner than 1.5 mm in orange
    (cutting at the art's edge would leave a needle), and the real cut line (red) round it."""
    tr = C.make_sticker(piece, SAMPLE)
    art = tr.art.astype(np.uint8)
    a_open = cv2.morphologyEx(art, cv2.MORPH_OPEN, C.disk(C.odd(C.MIN_TIP_MM * MM)))
    thin = (art > 0) & (a_open == 0)
    ys, xs = np.where(art > 0)
    x0, x1 = xs.min(), xs.max()
    y0 = ys.min()
    crop_h, crop_w = int(0.75 * DPI), int(1.1 * DPI)
    cx = (x0 + x1) // 2
    # the tip: the top-most art point
    cx = int(xs[ys == y0].mean())
    box = (max(cx - crop_w // 2, 0), max(y0 - int(0.15 * DPI), 0))
    box = (box[0], box[1], box[0] + crop_w, box[1] + crop_h)
    base = Image.new("RGB", tr.image.size, "white")
    base.paste(tr.image, (0, 0), tr.image)
    arr = np.array(base)
    left = arr.copy()
    left[thin] = (255, 140, 0)
    cs, _ = cv2.findContours(art, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(left, cs, -1, (0, 90, 220), 1)
    right = np.array(cut_picture(tr))
    k = 5
    panels = []
    for a in (left, right):
        c = Image.fromarray(a).crop(box)
        panels.append(c.resize((c.width * k, c.height * k), Image.LANCZOS))
    out = Image.new("RGB", (panels[0].width * 2 + 12, panels[0].height + 44), (255, 255, 255))
    out.paste(panels[0], (0, 44))
    out.paste(panels[1], (panels[0].width + 12, 44))
    d = ImageDraw.Draw(out)
    f = ImageFont.load_default(20)
    d.text((8, 12), "the art's tip: orange = thinner than 1.5 mm (blue = its edge)", fill=(0, 0, 0), font=f)
    d.text((panels[0].width + 20, 12), "the cut line: 1.5 mm out from the art, tip rounded", fill=(0, 0, 0), font=f)
    return out


def main(out, sheet):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pieces = C.classify(C.split_sheet(sheet))
    print(C.table(pieces))
    sp = split_picture(sheet, pieces)
    sp.resize((1400, int(sp.height * 1400 / sp.width)), Image.LANCZOS).save(out / "collection-split.png")
    labels = C.labels_in(pieces)
    contact_sheet(labels).save(out / "collection-contact-sheet.png")
    byidx = {p.index: p for p in pieces}
    two = [byidx[i] for i in (17, 3) if i in byidx and byidx[i].plate] or labels[:2]
    pics = [cut_picture(C.make_sticker(p, "Quinoa")) for p in two]
    H = max(p.height for p in pics)
    sheetp = Image.new("RGB", (sum(p.width for p in pics) + 40 * (len(pics) + 1), H + 80), "white")
    x = 40
    for p in pics:
        sheetp.paste(p, (x, 40))
        x += p.width + 40
    sheetp.save(out / "collection-cut-lines.png")
    tip = next((byidx[i] for i in (7, 4) if i in byidx and byidx[i].plate), labels[0])
    tips_picture(tip).save(out / "collection-tips.png")
    # the mixed set pages as they print
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        folders = C.make_projects(sheet, jobs_dir=tmp, date="2000-01-01", log=lambda *_: None)
        for tag in ("a", "b"):
            im = page_picture(folders["mixed"], f"mixed-{tag}")
            im.save(out / f"collection-mixed-{tag}.png")
    print("tips:")
    for p in pieces:
        if p.cls == "label":
            tr = C.make_sticker(p, "Oats")
            print(f"  {p.index}: needles {[round(n[2], 1) for n in tr.tips['needles']]} mm, "
                  f"cut-line tip loss {tr.tips['tip_loss']:.3%}, gap to art {tr.art_gap_mm:.2f} mm")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
