"""PDF of the final edition (schema 0.6): the same six parts, short enough to be read (10 to 12 pages).

``FinalBuilder`` keeps the dashboard of ``pdf._Builder`` and replaces the blocks that were too long: one
markets table, curves, rotation, breadth, movers, correlations, three-column risks of six short fields,
sectors of five lines, annexes in compact tables. A heading never stays alone at the bottom of a page:
``titled`` asks for the room of the heading and of the first rows or lines of its block.
"""
from __future__ import annotations

import re
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, HRFlowable, KeepTogether, Paragraph, Spacer, Table, TableStyle

from .fmt import NB
from .pdf import (
    CARD, DASH, FRAME_H, H, HEADINGS, NATURE_TONES, PAGE, ROOM, SCENARIO_TONES, W, _Builder, _dotted, _height, _widths, make_doc,
)
from .pdf_base import ACCENT, AMB, AMB_T, FALL, INK2, LINE, MUTED, NAVY, RISE, TEAL, TONES, VIOLET, heat_color
from .pdf_charts import CurvePanel, Heatmap, Sparkline, SplitBar
from .pdf_widgets import Chips, Tiles
from .view_final import CALCULATED_NOTE, SCENARIO_HEADS
from .view_production import CATEGORY_NOTE, HEADLINES_NOTE, NO_CONSENSUS_NOTE
from .view_quant import COLUMNS, MOVERS_NOTE, QUADRANT_NOTE, ROTATION_COLUMNS, TECHNICAL_NOTE

QUADRANT_TONES = {"up": RISE, "good": TEAL, "warn": AMB, "down": FALL}
TREND = {1: "▲", -1: "▼", 0: "=", None: "–"}
GROUP_BG = H("#eef2f7")
KEEP_HEIGHT = 34 * mm                   # a table up to this height stays in one piece
FIRST_ROWS = 3                          # header excluded: rows never alone at the bottom, or at the top, of a page
PART_BREAK = 40 * mm                    # room a part asks for at most, when its title and first lines need less
HEAD_W = 24 * mm                        # column of the field names in a scenario card
# Sizes tried for the texts of parts 2 to 6, until the edition has 10 to 12 pages and no near-empty last page.
SCALES = (1.0, 1.02, 0.98, 1.04, 0.96, 1.06, 0.94, 1.08, 0.92, 1.1, 1.12)
PAGES, MIN_FILL = (10, 12), 0.4


def _tight(text):
    """French spacing: no line starts with « : », « ; », « ? », « ! » or « » », none ends with « « »."""
    return re.sub(r" (?=[:;?!»](?:\s|$|[.,)]))", NB, text.replace("« ", "«" + NB))


def _others(count):
    return "%d autre%s" % (count, "s" if count > 1 else "")


def _tied_rows(ties):
    """Number of rows that stay with the first one: ``ties`` are the ranges a page break may not cut."""
    last = 0
    for first, end in sorted(ties):
        if first > last:
            break
        last = max(last, end)
    return last + 1


def _first_chunk(flowables, width=W):
    """Height of what must follow a heading: the inner headings and notes, then the first rows of a table or
    the first lines of a paragraph."""
    total = 0
    for fl in flowables:
        if isinstance(fl, (Spacer, CondPageBreak)):
            continue
        if isinstance(fl, KeepTogether):
            return total + _height(fl._content, width)
        height = fl.wrap(width, 10 * PAGE[1])[1] + fl.getSpaceBefore() + fl.getSpaceAfter()
        if isinstance(fl, Paragraph) and fl.style.name in HEADINGS + ("smalli",):
            total += height
            continue
        if isinstance(fl, Table) and hasattr(fl, "mi_first"):
            return total + sum(fl._rowHeights[:fl.mi_first])
        return total + (min(height, 3 * fl.style.leading) if isinstance(fl, Paragraph) else height)
    return total


class FinalBuilder(_Builder):
    """Blocks of the final edition; the dashboard and the claims are those of ``_Builder``. ``dense`` (0 to 2)
    tightens part 1, ``scale`` sets the size of the texts of parts 2 to 6 (``fitted`` chooses both)."""

    key_width, watch_width = 76 * mm, 100 * mm

    def __init__(self, view, fonts, dense=0, scale=1.0):
        super().__init__(view, fonts, dense)
        self.scale = scale
        self._final_styles()

    def _final_styles(self):
        def style(name, parent, size, lead, **kw):
            self.st[name] = ParagraphStyle(name, parent=self.st[parent], fontSize=size * self.scale, leading=lead * self.scale, **kw)
        style("body", "body", 9.1, 12.2, spaceAfter=4)
        style("bodyi", "bodyi", 9.1, 12.2, spaceAfter=4)
        style("h1", "h1", 14, 17.5)
        style("h2t", "h2t", 10.4, 13.4, spaceBefore=7, spaceAfter=2.8)
        style("h3", "h3", 9.1, 11.8, spaceBefore=3, spaceAfter=1.6, keepWithNext=0)     # ``titled`` keeps the room
        style("tcell", "tcell", 7.2, 9.2)
        style("tcellb", "tcellb", 7.2, 9.2)
        style("tcellh", "tcellh", 7, 8.9)
        style("pcell", "pcell", 6.9, 8.6)
        style("num", "tcell", 7.2, 9.2, alignment=TA_RIGHT)
        style("numh", "tcellh", 7, 8.9, alignment=TA_RIGHT)
        style("group", "tcellb", 6.6, 8, textColor=INK2)
        style("annex", "tcell", 7.2, 9.4, spaceAfter=1.4)
        style("field", "tcell", 7.4, 9.5)
        style("fieldh", "tcellb", 7, 9.5, textColor=INK2)
        style("line", "tcell", 7.6, 9.9, spaceAfter=0.8)
        style("smalli", "smalli", 6.9, 8.7, spaceBefore=1.8, spaceAfter=2.2)
        # Part 1 keeps its size: it must hold on page 1.
        size = (7.8, 7.3, 6.9)[self.dense]
        self.st["cell"] = ParagraphStyle("cell", parent=self.st["cell"], fontSize=size, leading=size * 1.3)
        if self.dense == 2:
            self.st["box"] = ParagraphStyle("box", parent=self.st["box"], fontSize=8.2, leading=11)
        self.st["prob"] = ParagraphStyle("prob", parent=self.st["prob"], fontSize=14, leading=16)
        self.st["riskh"] = ParagraphStyle("riskh", parent=self.st["cell"], autoLeading="max")

    def methods(self):
        return super().methods() | FINAL_METHODS

    def esc(self, text):
        return super().esc(_tight(text or ""))

    # ---------------------------------------------------------------- layout helpers
    def titled(self, title, body, style="h2t"):
        """Heading and its block, with the room of the first rows or lines."""
        head = self.P(self.esc(title), style)
        need = _height([head]) + _first_chunk(body)
        return [CondPageBreak(need + 2), head] + body

    def table(self, head, rows, widths, numeric=(), extra=(), pad=1.5, first_rows=FIRST_ROWS, notes=()):
        """Compact table: navy header, numbers aligned right, its first and last rows never alone on a page; its
        notes are its last row, so that they never start a page."""
        data = [[self.P(self.esc(text), "numh" if n in numeric else "tcellh") for n, text in enumerate(head)]] + rows
        texts, extra = self.note(*notes), list(extra)
        if texts:
            data.append([texts] + [""] * (len(head) - 1))
            extra += [("SPAN", (0, -1), (-1, -1)), ("BACKGROUND", (0, -1), (-1, -1), colors.white), ("TOPPADDING", (0, -1), (-1, -1), 0.5),
                      ("LINEBELOW", (0, -1), (-1, -1), 1, colors.white), ("LEFTPADDING", (0, -1), (-1, -1), 0),
                      ("RIGHTPADDING", (0, -1), (-1, -1), 0), ("BOTTOMPADDING", (0, -1), (-1, -1), 0)]
        last = len(data) - 1
        t = self.grid(data, _widths(*widths), extra=extra, pad=pad)
        tail = FIRST_ROWS + bool(texts)                      # the last rows, and the notes
        ties = [(0, min(first_rows, last)), (max(0, last - tail + 1), last)]
        ties += [(c[1][1], c[2][1]) for c in extra if c[0] == "NOSPLIT"]
        if t.wrap(W, 10 * PAGE[1])[1] <= KEEP_HEIGHT:
            ties = [(0, last)]
        t.setStyle(TableStyle([("NOSPLIT", (0, first), (-1, end)) for first, end in ties]))
        t.mi_first = _tied_rows(ties)
        return t

    def num(self, text, style="num"):
        return self.P(self.esc(text), style) if text else self.P(self.font(DASH, MUTED), style)

    def heat_cells(self, cells, row, first):
        """(paragraphs of the cells, style commands of their tint) for a table row."""
        commands = [("BACKGROUND", (first + n, row), (first + n, row), heat_color(c["heat"]))
                    for n, c in enumerate(cells) if heat_color(c["heat"]) is not None]
        return [self.num(c["text"]) for c in cells], commands

    def note(self, *texts):
        return [self.P(self.esc(text), "smalli") for text in texts if text]

    def context(self, row):
        """« Zone euro · novembre 2026 · en % », each part unbreakable, small and grey."""
        parts = (part.replace(" ", NB) for part in (row["zone"], row["period_text"], row["unit_text"]) if part)
        return self.font(self.esc(_dotted(*parts, sep=NB + "· ")), MUTED, size=6.6)

    def refs(self, links):
        """« [3] [12] »: numbers of the sources in part 6."""
        found = [(self.v["numbers"].get(link["id"]), link["url"]) for link in links]
        return NB.join(self.link(url, self.esc("[%d]" % n)) for n, url in found if n)

    def short_links(self, links, prefix="Sources : "):
        return self.P(self.links(links, prefix=prefix), "annex") if links else None

    def part(self, part, part_break):
        """Title of the part and its blocks: a new page when the title and the first lines have no room."""
        head = self.P(self.font(str(part["number"]), ACCENT) + self.esc(" " + part["title"]), "h1")
        head.mi_section = part["title"]
        top = [Spacer(1, 2), head, HRFlowable(width="100%", thickness=0.6, color=LINE, spaceBefore=1, spaceAfter=5)]
        body = self.blocks(part)
        need = max(min(part_break, PART_BREAK), _height(top) + _first_chunk(body) + 4)
        return [CondPageBreak(min(need, FRAME_H - 1 * mm))] + top + body

    # ---------------------------------------------------------------- part 1
    def weather(self):
        chips = Chips(self.v["weather"], W, self.f)
        chips.h = 11 * mm
        return [Spacer(1, 2 * mm), chips, Spacer(1, 2.2 * mm)]

    def sectors_watch(self):
        return [] if self.dense == 2 else super().sectors_watch()        # the sectors are in part 5

    def tile_rows(self):
        rows = self.v["tile_rows"]
        count, out = sum(len(r["tiles"]) for r in rows), []
        for n, row in enumerate(rows):
            title = row["title"] if n else "Les %d marchés suivis · %s" % (count, row["title"])
            out += [Spacer(1, 1.2 * mm)] if n else []
            out.append(Tiles(row["tiles"], W, self.f, cols=max(3, len(row["tiles"])), title=title, dense=self.dense))
        legend = self.v["legend"] + (" " + self.v["tile_note"] if self.v["tile_note"] else "")
        return out + [Spacer(1, 2), self.P(self.esc(legend), "legend")]

    # ---------------------------------------------------------------- part 2
    def releases(self):
        rows, bare = [], self.v["no_consensus"]
        for r in self.v["releases"]:
            cells = [self.P("<b>%s</b> %s" % (self.esc(r["label"]), self.context(r)), "tcell"),
                     self.P("<b>%s</b>" % self.esc(r["actual"]), "num"), self.num(r["consensus"]), self.num(r["previous"]),
                     self.P(self.surprise(r), "num"), self.num(r["delta"])]
            rows.append([cells[k] for k in (0, 1, 3, 5)] if bare else cells)
        head = ("Indicateur", "Réalisé", "Consensus", "Précédent", "Surprise", "Variation")
        if bare:
            table = self.table([head[k] for k in (0, 1, 3, 5)], rows, (98, 22, 36, 26), (1, 2, 3), notes=(NO_CONSENSUS_NOTE,))
        else:
            table = self.table(head, rows, (80, 17, 26, 25, 17, 17), (1, 2, 3, 4, 5), notes=(CALCULATED_NOTE,))
        out = [table] + [self.release_note(n) for n in self.v["release_notes"]]
        links = self.short_links(self.v["release_links"])
        return self.titled("Statistiques publiées", out + ([links] if links else []))

    def release_note(self, n):
        text = "<b>%s.</b> " % self.esc(n["label"])
        if n["reading"]:
            text += self.kind_tag(n["kind"]) + self.rich(n["reading"]) + " "
        return self.item(text + self.rich(n["text"] or ""), ACCENT, "line")

    def headlines(self):
        rows = []
        for h in self.v["headlines"]:
            lang = NB + self.font(self.esc("(" + h["lang"] + ")"), MUTED, size=6.2) if h["lang"] else ""
            number = self.esc("[%d]" % h["number"]) if h["number"] else DASH
            rows.append([self.P(self.font(self.esc(h["when_text"]), INK2), "tcell"), self.P("<b>%s</b>" % self.esc(h["publisher"]), "tcell"),
                         self.P(self.badge(h["category"]) + self.esc(h["title"]) + lang, "tcell"),
                         self.P(self.link(h["url"], number) if h["url"] else number, "num")])
        more = self.v["headlines_more"]
        notes = ("Et %s dans market_intelligence.json (headlines)." % _others(more) if more else None, HEADLINES_NOTE,
                 CATEGORY_NOTE if self.v["category_legend"] == "headlines" else None)
        return self.titled("Communiqués officiels", [self.table(("Publié (Paris)", "Organisme", "Communiqué", "Source"), rows,
                                                                (25, 40, 104, 13), (3,), notes=notes)])

    def macro(self):
        out = self.legend("macro")
        for group in self.v["macro"]:
            claims = [self.claim(b) for b in group["blocks"]]
            out += self.titled(group["title"], claims, "h3") if group["title"] else claims
        return self.titled("Analyse par zone et par thème", out)

    def upcoming(self):
        rows, bare = [], not any(r["consensus"] for r in self.v["upcoming"])
        for r in self.v["upcoming"]:
            name = "<b>%s</b>" % self.esc(r["label"]) if r["importance"] == "high" else self.esc(r["label"])
            cells = [self.P(self.font(self.esc(r["short_when"]), NAVY, self.f.semibold), "tcell"),
                     self.P(name + " " + self.context(r), "tcell"), self.num(r["consensus"]), self.num(r["previous"]),
                     self.P(self.links(r["links"], prefix=""), "tcell")]
            rows.append(cells[:2] + cells[3:] if bare else cells)
        head = ("Quand (Paris)", "Publication (en gras : forte importance)", "Consensus", "Précédent", "Source")
        if bare:
            table = self.table(head[:2] + head[3:], rows, (32, 88, 26, 36), (2,))
        else:
            table = self.table(head, rows, (32, 74, 20, 22, 34), (2, 3))
        return self.titled("Publications à venir", [table])

    # ---------------------------------------------------------------- part 3
    def summary(self):
        return self.titled("Mouvements du jour", self.legend("summary") + [self.claim(b) for b in self.v["summary"]])

    def curves(self):
        c, body = self.v["curves"], []
        if c["panels"]:
            width = (W - 4 * mm) / 2
            panels = [CurvePanel(p, width, self.f) for p in c["panels"]] + [""] * (2 - len(c["panels"]))
            body.append(KeepTogether([self.columns(panels, [width + 2 * mm, width + 2 * mm])] + self.note(
                "Rendements souverains par échéance, en % (échelle des échéances logarithmique) ; niveaux des marchés suivis : tuiles "
                "de la partie 1.")))
        if c["rows"]:
            half = (len(c["rows"]) + 1) // 2
            body.append(KeepTogether([self.columns([self.curve_rows(c["rows"][:half]), "", self.curve_rows(c["rows"][half:])],
                                                   [89.5 * mm, 3 * mm, 89.5 * mm])] + self.note(c["absent"], c["note"])))
        else:
            body += self.note(c["absent"], c["note"])
        return self.titled("Courbes de taux, pentes et écarts", body)

    def curve_rows(self, rows):
        if not rows:
            return ""
        data, extra = [], [("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        for n, r in enumerate(rows, 1):
            cells, commands = self.heat_cells(r["cells"], n, 2)
            data.append([self.P(self.esc(r["label"]), "pcell"), self.P("<b>%s</b>" % self.esc(r["value"]), "num")] + cells)
            extra += commands
        return self.table(("Pente ou écart", "Niveau", "1 j", "1 sem.", "1 mois"), data, (36, 13.5, 12.5, 13.5, 14), (1, 2, 3, 4), extra)

    def columns(self, cells, widths):
        t = Table([cells], colWidths=widths)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
        return t

    def markets_table(self):
        m, rows, extra = self.v["markets_table"], [], []
        for group in m["groups"]:
            n = len(rows) + 1
            rows.append([self.P(self.esc(group["title"].upper()), "group")] + [""] * 7)
            extra += [("SPAN", (0, n), (-1, n)), ("BACKGROUND", (0, n), (-1, n), GROUP_BG), ("TOPPADDING", (0, n), (-1, n), 0.8),
                      ("BOTTOMPADDING", (0, n), (-1, n), 0.8), ("NOSPLIT", (0, n), (-1, n + min(3, len(group["rows"]))))]
            for r in group["rows"]:
                cells, commands = self.heat_cells([r["cells"][key] for key, _h in COLUMNS], len(rows) + 1, 3)
                extra += commands
                rows.append(self.market_row(r) + cells)
        head = ("Marché", "Niveau", "Séance") + tuple(h for _k, h in COLUMNS)
        reasons = "Non calculés : " + " ; ".join(m["reasons"]) + "." if m["reasons"] else None
        return self.titled("Marchés", [self.table(
            head, rows, (45, 26, 15, 19, 18, 18, 18, 23), (1, 2, 3, 4, 5, 6, 7),
            [("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white])] + extra, pad=1.25, first_rows=8,
            notes=(m["note"], reasons, m["block_note"]))])

    def market_row(self, r):
        label = "<b>%s</b>" % self.esc(r["label"]) if r["core"] else self.esc(r["label"])
        if r["contract"]:
            label += " " + self.font(self.esc(r["contract"]), MUTED, size=6.2)
        level = self.font(self.esc("page 1"), MUTED, size=6.4) if r["core"] else self.esc(r["level"] or DASH)
        return [self.P(label, "tcell"), self.P(level, "num"), self.P(self.font(self.esc(r["observed"] or ""), MUTED, size=6.4), "num")]

    def rotation(self):
        out, last = [], self.v["rotation"][-1]
        for group in self.v["rotation"]:
            rows, extra = [], []
            for n, r in enumerate(group["rows"], 1):
                cells, commands = self.heat_cells(r["cells"], n, 2)
                extra += commands
                rows.append(self.sector_row(r, "<b>%s</b>", cells) + [self.quadrant(r)])
            if group["index"]:
                cells, commands = self.heat_cells(group["index"]["cells"], len(rows) + 1, 2)
                extra += commands + [("LINEABOVE", (0, len(rows) + 1), (-1, len(rows) + 1), 0.8, LINE)]
                rows.append(self.sector_row(group["index"], "<i>%s</i>", cells) + [self.P(self.font(self.esc("référence"), MUTED), "tcell")])
            head = ("Secteur", "60 séances") + tuple(h for _k, h, _z, _d in ROTATION_COLUMNS) + ("Quadrant",)
            named = None if group["index"] or not group["benchmark"] else "référence " + group["benchmark"]
            title = _dotted(group["title"], group["asof"] and "au " + group["asof"], named)
            notes = (group["note"],) + ((QUADRANT_NOTE, self.v["block_notes"]["rotation"]) if group is last else ())
            out += self.titled(title, [self.table(head, rows, (36, 20, 15, 14, 15, 16, 15, 16, 16, 19), tuple(range(2, 9)), extra, pad=1.3,
                                                  notes=notes)], "h3")
        return self.titled("Rotation sectorielle", out)

    def sector_row(self, r, shape, cells):
        return [self.P(shape % self.esc(r["label"]), "tcell"), Sparkline(r["spark"], 17 * mm) if r["spark"] else ""] + cells

    def quadrant(self, r):
        if not r["quadrant"]:
            return self.P(self.font(DASH, MUTED), "tcell")
        return self.P(self.font(self.esc("●"), QUADRANT_TONES[r["tone"]]) + NB + self.esc(r["quadrant"]), "tcell")

    def styles(self):
        rows, extra = [], []
        for n, r in enumerate(self.v["styles"], 1):
            cells, commands = self.heat_cells(r["cells"], n, 2)
            extra += commands
            rows.append([self.P("<b>%s</b>" % self.esc(r["label"]), "tcell"), self.P(self.font(self.esc(r["codes"]), MUTED), "tcell")] + cells)
        return self.titled("Styles (écart de performance)", [self.table(("Comparaison", "Séries", "1 j", "5 j", "1 mois"), rows,
                                                                        (72, 38, 24, 24, 24), (2, 3, 4), extra,
                                                                        notes=(self.v["block_notes"]["styles"],))])

    def breadth(self):
        rows, extra = [], []
        for n, r in enumerate(self.v["breadth"], 1):
            cells, commands = self.heat_cells([r["equal"], r["median"]], n, 6)
            extra += commands
            rows.append([self.P("<b>%s</b>" % self.esc(r["index"]), "tcell"), self.num(r["counts"]),
                         SplitBar(r["shares"], 20.5 * mm) if r["shares"] else "", self.num(r["ma50"]), self.num(r["ma200"]),
                         self.num(r["extremes"])] + cells + [self.num(r["coverage"])])
        head = ("Indice", "Hausses / baisses", "", "> MM 50", "> MM 200", "Hauts / bas 52" + NB + "s.", "Équip.", "Médiane", "Valeurs")
        return self.titled("Largeur de marché", [self.table(
            head, rows, (25, 28, 24, 17, 19, 21, 15, 16, 17), (1, 3, 4, 5, 6, 7, 8), extra,
            notes=("Barre : part des valeurs en hausse (vert), stables (gris), en baisse (rouge). > MM 50, > MM 200 : part au-dessus de la "
                   "moyenne mobile. Équip., médiane : variation du jour équipondérée, médiane. Valeurs : suivies / membres.",
                   self.v["block_notes"]["breadth"]))])

    def movers(self):
        out, last = [], self.v["movers"][-1]
        for group in self.v["movers"]:
            size = max(len(group["up"]), len(group["down"]))
            rows = []
            for n in range(size):
                rows.append(self.mover(group["up"], n) + self.mover(group["down"], n))
            head = ("Plus fortes hausses", "1 j", "Volume", "Plus fortes baisses", "1 j", "Volume")
            title = _dotted(group["universe"], group["asof"] and "séance du " + group["asof"])
            notes = (MOVERS_NOTE, self.v["block_notes"]["movers"]) if group is last else ()
            out += self.titled(title, [self.table(head, rows, (58, 17, 16, 58, 17, 16), (1, 2, 4, 5), pad=1.3, notes=notes)], "h3")
        return self.titled("Plus fortes variations", out)

    def mover(self, rows, n):
        if n >= len(rows):
            return ["", "", ""]
        r = rows[n]
        text = "<b>%s</b>" % self.esc(r["name"])
        rest = _dotted(r["sector"], r["reason"])
        text += " " + self.font(self.esc(rest), INK2, size=6.4) if rest else ""
        text += " " + self.font(self.refs(r["links"]), MUTED, size=6.2) if r["reason"] and r["links"] else ""
        return [self.P(text, "tcell"), self.P(self.font(self.esc(r["change"]["text"]), name=self.f.semibold), "num"), self.num(r["volume"])]

    def technicals(self):
        tech, body = self.v["technicals"], []
        if tech["rows"]:
            rows, extra = [], []
            for n, r in enumerate(tech["rows"], 1):
                cells, commands = self.heat_cells([r["momentum"]], n, 7)
                extra += commands
                rows.append([self.P("<b>%s</b>" % self.esc(r["label"]), "tcell")] + [self.trend(d) for d in r["trend"]]
                            + [self.num(r["rsi"]), self.trend(r["macd"]), self.num(r["hv20"])] + cells + [self.num(r["band"])])
            head = ("Instrument", "MM 20", "MM 50", "MM 200", "RSI 14", "MACD", "Vol. 20 j", "Mom. 20 j", "Bas – haut 20 j")
            body.append(self.table(head, rows, (38, 15, 15, 16, 15, 14, 18, 18, 33), (1, 2, 3, 4, 5, 6, 7, 8), extra, pad=1.2,
                                   notes=(TECHNICAL_NOTE, tech["short"], tech["note"])))
        else:
            body += self.note(tech["short"], tech["note"])
        return self.titled("Indicateurs techniques", body)

    def trend(self, direction):
        return self.P(self.font(self.esc(TREND[direction]), TONES[direction][0] if direction is not None else MUTED), "num")

    def volatility(self):
        """Volatility on the left, correlations on the right (either alone takes the width)."""
        vol, corr = self.v["volatility"], self.v["correlations"]
        left, right = self.volatility_cell(vol) if vol else [], self.correlation_cell(corr) if corr else []
        if left and right:
            body = [self.columns([left, "", right], [65 * mm, 3 * mm, 114 * mm])]
        else:
            body = left or right
        title = "Volatilité et corrélations" if left and right else "Volatilité" if left else "Corrélations"
        return self.titled(title, body)

    def volatility_cell(self, vol):
        out = [self.item(self.esc(line), MUTED, "line") for line in vol["lines"]]
        if vol["realised"]:
            rows = [[self.P(self.esc(r["label"]), "tcell"), self.num(r["vol20"]), self.num(r["vol60"])] for r in vol["realised"]]
            out += [Spacer(1, 3), self.table(("Volatilité réalisée", "20 j", "60 j"), rows, (32, 15, 15), (1, 2))]
        return out + self.note(vol["note"])

    def correlation_cell(self, corr):
        n = " (n = %d)" % corr["n"] if corr["n"] is not None else ""
        out = [self.P(self.esc("Corrélation des variations quotidiennes sur %d séances%s" % (corr["window"], n)), "tcellb"),
               Heatmap(corr["labels"], corr["matrix"], 112 * mm, self.f)]
        return out + self.note("Bleu : évoluent ensemble ; orange : en sens opposé. Corrélation observée, pas une causalité.", corr["changes"],
                               corr["note"])

    def comovements(self):
        out = []
        for c in self.v["comovements"]:
            parts = ["concordance " + c["match_text"], "observé : " + c["observed_text"], "concomitance " + c["concomitance_text"], c["statistics_text"]]
            others = " Autres explications possibles : " + " ; ".join(c["alternatives"]) + "." if c["alternatives"] else ""
            out.append(self.item("<b>%s</b> : %s. <i>%s</i>" % (self.esc(c["name"]), self.esc(" · ".join(parts)),
                                                               self.esc((c["substitutes"] + " " if c["substitutes"] else "") + others.strip())), NAVY, "line"))
        out += [self.item(self.esc(self.v["comovements_blind"]), MUTED, "line")] if self.v["comovements_blind"] else []
        tail = self.note(self.v["comovements"][0]["note"]) if self.v["comovements"] else []
        return self.titled("Co-mouvements", out[:-1] + [KeepTogether(out[-1:] + tail)])

    def readings(self):
        out = []
        for r in self.v["readings"]:
            others = " Autres explications possibles : " + " ; ".join(r["alternatives"]) + "." if r["alternatives"] else ""
            style = "bodyi" if r["kind"] == "hypothesis" else "body"
            out.append(self.P(self.kind_tag(r["kind"]) + self.rich(r["text"]) + self.esc(others) + self.links(r["links"]), style))
        return self.titled("Lectures cross-asset", out)

    def derived(self):
        rows = [[self.P("<b>%s</b>" % self.esc(d["label"]), "tcell"), self.P("<b>%s</b>" % self.esc(d["value_text"]), "num"),
                 self.P(self.esc(d["text"]), "tcell")] for d in self.v["derived"]]
        return self.titled("Écarts calculés", [self.table(("Écart", "Niveau", "Calcul"), rows, (70, 22, 90), (1,))])

    # ---------------------------------------------------------------- part 4
    def scenarios(self):
        n, out = self.number_of("scenarios"), []
        for i, (risk, legacy) in enumerate(zip(self.v["scenarios"], self.v["risks"]), 1):
            card = self.legacy_card(n, i, risk, legacy) if risk["legacy"] else self.scenario_card(n, i, risk)
            out += [card if hasattr(card, "mi_first") else KeepTogether([card]), Spacer(1, 4)]
        return out

    def scenario_card(self, n, i, risk):
        """One column per scenario, one row per field (at most six), then why no probability is given and the
        sources; a card cut by a page break repeats its title and its columns."""
        paths = risk["scenarios"]
        texts = [dict(s["fields"]) for s in paths]
        heads = [head for head in SCENARIO_HEADS if any(head in t for t in texts)]
        top = self.risk_head(n, i, risk)
        top.style = self.st["riskh"]
        rows = [[top] + [""] * len(paths), [""] + [self.scenario_top(s) for s in paths]]
        rows += [[self.P(self.esc(head), "fieldh")] + [self.P(self.rich(t.get(head)) if t.get(head) else DASH, "field") for t in texts]
                 for head in heads]
        style = [("SPAN", (0, 0), (-1, 0)), ("BACKGROUND", (0, 0), (-1, 0), CARD), ("BACKGROUND", (0, 1), (0, -1), CARD),
                 ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
                 ("BOX", (0, 0), (-1, -1), 0.6, LINE), ("LINEBELOW", (0, 1), (-1, -1), 0.35, LINE), ("LINEBEFORE", (1, 1), (-1, -1), 0.6, LINE),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 1), (-1, -1), 2.4),
                 ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
        style += [("BACKGROUND", (k, 1), (k, 1), SCENARIO_TONES.get(s["key"], (NAVY, CARD))[1]) for k, s in enumerate(paths, 1)]
        tail = [x for x in ("<i>%s</i>" % self.esc(risk["note"]) if risk["note"] else "",
                            self.links(risk["links"], prefix="Sources : ")) if x]
        if tail:
            rows.append([self.P("  ".join(tail), "annex")] + [""] * len(paths))
            style += [("SPAN", (0, -1), (-1, -1)), ("BACKGROUND", (0, -1), (-1, -1), colors.white), ("LINEBEFORE", (1, -1), (-1, -1), 0.6, colors.white)]
        card = Table(rows, colWidths=[HEAD_W] + [(W - HEAD_W) / len(paths)] * len(paths), repeatRows=2)
        last = len(rows) - 1
        ties = [(0, min(3, last)), (max(0, last - 2), last)]
        card.setStyle(TableStyle(style + [("NOSPLIT", (0, first), (-1, end)) for first, end in ties]))
        card.wrap(W, 10 * PAGE[1])
        card.mi_scenarios, card.mi_first = True, _tied_rows(ties)
        return card

    def learning(self):
        ln = self.v["learning"]
        if not ln["provided"]:
            text = ln["message"].removeprefix("Suivi des anticipations : ")
            out = [self.P(self.esc(text[:1].upper() + text[1:]), "line")]
        else:
            count = len(ln["due"])
            out = [self.P(self.esc("Anticipations échues à résoudre : %d%s" % (count, "." if count else " (aucune).")), "line")]
            out += [self.item(self.esc(text), style="line") for text in ln["due"]]
            out += [self.P(self.esc(text), "line") for text in ln["score_lines"] + ln["hypotheses_lines"]]
        for n, r in enumerate(ln["resolutions"]):
            out += [self.P(self.esc("Résolutions établies dans cette édition :"), "tcellb")] if not n else []
            text = _dotted(r["forecast_id"] + " : " + (r["outcome_text"] or DASH), r["evidence"], sep=" — ")
            out.append(self.item(self.esc(text) + self.links(r["links"]), TEAL, "line"))
        return self.titled("Suivi des anticipations", out)

    # ---------------------------------------------------------------- part 5
    def sectors(self):
        cards = [KeepTogether([self.sector(s), Spacer(1, 2.5)]) for s in self.v["sectors"]]
        more = self.v["sectors_more"]
        return self.titled("Secteurs", cards + self.note(
            "Autres secteurs de l'édition (détail dans le JSON) : " + ", ".join(more) + "." if more else None,
            "[n] : numéro de la source en partie %d." % self.number_of("sources")))

    def sector(self, s):
        tone = NATURE_TONES.get(s["nature_label"], MUTED)
        rest = _dotted(self.font(self.esc(s["nature_label"]), tone, self.f.semibold, 6.8) if s["nature_label"] else "",
                       self.font(self.refs(s["links"]), MUTED, size=6.4) if s["links"] else "")
        left = self.P("<b>%s</b><br/>%s" % (self.esc(s["name"]), rest), "cell")
        lines = [self.one_line(self.font(self.esc(head + " :"), name=self.f.semibold) + " ", text, 140 * mm) for head, text in s["lines"]]
        t = Table([[left, lines]], colWidths=_widths(38, 144))
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), CARD), ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2), ("LEFTPADDING", (0, 0), (-1, -1), 5)]))
        return t

    def one_line(self, head, text, width, style="line"):
        """Paragraph held on one line: words are cut from the end, with « … », until it fits."""
        words, paragraph = text.split(" "), self.P(head + self.rich(text), style)
        while len(words) > 1 and paragraph.wrap(width, PAGE[1])[1] > 1.5 * self.st[style].leading:
            words.pop()
            paragraph = self.P(head + self.rich(" ".join(words).rstrip(" ,;:.") + "…"), style)
        return paragraph

    def opportunities(self):
        opp = self.v["opportunities"]
        if not opp["items"]:
            text = "<b>Hypothèses de marché : aucune.</b> " + self.esc(opp["statement"] or "")
            body = [self.P(text, "line")]
        else:
            body = [self.opportunity(o) for o in opp["items"]]
        return self.titled("Hypothèses de marché", body + self.note(opp["label"]))

    def opportunity(self, o):
        pairs = (("Hypothèse", o["thesis"]), ("Référence", o["reference"]), ("Conditions", o["conditions"]), ("Risques", o["risks"]),
                 ("Invalidation", o["invalidation"]), ("Horizon", o["horizon_text"]))
        text = "<b>%s.</b> " % self.esc(_dotted(o["asset"], o["move_label"], sep=" — "))
        text += " ".join(self.font(self.esc(head + " :"), name=self.f.semibold) + " " + self.rich(value) for head, value in pairs if value)
        return KeepTogether([self.stripe_box([self.P(text + self.links(o["links"]), "line")], VIOLET, CARD, W, pad=3.5), Spacer(1, 3)])

    def registers(self):
        text = " ".join("<b>%s</b> : %s" % (self.esc(r["name"]), self.esc(r["text"].rstrip(".") + ".")) for r in self.v["registers"])
        return self.titled("Registres", [self.P(text, "line")])

    # ---------------------------------------------------------------- part 6
    def agenda_rows(self):
        rows, extra = [], []
        for n, r in enumerate(self.v["agenda_rows"], 1):
            hour = self.esc(r["hour"]) if r["hour"] else self.font(self.esc("heure à vérifier"), AMB_T)
            title = "<b>%s</b>" % self.esc(r["title"]) if r["key"] else self.esc(r["title"])
            title += " " + self.font(self.esc("rendez-vous clé"), AMB_T, self.f.semibold, 6.2) if r["key"] else ""
            title += " " + self.font(self.esc(r["impact"]), INK2, size=6.4) if r["impact"] else ""
            rows.append([self.P(self.font(self.esc(r["day"]), NAVY, self.f.semibold), "tcell"), self.P(hour, "tcell"), self.P(title, "tcell"),
                         self.P(self.links(r["links"], prefix=""), "tcell")])
            extra += [("BACKGROUND", (0, n), (-1, n), H("#fff9ec"))] if r["key"] else []
        return self.titled("Agenda", [self.table(("Date", "Heure (Paris)", "Rendez-vous", "Source"), rows, (22, 26, 96, 38), (), extra)])

    def earnings(self):
        rows = [[self.P(self.font(self.esc(r["day"]), NAVY, self.f.semibold), "tcell"),
                 self.P(self.esc(" · ".join(r["names"]) + (" · et " + _others(r["more"]) if r["more"] else "")), "tcell")]
                for r in self.v["earnings"]]
        return self.titled("Résultats d'entreprises attendus", [self.table(("Date", "Sociétés (par capitalisation)"), rows, (22, 160))])

    def provenance_families(self):
        rows = [[self.P(self.link(r["source"]["url"], self.esc(r["source"]["label"])) + ("<br/>" + self.small(r["kind"]) if r["kind"] else ""), "pcell"),
                 self.P(_dotted(self.esc(r["instruments"]), self.small(r["computed"]) if r["computed"] else "", sep="<br/>"), "pcell"),
                 self.P(self.esc(r["types"] or DASH), "pcell"), self.P(self.esc(r["observed"] or DASH), "pcell"),
                 self.P(self.esc(r["verification"] or DASH), "pcell"), self.P(self.esc(r["confidence"] or DASH), "pcell")]
                for r in self.v["provenance_families"]]
        head = ("Source", "Instruments", "Type de donnée", "Observation (Paris)", "Vérification", "Confiance")
        notes = [self.item(self.esc(line), AMB, "annex") for line in self.v["contradicted"]]
        if self.v["provenance_absent"]:
            notes.append(self.P(self.esc(self.v["provenance_absent"]), "annex"))
        return self.titled("Provenance des marchés et des calculs", [self.table(
            head, rows, (32, 58, 26, 26, 21, 19), pad=1.4, first_rows=1,
            notes=("Une ligne par famille de sources ; le détail par instrument est dans market_intelligence.json.",))] + notes)

    def sources(self):
        out = []
        for group in self.v["source_groups"]:
            orgs = []
            for org in group["orgs"]:
                pages = (NB + "à" + NB if org["count"] else NB).join(self.link(p["url"], self.esc("[%d]" % p["n"])) for p in org["pages"])
                orgs.append(self.esc(org["org"]) + NB + pages + (self.esc(" (%d pages)" % org["count"]) if org["count"] else ""))
            out.append(self.P("<b>%s</b> — %s" % (self.esc(group["group"]), " · ".join(orgs)), "annex"))
        return self.titled("Sources consultées", out)

    def collection(self, title="Journal de collecte"):
        c = self.v["collection"]
        out = [self.P(self.esc(c["line"]), "annex")]
        groups = ["<b>%s (%d)</b> : %s" % (self.esc(g["status"]), g["count"], self.esc(", ".join(g["sites"]) or DASH))
                  for g in c["failure_groups"]]
        return self.titled(title, out + ([self.item(" · ".join(groups), AMB, "annex")] if groups else []))

    def limits(self):
        return self.titled("Limites des données", [self.item(self.esc(line), AMB, "annex") for line in self.v["limits"]])

    def production(self):
        lines = self.v["production"] + [self.v["calendar_line"]]
        return self.titled("Production de l'édition", [self.item(self.esc(line), MUTED, "annex") for line in lines])

    def warnings(self):
        out = []
        for g in self.v["warning_groups"]:
            about = " : " + ", ".join(g["subjects"]) + (" et " + _others(g["more"]) if g["more"] else "") if g["subjects"] else ""
            count = " (%d)" % g["count"] if g["count"] > 1 else ""
            out.append(self.item(self.esc(g["text"] + count + about), AMB, "annex"))
        return self.titled("Contrôles automatiques", out)


def measured(builder, part_break):
    """(pages, filled share of the last page) of the edition as ``builder`` would set it."""
    doc = make_doc(BytesIO(), builder.v["date_iso"])
    doc.build(builder.story(part_break))
    return doc.page, doc.fills[doc.page]


def density(view, fonts):
    """Least dense setting (0 to 2) with which part 1 holds on page 1."""
    return next((n for n in (0, 1) if FinalBuilder(view, fonts, n).dashboard_height() <= ROOM), 2)


def fitted(view, fonts, part_break):
    """Builder of the final edition: part 1 denser when it must be, texts of the other parts at the first size that
    gives 10 to 12 pages (no lower bound for a degraded edition) and a last page that is not nearly empty."""
    dense = density(view, fonts)
    low, trials = 1 if view["degraded"] else PAGES[0], []
    for n, scale in enumerate(SCALES):
        if any(v[0] and scale > b.scale or v[1] and scale < b.scale for v, _n, b in trials):
            continue                                         # larger than a size too large, or smaller than one too small
        builder = FinalBuilder(view, fonts, dense, scale)
        pages, fill = measured(builder, part_break)
        verdict = (pages > PAGES[1], pages < low, fill < MIN_FILL)
        if not any(verdict):
            return builder
        trials.append((verdict, n, builder))
    return min(trials, key=lambda t: t[:2])[2]


FINAL_METHODS = {
    "curves": "curves", "markets_table": "markets_table", "rotation": "rotation", "styles": "styles", "breadth": "breadth",
    "movers": "movers", "volatility": "volatility", "correlations": "volatility", "agenda_rows": "agenda_rows", "earnings": "earnings",
    "provenance_families": "provenance_families", "warning_groups": "warnings",
}
