"""A drawn stand-in for a sheet of Art Deco silhouettes (tests and pictures; never a user's picture).

Eight made-up designs in a 4 x 2 grid, black on white, antialiased:
  1 sunburst fan: half rings with radial white spokes (its own ties) and a closed inner ring (an island)
  2 ring badge: a black ring round a white disc with a black dot (island holding a cut-out)
  3 ziggurat: stepped tiers with white window slots (islands) and a white door joined to the outside
  4 lotus: black petals with white inner petals (islands)
  5 chevron panel: a black panel with white chevrons (islands) and one open notch
  6 letter B: a block letter with two counters (islands)
  7 branch: a stem with leaves, each leaf with a white vein that reaches the outside (no island)
  8 diamond: nested black diamonds with white diamonds between them (nested islands)
plus a few specks that the splitter must drop.
"""
import math

from PIL import Image, ImageDraw

SS = 3                      # supersampling for antialiased edges
CELL = 400


def _fan(d, cx, cy, r):
    for k, (r0, r1) in enumerate([(0.30, 0.55), (0.62, 0.82), (0.88, 1.0)]):
        d.pieslice([cx - r * r1, cy - r * r1, cx + r * r1, cy + r * r1], 180, 360, fill=0)
        d.pieslice([cx - r * r0, cy - r * r0, cx + r * r0, cy + r * r0], 180, 360, fill=255)
    d.pieslice([cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2], 180, 360, fill=0)
    for a in range(200, 360, 20):                       # spokes: white lines that cut the rings open
        x, y = cx + math.cos(math.radians(a)) * r, cy + math.sin(math.radians(a)) * r
        d.line([(cx, cy), (x, y)], fill=255, width=int(r * 0.035))
    # one closed ring: not cut by the spokes (drawn after them) -> a white island inside
    d.arc([cx - r * 0.7, cy - r * 0.7, cx + r * 0.7, cy + r * 0.7], 215, 325, fill=0, width=int(r * 0.07))
    d.rectangle([cx - r * 1.02, cy, cx + r * 1.02, cy + r * 0.08], fill=0)


def _badge(d, cx, cy, r):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)
    d.ellipse([cx - r * 0.62, cy - r * 0.62, cx + r * 0.62, cy + r * 0.62], fill=255)
    d.ellipse([cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2], fill=0)


def _ziggurat(d, cx, cy, r):
    y = cy + r
    for k in range(5):
        hw, h = r * (1.0 - 0.17 * k), r * 0.36
        d.rectangle([cx - hw, y - h, cx + hw, y], fill=0)
        if k in (1, 2, 3):
            for s in (-1, 1):
                d.rectangle([cx + s * hw * 0.55 - r * 0.07, y - h * 0.78, cx + s * hw * 0.55 + r * 0.07, y - h * 0.22],
                            fill=255)
        y -= h * 0.9
    d.rectangle([cx - r * 0.1, cy + r * 0.6, cx + r * 0.1, cy + r], fill=255)      # a door open to the outside
    d.polygon([(cx, y - r * 0.5), (cx - r * 0.1, y + r * 0.1), (cx + r * 0.1, y + r * 0.1)], fill=0)


def _petal(d, bx, by, ang, length, width, fill):
    pts = []
    for side in (1, -1):
        for k in range(0, 21):
            t = k / 20 if side == 1 else 1 - k / 20
            w = width * math.sin(math.pi * t) ** 0.8 * side
            pts.append((t * length, w))
    c, s_ = math.cos(ang), math.sin(ang)
    d.polygon([(bx + c * a - s_ * w, by + s_ * a + c * w) for a, w in pts], fill=fill)


def _lotus(d, cx, cy, r):
    for a, s in ((-62, 0.72), (-31, 0.88), (0, 1.0), (31, 0.88), (62, 0.72)):
        ang = math.radians(a - 90)
        _petal(d, cx, cy + r * 0.85, ang, r * 1.7 * s, r * 0.3 * s, 0)
    for a, s in ((-62, 0.72), (-31, 0.88), (0, 1.0), (31, 0.88), (62, 0.72)):
        ang = math.radians(a - 90)
        bx, by = cx + math.cos(ang) * r * 0.45 * s, cy + r * 0.85 + math.sin(ang) * r * 0.45 * s
        _petal(d, bx, by, ang, r * 0.95 * s, r * 0.11 * s, 255)


def _chevrons(d, cx, cy, r):
    d.rounded_rectangle([cx - r * 0.8, cy - r, cx + r * 0.8, cy + r], radius=r * 0.15, fill=0)
    for k in range(3):
        y = cy - r * 0.55 + k * r * 0.5
        d.line([(cx - r * 0.5, y), (cx, y + r * 0.28), (cx + r * 0.5, y)], fill=255, width=int(r * 0.12), joint="curve")
    d.rectangle([cx + r * 0.55, cy - r * 0.9, cx + r * 0.9, cy - r * 0.6], fill=255)      # a notch to the outside


def _letter_b(d, cx, cy, r):
    d.rounded_rectangle([cx - r * 0.55, cy - r, cx + r * 0.5, cy + r * 0.05], radius=r * 0.4, fill=0)
    d.rounded_rectangle([cx - r * 0.55, cy - r * 0.05, cx + r * 0.65, cy + r], radius=r * 0.45, fill=0)
    d.rectangle([cx - r * 0.55, cy - r, cx - r * 0.2, cy + r], fill=0)
    d.rounded_rectangle([cx - r * 0.15, cy - r * 0.68, cx + r * 0.2, cy - r * 0.27], radius=r * 0.15, fill=255)
    d.rounded_rectangle([cx - r * 0.15, cy + r * 0.25, cx + r * 0.3, cy + r * 0.68], radius=r * 0.18, fill=255)


def _branch(d, cx, cy, r):
    d.line([(cx, cy + r), (cx + r * 0.1, cy - r * 0.9)], fill=0, width=int(r * 0.08))
    for k in range(4):
        y = cy + r * 0.7 - k * r * 0.5
        for s in (-1, 1):
            x0, x1 = cx + r * 0.03 * (3 - k), cx + s * r * 0.75
            pts = []
            for t in range(0, 181, 8):
                u = math.radians(t)
                a = (1 - math.cos(u)) / 2
                pts.append((x0 + (x1 - x0) * a, y - r * 0.1 * a + math.sin(u) * r * 0.2 * (1 if s > 0 else 1)))
            for t in range(180, -1, -8):
                u = math.radians(t)
                a = (1 - math.cos(u)) / 2
                pts.append((x0 + (x1 - x0) * a, y - r * 0.1 * a - math.sin(u) * r * 0.12))
            d.polygon(pts, fill=0)
            d.line([(x0, y - r * 0.02), (x1 - s * r * 0.1, y - r * 0.1)], fill=255, width=int(r * 0.03))
    d.ellipse([cx + r * 0.1 - r * 0.12, cy - r - r * 0.05, cx + r * 0.1 + r * 0.12, cy - r * 0.8], fill=0)


def _diamonds(d, cx, cy, r):
    for k, f in enumerate((1.0, 0.8, 0.6, 0.4, 0.2)):
        d.polygon([(cx, cy - r * f), (cx + r * f, cy), (cx, cy + r * f), (cx - r * f, cy)], fill=0 if k % 2 == 0 else 255)


DESIGNS = [_fan, _badge, _ziggurat, _lotus, _chevrons, _letter_b, _branch, _diamonds]


def deco_sheet(cols=4, rows=2, specks=True):
    """The sheet as a PIL "L" image (white with black designs), cols x rows designs of CELL px."""
    W, H = cols * CELL, rows * CELL
    im = Image.new("L", (W * SS, H * SS), 255)
    d = ImageDraw.Draw(im)
    for n, fn in enumerate(DESIGNS[:cols * rows]):
        cx = ((n % cols) + 0.5) * CELL * SS
        cy = ((n // cols) + 0.5) * CELL * SS
        fn(d, cx, cy, CELL * SS * 0.36)
    if specks:
        for x, y in ((30, 30), (W - 25, 60), (W // 2, H - 18)):
            d.ellipse([(x - 3) * SS, (y - 3) * SS, (x + 3) * SS, (y + 3) * SS], fill=0)
    return im.resize((W, H), Image.LANCZOS)
