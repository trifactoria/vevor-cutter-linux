"""Christmas shapes drawn from simple geometry (no clip art, no generated
images): star, triangle-stack tree, line snowflakes, presents, a potted
poinsettia, snow mounds.  All sizes in pixels; (cx, cy) are centres."""

import math
import random

from PIL import ImageDraw

GOLD = (245, 190, 40)
GOLD_DARK = (200, 140, 20)
TREE = [(20, 110, 60), (30, 130, 70), (40, 150, 80)]
TRUNK = (120, 75, 40)
RED = (200, 30, 45)
SNOW_LINE = (255, 255, 255)


def star_points(cx, cy, r_out, r_in=None, n=5, rot=-90):
    r_in = r_in or r_out * 0.42
    pts = []
    for k in range(2 * n):
        r = r_out if k % 2 == 0 else r_in
        a = math.radians(rot + 180 * k / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def star(d, cx, cy, r, fill=GOLD, outline=GOLD_DARK, width=None):
    d.polygon(star_points(cx, cy, r), fill=fill, outline=outline,
              width=width or max(1, int(r * 0.06)))


def snowflake(d, cx, cy, r, fill=SNOW_LINE, width=None, rot=0):
    w = width or max(2, int(r * 0.12))
    for k in range(6):
        a = math.radians(rot + 60 * k)
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        d.line([(cx, cy), (ex, ey)], fill=fill, width=w)
        for t, br in ((0.55, 0.35), (0.8, 0.22)):
            bx, by = cx + t * r * math.cos(a), cy + t * r * math.sin(a)
            for s in (-1, 1):
                b = a + s * math.radians(45)
                d.line([(bx, by), (bx + br * r * math.cos(b), by + br * r * math.sin(b))], fill=fill, width=w)


def tree(d, cx, base_y, w, h, star_r=None, ornaments=True, seed=3):
    """Three stacked triangles, a trunk and a star.  base_y is the trunk bottom."""
    trunk_h = h * 0.12
    trunk_w = w * 0.16
    d.rectangle([cx - trunk_w / 2, base_y - trunk_h, cx + trunk_w / 2, base_y], fill=TRUNK)
    body_bot = base_y - trunk_h * 0.8
    top = base_y - h
    tiers = 3
    tier_h = (body_bot - top) / (tiers - 0.6)
    rnd = random.Random(seed)
    balls = []
    for k in range(tiers):
        tb = body_bot - k * tier_h * 0.8
        tt = tb - tier_h * 1.1
        hw = w / 2 * (1 - k * 0.26)
        d.polygon([(cx - hw, tb), (cx + hw, tb), (cx, tt)], fill=TREE[k % 3])
        if ornaments:
            for _ in range(4):
                fy = rnd.uniform(0.35, 0.9)
                y = tt + (tb - tt) * fy
                half = hw * fy * 0.8
                balls.append((cx + rnd.uniform(-half, half), y))
    if ornaments:
        cols = [RED, GOLD, (60, 120, 230), (240, 240, 250)]
        r = w * 0.035
        for i, (x, y) in enumerate(balls):
            d.ellipse([x - r, y - r, x + r, y + r], fill=cols[i % 4])
    # garland: dotted diagonal lines
    star(d, cx, top + (star_r or w * 0.1) * 0.2, star_r or w * 0.1)


def present(d, x0, y0, x1, y1, colour, ribbon=GOLD, bow=True):
    d.rectangle([x0, y0, x1, y1], fill=colour)
    rw = max(3, (x1 - x0) * 0.12)
    cx = (x0 + x1) / 2
    cy = (y0 + y1) / 2
    d.rectangle([cx - rw / 2, y0, cx + rw / 2, y1], fill=ribbon)
    d.rectangle([x0, cy - rw / 2, x1, cy + rw / 2], fill=ribbon)
    if bow:
        b = rw * 1.6
        d.polygon([(cx, y0), (cx - b * 1.6, y0 - b), (cx - b * 1.6, y0 + b * 0.2)], fill=ribbon)
        d.polygon([(cx, y0), (cx + b * 1.6, y0 - b), (cx + b * 1.6, y0 + b * 0.2)], fill=ribbon)


def gift_wrap(d, x0, y0, x1, y1, colour, dots, ribbon=GOLD, spacing=40, seed=1):
    """Box face: colour with a polka-dot pattern and a vertical ribbon."""
    d.rectangle([x0, y0, x1, y1], fill=colour)
    r = spacing * 0.14
    row = 0
    y = y0 + spacing / 2
    while y < y1:
        x = x0 + spacing / 2 + (spacing / 2 if row % 2 else 0)
        while x < x1:
            d.ellipse([x - r, y - r, x + r, y + r], fill=dots)
            x += spacing
        y += spacing * 0.8
        row += 1
    cx = (x0 + x1) / 2
    rw = max(4, (x1 - x0) * 0.08)
    d.rectangle([cx - rw / 2, y0, cx + rw / 2, y1], fill=ribbon)


def poinsettia(d, cx, cy, r):
    for k in range(6):
        a = math.radians(30 + 60 * k)
        tip = (cx + r * math.cos(a), cy + r * math.sin(a))
        side = r * 0.32
        l = (cx + side * math.cos(a + 1.2), cy + side * math.sin(a + 1.2))
        rr = (cx + side * math.cos(a - 1.2), cy + side * math.sin(a - 1.2))
        d.polygon([(cx, cy), l, tip, rr], fill=(210, 25, 40))
    for k in range(6):
        a = math.radians(60 * k)
        tip = (cx + r * 0.75 * math.cos(a), cy + r * 0.75 * math.sin(a))
        side = r * 0.25
        l = (cx + side * math.cos(a + 1.1), cy + side * math.sin(a + 1.1))
        rr = (cx + side * math.cos(a - 1.1), cy + side * math.sin(a - 1.1))
        d.polygon([(cx, cy), l, tip, rr], fill=(235, 50, 60))
    for k in range(5):
        a = math.radians(72 * k)
        x, y = cx + r * 0.12 * math.cos(a), cy + r * 0.12 * math.sin(a)
        d.ellipse([x - r * 0.07, y - r * 0.07, x + r * 0.07, y + r * 0.07], fill=GOLD)


def potted_poinsettia(d, cx, base_y, pot_w, pot_h, stem_h, flower_r):
    """Pot (trapezoid), stem, two leaves and a poinsettia.  Returns the
    flower centre y (where a butterfly can sit)."""
    d.polygon([(cx - pot_w / 2, base_y - pot_h), (cx + pot_w / 2, base_y - pot_h),
               (cx + pot_w * 0.38, base_y), (cx - pot_w * 0.38, base_y)], fill=(190, 90, 50))
    d.rectangle([cx - pot_w * 0.55, base_y - pot_h - pot_h * 0.25, cx + pot_w * 0.55, base_y - pot_h],
                fill=(210, 110, 60))
    top = base_y - pot_h * 1.25
    fy = top - stem_h
    sw = max(4, pot_w * 0.1)
    d.rectangle([cx - sw / 2, fy, cx + sw / 2, top], fill=(30, 120, 50))
    ly = top - stem_h * 0.45
    d.polygon([(cx, ly), (cx - pot_w * 0.55, ly - stem_h * 0.25), (cx - pot_w * 0.2, ly + stem_h * 0.05)],
              fill=(40, 140, 60))
    d.polygon([(cx, ly + stem_h * 0.1), (cx + pot_w * 0.55, ly - stem_h * 0.15), (cx + pot_w * 0.2, ly + stem_h * 0.15)],
              fill=(40, 140, 60))
    poinsettia(d, cx, fy, flower_r)
    return fy


def snow_mound(d, cx, base_y, w, h, fill=(235, 242, 250), edge=(190, 205, 225)):
    d.chord([cx - w / 2, base_y - 2 * h, cx + w / 2, base_y + 2 * h * 0.02], 180, 360, fill=fill, outline=edge,
            width=max(2, int(h * 0.08)))
    d.rectangle([cx - w / 2, base_y - h * 0.02, cx + w / 2, base_y], fill=fill)


def scatter_snowflakes(d, box, n, r_range, colour, seed=7, avoid=()):
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    done = []
    tries = 0
    while len(done) < n and tries < n * 60:
        tries += 1
        r = rnd.uniform(*r_range)
        x, y = rnd.uniform(x0 + r, x1 - r), rnd.uniform(y0 + r, y1 - r)
        if any(ax0 - r < x < ax1 + r and ay0 - r < y < ay1 + r for ax0, ay0, ax1, ay1 in avoid):
            continue
        if any(math.hypot(x - px_, y - py_) < 2.2 * (r + pr) for px_, py_, pr in done):
            continue
        snowflake(d, x, y, r, fill=colour, rot=rnd.uniform(0, 60))
        done.append((x, y, r))


def vertical_gradient(img, box, top, bottom):
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = [int(v) for v in box]
    h = max(1, y1 - y0)
    for y in range(y0, y1):
        t = (y - y0) / h
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.line([(x0, y), (x1, y)], fill=c)
