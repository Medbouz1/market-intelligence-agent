"""Vector charts of the report: lines on dates, columns, horizontal ranges, with the palette of the newsletter.

One axis per chart. Series colours follow the entity (company blue, then amber, teal); green and red are kept for a sign.
"""
from __future__ import annotations

from datetime import date

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable

from ..fmt import number
from ..pdf_base import ACCENT, AXIS, DOWN, GRID, H, INK, INK2, MUTED, NAVY, UP, mix
from ..pdf_charts import LINE_W, label, nice_ticks

SERIES = (ACCENT, H("#d97706"), H("#0f9b8e"))       # checked with a colour-vision validator on white
WASH = mix(ACCENT, 0.12)
_MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def _ticks(values):
    low, high = min(values), max(values)
    return nice_ticks(low, high if high > low else low + 1)


def _places(values):
    return next((n for n in (0, 1) if all(abs(v - round(v, n)) < 1e-9 for v in values)), 2)


class Chart(Flowable):
    """Title, unit, legend and horizontal grid shared by the charts; ``h`` includes them."""

    HEAD = 8.5 * mm

    def __init__(self, title, width, height, fonts, unit="", legend=()):
        super().__init__()
        self.title, self.w, self.h, self.f, self.unit, self.legend = title, width, height, fonts, unit, list(legend)

    def wrap(self, *_):
        return self.w, self.h

    def head(self):
        c, f, x = self.canv, self.f, 0
        label(c, f, 0, self.h - 3.2 * mm, self.title, f.semibold, 8.4, NAVY, self.w)
        if self.unit:
            x = label(c, f, 0, self.h - 6.8 * mm, self.unit, f.regular, 6.6, MUTED, self.w * 0.5) + 3 * mm
        for name, color in self.legend:
            c.setFillColor(color)
            c.rect(x, self.h - 6.9 * mm, 3 * mm, 1.8 * mm, stroke=0, fill=1)
            x += 4 * mm + label(c, f, x + 4 * mm, self.h - 6.8 * mm, name, f.regular, 6.6, INK2, self.w - x) + 3 * mm

    def grid(self, values, y_of, left, right):
        c, f = self.canv, self.f
        c.setLineWidth(0.4)
        for value in values:
            c.setStrokeColor(GRID)
            c.line(left, y_of(value), right, y_of(value))
            label(c, f, left - 1.4 * mm, y_of(value) - 2, number(value, _places(values)), f.regular, 6.2, MUTED,
                  left - 1.5 * mm, "right")


class LineChart(Chart):
    """``series`` = [(label, [(ISO date, value)], colour)], oldest first; ``band`` = (low, high) shaded; ``lines`` =
    [(value, label, colour)]; the last value of each series is written at the right edge."""

    RIGHT = 24 * mm

    def __init__(self, title, series, width, height, fonts, *, unit="", band=None, lines=(), area=False, decimals=None):
        series = [s for s in series if s[1]]
        super().__init__(title, width, height, fonts, unit, [(n, c) for n, _, c in series] if len(series) > 1 else [])
        self.series, self.band, self.lines, self.area, self.decimals = series, band, list(lines), area, decimals

    def draw(self):
        c = self.canv
        self.head()
        left, right, base, top = 10 * mm, self.w - self.RIGHT, 5 * mm, self.h - self.HEAD - 1 * mm
        values = [v for _, p, _ in self.series for _, v in p] + [v for v, _, _ in self.lines] + list(self.band or ())
        grid = _ticks(values)
        low, high = grid[0], grid[-1]
        days = [date.fromisoformat(d).toordinal() for _, p, _ in self.series for d, _ in (p[0], p[-1])]
        first, last = min(days), max(days)

        def x_of(day):
            return left + (date.fromisoformat(day).toordinal() - first) / max(1, last - first) * (right - left)

        def y_of(value):
            return base + (value - low) / (high - low) * (top - base)
        if self.band:
            c.setFillColor(WASH)
            c.rect(left, y_of(self.band[0]), right - left, y_of(self.band[1]) - y_of(self.band[0]), stroke=0, fill=1)
        self.grid(grid, y_of, left, right)
        self._dates(first, last, left, right, base)
        for value, _name, color in self.lines:
            c.setStrokeColor(color)
            c.setLineWidth(0.7)
            c.line(left, y_of(value), right, y_of(value))
        for _name, points, color in self.series:
            self._path([(x_of(d), y_of(v)) for d, v in points], color, y_of(min(high, max(low, 0))))
        self._labels(y_of, right, base)

    def _path(self, dots, color, zero):
        c, path = self.canv, self.canv.beginPath()
        path.moveTo(*dots[0])
        for dot in dots[1:]:
            path.lineTo(*dot)
        c.saveState()
        c.setStrokeColor(color)
        c.setLineWidth(LINE_W)
        c.setLineJoin(1)
        c.drawPath(path, stroke=1, fill=0)
        if self.area:
            path.lineTo(dots[-1][0], zero)
            path.lineTo(dots[0][0], zero)
            path.close()
            c.setFillColor(color)
            c.setFillAlpha(0.12)
            c.drawPath(path, stroke=0, fill=1)
        c.restoreState()

    def _dates(self, first, last, left, right, base):
        c, f, span = self.canv, self.f, last - first
        c.setStrokeColor(AXIS)
        c.line(left, base, right, base)
        months = (1,) if span > 1500 else (1, 7) if span > 500 else (1, 4, 7, 10)
        for year in range(date.fromordinal(first).year, date.fromordinal(last).year + 1):
            for month in months:
                day = date(year, month, 1).toordinal()
                if first <= day <= last:
                    text = str(year) if span > 1500 else _MONTHS[month - 1] + " " + str(year)[2:]
                    label(c, f, left + (day - first) / max(1, span) * (right - left), 1.2 * mm, text, f.regular, 6.2,
                          MUTED, 16 * mm, "centre")

    def _labels(self, y_of, right, base):
        """References and last values, moved apart when they would touch."""
        c, f = self.canv, self.f
        found = [(y_of(v), name, color) for v, name, color in self.lines]
        for _name, points, color in self.series:
            value = points[-1][1]
            places = self.decimals if self.decimals is not None else 0 if abs(value) >= 1000 else 1
            found.append((y_of(value), number(value, places), color))
        place = base - 8
        for y, text, color in sorted(found, key=lambda item: item[0]):
            place = max(place + 7.4, y - 2)
            c.setFillColor(color)
            c.rect(right + 1.2 * mm, place + 0.6, 1.4 * mm, 1.4 * mm, stroke=0, fill=1)
            label(c, f, right + 3.4 * mm, place, text, f.semibold, 6.4, INK, self.RIGHT - 3.6 * mm)


class ColumnChart(Chart):
    """``groups`` = [(label, [value or None per series])]; the last ``faded`` categories (estimates) are lighter; values
    on the caps when there is one series; ``signed``: green above zero, red below."""

    def __init__(self, title, groups, width, height, fonts, *, unit="", names=("",), faded=0, signed=False):
        super().__init__(title, width, height, fonts, unit,
                         [(name, SERIES[i]) for i, name in enumerate(names)] if len(names) > 1 else [])
        self.groups, self.faded, self.signed = groups, faded, signed

    def draw(self):
        c, f = self.canv, self.f
        self.head()
        values = [v for _, row in self.groups for v in row if v is not None] + [0.0]
        grid = _ticks(values)
        low, high = grid[0], grid[-1]
        left, right, base, top = 9 * mm, self.w, 5 * mm, self.h - self.HEAD - 3 * mm

        def y_of(value):
            return base + (value - low) / (high - low) * (top - base)
        self.grid(grid, y_of, left, right)
        slot = (right - left) / len(self.groups)
        for i, (name, row) in enumerate(self.groups):
            bar = min(8 * mm, slot * 0.64 / len(row))
            for k, value in enumerate(row):
                if value is None:
                    continue
                x, y, zero = left + (i + 0.5) * slot + (k - len(row) / 2) * bar, y_of(value), y_of(0)
                color = (UP[1] if value >= 0 else DOWN[1]) if self.signed else SERIES[k]
                c.setFillColor(mix(color, 0.45) if i >= len(self.groups) - self.faded else color)
                c.rect(x, min(y, zero), bar - 0.6 * mm, max(abs(y - zero), 0.5), stroke=0, fill=1)
                if len(row) == 1:
                    label(c, f, x + bar / 2, y + 1 * mm if value >= 0 else y - 2.8 * mm, number(value, 1, self.signed),
                          f.semibold, 6.2, INK, slot, "centre")
            label(c, f, left + (i + 0.5) * slot, 1.2 * mm, name, f.regular, 6.2, MUTED, slot - 1, "centre")
        c.setStrokeColor(AXIS)
        c.setLineWidth(0.6)
        c.line(left, y_of(0), right, y_of(0))


class RangeChart(Chart):
    """Horizontal ranges on one axis: ``rows`` = [(label, low, middle or None, high, colour)], the price as a line."""

    ROW, LABEL = 7 * mm, 56 * mm

    def __init__(self, title, rows, price, price_label, width, fonts, unit=""):
        super().__init__(title, width, self.HEAD + 10 * mm + len(rows) * self.ROW, fonts, unit)
        self.rows, self.price, self.price_label = rows, price, price_label

    def draw(self):
        c, f = self.canv, self.f
        self.head()
        left, right, base, top = self.LABEL, self.w - 10 * mm, 6 * mm, self.h - self.HEAD - 4 * mm
        grid = nice_ticks(max(0.0, 0.94 * min([self.price] + [r[1] for r in self.rows])),
                          1.02 * max([self.price] + [r[3] for r in self.rows]), 6)

        def x_of(value):
            return left + (value - grid[0]) / (grid[-1] - grid[0]) * (right - left)
        c.setLineWidth(0.4)
        for tick in grid:
            c.setStrokeColor(GRID)
            c.line(x_of(tick), base, x_of(tick), top)
            label(c, f, x_of(tick), 2 * mm, number(tick, _places(grid)), f.regular, 6.2, MUTED, align="centre")
        c.setStrokeColor(INK)
        c.setLineWidth(0.9)
        c.line(x_of(self.price), base, x_of(self.price), top + 1 * mm)
        label(c, f, x_of(self.price), top + 1.8 * mm, self.price_label, f.semibold, 6.8, INK, align="centre")
        for i, (name, low, middle, high, color) in enumerate(self.rows):
            y = top - (i + 0.5) * self.ROW
            label(c, f, 0, y - 2.2, name, f.regular, 7.2, INK, left - 12 * mm)
            c.setFillColor(color)
            c.rect(x_of(low), y - 1.6 * mm, max(x_of(high) - x_of(low), 0.8 * mm), 3.2 * mm, stroke=0, fill=1)
            if middle is not None:
                c.setFillColor(colors.white)
                c.rect(x_of(middle) - 0.5 * mm, y - 1.6 * mm, 1 * mm, 3.2 * mm, stroke=0, fill=1)
            for value, x, side in ((low, x_of(low) - 1 * mm, "right"), (high, x_of(high) + 1 * mm, "left")):
                text = number(value, 0 if high >= 50 else 1)
                width = stringWidth(text, f.regular, 6.4)
                c.setFillColor(colors.white)                           # the price line stays behind the figure
                c.rect(x - (width if side == "right" else 0) - 1, y - 3, width + 2, 7, stroke=0, fill=1)
                label(c, f, x, y - 2.1, text, f.regular, 6.4, INK2, align=side)


class FlowChart(Chart):
    """Sankey diagram: ``nodes`` in columns from left to right, ``links`` = [source, target, value]; widths are amounts.

    Names stand outside the first and the last column, and over the bands, on a white veil, in the others."""

    BAR, GAP, ROW, ROOM, SIZE = 1.8 * mm, 2 * mm, 8 * mm, 84 * mm, 6.8
    TONES = {"revenue": (MUTED, 0.30), "profit": (UP[1], 0.38), "cost": (DOWN[1], 0.38)}

    def __init__(self, title, nodes, links, width, fonts, unit=""):
        self.columns = {}
        for node in nodes:
            self.columns.setdefault(node["column"], []).append(node)
        self.nodes, self.links = {node["id"]: node for node in nodes}, links
        room = max(self.ROOM, max(len(rows) * (self.ROW + self.GAP) for rows in self.columns.values()))
        super().__init__(title, width, self.HEAD + room + 2 * mm, fonts, unit)
        self.first, self.last = min(self.columns), max(self.columns)
        self.left, right = (max(self._wide(node) for node in self.columns[k]) + 3 * mm for k in (self.first, self.last))
        self.step = (width - self.left - right - self.BAR) / (self.last - self.first)

    def _wide(self, node):
        return max(stringWidth(text, self.f.semibold, self.SIZE) for text in (node["label"], node["amount"] + "   " + node["change"]))

    def _need(self, rows, scale):
        return sum(max(node["value"] * scale, self.ROW) for node in rows) + self.GAP * (len(rows) - 1)

    def _place(self):
        """{id: (left, top, height)} of the bars, and the scale: costs are spread under the results."""
        room = self.h - self.HEAD - 2 * mm
        scale = 0.64 * room / max(node["value"] for node in self.nodes.values())
        while any(self._need(rows, scale) > room for rows in self.columns.values()):
            scale *= 0.98
        place = {}
        for column, rows in self.columns.items():
            spare = room - self._need(rows, scale)
            apart = [column < 0 or node["tone"] == "cost" for node in rows[1:]]
            more = min(spare / sum(apart), 9 * mm) if any(apart) else 0
            top = room - (spare - more * sum(apart)) / (2 if column <= 0 else 4)
            for node, wide in zip(rows, apart + [False]):
                slot, height = max(node["value"] * scale, self.ROW), max(node["value"] * scale, 0.6)
                place[node["id"]] = (self.left + (column - self.first) * self.step, top - (slot - height) / 2, height)
                top -= slot + self.GAP + (more if wide else 0)
        return place, scale

    def draw(self):
        c = self.canv
        self.head()
        place, scale = self._place()
        out, into = {i: p[1] for i, p in place.items()}, {i: p[1] for i, p in place.items()}
        starts = {}
        for n, (source, target, value) in sorted(enumerate(self.links), key=lambda x: -place[x[1][1]][1]):
            starts[n] = out[source]
            out[source] -= value * scale
        for n, (source, target, value) in sorted(enumerate(self.links), key=lambda x: -place[x[1][0]][1]):
            self._band(place[source][0] + self.BAR, starts[n], place[target][0], into[target], max(value * scale, 0.5),
                       self.nodes[source if self.nodes[target]["tone"] == "revenue" else target]["tone"])
            into[target] -= value * scale
        for ident, (x, top, height) in place.items():
            c.setFillColor(self.TONES[self.nodes[ident]["tone"]][0])
            c.rect(x, top - height, self.BAR, height, stroke=0, fill=1)
        for ident, (x, top, height) in place.items():
            self._name(self.nodes[ident], x, top - height / 2)

    def _band(self, x1, y1, x2, y2, thick, tone):
        color, amount = self.TONES[tone]
        path, middle = self.canv.beginPath(), (x1 + x2) / 2
        path.moveTo(x1, y1)
        path.curveTo(middle, y1, middle, y2, x2, y2)
        path.lineTo(x2, y2 - thick)
        path.curveTo(middle, y2 - thick, middle, y1 - thick, x1, y1 - thick)
        path.close()
        self.canv.setFillColor(mix(color, amount))
        self.canv.drawPath(path, stroke=0, fill=1)

    def _name(self, node, x, y):
        c, f, last = self.canv, self.f, node["column"] == self.last
        outside, amount, growth = last or node["column"] == self.first, node["amount"], node["change"]
        width = self._wide(node) if outside else min(self._wide(node), self.step - self.BAR - 2.4 * mm)
        edge = x + self.BAR + 1.4 * mm if last else x - 1.2 * mm - width
        if not outside:
            c.saveState()
            c.setFillColor(colors.white)
            c.setFillAlpha(0.72)
            c.roundRect(edge - 0.8 * mm, y - 3.3 * mm, width + 1.4 * mm, 6.8 * mm, 1 * mm, stroke=0, fill=1)
            c.restoreState()
        label(c, f, edge, y + 0.5 * mm, node["label"], f.semibold, self.SIZE, INK, width)
        end = label(c, f, edge, y - 2.4 * mm, amount, f.regular, self.SIZE, INK, width)
        tone = UP[0] if growth.startswith("▲") else DOWN[0] if growth.startswith("▼") else MUTED
        label(c, f, edge + end + 1.2 * mm, y - 2.4 * mm, growth, f.semibold, 6.4, tone, max(width - end - 1.2 * mm, 8 * mm))
