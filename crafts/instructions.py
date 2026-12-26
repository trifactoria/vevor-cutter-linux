"""One-page instruction sheets: numbered steps on the left, diagrams on the
right (letter, 150 dpi)."""

import math

from PIL import Image, ImageDraw

from .common import font

IDPI = 150
W, H = int(8.5 * IDPI), int(11 * IDPI)
M = int(0.5 * IDPI)

VALLEY = (0, 150, 0)
CUTC = (220, 0, 0)
INK = (30, 30, 30)
SOFT = (120, 120, 120)


def wrap(text, fnt, width):
    lines = []
    for para in text.split("\n"):
        words = para.split()
        line = ""
        for w in words:
            t = (line + " " + w).strip()
            if fnt.getlength(t) <= width:
                line = t
            else:
                if line:
                    lines.append(line)
                line = w
        lines.append(line)
    return lines


class Sheet:
    def __init__(self, title, subtitle=None):
        self.img = Image.new("RGB", (W, H), "white")
        self.d = ImageDraw.Draw(self.img)
        self.d.text((M, M), title, font=font("serif", 40), fill=INK)
        y = M + 52
        if subtitle:
            for ln in wrap(subtitle, font("sans", 20), W - 2 * M):
                self.d.text((M, y), ln, font=font("sans", 20), fill=SOFT)
                y += 25
        self.d.line([(M, y + 6), (W - M, y + 6)], fill=(200, 200, 200), width=2)
        self.y = y + 20
        self.n = 0

    def step(self, text, width=None, diagram=None, diagram_w=None, gap=14):
        """A numbered step; `diagram` (PIL image) goes to the right of the text."""
        self.n += 1
        dw = 0
        if diagram is not None:
            dw = diagram_w or diagram.width
            if diagram.width != dw:
                diagram = diagram.resize((dw, round(diagram.height * dw / diagram.width)), Image.LANCZOS)
        tw = width or (W - 2 * M - (dw + 20 if diagram is not None else 0) - 40)
        f = font("sans", 21)
        fb = font("bold", 22)
        x = M
        r = 15
        self.d.ellipse([x, self.y, x + 2 * r, self.y + 2 * r], fill=(40, 110, 60))
        self.d.text((x + r, self.y + r), str(self.n), font=font("bold", 20), fill="white", anchor="mm")
        ty = self.y + 3
        head = ""
        if text.startswith("**"):
            head, text = text[2:].split("**", 1)
            text = text.lstrip()
        hw = fb.getlength(head + " ") if head else 0
        first = wrap(text, f, tw - hw)[0] if text else ""
        if head:
            self.d.text((x + 40, ty), head, font=fb, fill=INK)
        self.d.text((x + 40 + hw, ty), first, font=f, fill=INK)
        ty += 27
        rest = text[len(first):].strip()
        for ln in (wrap(rest, f, tw) if rest else []):
            self.d.text((x + 40, ty), ln, font=f, fill=INK)
            ty += 27
        bottom = ty
        if diagram is not None:
            dx = W - M - dw
            self.img.paste(diagram, (dx, self.y))
            bottom = max(bottom, self.y + diagram.height)
        self.y = bottom + gap
        return self.y

    def note(self, text, size=18, colour=SOFT):
        f = font("sans", size)
        for ln in wrap(text, f, W - 2 * M):
            self.d.text((M, self.y), ln, font=f, fill=colour)
            self.y += size + 6
        self.y += 6

    def legend(self, items):
        """items: [(kind, label)] kind in cut | valley | mountain | print."""
        x = M
        f = font("sans", 18)
        for kind, label in items:
            if kind == "cut":
                self.d.line([(x, self.y + 10), (x + 40, self.y + 10)], fill=CUTC, width=4)
            elif kind == "valley":
                self.d.line([(x, self.y + 10), (x + 40, self.y + 10)], fill=VALLEY, width=4)
            elif kind == "mountain":
                dashed(self.d, (x, self.y + 10), (x + 40, self.y + 10), VALLEY, 4, 8, 5)
            self.d.text((x + 48, self.y), label, font=f, fill=INK)
            x += 60 + int(f.getlength(label)) + 20
        self.y += 34

    def done(self):
        return self.img


def dashed(d, a, b, fill, width, on=10, off=6):
    ln = math.dist(a, b)
    if ln == 0:
        return
    ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
    t = 0.0
    while t < ln:
        t1 = min(ln, t + on)
        d.line([(a[0] + ux * t, a[1] + uy * t), (a[0] + ux * t1, a[1] + uy * t1)], fill=fill, width=width)
        t = t1 + off


def arrow(d, a, b, fill=INK, width=4, head=14):
    d.line([a, b], fill=fill, width=width)
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    for s in (-1, 1):
        q = (b[0] - head * math.cos(ang + s * 0.45), b[1] - head * math.sin(ang + s * 0.45))
        d.line([b, q], fill=fill, width=width)


def sheet_diagram(sheet, page_img, width=420, show_folds=True, scale_print=True):
    """Small picture of the cut sheet: faded print + cut lines + folds."""
    k = width / 8.5
    h = round(11 * k)
    im = page_img.resize((width, h), Image.LANCZOS).convert("RGB")
    im = Image.blend(im, Image.new("RGB", im.size, "white"), 0.55)
    d = ImageDraw.Draw(im)
    if show_folds:
        for pts, kind, _ in sheet.folds:
            P = [(x * k, y * k) for x, y in pts]
            if kind == "mountain":
                for a, b in zip(P, P[1:]):
                    dashed(d, a, b, VALLEY, 3, 7, 4)
            else:
                d.line(P, fill=VALLEY, width=3)
    for pts, closed, _ in sheet.cuts:
        P = [(x * k, y * k) for x, y in pts]
        if closed:
            P.append(P[0])
        d.line(P, fill=CUTC, width=2)
    d.rectangle([0, 0, width - 1, h - 1], outline=(120, 120, 120), width=2)
    return im
