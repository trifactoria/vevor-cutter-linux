"""Paper types: what a job says to load and how deep to cut.

job.json "paper" is one of PAPERS.  Older jobs have only "labels":
"2x-half-letter" maps to the label sheet, "none" to plain paper.  The label
seam check applies to label sheets only.

"backed": the material has an adhesive backing sheet (vinyl, sticker/label stock) that holds the cut pieces, so
its cuts stay closed.  Everything else (plain paper, cardstock, photo paper, a carrier) is NOT backed: job makers
cut it as a perforation (tiny uncut bridges) by default, see stickers/perforate.py `wants_perforation`.  A new
paper type must say which it is; `is_backed` treats an unknown key as not backed.  The cutter has no force or depth
command (they are set on the panel), so the depth is an instruction.

"perforate": optional.  False = never perforate by default even though the material is not backed (a stencil is
cut out whole and held by its ties; bridges in its outline would be wrong).  Absent = perforate when not backed.
An explicit --tabs / --perforate still wins (stickers.perforate.wants_perforation).
"""

KISS = ("Kiss cut: through the top layer only, not the backing. Blade barely out "
        "(about the thickness of the label or vinyl), low panel force. Test on a corner first.")
THROUGH = ("Through-cut: all the way through. Blade out a little more than the paper's "
           "thickness, higher panel force; a backing sheet under it keeps the mat clean.")

PAPERS = {
    "labels-2x-half-letter": {
        "label": "Label sheet",
        "detail": "Letter sheet with 2 half-letter labels (seam at 5.5 in)",
        "load": "Print first, then load the printed label sheet face up, top edge first.",
        "cut": "kiss", "depth": KISS, "seam": True, "print": True,
        "backed": True,
    },
    "cardstock-65lb": {
        "label": "Cardstock 65 lb",
        "detail": "Letter cardstock, 65 lb (176 g/m²)",
        "load": "Print first, then load the printed cardstock face up, top edge first.",
        "cut": "through", "depth": THROUGH, "seam": False, "print": True,
        "backed": False,
    },
    "cardstock-80lb": {
        "label": "Cardstock 80 lb",
        "detail": "Letter cardstock, 80 lb (216 g/m²)",
        "load": "Print first, then load the printed cardstock face up, top edge first.",
        "cut": "through", "depth": THROUGH, "seam": False, "print": True,
        "backed": False,
    },
    "cardstock-100lb": {
        "label": "Cover stock 100 lb",
        "detail": "Letter cover stock, 100 lb (270 g/m²)",
        "load": "Print first, then load the printed cover stock face up, top edge first.",
        "cut": "through", "depth": THROUGH, "seam": False, "print": True,
        "backed": False,
    },
    "plain": {
        "label": "Plain paper",
        "detail": "Letter copy paper",
        "load": "Print first, then load the printed sheet face up, top edge first.",
        "cut": "through", "depth": THROUGH, "seam": False, "print": True,
        "backed": False,
    },
    "photo-glossy": {
        "label": "Glossy photo paper",
        "detail": "Letter glossy photo paper (thicker and heavier than sticker stock; cut-test first)",
        "load": "Print first (photo quality, actual size), let the ink dry, then load the printed sheet "
                "face up, top edge first. Cut the 1 in test square first and check it before the photos.",
        "cut": "through", "depth": THROUGH, "seam": False, "print": True,
        "backed": False,
    },
    "photo-glossy-carrier": {
        "label": "Glossy photo paper on a carrier",
        "detail": "Letter glossy photo paper taped flat on a larger poster board / cardstock carrier "
                  "(the job's material is the carrier)",
        "load": "Print first (photo quality, actual size), let the ink dry, tape the printed sheet face up "
                "on the carrier on all four edges, then load the CARRIER face up, top edge first, so the "
                "rollers grip the carrier. The panel origin is the carrier's top-left corner.",
        "cut": "through", "depth": THROUGH, "seam": False, "print": True,
        "backed": False,
    },
    "stencil-film": {
        "label": "Stencil film",
        "detail": "Clear polypropylene or PET stencil film, about 0.15 to 0.25 mm (cut-out shapes held by ties, "
                  "no printing, no perforation)",
        "load": "Nothing is printed. Load the sheet of film flat and square, top edge first, the pinch rollers on its "
                "edges; the sheet's four corners are the registration points.",
        "cut": "through", "depth": ("Through-cut: the blade just through the film (0.15 to 0.25 mm), force high enough to cut "
                                    "it clean without tearing at the ties. Cut a small design or the tie test first."),
        "seam": False, "print": False,
        "backed": False, "perforate": False,
    },
    "vinyl": {
        "label": "Vinyl",
        "detail": "Adhesive or heat-transfer vinyl (no printing, no marks)",
        "load": "Load the vinyl shiny backing down (heat-transfer vinyl: shiny side down, so "
                "the design must be mirrored), with the rollers on the grit.",
        "cut": "kiss", "depth": KISS, "seam": False, "print": False,
        "backed": True,
    },
}

LEGACY_LABELS = {"2x-half-letter": "labels-2x-half-letter", "none": "plain"}


def paper_of(meta):
    """job.json -> paper key, or None when the job doesn't say."""
    meta = meta or {}
    p = meta.get("paper")
    if p in PAPERS:
        return p
    return LEGACY_LABELS.get(meta.get("labels"))


def labels_arg(paper):
    """The svgjob `labels` argument: the seam check runs on label sheets only.
    None (unknown paper) keeps the old rule: any letter page is checked."""
    if paper is None:
        return None
    return "2x-half-letter" if PAPERS[paper]["seam"] else "none"


def info(paper):
    if paper not in PAPERS:
        return None
    return dict(PAPERS[paper], key=paper)


def perforates_by_default(paper):
    """True when job makers cut this material as a perforation unless told otherwise: not backed, and the paper
    does not opt out with "perforate": False.  Unknown keys and None count as not backed (True)."""
    p = PAPERS.get(paper)
    if p is None:
        return True
    return bool(p.get("perforate", not p.get("backed", False)))


def is_backed(paper):
    """True for material with an adhesive backing sheet (closed cuts); unknown keys and None: False."""
    return bool(PAPERS.get(paper, {}).get("backed", False))
