"""A4 PDF renderer following the validated mockup; only accepts validated reports.

Page 1 « L'essentiel » (diagnostic, weather, 12 tiles, morning band, key event,
watchlist), then the seven sections. Every text coming from the snapshot is
escaped before any markup is added, then made safe for the chosen font.
"""
from __future__ import annotations

import re
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from .fmt import NB, number
from .fonts import register_fonts, safe_text
from .pdf_widgets import (
    ACCENT, AMB, AMB_BG, AMB_T, CARD, DOWN, FLAT, INK, INK2, LINE, MUTED, NAVY, TEAL, TONES, UP, VIOLET,
    Bars, Chips, Tiles, Timeline, fit_text,
)
from .view import build_view

H = colors.HexColor
PAGE = (210 * mm, 297 * mm)
MARGIN = 14 * mm
W = PAGE[0] - 2 * MARGIN
BANNER = 36 * mm
TOP, BOTTOM = 15 * mm, 14 * mm
FRAME_PAD = 6   # reportlab Frame default padding, in points; margins compensate for it
BANNER_TEXT = H("#c9d3e0")
FICTIVE_BG = H("#dc2626")
DIAG_BG = H("#eef3fa")

SAFETY = "Recherche web publique · aucune connexion IBKR · aucun ordre"
DISCLAIMER = "Document de recherche, pas un conseil en investissement · Sources publiques, horaires hétérogènes"
FICTIVE = "DONNÉES FICTIVES"
VIGILANCE = "Points de vigilance, pas des recommandations."
LEGEND = ("Les observations ne sont pas simultanées : chaque statut indique la nature et la date de la donnée. "
          "Gris : variation inférieure au seuil (actions 0,25 %, taux 2 pb, EUR/USD 0,20 %, "
          "or et pétrole 0,30 %).")
SECTIONS = ("Synthèse exécutive", "Tableau des marchés", "Analyse macroéconomique et financière",
            "Trois risques majeurs et scénarios", "Agenda : les rendez-vous qui comptent",
            "Sources consultées", "Impact sur le portefeuille IBKR")
ARROW = {1: "▲", -1: "▼", 0: "►"}


def _hex(color):
    return "#" + color.hexval()[2:]


def _styles(f):
    def s(name, font, size, lead=None, color=INK, **kw):
        return ParagraphStyle(name, fontName=font, fontSize=size, leading=lead or size * 1.38, textColor=color, **kw)
    return {
        "body": s("body", f.regular, 9.2, spaceAfter=5),
        "bodyi": s("bodyi", f.italic, 9.2, color=INK2, spaceAfter=5),
        "small": s("small", f.regular, 7.4, color=MUTED),
        "cell": s("cell", f.regular, 7.8, lead=10.2),
        "cellb": s("cellb", f.semibold, 7.8, lead=10.2),
        "cellh": s("cellh", f.semibold, 7.6, lead=10, color=colors.white),
        "label": s("label", f.semibold, 7.6, color=MUTED, spaceBefore=7, spaceAfter=3, keepWithNext=1),
        "h1": s("h1", f.bold, 14.5, lead=19, color=NAVY, spaceBefore=4, spaceAfter=2),
        "h2": s("h2", f.semibold, 10.5, lead=14, color=ACCENT, spaceBefore=7, spaceAfter=3, keepWithNext=1),
        "box": s("box", f.regular, 9.6, lead=13.6),
        "boxt": s("boxt", f.semibold, 10.5, color=NAVY, spaceAfter=3),
        "key": s("key", f.semibold, 11.5, lead=15),
        "badge": s("badge", f.regular, 7.8, lead=10.2, alignment=1, autoLeading="max"),
    }


class _Builder:
    """Builds the flowables of one edition for one font set."""

    def __init__(self, view, fonts):
        self.v, self.f, self.st = view, fonts, _styles(fonts)

    # ---------------------------------------------------------------- texte
    def esc(self, text):
        return safe_text(escape(text or "", quote=False), self.f)

    def rich(self, text):
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", self.esc(text))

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

    def links(self, links, prefix="  Sources : "):
        if not links:
            return ""
        parts = " · ".join(self.link(x["url"], self.esc(x["org"])) for x in links)
        return self.font(self.esc(prefix) + parts, MUTED, size=7.2)

    def arrow(self, direction):
        return safe_text(ARROW[direction], self.f) if direction in ARROW else ""

    def P(self, markup, style="body"):
        return Paragraph(markup, self.st[style] if isinstance(style, str) else style)

    def label(self, text):
        return self.P(self.esc(text.upper()), "label")

    def section(self, n, title):
        p = self.P(self.font(str(n), ACCENT) + self.esc(" " + title), "h1")
        p.mi_section = title
        return [Spacer(1, 4), p, HRFlowable(width="100%", thickness=0.6, color=LINE, spaceBefore=1, spaceAfter=6)]

    def claim(self, block):
        kind = block["kind"]
        head = ""
        if kind == "interpretation":
            head = self.font("LECTURE ATTRIBUÉE", TEAL, self.f.semibold, 7) + "  "
        elif kind == "hypothesis":
            head = self.font("HYPOTHÈSE", VIOLET, self.f.semibold, 7) + "  "
        elif block.get("theme"):
            head = "<b>%s.</b> " % self.esc(block["theme"].rstrip("."))
        body = head + self.rich(block["text"]) + self.links(block.get("links"))
        return self.P(body, "bodyi" if kind == "hypothesis" else "body")

    # ---------------------------------------------------------------- boîtes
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

    def grid(self, data, widths, header=True, extra=()):
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
        style = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3.2),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2), ("LINEBELOW", (0, 0), (-1, -1), 0.35, LINE),
                 ("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, CARD])]
        if header:
            style.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
        t.setStyle(TableStyle(style + list(extra)))
        return t

    # ---------------------------------------------------------------- page 1
    def page_one(self):
        v, f = self.v, self.f
        story = [Spacer(1, BANNER - TOP + 4 * mm)]
        if v["diagnostic"]:
            diag = [self.P("Diagnostic du matin", "boxt"),
                    self.P(self.rich(v["diagnostic"]["text"]) + self.links(v["diagnostic"]["links"]), "box")]
            story.append(self.stripe_box(diag, ACCENT, DIAG_BG, W))
        if v["weather"]:
            story += [self.label("Météo des marchés"), Chips(v["weather"], W, f)]
        story += [self.label("Les 12 marchés suivis"), Tiles(v["tiles"], W, f)]
        if v["morning"]:
            orgs = ", ".join(x["org"] for x in v["morning_links"])
            story += [self.label("Ce matin avant 8h" + (" (" + orgs + ")" if orgs else "")),
                      Chips(v["morning"], W, f, height=14.5 * mm)]
        key, watch = self.key_event(), self.watchlist()
        if key or watch:
            story.append(Spacer(1, 8))
        if key and watch:
            duo = Table([[self.stripe_box(key, AMB, AMB_BG, 98 * mm), watch]], colWidths=[100 * mm, W - 100 * mm])
            duo.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 2 * mm), ("LEFTPADDING", (1, 0), (1, 0), 4 * mm),
                ("TOPPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (1, 0), (1, 0), 0)]))
            story.append(duo)
        elif key:
            story.append(self.stripe_box(key, AMB, AMB_BG, W))
        elif watch:
            story += watch
        story.append(PageBreak())
        return story

    def key_event(self):
        ke = self.v["key_event"]
        if not ke:
            return None
        sb = self.f.semibold
        day, _, hour = ke["when"].partition(" · ")
        if hour == "heure à vérifier":
            hour_markup = self.font(self.esc("● heure à vérifier"), AMB_T)
        else:
            hour_markup = self.esc(hour)
        return [
            self.P(self.font(self.esc(ke["heading"].upper()), AMB_T, sb, 7.6), "cell"),
            Spacer(1, 3),
            self.P(self.esc(ke["title"]), "key"),
            Spacer(1, 2),
            self.P(self.font("Quand :", name=sb) + " " + self.esc(day) + " · " + hour_markup, "cell"),
            self.P(self.font("Pourquoi :", name=sb) + " " + self.rich(ke["why"]), "cell"),
            self.P(self.font("À regarder :", name=sb) + " <i>" + self.rich(ke["watch"]) + "</i> "
                   + self.font("(hypothèse)", VIOLET, size=6.8), "cell"),
            self.P(self.links(ke["links"]), "cell") if ke["links"] else Spacer(1, 0),
        ]

    def watchlist(self):
        rows = self.v["watchlist"]
        if not rows:
            return None
        sb = self.f.semibold
        data = []
        for w in rows:
            text_c = TONES[w["direction"]][0]
            move = self.font(self.arrow(w["direction"]) + " " + self.esc(w["move"]), text_c, sb)
            data.append([self.P("<b>%s</b>" % self.esc(w["name"]), "cell"), self.P(move, "cell"),
                         self.P(self.esc(w["reason"]), "cell")])
        table = Table(data, colWidths=[27 * mm, 19 * mm, 32 * mm])
        table.setStyle(TableStyle([
            ("LINEBELOW", (0, 0), (-1, -2), 0.35, LINE), ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        note = self.links(self.v["watch_links"], prefix="Sources : ")
        return [self.P(self.font(self.esc("VALEURS À SUIVRE AUJOURD'HUI"), NAVY, sb, 7.6), "cell"),
                Spacer(1, 3), table, Spacer(1, 3),
                self.P((note + " " if note else "") + self.esc(VIGILANCE), "small")]

    # ---------------------------------------------------------------- sections
    def synthesis(self, n):
        return self.section(n, SECTIONS[0]) + [self.claim(b) for b in self.v["summary"]]

    def markets(self, n):
        v, f = self.v, self.f
        story = self.section(n, SECTIONS[1])
        pct = Bars("Variation du jour, en %", v["bars_pct"], 104 * mm, "%", 2, f) if v["bars_pct"] else None
        pb = (Bars("Taux : variation en points de base", v["bars_pb"], 74 * mm, "pb", 0, f, label_w=24 * mm)
              if v["bars_pb"] else None)
        if pct and pb:
            charts = Table([[pct, pb]], colWidths=[107 * mm, 75 * mm])
            charts.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            story += [KeepTogether([charts]), Spacer(1, 6)]
        elif pct or pb:
            story += [pct or pb, Spacer(1, 6)]
        head = [self.P(h, "cellh") for h in ("Instrument", "Niveau", "Variation", "Statut / observation", "Source")]
        data = [head]
        for t in v["tiles"]:
            level = self.esc(t["value_text"] + (NB + t["unit"] if t["unit"] and t["value_text"] != "Indisponible" else ""))
            data.append([self.P("<b>%s</b>" % self.esc(t["label"]), "cell"), self.P(level, "cell"),
                         self.P(self.variation(t), "cell"), self.P(self.esc(t["status_text"]), "cell"),
                         self.P(self.link(t["source"]["url"], self.esc(t["source"]["org"])) if t["source"] else "–",
                                "cell")])
        story += [self.grid(data, [31 * mm, 26 * mm, 43 * mm, 44 * mm, 38 * mm]), Spacer(1, 3),
                  self.P(self.esc(LEGEND), "small")]
        if v["notes"]:
            story.append(self.label("À savoir sur ces chiffres"))
            for name, text in v["notes"]:
                story.append(self.P(self.font(self.esc("●"), AMB) + " <b>%s</b> : %s"
                                    % (self.esc(name), self.rich(text)), "cell"))
        return story

    def variation(self, tile):
        d, text = tile["direction"], tile["change_text"]
        if not text:
            return self.font("–", MUTED)
        if d is None:
            return self.font(self.esc(text), INK2)
        markup = self.font(self.arrow(d) + " " + self.esc(text), TONES[d][0], self.f.semibold)
        if tile["abs_text"]:
            markup += " " + self.font("(" + self.esc(tile["abs_text"]) + ")", INK2, size=7)
        return markup

    def analysis(self, n):
        story = self.section(n, SECTIONS[2])
        k = 0
        for group in self.v["macro"]:
            if group["title"]:
                k += 1
                story.append(self.P("%d.%d  %s" % (n, k, self.esc(group["title"])), "h2"))
            story += [self.claim(b) for b in group["blocks"]]
        return story

    def risks(self, n):
        sb, bold = self.f.semibold, self.f.bold
        story = self.section(n, SECTIONS[3])
        for i, r in enumerate(self.v["risks"], 1):
            head = (self.font(str(i), ACCENT, bold, 11) + self.esc(" ")
                    + self.font(self.esc(r["title"]), name=sb, size=10.2))
            if r["trigger"]:
                head += self.font(self.esc(" Déclencheurs : " + r["trigger"]), INK2, size=7.4)
            bad = self.P(self.font(self.arrow(-1) + " Scénario défavorable", DOWN[0], sb) + "<br/>"
                         + self.esc(r["downside"]), "cell")
            good = self.P(self.font(self.arrow(1) + " Scénario de détente", UP[0], sb) + "<br/>"
                          + self.esc(r["upside"]), "cell")
            rows = [[self.P(head, "cell"), ""], [bad, good]]
            style = [("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (1, 0), CARD),
                     ("BACKGROUND", (0, 1), (0, 1), DOWN[2]), ("BACKGROUND", (1, 1), (1, 1), UP[2]),
                     ("BOX", (0, 0), (-1, -1), 0.6, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                     ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                     ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7)]
            if r["invalidation"]:
                rows.append([self.P(self.font("Ce qui changerait la lecture :", INK2, sb) + " "
                                    + self.esc(r["invalidation"]), "cell"), ""])
                style += [("SPAN", (0, 2), (1, 2)), ("BACKGROUND", (0, 2), (1, 2), colors.white)]
            card = Table(rows, colWidths=[W / 2, W / 2])
            card.setStyle(TableStyle(style))
            story += [KeepTogether([card]), Spacer(1, 6)]
        if self.v["cross_signal"]:
            story.append(self.claim({"kind": "hypothesis", "links": [],
                                     "text": "**Signal transversal à surveiller :** " + self.v["cross_signal"]}))
        return story

    def agenda(self, n):
        v, sb = self.v, self.f.semibold
        story = self.section(n, SECTIONS[4])
        tl = v["timeline"]
        if tl:
            story += [Timeline(tl["days"], tl["items"], W, self.f, tl["outside"]), Spacer(1, 4)]
        data = []
        for e in v["events"]:
            badge = self.P(self.font(self.esc(e["day"] or "–"), NAVY, self.f.bold, 15) + "<br/>"
                           + self.font(self.esc(e["month"]), INK2, size=6.8), "badge")
            details = " · ".join(x for x in (self.esc(e["when"] or "Heure non publiée"), self.esc(e["impact"])) if x)
            body = self.P("<b>%s</b><br/>%s %s" % (self.esc(e["title"]), details,
                                                   self.links(e["links"], prefix="")), "cell")
            pill = (self.font(self.esc("● Heure vérifiée"), UP[0]) if e["when"]
                    else self.font(self.esc("● Heure à vérifier"), AMB_T))
            data.append([badge, body, self.P(pill, "cellb")])
        story.append(self.grid(data, [16 * mm, 136 * mm, 30 * mm], header=False, extra=[
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        return story

    def sources(self, n):
        story = self.section(n, SECTIONS[5])
        for group in self.v["sources"]:
            story.append(self.P("<b>%s</b>" % self.esc(group["group"]), "cellb"))
            for s in group["items"]:
                org = "<b>%s</b>" % self.esc(s["org"])
                entry = (org + " — " + self.link(s["url"], self.esc(s["title"])) if s["title"]
                         else self.link(s["url"], org))
                story.append(self.P(self.font(self.esc("●"), MUTED) + " " + entry, "cell"))
            story.append(Spacer(1, 4))
        return story

    def portfolio(self, n):
        p = self.v["portfolio"]
        story = self.section(n, SECTIONS[6])
        if p["status"] == "inaccessible":
            story.append(self.stripe_box([
                self.P("<b>%s.</b>" % self.esc(p["message"]), "box"),
                self.P("Aucune connexion au compte n'a été tentée ; les anciennes positions ne sont pas utilisées. "
                       "Aucun ordre n'est passé.", "cell")], NAVY, CARD, W))
            return story
        cur = p.get("base_currency", "USD")
        story.append(self.P(self.esc("NAV : %s %s · liquidités : %s %s · observé le %s · temps réel : %s" % (
            number(p["nav"], 2), cur, number(p["cash"], 2), cur, p["asof"],
            {True: "oui", False: "non"}.get(p.get("realtime"), "non déterminé"))), "body"))
        head = [self.P(h, "cellh") for h in ("Titre", "Quantité", "Valeur", "Poids NAV", "P&amp;L jour / latent")]
        rows = [head]
        for x in p["positions"]:
            rows.append([self.P(self.esc(str(x["ticker"])), "cellb"), self.P(self.esc(str(x["quantity"])), "cell"),
                         self.P(self.esc(number(x["market_value"], 2) + " " + x["currency"]), "cell"),
                         self.P(self.esc(number(x["weight_pct"], 2) + NB + "%"), "cell"),
                         self.P(self.esc(str(x.get("daily_pnl", "N/D")) + " / " + str(x.get("unrealized_pnl", "N/D"))),
                                "cell")])
        story.append(self.grid(rows, [36 * mm, 24 * mm, 44 * mm, 30 * mm, 48 * mm]))
        story.append(Spacer(1, 4))
        for label, value in (("Écart de rapprochement", number(p["reconciliation_difference"], 2)),
                             ("Secteurs directs", self.weights(p["sector_weights_pct"])),
                             ("Devises des titres", self.weights(p["currency_weights_pct"]))):
            story.append(self.P("<b>%s :</b> %s" % (label, self.esc(value)), "cell"))
        return story

    @staticmethod
    def weights(mapping):
        return " · ".join("%s %s%s%%" % (k, number(v, 2), NB) for k, v in mapping.items()) or "–"

    def controls(self):
        if not self.v["warnings"]:
            return []
        story = [Spacer(1, 6), self.P("Contrôles automatiques", "h2")]
        story += [self.P(self.font(self.esc("●"), AMB) + " " + self.esc(w), "cell") for w in self.v["warnings"]]
        return story

    def story(self):
        story = self.page_one()
        n = 0
        for part in (self.synthesis, self.markets, self.analysis, self.risks, self.agenda, self.sources,
                     self.portfolio):
            n += 1
            items = part(n)
            first = items[3:4]
            if first and isinstance(first[0], KeepTogether):   # un KeepTogether imbriqué force un saut de page
                first = list(first[0]._content)
            story += [KeepTogether(items[:3] + first)] + items[4:]   # titre, filet et premier bloc ensemble
        return story + self.controls()


def build_story(view, fonts):
    """All flowables of one edition (page 1, the seven sections, automatic checks)."""
    return _Builder(view, fonts).story()


# -------------------------------------------------------------------- bandeaux
def _draw(c, fonts, x, y, text, font, size, color, max_width, align="left"):
    shown, used = fit_text(safe_text(text, fonts), font, size, max_width)
    c.setFillColor(color)
    c.setFont(font, used)
    {"left": c.drawString, "right": c.drawRightString}[align](x, y, shown)


def _footer(c, doc, fonts):
    pw, _ = doc.pagesize
    _draw(c, fonts, MARGIN, 8 * mm, DISCLAIMER, fonts.regular, 6.8, MUTED, W - 15 * mm)
    _draw(c, fonts, pw - MARGIN, 8 * mm, str(doc.page), fonts.regular, 6.8, MUTED, 12 * mm, "right")


def draw_first_page(c, doc, view, fonts):
    pw, ph = doc.pagesize
    f = fonts
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(0, ph - BANNER, pw, BANNER, stroke=0, fill=1)
    _draw(c, f, MARGIN, ph - 16 * mm, "MARKET INTELLIGENCE", f.bold, 23, colors.white, W - 40 * mm)
    edition = view["title_date"] + " · édition de " + view["edition_hour"] + ", heure de Paris"
    _draw(c, f, MARGIN, ph - 23 * mm, edition, f.regular, 10.5, BANNER_TEXT, W - 45 * mm)
    if view["period_text"]:
        _draw(c, f, MARGIN, ph - 29 * mm, view["period_text"], f.regular, 8.2, BANNER_TEXT, W - 90 * mm)
    if view["produced_text"]:
        _draw(c, f, pw - MARGIN, ph - 23 * mm, view["produced_text"], f.regular, 7, BANNER_TEXT, 40 * mm, "right")
    _draw(c, f, pw - MARGIN, ph - 29 * mm, SAFETY, f.regular, 7, BANNER_TEXT, 85 * mm, "right")
    if view["synthetic"]:
        tag = safe_text(FICTIVE, f)
        tw = c.stringWidth(tag, f.bold, 8.5) + 6 * mm
        c.setFillColor(FICTIVE_BG)
        c.roundRect(pw - MARGIN - tw, ph - 17.5 * mm, tw, 7 * mm, 1.5 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont(f.bold, 8.5)
        c.drawCentredString(pw - MARGIN - tw / 2, ph - 15.2 * mm, tag)
    _footer(c, doc, f)
    c.restoreState()


def draw_later_page(c, doc, view, fonts):
    pw, ph = doc.pagesize
    f = fonts
    c.saveState()
    head = "MARKET INTELLIGENCE"
    _draw(c, f, MARGIN, ph - 9 * mm, head, f.bold, 7.5, NAVY, 40 * mm)
    x = MARGIN + c.stringWidth(head, f.bold, 7.5) + 1.5 * mm
    rest = "· " + view["title_date"] + " · " + view["edition_hour"] + " Paris"
    _draw(c, f, x, ph - 9 * mm, rest, f.regular, 7.5, INK2, 80 * mm)
    if view["synthetic"]:
        x += c.stringWidth(safe_text(rest, f), f.regular, 7.5)
        _draw(c, f, x, ph - 9 * mm, " · " + FICTIVE, f.semibold, 7.5, FICTIVE_BG, 40 * mm)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.6)
    c.line(MARGIN, ph - 11 * mm, pw - MARGIN, ph - 11 * mm)
    _footer(c, doc, f)
    c.restoreState()


class _Doc(SimpleDocTemplate):
    """Records the page on which each numbered section starts."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.sections = {}

    def afterFlowable(self, flowable):
        title = getattr(flowable, "mi_section", None)
        if title and title not in self.sections:
            self.sections[title] = self.page


def make_doc(output, date_iso):
    """A4 document whose frame content starts at the 14 mm margin and is exactly ``W`` wide."""
    return _Doc(str(output), pagesize=PAGE, leftMargin=MARGIN - FRAME_PAD, rightMargin=MARGIN - FRAME_PAD,
                topMargin=TOP, bottomMargin=BOTTOM, title="Market Intelligence — " + date_iso,
                author="Market Intelligence")


def render_pdf(report, output, fonts=None):
    """Write the PDF; returns ``{"pages": n, "sections": {title: first page}}``."""
    fonts = fonts or register_fonts()
    view = build_view(report)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = make_doc(path, view["date_iso"])
    doc.build(build_story(view, fonts),
              onFirstPage=lambda c, d: draw_first_page(c, d, view, fonts),
              onLaterPages=lambda c, d: draw_later_page(c, d, view, fonts))
    return {"pages": doc.page, "sections": dict(doc.sections)}
