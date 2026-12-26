"""Sheet specs (TOML or CLI flags) and the build from specs to job folders."""
import datetime
import inspect
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

from . import job as J
from . import nest
from .styles import STYLES

TOP_KEYS = {"name", "notes", "slug", "layout", "sticker"}
ITEM_KEYS = {"image", "style", "copies", "label"}
OUTLINE_KEYS = {"close_mm", "min_feature_mm", "min_hole_mm2", "smooth_mm", "simplify_px"}


@dataclass
class Item:
    style: str
    image: Path
    copies: int = 1
    params: dict = field(default_factory=dict)


@dataclass
class Spec:
    name: str
    items: list
    notes: str = ""
    slug: str = ""


def _style_keys(style):
    fn = STYLES[style]
    keys = set(inspect.signature(fn).parameters) - {"im", "label", "outline"}
    return keys | OUTLINE_KEYS


def _item(d, base, where):
    d = dict(d)
    style = d.pop("style", "plain")
    if style not in STYLES:
        raise ValueError(f"{where}: unknown style {style!r} (use {', '.join(STYLES)})")
    if "image" not in d:
        raise ValueError(f"{where}: image is missing")
    image = Path(d.pop("image")).expanduser()
    if not image.is_absolute():
        image = base / image
    copies = int(d.pop("copies", 1))
    if copies < 1:
        raise ValueError(f"{where}: copies must be at least 1")
    label = d.pop("label", "")
    bad = set(d) - _style_keys(style)
    if bad:
        raise ValueError(f"{where}: unknown key(s) {sorted(bad)} for style {style!r}; "
                         f"known: {sorted(_style_keys(style) | ITEM_KEYS)}")
    if label:
        d["label"] = label
    return Item(style, image, copies, d)


def load_spec(path):
    import tomllib
    path = Path(path)
    with open(path, "rb") as f:
        data = tomllib.load(f)
    bad = set(data) - TOP_KEYS
    if bad:
        raise ValueError(f"{path}: unknown top-level key(s) {sorted(bad)}")
    if data.get("layout", "nest") != "nest":
        raise ValueError(f"{path}: layout must be 'nest'")
    items = [_item(d, path.parent, f"{path.name} sticker #{i}") for i, d in enumerate(data.get("sticker", []), 1)]
    if not items:
        raise ValueError(f"{path}: no [[sticker]] entries")
    return Spec(data.get("name") or path.stem, items, data.get("notes", ""), data.get("slug", ""))


def spec_from_flags(name, images, style="plain", copies=1, notes="", **params):
    params = {k: v for k, v in params.items() if v is not None}
    items = [_item({"image": str(i), "style": style, "copies": copies, **params}, Path("."), f"{i}")
             for i in images]
    return Spec(name, items, notes)


def _load(path, style):
    im = Image.open(path)
    return ImageOps.exif_transpose(im) if style == "oval" else im


def build_stickers(spec):
    """One Sticker per copy; copies of an item share the same object."""
    out = []
    for it in spec.items:
        if not it.image.exists():
            raise FileNotFoundError(it.image)
        params = dict(it.params)
        label = params.pop("label", "") or it.image.stem
        st = STYLES[it.style](_load(it.image, it.style), label=label, **params)
        out.extend([st] * it.copies)
    return out


def make_jobs(spec, jobs_dir=None, date=None, overwrite=False, blank_preview=False, log=print):
    """Build, nest and write the job folder(s); returns their paths."""
    stickers = build_stickers(spec)
    for st in stickers:
        for w in st.warnings:
            log(f"WARNING {st.label}: {w}")
    pages = nest.pack(stickers)
    base = J.jobs_dir(jobs_dir)
    date = date or datetime.date.today().isoformat()
    slug = spec.slug or J.slugify(spec.name)
    folders = [base / (f"{date}-{slug}" + ("" if n == 0 else f"-{n + 1}")) for n in range(len(pages))]
    if not overwrite:
        clash = [f for f in folders if f.exists()]
        if clash:
            raise FileExistsError(f"{clash[0]} exists (use --overwrite, or --slug / --name for a new job)")
    created = datetime.datetime.now().replace(microsecond=0)
    for n, (placed, folder) in enumerate(zip(pages, folders)):
        name = spec.name if len(pages) == 1 else f"{spec.name} {n + 1}"
        J.write_job(folder, name, placed, notes=spec.notes, created=created, blank_preview=blank_preview)
        log(f"{folder}  ({len(placed)} stickers)")
    return folders
