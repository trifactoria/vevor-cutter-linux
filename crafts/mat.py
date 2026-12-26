"""2D affine maps as 3x3 tuples, and painting a warped image into a polygon."""

import math

from PIL import Image, ImageDraw


def M3(a, b, c, d, e, f):
    """x' = a x + b y + c, y' = d x + e y + f."""
    return ((a, b, c), (d, e, f), (0.0, 0.0, 1.0))


IDENT = M3(1, 0, 0, 0, 1, 0)


def mm(*ms):
    out = ms[0]
    for B in ms[1:]:
        A = out
        out = tuple(tuple(sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)) for i in range(3))
    return out


def inv3(A):
    (a, b, c), (d, e, f), _ = A
    k = a * e - b * d
    ia, ib, id_, ie = e / k, -b / k, -d / k, a / k
    return M3(ia, ib, -(ia * c + ib * f), id_, ie, -(id_ * c + ie * f))


def ap(A, p):
    return (A[0][0] * p[0] + A[0][1] * p[1] + A[0][2], A[1][0] * p[0] + A[1][1] * p[1] + A[1][2])


def warp_into(dst, src, A, poly, grow=1.5):
    """Paint src onto dst inside polygon `poly` (dst px), where A maps dst px
    to src px.  The polygon is grown by `grow` px so neighbours meet."""
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    ox, oy = int(math.floor(min(xs))) - 2, int(math.floor(min(ys))) - 2
    w, h = int(math.ceil(max(xs))) + 3 - ox, int(math.ceil(max(ys))) + 3 - oy
    T = mm(A, M3(1, 0, ox, 0, 1, oy))
    data = (T[0][0], T[0][1], T[0][2], T[1][0], T[1][1], T[1][2])
    tile = src.transform((w, h), Image.AFFINE, data, resample=Image.BICUBIC)
    m = Image.new("L", (w, h), 0)
    cx = sum(xs) / len(xs); cy = sum(ys) / len(ys)
    grown = []
    for x, y in poly:
        dx, dy = x - cx, y - cy
        ln = math.hypot(dx, dy) or 1
        grown.append((x + dx / ln * grow - ox, y + dy / ln * grow - oy))
    ImageDraw.Draw(m).polygon(grown, fill=255)
    dst.paste(tile, (ox, oy), m)
