"""Raster previews without third-party libraries: read a PPM from pdftoppm,
draw lines, write a PNG with zlib + struct."""

import math
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path


class Canvas:
    def __init__(self, w, h, rgb=(255, 255, 255)):
        self.w, self.h = w, h
        self.px = bytearray(bytes(rgb) * (w * h))

    @classmethod
    def from_ppm(cls, data):
        # P6 header: magic, width, height, maxval, separated by whitespace.
        parts = []
        i = 0
        while len(parts) < 4:
            while data[i:i + 1].isspace():
                i += 1
            if data[i:i + 1] == b"#":
                while data[i:i + 1] not in (b"\n", b""):
                    i += 1
                continue
            j = i
            while not data[j:j + 1].isspace():
                j += 1
            parts.append(data[i:j])
            i = j
        i += 1
        if parts[0] != b"P6" or int(parts[3]) != 255:
            raise ValueError("expected an 8-bit P6 PPM")
        c = cls.__new__(cls)
        c.w, c.h = int(parts[1]), int(parts[2])
        c.px = bytearray(data[i:i + c.w * c.h * 3])
        return c

    def blend(self, x, y, rgb, alpha=1.0):
        if 0 <= x < self.w and 0 <= y < self.h:
            k = (y * self.w + x) * 3
            if alpha >= 1.0:
                self.px[k:k + 3] = bytes(rgb)
            else:
                for n in range(3):
                    self.px[k + n] = int(self.px[k + n] * (1 - alpha) + rgb[n] * alpha)

    def dot(self, x, y, rgb, width=1.0, alpha=1.0):
        r = width / 2.0
        if r <= 0.75:
            self.blend(int(round(x)), int(round(y)), rgb, alpha)
            return
        ri = int(math.ceil(r))
        cx, cy = int(round(x)), int(round(y))
        for yy in range(cy - ri, cy + ri + 1):
            for xx in range(cx - ri, cx + ri + 1):
                if (xx - x) ** 2 + (yy - y) ** 2 <= r * r:
                    self.blend(xx, yy, rgb, alpha)

    def line(self, p0, p1, rgb, width=1.0, dash=None, alpha=1.0):
        (x0, y0), (x1, y1) = p0, p1
        ln = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(ln * 2))
        for i in range(n + 1):
            t = i / n
            if dash and int(t * ln / dash) % 2:
                continue
            self.dot(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, rgb, width, alpha)

    def polyline(self, pts, rgb, width=1.0, dash=None, alpha=1.0):
        for a, b in zip(pts, pts[1:]):
            self.line(a, b, rgb, width, dash, alpha)

    def rect_fill(self, x0, y0, x1, y1, rgb, alpha=1.0):
        for y in range(max(0, int(y0)), min(self.h, int(math.ceil(y1)))):
            for x in range(max(0, int(x0)), min(self.w, int(math.ceil(x1)))):
                self.blend(x, y, rgb, alpha)

    def circle(self, c, r, rgb, width=1.0):
        n = max(16, int(2 * math.pi * r))
        pts = [(c[0] + r * math.cos(2 * math.pi * i / n), c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
        self.polyline(pts, rgb, width)

    def cross(self, c, arm, rgb, width=1.0):
        self.line((c[0] - arm, c[1]), (c[0] + arm, c[1]), rgb, width)
        self.line((c[0], c[1] - arm), (c[0], c[1] + arm), rgb, width)

    def png(self):
        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)
            raw += self.px[y * stride:(y + 1) * stride]

        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def pdf_page(pdf, dpi, fmt="ppm", page=1):
    """One page (default the first) of a PDF via pdftoppm.  Returns bytes (PPM or PNG), or None
    when pdftoppm is missing."""
    exe = shutil.which("pdftoppm")
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "page"
        fmt_flag = [] if fmt == "ppm" else [f"-{fmt}"]   # PPM is pdftoppm's default
        r = subprocess.run([exe, "-r", str(dpi), "-f", str(page), "-l", str(page), "-singlefile", *fmt_flag, str(pdf), str(out)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"pdftoppm failed on {pdf}: {r.stderr.strip()}")
        return (out.with_suffix("." + fmt)).read_bytes()


def page_canvas(width_mm, height_mm, dpi, pdf=None, warnings=None, pdf_page_no=1):
    w = int(round(width_mm / 25.4 * dpi))
    h = int(round(height_mm / 25.4 * dpi))
    if pdf:
        data = pdf_page(pdf, dpi, page=pdf_page_no)
        if data is None:
            if warnings is not None:
                warnings.append("pdftoppm not found: preview drawn on white")
        else:
            c = Canvas.from_ppm(data)
            if warnings is not None and (abs(c.w - w) > dpi * 0.5 / 25.4 or abs(c.h - h) > dpi * 0.5 / 25.4):
                warnings.append(f"PDF page is {c.w / dpi * 25.4:.1f} x {c.h / dpi * 25.4:.1f} mm, "
                                f"the SVG is {width_mm:.1f} x {height_mm:.1f} mm")
            return c
    return Canvas(w, h)
