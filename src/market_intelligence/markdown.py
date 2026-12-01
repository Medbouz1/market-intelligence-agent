"""Text edition (Markdown) generated from the same presentation model as the PDF.

Arrows and signs carry the direction (no colours); a direction that cannot be
read is written « – ». Absent blocks are omitted, never left as empty headings.
"""
from __future__ import annotations

import re

from .fmt import NB, number
from .view import LEGEND, SAFETY, VIGILANCE, build_view

ARROW = {1: "▲", -1: "▼", 0: "►"}
DASH = "–"


class _Lines:
    """Line buffer: headings, paragraphs and list items with Markdown-friendly spacing."""

    def __init__(self):
        self.lines, self.last = [], None

    def _gap(self):
        if self.lines and self.lines[-1] != "":
            self.lines.append("")

    def h(self, text):
        self._gap()
        self.lines.append(text)
        self.last = "h"

    def p(self, text):
        if self.last != "h":
            self._gap()
        self.lines.append(text)
        self.last = "p"

    def li(self, text):
        if self.last not in ("h", "li"):
            self._gap()
        self.lines.append("- " + text)
        self.last = "li"

    def text(self):
        return re.sub(r"\n{3,}", "\n\n", "\n".join(self.lines)).strip("\n") + "\n"


def _arrow(direction):
    return ARROW.get(direction, DASH)


def _links(links):
    if not links:
        return ""
    return " (Sources : " + ", ".join("[%s](%s)" % (x["org"], x["url"]) for x in links) + ")"


def _cell(text):
    return (text or DASH).replace("|", "\\|")


def _variation(tile):
    if not tile["change_text"]:
        return DASH
    text = _arrow(tile["direction"]) + " " + tile["change_text"]
    return text + (" (" + tile["abs_text"] + ")" if tile["abs_text"] else "")


def _level(tile):
    unit = tile["unit"] if tile["value_text"] != "Indisponible" else ""
    return tile["value_text"] + (NB + unit if unit else "")


def _claim(block):
    kind = block["kind"]
    if kind == "interpretation":
        return "LECTURE ATTRIBUÉE — " + block["text"] + _links(block["links"])
    if kind == "hypothesis":
        return "HYPOTHÈSE — _" + block["text"] + "_" + _links(block["links"])
    theme = "**" + block["theme"].rstrip(".") + ".** " if block.get("theme") else ""
    return theme + block["text"] + _links(block["links"])


def _tiles_table(out, tiles):
    out.p("| Marché | Niveau | Variation | Statut | Source |")
    out.lines.append("|---|---|---|---|---|")
    for t in tiles:
        source = "[%s](%s)" % (t["source"]["org"], t["source"]["url"]) if t["source"] else DASH
        out.lines.append("| " + " | ".join(_cell(x) for x in (
            t["label"], _level(t), _variation(t), t["status_text"], source)) + " |")


def _essentials(out, v):
    if not any((v["diagnostic"], v["weather"], v["tiles"], v["morning"], v["key_event"], v["watchlist"])):
        return
    out.h("## L'essentiel")
    if v["diagnostic"]:
        out.h("### Diagnostic du matin")
        out.p(v["diagnostic"]["text"] + _links(v["diagnostic"]["links"]))
    if v["weather"]:
        out.h("### Météo des marchés")
        for chip in v["weather"]:
            detail = " (" + chip["detail"] + ")" if chip["detail"] else ""
            out.li(chip["name"] + " : " + _arrow(chip["direction"]) + " " + chip["main"] + detail)
    if v["tiles"]:
        out.h("### Les 12 marchés suivis")
        _tiles_table(out, v["tiles"])
    if v["morning"]:
        out.h("### Ce matin avant 8h")
        for chip in v["morning"]:
            detail = " — " + chip["detail"] if chip["detail"] else ""
            out.li(chip["name"] + " : " + _arrow(chip["direction"]) + " " + chip["main"] + detail)
        if v["morning_links"]:
            out.p("Sources : " + ", ".join("[%s](%s)" % (x["org"], x["url"]) for x in v["morning_links"]))
    ke = v["key_event"]
    if ke:
        out.h("### " + ke["heading"])
        out.p("**" + ke["title"] + "**")
        out.li("Quand : " + ke["when"])
        out.li("Pourquoi : " + ke["why"])
        out.li("À regarder (hypothèse) : " + ke["watch"])
        if ke["links"]:
            out.li("Sources : " + ", ".join("[%s](%s)" % (x["org"], x["url"]) for x in ke["links"]))
    if v["watchlist"]:
        out.h("### Valeurs à suivre aujourd'hui")
        for w in v["watchlist"]:
            out.li("**" + w["name"] + "** " + _arrow(w["direction"]) + " " + w["move"] + " — " + w["reason"])
        out.p(("Sources : " + ", ".join("[%s](%s)" % (x["org"], x["url"]) for x in v["watch_links"]) + ". "
               if v["watch_links"] else "") + "_" + VIGILANCE + "_")


def _agenda(out, v):
    out.h("## 5. Agenda")
    titles = [e["title"] for e in v["events"]]
    for e in v["events"]:
        when = e["when"] or "heure à vérifier"
        date = ("**" + e["day"] + " " + e["month"].lower() + "** ") if e["day"] else ""
        impact = " — " + e["impact"] if e["impact"] else ""
        out.li(date + e["title"] + " — " + when + impact + _links(e["links"]))
    tl = v["timeline"]
    if tl:
        others = []
        for item in tl["items"]:
            if item["title"] not in titles:
                iso = tl["days"][item["day"]]["date"]
                others.append(item["title"] + " (" + iso[8:10] + "/" + iso[5:7] + ")")
        others += [o for o in tl["outside"] if not any(o.startswith(t + " (") for t in titles)]
        if others:
            out.p("Autres rendez-vous : " + " · ".join(others))


def _portfolio(out, p):
    out.h("## 7. Impact sur le portefeuille IBKR")
    if p["status"] == "inaccessible":
        out.p(p["message"] + ". Aucune connexion au compte n'a été tentée ; les anciennes positions ne sont pas "
              "utilisées. Aucun ordre n'est passé.")
        return
    cur = p.get("base_currency", "USD")
    out.p("NAV : %s %s · liquidités : %s %s · observé le %s" % (
        number(p["nav"], 2), cur, number(p["cash"], 2), cur, p["asof"]))
    out.p("| Titre | Quantité | Valeur | Poids NAV |")
    out.lines.append("|---|---|---|---|")
    for x in p["positions"]:
        out.lines.append("| " + " | ".join(_cell(s) for s in (
            str(x["ticker"]), str(x["quantity"]), number(x["market_value"], 2) + " " + x["currency"],
            number(x["weight_pct"], 2) + NB + "%")) + " |")
    out.p("Écart de rapprochement : " + number(p["reconciliation_difference"], 2))


def render_markdown(report):
    v = build_view(report)
    out = _Lines()
    out.lines.append("MARKET INTELLIGENCE — %s — %s Europe/Paris" % (v["date_iso"], v["time_hm"]))
    out.lines.append("")
    out.lines.append(v["title_date"] + " · édition de " + v["edition_hour"] + ", heure de Paris")
    for line in (v["period_text"], v["produced_text"], SAFETY):
        if line:
            out.lines.append(line)
    if v["synthetic"]:
        out.lines.append("> DONNÉES FICTIVES — démonstration")
    out.last = "p"

    _essentials(out, v)

    if v["summary"]:
        out.h("## 1. Synthèse exécutive")
        for block in v["summary"]:
            out.p(_claim(block))

    out.h("## 2. Tableau des marchés")
    _tiles_table(out, v["tiles"])
    out.p(LEGEND)
    if v["notes"]:
        out.p("**À savoir sur ces chiffres**")
        for name, text in v["notes"]:
            out.li("**" + name + "** : " + text)

    if v["macro"]:
        out.h("## 3. Analyse macroéconomique et financière")
        k = 0
        for group in v["macro"]:
            if group["title"]:
                k += 1
                out.h("### 3.%d %s" % (k, group["title"]))
            for block in group["blocks"]:
                out.p(_claim(block))

    out.h("## 4. Trois risques majeurs et scénarios")
    for i, r in enumerate(v["risks"], 1):
        out.h("### %d. %s" % (i, r["title"]))
        if r["trigger"]:
            out.li("Déclencheurs : " + r["trigger"])
        out.li("▼ Scénario défavorable : " + (r["downside"] or DASH))
        out.li("▲ Scénario de détente : " + (r["upside"] or DASH))
        if r["invalidation"]:
            out.li("Ce qui changerait la lecture : " + r["invalidation"])
    if v["cross_signal"]:
        out.p("Signal transversal à surveiller (hypothèse) : " + v["cross_signal"])

    _agenda(out, v)

    out.h("## 6. Sources consultées")
    for group in v["sources"]:
        out.h("### " + group["group"])
        for s in group["items"]:
            out.li("**%s** — [%s](%s)" % (s["org"], s["title"], s["url"]) if s["title"]
                   else "[**%s**](%s)" % (s["org"], s["url"]))

    _portfolio(out, v["portfolio"])

    if v["warnings"]:
        out.h("## Contrôles automatiques")
        for w in v["warnings"]:
            out.li(w)
    return out.text()
