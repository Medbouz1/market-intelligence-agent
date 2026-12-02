"""Text edition (Markdown) generated from the same presentation model as the PDF.

Six parts (ARCHITECTURE_CIBLE §4), rendered in the order of ``view["parts"]``. Arrows and
signs carry the direction (no colours); a direction that cannot be read is written « – ».
Absent blocks are omitted, never left as empty headings. A market level or change is
printed once: in the tiles (12 markets) or in the extended table (``markets_ext``).
"""
from __future__ import annotations

import re

from .fmt import NB, number
from .view import CALCULATED, LEGEND, VIGILANCE, build_view
from .view_production import (
    CATEGORY_NOTE, CHIP_LABELS, FINAL_CATEGORY_NOTE, HEADLINES_NOTE, NO_CONSENSUS_NOTE, NOT_COLLECTED,
)

ARROW = {1: "▲", -1: "▼", 0: "►"}
DASH = "–"
TILE_HEAD = ("Marché", "Niveau", "Variation", "Statut", "Observé (Paris)", "Classe · confiance", "Source")
EXT_HEAD = ("Marché", "Niveau", "Variation", "Type", "Observé (Paris)", "Classe · confiance", "Source")
RELEASE_HEAD = ("Indicateur", "Réalisé", "Consensus", "Précédent", "Surprise", "Variation sur la période", "Lecture")
TECH_HEAD = ("Instrument", "Observations", "Moyennes mobiles", "RSI 14", "MACD − signal", "Volatilité 20 j",
             "Momentum 20 j", "Support / résistance")
PROVENANCE_HEAD = ("Instrument", "Type et contrat", "Observation (Paris)", "Collecte", "Source et origine",
                   "Vérification", "Confiance", "Base de comparaison", "Notes")
SURPRISE_NOTE = ("_Surprise = réalisé − consensus ; variation sur la période = réalisé − précédent (révisé s'il "
                 "existe). Deux mesures distinctes, calculées._")
PROVENANCE_NOTE = ("_Niveaux et variations : tuiles de la partie 1 et tableau des marchés étendus de la partie 3 ; "
                   "ce tableau n'en répète aucun._")
TECH_NOTE = "_Indicateurs descriptifs calculés sur l'historique local, sans valeur prédictive._"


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

    def table(self, head, rows):
        self.p("| " + " | ".join(head) + " |")
        self.lines.append("|" + "---|" * len(head))
        for row in rows:
            self.lines.append("| " + " | ".join(_cell(x) for x in row) + " |")

    def text(self):
        return re.sub(r"\n{3,}", "\n\n", "\n".join(self.lines)).strip("\n") + "\n"


# --- small helpers ---------------------------------------------------------------------------

def _arrow(direction):
    return ARROW.get(direction, DASH)


def _anchor(link):
    return "[%s](%s)" % (link["label"], link["url"])


def _links(links):
    if not links:
        return ""
    return " (Sources : " + ", ".join(_anchor(x) for x in links) + ")"


def _sources_line(links):
    return "Sources : " + ", ".join(_anchor(x) for x in links)


def _cell(text):
    return (text or DASH).replace("|", "\\|")


def _dotted(*parts, sep=" · "):
    return sep.join(p for p in parts if p)


def _variation(row):
    if not row["change_text"]:
        return DASH
    text = _arrow(row["direction"]) + " " + row["change_text"]
    text += " (" + row["abs_text"] + ")" if row.get("abs_text") else ""
    text += " " + CALCULATED if row.get("computed") else ""
    return _dotted(text, row.get("changes_text"))


def _level(tile):
    unit = tile["unit"] if tile["value_text"] not in ("Indisponible", NOT_COLLECTED) else ""
    return tile["value_text"] + (NB + unit if unit else "")


def _observed(row):
    return _dotted(row["observed_text"], row["precision_text"], sep=", ")


def _quality(row):
    return _dotted(row["data_class"], row["confidence"])


def _source(row):
    return _anchor(row["source"]) if row["source"] else DASH


def _badge(item):
    """« Établi · » before a categorised item (0.5), nothing otherwise."""
    return CHIP_LABELS[item["category"]] + " · " if item.get("category") else ""


def _legend(out, v, block):
    """Meaning of the badges, once, in the first block that shows one."""
    if v["category_legend"] == block:
        out.p("_" + (FINAL_CATEGORY_NOTE if v["layout"] == "final" else CATEGORY_NOTE) + "_")


def _claim(block):
    kind, badge = block["kind"], _badge(block)
    theme = "**" + block["theme"].rstrip(".") + ".** " if block.get("theme") else ""
    if kind == "interpretation" and block["category"] != "reading":
        return badge + "LECTURE ATTRIBUÉE — " + theme + block["text"] + _links(block["links"])
    if kind == "hypothesis":
        return badge + "HYPOTHÈSE — " + theme + "_" + block["text"] + "_" + _links(block["links"])
    return badge + theme + block["text"] + _links(block["links"])


def _number_of(v, block):
    return next(p["number"] for p in v["parts"] if block in p["blocks"])


# --- header and part 1 ----------------------------------------------------------------------------

def _header(out, v):
    out.lines += ["MARKET INTELLIGENCE — %s — %s Europe/Paris" % (v["date_iso"], v["time_hm"]), "",
                  v["title_date"] + " · heure de Paris"]
    out.lines += [line for line in (v["stamp"]["text"], v["stamp"]["produced"], v["period_text"], v["safety"]) if line]
    if v["synthetic"]:
        out.lines.append("> DONNÉES FICTIVES — démonstration")
    out.last = "p"
    if v.get("reconstituted"):
        out.lines.append("> " + v["reconstituted"])
    if v["degraded"]:
        out.p("> **" + v["degraded"]["title"] + "**")
        out.lines += [">", "> " + v["degraded"]["line"]]


def _diagnostic(out, v):
    out.h("### Diagnostic du matin")
    out.p(v["diagnostic"]["text"] + _links(v["diagnostic"]["links"]))


def _regime(out, v):
    r = v["regime"]
    out.h("### Régime de marché")
    out.p("**" + r["label"] + "** — règle : " + r["rule"])
    inputs = ", ".join(i["label"] + " " + _arrow(i["direction"]) for i in r["inputs"])
    out.p("Entrées : " + inputs + " (" + str(r["known"]) + " connues sur " + str(len(r["inputs"])) + ").")
    if r["substitutes"]:
        out.p(r["substitutes"])
    out.p("_" + r["note"] + "_")


def _weather(out, v):
    out.h("### Météo des marchés")
    for chip in v["weather"]:
        detail = " (" + chip["detail"] + ")" if chip["detail"] else ""
        out.li(chip["name"] + " : " + _arrow(chip["direction"]) + " " + chip["main"] + detail)


def _tile_rows(out, v):
    rows = v["tile_rows"]
    out.h("### Les %d marchés suivis" % sum(len(r["tiles"]) for r in rows))
    for row in rows:
        out.h("#### " + row["title"])
        out.table(TILE_HEAD, [(t["label"], _level(t), _variation(t), t["status_text"], _observed(t), _quality(t),
                               _source(t)) for t in row["tiles"]])
    out.p(LEGEND + (" " + v["tile_note"] if v["tile_note"] else ""))


def _morning(out, v):
    out.h("### Ce matin avant " + v["edition_hour"])
    for chip in v["morning"]:
        detail = " — " + chip["detail"] if chip["detail"] else ""
        out.li(chip["name"] + " : " + _arrow(chip["direction"]) + " " + chip["main"] + detail)
    if v["morning_links"]:
        out.p(_sources_line(v["morning_links"]))


def _key_event(out, v):
    ke = v["key_event"]
    out.h("### " + ke["heading"])
    out.p("**" + ke["title"] + "**")
    out.li("Quand : " + ke["when"])
    out.li("Pourquoi : " + ke["why"])
    out.li("À regarder (hypothèse) : " + ke["watch"])
    if ke["links"]:
        out.li(_sources_line(ke["links"]))


def _watchlist(out, v):
    session = " · séance du " + v["watch_session"] if v.get("watch_session") else ""
    out.h("### Valeurs à suivre aujourd'hui" + session)
    for w in v["watchlist"]:
        day = " (" + w["session"] + ")" if w.get("session") else ""
        out.li("**" + w["name"] + "** " + _arrow(w["direction"]) + " " + w["move"] + day + " — " + w["reason"])
    out.p((_sources_line(v["watch_links"]) + ". " if v["watch_links"] else "") + "_" + VIGILANCE + "_")


def _sectors_watch(out, v):
    out.h("### Secteurs à surveiller")
    for s in v["sectors_watch"]:
        out.li(s["name"] + (" (" + s["nature_label"].lower() + ")" if s["nature_label"] else ""))


# --- part 2 -----------------------------------------------------------------------------------------

def _release_label(r):
    return _dotted(r["zone"], r["label"], r["period_text"], r["unit_text"])


def _reading_text(reading):
    return reading["label"] + " : " + reading["text"] if reading else None


def _releases(out, v):
    rows = v["releases"]
    out.h("### Statistiques publiées")
    out.table(RELEASE_HEAD, [(_release_label(r), r["actual"], r["consensus"], r["previous"], r["surprise"],
                              r["delta"], _reading_text(r["reading"])) for r in rows])
    out.p("_" + NO_CONSENSUS_NOTE + "_" if v["no_consensus"] else SURPRISE_NOTE)
    if v["release_links"]:
        out.p(_sources_line(v["release_links"]))
    for r in rows:
        if r["details"] or r["links"]:
            details = " ; ".join(d.rstrip(" .") for d in r["details"])
            out.li("**" + r["label"] + "** : " + (details + "." if details else "") + _links(r["links"]))


def _headlines(out, v):
    out.h("### Communiqués officiels")
    for h in v["headlines"]:
        lang = " (" + h["lang"] + ")" if h["lang"] else ""
        number = " [%d]" % h["number"] if h["number"] else ""
        out.li(h["when_text"] + " · " + _badge(h) + "**" + h["publisher"] + "** — " + h["title"] + lang + number)
    if v["headlines_more"]:
        out.p(str(v["headlines_more"]) + " autre(s) communiqué(s) dans market_intelligence.json (headlines).")
    out.p("_" + HEADLINES_NOTE + "_")
    _legend(out, v, "headlines")


def _macro(out, v):
    out.h("### Analyse par zone et par thème")
    _legend(out, v, "macro")
    for group in v["macro"]:
        if group["title"]:
            out.h("#### " + group["title"])
        for block in group["blocks"]:
            out.p(_claim(block))


def _upcoming(out, v):
    out.h("### Publications à venir")
    for r in v["upcoming"]:
        reading = " — " + _reading_text(r["reading"]) if r["reading"] else ""
        out.li("**" + r["label"] + "** — " + _dotted(r["zone"], r["period_text"], r["unit_text"]) + " — "
               + r["when_text"] + " — " + r["consensus_line"] + reading + _links(r["links"]))


# --- part 3 -----------------------------------------------------------------------------------------

def _summary(out, v):
    out.h("### Mouvements du jour")
    _legend(out, v, "summary")
    for block in v["summary"]:
        out.p(_claim(block))


def _markets_ext(out, v):
    out.h("### Marchés étendus")
    for group in v["markets_ext"]:
        out.h("#### " + group["title"])
        out.table(EXT_HEAD, [(r["label"], r["value_text"], _variation(r), r["type_text"], _observed(r), _quality(r),
                              _source(r)) for r in group["rows"]])


def _coverage(out, v):
    if not v["markets_ext"]:
        out.h("### Marchés étendus")
    out.p("**Couverture.** " + v["coverage"]["text"])


def _derived(out, v):
    out.h("### Écarts calculés")
    for d in v["derived"]:
        out.li("**" + d["label"] + "** : " + d["value_text"] + " — " + d["text"] + " · " + d["gap_text"])


def _alignment(out, v):
    out.h("### Simultanéité des observations")
    out.p(v["alignment"]["text"])
    out.p(v["alignment"]["note"])


def _comovements(out, v):
    out.h("### Co-mouvements")
    if v["comovements_blind"]:
        out.p(v["comovements_blind"])
    for c in v["comovements"]:
        out.p("**" + c["name"] + "**")
        out.li("Attendu : " + c["expected_text"])
        out.li("Observé : " + c["observed_text"] + " (configuration observée : " + c["match_text"] + ")")
        out.li("Concomitance : " + c["concomitance_text"])
        out.li("Statistique : " + c["statistics_text"])
        if c["alternatives"]:
            out.li("Autres explications possibles : " + " ; ".join(c["alternatives"]))
    if v["comovements"]:
        out.p("_" + v["comovements"][0]["note"] + "_")


def _readings(out, v):
    out.h("### Lectures cross-asset")
    for r in v["readings"]:
        text = "_" + r["text"] + "_" if r["kind"] == "hypothesis" else r["text"]
        others = " Autres explications possibles : " + " ; ".join(r["alternatives"]) + "." if r["alternatives"] else ""
        out.p(r["label"].upper() + " — " + text + others + _links(r["links"]))


def _technicals(out, v):
    tech = v["technicals"]
    out.h("### Indicateurs techniques")
    if not tech["rows"]:
        out.p(tech["message"])
        return
    out.table(TECH_HEAD, [(r["label"], str(r["n"]) + " (au " + r["last_date"] + ")", r["trend"], r["rsi"], r["macd"],
                           r["hv20"], r["momentum"], _dotted(r["support"], r["resistance"], sep=" / "))
                          for r in tech["rows"]])
    for r in tech["rows"]:
        if r["missing"] or r["notes"]:
            out.li("**" + r["label"] + "** — non calculés : " + " ; ".join(r["missing"] + r["notes"]))
    out.p(TECH_NOTE)


# --- part 4 -----------------------------------------------------------------------------------------

def _legacy_risk(out, risk, note):
    """0.1 / 0.2 risk (or 0.3 risk without block): the two paths, as before."""
    if risk["trigger"]:
        out.li("Déclencheurs : " + risk["trigger"])
    out.li("▼ Scénario défavorable : " + (risk["downside"] or DASH))
    out.li("▲ Scénario de détente : " + (risk["upside"] or DASH))
    if risk["invalidation"]:
        out.li("Ce qui changerait la lecture : " + risk["invalidation"])
    if note:
        out.p("_" + note + "_")


def _scenario(out, s):
    title = s["label"] + (" — probabilité " + s["probability_text"] if s["probability_text"] else "")
    out.p("**" + title + "**")
    pairs = (("Hypothèse", s["hypothesis"]), ("Justification de la probabilité", s["rationale"]),
             ("Déclencheurs mesurables", " ; ".join(s["triggers"])), ("Horizon", s["horizon_text"]),
             ("Catalyseurs", " ; ".join(s["catalysts"])), ("Actifs concernés", ", ".join(s["assets"])),
             ("Impacts", s["impacts"]), ("Confirmations", " ; ".join(s["confirmations"])),
             ("Invalidation", s["invalidation"]))
    for head, text in pairs:
        if text:
            out.li(head + " : " + text)
    if s["links"]:
        out.li(_sources_line(s["links"]))


def _scenarios(out, v):
    n = _number_of(v, "scenarios")
    for i, (risk, legacy) in enumerate(zip(v["scenarios"], v["risks"]), 1):
        out.h("### %d.%d %s" % (n, i, risk["title"]))
        if risk["legacy"]:
            _legacy_risk(out, legacy, risk["note"])
            continue
        if risk["trigger"]:
            out.li("Déclencheurs : " + risk["trigger"])
        if risk["invalidation"]:
            out.li("Ce qui changerait la lecture : " + risk["invalidation"])
        for s in risk["scenarios"]:
            _scenario(out, s)
        if risk["note"]:
            out.p("_" + risk["note"] + "_")


def _cross_signal(out, v):
    out.p("Signal transversal à surveiller (hypothèse) : " + v["cross_signal"])


def _learning(out, v):
    learning = v["learning"]
    out.h("### Suivi des anticipations")
    if not learning["provided"]:
        out.p(learning["message"])
    else:
        out.p("Anticipations échues à résoudre : " + str(len(learning["due"])) + ("." if learning["due"] else
                                                                                   " (aucune)."))
        for line in learning["due"]:
            out.li(line)
        for line in learning["score_lines"] + learning["hypotheses_lines"]:
            out.p(line)
    if learning["resolutions"]:
        out.p("Résolutions établies dans cette édition :")
        for r in learning["resolutions"]:
            out.li(_dotted(r["forecast_id"] + " : " + (r["outcome_text"] or DASH), r["evidence"], sep=" — ")
                   + _links(r["links"]))


# --- part 5 -----------------------------------------------------------------------------------------

def _sector(out, s):
    out.h("#### " + s["name"] + (" — " + s["nature_label"] if s["nature_label"] else ""))
    sourced = [(head, block["text"] + _links(block["links"])) for head, block in
               (("Performance relative", s["relative_performance"]), ("Flux", s["flows"])) if block]
    pairs = [("Nature", s["nature_rationale"]), ("Catalyseurs", " ; ".join(s["catalysts"])),
             ("Risques", " ; ".join(s["risks"])), ("Sociétés les plus exposées", ", ".join(s["exposed"]))] + sourced
    for head, text in pairs:
        if text:
            out.li(head + " : " + text)
    if s["links"]:
        out.li(_sources_line(s["links"]))


def _sectors(out, v):
    out.h("### Secteurs")
    for s in v["sectors"]:
        _sector(out, s)


def _opportunity(out, o):
    out.p("**" + _dotted(o["asset"], o["move_label"], sep=" — ") + "**")
    pairs = (("Hypothèse", o["thesis"]), ("Niveau de référence", o["reference"]), ("Conditions", o["conditions"]),
             ("Risques", o["risks"]), ("Invalidation", o["invalidation"]), ("Horizon", o["horizon_text"]))
    for head, text in pairs:
        if text:
            out.li(head + " : " + text)
    if o["links"]:
        out.li(_sources_line(o["links"]))


def _opportunities(out, v):
    opp = v["opportunities"]
    out.h("### Hypothèses de marché")
    if not opp["items"]:
        out.p("**Hypothèses de marché : aucune.** " + (opp["statement"] or ""))
    else:
        if opp["statement"]:
            out.p(opp["statement"])
        for item in opp["items"]:
            _opportunity(out, item)
    out.p("_" + opp["label"] + "_")


def _registers(out, v):
    out.h("### Registres")
    for r in v["registers"]:
        out.li("**" + r["name"] + "** : " + r["text"])


def _portfolio(out, v):
    p = v["portfolio"]
    out.h("### Portefeuille")
    if p["status"] == "inaccessible":
        out.p(p["message"] + ". Aucune connexion au compte n'a été tentée ; les anciennes positions ne sont pas "
              "utilisées. Aucun ordre n'est passé.")
        return
    cur = p.get("base_currency", "USD")
    out.p("NAV : %s %s · liquidités : %s %s · observé le %s" % (
        number(p["nav"], 2), cur, number(p["cash"], 2), cur, p["asof"]))
    out.table(("Titre", "Quantité", "Valeur", "Poids NAV"), [
        (str(x["ticker"]), str(x["quantity"]), number(x["market_value"], 2) + " " + x["currency"],
         number(x["weight_pct"], 2) + NB + "%") for x in p["positions"]])
    out.p("Écart de rapprochement : " + number(p["reconciliation_difference"], 2))


def _pairs(pairs):
    return " · ".join(label + " " + value for label, value in pairs) or DASH


def _exposures(out, v):
    e = v["exposures"]
    out.p("**Expositions calculées** (en % de la NAV, devise de base " + e["base"] + ")")
    lines = (("Par devise", _pairs(e["by_currency"])), ("Par secteur", _pairs(e["by_sector"])),
             ("Par classe d'actifs", _pairs(e["by_asset_class"])), ("5 premières lignes", _pairs(e["top5"])),
             ("Concentration (HHI)", e["hhi"]), ("Sensibilité aux taux", e["rate_sensitivity"]),
             ("Lignes non converties", ", ".join(e["unconverted"])))
    for head, text in lines:
        if text:
            out.li(head + " : " + text)
    for link in e["links"]:
        out.li("Lien avec un scénario : " + link["ticker"] + " — " + link["risk"] + ", " + link["scenario"]
               + " (" + link["matched"] + ")")
    for warning in e["warnings"]:
        out.li(warning)


# --- part 6 -----------------------------------------------------------------------------------------

def _events(out, v):
    out.h("### Agenda")
    titles = [e["title"] for e in v["events"]]
    for e in v["events"]:
        when = e["when"] or "heure à vérifier"
        day = ("**" + e["day"] + " " + e["month"].lower() + "** ") if e["day"] else ""
        impact = " — " + e["impact"] if e["impact"] else ""
        out.li(day + e["title"] + " — " + when + impact + _links(e["links"]))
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


def _source_cell(row):
    if not row["source"]:
        return None
    origin = row["origins"] if row["origins"] and row["origins"] != row["source"]["org"] else None
    return _dotted(_anchor(row["source"]), "origine : " + origin if origin else None)


def _provenance(out, v):
    out.h("### Provenance des marchés")
    out.p(PROVENANCE_NOTE)
    out.table(PROVENANCE_HEAD, [(r["label"], r["type_text"], r["observed"], r["collected"], _source_cell(r),
                                 r["verification"], r["confidence"], r["basis"], r["notes"]) for r in v["provenance"]])
    if v["provenance_absent"]:
        out.p(v["provenance_absent"])


def _sources(out, v):
    out.h("### Sources consultées")
    for group in v["sources"]:
        out.h("#### " + group["group"])
        for s in group["items"]:
            head = ("**%s** — [%s](%s)" % (s["org"], s["title"].translate({ord(c): "\\" + c for c in "\\<>[]!*`"}), s["url"])
                    if s["title"]
                    else "[**%s**](%s)" % (s["org"], s["url"]))
            origin = "origine : " + s["origin"] if s["origin"] else None
            number = "[%d] " % s["number"] if s["number"] else ""
            out.li(number + _dotted(head, origin, s["published_text"], s["retrieved_text"], s["read_mode_text"]))


def _collection(out, v):
    c = v["collection"]
    out.h("### Journal de collecte")
    _log_lines(out, c)


def _log_lines(out, c):
    out.p(_dotted(c["pages_text"], c["counts_text"]))
    if c.get("grouped"):
        for g in c["failure_groups"]:
            out.li("**%s (%d)** — %s" % (g["status"], g["count"], ", ".join(g["sites"])))
        out.p("_Sites seulement ; détail de chaque page dans market_intelligence.json (edition.collection.log)._")
        return
    for f in c["failures"]:
        at = " (" + f["at"] + ")" if f["at"] else ""
        out.li(f["status"] + " — " + (f["url"] or DASH) + at + (" : " + f["note"] if f["note"] else ""))


def _limits(out, v):
    out.h("### Limites des données")
    for line in v["limits"]:
        out.li(line)


def _calendar(out, v):
    out.h("### Calendrier de l'édition")
    for row in v["calendar"]:
        out.li(row["label"] + " : " + row["value"])


def _production(out, v):
    out.h("### Production de l'édition")
    for line in v["production"]:
        out.li(line)


def _warnings(out, v):
    out.h("### Contrôles automatiques")
    for w in v["warnings"]:
        out.li(w)


# --- failed edition --------------------------------------------------------------------------------

def _failure(out, v):
    """Short diagnosis of a failed edition: no market table, no analysis."""
    f, log = v["failure"], v["collection"]
    out.p("> **" + f["title"] + "**")
    out.h("## " + v["parts"][0]["title"])
    out.p(f["note"])
    for cause in f["causes"]:
        out.li(cause)
    for line in ([f["stages"]] if f["stages"] else []) + f["missing"]:
        out.li(line)
    if log:
        out.h("### Sources en échec")
        _log_lines(out, log)


# Text renderer of each block; the stamp is in the header, the bars and the timeline are graphics.
RENDER = {
    "diagnostic": _diagnostic, "regime": _regime, "weather": _weather, "tile_rows": _tile_rows,
    "morning": _morning, "key_event": _key_event, "watchlist": _watchlist, "sectors_watch": _sectors_watch,
    "releases": _releases, "headlines": _headlines, "macro": _macro, "upcoming": _upcoming,
    "summary": _summary, "markets_ext": _markets_ext, "coverage": _coverage, "derived": _derived,
    "alignment": _alignment, "comovements": _comovements, "readings": _readings, "technicals": _technicals,
    "scenarios": _scenarios, "cross_signal": _cross_signal, "learning": _learning,
    "sectors": _sectors, "opportunities": _opportunities, "registers": _registers, "portfolio": _portfolio,
    "exposures": _exposures,
    "events": _events, "provenance": _provenance, "sources": _sources, "collection": _collection,
    "limits": _limits, "calendar": _calendar, "production": _production, "warnings": _warnings,
}


def render_markdown(report, cfg=None):
    """Text edition: the header (first line « MARKET INTELLIGENCE — AAAA-MM-JJ — HH:MM Europe/Paris », HH:MM
    being the data cutoff), then the six parts in order, each only with the blocks it holds."""
    v = build_view(report, cfg)
    out = _Lines()
    _header(out, v)
    if v.get("failure"):
        _failure(out, v)
        return out.text()
    render = RENDER
    if v["layout"] == "final":
        from .markdown_final import RENDER_FINAL        # imported here: it extends this module
        render = RENDER | RENDER_FINAL
    for part in v["parts"]:
        blocks = list(dict.fromkeys(render[name] for name in part["blocks"] if name in render))
        if blocks:
            out.h("## %d. %s" % (part["number"], part["title"]))
            for block in blocks:
                block(out, v)
    return out.text()
