"""Synthetic stand-ins for the photo cutouts (tests, demos, README pictures).

Simple figures drawn from circles, triangles and lines on a transparent
background: no photos, so they can live in a public repo.
"""

import math

from PIL import Image, ImageDraw

SKIN = (240, 200, 170, 255)
HAIR = (150, 100, 60, 255)

POSES = {
    #             dress colour        left arm, right arm (deg from down), legs spread, mirror
    "person_reach": ((220, 40, 70, 255), (-100, 15), 12, False),
    "person_reach2": ((200, 30, 90, 255), (-95, 20), 10, False),
    "person_crouch": ((210, 40, 60, 255), (60, -30), 35, False),
    "person_beam": ((240, 120, 150, 255), (80, -80), 8, False),
    "person_jump": ((240, 90, 110, 255), (150, -150), 30, False),
    "person_slide": ((230, 70, 90, 255), (40, -60), 45, True),
    "person_climb": ((90, 140, 220, 255), (160, -130), 25, True),
}

WINGS = {
    "butterfly_open": ((40, 40, 40, 255), (240, 200, 90, 255), True),
    "butterfly_side": ((50, 45, 40, 255), (230, 190, 80, 255), False),
    "butterfly_side2": ((60, 50, 40, 255), (220, 170, 70, 255), False),
    "butterfly_owl": ((120, 90, 60, 255), (200, 170, 120, 255), False),
    "butterfly_owl2": ((110, 80, 55, 255), (210, 180, 130, 255), False),
    "butterfly_blue": ((30, 90, 220, 255), (120, 180, 255, 255), True),
}


def _limb(d, p, ang_deg, ln, w, col):
    a = math.radians(ang_deg)
    q = (p[0] + ln * math.sin(a), p[1] + ln * math.cos(a))
    d.line([p, q], fill=col, width=w)
    r = w // 2
    d.ellipse([q[0] - r, q[1] - r, q[0] + r, q[1] + r], fill=col)
    return q


def kid(role):
    dress, (la, ra), spread, mirror = POSES[role]
    W, H = 600, 900
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = W // 2
    # legs
    for s in (-1, 1):
        q = _limb(d, (cx + s * 35, 560), s * spread, 260, 46, (250, 235, 240, 255))
        d.ellipse([q[0] - 40, q[1] - 22, q[0] + 40, q[1] + 22], fill=(60, 60, 70, 255))
    # arms
    _limb(d, (cx - 70, 330), la, 210, 36, SKIN)
    _limb(d, (cx + 70, 330), ra, 210, 36, SKIN)
    # dress (triangle) and body
    d.polygon([(cx - 80, 300), (cx + 80, 300), (cx + 170, 600), (cx - 170, 600)], fill=dress)
    d.rectangle([cx - 80, 290, cx + 80, 360], fill=dress)
    # head and hair
    d.ellipse([cx - 105, 70, cx + 105, 290], fill=HAIR)
    d.ellipse([cx - 85, 105, cx + 85, 285], fill=SKIN)
    d.pieslice([cx - 105, 70, cx + 105, 250], 180, 360, fill=HAIR)
    d.ellipse([cx - 40, 170, cx - 20, 190], fill=(40, 40, 40, 255))
    d.ellipse([cx + 20, 170, cx + 40, 190], fill=(40, 40, 40, 255))
    d.arc([cx - 35, 200, cx + 35, 250], 20, 160, fill=(180, 60, 60, 255), width=6)
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return im


def _box(xa, xb, y0, y1):
    return [min(xa, xb), y0, max(xa, xb), y1]


def butterfly(role):
    edge, fill, open_wings = WINGS[role]
    W, H = (800, 520) if open_wings else (640, 640)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = W // 2, H // 2
    if open_wings:
        for s in (-1, 1):
            d.ellipse(_box(cx, cx + s * 380, 20, 300), fill=edge)
            d.ellipse(_box(cx + s * 20, cx + s * 350, 45, 280), fill=fill)
            d.ellipse(_box(cx, cx + s * 260, 250, 500), fill=edge)
            d.ellipse(_box(cx + s * 20, cx + s * 235, 270, 475), fill=fill)
            d.ellipse([cx + s * 200 - 25, 140, cx + s * 200 + 25, 190], fill=(255, 255, 255, 255))
        d.rounded_rectangle([cx - 14, 120, cx + 14, 430], 14, fill=(30, 30, 30, 255))
        d.line([(cx, 125), (cx - 90, 20)], fill=(30, 30, 30, 255), width=6)
        d.line([(cx, 125), (cx + 90, 20)], fill=(30, 30, 30, 255), width=6)
    else:
        d.ellipse([140, 40, 620, 470], fill=edge)
        d.ellipse([170, 70, 590, 440], fill=fill)
        d.ellipse([140, 330, 470, 620], fill=edge)
        d.ellipse([165, 355, 445, 595], fill=fill)
        d.ellipse([360, 180, 450, 270], fill=(30, 30, 30, 255))
        d.ellipse([380, 200, 430, 250], fill=fill)
        d.rounded_rectangle([90, 300, 200, 340], 18, fill=(30, 30, 30, 255))
        d.line([(100, 310), (20, 220)], fill=(30, 30, 30, 255), width=6)
    return im


def face():
    W, H = 600, 760
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    full = Image.new("RGBA", (W, H), (190, 220, 200, 255))
    d = ImageDraw.Draw(full)
    d.ellipse([120, 80, 480, 560], fill=HAIR)
    d.ellipse([150, 140, 450, 560], fill=SKIN)
    d.pieslice([120, 80, 480, 420], 180, 360, fill=HAIR)
    d.ellipse([220, 300, 260, 340], fill=(40, 40, 40, 255))
    d.ellipse([340, 300, 380, 340], fill=(40, 40, 40, 255))
    d.arc([230, 380, 370, 480], 20, 160, fill=(180, 60, 60, 255), width=10)
    d.polygon([(100, 760), (300, 600), (500, 760)], fill=(220, 40, 70, 255))
    d.ellipse([60, 500, 200, 620], fill=(30, 90, 220, 255))
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).ellipse([0, 0, W - 1, H - 1], fill=255)
    im.paste(full, (0, 0), m)
    return im


def make(role):
    if role in POSES:
        return kid(role)
    if role in WINGS:
        return butterfly(role)
    if role == "person_face":
        return face()
    raise KeyError(role)
