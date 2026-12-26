"""Shared helpers for the crafts tests: repo root on sys.path, and whether
the imaging libraries (Pillow, numpy, OpenCV) are there.  The tests use the
synthetic image set only (no photos)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import cv2  # noqa: F401
    import numpy  # noqa: F401
    import PIL  # noqa: F401
    HAVE_IMAGING = True
except ImportError:
    HAVE_IMAGING = False
