"""A one-page PDF writer for placed pictures and lines (stdlib + Pillow).

A JPEG that needs no change is embedded byte for byte (DCTDecode).  Anything else
is decoded once and stored losslessly (Flate); nothing is resampled either way:
the PDF scales the pixels, the printer does the rest.
"""
import io
import zlib

from PIL import Image, ImageOps

PT = 72.0


def load_for_pdf(path):
    """-> (kind, data, (w_px, h_px), colorspace, note).  kind 'jpeg' keeps the file's bytes."""
    with open(path, "rb") as fh:
        raw = fh.read()
    im = Image.open(io.BytesIO(raw))
    note = None
    orient = im.getexif().get(0x0112, 1) if hasattr(im, "getexif") else 1
    if im.format == "JPEG" and im.mode in ("RGB", "L") and orient in (1, None):
        return "jpeg", raw, im.size, "/DeviceRGB" if im.mode == "RGB" else "/DeviceGray", None
    if im.format == "JPEG":
        note = ("re-encoded losslessly (EXIF rotation applied)" if orient not in (1, None)
                else f"{im.mode} JPEG stored losslessly")
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, "white")
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    elif im.mode != "L":
        im = im.convert("RGB")
    cs = "/DeviceGray" if im.mode == "L" else "/DeviceRGB"
    return "flate", zlib.compress(im.tobytes(), 6), im.size, cs, note


class Pdf:
    def __init__(self, w_in, h_in):
        self.w, self.h = w_in * PT, h_in * PT
        self.content = []
        self.images = []        # (name, kind, data, size, cs)

    def image(self, loaded, x_in, y_in, w_in, h_in, clip=None, rotated=False):
        """Draw a loaded picture with its top-left at (x, y) inches from the top-left of the page.
        clip: (x, y, w, h, r) inches, a rounded rectangle the picture is cut to.  rotated: the picture is turned
        90 degrees clockwise to fill the w x h box (the picture's own shape is h x w)."""
        kind, data, size, cs, _ = loaded
        name = f"Im{len(self.images) + 1}"
        self.images.append((name, kind, data, size, cs))
        c = ["q"]
        if clip:
            c.append(self._rrect(*clip) + " W n")
        if rotated:
            c.append(f"0 {-h_in * PT:.4f} {w_in * PT:.4f} 0 {x_in * PT:.4f} {self.h - y_in * PT:.4f} cm /{name} Do Q")
        else:
            c.append(f"{w_in * PT:.4f} 0 0 {h_in * PT:.4f} {x_in * PT:.4f} {self.h - (y_in + h_in) * PT:.4f} cm /{name} Do Q")
        self.content.append("\n".join(c))

    def _rrect(self, x, y, w, h, r):
        X, Y0, W, H, R = x * PT, self.h - (y + h) * PT, w * PT, h * PT, r * PT
        if R <= 0:
            return f"{X:.4f} {Y0:.4f} {W:.4f} {H:.4f} re"
        k = 0.5522847498 * R
        p = [f"{X + R:.4f} {Y0:.4f} m", f"{X + W - R:.4f} {Y0:.4f} l",
             f"{X + W - R + k:.4f} {Y0:.4f} {X + W:.4f} {Y0 + R - k:.4f} {X + W:.4f} {Y0 + R:.4f} c",
             f"{X + W:.4f} {Y0 + H - R:.4f} l",
             f"{X + W:.4f} {Y0 + H - R + k:.4f} {X + W - R + k:.4f} {Y0 + H:.4f} {X + W - R:.4f} {Y0 + H:.4f} c",
             f"{X + R:.4f} {Y0 + H:.4f} l",
             f"{X + R - k:.4f} {Y0 + H:.4f} {X:.4f} {Y0 + H - R + k:.4f} {X:.4f} {Y0 + H - R:.4f} c",
             f"{X:.4f} {Y0 + R:.4f} l",
             f"{X:.4f} {Y0 + R - k:.4f} {X + R - k:.4f} {Y0:.4f} {X + R:.4f} {Y0:.4f} c h"]
        return " ".join(p)

    def line(self, x0, y0, x1, y1, width_in):
        self.content.append(f"q 0 G {width_in * PT:.4f} w {x0 * PT:.4f} {self.h - y0 * PT:.4f} m "
                            f"{x1 * PT:.4f} {self.h - y1 * PT:.4f} l S Q")

    def tobytes(self):
        objs = []                                   # bodies of objects 1..n

        def add(b):
            objs.append(b if isinstance(b, bytes) else b.encode("latin-1"))
            return len(objs)

        add("<< /Type /Catalog /Pages 2 0 R >>")
        add("<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
        add("")                                     # page, filled below
        stream = "\n".join(self.content).encode("latin-1")
        cont = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        xo = []
        for name, kind, data, (w, h), cs in self.images:
            filt = "/DCTDecode" if kind == "jpeg" else "/FlateDecode"
            n = add(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace {cs} "
                    f"/BitsPerComponent 8 /Filter {filt} /Length {len(data)} >>\nstream\n".encode("latin-1")
                    + data + b"\nendstream")
            xo.append(f"/{name} {n} 0 R")
        objs[2] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.w:.4f} {self.h:.4f}] /Contents {cont} 0 R "
                   f"/Resources << /XObject << {' '.join(xo)} >> >> >>").encode("latin-1")
        out = bytearray(b"%PDF-1.4\n")
        offs = []
        for i, b in enumerate(objs, 1):
            offs.append(len(out))
            out += b"%d 0 obj\n" % i + b + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        for o in offs:
            out += b"%010d 00000 n \n" % o
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
        return bytes(out)
