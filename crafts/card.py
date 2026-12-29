"""Pop-up Christmas card (one letter sheet of cardstock, folded at y = 5.5 in)
and its cover sticker sheet (half-letter labels)."""

import numpy as np
from PIL import Image, ImageDraw

from . import instructions as ins
from . import popup, scene
from .common import (DPI, MARKS_IN, CutSheet, draw_crosshairs, fit_text, font, new_page, px,
                     rounded_rect, write_job)
from .images import alpha_mask, border_mask, largest_filled, outline, scale_to, sticker
from .pack import allowed_grid, pack
from .spec import CardSpec

PAD_IN = 0.06               # white border around a figure

# The three step slots, left to right: name, figure height, rise, depth, max figure
# width (None: free), box colours (front, dots, lid).  The figure role of each
# slot comes from the card spec (crafts/spec.py).
STEPS = [
    ("step1", 1.35, 1.45, 1.60, 0.95, ((40, 120, 70), (230, 240, 230), (70, 150, 95))),
    ("step2", 1.60, 0.85, 1.85, 0.78, ((235, 185, 40), (255, 240, 190), (245, 205, 90))),
    ("step3", 2.10, 0.70, 2.35, None, ((200, 30, 45), (255, 220, 220), (225, 70, 80))),
]


def figure_kind(role):
    """person_* roles stand on a snow mound; anything else on a poinsettia."""
    return "person" if role.startswith("person") else "butterfly"


class Figure:
    """A cut-out figure: printed image and an outline open along its base.
    Pixel coordinates are relative to the image; the base line is the
    bottom edge (y = height)."""

    def __init__(self, rgba, path, base_x0, base_x1):
        self.rgba = rgba
        self.path = path
        self.base_x0 = base_x0
        self.base_x1 = base_x1


def open_along_base(pts, base_y):
    """Closed outline -> open path that leaves out the straight run on the
    bottom row; its two ends are put on base_y exactly."""
    ymax = max(p[1] for p in pts)
    run = [i for i, p in enumerate(pts) if p[1] >= ymax - 0.5]
    n = len(pts)
    # the run must be one contiguous (cyclic) block
    runset = set(run)
    starts = [i for i in run if (i - 1) % n not in runset]
    if len(starts) != 1:
        raise ValueError("figure outline touches the base in more than one place")
    first = starts[0]
    last = first
    while (last + 1) % n in runset:
        last = (last + 1) % n
    path = []
    i = last
    while True:
        path.append(pts[i])
        if i == first:
            break
        i = (i + 1) % n
    path[0] = (path[0][0], base_y)
    path[-1] = (path[-1][0], base_y)
    return path


def build_figure(photo, kind, height_in, dpi=DPI, width_in=None):
    pad = px(PAD_IN, dpi)
    H = px(height_in, dpi)
    m = 4 * pad
    if kind == "person":
        plinth_h = px(0.14, dpi)
        ph = H - plinth_h - pad + px(0.03, dpi)
        p = scale_to(photo, h_px=ph)
        if width_in:
            p = scale_to(p, w_px=px(width_in, dpi), h_px=ph)
        Wc = p.width + 2 * m
        canvas_h = H + m
        base_y = canvas_h
        deco = Image.new("RGBA", (Wc, canvas_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(deco)
        # feet: lowest opaque rows of the photo decide the mound
        a = alpha_mask(p)
        rows = np.where(a.any(axis=1))[0]
        foot = a[max(0, rows[-1] - px(0.12, dpi)):rows[-1] + 1].any(axis=0)
        cols = np.where(foot)[0]
        fx0, fx1 = (cols[0], cols[-1]) if len(cols) else (0, p.width)
        mound_w = min(p.width, max(fx1 - fx0 + px(0.35, dpi), px(0.7, dpi)))
        mcx = m + (fx0 + fx1) / 2
        mcx = min(max(mcx, m + mound_w / 2), m + p.width - mound_w / 2)
        scene.snow_mound(d, mcx, base_y, mound_w, plinth_h)
        top = base_y - plinth_h + px(0.03, dpi) - p.height
        photo_layer = Image.new("RGBA", deco.size, (0, 0, 0, 0))
        photo_layer.alpha_composite(p, (m, top))
        base_cols = (mcx - mound_w / 2, mcx + mound_w / 2)
    else:
        bw = px(width_in or 0.8, dpi)
        p = scale_to(photo, w_px=bw, h_px=int(H * 0.62))
        pot_w, pot_h = px(0.42, dpi), px(0.24, dpi)
        flower_r = px(0.2, dpi)
        Wc = max(p.width, pot_w * 2) + 2 * m
        canvas_h = H + m
        base_y = canvas_h
        stem_h = H - p.height * 0.75 - pot_h * 1.25 - pad
        deco = Image.new("RGBA", (Wc, canvas_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(deco)
        cx = Wc / 2
        fy = scene.potted_poinsettia(d, cx, base_y, pot_w, pot_h, stem_h, flower_r)
        photo_layer = Image.new("RGBA", deco.size, (0, 0, 0, 0))
        photo_layer.alpha_composite(p, (int(cx - p.width / 2), int(fy - p.height * 0.75)))
        base_cols = (cx - pot_w * 0.38, cx + pot_w * 0.38)
    mask_p = border_mask(alpha_mask(photo_layer), pad, close_px=max(15, 4 * pad + 1))
    mask_d = border_mask(alpha_mask(deco, 0), pad)
    band = px(0.05, dpi)
    mask_p[base_y - band:, :] = 0          # only the base shape touches the base line
    mask = largest_filled(np.maximum(mask_p, mask_d))
    img = Image.new("RGBA", deco.size, (255, 255, 255, 255))
    img.alpha_composite(deco)
    img.alpha_composite(photo_layer)
    mimg = Image.fromarray(mask)
    img.putalpha(mimg)
    box = mimg.getbbox()
    box = (box[0], box[1], box[2], canvas_h)
    img = img.crop(box)
    pts = outline(mask)
    pts = [(x - box[0], y - box[1]) for x, y in pts]
    path = open_along_base(pts, img.height)
    xs = [path[0][0], path[-1][0]]
    return Figure(img, path, min(xs), max(xs))


# ---------------------------------------------------------------- layout

class CardLayout:
    def __init__(self, steps, figures, tree_box):
        self.steps = steps
        self.figures = figures        # name -> (Figure, (x_in, y_in) of image top-left)
        self.tree_box = tree_box


def layout(images, dpi=DPI, spec=None):
    spec = spec or CardSpec()
    steps, figs = [], {}
    x = 0.45
    for (name, h, rise, depth, w_max, _), role in zip(STEPS, spec.figures):
        f = build_figure(images[role], figure_kind(role), h, dpi, width_in=w_max)
        w = f.rgba.width / dpi
        fig_h = f.rgba.height / dpi
        x0 = x
        fx0 = x0 + popup.SIDE_CLEAR + 0.05
        x1 = fx0 + w + popup.SIDE_CLEAR + 0.05
        s = popup.Step(name, round(x0, 3), round(x1, 3), rise, depth, fx0, fx0 + w, fig_h,
                       fx0 + f.base_x0 / dpi, fx0 + f.base_x1 / dpi)
        steps.append(s)
        figs[name] = (f, (fx0, s.y_mid - fig_h))
        x = x1 + 0.3
    problems = popup.check(steps)
    if problems:
        raise ValueError("pop-up geometry: " + "; ".join(problems))
    tree_box = (x + 0.1, 1.85, 8.15, popup.FOLD_Y)
    return CardLayout(steps, figs, tree_box)


# ---------------------------------------------------------------- card

def render_card(images, dpi=DPI, spec=None):
    spec = spec or CardSpec()
    lay = layout(images, dpi, spec)
    page = new_page(dpi=dpi)
    d = ImageDraw.Draw(page)
    P = lambda v: px(v, dpi)
    fold = P(popup.FOLD_Y)
    # back wall: sky, snowflakes, tree, presents, greeting
    scene.vertical_gradient(page, (0, 0, page.width, fold), (196, 224, 245), (232, 243, 251))
    avoid = [(P(s.x0) - 10, P(s.y_top) - 10, P(s.x1) + 10, fold) for s in lay.steps]
    tx0, ty0, tx1, ty1 = lay.tree_box
    avoid.append((P(tx0), P(ty0) - P(0.3), P(tx1), fold))
    avoid.append((P(1.0), P(0.3), P(7.5), P(1.45)))
    avoid += [(P(mx - 0.45), P(my - 0.45), P(mx + 0.45), P(my + 0.45)) for mx, my in MARKS_IN]
    scene.scatter_snowflakes(d, (P(0.2), P(0.2), P(8.3), fold - P(0.2)), 26, (P(0.08), P(0.2)),
                             (255, 255, 255), seed=11, avoid=avoid)
    title = spec.title
    f = fit_text(title, "title", P(6.3), P(0.62))
    d.text((P(4.25), P(0.95)), title, font=f, fill=(180, 18, 30), anchor="mm",
           stroke_width=P(0.02), stroke_fill=(255, 255, 255))
    tw = min(tx1 - tx0, 2.5)
    tcx = (tx0 + tx1) / 2
    scene.tree(d, P(tcx), fold - P(0.05), P(tw), P(ty1 - ty0 - 0.05), star_r=P(0.22))
    gifts = [(-0.85, 0.45, 0.38, (60, 120, 230)), (-0.32, 0.5, 0.5, (200, 30, 45)), (0.42, 0.42, 0.34, (240, 190, 40)),
             (0.85, 0.36, 0.3, (130, 60, 170))]
    for dx, w, h, col in gifts:
        gx = tcx + dx * tw / 2.2
        scene.present(d, P(gx - w / 2), fold - P(h), P(gx + w / 2), fold, col)
    # base: snow and the signature
    d.rectangle([0, fold, page.width, page.height], fill=(248, 251, 254))
    avoid_b = [(P(s.x0) - 10, fold, P(s.x1) + 10, P(s.y_bot) + 10) for s in lay.steps]
    avoid_b.append((P(1.3), P(8.45), P(7.2), P(9.5)))
    avoid_b += [(P(mx - 0.45), P(my - 0.45), P(mx + 0.45), P(my + 0.45)) for mx, my in MARKS_IN]
    scene.scatter_snowflakes(d, (P(0.2), fold + P(0.2), P(8.3), P(10.8)), 22, (P(0.08), P(0.18)),
                             (205, 222, 240), seed=5, avoid=avoid_b)
    sig = spec.signature
    if sig:
        d.text((P(4.25), P(8.95)), sig, font=fit_text(sig, "title", P(5.5), P(0.5)), fill=(25, 105, 55),
               anchor="mm")
    # steps: lid on the tread, wrapped front on the riser
    for s, (_, _, _, _, _, (front, dots, lid)) in zip(lay.steps, STEPS):
        d.rectangle([P(s.x0), P(s.y_top), P(s.x1), P(s.y_mid)], fill=lid)
        cx = P((s.x0 + s.x1) / 2)
        rw = max(4, P(s.x1 - s.x0) * 0.08)
        d.rectangle([cx - rw / 2, P(s.y_top), cx + rw / 2, P(s.y_mid)], fill=scene.GOLD)
        scene.gift_wrap(d, P(s.x0), P(s.y_mid), P(s.x1), P(s.y_bot), front, dots, spacing=P(0.17))
    for name, (fig, (fx, fy)) in lay.figures.items():
        page.paste(fig.rgba, (P(fx), P(fy)), fig.rgba)
    draw_crosshairs(page, dpi)

    sheet = CutSheet()
    for ident, pts in popup.slits(lay.steps):
        sheet.cut(pts, False, ident)
    for name, (fig, (fx, fy)) in lay.figures.items():
        pts = [(fx + x / dpi, fy + y / dpi) for x, y in fig.path]
        sheet.cut(pts, False, f"{name}-figure")
    for ident, kind, pts in popup.folds(lay.steps):
        sheet.fold(pts, kind, ident)
    return page, sheet, lay


def _figures_phrase(spec):
    """'the person and two butterflies' style wording for the figures."""
    people = sum(figure_kind(r) == "person" for r in spec.figures)
    others = len(spec.figures) - people
    words = {1: "a", 2: "two", 3: "three"}
    parts = []
    if people:
        parts.append(spec.person if people == 1 else f"{words[people]} figures of {spec.person}")
    if others:
        parts.append("a butterfly" if others == 1 else f"{words[others]} butterflies")
    return " and ".join(parts)


def card_instructions(page, sheet, lay, spec=None):
    spec = spec or CardSpec()
    heading = f"Pop-up card for {spec.recipient}" if spec.recipient else "Pop-up card"
    figs = _figures_phrase(spec)
    S = ins.Sheet(heading,
                  f"One letter sheet of cardstock folded in half; three boxes pop up with {figs} "
                  "standing on them. The cover is a separate sticker.")
    S.step("**Print** print.pdf on white cardstock, 65-80 lb, letter. Print at Actual size / 100 % "
           "(turn off 'fit to page'). One side only.")
    S.step("**Cut** with vevor-pnc: printed side up, register the crosshairs (quick: 1 and 4; full: all 4), "
           "then cut. Only the red lines are cut: 6 slits and 3 figure outlines. Green lines are folds; "
           "vevor-pnc does not cut them.",
           diagram=ins.sheet_diagram(sheet, page, width=330))
    S.legend([("cut", "cut"), ("valley", "valley fold (folds toward you)"),
              ("mountain", "mountain fold (folds away)")])
    S.step("**Fold** the card in half along the middle, picture inside (valley fold). Before you press it "
           "flat, push each box forward: between its two slits the front edge folds the other way "
           "(mountain), the top and bottom edges of the box fold as valleys. The colour edges of the box "
           "show where the folds go.", diagram=_side_view(), diagram_w=380)
    S.step("**Figures:** do not crease along their feet. When you open the card to 90 degrees the boxes "
           f"pop out and {figs} stand up from the front edge of their box. Push them "
           "upright gently the first time.")
    S.step("**Close** the card gently: the boxes fold back flat and the figures lie flat inside. Nothing "
           "sticks out of the closed card.")
    S.step("**Cover:** print the cover sticker job on a half-letter label sheet and cut it. Peel the big "
           "rounded rectangle and stick it on the outside of the top half (the back of the tree side), "
           "with the top of the picture at the fold. The small stickers are extras.",
           diagram=_cover_view(spec), diagram_w=300)
    return S.done()


def _side_view():
    """Side view of the open card with one box and a figure."""
    im = Image.new("RGB", (380, 300), "white")
    d = ImageDraw.Draw(im)
    o = (70, 265)
    k = 46
    d.line([o, (o[0], o[1] - 5.2 * k)], fill=ins.INK, width=4)          # wall
    d.line([o, (o[0] + 6.4 * k, o[1])], fill=ins.INK, width=4)          # base
    rise, depth, fig = 0.7 * k, 2.35 * k, 2.1 * k
    W = (o[0], o[1] - rise)
    M = (o[0] + depth, o[1] - rise)
    B = (o[0] + depth, o[1])
    d.line([W, M], fill=(200, 30, 45), width=7)
    d.line([M, B], fill=(200, 30, 45), width=7)
    d.line([M, (M[0], M[1] - fig)], fill=(60, 60, 200), width=7)
    d.ellipse([M[0] - 10, M[1] - fig - 20, M[0] + 10, M[1] - fig], fill=(60, 60, 200))
    f = font("sans", 17)
    d.text((M[0] + 14, M[1] - fig * 0.6), "figure\nstands up", font=f, fill=(60, 60, 200))
    for p, label in ((W, "valley"), (M, "mountain"), (B, "valley")):
        d.ellipse([p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6], fill=ins.VALLEY)
    d.text((W[0] + 8, W[1] - 26), "valley", font=f, fill=ins.VALLEY)
    d.text((M[0] + 12, M[1] - 12), "mountain", font=f, fill=ins.VALLEY)
    d.text((B[0] + 8, B[1] + 4), "valley", font=f, fill=ins.VALLEY)
    d.text((o[0] - 8, o[1] - 5.2 * k), "back\nwall", font=f, fill=ins.SOFT, anchor="ra")
    d.text((o[0] + 5.6 * k, o[1] + 6), "base", font=f, fill=ins.SOFT)
    d.text((o[0] + depth / 2, o[1] - rise / 2), "box", font=f, fill=(200, 30, 45), anchor="mm")
    return im


def _cover_view(spec=None):
    spec = spec or CardSpec()
    im = Image.new("RGB", (300, 200), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([20, 30, 280, 190], outline=ins.INK, width=3)
    d.line([(20, 30), (280, 30)], fill=ins.VALLEY, width=6)
    d.text((150, 14), "fold", font=font("sans", 15), fill=ins.VALLEY, anchor="mm")
    d.rounded_rectangle([34, 44, 266, 176], 10, fill=(31, 111, 67))
    d.text((150, 75), spec.cover_title, font=fit_text(spec.cover_title, "title", 220, 30), fill="white",
           anchor="mm")
    d.text((150, 135), "top of the cover\nat the fold", font=font("sans", 15), fill="white", anchor="mm",
           align="center")
    return im


# ---------------------------------------------------------------- cover

COVER_BOX = (0.40, 0.92, 8.10, 5.20)
COVER_BLEED = 0.08


def render_cover(images, dpi=DPI, spec=None):
    spec = spec or CardSpec()
    page = new_page(dpi=dpi)
    d = ImageDraw.Draw(page)
    P = lambda v: px(v, dpi)
    x0, y0, x1, y1 = COVER_BOX
    b = COVER_BLEED
    pts = rounded_rect(x0, y0, x1, y1, 0.25)
    poly = [(P(x), P(y)) for x, y in rounded_rect(x0 - b, y0 - b, x1 + b, y1 + b, 0.25 + b)]
    bg = Image.new("RGB", page.size, (31, 111, 67))
    scene.vertical_gradient(bg, (0, P(y0 - b), page.width, P(y1 + b)), (25, 95, 58), (40, 130, 80))
    bd = ImageDraw.Draw(bg)
    scene.scatter_snowflakes(bd, (P(x0), P(y0), P(x1), P(y1)), 34, (P(0.06), P(0.17)), (225, 240, 232),
                             seed=21, avoid=[(P(1.6), P(1.0), P(6.9), P(1.85))])
    m = Image.new("L", page.size, 0)
    ImageDraw.Draw(m).polygon(poly, fill=255)
    page.paste(bg, (0, 0), m)
    d.text((P(4.25), P(1.42)), spec.cover_title, font=fit_text(spec.cover_title, "title", P(5.6), P(0.78)),
           fill=(255, 255, 255), anchor="mm", stroke_width=P(0.015), stroke_fill=(180, 18, 30))
    pad = px(0.05, dpi)

    def put(role, h_in, cx, bottom, mirror=False, w_max=None):
        im = images[role]
        if mirror:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        im = scale_to(im, w_px=P(w_max) if w_max else None, h_px=P(h_in))
        st, _ = sticker(im, pad)
        page.paste(st, (int(P(cx) - st.width / 2), int(P(bottom) - st.height)), st)

    put("person_beam", 2.75, 1.65, 5.0)
    put("person_jump", 2.6, 3.55, 4.75)
    put("person_reach2", 2.8, 6.75, 5.02)
    put("butterfly_blue", 0.95, 5.35, 3.55, w_max=0.95)
    put("butterfly_open", 0.62, 1.2, 2.1, w_max=1.05)
    put("butterfly_owl", 0.7, 7.55, 2.12, w_max=0.9)
    put("butterfly_side", 0.6, 4.8, 2.5, w_max=0.95)
    sheet = CutSheet()
    sheet.cut(pts, True, "cover")
    stickers = [{"name": "cover", "bbox_in": [x0, y0, x1, y1]}]
    # bottom label: extra stickers
    items, names = [], []
    for role, h in [("person_climb", 1.7), ("person_jump", 1.45), ("person_beam", 1.5), ("person_crouch", 1.15),
                    ("person_face", 1.4), ("person_slide", 1.0), ("person_reach", 1.45), ("butterfly_blue", 1.0), ("butterfly_open", 0.7),
                    ("butterfly_owl", 0.95), ("butterfly_owl2", 0.85), ("butterfly_side2", 1.0), ("butterfly_side", 0.75)]:
        im = scale_to(images[role], w_px=P(1.6), h_px=P(h))
        items.append(sticker(im, px(0.07, dpi)))
        names.append(role)
    items.append(_drawn_sticker("star", P(1.0), dpi))
    names.append("star")
    items.append(_drawn_sticker("tree", P(1.3), dpi))
    names.append("tree")
    cell = 15 if dpi == 300 else max(4, dpi // 20)
    allowed = allowed_grid(page.width, page.height, (0.35, 5.5 + 0.3, 8.15, 9.95), dpi, cell)
    for i, xp, yp in pack(items, allowed, cell):
        st, opts = items[i]
        page.paste(st, (xp, yp), st)
        p = [((xp + x) / dpi, (yp + y) / dpi) for x, y in opts]
        sheet.cut(p, True, f"sticker-{names[i]}")
        xs = [q[0] for q in p]; ys = [q[1] for q in p]
        stickers.append({"name": names[i], "bbox_in": [round(min(xs), 3), round(min(ys), 3),
                                                        round(max(xs), 3), round(max(ys), 3)]})
    # seam guide (light dashes outside the stickers), as on the vevor-stickers sheets
    for xx in range(0, page.width, P(0.13)):
        d.line([(xx, P(5.5)), (xx + P(0.05), P(5.5))], fill=(215, 215, 215), width=1)
    draw_crosshairs(page, dpi)
    return page, sheet, stickers


def _drawn_sticker(kind, size, dpi):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == "star":
        scene.star(d, size / 2, size / 2 + size * 0.05, size * 0.48)
    else:
        scene.tree(d, size / 2, size - 2, size * 0.8, size * 0.95, star_r=size * 0.09)
    return sticker(im, px(0.07, dpi))


def cover_instructions(spec=None):
    spec = spec or CardSpec()
    whose = f"{spec.recipient}'s pop-up card" if spec.recipient else "the pop-up card"
    S = ins.Sheet("Card cover stickers", f"Front cover for {whose}, plus extra stickers.")
    S.step("**Print** print.pdf on a letter sheet of half-letter labels (two labels, split at the middle), "
           "Actual size / 100 %.")
    S.step("**Cut** with vevor-pnc (kiss cut through the label, not the backing): register the "
           "crosshairs, then cut.")
    S.step("**Stick** the big rounded rectangle on the outside of the card's top half, top of the picture "
           "at the fold. The small stickers are extras.", diagram=_cover_view(spec), diagram_w=300)
    return S.done()


def build(images, out_dir=None, date=None, dpi=DPI, spec=None, duplex=None):
    spec = spec or CardSpec()
    page, sheet, lay = render_card(images, dpi, spec)
    card = write_job(
        "xmas-card", spec.card_name, page, sheet, kind="card", labels="none",
        stickers=[{"name": s.name, "step_in": {"x0": s.x0, "x1": s.x1, "rise": s.rise, "depth": s.depth,
                                                "figure_h": round(s.fig_h, 3)}} for s in lay.steps],
        notes=("Cardstock 65-80 lb, one side. Fold at y = 5.5 in (valley); each step: valley at its top, "
               "mountain at its front edge, valley at its bottom (green, dashed = mountain). Red open paths "
               "are slits and figure outlines (open along the figure's base); vevor-pnc skips the green "
               "fold lines. The slits cross y = 5.5 on purpose: no label seam on cardstock."),
        instructions=card_instructions(page, sheet, lay, spec), date=date, out_dir=out_dir, dpi=dpi,
        paper="cardstock-80lb", duplex=duplex,
        description="A pop-up Christmas card: the figures stand up on steps when the card opens.",
        steps=["Print on 80 lb cardstock, one side, actual size.",
               "Cut through (slits and figure outlines; the green fold lines are not cut).",
               "Fold the card in half at the middle (valley).",
               "Push each step forward: valley at its top and bottom, mountain at its front edge.",
               "Add the cover sticker from the cover job. See instructions.pdf for pictures."])
    cpage, csheet, stickers = render_cover(images, dpi, spec)
    cover = write_job(
        "xmas-card-cover", spec.cover_name, cpage, csheet, kind="card",
        labels="2x-half-letter", stickers=stickers,
        notes="Half-letter label sheet. Top label: the card cover (rounded rectangle). Bottom label: extras.",
        instructions=cover_instructions(spec), date=date, out_dir=out_dir, dpi=dpi, seam=True,
        paper="labels-2x-half-letter",
        description="The card's front cover sticker, plus extra stickers, on a half-letter label sheet.",
        steps=["Print on a letter sheet of 2 half-letter labels, actual size.",
               "Kiss cut: through the label, not the backing.",
               "Stick the big rounded rectangle on the outside of the card's top half."])
    return card, cover
