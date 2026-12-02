"""Font discovery: Segoe UI (Windows), then DejaVu Sans (Linux/CI), then Helvetica.

Helvetica uses WinAnsi encoding, so ``safe_text`` replaces the glyphs it lacks.
Drawn elements never rely on glyph arrows: they draw vector triangles.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

STYLES = ("regular", "bold", "semibold", "italic")
_SUFFIX = {"regular": "R", "bold": "B", "semibold": "SB", "italic": "I"}
_HELVETICA_SAFE = str.maketrans({
    "\u25b2": "+", "\u25bc": "-", "\u2212": "-", "\u25ba": "=",
    "\u25cf": "\u2022", "\u2248": "~",
    "\u2002": " ", "\u2003": " ", "\u2009": " ",
})


@dataclass(frozen=True)
class FontSet:
    family: str
    regular: str
    bold: str
    semibold: str
    italic: str
    unicode: bool


HELVETICA = FontSet("Helvetica", "Helvetica", "Helvetica-Bold", "Helvetica-Bold",
                    "Helvetica-Oblique", False)


def default_candidates():
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [("Segoe UI", {
        "regular": windows / "segoeui.ttf", "bold": windows / "segoeuib.ttf",
        "semibold": windows / "seguisb.ttf", "italic": windows / "segoeuii.ttf",
    })]
    for folder in (Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu")):
        candidates.append(("DejaVu Sans", {
            "regular": folder / "DejaVuSans.ttf", "bold": folder / "DejaVuSans-Bold.ttf",
            "semibold": folder / "DejaVuSans-Bold.ttf", "italic": folder / "DejaVuSans-Oblique.ttf",
        }))
    return candidates


def _register(family, files):
    base = "MI-" + family.replace(" ", "")
    names = {style: base + "-" + _SUFFIX[style] for style in STYLES}
    registered = set(pdfmetrics.getRegisteredFontNames())
    for style in STYLES:
        if names[style] not in registered:
            pdfmetrics.registerFont(TTFont(names[style], str(files[style])))
    pdfmetrics.registerFontFamily(base, normal=names["regular"], bold=names["bold"],
                                  italic=names["italic"], boldItalic=names["bold"])
    return FontSet(family, names["regular"], names["bold"], names["semibold"], names["italic"], True)


def register_fonts(candidates=None):
    """Register the first usable candidate family; fall back to Helvetica."""
    for family, files in (default_candidates() if candidates is None else candidates):
        if not all(Path(files[style]).is_file() for style in STYLES):
            continue
        try:
            return _register(family, files)
        except Exception:   # unreadable or corrupt font file: try the next candidate
            continue
    return HELVETICA


# Scripts no registered font can draw (CJK, Hangul, fullwidth forms): a run becomes « […] »
# instead of empty boxes. The original text stays in the JSON (verbatim extracts).
_NON_LATIN = re.compile("[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]+")


def safe_text(text, fonts):
    text = _NON_LATIN.sub("[…]", text)
    return text if fonts.unicode else text.translate(_HELVETICA_SAFE)
