"""Charts of the final edition: sparklines, yield curves, correlation heatmap, rising / falling bar.

Thin marks, hairline grids, direct labels; a text always wears an ink, never the colour of a series. The
sparkline and the bar carry no figure. Every drawn string goes through ``safe_text`` then ``fit_text``.
"""
from __future__ import annotations

import math

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable

from .fmt import number
from .fonts import safe_text
from .pdf_base import ACCENT, AXIS, FALL, FLAT, GRID, INK, INK2, MUTED, OPPOSITE, RISE, TOGETHER, fit_text, mix

LINE_W, SPARK_W = 1.3, 0.85


def label(c, fonts, x, y, text, font, size, color, width=None, align="left"):
    """Draw one safe text, shrunk then cut to ``width`` when given; returns its drawn width."""
    shown = safe_text(text, fonts)
    if width is not None:
        shown, size = fit_text(shown, font, size, width, 0.75)
    c.setFillColor(color)
    c.setFont(font, size)
    {"left": c.drawString, "right": c.drawRightString, "centre": c.drawCentredString}[align](x, y, shown)
    return stringWidth(shown, font, size)


def balanced(text):
    """The text cut in two lines of similar lengths, at a space."""
    words = text.split(" ")
    cuts = [(" ".join(words[:k]), " ".join(words[k:])) for k in range(1, len(words))]
    return list(min(cuts, key=lambda pair: max(len(pair[0]), len(pair[1]))))


def _scaled(values, low, high, base, height):
    span = high - low
    return [base + height / 2 if span <= 0 else base + (v - low) / span * height for v in values]


def draw_sparkline(c, values, x, y, width, height, tone=INK2):
    """Last closes as a thin grey line, its last point marked; no axis, no figure."""
    if len(values) < 2:
        return
    ys = _scaled(values, min(values), max(values), y, height)
    step = width / (len(values) - 1)
    path = c.beginPath()
    path.moveTo(x, ys[0])
    for n, value in enumerate(ys[1:], 1):
        path.lineTo(x + n * step, value)
    c.saveState()
    c.setLineWidth(SPARK_W)
    c.setLineJoin(1)
    c.setLineCap(1)
    c.setStrokeColor(MUTED)
    c.drawPath(path, stroke=1, fill=0)
    c.setFillColor(tone)
    c.circle(x + width, ys[-1], 1.3, stroke=0, fill=1)
    c.restoreState()


class Sparkline(Flowable):
    """Sparkline of a table cell."""

    def __init__(self, values, width, height=3.2 * mm):
        super().__init__()
        self.values, self.w, self.h = list(values), width, height

    def wrap(self, *_):
        return self.w, self.h

    def draw(self):
        draw_sparkline(self.canv, self.values, 1, 1, self.w - 4, self.h - 2)


class SplitBar(Flowable):
    """Thin bar of the rising, unchanged and falling shares of an index (the counts are written beside it)."""

    GAP = 1.2

    def __init__(self, shares, width, height=1.6 * mm):
        super().__init__()
        self.shares, self.w, self.h = shares, width, height

    def wrap(self, *_):
        return self.w, self.h

    def draw(self):
        c, x = self.canv, 0.0
        parts = [(share, tone) for share, tone in zip(self.shares, (RISE, FLAT[1], FALL)) if share > 0]
        room = self.w - self.GAP * (len(parts) - 1)
        for share, tone in parts:
            c.setFillColor(tone)
            c.roundRect(x, 0, max(share * room, 0.6), self.h, 1, stroke=0, fill=1)
            x += share * room + self.GAP


def nice_ticks(low, high, count=4):
    """Round axis values covering [low, high] (at most ``count`` + 1 of them)."""
    span = max(high - low, 1e-6)
    raw = span / count
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw - 1e-12)
    first = math.floor(low / step + 1e-9) * step
    ticks = []
    while not ticks or ticks[-1] < high - 1e-9:
        ticks.append(round(first + len(ticks) * step, 6))
    return ticks


class CurvePanel(Flowable):
    """Yield curve of one country: latest in the accent hue, one month before in grey, each labelled at its end.

    No figure on the points: the levels of the 12 markets are in the tiles, the axis gives the scale.
    """

    LEFT, RIGHT, TOP, BOTTOM = 9 * mm, 23 * mm, 8 * mm, 6 * mm

    def __init__(self, panel, width, fonts, height=46 * mm):
        super().__init__()
        self.panel, self.w, self.fonts, self.h = panel, width, fonts, height

    def wrap(self, *_):
        return self.w, self.h

    def _positions(self):
        """x of each maturity: logarithmic scale, so that short maturities stay readable."""
        years = sorted({p[0] for p in self.panel["latest"] + self.panel["before"]})
        logs = [math.log(y) for y in years]
        plot = self.w - self.LEFT - self.RIGHT
        span = (logs[-1] - logs[0]) or 1
        return {y: self.LEFT + (v - logs[0]) / span * plot for y, v in zip(years, logs)}

    def draw(self):
        c, f, p = self.canv, self.fonts, self.panel
        label(c, f, 0, self.h - 4 * mm, p["title"], f.semibold, 8.6, INK, self.w)
        values = [v for _y, _t, v in p["latest"] + p["before"]]
        ticks = nice_ticks(min(values), max(values))
        base, top = self.BOTTOM, self.h - self.TOP
        ypos = (lambda v: base + (v - ticks[0]) / (ticks[-1] - ticks[0]) * (top - base))
        self._grid(ticks, ypos)
        xs = self._positions()
        self._axis(xs)
        ends = []
        for points, tone, width in ((p["before"], MUTED, 1.0), (p["latest"], ACCENT, LINE_W)):
            if points:
                ends.append(self._line(points, xs, ypos, tone, width))
        self._labels(ends)

    def _grid(self, ticks, ypos):
        c, f = self.canv, self.fonts
        decimals = 1 if all(abs(t * 10 - round(t * 10)) < 1e-6 for t in ticks) else 2
        for n, tick in enumerate(ticks):
            c.setStrokeColor(AXIS if n == 0 else GRID)
            c.setLineWidth(0.5)
            c.line(self.LEFT, ypos(tick), self.w - self.RIGHT, ypos(tick))
            label(c, f, self.LEFT - 1.5 * mm, ypos(tick) - 2, number(tick, decimals), f.regular, 6.4, MUTED,
                  align="right")

    def _axis(self, xs):
        """Maturities under the axis; the first and the last ones always, the others where there is room."""
        c, f = self.canv, self.fonts
        texts = {y: safe_text(t, f) for y, t, _v in self.panel["latest"] + self.panel["before"]}
        spans = {y: (x - stringWidth(texts[y], f.regular, 6.4) / 2, x + stringWidth(texts[y], f.regular, 6.4) / 2)
                 for y, x in xs.items()}
        years, kept = list(xs), []
        for year in [years[0], years[-1]] + years[1:-1]:
            if all(spans[year][1] + 0.8 * mm < spans[k][0] or spans[year][0] - 0.8 * mm > spans[k][1] for k in kept):
                kept.append(year)
                label(c, f, xs[year], 1.6 * mm, texts[year], f.regular, 6.4, MUTED, align="centre")

    def _line(self, points, xs, ypos, tone, width):
        c = self.canv
        coords = [(xs[y], ypos(v)) for y, _t, v in points]
        path = c.beginPath()
        path.moveTo(*coords[0])
        for point in coords[1:]:
            path.lineTo(*point)
        c.saveState()
        c.setLineWidth(width)
        c.setLineJoin(1)
        c.setLineCap(1)
        c.setStrokeColor(tone)
        c.drawPath(path, stroke=1, fill=0)
        for x, y in coords:
            c.setFillColor(colors.white)
            c.circle(x, y, 2.6, stroke=0, fill=1)
            c.setFillColor(tone)
            c.circle(x, y, 1.8, stroke=0, fill=1)
        c.restoreState()
        return coords[-1]

    def _labels(self, ends):
        """Name of each line at its right end; two close ends are set apart, the order kept."""
        c, f, p = self.canv, self.fonts, self.panel
        names = ([(p["before_label"], f.regular, MUTED)] if p["before"]
                 else []) + [(p["latest_label"], f.semibold, INK)]
        placed = sorted(zip(ends, names), key=lambda e: e[0][1])
        ys = [point[1] for point, _name in placed]
        for n in range(1, len(ys)):
            ys[n] = max(ys[n], ys[n - 1] + 7.6)
        for (point, (text, font, ink)), y in zip(placed, ys):
            label(c, f, point[0] + 2 * mm, y - 2.3, text, font, 6.8, ink, self.w - point[0] - 2 * mm)


class Heatmap(Flowable):
    """Lower-triangle correlations, each cell with its signed figure; the tint gives the sign and the size."""

    ROW, FOOT = 5.6 * mm, 6.6 * mm

    def __init__(self, labels, matrix, width, fonts, label_w=24 * mm):
        super().__init__()
        self.labels, self.matrix, self.w, self.fonts, self.lw = labels, matrix, width, fonts, label_w

    def wrap(self, *_):
        return self.w, (len(self.labels) - 1) * self.ROW + self.FOOT

    def draw(self):
        c, f, n = self.canv, self.fonts, len(self.labels)
        cell = (self.w - self.lw) / (n - 1)
        height = self.wrap()[1]
        for i in range(1, n):
            y = height - i * self.ROW
            label(c, f, self.lw - 1.5 * mm, y + 1.7 * mm, self.labels[i], f.regular, 6.6, INK2, self.lw - 2 * mm,
                  "right")
            for j in range(i):
                self._cell(self.matrix[i][j], self.lw + j * cell, y, cell)
        for j in range(n - 1):
            self._foot(self.labels[j], self.lw + (j + 0.5) * cell, cell - 1)

    def _foot(self, text, x, width):
        """Column label: one line, or two when it is too long (« Treasury » / « 10 ans »)."""
        c, f = self.canv, self.fonts
        lines = [text]
        if stringWidth(safe_text(text, f), f.regular, 6.2) > width and " " in text:
            lines = balanced(text)
        for n, line in enumerate(lines):
            label(c, f, x, self.FOOT - (3 + 2.5 * n) * mm, line, f.regular, 6.2, INK2, width, "centre")

    def _cell(self, value, x, y, width):
        c, f = self.canv, self.fonts
        if value is None:
            label(c, f, x + width / 2, y + 1.7 * mm, "–", f.regular, 6.6, MUTED, align="centre")
            return
        tone = mix(TOGETHER if value > 0 else OPPOSITE, min(abs(value), 1) * 0.55)
        c.setFillColor(tone)
        c.rect(x + 0.6, y + 0.6, width - 1.2, self.ROW - 1.2, stroke=0, fill=1)
        label(c, f, x + width / 2, y + 1.7 * mm, number(value, 2, sign=True), f.regular, 6.8, INK, width - 2,
              "centre")

