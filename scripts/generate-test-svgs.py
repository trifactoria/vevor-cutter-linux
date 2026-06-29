#!/usr/bin/env python3
from pathlib import Path

OUT = Path("test-svg")
OUT.mkdir(exist_ok=True)

def header(name, w, h):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg"
     width="{w}in" height="{h}in"
     viewBox="0 0 {w} {h}">
  <g id="{name}" fill="none" stroke="#000000" stroke-width="0.001">
'''

def footer():
    return '''  </g>
</svg>
'''

def path(id_, d):
    return f'    <path id="{id_}" d="{d}"/>\n'

def rect_path(x, y, w, h):
    return f"M {x} {y} L {x+w} {y} L {x+w} {y+h} L {x} {y+h} Z"

def diamond_path(cx, cy, r):
    return f"M {cx} {cy-r} L {cx+r} {cy} L {cx} {cy+r} L {cx-r} {cy} Z"

def write(name, w, h, paths):
    body = header(name.replace(".svg", ""), w, h)
    for id_, d in paths:
        body += path(id_, d)
    body += footer()
    (OUT / name).write_text(body)

# tiny comms + geometry sanity
write("01-quarter-inch-square.svg", 1.0, 1.0, [
    ("square-025", rect_path(0.25, 0.25, 0.25, 0.25)),
])

# blade offset sheet: separate paths only, no compound travel-path junk
write("02-blade-offset-basic.svg", 4.0, 2.5, [
    ("square-0125", rect_path(0.25, 0.25, 0.125, 0.125)),
    ("square-025",  rect_path(0.60, 0.25, 0.25, 0.25)),
    ("square-050",  rect_path(1.10, 0.25, 0.50, 0.50)),
    ("diamond-050", diamond_path(2.10, 0.50, 0.25)),
    ("v-test", "M 0.30 1.25 L 0.50 1.25 L 0.75 1.95 L 1.00 1.25 L 1.20 1.25 L 0.85 2.20 L 0.65 2.20 Z"),
    ("w-test", "M 1.50 1.25 L 1.70 1.25 L 1.85 1.85 L 2.05 1.25 L 2.25 1.85 L 2.40 1.25 L 2.60 1.25 L 2.35 2.20 L 2.12 2.20 L 2.05 1.85 L 1.98 2.20 L 1.75 2.20 Z"),
    ("m-test", "M 2.90 2.20 L 2.90 1.25 L 3.10 1.25 L 3.35 1.75 L 3.60 1.25 L 3.80 1.25 L 3.80 2.20 L 3.60 2.20 L 3.60 1.65 L 3.42 2.05 L 3.28 2.05 L 3.10 1.65 L 3.10 2.20 Z"),
])

# sharper corner / detail torture test
write("03-tiny-detail-test.svg", 3.0, 1.25, [
    ("tiny-square-0125", rect_path(0.20, 0.20, 0.125, 0.125)),
    ("tiny-square-01875", rect_path(0.50, 0.20, 0.1875, 0.1875)),
    ("tiny-v", "M 0.90 0.20 L 1.03 0.20 L 1.18 0.65 L 1.33 0.20 L 1.46 0.20 L 1.24 0.90 L 1.12 0.90 Z"),
    ("tiny-w", "M 1.75 0.20 L 1.88 0.20 L 1.98 0.68 L 2.12 0.20 L 2.26 0.68 L 2.36 0.20 L 2.49 0.20 L 2.31 0.90 L 2.19 0.90 L 2.12 0.55 L 2.05 0.90 L 1.93 0.90 Z"),
])

print("Generated test SVGs:")
for p in sorted(OUT.glob("*.svg")):
    print(" ", p)
