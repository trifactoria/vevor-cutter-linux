"""Load the pure Inkcut-patch modules without Qt or Inkcut.

inkcut-patches/device/ is not a Python package (its name has a hyphen and
it has no __init__.py), and some modules use relative imports
(`from .calibration_math import ...`). This registers a synthetic package
pointing at that folder so those imports work. Only modules that import
nothing from Qt or Inkcut can be loaded this way.
"""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

PATCH_DIR = Path(__file__).resolve().parent.parent / "inkcut-patches" / "device"
PACKAGE = "vevor_calibration_patch"


def load(module: str):
    if PACKAGE not in sys.modules:
        package = types.ModuleType(PACKAGE)
        package.__path__ = [str(PATCH_DIR)]
        sys.modules[PACKAGE] = package
    return importlib.import_module(f"{PACKAGE}.{module}")
