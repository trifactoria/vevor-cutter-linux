#!/usr/bin/env python3
from pathlib import Path

OUT = Path("test-svg")
OUT.mkdir(exist_ok=True)

def svg(name, body, w=4, h=3):
    Path(OUT / name).write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg"
     width="{w}in" height="{h}in"
     viewBox="0 0 {w} {h}">
  <g id="cut-paths" fill="none" stroke="#000000" stroke-width="0.001">
{body}
  </g>
</svg>
''')

# 1/4 inch square at origin-ish, plus bigger reference squares
svg("test-025-square.svg", '''
    <path id="square-025" d="M 0.25 0.25 L 0.50 0.25 L 0.50 0.50 L 0.25 0.50 Z"/>
''', 1, 1)

svg("blade-offset-basic.svg", '''
    <path id="square-025" d="M 0.25 0.25 L 0.50 0.25 L 0.50 0.50 L 0.25 0.50 Z"/>
    <path id="square-050" d="M 0.75 0.25 L 1.25 0.25 L 1.25 0.75 L 0.75 0.75 Z"/>
    <path id="diamond-050" d="M 1.75 0.25 L 2.00 0.50 L 1.75 0.75 L 1.50 0.50 Z"/>
    <path id="triangle" d="M 2.50 0.75 L 2.75 0.25 L 3.00 0.75 Z"/>
    <path id="v-left-right-test" d="M 0.30 1.25 L 0.45 1.25 L 0.60 1.75 L 0.75 1.25 L 0.90 1.25 L 0.65 2.00 L 0.55 2.00 Z"/>
    <path id="w-test" d="M 1.10 1.25 L 1.25 1.25 L 1.35 1.75 L 1.50 1.25 L 1.65 1.75 L 1.75 1.25 L 1.90 1.25 L 1.72 2.00 L 1.58 2.00 L 1.50 1.65 L 1.42 2.00 L 1.28 2.00 Z"/>
    <path id="m-test" d="M 2.10 2.00 L 2.10 1.25 L 2.25 1.25 L 2.45 1.65 L 2.65 1.25 L 2.80 1.25 L 2.80 2.00 L 2.65 2.00 L 2.65 1.55 L 2.48 1.90 L 2.42 1.90 L 2.25 1.55 L 2.25 2.00 Z"/>
''', 3.25, 2.25)

svg("tiny-detail-test.svg", '''
    <path id="tiny-square-0125" d="M 0.25 0.25 L 0.375 0.25 L 0.375 0.375 L 0.25 0.375 Z"/>
    <path id="tiny-square-01875" d="M 0.55 0.25 L 0.7375 0.25 L 0.7375 0.4375 L 0.55 0.4375 Z"/>
    <path id="tiny-v" d="M 1.00 0.25 L 1.10 0.25 L 1.20 0.55 L 1.30 0.25 L 1.40 0.25 L 1.23 0.75 L 1.17 0.75 Z"/>
    <path id="tiny-w" d="M 1.65 0.25 L 1.75 0.25 L 1.82 0.58 L 1.92 0.25 L 2.02 0.58 L 2.09 0.25 L 2.19 0.25 L 2.06 0.75 L 1.98 0.75 L 1.92 0.50 L 1.86 0.75 L 1.78 0.75 Z"/>
''', 2.5, 1)

print("Generated:")
for p in sorted(OUT.glob("*.svg")):
    print(" ", p)
