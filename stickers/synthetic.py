"""Made-up cutouts (no photos): used by the tests and the README demo."""
from PIL import Image, ImageDraw


def butterfly(w=600, h=420, body=(40, 40, 40), wing=(235, 120, 40), antenna=6):
    """Two-wing butterfly with thin antennae (they are what tears on a small sticker)."""
    ss = 2
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = w * ss / 2, h * ss * 0.58
    for sgn in (-1, 1):
        d.ellipse([cx + (0 if sgn > 0 else -w * ss * 0.46), cy - h * ss * 0.5,
                   cx + (w * ss * 0.46 if sgn > 0 else 0), cy + h * ss * 0.05], fill=wing + (255,))
        d.ellipse([cx + (0 if sgn > 0 else -w * ss * 0.34), cy - h * ss * 0.05,
                   cx + (w * ss * 0.34 if sgn > 0 else 0), cy + h * ss * 0.4], fill=(wing[0], wing[1] + 60, wing[2] + 40, 255))
        d.line([cx, cy - h * ss * 0.3, cx + sgn * w * ss * 0.12, cy - h * ss * 0.58], fill=body + (255,), width=antenna * ss)
    d.ellipse([cx - 16 * ss, cy - h * ss * 0.32, cx + 16 * ss, cy + h * ss * 0.32], fill=body + (255,))
    return im.resize((w, h), Image.LANCZOS)


def climber(w=360, h=900, color=(40, 120, 200)):
    """Stick figure on the right of a pole that is on the left (not drawn).

    Hands grip the pole's edge (x ~ 11) near the top, the shins run down its
    far edge (x ~ 122), so the detection finds a pole about 111 px wide.
    """
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = color + (255,)
    d.ellipse([190, 25, 280, 115], fill=c)                     # head
    d.line([(235, 120), (265, 520)], fill=c, width=44)         # body
    d.line([(230, 175), (24, 200)], fill=c, width=24)          # upper arm to the pole
    d.line([(24, 70), (24, 245)], fill=c, width=26)            # forearm and hand along the pole edge
    d.line([(265, 520), (135, 545), (135, 820)], fill=c, width=26)  # leg: shin along the pole
    d.ellipse([122, 790, 176, 844], fill=c)                    # foot
    return im


def ring(size=400, hole=120, color=(200, 40, 60)):
    """A disc with a hole in it."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([0, 0, size - 1, size - 1], fill=color + (255,))
    c = size // 2
    d.ellipse([c - hole // 2, c - hole // 2, c + hole // 2, c + hole // 2], fill=(0, 0, 0, 0))
    return im


def photo(w=800, h=600):
    """A made-up RGB 'photo': gradient with a few shapes."""
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = (60 + 140 * x // w, 120 + 100 * y // h, 220 - 120 * x // w)
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.3, h * 0.2, w * 0.7, h * 0.8], fill=(250, 220, 90))
    d.ellipse([w * 0.4, h * 0.38, w * 0.46, h * 0.46], fill=(40, 40, 40))
    d.ellipse([w * 0.54, h * 0.38, w * 0.6, h * 0.46], fill=(40, 40, 40))
    d.arc([w * 0.4, h * 0.45, w * 0.6, h * 0.7], 20, 160, fill=(150, 30, 30), width=8)
    return im
