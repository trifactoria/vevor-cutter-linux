#!/usr/bin/env python3
"""Generate the coarse Inkcut calibration SVG and preprocessed HPGL."""

from __future__ import annotations

import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent.parent
VENV_PYTHON = ROOT / ".venv-inkcut" / "bin" / "python"


def _inside_inkcut_venv() -> bool:
    return Path(sys.prefix).resolve() == (ROOT / ".venv-inkcut").resolve()


def main() -> int:
    if not _inside_inkcut_venv():
        if not VENV_PYTHON.is_file():
            raise SystemExit(
                "Inkcut virtualenv not found. Run scripts/setup-inkcut.sh first."
            )
        os.execv(
            str(VENV_PYTHON),
            [str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]],
        )

    try:
        from inkcut.device.calibration import generate_coarse_calibration
    except ImportError as error:
        raise SystemExit(
            "Calibration module is not installed. Run "
            "scripts/patch-inkcut-calibration.sh first."
        ) from error

    generate_coarse_calibration(ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
