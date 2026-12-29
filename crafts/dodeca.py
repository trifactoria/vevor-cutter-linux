"""Dodecahedron Christmas ornament: 12 pentagon faces with photos and a drawn
star, glue tabs on alternate outline edges, a slot for a hanging loop."""

import math

from PIL import Image, ImageDraw

from . import dodecanet as dn
from . import instructions as ins
from . import scene
from .common import (DPI, MARKS_IN, CUT_MAX_Y_IN, CutSheet, draw_crosshairs, font, new_page, px,
                     write_job)
from .images import scale_to, sticker
from .mat import M3, ap, inv3, mm, warp_into
from .spec import CardSpec

EDGE_IN = 1.1           # 3.1 in vertex to vertex, 2.45 in face to face
TAB_IN = 0.25
SLOT_IN = (0.34, 0.09)  # hanging loop slot in the star face
REGION = (0.35, 0.35, 8.15, CUT_MAX_Y_IN - 0.05)

PHOTOS = ["person_reach", "butterfly_blue", "person_jump", "butterfly_open", "person_beam", "butterfly_owl",
          "person_climb", "butterfly_side", "person_face", "person_crouch"]
BOTTOM_TEXT = ("Christmas", "2026")
COLOURS = [(200, 30, 45), (30, 120, 70), (25, 70, 140), (235, 175, 30)]


def place_net(net, tab_h=TAB_IN, region=REGION, step_deg=1.0):
    """Rotation + translation (net -> page inches) that fits the net and
    tabs in the region, clear of the marks; the one with the most room."""
    pts = [p for _, _, poly in dn.pieces(net, tab_h) for p in poly]
    best = None
    for k in range(int(180 / step_deg)):
        a = math.radians(k * step_deg)
        c, s = math.cos(a), math.sin(a)
        q = [(c * x - s * y, -(s * x + c * y)) for x, y in pts]       # y flipped: page y down
        x0 = min(p[0] for p in q); x1 = max(p[0] for p in q)
        y0 = min(p[1] for p in q); y1 = max(p[1] for p in q)
        w, h = x1 - x0, y1 - y0
        rx0, ry0, rx1, ry1 = region
        if w > rx1 - rx0 or h > ry1 - ry0:
            continue
        tx = (rx0 + rx1) / 2 - (x0 + x1) / 2
        ty = (ry0 + ry1) / 2 - (y0 + y1) / 2
        A = M3(c, -s, tx, -s, -c, ty)
        room = min(rx1 - rx0 - w, ry1 - ry0 - h)
        clear = min(_dist_to_pieces(net, tab_h, A, m) for m in MARKS_IN)
        if clear < 0.45:
            continue
        score = min(room, clear)
        if best is None or score > best[0]:
            best = (score, A)
    if best is None:
        raise ValueError("the net does not fit on the page")
    return best[1]


def _dist_to_pieces(net, tab_h, A, m):
    best = 1e9
    for _, _, poly in dn.pieces(net, tab_h):
        P = [ap(A, p) for p in poly]
        inside = _inside(m, P)
        if inside:
            return 0.0
        for k in range(len(P)):
            best = min(best, _seg_dist(m, P[k], P[(k + 1) % len(P)]))
    return best


def _inside(p, poly):
    s = 0
    n = len(poly)
    for k in range(n):
        a, b = poly[k], poly[(k + 1) % n]
        cr = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        s += 1 if cr > 0 else -1
    return abs(s) == n


def _seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) if l2 else 0.0
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def face_picture(photo, colour, k, star=False, text=None):
    """Square picture of a pentagon of edge 1 unit (= k px), centred, 'up' = up."""
    R = 1 / (2 * math.sin(math.radians(36)))
    r = R * math.cos(math.radians(36))
    size = int(2.3 * R * k)
    c = size / 2
    im = Image.new("RGBA", (size, size), colour + (255,))
    d = ImageDraw.Draw(im)
    light = tuple(min(255, int(v * 0.7 + 255 * 0.3)) for v in colour)
    d.ellipse([c - r * k * 0.97, c - r * k * 0.97, c + r * k * 0.97, c + r * k * 0.97], fill=light)
    d.ellipse([c - r * k * 0.97, c - r * k * 0.97, c + r * k * 0.97, c + r * k * 0.97],
              outline=scene.GOLD, width=max(2, int(0.03 * k)))
    if star:
        im = Image.new("RGBA", (size, size), (20, 40, 90, 255))
        d = ImageDraw.Draw(im)
        for j in range(5):
            a = math.radians(90 + 72 * j + 36)
            scene.snowflake(d, c + 0.62 * k * math.cos(a), c - 0.62 * k * math.sin(a), 0.09 * k)
        scene.star(d, c, c + 0.03 * k, 0.55 * k)
    elif text:
        for j in range(6):
            a = math.radians(60 * j + 30)
            scene.snowflake(d, c + 0.5 * k * math.cos(a), c - 0.5 * k * math.sin(a), 0.07 * k)
        d.text((c, c - 0.12 * k), text[0], font=font("title", int(0.26 * k)), fill=(255, 255, 255),
               anchor="mm", stroke_width=max(1, int(0.012 * k)), stroke_fill=colour)
        d.text((c, c + 0.2 * k), text[1], font=font("serif", int(0.24 * k)), fill=(255, 255, 255),
               anchor="mm", stroke_width=max(1, int(0.012 * k)), stroke_fill=colour)
    else:
        p = scale_to(photo, w_px=int(1.4 * r * k), h_px=int(1.55 * r * k))
        st, _ = sticker(p, max(2, int(0.03 * k)))
        im.alpha_composite(st, (int(c - st.width / 2), int(c - st.height / 2)))
    return im.convert("RGB"), c


def render(images, dpi=DPI, edge_in=EDGE_IN):
    net = dn.Net(1.0)
    k_in = edge_in                                          # net units -> inches
    page = new_page(dpi=dpi)
    d = ImageDraw.Draw(page)
    scale = M3(k_in, 0, 0, 0, k_in, 0)
    tabs_unit = dn.tab_shapes(net, TAB_IN / k_in)
    A_unit = place_net(_scaled(net, k_in), TAB_IN)          # placement in inches
    A = mm(A_unit, scale)                                   # net units -> page inches
    Apx = mm(M3(dpi, 0, 0, 0, dpi, 0), A)                   # net units -> page px
    kpx = edge_in * dpi
    order = [net.top] + [f for f in range(12) if f != net.top]
    names = {}
    photo_iter = iter(PHOTOS)
    for n, f in enumerate(order):
        star = f == net.top
        text = BOTTOM_TEXT if f == net.bottom else None
        role = None if (star or text) else next(photo_iter)
        names[f] = "star" if star else ("text" if text else role)
        pic, c = face_picture(images[role] if role else None, COLOURS[n % 4], kpx, star=star, text=text)
        up = net.up_dir(f)
        right = (up[1], -up[0])
        cen = net.centroid(f)
        # picture px <- net units: px = c + kpx * (dot(p - cen, right), -dot(p - cen, up))
        P = M3(kpx * right[0], kpx * right[1], c - kpx * (right[0] * cen[0] + right[1] * cen[1]),
               -kpx * up[0], -kpx * up[1], c + kpx * (up[0] * cen[0] + up[1] * cen[1]))
        Amap = mm(P, inv3(Apx))
        warp_into(page, pic, Amap, [ap(Apx, p) for p in net.polygon(f)], grow=1.0)
    for kk, poly in tabs_unit.items():
        d.polygon([ap(Apx, p) for p in poly], fill=(238, 238, 238))
    # outline: faces' boundary edges and tab edges in order
    ol = net.outline()
    path = []
    for kk, (f, e, p, q) in enumerate(ol):
        if kk in tabs_unit:
            t = tabs_unit[kk]
            seg = [t[0], t[3], t[2], t[1]]
        else:
            seg = [p, q]
        for pt in seg[:-1]:
            path.append(ap(A, pt))
    sheet = CutSheet()
    sheet.cut(path, True, "ornament-outline")
    # slot in the star face (hanging loop)
    cen = net.centroid(net.top)
    up = net.up_dir(net.top)
    right = (up[1], -up[0])
    sw, sh = SLOT_IN[0] / k_in / 2, SLOT_IN[1] / k_in / 2
    oy = 0.0
    slot = [(cen[0] + right[0] * x + up[0] * (y + oy), cen[1] + right[1] * x + up[1] * (y + oy))
            for x, y in ((-sw, -sh), (sw, -sh), (sw, sh), (-sw, sh))]
    sheet.cut([ap(A, p) for p in slot], True, "hanging-slot")
    for e, p, q in net.fold_edges():
        sheet.fold([ap(A, p), ap(A, q)], "mountain", "fold-" + "-".join(map(str, sorted(e))))
    for kk, poly in tabs_unit.items():
        sheet.fold([ap(A, poly[0]), ap(A, poly[1])], "mountain", f"tab-fold-{kk}")
    draw_crosshairs(page, dpi)
    return page, sheet, net, names


def _scaled(net, k):
    """A Net-like view with the edge scaled to k (for placement)."""
    class S:
        pass
    s = S()
    s.outline = lambda: [(f, e, (p[0] * k, p[1] * k), (q[0] * k, q[1] * k)) for f, e, p, q in net.outline()]
    s.tabs = net.tabs
    s.polygon = lambda f: [(x * k, y * k) for x, y in net.polygon(f)]
    s.centroid = lambda f: tuple(v * k for v in net.centroid(f))
    return s


def dodeca_instructions(page, sheet, spec=None):
    spec = spec or CardSpec()
    S = ins.Sheet("Dodecahedron ornament",
                  spec.text("dodeca", "intro",
                            "Twelve pentagons with photos and a star fold into a ball about 3 in across."))
    S.step("**Print** print.pdf on white cardstock, 65 lb, Actual size / 100 %.")
    S.step("**Cut** with vevor-pnc: register the crosshairs, then cut the outline and the small slot "
           "in the star (red). Green lines are folds; vevor-pnc does not cut them.",
           diagram=ins.sheet_diagram(sheet, page, width=300))
    S.step("**Score** every green line: run an empty ballpoint pen along a ruler on the printed side. "
           "Then fold each line backward (pictures outside), the grey tabs too.")
    S.step("**Hanging loop:** push both ends of a 6 in ribbon through the slot in the star from the "
           "outside and tie them in a big knot inside. The star is the top.")
    S.step("**Glue** one tab at a time: glue stick on the grey tab, tuck it inside under the matching "
           "edge, hold until it sticks. Close one half (the star flower), then the other; the last "
           "pentagon closes the ball.", diagram=_ball_diagram(), diagram_w=220)
    return S.done()


def _ball_diagram():
    im = Image.new("RGB", (220, 200), "white")
    d = ImageDraw.Draw(im)
    cx, cy, R = 110, 110, 70
    pent = [(cx + R * 0.5 * math.cos(math.radians(90 + 72 * j)), cy - R * 0.5 * math.sin(math.radians(90 + 72 * j)))
            for j in range(5)]
    d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=ins.INK, width=3)
    d.polygon(pent, outline=ins.INK, width=3)
    for p in pent:
        q = (cx + (p[0] - cx) * 2, cy + (p[1] - cy) * 2)
        d.line([p, q], fill=ins.INK, width=3)
    d.line([(cx, cy - R), (cx, cy - R - 30)], fill=(200, 30, 45), width=4)
    d.text((cx + 8, cy - R - 28), "ribbon", font=font("sans", 15), fill=(200, 30, 45))
    return im


def build(images, out_dir=None, date=None, dpi=DPI, spec=None, duplex=None):
    spec = spec or CardSpec()
    page, sheet, net, names = render(images, dpi)
    return write_job(
        "dodeca-ornament", spec.text("dodeca", "name", "Dodecahedron Christmas ornament"), page, sheet, kind="craft", labels="none",
        stickers=[{"name": "ornament", "faces": [names[f] for f in range(12)], "edge_in": EDGE_IN}],
        notes=("Cardstock 65 lb. One closed red outline (faces + 19 glue tabs) and a slot for the "
               "ribbon. Green dashed = mountain folds (11 face edges + 19 tab bases): score them."),
        instructions=dodeca_instructions(page, sheet, spec), date=date, out_dir=out_dir, dpi=dpi,
        paper="cardstock-65lb", duplex=duplex,
        description="A twelve-sided paper ornament with a picture on each face and a slot for a ribbon.",
        steps=["Print on 65 lb cardstock, actual size.",
               "Cut through (the green fold lines are not cut).",
               "Score and fold the green dashed lines (mountain folds).",
               "Glue the tabs one face at a time; thread the ribbon through the slot.",
               "See instructions.pdf for pictures."])
