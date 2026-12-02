"""Palette and text fitting shared by the PDF widgets and charts."""
from __future__ import annotations

from reportlab.lib import colors
from reportlab.pdfbase.pdfmetrics import stringWidth

H = colors.HexColor
NAVY, INK, INK2, MUTED = H("#13243C"), H("#1b2430"), H("#52514e"), H("#898781")
ACCENT, LINE, CARD = H("#1757ac"), H("#dfe3e8"), H("#f5f7fa")
AMB, AMB_T, AMB_BG = H("#f59e0b"), H("#b45309"), H("#fff6e3")
TEAL, VIOLET = H("#0f766e"), H("#6d28d9")
AXIS, GRID, SHADE = H("#c3c2b7"), H("#e6e5df"), H("#f2f2f0")
UP = (H("#15803d"), H("#16a34a"), H("#e9f7ee"))
DOWN = (H("#b91c1c"), H("#dc2626"), H("#fdeeee"))
FLAT = (H("#6b6a66"), H("#9b9a95"), H("#f2f2f0"))
TONES = {1: UP, -1: DOWN, 0: FLAT, None: (INK2, LINE, colors.white)}   # (texte, trait, fond)
CONFIDENCE = {"élevée": (TEAL, H("#e3f2ee")), "moyenne": (INK2, H("#eeede9")), "faible": (AMB_T, AMB_BG)}
# Fills that lie side by side (heat cells, rising / falling bar): this green and this red stay apart for a
# colour-blind reader (CVD distance 11 on white); the sign or the count is always written as well.
RISE, FALL = UP[1], DOWN[0]
HEAT_STEPS = (0.0, 0.10, 0.20, 0.32)
# Correlations: blue (together) and orange (opposite), CVD distance 25 on white.
TOGETHER, OPPOSITE = H("#2a78d6"), H("#eb6834")
ELLIPSIS = "…"


def mix(color, amount):
    """The colour laid on white at ``amount`` (0: white, 1: the colour)."""
    return colors.Color(*(1 - amount + amount * part for part in (color.red, color.green, color.blue)))


def heat_color(level):
    """Background of a heat cell for a signed step (-3 to 3); None at 0."""
    return None if not level else mix(RISE if level > 0 else FALL, HEAT_STEPS[min(abs(level), 3)])


def fit_text(text, font, size, max_width, min_ratio=0.82):
    """Shrink down to ``min_ratio × size``, then cut with « … » until the text fits."""
    width = stringWidth(text, font, size)
    if width <= max_width:
        return text, size
    smallest = size * min_ratio
    if width * smallest / size <= max_width:
        return text, max(smallest, size * max_width / width)
    for n in range(len(text) - 1, -1, -1):
        candidate = text[:n].rstrip() + ELLIPSIS
        if stringWidth(candidate, font, smallest) <= max_width:
            return candidate, smallest
    return "", smallest
