"""PDF blocks of the computed data (schema 0.6), part 3 of the final edition: curves, markets table, rotation, styles,
breadth, movers, technicals, volatility, correlations, co-movements.

Mixin of ``pdf_final.FinalBuilder``, which gives the layout helpers (``titled``, ``table``, ``note``, ``heat_cells``…).
"""
from __future__ import annotations

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Spacer, Table, TableStyle

from .fmt import NB
from .pdf import DASH, W, _dotted
from .pdf_base import AMB, FALL, H, INK2, LINE, MUTED, NAVY, RISE, TEAL, TONES
from .pdf_charts import CurvePanel, Heatmap, Sparkline, SplitBar
from .view_quant import COLUMNS, QUADRANT_NOTE, ROTATION_COLUMNS, TECHNICAL_NOTE

QUADRANT_TONES = {"up": RISE, "good": TEAL, "warn": AMB, "down": FALL}
TREND = {1: "▲", -1: "▼", 0: "=", None: "–"}
GROUP_BG = H("#eef2f7")
CURVES_NOTE = ("Rendements souverains par échéance, en % (échelle des échéances logarithmique) ; niveaux des marchés "
               "suivis : tuiles de la partie 1.")
BREADTH_NOTE = ("Barre : part des valeurs en hausse (vert), stables (gris), en baisse (rouge). > MM 50, > MM 200 : part "
                "au-dessus de la moyenne mobile. Équip., médiane : variation du jour équipondérée, médiane. Valeurs : "
                "suivies / membres.")
CORRELATION_NOTE = "Bleu : évoluent ensemble ; orange : en sens opposé. Corrélation observée, pas une causalité."


class QuantBlocks:
    """Blocks of part 3; the summary and the readings, written, sit among them."""

    def summary(self):
        return self.titled("Mouvements du jour", self.legend("summary") + [self.claim(b) for b in self.v["summary"]])

    def curves(self):
        c, body = self.v["curves"], []
        if c["panels"]:
            width = (W - 4 * mm) / 2
            panels = [CurvePanel(p, width, self.f) for p in c["panels"]] + [""] * (2 - len(c["panels"]))
            body.append(KeepTogether([self.columns(panels, [width + 2 * mm, width + 2 * mm])] + self.note(
                CURVES_NOTE)))
        if c["rows"]:
            half = (len(c["rows"]) + 1) // 2
            body.append(KeepTogether([self.columns([self.curve_rows(c["rows"][:half]), "",
                                                    self.curve_rows(c["rows"][half:])],
                                                   [89.5 * mm, 3 * mm, 89.5 * mm])]
                                     + self.note(c["missing"])))
        else:
            body += self.note(c["missing"])
        return self.titled("Courbes de taux, pentes et écarts", body)

    def curve_rows(self, rows):
        if not rows:
            return ""
        data, extra = [], [("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        for n, r in enumerate(rows, 1):
            cells, commands = self.heat_cells(r["cells"], n, 2)
            data.append([self.P(self.esc(r["label"]), "pcell"), self.P("<b>%s</b>" % self.esc(r["value"]), "num")]
                        + cells)
            extra += commands
        return self.table(("Pente ou écart", "Niveau", "1 j", "1 sem.", "1 mois"), data, (36, 13.5, 12.5, 13.5, 14),
                          (1, 2, 3, 4), extra)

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
            extra += [("SPAN", (0, n), (-1, n)), ("BACKGROUND", (0, n), (-1, n), GROUP_BG),
                      ("TOPPADDING", (0, n), (-1, n), 0.8),
                      ("BOTTOMPADDING", (0, n), (-1, n), 0.8),
                      ("NOSPLIT", (0, n), (-1, n + min(3, len(group["rows"]))))]
            for r in group["rows"]:
                cells, commands = self.heat_cells([r["cells"][key] for key, _h in COLUMNS], len(rows) + 1, 3)
                extra += commands
                rows.append(self.market_row(r) + cells)
        head = ("Marché", "Niveau", "Séance") + tuple(h for _k, h in COLUMNS)
        reasons = "Non calculés : " + " ; ".join(m["reasons"]) + "." if m["reasons"] else None
        return self.titled("Marchés", [self.table(
            head, rows, (45, 26, 15, 19, 18, 18, 18, 23), (1, 2, 3, 4, 5, 6, 7),
            [("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white])] + extra, pad=1.25, first_rows=4,
            notes=(m["note"], reasons, m["block_note"]))])

    def market_row(self, r):
        label = "<b>%s</b>" % self.esc(r["label"]) if r["core"] else self.esc(r["label"])
        if r["contract"]:
            label += " " + self.font(self.esc(r["contract"]), MUTED, size=6.2)
        level = self.font(self.esc("page 1"), MUTED, size=6.4) if r["core"] else self.esc(r["level"] or DASH)
        return [self.P(label, "tcell"), self.P(level, "num"),
                self.P(self.font(self.esc(r["observed"] or ""), MUTED, size=6.4), "num")]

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
                rows.append(self.sector_row(group["index"], "<i>%s</i>", cells)
                            + [self.P(self.font(self.esc("référence"), MUTED), "tcell")])
            head = ("Secteur", "60 séances") + tuple(h for _k, h, _z, _d in ROTATION_COLUMNS) + ("Quadrant",)
            named = None if group["index"] or not group["benchmark"] else "référence " + group["benchmark"]
            title = _dotted(group["title"], group["asof"] and "au " + group["asof"], named)
            notes = (group["note"],) + ((QUADRANT_NOTE, self.v["block_notes"]["rotation"]) if group is last else ())
            out += self.titled(title, [self.table(head, rows, (36, 20, 15, 14, 15, 16, 15, 16, 16, 19),
                                                  tuple(range(2, 9)), extra, pad=1.3,
                                                  notes=notes)], "h3")
        return self.titled("Rotation sectorielle", out)

    def sector_row(self, r, shape, cells):
        return [self.P(shape % self.esc(r["label"]), "tcell"),
                Sparkline(r["spark"], 17 * mm) if r["spark"] else ""] + cells

    def quadrant(self, r):
        if not r["quadrant"]:
            return self.P(self.font(DASH, MUTED), "tcell")
        return self.P(self.font(self.esc("●"), QUADRANT_TONES[r["tone"]]) + NB + self.esc(r["quadrant"]), "tcell")

    def styles(self):
        rows, extra = [], []
        for n, r in enumerate(self.v["styles"], 1):
            cells, commands = self.heat_cells(r["cells"], n, 2)
            extra += commands
            rows.append([self.P("<b>%s</b>" % self.esc(r["label"]), "tcell"),
                         self.P(self.font(self.esc(r["codes"]), MUTED), "tcell")] + cells)
        return self.titled("Styles (écart de performance)",
                           [self.table(("Comparaison", "Séries", "1 j", "5 j", "1 mois"), rows,
                                                                        (72, 38, 24, 24, 24), (2, 3, 4), extra,
                                                                        notes=(self.v["block_notes"]["styles"],))])

    def breadth(self):
        rows, extra = [], []
        for n, r in enumerate(self.v["breadth"], 1):
            cells, commands = self.heat_cells([r["equal"], r["median"]], n, 6)
            extra += commands
            name = "<b>%s</b>" % self.esc(r["index"]) + (" " + self.font(self.esc(r["asof"]), MUTED, size=6.4) if r["asof"] else "")
            rows.append([self.P(name, "tcell"), self.num(r["counts"]),
                         SplitBar(r["shares"], 20.5 * mm) if r["shares"] else "", self.num(r["ma50"]),
                         self.num(r["ma200"]),
                         self.num(r["extremes"])] + cells + [self.num(r["coverage"])])
        head = ("Indice", "Hausses / baisses", "", "> MM 50", "> MM 200", "Hauts / bas 52" + NB + "s.", "Équip.",
                "Médiane", "Valeurs")
        return self.titled("Largeur de marché", [self.table(
            head, rows, (33, 26, 24, 16, 18, 20, 14, 15, 16), (1, 3, 4, 5, 6, 7, 8), extra,
            notes=(BREADTH_NOTE, self.v["block_notes"]["breadth"]))])

    def movers(self):
        out, last = [], self.v["movers"][-1]
        for group in self.v["movers"]:
            size = max(len(group["up"]), len(group["down"]))
            rows = []
            for n in range(size):
                rows.append(self.mover(group["up"], n) + self.mover(group["down"], n))
            head = ("Plus fortes hausses", "1 j", "Volume", "Plus fortes baisses", "1 j", "Volume")
            title = _dotted(group["universe"], group["asof"] and "séance du " + group["asof"])
            notes = (self.v["movers_note"], self.v["block_notes"]["movers"]) if group is last else ()
            out += self.titled(title, [self.table(head, rows, (58, 17, 16, 58, 17, 16), (1, 2, 4, 5), pad=1.3,
                                                  notes=notes)], "h3")
        return self.titled("Plus fortes variations", out)

    def mover(self, rows, n):
        if n >= len(rows):
            return ["", "", ""]
        r = rows[n]
        text = "<b>%s</b>" % self.esc(r["name"])
        text += " " + self.font(self.esc(r["sector"]), INK2, size=6.4) if r["sector"] else ""
        if r["reason"]:
            text += "<br/>" + self.font(self.esc(r["reason"]) + " " + self.refs(r["links"]), INK2, size=6.4)
        return [self.P(text, "tcell"), self.P(self.font(self.esc(r["change"]["text"]), name=self.f.semibold), "num"),
                self.num(r["volume"])]

    def ideas(self):
        """Per universe: a table of the new ideas with their levels, then their follow-up and the record of the rule."""
        out, last = [], self.v["ideas"][-1]
        head = ("Valeur", "5 séances", "Volume", "Dernier cours", "Avant la baisse", "Invalidée sous")
        for group in self.v["ideas"]:
            rows = [[self.idea(r)] + [self.num(text) for text in (r["fall"]["text"], r["volume"], r["reference"], r["before"],
                                                                 r["invalid"])] for r in group["new"]]
            body = [self.table(head, rows, (84, 18, 14, 22, 23, 21), (1, 2, 3, 4, 5), pad=1.3)] if rows else []
            body += [self.P(self.rich(line), "line") for line in group["lines"]]
            body += self.note(self.v["ideas_note"], self.v["block_notes"]["ideas"]) if group is last else []
            out += self.titled(group["title"], body, "h3")
        return self.titled("Trading ideas", out)

    def idea(self, r):
        text = "<b>%s</b> " % self.esc(r["name"]) + self.font(self.esc(_dotted(r["ticker"], r["sector"])), INK2, size=6.4)
        if r["reason"]:
            text += "<br/>" + self.font(self.esc(r["reason"]) + " " + self.refs(r["links"]), INK2, size=6.4)
        if r["results"]:
            text += "<br/>" + self.font(self.esc("résultats le " + r["results"]), AMB, size=6.4)
        return self.P(text, "tcell")

    def technicals(self):
        tech, body = self.v["technicals"], []
        if tech["rows"]:
            rows, extra = [], []
            for n, r in enumerate(tech["rows"], 1):
                cells, commands = self.heat_cells([r["momentum"]], n, 7)
                extra += commands
                rows.append([self.P("<b>%s</b>" % self.esc(r["label"]), "tcell")]
                            + [self.trend(d) for d in r["trend"]]
                            + [self.num(r["rsi"]), self.trend(r["macd"]), self.num(r["hv20"])] + cells
                            + [self.num(r["band"])])
            head = ("Instrument", "MM 20", "MM 50", "MM 200", "RSI 14", "MACD", "Vol. 20 j", "Mom. 20 j",
                    "Bas – haut 20 j")
            body.append(self.table(head, rows, (38, 15, 15, 16, 15, 14, 18, 18, 33), (1, 2, 3, 4, 5, 6, 7, 8), extra,
                                   pad=1.2,
                                   notes=(TECHNICAL_NOTE, tech["short"], tech["note"])))
        else:
            body += self.note(tech["short"], tech["note"])
        return self.titled("Indicateurs techniques", body)

    def trend(self, direction):
        return self.P(self.font(self.esc(TREND[direction]), TONES[direction][0] if direction is not None else MUTED),
                      "num")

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
            rows = [[self.P(self.esc(r["label"]), "tcell"), self.num(r["vol20"]), self.num(r["vol60"])]
                    for r in vol["realised"]]
            out += [Spacer(1, 3), self.table(("Volatilité réalisée", "20 j", "60 j"), rows, (32, 15, 15), (1, 2))]
        return out + self.note(vol["note"])

    def correlation_cell(self, corr):
        n = " (n = %d)" % corr["n"] if corr["n"] is not None else ""
        out = [self.P(self.esc("Corrélation des variations quotidiennes sur %d séances%s" % (corr["window"], n)),
                      "tcellb"),
               Heatmap(corr["labels"], corr["matrix"], 112 * mm, self.f)]
        return out + self.note(CORRELATION_NOTE, corr["changes"],
                               corr["note"])

    def comovements(self):
        out = []
        for c in self.v["comovements"]:
            parts = ["concordance " + c["match_text"], "observé : " + c["observed_text"],
                     "concomitance " + c["concomitance_text"], c["statistics_text"]]
            others = " Autres explications possibles : " + " ; ".join(c["alternatives"]) + "." if c["alternatives"] else ""
            out.append(self.item("<b>%s</b> : %s. <i>%s</i>" % (self.esc(c["name"]), self.esc(" · ".join(parts)),
                                                               self.esc((c["substitutes"] + " " if c["substitutes"]
                                                                         else "") + others.strip())), NAVY, "line"))
        out += [self.item(self.esc(self.v["comovements_blind"]), MUTED,
                          "line")] if self.v["comovements_blind"] else []
        tail = self.note(self.v["comovements"][0]["note"]) if self.v["comovements"] else []
        return self.titled("Co-mouvements", out[:-1] + [KeepTogether(out[-1:] + tail)])

    def readings(self):
        out = []
        for r in self.v["readings"]:
            others = " Autres explications possibles : " + " ; ".join(r["alternatives"]) + "." if r["alternatives"] else ""
            style = "bodyi" if r["kind"] == "hypothesis" else "body"
            out.append(self.P(self.kind_tag(r["kind"]) + self.rich(r["text"]) + self.esc(others)
                              + self.links(r["links"]), style))
        return self.titled("Lectures cross-asset", out)

    def derived(self):
        rows = [[self.P("<b>%s</b>" % self.esc(d["label"]), "tcell"),
                 self.P("<b>%s</b>" % self.esc(d["value_text"]), "num"),
                 self.P(self.esc(d["text"]), "tcell")] for d in self.v["derived"]]
        return self.titled("Écarts calculés", [self.table(("Écart", "Niveau", "Calcul"), rows, (70, 22, 90), (1,))])
