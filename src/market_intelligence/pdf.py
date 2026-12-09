"""A4 PDF renderer of a validated report, in the six parts of ``view["parts"]`` (ARCHITECTURE_CIBLE §4).

Part 1 (Tableau de bord) is page 1: the banner carries the honest timestamps, then come the
diagnostic, the market regime, the weather, the tiles in three titled rows, the morning band, the
key event beside the stocks and sectors to watch. When it is too tall it is set once more in a
denser layout; if it still overflows, ``dashboard_overflows`` says so and the CLI warns. Parts 2 to
6 start on a new page when less than ``[report] part_break_min_space_mm`` is left; in a degraded
edition (0.4), whose first page may be short, part 2 follows the same rule. A market level
or change is printed once: the tiles for the 12 markets, the extended table for ``markets_ext``;
the bars carry no figure. Every text from the snapshot is escaped before markup is added, then
made safe for the chosen font.
"""
from __future__ import annotations

import re
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    CondPageBreak, HRFlowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from .config import get_config
from .fmt import NB, number, typo
from .fonts import register_fonts, safe_text
from .pdf_production import ProductionBlocks
from .pdf_widgets import (
    ACCENT, AMB, AMB_BG, AMB_T, CARD, CONFIDENCE, DOWN, INK, INK2, LINE, MUTED, NAVY, TEAL, TONES, UP, VIOLET,
    Bars, Chips, Tiles, Timeline, fit_text,
)
from .view import CALCULATED, LEGEND, PART_TITLES, VIGILANCE, build_view
from .view_production import DEGRADED_TITLE, NO_CONSENSUS_NOTE, NOT_COLLECTED

H = colors.HexColor
PAGE = (210 * mm, 297 * mm)
MARGIN = 14 * mm
W = PAGE[0] - 2 * MARGIN
BANNER = 38 * mm
TOP, BOTTOM = 15 * mm, 14 * mm
FRAME_PAD = 6   # reportlab Frame default padding, in points; margins compensate for it
FRAME_H = PAGE[1] - TOP - BOTTOM - 2 * FRAME_PAD
HEAD_SPACE = BANNER - TOP + 1.6 * mm                    # spacer that keeps page 1 content under the banner
ROOM = FRAME_H - HEAD_SPACE                             # height left for part 1 on page 1
PART_BREAK_MM = 70                                      # default of [report] part_break_min_space_mm
LEAD_MAX = 60 * mm                                      # longest table kept with its part title
BANNER_TEXT = H("#c9d3e0")
FICTIVE_BG = H("#dc2626")
DIAG_BG = H("#eef3fa")

DISCLAIMER = "Document de recherche, pas un conseil en investissement · Sources publiques, horaires hétérogènes"
FICTIVE = "DONNÉES FICTIVES"
SECTIONS = PART_TITLES      # keys of render_pdf()["sections"], in order
ARROW = {1: "▲", -1: "▼", 0: "►"}
DASH = "–"
BADGE_NOTE = ("Pastille : confiance calculée, détaillée en partie 6 ; « (calculé) » : variation calculée par "
              "le code.")
BARS_NOTE = "Barres sans chiffres : les niveaux et les variations sont dans les tuiles de la partie 1."
SURPRISE_NOTE = ("Surprise = réalisé − consensus ; variation sur la période = réalisé − précédent (révisé s'il "
                 "existe). Deux mesures distinctes, calculées.")
PROVENANCE_NOTE = ("Niveaux et variations : tuiles de la partie 1 et tableau des marchés étendus de la partie 3 ; "
                   "ce tableau n'en répète aucun.")
TECH_NOTE = "Indicateurs descriptifs calculés sur l'historique local, sans valeur prédictive."
KINDS = {"interpretation": ("LECTURE ATTRIBUÉE", TEAL), "attributed": ("LECTURE ATTRIBUÉE", TEAL),
         "hypothesis": ("HYPOTHÈSE", VIOLET), "correlation": ("CORRÉLATION OBSERVÉE", NAVY)}
SCENARIO_TONES = {"central": (NAVY, DIAG_BG), "favorable": (UP[0], UP[2]), "adverse": (DOWN[0], DOWN[2])}
NATURE_TONES = {"Structurel": NAVY, "Conjoncturel": AMB_T}
HEADINGS = ("h1", "h1s", "h2", "h2t", "h3", "label")
WHITE_ROWS = [("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white])]   # grouped tables: no banding
RELEASE_HEAD = ("Indicateur", "Réalisé", "Consensus (fourchette)", "Précédent", "Surprise",
                "Variation sur la période")
NO_CONSENSUS_COLUMNS = (0, 1, 3, 5)             # no consensus collected (0.4): nothing to show in the two others
EXT_HEAD = ("Marché", "Niveau", "Variation", "Type", "Observé (Paris)", "Classe · confiance", "Source")
COMOVEMENT_HEAD = ("Configuration", "Attendu", "Observé", "Concordance", "Concomitance", "Statistique")
TECH_HEAD = ("Instrument", "Observations", "Moyennes mobiles", "RSI 14", "MACD − signal", "Volatilité 20 j",
             "Momentum 20 j", "Support / résistance")
PROVENANCE_HEAD = ("Instrument", "Type et contrat", "Observation · collecte", "Source et origine", "Vérification",
                   "Confiance")


def _hex(color):
    return "#" + color.hexval()[2:]


def _dotted(*parts, sep=" · "):
    return sep.join(p for p in parts if p)


def _widths(*values):
    return [v * mm for v in values]


def _pairs(items):
    return " · ".join(label + " " + value for label, value in items)


def _styles(f, dense=False):
    k = 0.92 if dense else 1

    def s(name, font, size, lead=None, color=INK, **kw):
        return ParagraphStyle(name, fontName=font, fontSize=size, leading=lead or size * 1.38, textColor=color, **kw)
    return {
        "body": s("body", f.regular, 9.2, spaceAfter=5),
        "bodyi": s("bodyi", f.italic, 9.2, color=INK2, spaceAfter=5),
        "small": s("small", f.regular, 7.2, color=MUTED),
        "smalli": s("smalli", f.italic, 7.2, color=MUTED, spaceBefore=2, spaceAfter=3),
        "cell": s("cell", f.regular, 7.8, lead=10.2),
        "cellb": s("cellb", f.semibold, 7.8, lead=10.2),
        "cellh": s("cellh", f.semibold, 7.6, lead=10, color=colors.white),
        "item": s("item", f.regular, 7.8, lead=10.2, spaceAfter=1.8),
        "item0": s("item0", f.regular, 7.8, lead=10.4, spaceAfter=1),
        "source": s("source", f.regular, 7.4, lead=9.6, spaceAfter=1.4),
        "detail": s("detail", f.regular, 7.2, lead=9.4, leftIndent=3 * mm, spaceAfter=0.6),
        "tcell": s("tcell", f.regular, 6.9, lead=8.8),
        "tcellb": s("tcellb", f.semibold, 6.9, lead=8.8),
        "tcellh": s("tcellh", f.semibold, 6.8, lead=8.6, color=colors.white),
        "pcell": s("pcell", f.regular, 6.6, lead=8.1),
        "field": s("field", f.regular, 7.2, lead=9.4, spaceAfter=2.2),
        "prob": s("prob", f.bold, 17, lead=19),
        "scen": s("scen", f.semibold, 8, lead=10),
        "label": s("label", f.semibold, 7.6, color=MUTED, spaceBefore=4.5 * k, spaceAfter=2 * k, keepWithNext=1),
        "legend": s("legend", f.regular, 6.8, lead=8.8, color=MUTED),
        "h1": s("h1", f.bold, 14.5, lead=19, color=NAVY, spaceBefore=4, spaceAfter=2),
        "h1s": s("h1s", f.bold, 11.5, lead=14, color=NAVY, spaceAfter=3 * k),
        "h2": s("h2", f.semibold, 10.5, lead=14, color=ACCENT, spaceBefore=7, spaceAfter=3, keepWithNext=1),
        "h2t": s("h2t", f.semibold, 10.5, lead=14, color=ACCENT, spaceBefore=7, spaceAfter=3),
        "h3": s("h3", f.semibold, 9.4, lead=12.4, color=NAVY, spaceBefore=4, spaceAfter=2, keepWithNext=1),
        "box": s("box", f.regular, 9.4 * k, lead=13 * k),
        "boxt": s("boxt", f.semibold, 10.5 * k, color=NAVY, spaceAfter=3 * k),
        "regime": s("regime", f.regular, 7.4, lead=9.8, autoLeading="max"),
        "rule": s("rule", f.regular, 6.8, lead=8.6, color=MUTED),
        "key": s("key", f.semibold, 11.5 * k, lead=15 * k),
        "badge": s("badge", f.regular, 7.8, lead=10.2, alignment=1, autoLeading="max"),
    }


def _is_heading(fl):
    return isinstance(fl, Paragraph) and fl.style.name in HEADINGS


def _height(flowables, width=W):
    """Height the flowables take in a frame of ``width`` (space before and after included)."""
    total = 0
    for fl in flowables:
        total += fl.wrap(width, 10 * PAGE[1])[1] + fl.getSpaceBefore() + fl.getSpaceAfter()
    return total


def _split_lead(body):
    """(flowables kept with the part title, the rest): the leading headings, then the first content
    unless it is a long table, which splits on its own. Never a page break, never a nested KeepTogether."""
    i, lead = 0, []
    while i < len(body):
        fl = body[i]
        if isinstance(fl, CondPageBreak):           # the part title and its first content stay together anyway
            i += 1
            continue
        items = list(fl._content) if isinstance(fl, KeepTogether) else [fl]
        long_table = isinstance(fl, Table) and _height(items) > LEAD_MAX
        if not long_table:
            lead += items
            i += 1
        if long_table or not (_is_heading(fl) or isinstance(fl, Spacer)):
            break
    return lead, body[i:]


class _Builder(ProductionBlocks):
    """Builds the flowables of one edition for one font set; ``dense`` tightens part 1."""

    width = W
    key_width, watch_width = 88 * mm, 88 * mm              # key event and stocks to watch, side by side
    watch_name = 22 * mm

    def __init__(self, view, fonts, dense=False):
        self.v, self.f, self.dense, self.st = view, fonts, dense, _styles(fonts, dense)

    # ---------------------------------------------------------------- text
    def esc(self, text):
        return safe_text(escape(text or "", quote=False), self.f)

    def rich(self, text):
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", self.esc(text))

    def calc(self, text):
        """Escaped text whose « (calculé) » is set small and grey."""
        return self.esc(text).replace(self.esc(CALCULATED), self.font(self.esc(CALCULATED), MUTED, size=6.2))

    def font(self, text, color=None, name=None, size=None):
        attrs = ""
        if color is not None:
            attrs += ' color="%s"' % _hex(color)
        if name:
            attrs += ' name="%s"' % name
        if size:
            attrs += ' size="%s"' % size
        return "<font%s>%s</font>" % (attrs, text)

    def link(self, url, label_markup):
        return '<link href="%s" color="%s">%s</link>' % (escape(url, quote=True), _hex(ACCENT), label_markup)

    def links(self, links, prefix="  Sources : "):
        if not links:
            return ""
        parts = " · ".join(self.link(x["url"], self.esc(x["label"])) for x in links)
        return self.font(self.esc(prefix) + parts, MUTED, size=7.2)

    def arrow(self, direction):
        return safe_text(ARROW[direction], self.f) if direction in ARROW else ""

    def toned(self, direction, text, name=None, size=None):
        """« ▲ +0,40 % » in the colour of its direction; « – » when there is no text."""
        if not text:
            return self.font(DASH, MUTED)
        arrow = self.arrow(direction)
        return self.font((arrow + NB if arrow else "") + self.calc(text), TONES[direction][0], name, size)

    def kind_tag(self, kind):
        word, color = KINDS.get(kind, ("", INK2))
        return self.font(self.esc(word), color, self.f.semibold, 7) + "  " if word else ""

    def P(self, markup, style="body"):
        return Paragraph(markup, self.st[style] if isinstance(style, str) else style)

    def label(self, text):
        return self.P(self.esc(text.upper()), "label")

    def h2(self, text, table=False):
        """Block heading; before a table it does not hold the whole table, a short room check does."""
        if table:
            return [CondPageBreak(28 * mm), self.P(self.esc(text), "h2t")]
        return [self.P(self.esc(text), "h2")]

    def item(self, markup, color=MUTED, style="item"):
        return self.P(self.font(self.esc("●"), color) + " " + markup, style)

    def field(self, head, text, style="field"):
        return self.P(self.font(self.esc(head + " :"), name=self.f.semibold) + " " + self.rich(text), style)

    def claim(self, block):
        kind = block["kind"]
        head = "" if block.get("category") == "reading" else self.kind_tag(kind)
        if block.get("theme"):
            head += "<b>%s.</b> " % self.esc(block["theme"].rstrip("."))
        body = self.badge(block.get("category")) + head + self.rich(block["text"]) + self.links(block.get("links"))
        return self.P(body, "bodyi" if kind == "hypothesis" else "body")

    # ---------------------------------------------------------------- boxes and tables
    def stripe_box(self, content, stripe, bg, width, pad=8):
        t = Table([["", content]], colWidths=[2.2 * mm, width - 2.2 * mm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), stripe), ("BACKGROUND", (1, 0), (1, 0), bg),
            ("LEFTPADDING", (1, 0), (1, 0), pad + 2), ("RIGHTPADDING", (1, 0), (1, 0), pad),
            ("TOPPADDING", (0, 0), (-1, -1), pad - 1), ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
            ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (0, 0), (0, 0), 0),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    def grid(self, data, widths, header=True, extra=(), pad=3.2):
        """Table with a navy header row and banded rows; a compact one (``pad`` < 3) has narrower side margins."""
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
        side = 6 if pad >= 3 else 4
        style = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), pad),
                 ("LEFTPADDING", (0, 0), (-1, -1), side), ("RIGHTPADDING", (0, 0), (-1, -1), side),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), pad), ("LINEBELOW", (0, 0), (-1, -1), 0.35, LINE),
                 ("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, CARD])]
        if header:
            style.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
        t.setStyle(TableStyle(style + list(extra)))
        return t

    def head_row(self, names, style="cellh"):
        return [self.P(self.esc(h), style) for h in names]

    def two_columns(self, left, right, left_w, gap=4 * mm):
        duo = Table([[left, right]], colWidths=[left_w, W - left_w], splitInRow=1)
        duo.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("LEFTPADDING", (1, 0), (1, 0), gap),
            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        return duo

    # ---------------------------------------------------------------- part 1: dashboard
    def diagnostic(self):
        d = self.v["diagnostic"]
        pad = 5 if self.dense else 6.5
        return [self.stripe_box([self.P("Diagnostic du matin", "boxt"),
                                 self.P(self.rich(d["text"]) + self.links(d["links"]), "box")],
                                ACCENT, DIAG_BG, W, pad=pad)]

    def regime(self):
        """Regime word on the left; its signed inputs (no figure), rule and note on the right."""
        r, sb = self.v["regime"], self.f.semibold
        word = self.font(self.esc(r["label"]), INK2 if r["undetermined"] else NAVY, self.f.bold, 10.5)
        left = [self.P(self.font("RÉGIME DE MARCHÉ", MUTED, sb, 6.8), "regime"), self.P(word, "regime")]
        inputs = " · ".join(self.esc(i["label"]) + NB + self.font(self.arrow(i["direction"]) or DASH,
                                                                   TONES.get(i["direction"], TONES[None])[0])
                            for i in r["inputs"])
        count = " (%d connues sur %d)" % (r["known"], len(r["inputs"]))
        right = [self.P(self.font(self.esc("Entrées : ") + inputs + self.esc(count), INK2), "regime"),
                 self.P(self.esc("Règle : " + r["rule"] + ". ") + (self.esc(r["substitutes"] + " ") if r["substitutes"] else "")
                        + "<i>%s</i>" % self.esc(r["note"]), "rule")]
        pad = 3.5 if self.dense else 4.5
        box = Table([["", left, right]], colWidths=[2.2 * mm, 44 * mm, W - 46.2 * mm])
        box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), NAVY), ("BACKGROUND", (1, 0), (-1, 0), CARD),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (0, 0), 0),
            ("RIGHTPADDING", (0, 0), (0, 0), 0), ("LEFTPADDING", (1, 0), (1, 0), 8),
            ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
            ("LINEBEFORE", (2, 0), (2, 0), 0.6, LINE)]))
        return [Spacer(1, 4 if self.dense else 5), box]

    def weather(self):
        return [self.label("Météo des marchés"), Chips(self.v["weather"], W, self.f)]

    def tile_rows(self):
        rows = self.v["tile_rows"]
        out = [self.label("Les %d marchés suivis" % sum(len(r["tiles"]) for r in rows))]
        for i, row in enumerate(rows):
            if i:
                out.append(Spacer(1, 1.2 * mm))
            out.append(Tiles(row["tiles"], W, self.f, cols=max(3, len(row["tiles"])), title=row["title"],
                             dense=self.dense))
        badges = any(t.get("confidence") for row in rows for t in row["tiles"])
        notes = [LEGEND] + ([BADGE_NOTE] if badges else []) + ([self.v["tile_note"]] if self.v["tile_note"] else [])
        legend = typo(" ".join(notes))                                     # « 0,20 % » never split
        return out + [Spacer(1, 2), self.P(self.esc(legend), "legend")]

    def morning(self):
        names = ", ".join(x["label"] for x in self.v["morning_links"])
        title = "Ce matin avant " + self.v["edition_hour"] + (" (" + names + ")" if names else "")
        return [self.label(title), Chips(self.v["morning"], W, self.f, height=14.5 * mm)]

    def outlook(self):
        """Key event on the left, stocks to watch on the right (full width when alone)."""
        key, right = self.key_event(), self.watchlist()
        out = [Spacer(1, 4 if self.dense else 6)]
        if key and right:
            return out + [self.two_columns(self.stripe_box(key, AMB, AMB_BG, self.key_width), right, self.key_width + 2 * mm)]
        if key:
            return out + [self.stripe_box(key, AMB, AMB_BG, W)]
        return out + right

    def key_event(self):
        ke = self.v["key_event"]
        if not ke:
            return None
        sb = self.f.semibold
        day, _, hour = ke["when"].partition(" · ")
        hour_markup = (self.font(self.esc("● heure à vérifier"), AMB_T) if hour == "heure à vérifier"
                       else self.esc(hour))
        return [
            self.P(self.font(self.esc(ke["heading"].upper()), AMB_T, sb, 7.6), "cell"),
            Spacer(1, 2),
            self.P(self.esc(ke["title"]), "key"),
            Spacer(1, 2),
            self.P(self.font("Quand :", name=sb) + " " + self.esc(day) + " · " + hour_markup, "cell"),
            self.P(self.font("Pourquoi :", name=sb) + " " + self.rich(ke["why"]), "cell"),
            self.P(self.font("À regarder :", name=sb) + " <i>" + self.rich(ke["watch"]) + "</i> "
                   + self.font("(hypothèse)", VIOLET, size=6.8), "cell"),
            self.P(self.links(ke["links"], prefix="Sources : "), "cell") if ke["links"] else Spacer(1, 0),
        ]

    def watch_table(self, rows, width):
        moves = [self.P(self.font(self.arrow(w["direction"]) + NB + self.esc(w["move"]), TONES[w["direction"]][0],
                                  self.f.semibold)
                        + (NB + self.font(self.esc(w["session"]), MUTED, size=6.4) if w.get("session") else ""), "cell")
                 for w in rows]
        data = [[self.P("<b>%s</b>" % self.esc(w["name"]), "cell"), move, self.P(self.esc(w["reason"]), "cell")]
                for w, move in zip(rows, moves)]
        # The move column grows to its longest unbreakable run (« ► Assemblée ») plus the 6 pt right padding.
        move_w = min(max(21 * mm, max(p.minWidth() for p in moves) + 6), 32 * mm)
        table = Table(data, colWidths=[self.watch_name, move_w, width - self.watch_name - move_w])
        table.setStyle(TableStyle([
            ("LINEBELOW", (0, 0), (-1, -2), 0.35, LINE), ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        return table

    def watchlist(self):
        if not self.v["watchlist"]:
            return []
        note = self.links(self.v["watch_links"], prefix="Sources : ")
        session = " · séance du " + self.v["watch_session"] if self.v.get("watch_session") else ""
        return [self.P(self.font(self.esc("VALEURS À SUIVRE AUJOURD'HUI" + session), NAVY, self.f.semibold, 7.6), "cell"),
                Spacer(1, 2), self.watch_table(self.v["watchlist"], self.watch_width), Spacer(1, 2),
                self.P((note + ". " if note else "") + self.esc(VIGILANCE), "small")]

    def sectors_watch(self):
        """One line under the key event and the stocks: names and nature (the detail is in part 5)."""
        names = " · ".join(
            "<b>%s</b>" % self.esc(s["name"]) + (" " + self.font(self.esc("(" + s["nature_label"].lower() + ")"),
                                                                  NATURE_TONES.get(s["nature_label"], MUTED))
                                                 if s["nature_label"] else "")
            for s in self.v["sectors_watch"])
        head = self.font(self.esc("SECTEURS À SURVEILLER"), NAVY, self.f.semibold, 7.6)
        return [Spacer(1, 4 if self.dense else 6), self.P(head + "  " + names + self.font(
            self.esc(" · détail en partie %d" % self.number_of("sectors")), MUTED, size=7), "cell")]

    def number_of(self, block):
        return next((p["number"] for p in self.v["parts"] if block in p["blocks"]), 5)

    # ---------------------------------------------------------------- part 2: macroeconomics
    def releases(self):
        rows = self.v["releases"]
        data = [self.head_row(RELEASE_HEAD)]
        for r in rows:
            context = self.font(self.esc(_dotted(r["zone"], r["period_text"], r["unit_text"])), MUTED, size=6.8)
            data.append([self.P("<b>%s</b><br/>%s" % (self.esc(r["label"]), context), "cell"),
                         self.P("<b>%s</b>" % self.esc(r["actual"]), "cell"), self.P(self.esc(r["consensus"]), "cell"),
                         self.P(self.esc(r["previous"]), "cell"), self.P(self.surprise(r), "cell"),
                         self.P(self.calc(r["delta"]), "cell")])
        widths, note = (56, 17, 28, 27, 27, 27), SURPRISE_NOTE
        if self.v["no_consensus"]:
            data = [[row[k] for k in NO_CONSENSUS_COLUMNS] for row in data]
            widths, note = (86, 24, 36, 36), NO_CONSENSUS_NOTE
        out = self.h2("Statistiques publiées", table=True)
        out += [self.grid(data, _widths(*widths)), self.P(self.esc(note), "smalli")]
        if self.v["release_links"]:
            out.append(self.P(self.links(self.v["release_links"], prefix="Sources : "), "small"))
        return out + [self.release_detail(r) for r in rows if r["details"] or r["links"] or r["reading"]]

    def surprise(self, r):
        if not r["surprise"]:
            return self.font(DASH, MUTED)
        arrow = self.arrow(r["surprise_direction"])
        return self.font(arrow + NB if arrow else "", NAVY) + self.calc(r["surprise"])

    def release_detail(self, r):
        """Reading and context of one release: its name, the attributed reading, one line per detail."""
        head = "<b>%s</b>" % self.esc(r["label"])
        if r["reading"]:
            head += " — " + self.kind_tag(r["reading"]["kind"]) + self.rich(r["reading"]["text"])
        lines = [self.item(head, ACCENT, "item0")]
        for detail in r["details"]:
            name, _, text = detail.partition(" : ")
            lines.append(self.field(name, text, "detail") if text else self.P(self.rich(detail), "detail"))
        if r["links"]:
            lines.append(self.P(self.links(r["links"], prefix="Sources : "), "detail"))
        return KeepTogether(lines + [Spacer(1, 2)])

    def macro(self):
        out = self.h2("Analyse par zone et par thème") + self.legend("macro")
        for group in self.v["macro"]:
            if group["title"]:
                out.append(self.P(self.esc(group["title"]), "h3"))
            out += [self.claim(b) for b in group["blocks"]]
        return out

    def upcoming(self):
        data = []
        for r in self.v["upcoming"]:
            when = self.P(self.font(self.esc(r["when_text"]), NAVY, self.f.semibold), "cell")
            lines = ["<b>%s</b> %s" % (self.esc(r["label"]), self.font(
                self.esc(_dotted(r["zone"], r["period_text"], r["unit_text"])), MUTED, size=6.8)),
                self.esc(r["consensus_line"])]
            if r["why"]:
                lines.append(self.font("Pourquoi :", name=self.f.semibold) + " " + self.rich(r["why"]))
            if r["reading"]:
                lines.append(self.kind_tag(r["reading"]["kind"]) + "<i>%s</i>" % self.rich(r["reading"]["text"]))
            data.append([when, self.P("<br/>".join(lines) + self.links(r["links"]), "cell")])
        return self.h2("Publications à venir", table=True) + [self.grid(data, _widths(32, 150), header=False)]

    # ---------------------------------------------------------------- part 3: cross-asset
    def summary(self):
        return self.h2("Mouvements du jour") + self.legend("summary") + [self.claim(b) for b in self.v["summary"]]

    def bars(self):
        v, f = self.v, self.f
        pct = Bars("Variation du jour, en %", v["bars_pct"], 104 * mm, f) if v["bars_pct"] else None
        pb = (Bars("Taux : variation en points de base", v["bars_pb"], 74 * mm, f, label_w=24 * mm)
              if v["bars_pb"] else None)
        if pct and pb:
            charts = Table([[pct, pb]], colWidths=_widths(107, 75))
            charts.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            chart = charts
        else:
            chart = pct or pb
        return [Spacer(1, 4), KeepTogether([chart, self.P(self.esc(BARS_NOTE), "small")]), Spacer(1, 4)]

    def markets_ext(self):
        data, extra = [self.head_row(EXT_HEAD, "tcellh")], []
        for group in self.v["markets_ext"]:
            n = len(data)
            data.append([self.P("<b>%s</b>" % self.esc(group["title"]), "tcellb")] + [""] * 6)
            extra += [("SPAN", (0, n), (-1, n)), ("BACKGROUND", (0, n), (-1, n), H("#e8edf4")),
                      ("NOSPLIT", (0, n), (-1, n + 1))]              # a class title never ends a page
            data += [self.ext_row(r) for r in group["rows"]]
        return self.h2("Marchés étendus", table=True) + [
            self.grid(data, _widths(28, 26, 27, 33, 24, 21, 23), extra=WHITE_ROWS + extra, pad=2.6)]

    def ext_row(self, r):
        level = (self.font(self.esc(r["value_text"]), MUTED) if r["value_text"] in ("Indisponible", NOT_COLLECTED)
                 else "<b>%s</b>" % self.esc(r["value_text"]))
        change = self.toned(r["direction"], r["change_text"] + (" " + CALCULATED if r["computed"] else ""),
                            self.f.semibold) if r["change_text"] else self.font(DASH, MUTED)
        if r["changes_text"]:
            change += "<br/>" + self.font(self.calc(r["changes_text"]), INK2, size=6.2)
        observed = self.esc(r["observed_text"] or DASH)
        if r["precision_text"]:
            observed += "<br/>" + self.font(self.esc(r["precision_text"]), MUTED, size=6.2)
        return [self.P(self.esc(r["label"]), "tcellb"), self.P(level, "tcell"), self.P(change, "tcell"),
                self.P(self.esc(r["type_text"] or DASH), "tcell"), self.P(observed, "tcell"),
                self.P(self.quality(r), "tcell"),
                self.P(self.link(r["source"]["url"], self.esc(r["source"]["label"])) if r["source"] else DASH, "tcell")]

    def quality(self, row):
        """« agence » then the confidence level in its colour; « – » before 0.3."""
        level = row.get("confidence")
        if not (row.get("data_class") or level):
            return self.font(DASH, MUTED)
        tone = CONFIDENCE.get(level, (INK2, None))[0]
        return _dotted(self.esc(row.get("data_class")), self.font(self.esc(level), tone, self.f.semibold)
                       if level else "", sep="<br/>")

    def coverage(self):
        out = [] if self.v["markets_ext"] else self.h2("Marchés étendus")
        return out + [Spacer(1, 3), self.P("<b>Couverture.</b> " + self.esc(self.v["coverage"]["text"]), "cell")]

    def derived(self):
        data = [self.head_row(("Écart", "Valeur", "Calcul", "Simultanéité"), "tcellh")]
        for d in self.v["derived"]:
            gap = self.esc(d["gap_text"]) + ("" if d["aligned"] else " " + self.font(self.esc("● hors tolérance"),
                                                                                       AMB_T))
            data.append([self.P("<b>%s</b>" % self.esc(d["label"]), "tcell"),
                         self.P("<b>%s</b>" % self.esc(d["value_text"]), "tcell"),
                         self.P(self.esc(d["text"]), "tcell"), self.P(gap, "tcell")])
        return self.h2("Écarts calculés", table=True) + [self.grid(data, _widths(62, 20, 66, 34), pad=2.6)]

    def alignment(self):
        a = self.v["alignment"]
        stripe, bg = (TEAL, CARD) if a["aligned"] else (AMB, AMB_BG)
        body = [self.P(self.esc(a["text"]), "cell"), self.P("<b>%s</b>" % self.esc(a["note"]), "cell")]
        return self.h2("Simultanéité des observations") + [self.stripe_box(body, stripe, bg, W, pad=5)]

    def comovements(self):
        blind = [self.P(self.esc(self.v["comovements_blind"]), "cell")] if self.v["comovements_blind"] else []
        if not self.v["comovements"]:
            return self.h2("Co-mouvements") + blind
        data, extra = [self.head_row(COMOVEMENT_HEAD, "tcellh")], []
        for c in self.v["comovements"]:
            data.append([self.P("<b>%s</b>" % self.esc(c["name"]), "tcell"),
                         self.P(self.esc(c["expected_text"]), "tcell"), self.P(self.esc(c["observed_text"]), "tcell"),
                         self.P(self.esc(c["match_text"]), "tcellb"), self.P(self.esc(c["concomitance_text"]), "tcell"),
                         self.P(self.esc(c["statistics_text"]), "tcell")])
            if c["alternatives"]:
                n = len(data)
                data.append([self.P("<i>%s</i>" % self.esc("Autres explications possibles : "
                                                           + " ; ".join(c["alternatives"]) + "."), "tcell")]
                            + [""] * 5)
                extra.append(("SPAN", (0, n), (-1, n)))
        return self.h2("Co-mouvements", table=True) + [
            self.grid(data, _widths(30, 38, 38, 20, 27, 29), extra=WHITE_ROWS + extra, pad=2.6),
            self.P(self.esc(self.v["comovements"][0]["note"]), "smalli")] + blind

    def readings(self):
        out = self.h2("Lectures cross-asset")
        for r in self.v["readings"]:
            text = self.rich(r["text"])
            others = (" Autres explications possibles : " + " ; ".join(r["alternatives"]) + "."
                      if r["alternatives"] else "")
            style = "bodyi" if r["kind"] == "hypothesis" else "body"
            out.append(self.P(self.kind_tag(r["kind"]) + text + self.esc(others) + self.links(r["links"]), style))
        return out

    def technicals(self):
        tech = self.v["technicals"]
        if not tech["rows"]:
            return self.h2("Indicateurs techniques") + [self.P(self.esc(tech["message"]), "cell")]
        data = [self.head_row(TECH_HEAD, "tcellh")]
        for r in tech["rows"]:
            cells = (r["label"], str(r["n"]) + " (au " + r["last_date"] + ")", r["trend"], r["rsi"], r["macd"],
                     r["hv20"], r["momentum"], _dotted(r["support"], r["resistance"], sep=" / "))
            data.append([self.P(self.esc(x or DASH), "tcell") for x in cells])
        out = self.h2("Indicateurs techniques", table=True) + [self.grid(data, _widths(24, 22, 36, 14, 20, 20, 20, 26))]
        out += [self.item(self.esc(r["label"] + " — non calculés : " + " ; ".join(r["missing"] + r["notes"])))
                for r in tech["rows"] if r["missing"] or r["notes"]]
        return out + [self.P(self.esc(TECH_NOTE), "smalli")]

    # ---------------------------------------------------------------- part 4: risks and scenarios
    def scenarios(self):
        n = self.number_of("scenarios")
        out = []
        for i, (risk, legacy) in enumerate(zip(self.v["scenarios"], self.v["risks"]), 1):
            card = self.legacy_card(n, i, risk, legacy) if risk["legacy"] else self.scenario_card(n, i, risk)
            out += [KeepTogether([card]), Spacer(1, 6)]
        return out

    def risk_head(self, n, i, risk):
        head = (self.font("%d.%d" % (n, i), ACCENT, self.f.bold, 11) + self.esc(" ")
                + self.font(self.esc(risk["title"]), name=self.f.semibold, size=10.2))
        lines = [("Déclencheurs", risk["trigger"]), ("Ce qui changerait la lecture", risk["invalidation"]),
                 ("Horizon", risk.get("horizon"))]
        small = [self.font(self.esc(h + " : "), INK2, self.f.semibold) + self.esc(t) for h, t in lines if t]
        return self.P(head + ("<br/>" + self.font("<br/>".join(small), INK2, size=7.4) if small else ""), "cell")

    def scenario_card(self, n, i, risk):
        paths = risk["scenarios"]
        cols = len(paths)
        rows = [[self.risk_head(n, i, risk)] + [""] * (cols - 1),
                [self.scenario_top(s) for s in paths], [self.scenario_body(s) for s in paths]]
        style = [("SPAN", (0, 0), (-1, 0)), ("BACKGROUND", (0, 0), (-1, 0), CARD), ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                 ("LINEBEFORE", (1, 1), (-1, 2), 0.6, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                 ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6)]
        style += [("BACKGROUND", (k, 1), (k, 1), SCENARIO_TONES.get(s["key"], (NAVY, CARD))[1])
                  for k, s in enumerate(paths)]
        if risk["note"]:
            rows.append([self.P("<i>%s</i>" % self.esc(risk["note"]), "small")] + [""] * (cols - 1))
            style += [("SPAN", (0, 3), (-1, 3)), ("BACKGROUND", (0, 3), (-1, 3), colors.white)]
        card = Table(rows, colWidths=[W / cols] * cols)
        card.setStyle(TableStyle(style))
        card.mi_scenarios, card.mi_style = True, style
        return card

    def scenario_top(self, s):
        tone = SCENARIO_TONES.get(s["key"], (NAVY, CARD))[0]
        prob = (self.P(self.font(self.esc(s["probability_text"]), tone), "prob") if s["probability_text"]
                else self.P(self.font(self.esc("Probabilité non estimée"), MUTED), "scen"))
        return [self.P(self.font(self.esc(s["label"]), tone), "scen"), prob]

    def scenario_body(self, s):
        pairs = (("Hypothèse", s["hypothesis"]), ("Justification de la probabilité", s["rationale"]),
                 ("Déclencheurs mesurables", " ; ".join(s["triggers"])), ("Horizon", s["horizon_text"]),
                 ("Catalyseurs", " ; ".join(s["catalysts"])), ("Actifs concernés", ", ".join(s["assets"])),
                 ("Impacts", s["impacts"]), ("Confirmations", " ; ".join(s["confirmations"])),
                 ("Invalidation", s["invalidation"]))
        body = [self.field(head, text) for head, text in pairs if text]
        return body + ([self.P(self.links(s["links"], prefix="Sources : "), "field")] if s["links"] else [])

    def legacy_card(self, n, i, risk, legacy):
        """0.1 / 0.2 risk (or 0.3 risk without scenarios): the two paths, as before."""
        sb = self.f.semibold
        bad = self.P(self.font(self.arrow(-1) + " Scénario défavorable", DOWN[0], sb) + "<br/>"
                     + self.esc(legacy["downside"] or DASH), "cell")
        good = self.P(self.font(self.arrow(1) + " Scénario de détente", UP[0], sb) + "<br/>"
                      + self.esc(legacy["upside"] or DASH), "cell")
        rows = [[self.risk_head(n, i, dict(risk, invalidation=None)), ""], [bad, good]]
        style = [("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (1, 0), CARD),
                 ("BACKGROUND", (0, 1), (0, 1), DOWN[2]), ("BACKGROUND", (1, 1), (1, 1), UP[2]),
                 ("BOX", (0, 0), (-1, -1), 0.6, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                 ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7)]
        extra = []
        if legacy["invalidation"]:
            extra.append(self.font("Ce qui changerait la lecture :", INK2, sb) + " " + self.esc(legacy["invalidation"]))
        if risk["note"]:
            extra.append("<i>%s</i>" % self.esc(risk["note"]))
        for text in extra:
            rows.append([self.P(text, "cell"), ""])
            style += [("SPAN", (0, len(rows) - 1), (1, len(rows) - 1)),
                      ("BACKGROUND", (0, len(rows) - 1), (1, len(rows) - 1), colors.white)]
        card = Table(rows, colWidths=[W / 2, W / 2])
        card.setStyle(TableStyle(style))
        return card

    def cross_signal(self):
        return [self.claim({"kind": "hypothesis", "links": [],
                            "text": "**Signal transversal à surveiller :** " + self.v["cross_signal"]})]

    def learning(self):
        ln = self.v["learning"]
        out = self.h2("Suivi des anticipations")
        if not ln["provided"]:
            out.append(self.P(self.esc(ln["message"]), "cell"))
        else:
            count = len(ln["due"])
            out.append(self.P(self.esc("Anticipations échues à résoudre : %d%s" % (count, "." if count else
                                                                                   " (aucune).")), "cell"))
            out += [self.item(self.esc(line)) for line in ln["due"]]
            out += [self.P(self.esc(line), "cell") for line in ln["score_lines"] + ln["hypotheses_lines"]]
        if ln["resolutions"]:
            out.append(self.P(self.esc("Résolutions établies dans cette édition :"), "cellb"))
            out += [self.item(self.esc(_dotted(r["forecast_id"] + " : " + (r["outcome_text"] or DASH), r["evidence"],
                                               sep=" — ")) + self.links(r["links"]), TEAL)
                    for r in ln["resolutions"]]
        return out

    # ---------------------------------------------------------------- part 5: sectors, hypotheses, portfolio
    def sectors(self):
        out = self.h2("Secteurs", table=True)
        for s in self.v["sectors"]:
            out += [self.sector(s), Spacer(1, 3)]
        return out

    def sector(self, s):
        tone = NATURE_TONES.get(s["nature_label"], MUTED)
        left = self.P("<b>%s</b><br/>%s" % (self.esc(s["name"]), self.font(self.esc(s["nature_label"] or ""), tone,
                                                                           self.f.semibold, 7.2)), "cell")
        pairs = [("Nature", s["nature_rationale"]), ("Catalyseurs", " ; ".join(s["catalysts"])),
                 ("Risques", " ; ".join(s["risks"])), ("Sociétés les plus exposées", ", ".join(s["exposed"]))]
        right = [self.field(h, t) for h, t in pairs if t]
        for head, block in (("Performance relative", s["relative_performance"]), ("Flux", s["flows"])):
            if block:
                right.append(self.P(self.font(self.esc(head + " :"), name=self.f.semibold) + " "
                                    + self.rich(block["text"]) + self.links(block["links"]), "field"))
        if s["links"]:
            right.append(self.P(self.links(s["links"], prefix="Sources : "), "field"))
        t = Table([[left, right]], colWidths=_widths(40, 142))
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), CARD), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
        return t

    def opportunities(self):
        opp = self.v["opportunities"]
        out = self.h2("Hypothèses de marché")
        if not opp["items"]:
            text = "<b>Hypothèses de marché : aucune.</b> " + self.esc(opp["statement"] or "")
            out.append(self.stripe_box([self.P(text, "cell")], VIOLET, CARD, W, pad=5))
        else:
            if opp["statement"]:
                out.append(self.P(self.esc(opp["statement"]), "cell"))
            out += [self.opportunity(o) for o in opp["items"]]
        return out + [self.P(self.esc(opp["label"]), "smalli")]

    def opportunity(self, o):
        pairs = (("Hypothèse", o["thesis"]), ("Niveau de référence", o["reference"]),
                 ("Conditions", o["conditions"]), ("Risques", o["risks"]), ("Invalidation", o["invalidation"]),
                 ("Horizon", o["horizon_text"]))
        body = [self.P("<b>%s</b>" % self.esc(_dotted(o["asset"], o["move_label"], sep=" — ")), "cell")]
        body += [self.field(h, t) for h, t in pairs if t]
        if o["links"]:
            body.append(self.P(self.links(o["links"], prefix="Sources : "), "field"))
        return KeepTogether([Spacer(1, 3), self.stripe_box(body, VIOLET, CARD, W, pad=5)])

    def registers(self):
        data = [[self.P("<b>%s</b>" % self.esc(r["name"]), "cell"), self.P(self.esc(r["text"]), "cell")]
                for r in self.v["registers"]]
        return self.h2("Registres") + [self.grid(data, _widths(48, 134), header=False, pad=2.6)]

    def portfolio(self):
        p = self.v["portfolio"]
        out = self.h2("Portefeuille")
        if p["status"] == "inaccessible":
            return out + [self.stripe_box([
                self.P("<b>%s.</b>" % self.esc(p["message"]), "box"),
                self.P("Aucune connexion au compte n'a été tentée ; les anciennes positions ne sont pas utilisées. "
                       "Aucun ordre n'est passé.", "cell")], NAVY, CARD, W)]
        cur = p.get("base_currency", "USD")
        out.append(self.P(self.esc("NAV : %s %s · liquidités : %s %s · observé le %s · temps réel : %s" % (
            number(p["nav"], 2), cur, number(p["cash"], 2), cur, p["asof"],
            {True: "oui", False: "non"}.get(p.get("realtime"), "non déterminé"))), "body"))
        rows = [self.head_row(("Titre", "Quantité", "Valeur", "Poids NAV", "P&L jour / latent"))]
        for x in p["positions"]:
            rows.append([self.P(self.esc(str(x["ticker"])), "cellb"), self.P(self.esc(str(x["quantity"])), "cell"),
                         self.P(self.esc(number(x["market_value"], 2) + " " + x["currency"]), "cell"),
                         self.P(self.esc(number(x["weight_pct"], 2) + NB + "%"), "cell"),
                         self.P(self.esc(str(x.get("daily_pnl", "N/D")) + " / " + str(x.get("unrealized_pnl", "N/D"))),
                                "cell")])
        out += [self.grid(rows, _widths(36, 24, 44, 30, 48)), Spacer(1, 4)]
        for label, value in (("Écart de rapprochement", number(p["reconciliation_difference"], 2)),
                             ("Secteurs directs", self.weights(p["sector_weights_pct"])),
                             ("Devises des titres", self.weights(p["currency_weights_pct"]))):
            out.append(self.P("<b>%s :</b> %s" % (label, self.esc(value)), "cell"))
        return out

    @staticmethod
    def weights(mapping):
        return " · ".join("%s %s%s%%" % (k, number(v, 2), NB) for k, v in mapping.items()) or DASH

    def exposures(self):
        e = self.v["exposures"]
        out = [Spacer(1, 4), self.P("<b>Expositions calculées</b> (en % de la NAV, devise de base "
                                    + self.esc(e["base"]) + ")", "cell")]
        lines = (("Par devise", _pairs(e["by_currency"])), ("Par secteur", _pairs(e["by_sector"])),
                 ("Par classe d'actifs", _pairs(e["by_asset_class"])), ("5 premières lignes", _pairs(e["top5"])),
                 ("Concentration (HHI)", e["hhi"]), ("Sensibilité aux taux", e["rate_sensitivity"]),
                 ("Lignes non converties", ", ".join(e["unconverted"])))
        out += [self.item(self.font(self.esc(h + " :"), name=self.f.semibold) + " " + self.esc(t))
                for h, t in lines if t]
        out += [self.item(self.esc("Lien avec un scénario : " + x["ticker"] + " — " + x["risk"] + ", "
                                   + x["scenario"] + " (" + x["matched"] + ")")) for x in e["links"]]
        return out + [self.item(self.esc(w), AMB) for w in e["warnings"]]

    # ---------------------------------------------------------------- part 6: agenda, sources, limits
    def agenda(self):
        out = self.h2("Agenda")
        tl = self.v["timeline"]
        if tl:
            strip = Timeline(tl["days"], tl["items"], W, self.f, tl["outside"])
            out += [strip, Spacer(1, 4)]
            rest = strip.overflow()
            if rest:
                out += [self.P(self.esc("Autres rendez-vous : " + " · ".join(rest)), "small"), Spacer(1, 4)]
        return out + (self.events() if self.v["events"] else [])

    def events(self):
        data = []
        for e in self.v["events"]:
            badge = self.P(self.font(self.esc(e["day"] or DASH), NAVY, self.f.bold, 15) + "<br/>"
                           + self.font(self.esc(e["month"]), INK2, size=6.8), "badge")
            details = " · ".join(x for x in (self.esc(e["when"] or "Heure non publiée"), self.esc(e["impact"])) if x)
            body = self.P("<b>%s</b><br/>%s %s" % (self.esc(e["title"]), details, self.links(e["links"], prefix="")),
                          "cell")
            pill = (self.font(self.esc("● Heure vérifiée"), UP[0]) if e["when"]
                    else self.font(self.esc("● Heure à vérifier"), AMB_T))
            data.append([badge, body, self.P(pill, "cellb")])
        return [self.grid(data, _widths(16, 136, 30), header=False, extra=[
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)])]

    def provenance(self):
        data = [self.head_row(PROVENANCE_HEAD, "tcellh")]
        data += [self.provenance_row(r) for r in self.v["provenance"]]
        table = self.grid(data, _widths(20, 24, 26, 34, 46, 32), pad=2.2, extra=[("VALIGN", (0, 0), (-1, -1), "TOP")])
        table.splitInRow = 1
        notes = [self.item("<b>%s</b> : %s" % (self.esc(label), self.esc(text)), style="source")
                 for label, text in self.v["provenance_notes"]]
        if self.v["provenance_absent"]:
            notes = [self.P(self.esc(self.v["provenance_absent"]), "cell")] + notes
        tail = ([self.P("Base de comparaison et notes", "h3")] + notes) if notes else []
        return self.h2("Provenance des marchés", table=True) + [self.P(self.esc(PROVENANCE_NOTE), "smalli"), table] + tail

    def provenance_row(self, r):
        """Provenance of one market, never its level or change (those live in the tiles or the extended table)."""
        source = DASH
        if r["source"]:
            origin = r["origins"] if r["origins"] and r["origins"] != r["source"]["org"] else None
            source = self.link(r["source"]["url"], self.esc(r["source"]["label"])) + (
                "<br/>" + self.small("origine : " + origin) if origin else "")
        level, _, reasons = (r["confidence"] or "").partition(" — ")
        confidence = (self.font(self.esc(level), CONFIDENCE.get(level, (INK2, None))[0], self.f.semibold)
                      + ("<br/>" + self.small(reasons) if reasons else "")) if level else DASH
        return [self.P("<b>%s</b>" % self.esc(r["label"]), "pcell"), self.P(self.esc(r["type_text"] or DASH), "pcell"),
                self.P(self.observation(r), "pcell"), self.P(source, "pcell"),
                self.P(self.esc(r["verification"] or DASH), "pcell"), self.P(confidence, "pcell")]

    def small(self, text):
        return self.font(self.esc(text), INK2, size=6.1)

    def observation(self, r):
        """« 30/11 22h00 », its precision in small, then the collection time."""
        when, _, precision = (r["observed"] or "").partition(" · ")
        lines = [self.esc(when)] if when else []
        lines += [self.small(precision)] if precision else []
        lines += [self.small("collecte " + r["collected"])] if r["collected"] else []
        return "<br/>".join(lines) or DASH

    def sources(self):
        out = self.h2("Sources consultées")
        for group in self.v["sources"]:
            out.append(self.P(self.esc(group["group"]), "h3"))
            for s in group["items"]:
                org = "<b>%s</b>" % self.esc(s["org"])
                head = (org + " — " + self.link(s["url"], self.esc(s["title"])) if s["title"]
                        else self.link(s["url"], org))
                rest = _dotted("origine : " + s["origin"] if s["origin"] else None, s["published_text"],
                               s["retrieved_text"], s["read_mode_text"])
                head = self.font(self.esc("[%d] " % s["number"]), INK2) + head if s["number"] else head
                out.append(self.item(head + (self.font(self.esc(" · " + rest), INK2, size=6.8) if rest else ""),
                                     style="source"))
        return out

    def collection(self, title="Journal de collecte"):
        c = self.v["collection"]
        out = self.h2(title) + [self.P(self.esc(_dotted(c["pages_text"], c["counts_text"])), "cell")]
        if c.get("grouped"):
            for g in c["failure_groups"]:
                out.append(self.item("<b>%s (%d)</b> — %s" % (self.esc(g["status"]), g["count"],
                                                              self.esc(", ".join(g["sites"]))), AMB))
            out.append(self.P(self.esc("Sites seulement ; détail de chaque page dans market_intelligence.json (edition.collection.log)."), "source"))
            return out
        for fail in c["failures"]:
            at = " (" + fail["at"] + ")" if fail["at"] else ""
            url = self.link(fail["url"], self.esc(fail["url"])) if fail["url"] else DASH
            out.append(self.item("<b>%s</b> — %s%s%s" % (self.esc(fail["status"]), url, self.esc(at),
                                                        self.esc(" : " + fail["note"]) if fail["note"] else ""), AMB))
        return out

    def limits(self):
        return self.h2("Limites des données") + [self.item(self.esc(line), AMB) for line in self.v["limits"]]

    def calendar(self):
        """Edition timeline, two moments per row."""
        cells = [[self.P(self.esc(r["label"]), "tcellb"), self.P(self.esc(r["value"]), "tcell")]
                 for r in self.v["calendar"]]
        if len(cells) % 2:
            cells.append(["", ""])
        data = [cells[i] + cells[i + 1] for i in range(0, len(cells), 2)]
        return self.h2("Calendrier de l'édition") + [self.grid(data, _widths(33, 58, 33, 58), header=False, pad=2.2)]

    def warnings(self):
        return self.h2("Contrôles automatiques") + [self.item(self.esc(w), AMB) for w in self.v["warnings"]]

    # ---------------------------------------------------------------- assembly
    def methods(self):
        """{block name: method that renders it}."""
        return RENDER

    def blocks(self, part):
        out, done = [], set()
        for name in part["blocks"]:
            method = self.methods().get(name)
            if method and method not in done:
                done.add(method)
                out += getattr(self, method)()
        return out

    def dashboard(self):
        """Part 1 (page 1), without the space kept for the banner."""
        part = self.v["parts"][0]
        number = self.font(str(part["number"]), ACCENT) + self.esc(" ") if part["number"] else ""
        head = self.P(number + self.esc(part["title"]), "h1s")
        head.mi_section = part["title"]
        return [head] + self.blocks(part)

    def dashboard_height(self):
        return _height(self.dashboard())

    def part(self, part, part_break):
        head = self.P(self.font(str(part["number"]), ACCENT) + self.esc(" " + part["title"]), "h1")
        head.mi_section = part["title"]
        lead, rest = _split_lead(self.blocks(part))
        rule = HRFlowable(width="100%", thickness=0.6, color=LINE, spaceBefore=1, spaceAfter=6)
        return [CondPageBreak(part_break), KeepTogether([Spacer(1, 2), head, rule] + lead)] + rest

    def story(self, part_break=PART_BREAK_MM * mm):
        story = [Spacer(1, HEAD_SPACE)] + self.dashboard()
        if len(self.v["parts"]) > 1 and not self.v["degraded"]:         # a failed edition has one part
            story.append(PageBreak())
        for part in self.v["parts"][1:]:
            if any(name in self.methods() for name in part["blocks"]):
                story += self.part(part, min(part_break, FRAME_H - 1 * mm))
        return story


# Builder method of each block; blocks shown together share one method (rendered once).
RENDER = {
    "failure": "failure", "degraded": "degraded",
    "diagnostic": "diagnostic", "regime": "regime", "weather": "weather", "tile_rows": "tile_rows",
    "morning": "morning", "key_event": "outlook", "watchlist": "outlook", "sectors_watch": "sectors_watch",
    "releases": "releases", "headlines": "headlines", "macro": "macro", "upcoming": "upcoming",
    "summary": "summary", "bars": "bars", "markets_ext": "markets_ext", "coverage": "coverage", "derived": "derived",
    "alignment": "alignment", "comovements": "comovements", "readings": "readings", "technicals": "technicals",
    "scenarios": "scenarios", "cross_signal": "cross_signal", "learning": "learning",
    "sectors": "sectors", "opportunities": "opportunities", "registers": "registers", "portfolio": "portfolio",
    "exposures": "exposures",
    "timeline": "agenda", "events": "agenda", "provenance": "provenance", "sources": "sources",
    "collection": "collection", "limits": "limits", "calendar": "calendar", "production": "production",
    "warnings": "warnings",
}


def _builder(view, fonts, part_break=PART_BREAK_MM * mm):
    """Builder of the edition (that of the final layout from 0.6 on), denser when part 1 does not hold on page 1."""
    if view.get("layout") == "final":
        from .pdf_final import fitted               # imported here: pdf_final extends this module
        return fitted(view, fonts, part_break)
    builder = _Builder(view, fonts)
    return _Builder(view, fonts, dense=True) if builder.dashboard_height() > ROOM else builder


def build_story(view, fonts, part_break=PART_BREAK_MM * mm):
    """All flowables of one edition: part 1 on page 1 (denser when needed), then parts 2 to 6."""
    return _builder(view, fonts, part_break).story(part_break)


def dashboard_overflows(layout):
    """True when part 1 did not hold on page 1: the next part then starts after page 2 (in a degraded
    edition, where it may follow part 1 on the same page, ``render_pdf`` measures part 1 itself)."""
    starts = sorted(layout["sections"].values())
    return layout.get("overflow", False) or (len(starts) > 1 and starts[1] > 2)


# -------------------------------------------------------------------- banners
def _draw(c, fonts, x, y, text, font, size, color, max_width, align="left"):
    shown, used = fit_text(safe_text(text, fonts), font, size, max_width)
    c.setFillColor(color)
    c.setFont(font, used)
    {"left": c.drawString, "right": c.drawRightString}[align](x, y, shown)


def _footer(c, doc, fonts):
    pw, _ = doc.pagesize
    _draw(c, fonts, MARGIN, 8 * mm, DISCLAIMER, fonts.regular, 6.8, MUTED, W - 15 * mm)
    _draw(c, fonts, pw - MARGIN, 8 * mm, str(doc.page), fonts.regular, 6.8, MUTED, 12 * mm, "right")


def _fictive_tag(c, fonts, pw, ph):
    tag = safe_text(FICTIVE, fonts)
    tw = c.stringWidth(tag, fonts.bold, 8.5) + 6 * mm
    c.setFillColor(FICTIVE_BG)
    c.roundRect(pw - MARGIN - tw, ph - 17.5 * mm, tw, 7 * mm, 1.5 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont(fonts.bold, 8.5)
    c.drawCentredString(pw - MARGIN - tw / 2, ph - 15.2 * mm, tag)


def draw_first_page(c, doc, view, fonts):
    """Banner: title, day, honest timestamps (cutoff, collection, generation), period, safety line."""
    pw, ph = doc.pagesize
    f = fonts
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(0, ph - BANNER, pw, BANNER, stroke=0, fill=1)
    _draw(c, f, MARGIN, ph - 16 * mm, "MARKET INTELLIGENCE", f.bold, 23, colors.white, W - 40 * mm)
    _draw(c, f, MARGIN + c.stringWidth("MARKET INTELLIGENCE", f.bold, 23) + 4 * mm, ph - 16 * mm, "Newsletter",
          f.regular, 23, BANNER_TEXT, 50 * mm)
    _draw(c, f, MARGIN, ph - 23 * mm, view["title_date"] + " · heure de Paris", f.regular, 10.5, BANNER_TEXT,
          W - 45 * mm)
    # The timestamps own their line: never shortened, whatever the font or a collection across midnight.
    _draw(c, f, MARGIN, ph - 28.6 * mm, view["stamp"]["text"], f.semibold, 8.4, colors.white, W)
    if view["period_text"]:
        _draw(c, f, MARGIN, ph - 33.4 * mm, view["period_text"], f.regular, 7.6, BANNER_TEXT, W - 88 * mm)
    if view["stamp"]["produced"]:
        _draw(c, f, pw - MARGIN, ph - 23 * mm, view["stamp"]["produced"], f.regular, 7, BANNER_TEXT, 45 * mm,
              "right")
    _draw(c, f, pw - MARGIN, ph - 33.4 * mm, view["safety"], f.regular, 7, BANNER_TEXT, 85 * mm, "right")
    if view["synthetic"]:
        _fictive_tag(c, f, pw, ph)
    _footer(c, doc, f)
    c.restoreState()


def draw_later_page(c, doc, view, fonts):
    pw, ph = doc.pagesize
    f = fonts
    c.saveState()
    head = "MARKET INTELLIGENCE"
    _draw(c, f, MARGIN, ph - 9 * mm, head, f.bold, 7.5, NAVY, 40 * mm)
    x = MARGIN + c.stringWidth(head, f.bold, 7.5) + 1.5 * mm
    rest = "· " + view["title_date"] + " · données arrêtées à " + view["edition_hour"]
    _draw(c, f, x, ph - 9 * mm, rest, f.regular, 7.5, INK2, 95 * mm)
    if view["synthetic"]:
        x += c.stringWidth(safe_text(rest, f), f.regular, 7.5)
        _draw(c, f, x, ph - 9 * mm, " · " + FICTIVE, f.semibold, 7.5, FICTIVE_BG, 40 * mm)
    if view["degraded"]:
        _draw(c, f, pw - MARGIN, ph - 9 * mm, DEGRADED_TITLE, f.semibold, 7, AMB_T, 34 * mm, "right")
    c.setStrokeColor(LINE)
    c.setLineWidth(0.6)
    c.line(MARGIN, ph - 11 * mm, pw - MARGIN, ph - 11 * mm)
    _footer(c, doc, f)
    c.restoreState()


class _Doc(SimpleDocTemplate):
    """Records the page on which each part starts, and the share of each page its blocks fill."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sections, self.fills = {}, {}

    def afterFlowable(self, flowable):
        title = getattr(flowable, "mi_section", None)
        if title and title not in self.sections:
            self.sections[title] = self.page
        if self.frame is not None and flowable.__class__.__name__ not in ("PageBreak", "CondPageBreak"):
            self.fills[self.page] = 1 - (self.frame._y - self.frame._y1p) / FRAME_H


def make_doc(output, date_iso):
    """A4 document whose frame content starts at the 14 mm margin and is exactly ``W`` wide."""
    return _Doc(output if hasattr(output, "write") else str(output), pagesize=PAGE, leftMargin=MARGIN - FRAME_PAD, rightMargin=MARGIN - FRAME_PAD,
                topMargin=TOP, bottomMargin=BOTTOM, title="Market Intelligence — " + date_iso,
                author="Market Intelligence")


def render_pdf(report, output, fonts=None, cfg=None):
    """Write the PDF; returns ``{"pages": n, "sections": {part title: first page}, "overflow": part 1 of a
    degraded edition does not hold on page 1}``, sections in part order.
    ``cfg`` (labels, tolerances, ``[report] part_break_min_space_mm``) defaults to ``config.get_config()``."""
    fonts = fonts or register_fonts()
    cfg = get_config() if cfg is None else cfg
    view = build_view(report, cfg)
    part_break = (cfg.get("report") or {}).get("part_break_min_space_mm", PART_BREAK_MM) * mm
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc, builder = make_doc(path, view["date_iso"]), _builder(view, fonts, part_break)
    doc.build(builder.story(part_break),
              onFirstPage=lambda c, d: draw_first_page(c, d, view, fonts),
              onLaterPages=lambda c, d: draw_later_page(c, d, view, fonts))
    overflow = bool(view["degraded"] or view.get("layout") == "final") and builder.dashboard_height() > ROOM
    return {"pages": doc.page, "sections": dict(doc.sections), "overflow": overflow}
