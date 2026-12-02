"""Vector elements of the PDF: tiles with their confidence badge, chips, diverging bars and the agenda timeline.

Arrows are always drawn as triangles (``draw_arrow``), whatever the font, and every
drawn string goes through ``safe_text`` then ``fit_text`` for its box width: text
that does not fit is shrunk, then cut with « … », never overlapping.
"""
from __future__ import annotations

import re

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable

from .fonts import safe_text
from .view import CALCULATED
from .view_production import NOT_COLLECTED

H = colors.HexColor
NAVY, INK, INK2, MUTED = H("#13243C"), H("#1b2430"), H("#52514e"), H("#898781")
ACCENT, LINE, CARD = H("#1757ac"), H("#dfe3e8"), H("#f5f7fa")
AMB, AMB_T, AMB_BG = H("#f59e0b"), H("#b45309"), H("#fff6e3")
TEAL, VIOLET = H("#0f766e"), H("#6d28d9")
AXIS, SHADE = H("#c3c2b7"), H("#f2f2f0")
UP = (H("#15803d"), H("#16a34a"), H("#e9f7ee"))
DOWN = (H("#b91c1c"), H("#dc2626"), H("#fdeeee"))
FLAT = (H("#6b6a66"), H("#9b9a95"), H("#f2f2f0"))
TONES = {1: UP, -1: DOWN, 0: FLAT, None: (INK2, LINE, colors.white)}   # (texte, trait, fond)
CONFIDENCE = {"élevée": (TEAL, H("#e3f2ee")), "moyenne": (INK2, H("#eeede9")), "faible": (AMB_T, AMB_BG)}
ELLIPSIS = "…"
LANE_ORDER = (0, 2, 1, 3)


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


def draw_arrow(canv, x, y, size, direction):
    """Vector ▲ / ▼ / ► with its base on ``y``, in the current fill colour; returns the width used."""
    if direction is None:
        return 0
    h = size * 0.9
    p = canv.beginPath()
    if direction > 0:
        p.moveTo(x, y)
        p.lineTo(x + size, y)
        p.lineTo(x + size / 2, y + h)
    elif direction < 0:
        p.moveTo(x, y + h)
        p.lineTo(x + size, y + h)
        p.lineTo(x + size / 2, y)
    else:
        p.moveTo(x + size * 0.1, y)
        p.lineTo(x + size * 0.1, y + h)
        p.lineTo(x + size * 0.95, y + h / 2)
    p.close()
    canv.drawPath(p, stroke=0, fill=1)
    return size * 1.4


def _text(canv, fonts, x, y, text, font, size, max_width, color, align="left", min_ratio=0.82):
    """Draw one safe, fitted string; returns its drawn width."""
    shown, used = fit_text(safe_text(text, fonts), font, size, max_width, min_ratio)
    if not shown:
        return 0
    canv.setFillColor(color)
    canv.setFont(font, used)
    if align == "right":
        canv.drawRightString(x, y, shown)
    elif align == "centre":
        canv.drawCentredString(x, y, shown)
    else:
        canv.drawString(x, y, shown)
    return stringWidth(shown, font, used)


class Chips(Flowable):
    """Row of rounded chips ``{name, direction, main, detail}`` (weather, morning band)."""

    def __init__(self, items, width, fonts, height=15.5 * mm, gap=2.4 * mm):
        super().__init__()
        self.items, self.w, self.fonts, self.h, self.gap = list(items), width, fonts, height, gap
        if not any(item.get("detail") for item in self.items):
            self.h = 12 * mm          # name and word only (weather): no empty bottom line

    def wrap(self, *_):
        return self.w, (self.h if self.items else 0)

    def draw(self):
        if not self.items:
            return
        c, f, n = self.canv, self.fonts, len(self.items)
        cw = (self.w - (n - 1) * self.gap) / n
        inner = cw - 4.8 * mm
        for i, item in enumerate(self.items):
            d = item.get("direction")
            text_c, _, bg = TONES[d]
            x = i * (cw + self.gap)
            c.setFillColor(bg)
            c.setStrokeColor(LINE)
            c.setLineWidth(0.6)
            c.roundRect(x, 0, cw, self.h, 2 * mm, stroke=1 if d is None else 0, fill=1)
            px = x + 2.4 * mm
            _text(c, f, px, self.h - 4.6 * mm, item["name"], f.regular, 7, inner, INK2)
            c.setFillColor(text_c)
            aw = draw_arrow(c, px, self.h - 9.6 * mm, 6.2, d)
            # the main word (« Indisponible ») may shrink further so wide fonts (DejaVu) keep it whole
            _text(c, f, px + aw, self.h - 9.6 * mm, item["main"], f.bold, 10, inner - aw, text_c, min_ratio=0.75)
            if item.get("detail"):
                _text(c, f, px, 2.4 * mm, item["detail"], f.regular, 6.6, inner, INK2)


TIME_IN_TEXT = re.compile(r"\d{1,2}[h:]\d{2}")


def tile_when(tile):
    """« Clôture 30/11 22h00 »: the status, completed by the Paris observation time it lacks."""
    status, observed = tile.get("status_text") or "", tile.get("observed_text")
    if not observed or TIME_IN_TEXT.search(status):
        return status
    day, _, hour = observed.partition(" ")
    if day in status:
        return status + (" " + hour if hour else "")
    return status + " · " + observed


def draw_badge(canv, fonts, right, base, level, size=5.6):
    """Discreet confidence pill ending at ``right``, text on ``base``; returns its width (0 without level)."""
    if level not in CONFIDENCE:
        return 0
    text_c, bg = CONFIDENCE[level]
    shown = safe_text(level, fonts)
    width = stringWidth(shown, fonts.semibold, size) + 2.4 * mm
    canv.setFillColor(bg)
    canv.roundRect(right - width, base - 1.1 * mm, width, 3.3 * mm, 1.2 * mm, stroke=0, fill=1)
    canv.setFillColor(text_c)
    canv.setFont(fonts.semibold, size)
    canv.drawString(right - width + 1.2 * mm, base, shown)
    return width


class Tiles(Flowable):
    """Market tiles in ``cols`` columns, optionally under a row title (« ACTIONS »).

    Each tile: label and confidence badge; level and unit; arrow, signed change, « (calculé) » and
    absolute change when room allows; 1-week / 1-month changes; status with the Paris observation
    time and the data class. The extra line exists only when a tile of the row has such changes.
    """

    HEIGHT, DENSE, EXTRA, TITLE, GAP = 19 * mm, 17.8 * mm, 3 * mm, 3.9 * mm, 2.4 * mm
    PAD_L, PAD_R = 3.4 * mm, 1.6 * mm

    def __init__(self, tiles, width, fonts, cols=4, title=None, dense=False):
        super().__init__()
        self.tiles, self.w, self.fonts, self.cols, self.title = list(tiles), width, fonts, cols, title
        self.rows = (len(self.tiles) + cols - 1) // cols
        self.extra = any(t.get("changes_text") for t in self.tiles)
        self.th = (self.DENSE if dense else self.HEIGHT) + (self.EXTRA if self.extra else 0)
        self.drop = (10 if dense else 10.4) * mm          # from the top of a tile to the baseline of its level

    def wrap(self, *_):
        grid = self.rows * self.th + (self.rows - 1) * self.GAP if self.rows else 0
        return self.w, grid + (self.TITLE if self.title else 0)

    def draw(self):
        c, f = self.canv, self.fonts
        _, height = self.wrap()
        if self.title:
            _text(c, f, 0, height - 2.6 * mm, self.title.upper(), f.semibold, 6.6, self.w, MUTED)
        tw = (self.w - (self.cols - 1) * self.GAP) / self.cols
        top = self.rows * self.th + (self.rows - 1) * self.GAP
        for i, t in enumerate(self.tiles):
            r, k = divmod(i, self.cols)
            self._tile(t, k * (tw + self.GAP), top - (r + 1) * self.th - r * self.GAP, tw)

    def _tile(self, t, x, y, tw):
        c, f = self.canv, self.fonts
        d = t.get("direction")
        text_c, trait_c, _ = TONES[d]
        c.setFillColor(colors.white)
        c.setStrokeColor(LINE)
        c.setLineWidth(0.6)
        c.roundRect(x, y, tw, self.th, 1.8 * mm, stroke=1, fill=1)
        c.setFillColor(trait_c)
        c.roundRect(x, y, 1.3 * mm, self.th, 0.6 * mm, stroke=0, fill=1)
        px, inner, head = x + self.PAD_L, tw - self.PAD_L - self.PAD_R, y + self.th - 4.4 * mm
        badge = draw_badge(c, f, x + tw - self.PAD_R, head, t.get("confidence"))
        _text(c, f, px, head, t["label"], f.semibold, 7.4, inner - (badge + 1.2 * mm if badge else 0), INK2)
        self._level(t, px, y + self.th - self.drop, inner)
        changes = y + 4.5 * mm
        self._change(t, px, changes + (self.EXTRA if self.extra else 0), inner, text_c)
        if t.get("changes_text"):
            _text(c, f, px, changes, t["changes_text"], f.regular, 6.2, inner, INK2, min_ratio=0.8)
        status = " · ".join(x for x in (tile_when(t), t.get("data_class")) if x)
        _text(c, f, px, y + 1.5 * mm, status, f.regular, 6.2, inner, MUTED, min_ratio=0.8)

    def _level(self, t, px, base, inner):
        c, f = self.canv, self.fonts
        if t["value_text"] == NOT_COLLECTED:             # a lighter tile: nothing to read, the cause is below
            _text(c, f, px, base, t["value_text"], f.semibold, 10, inner, MUTED)
            return
        unit = t.get("unit") or ""
        unit_w = stringWidth(safe_text(unit, f), f.regular, 7.5) + 1.2 * mm if unit else 0
        vw = _text(c, f, px, base, t["value_text"], f.bold, 14.5, inner - unit_w, INK)
        if unit:
            _text(c, f, px + vw + 1.2 * mm, base, unit, f.regular, 7.5, unit_w, INK2)

    def _change(self, t, px, base, inner, text_c):
        """Arrow and signed change, then « (calculé) », then the absolute change if it still fits."""
        c, f = self.canv, self.fonts
        if not t.get("change_text"):
            if t["value_text"] not in ("Indisponible", NOT_COLLECTED):
                _text(c, f, px, base, "–", f.regular, 8.6, inner, MUTED)
            return
        c.setFillColor(text_c)
        used = draw_arrow(c, px, base + 0.3, 5.2, t.get("direction"))
        used += _text(c, f, px + used, base, t["change_text"], f.semibold, 8.6, inner - used, text_c)
        if t.get("computed"):
            used += 1.2 * mm + _text(c, f, px + used + 1.2 * mm, base, CALCULATED, f.regular, 6,
                                     inner - used - 1.2 * mm, MUTED)
        room = inner - used - 1.4 * mm
        if t.get("abs_text") and room > 8 * mm:
            _text(c, f, px + used + 1.4 * mm, base, "(" + t["abs_text"] + ")", f.regular, 7, room, text_c)


class Bars(Flowable):
    """Diverging horizontal bars on one shared axis, zero in the middle.

    No figures on the bars: the market table right below shows each change (one figure, one place).
    """

    def __init__(self, title, items, width, fonts, label_w=26 * mm, row=5.6 * mm):
        super().__init__()
        self.title, self.items, self.w = title, list(items), width
        self.fonts, self.lw, self.row = fonts, label_w, row

    def _height(self):
        return 7 * mm + len(self.items) * self.row + 2 * mm if self.items else 0

    def wrap(self, *_):
        return self.w, self._height()

    def draw(self):
        if not self.items:
            return
        c, f, hgt = self.canv, self.fonts, self._height()
        _text(c, f, 0, hgt - 4 * mm, self.title, f.semibold, 8.6, self.w, NAVY)
        plot_x, plot_w = self.lw, self.w - self.lw - 2 * mm
        zero = plot_x + plot_w / 2
        half = plot_w / 2 - 3 * mm
        biggest = max(abs(v) for _, v, _ in self.items) or 1
        y0 = hgt - 7 * mm
        c.setStrokeColor(AXIS)
        c.setLineWidth(0.7)
        c.line(zero, 1.5 * mm, zero, y0 + 0.5 * mm)
        bh = 3.2 * mm
        for i, (label, value, d) in enumerate(self.items):
            yc = y0 - (i + 0.5) * self.row
            trait_c = TONES[d][1]
            _text(c, f, plot_x - 2 * mm, yc - 2.6, label, f.regular, 7.6, plot_x - 3 * mm, INK2, align="right")
            length = max(abs(value) / biggest * half, 0.7 * mm)
            c.setFillColor(trait_c)
            if value >= 0:
                c.roundRect(zero, yc - bh / 2, length, bh, 0.8 * mm, stroke=0, fill=1)
                c.rect(zero, yc - bh / 2, min(length, 1 * mm), bh, stroke=0, fill=1)
            else:
                c.roundRect(zero - length, yc - bh / 2, length, bh, 0.8 * mm, stroke=0, fill=1)
                c.rect(zero - min(length, 1 * mm), yc - bh / 2, min(length, 1 * mm), bh, stroke=0, fill=1)


def assign_lanes(centers, widths, lanes=4, gap=1 * mm):
    """First lane (order 0, 2, 1, 3) where the label clears the others of that lane by ``gap``."""
    order = [lane for lane in LANE_ORDER if lane < lanes] + list(range(len(LANE_ORDER), lanes))
    placed = {lane: [] for lane in order}
    out = []
    for centre, width in zip(centers, widths):
        left, right = centre - width / 2, centre + width / 2
        chosen = None
        for lane in order:
            if all(left >= r + gap - 1e-9 or right <= l - gap + 1e-9 for l, r in placed[lane]):
                chosen = lane
                placed[lane].append((left, right))
                break
        out.append(chosen)
    return out


class Timeline(Flowable):
    """Nine-day agenda strip: weekends shaded, key event in amber, overflow summarised."""

    HEIGHT = 42 * mm
    STRIP = (19 * mm, 27 * mm)                     # bas et haut de la bande des jours ; l'axe est en haut
    LANES = {0: 32.5 * mm, 1: 39.5 * mm, 2: 15 * mm, 3: 8 * mm}   # ligne de base du titre

    def __init__(self, days, items, width, fonts, outside=()):
        super().__init__()
        self.days, self.items, self.w, self.fonts, self.outside = list(days), list(items), width, fonts, list(outside)

    def wrap(self, *_):
        return self.w, self.HEIGHT

    def _label(self, item, max_w):
        f = self.fonts
        title = fit_text(safe_text(item["title"], f), f.semibold, 7.2, max_w)
        sub = fit_text(safe_text(item.get("sub") or "", f), f.regular, 6.6, max_w)
        width = max(stringWidth(title[0], f.semibold, title[1]), stringWidth(sub[0], f.regular, sub[1]))
        return title, sub, width

    def _layout(self):
        """Labels in placement order (key event first, then by day) with their centre and lane."""
        step = self.w / len(self.days)
        ordered = sorted(self.items, key=lambda it: (not it.get("key"), it["day"]))
        labels = [self._label(it, 2 * step - 2 * mm) for it in ordered]
        centres = [min(max((it["day"] + 0.5) * step, lab[2] / 2), self.w - lab[2] / 2)
                   for it, lab in zip(ordered, labels)]
        lanes = assign_lanes(centres, [lab[2] for lab in labels])
        return list(zip(ordered, labels, centres, lanes))

    def overflow(self):
        """Entries not drawn on the strip (no free lane, or outside the nine days), as « titre (jj/mm) »."""
        rest = []
        for it, _, _, lane in self._layout():
            if lane is None:
                iso = self.days[it["day"]]["date"]
                rest.append(it["title"] + " (" + iso[8:10] + "/" + iso[5:7] + ")")
        return rest + self.outside

    def draw(self):
        c, f = self.canv, self.fonts
        n = len(self.days)
        step = self.w / n
        low, axis = self.STRIP
        for i, day in enumerate(self.days):
            x = i * step
            if day.get("weekend"):
                c.setFillColor(SHADE)
                c.rect(x, low, step, axis - low, stroke=0, fill=1)
            today = i == 0
            _text(c, f, x + step / 2, (low + axis) / 2 - 2.4, "Aujourd'hui" if today else day["label"],
                  f.semibold if today else f.regular, 7, step - 1 * mm, NAVY if today else INK2, align="centre")
        c.setStrokeColor(AXIS)
        c.setLineWidth(0.8)
        c.line(0, axis, self.w, axis)

        placed = [entry for entry in self._layout() if entry[3] is not None]
        for it, _, _, lane in sorted(placed, key=lambda p: bool(p[0].get("key"))):   # points ; clé en dernier
            x = (it["day"] + 0.5) * step
            col = AMB if it.get("key") else NAVY
            c.setStrokeColor(col)
            c.setLineWidth(0.6)
            title_y = self.LANES[lane]
            if lane in (0, 1):
                c.line(x, axis, x, title_y - 3 * mm - 1.2 * mm)
            else:
                c.line(x, low, x, title_y + 2.8 * mm)
            c.setFillColor(col)
            c.circle(x, axis, 1.6 * mm, stroke=0, fill=1)
        for it, (title, sub, width), centre, lane in placed:   # libellés ensuite, sur fond blanc
            title_y = self.LANES[lane]
            c.setFillColor(colors.white)
            c.rect(centre - width / 2 - 0.5 * mm, title_y - 3 * mm - 1.4 * mm, width + 1 * mm, 7 * mm,
                   stroke=0, fill=1)
            c.setFillColor(INK)
            c.setFont(f.semibold, title[1])
            c.drawCentredString(centre, title_y, title[0])
            if sub[0]:
                c.setFillColor(INK2)
                c.setFont(f.regular, sub[1])
                c.drawCentredString(centre, title_y - 3 * mm, sub[0])

