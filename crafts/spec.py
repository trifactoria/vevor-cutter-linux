"""The private card spec: texts and figure roles.

Personal texts (names, greetings, signatures) never live in the repo. They
come from ~/.config/vevor-crafts/card.toml (or $VEVOR_CRAFTS_CONFIG_DIR, or
--spec FILE); without one the defaults below are used.  See
crafts/card.example.toml.
"""

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

DEFAULT_FIGURES = ["butterfly_open", "butterfly_blue", "person_reach"]


@dataclass
class CardSpec:
    title: str = "Merry Christmas!"           # on the back wall
    signature: str = ""                       # on the base; empty: none
    cover_title: str = "Merry Christmas"      # on the cover sticker
    figures: list = field(default_factory=lambda: list(DEFAULT_FIGURES))   # step roles, left to right
    recipient: str = ""                       # "Pop-up card for <recipient>" in the instructions
    person: str = "the person"                # how the instructions name the person figures
    card_name: str = "Pop-up Christmas card"  # job.json names
    cover_name: str = "Christmas card cover + extra stickers"
    flexagon: dict = field(default_factory=dict)    # optional: name, heading
    dodeca: dict = field(default_factory=dict)      # optional: name, intro

    def text(self, section, key, default):
        v = getattr(self, section).get(key)
        return v if isinstance(v, str) and v else default


def spec_path():
    base = os.environ.get("VEVOR_CRAFTS_CONFIG_DIR") or (Path.home() / ".config" / "vevor-crafts")
    return Path(base) / "card.toml"


def load(path=None, missing_ok=True):
    """CardSpec from a TOML file; the defaults when there is none."""
    p = Path(path) if path else spec_path()
    if not p.exists():
        if path and not missing_ok:
            raise FileNotFoundError(p)
        return CardSpec()
    with open(p, "rb") as fh:
        data = tomllib.load(fh)
    known = {f.name for f in fields(CardSpec)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"{p}: unknown keys {', '.join(unknown)}")
    spec = CardSpec(**data)
    if len(spec.figures) != len(DEFAULT_FIGURES):
        raise ValueError(f"{p}: figures needs {len(DEFAULT_FIGURES)} roles (one per step)")
    return spec
