"""Trihexaflexagon job: two double-width strips on one letter sheet.

Each strip is printed front and back side by side (mirrored about the long
middle line), so no double-sided printing is needed: fold it in half along
that line, pictures out, and glue the blank halves together.

Face mapping (crafts/flexmodel.py): picture 1 is laid on the six sides on top
after folding (state 0), picture 2 on the sides on top after one pinch flex
from the top (state 1), picture 3 after two (state 2).  So, flexing from the
top, every flex shows a whole picture on top; the underside shows the
pictures cut up and turned (kaleidoscope views).
"""

import math

from PIL import Image, ImageDraw

from . import flexmodel as fm
from . import instructions as ins
from . import scene
from .common import DPI, CutSheet, draw_crosshairs, font, new_page, px, write_job
from .images import scale_to, sticker
from .mat import M3, ap as _ap, inv3, mm, warp_into
from .spec import CardSpec
SIDE_IN = 1.7
STRIP_Y0 = 0.42
STRIP_X0 = (2.60, 5.90)          # long middle line (front/back fold) of each strip
PIC_K = 520                       # picture px per unit (side) at 300 dpi

# (role, background, ring) for pictures 1, 2, 3 of each strip
FACES = [
    [("person_reach", (200, 30, 45), (245, 190, 40)),
     ("butterfly_blue", (25, 70, 140), (120, 190, 255)),
     ("person_jump", (30, 120, 70), (230, 240, 230))],
    [("person_face", (240, 190, 40), (200, 30, 45)),
     ("butterfly_owl", (120, 60, 160), (245, 190, 40)),
     ("person_climb", (25, 110, 160), (230, 240, 250))],
]


# ---------------------------------------------------------------- mappings

def iso3(t):
    """flexmodel isometry (a, b, c, d, e, f): x' = a x + c y + e, y' = b x + d y + f."""
    a, b, c, d, e, f = t
    return M3(a, c, e, b, d, f)


def paper_to_page(x0_in, side_in, back):
    """Strip paper coords (x along, y across, front half y in [0, H]) ->
    page inches.  The back half is the mirror image across y = 0."""
    s = side_in
    if back:
        return M3(0.0, -s, x0_in, s, 0.0, STRIP_Y0)   # (x, y) -> (X0 - y s, Y0 + x s)
    return M3(0.0, s, x0_in, s, 0.0, STRIP_Y0)


def plane_to_pic(k, c):
    return M3(k, 0.0, c, 0.0, -k, c)


def page_px(dpi):
    return M3(dpi, 0.0, 0.0, 0.0, dpi, 0.0)


# ---------------------------------------------------------------- pictures

def face_picture(photo, bg, ring, k=PIC_K):
    """Hexagon picture (side 1 unit = k px), centred in a square image."""
    size = int(2.2 * k)
    c = size / 2
    im = Image.new("RGBA", (size, size), bg + (255,))
    d = ImageDraw.Draw(im)
    # kaleidoscope rays and a ring, then the photo in the middle
    light = tuple(min(255, int(v * 0.75 + 255 * 0.25)) for v in bg)
    for j in range(12):
        a0 = math.radians(30 * j)
        if j % 2 == 0:
            d.polygon([(c, c), (c + 1.3 * k * math.cos(a0), c - 1.3 * k * math.sin(a0)),
                       (c + 1.3 * k * math.cos(a0 + math.radians(30)), c - 1.3 * k * math.sin(a0 + math.radians(30)))],
                      fill=light)
    for j in range(6):
        a = math.radians(30 + 60 * j)
        scene.snowflake(d, c + 0.74 * k * math.cos(a), c - 0.74 * k * math.sin(a), 0.07 * k, fill=ring)
    rr = 0.83 * k
    d.ellipse([c - rr, c - rr, c + rr, c + rr], outline=ring, width=int(0.035 * k))
    p = scale_to(photo, w_px=int(1.25 * k), h_px=int(1.3 * k))
    st, _ = sticker(p, int(0.035 * k))
    im.alpha_composite(st, (int(c - st.width / 2), int(c - st.height / 2)))
    return im.convert("RGB"), k, c


# ---------------------------------------------------------------- rendering

def _warp(src, A, poly_px, page, grow=1.5):
    warp_into(page, src, A, poly_px, grow)


def side_assignment():
    """side name -> (picture index 0..2, paper->plane isometry)."""
    out = {}
    for j, faces in enumerate(fm.face_plan()):
        for side, _sector, T in faces:
            if side in out:
                raise ValueError(f"side {side} used twice")
            out[side] = (j, T)
    return out


def triangle_numbers():
    """User numbers: t0..t8 are 1..9, the tab is GLUE."""
    return {i: str(i + 1) for i in range(9)}


def render(images, dpi=DPI, faces=FACES, number=True):
    page = new_page(dpi=dpi)
    d = ImageDraw.Draw(page)
    sides = side_assignment()
    sheet = CutSheet()
    k = PIC_K * dpi / 300
    pics_all = []
    for n, (x0, picset) in enumerate(zip(STRIP_X0, faces)):
        pics = [face_picture(images[role], bg, ring, k) for role, bg, ring in picset]
        pics_all.append(pics)
        for back in (False, True):
            P2page = mm(page_px(dpi), paper_to_page(x0, SIDE_IN, back))
            page2paper = inv3(P2page)
            for i in range(fm.NTRI):
                poly = [_ap(P2page, p) for p in fm.paper_triangle(i)]
                side = fm.side_name(i, not back)
                if side not in sides:
                    d.polygon(poly, fill=(232, 232, 232))
                    cx = sum(p[0] for p in poly) / 3; cy = sum(p[1] for p in poly) / 3
                    d.text((cx, cy), "GLUE", font=font("bold", int(0.2 * dpi)), fill=(150, 150, 150), anchor="mm")
                    continue
                j, T = sides[side]
                pic, kk, c = pics[j]
                A = mm(plane_to_pic(kk, c), mm(iso3(T), page2paper))
                _warp(pic, A, poly, page)
        # fold guides: hinges and the long middle line, light dotted grey
        for back in (False, True):
            P2page = mm(page_px(dpi), paper_to_page(x0, SIDE_IN, back))
            for h in range(fm.NTRI - 1):
                a, b = fm.hinge_edge(h)
                _dotted(d, _ap(P2page, a), _ap(P2page, b), dpi)
        P2page = mm(page_px(dpi), paper_to_page(x0, SIDE_IN, False))
        _dotted(d, _ap(P2page, (0, 0)), _ap(P2page, (5, 0)), dpi)
        if number:
            f = font("bold", int(0.12 * dpi))
            for i, label in triangle_numbers().items():
                tri = fm.paper_triangle(i)
                free = [p for p in tri if abs(p[1] - (0.0 if i % 2 == 0 else fm.H)) < 1e-9]
                apex = [p for p in tri if p not in free][0]
                mx = (free[0][0] + free[1][0]) / 2; my = free[0][1]
                q = (mx + (apex[0] - mx) * 0.16, my + (apex[1] - my) * 0.16)
                d.text(_ap(P2page, q), label, font=f, fill=(70, 70, 70), anchor="mm",
                       stroke_width=max(1, int(0.012 * dpi)), stroke_fill=(255, 255, 255))
        # cut outline and folds
        Pin = paper_to_page(x0, SIDE_IN, False)
        H = fm.H
        outline = [(0, 0), (0.5, H), (5.5, H), (5, 0), (5.5, -H), (0.5, -H)]
        sheet.cut([_ap(Pin, p) for p in outline], True, f"strip-{n + 1}")
        sheet.fold([_ap(Pin, (0, 0)), _ap(Pin, (5, 0))], "mountain", f"strip-{n + 1}-middle")
        for back in (False, True):
            sgn = -1 if back else 1
            for h in range(fm.NTRI - 1):
                a, b = fm.hinge_edge(h)
                sheet.fold([_ap(Pin, (a[0], sgn * a[1])), _ap(Pin, (b[0], sgn * b[1]))], "score",
                           f"strip-{n + 1}-{'back' if back else 'front'}-hinge-{h + 1}")
    draw_crosshairs(page, dpi)
    return page, sheet, pics_all


def _dotted(d, a, b, dpi):
    n = max(2, int(math.dist(a, b) / (0.06 * dpi)))
    r = max(1, dpi // 200)
    for t in range(n + 1):
        x = a[0] + (b[0] - a[0]) * t / n
        y = a[1] + (b[1] - a[1]) * t / n
        d.ellipse([x - r, y - r, x + r, y + r], fill=(185, 185, 185))


# ---------------------------------------------------------------- folded view

def folded_view(page, strip, state, size=300, dpi=DPI, bottom=False):
    """What the folded flexagon shows from above (or below) in `state`,
    sampled from the printed page: each sector shows the visible side of
    its top (bottom) leaf, mapped back through the folding model."""
    view = Image.new("RGB", (size, size), "white")
    kv = size / 2.2
    c = size / 2
    x0 = STRIP_X0[strip]
    face = state.bottom_face() if bottom else state.top_face()
    for sector, side in face:
        tri = int(side[1:-1])
        front = side.endswith("F")
        T = state.side_map(side)
        back = not front
        P2page = mm(page_px(dpi), paper_to_page(x0, SIDE_IN, back))
        flip = M3(-1, 0, 0, 0, 1, 0) if bottom else M3(1, 0, 0, 0, 1, 0)   # seen from below
        # view px -> plane -> paper -> page px (where that side is printed)
        A = mm(P2page, mm(inv3(iso3(T)), mm(flip, inv3(plane_to_pic(kv, c)))))
        a0, a1 = math.radians(60 * sector), math.radians(60 * sector + 60)
        poly = [(c, c), (c + kv * math.cos(a0) * (-1 if bottom else 1), c - kv * math.sin(a0)),
                (c + kv * math.cos(a1) * (-1 if bottom else 1), c - kv * math.sin(a1))]
        _warp(page, A, poly, view, grow=0.8)
    return view


# ---------------------------------------------------------------- job

def flexagon_instructions(page, sheet, dpi=DPI, spec=None):
    spec = spec or CardSpec()
    S = ins.Sheet(spec.text("flexagon", "heading", "Flexagons"),
                  "Two trihexaflexagons: paper hexagons that show three pictures. Pinch and open them "
                  "to turn up the next picture.")
    S.step("**Print** print.pdf on plain printer paper (20-24 lb), Actual size / 100 %. One side only: "
           "each strip has its front and back side by side.")
    S.step("**Cut** with vevor-pnc: register the crosshairs, then cut the two strip outlines (red). "
           "Green lines are folds; vevor-pnc does not cut them.",
           diagram=ins.sheet_diagram(sheet, page, width=300))
    S.step("**Glue the strip double:** fold each strip in half along its long middle line, pictures "
           "outside. Glue-stick the blank insides together and press flat.")
    S.step("**Crease** every line between the triangles, both ways (fold forward, then back).")
    S.step("**Fold the hexagon:** lay the strip with the small numbers up and the GLUE tab at the end. "
           "Fold along the line between 1 and 2 so the rest of the strip lies on top of 1. Then fold "
           "between 4 and 5, then between 7 and 8, each time folding the rest of the strip over the top. "
           "It winds into a hexagon with the GLUE tab on top.", diagram=_coil_diagram(), diagram_w=300)
    S.step("**Glue the tab:** lift the stack and slide the GLUE tab under triangle 1, then glue it to the "
           "GLUE triangle on the back of 1. Let it dry.")
    S.step("**Flex:** pinch two neighbouring triangles together so they stand up (the line between them "
           "goes down). The hexagon folds into a 3-pointed star. Open the middle point at the top like a "
           "flower and flatten it: a new picture! If it will not open, let go and pinch the next pair.")
    S.note("Always pinch from the top and look at the top: every flex shows a whole picture (1, 2, 3, then "
           "1 again). The back shows the pictures cut up and turned, like a kaleidoscope.")
    return S.done()


def _coil_diagram():
    im = Image.new("RGB", (300, 120), "white")
    d = ImageDraw.Draw(im)
    s = 50
    f = font("bold", 18)
    for i in range(10):
        tri = [(10 + x * s, 108 - y * s) for x, y in fm.paper_triangle(i)]
        d.polygon(tri, outline=ins.INK, fill=(240, 240, 240) if i < 9 else (215, 215, 215))
        cx = sum(p[0] for p in tri) / 3; cy = sum(p[1] for p in tri) / 3
        d.text((cx, cy), str(i + 1) if i < 9 else "G", font=f, fill=ins.INK, anchor="mm")
    for h in (0, 3, 6):
        a, b = fm.hinge_edge(h)
        d.line([(10 + a[0] * s, 108 - a[1] * s), (10 + b[0] * s, 108 - b[1] * s)], fill=(220, 0, 0), width=5)
    d.text((10, 4), "fold on the red lines (1|2, 4|5, 7|8)", font=font("sans", 15), fill=ins.INK)
    return im


def build(images, out_dir=None, date=None, dpi=DPI, spec=None):
    spec = spec or CardSpec()
    page, sheet, _ = render(images, dpi)
    sts = fm.states(3)
    views = []
    for strip in range(len(STRIP_X0)):
        row = [folded_view(page, strip, st, size=260, dpi=dpi) for st in sts]
        views.append(row)
    inst = flexagon_instructions(page, sheet, dpi, spec)
    # the sequence the folding model predicts, sampled from the print itself
    y = ins.H - ins.M - 2 * 150 - 30
    d = ImageDraw.Draw(inst)
    d.text((ins.M, y - 26), "What the top shows after 0, 1 and 2 flexes (simulated from the print):",
           font=font("sans", 18), fill=ins.SOFT)
    for r, row in enumerate(views):
        for c, v in enumerate(row):
            inst.paste(v.resize((150, 150), Image.LANCZOS), (ins.M + c * 190, y + r * 160))
            if c < 2:
                ins.arrow(d, (ins.M + c * 190 + 152, y + r * 160 + 75), (ins.M + c * 190 + 186, y + r * 160 + 75),
                          fill=ins.SOFT, width=3, head=9)
    return write_job(
        "flexagon", spec.text("flexagon", "name", "Trihexaflexagons"), page, sheet, kind="craft", labels="none",
        stickers=[{"name": f"strip-{n + 1}", "pictures": [role for role, _, _ in FACES[n]]}
                  for n in range(len(STRIP_X0))],
        notes=("Plain paper 20-24 lb. Two double strips: fold each along its long middle line (green dashed, "
               "pictures out) and glue the halves. Green solid lines are the triangle hinges (score or "
               "crease by hand). Face mapping from crafts/flexmodel.py: picture 1 on top after folding, "
               "2 after one pinch flex from the top, 3 after two."),
        instructions=inst, date=date, out_dir=out_dir, dpi=dpi,
        paper="plain",
        description="Two trihexaflexagons: paper hexagons that flex to show three pictures.",
        steps=["Print on plain paper (20-24 lb), actual size.",
               "Cut through (the green fold lines are not cut).",
               "Fold each strip along its long middle line, pictures out, and glue the halves.",
               "Crease the triangle hinges and fold each strip into a hexagon as instructions.pdf shows.",
               "Pinch and flex. See instructions.pdf for pictures."])
