"""PDF of a report: page 1 with the rating, then the sections, in the visual identity of the newsletter."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, HRFlowable, KeepTogether, Spacer, Table, TableStyle

from ..fmt import typo
from ..fonts import register_fonts
from ..pdf import BANNER, BANNER_TEXT, HEAD_SPACE, MARGIN, W, _Builder, _draw, make_doc
from ..pdf_base import ACCENT, AMB, AMB_BG, AMB_T, CARD, DOWN, INK2, LINE, MUTED, NAVY, UP
from .charts import SERIES, ColumnChart, FlowChart, LineChart, RangeChart
from .view import build

RATING_TONES = {"BUY": UP, "SELL": DOWN, "HOLD": (AMB_T, AMB, AMB_BG), "NR": (INK2, LINE, CARD)}
STATE_TONES = {"favorable": UP[0], "ouverte": UP[0], "défavorable": DOWN[0], "fermée": DOWN[0], "neutre": INK2}
CHART_COLORS = {"navy": NAVY, "grey": MUTED} | dict(enumerate(SERIES))
DISCLAIMER = ("Document de recherche produit par une méthode écrite, pas un conseil en investissement personnalisé · Données "
              "Yahoo Finance, usage personnel")
CHART_H = 50 * mm
ROOM = 44 * mm                              # a section or a long table never starts under this room
WHOLE = 9                                   # tables up to this number of rows are never cut
FLUSH = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]


class Pages(_Builder):
    """Flowables of a report, on the text and table helpers of the newsletter."""

    def text(self, value, style="body"):
        return self.P(self.rich(typo(str(value))), style)

    # --- charts -------------------------------------------------------------------------------------

    def chart(self, spec, width, height=CHART_H):
        if spec["kind"] == "flow":
            return FlowChart(spec["title"], spec["nodes"], spec["links"], width, self.f, spec["unit"])
        if spec["kind"] == "ranges":
            rows = [row[:4] + (CHART_COLORS[row[4]],) for row in spec["rows"]]
            return RangeChart(spec["title"], rows, spec["price"], spec["price_label"], width, self.f, spec["unit"])
        if spec["kind"] == "columns":
            return ColumnChart(spec["title"], spec["groups"], width, height, self.f, unit=spec["unit"],
                               names=spec.get("names", ("",)), faded=spec.get("faded", 0), signed=spec.get("signed", False))
        series = [(name, points, SERIES[i]) for i, (name, points) in enumerate(spec["series"])]
        lines = [(v, name, CHART_COLORS[color]) for v, name, color in spec.get("lines", ())]
        return LineChart(spec["title"], series, width, height, self.f, unit=spec["unit"], band=spec.get("band"), lines=lines,
                         area=spec.get("area", False), decimals=spec.get("decimals"))

    def charts(self, specs):
        if len(specs) == 1:
            return [self.chart(specs[0], W), Spacer(1, 3 * mm)]
        half = (W - 6 * mm) / 2
        pair = Table([[self.chart(spec, half, 44 * mm) for spec in specs]], colWidths=[half + 6 * mm, half])
        pair.setStyle(TableStyle(FLUSH + [("TOPPADDING", (0, 0), (-1, -1), 2)]))
        return [pair, Spacer(1, 2 * mm)]

    # --- blocks ----------------------------------------------------------------------------------------

    def table(self, head, rows, widths):
        """Small tables stay whole; in the others a group title stays with its first row, and an unnamed row with the
        one above."""
        scale, small = W / (sum(widths) * mm), len(head) > 5 or len(rows) > 14
        cell, title = ("tcell", "tcellh") if small else ("cell", "cellh")
        data = [self.head_row([typo(h) for h in head], title)] + [[self.text(x, cell) for x in row] for row in rows]
        kept = [(0, -1)] if len(rows) <= WHOLE else [(i - (row[0] == ""), i + row[0].startswith("**"))
                                                     for i, row in enumerate(rows, 1)]
        extra = [("NOSPLIT", (0, first), (-1, last)) for first, last in kept if first != last]
        return [self.grid(data, [w * mm * scale for w in widths], pad=1.8 if small else 2.6, extra=extra), Spacer(1, 3 * mm)]

    def block(self, item):
        kind = item[0]
        if kind == "h":
            return [self.P(self.esc(item[1]), "h2t")]
        if kind == "table":
            return self.table(*item[1:])
        if kind == "charts":
            return self.charts(item[1])
        if kind == "bullets":
            return [self.item(self.rich(typo(text)), style="item") for text in item[1]] + [Spacer(1, 1.5 * mm)]
        return [self.text(item[1], "smalli" if kind == "note" else "body")]

    def section(self, title, blocks):
        """Title and blocks; a title stays with what follows it."""
        rule = HRFlowable(width="100%", thickness=1.2, color=ACCENT, spaceBefore=1, spaceAfter=4)
        out, lead = [CondPageBreak(ROOM)], [self.P(self.esc(title), "h1"), rule]
        for item in blocks:
            body = self.block(item)
            if item[0] == "h":
                lead += body
            elif lead and item[0] == "table" and len(item[2]) > WHOLE:
                out, lead = out + [CondPageBreak(ROOM)] + lead + body, []
            elif lead:
                out, lead = out + [KeepTogether(lead + body[:1])] + body[1:], []
            else:
                out += body
        return out + [Spacer(1, 3 * mm)]

    # --- page 1 --------------------------------------------------------------------------------------------

    def rating_box(self, first):
        tone, line, wash = RATING_TONES[first["rating"]]
        left = [self.P(self.font(self.esc(first["rating"]), tone, self.f.bold, 30),
                       ParagraphStyle("rating", parent=self.st["prob"], leading=38)),
                self.P(self.font(self.esc("Confiance " + first["confidence"]), INK2, self.f.semibold, 8.4), "cell"),
                self.P(self.font(self.esc("Horizon douze mois"), MUTED, size=7.6), "cell")]
        facts = [("Cours", first["price"]), ("Juste valeur", first["fair"])]
        if first["expected"]:
            facts.append(("Rendement attendu / exigé", " / ".join(first["expected"])))
        facts.append(("Prochains résultats", first["next"]))
        cells = [[self.P(self.font(self.esc(name), MUTED, size=6.8), "cell"),
                  self.P(self.font(self.esc(typo(value)), None, self.f.bold, 10.5), "cell")] for name, value in facts]
        row = Table([cells], colWidths=[(W - 52 * mm) / len(cells)] * len(cells))
        row.setStyle(TableStyle(FLUSH[:1] + [("TOPPADDING", (0, 0), (-1, -1), 0)]))
        right = [row, Spacer(1, 1.5 * mm), self.text("**" + first["verdict"] + "**", "cell")]
        box = Table([["", left, right]], colWidths=[2.2 * mm, 44 * mm, W - 46.2 * mm])
        box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), line), ("BACKGROUND", (1, 0), (-1, 0), wash), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (1, 0), (1, 0), 10)]))
        return [box, Spacer(1, 3 * mm)]

    def key_table(self, rows):
        data = [[self.text(name, "tcell"), self.P("<b>" + self.esc(typo(value)) + "</b>", "tcell")] for name, value in rows]
        return self.grid(data, [38 * mm, 28 * mm], header=False, pad=1.9)

    def lines(self, first):
        rows = []
        for name, state, text, decisive in first["lines"]:
            mark = self.font(self.esc(state), STATE_TONES[state], self.f.semibold)
            name = "<b>" + self.esc(name) + "</b>" if decisive else self.esc(name)
            rows.append([self.P(name, "tcell"), self.P(mark, "tcell"), self.text(text, "tcell")])
        data = [self.head_row(["Règle (en gras : décisive)", "État", "Détail"], "tcellh")] + rows
        return self.grid(data, [40 * mm, 19 * mm, W - 59 * mm], pad=2.2)

    def first(self, first):
        chart = self.chart(first["chart"], W - 70 * mm, 56 * mm)
        duo = Table([[chart, self.key_table(first["key"])]], colWidths=[W - 66 * mm, 66 * mm])
        duo.setStyle(TableStyle(FLUSH + [("VALIGN", (0, 0), (-1, -1), "TOP")]))
        out = [Spacer(1, HEAD_SPACE)] + self.rating_box(first) + [duo, Spacer(1, 2 * mm)]
        for item in first["thesis"]:
            out += self.block(item)
        if first["lines"]:
            out += self.h2("Les lignes de la règle") + [self.lines(first), Spacer(1, 2 * mm)]
        return out + [self.item(self.rich(typo(text))) for text in first["levels"]]


# --- document ---------------------------------------------------------------------------------------------------

def _footer(c, doc, fonts):
    _draw(c, fonts, MARGIN, 8 * mm, DISCLAIMER, fonts.regular, 6.6, MUTED, W - 15 * mm)
    _draw(c, fonts, doc.pagesize[0] - MARGIN, 8 * mm, str(doc.page), fonts.regular, 6.8, MUTED, 12 * mm, "right")


def _first_page(c, doc, first, fonts):
    pw, ph = doc.pagesize
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(0, ph - BANNER, pw, BANNER, stroke=0, fill=1)
    _draw(c, fonts, MARGIN, ph - 9 * mm, "MARKET INTELLIGENCE · EQUITY RESEARCH", fonts.semibold, 8, BANNER_TEXT, W)
    _draw(c, fonts, MARGIN, ph - 18.5 * mm, first["title"], fonts.bold, 21, colors.white, W)
    _draw(c, fonts, MARGIN, ph - 25 * mm, first["subtitle"], fonts.regular, 10, BANNER_TEXT, W - 60 * mm)
    _draw(c, fonts, pw - MARGIN, ph - 25 * mm, first["produced"], fonts.regular, 7, BANNER_TEXT, 58 * mm, "right")
    _draw(c, fonts, MARGIN, ph - 32 * mm, first["stamp"], fonts.semibold, 8, colors.white, W)
    _footer(c, doc, fonts)
    c.restoreState()


def _later_page(c, doc, first, fonts):
    pw, ph = doc.pagesize
    c.saveState()
    _draw(c, fonts, MARGIN, ph - 9 * mm, first["title"] + " · " + first["rating"], fonts.bold, 7.5, NAVY, 90 * mm)
    _draw(c, fonts, pw - MARGIN, ph - 9 * mm, first["subtitle"], fonts.regular, 7.2, INK2, 85 * mm, "right")
    c.setStrokeColor(LINE)
    c.line(MARGIN, ph - 11 * mm, pw - MARGIN, ph - 11 * mm)
    _footer(c, doc, fonts)
    c.restoreState()


def render(report, output):
    """Write the PDF; its number of pages."""
    fonts, view = register_fonts(), build(report)
    doc, pages = make_doc(Path(output), report["price"]["date"]), Pages({}, fonts)
    doc.title = view["first"]["title"] + " : étude du " + report["price"]["date"]
    story = pages.first(view["first"])
    for title, blocks in view["sections"]:
        story += pages.section(title, blocks)
    doc.build(story, onFirstPage=lambda c, d: _first_page(c, d, view["first"], fonts),
              onLaterPages=lambda c, d: _later_page(c, d, view["first"], fonts))
    return doc.page
