"""Text edition of the final layout (schema 0.6): the blocks, the order and the figures of the PDF.

Every graphic has its text: the changes of the yield curves over a month, the counts behind the bars, the matrix
of the correlations. A sign or a word gives every direction. The blocks that did not change are those of
``markdown``; as there, an absent block leaves no heading.
"""
from __future__ import annotations

from .markdown import (
    DASH, _anchor, _arrow, _badge, _dotted, _learning, _legend, _level, _links, _number_of, _observed, _quality,
    _source, _sources_line, _variation,
)
from .view_final import CALCULATED_NOTE, SCENARIO_HEADS, TEXT_LEGEND
from .view_production import HEADLINES_NOTE, NO_CONSENSUS_NOTE
from .view_quant import COLUMNS, QUADRANT_NOTE, ROTATION_COLUMNS, TECHNICAL_NOTE, correlation_text

KIND_WORDS = {"interpretation": "LECTURE ATTRIBUÉE", "attributed": "LECTURE ATTRIBUÉE", "hypothesis": "HYPOTHÈSE"}
TREND = {1: "▲", -1: "▼", 0: "=", None: DASH}


def _note(out, *texts):
    for text in texts:
        if text:
            out.p("_" + text + "_")


def _cells(cells):
    return tuple(c["text"] for c in cells)


def _context(row):
    return _dotted(row["zone"], row["period_text"], row["unit_text"])


def _refs(v, links):
    """« [3] [12] »: numbers of the sources in part 6."""
    found = [(v["numbers"].get(link["id"]), link["url"]) for link in links]
    return " ".join("[[%d]](%s)" % (n, url) for n, url in found if n)


# --- part 1 -----------------------------------------------------------------------------------------

def _weather(out, v):
    out.h("### Météo des marchés")
    out.p(" · ".join(chip["name"] + " : " + _arrow(chip["direction"]) + " " + chip["main"]
                     + (" (" + chip["detail"] + ")" if chip["detail"] else "") for chip in v["weather"]))


def _tile_rows(out, v):
    tiles = [t for row in v["tile_rows"] for t in row["tiles"]]
    out.h("### Les %d marchés suivis" % len(tiles))
    out.table(("Marché", "Niveau", "Variation", "Statut", "Observé (Paris)", "Classe · confiance", "Source"),
              [(t["label"], _level(t), _variation(t), t["status_text"], _observed(t), _quality(t), _source(t))
               for t in tiles])
    out.p("_" + TEXT_LEGEND + (" " + v["tile_note"] if v["tile_note"] else "") + "_")


def _sectors_watch(out, v):
    out.h("### Secteurs à surveiller")
    out.p(" · ".join(s["name"] + (" (" + s["nature_label"].lower() + ")" if s["nature_label"] else "")
                     for s in v["sectors_watch"]))


# --- part 2 -----------------------------------------------------------------------------------------

def _releases(out, v):
    bare = v["no_consensus"]
    out.h("### Statistiques publiées")
    head = ("Indicateur", "Réalisé", "Consensus", "Précédent", "Surprise", "Variation")
    rows = [("**" + r["label"] + "** " + _context(r), r["actual"], r["consensus"], r["previous"], _surprise(r),
             r["delta"])
            for r in v["releases"]]
    kept = (0, 1, 3, 5) if bare else range(6)
    out.table(tuple(head[k] for k in kept), [tuple(row[k] for k in kept) for row in rows])
    _note(out, NO_CONSENSUS_NOTE if bare else CALCULATED_NOTE)
    for n in v["release_notes"]:
        reading = KIND_WORDS.get(n["kind"], "") + " — " + n["reading"] + " " if n["reading"] else ""
        out.li("**" + n["label"] + ".** " + reading + (n["text"] or ""))
    if v["release_links"]:
        out.p(_sources_line(v["release_links"]))


def _surprise(row):
    return _arrow(row["surprise_direction"]) + " " + row["surprise"] if row["surprise"] else None


def _headlines(out, v):
    out.h("### Communiqués officiels")
    out.table(("Publié (Paris)", "Organisme", "Communiqué", "Source"), [
        (h["when_text"], h["publisher"], _badge(h) + h["title"].translate({ord(c): "\\" + c for c in "\\<>[]!*`"})
         + (" (" + h["lang"] + ")" if h["lang"] else ""),
         "[[%d]](%s)" % (h["number"], h["url"]) if h["number"] and h["url"] else None) for h in v["headlines"]])
    more = v["headlines_more"]
    _note(out, "Et %s dans market_intelligence.json (headlines)." % _others(more) if more else None, HEADLINES_NOTE)
    _legend(out, v, "headlines")


def _others(count):
    return "%d autre%s" % (count, "s" if count > 1 else "")


# --- part 3 -----------------------------------------------------------------------------------------

def _curves(out, v):
    c = v["curves"]
    out.h("### Courbes de taux, pentes et écarts")
    for p in c["panels"]:
        if p["changes"]:
            out.li(p["title"] + " (" + p["latest_label"] + "), variation sur un mois : "
                   + " · ".join(tenor + " " + text for tenor, text in p["changes"]))
    if c["rows"]:
        out.table(("Pente ou écart", "Niveau", "1 j", "1 sem.", "1 mois"),
                  [(r["label"], r["value"]) + _cells(r["cells"]) for r in c["rows"]])
    _note(out, c["missing"])


def _derived(out, v):
    out.h("### Écarts calculés")
    out.table(("Écart", "Niveau", "Calcul"), [(d["label"], d["value_text"], d["text"]) for d in v["derived"]])


def _markets_table(out, v):
    m, rows = v["markets_table"], []
    out.h("### Marchés")
    for group in m["groups"]:
        rows.append(("**" + group["title"] + "**",) + (" ",) * (len(COLUMNS) + 2))
        for r in group["rows"]:
            label = r["label"] + (" " + r["contract"] if r["contract"] else "")
            level = ("partie 1", " ") if r["core"] else (r["level"], r["observed"] or " ")
            rows.append((label,) + level + tuple(r["cells"][key]["text"] for key, _h in COLUMNS))
    out.table(("Marché", "Niveau", "Séance") + tuple(h for _k, h in COLUMNS), rows)
    _note(out, m["note"], "Non calculés : " + " ; ".join(m["reasons"]) + "." if m["reasons"] else None,
          m["block_note"])


def _rotation(out, v):
    out.h("### Rotation sectorielle")
    for group in v["rotation"]:
        named = None if group["index"] or not group["benchmark"] else "référence " + group["benchmark"]
        out.h("#### " + _dotted(group["title"], group["asof"] and "au " + group["asof"], named))
        rows = [(r["label"],) + _cells(r["cells"]) + (r["quadrant"],) for r in group["rows"]]
        if group["index"]:
            rows.append(("_" + group["index"]["label"] + "_",) + _cells(group["index"]["cells"]) + ("référence",))
        out.table(("Secteur",) + tuple(h for _k, h, _z, _d in ROTATION_COLUMNS) + ("Quadrant",), rows)
        _note(out, group["note"])
    _note(out, QUADRANT_NOTE, v["block_notes"]["rotation"])


def _styles(out, v):
    out.h("### Styles (écart de performance)")
    out.table(("Comparaison", "Séries", "1 j", "5 j", "1 mois"),
              [(r["label"], r["codes"]) + _cells(r["cells"]) for r in v["styles"]])
    _note(out, v["block_notes"]["styles"])


def _breadth(out, v):
    out.h("### Largeur de marché")
    out.table(("Indice", "Hausses / baisses", "> MM 50", "> MM 200", "Hauts / bas 52 s.", "Équipondéré", "Médiane",
               "Valeurs"), [
        (_dotted(r["index"], r["asof"]), r["counts"], r["ma50"], r["ma200"], r["extremes"], r["equal"]["text"], r["median"]["text"],
         r["coverage"])
        for r in v["breadth"]])
    _note(out, "> MM 50, > MM 200 : part des valeurs au-dessus de la moyenne mobile. Valeurs : suivies / membres.",
          v["block_notes"]["breadth"])


def _movers(out, v):
    out.h("### Plus fortes variations")
    for group in v["movers"]:
        out.h("#### " + _dotted(group["universe"], group["asof"] and "séance du " + group["asof"]))
        rows = [(_dotted(r["name"], r["sector"], r["reason"]) + (" " + _refs(v, r["links"]) if r["reason"] else ""),
                 r["change"]["text"], r["volume"]) for r in group["up"] + group["down"]]
        out.table(("Valeur", "1 j", "Volume"), rows)
    _note(out, v["movers_note"], v["block_notes"]["movers"])


def _ideas(out, v):
    out.h("### Trading ideas")
    for group in v["ideas"]:
        out.h("#### " + group["title"])
        if group["new"]:
            out.table(("Valeur", "5 séances", "Volume", "Dernier cours", "Avant la baisse", "Invalidée sous"), [
                (_dotted(r["name"], r["ticker"], r["sector"], r["reason"], r["results"] and "résultats le " + r["results"])
                 + (" " + _refs(v, r["links"]) if r["reason"] else ""),
                 r["fall"]["text"], r["volume"], r["reference"], r["before"], r["invalid"]) for r in group["new"]])
        for line in group["lines"]:
            out.p(line)
    _note(out, v["ideas_note"], v["block_notes"]["ideas"])


def _technicals(out, v):
    tech = v["technicals"]
    out.h("### Indicateurs techniques")
    if tech["rows"]:
        out.table(("Instrument", "MM 20", "MM 50", "MM 200", "RSI 14", "MACD", "Vol. 20 j", "Mom. 20 j",
                   "Bas – haut 20 j"), [
            (r["label"],) + tuple(TREND[d] for d in r["trend"])
            + (r["rsi"], TREND[r["macd"]], r["hv20"], r["momentum"]["text"], r["band"])
            for r in tech["rows"]])
        _note(out, TECHNICAL_NOTE)
    _note(out, tech["short"], tech["note"])


def _volatility(out, v):
    vol, corr = v["volatility"], v["correlations"]
    out.h("### " + ("Volatilité et corrélations" if vol and corr else "Volatilité" if vol else "Corrélations"))
    if vol:
        for line in vol["lines"]:
            out.li(line)
        if vol["realised"]:
            out.table(("Volatilité réalisée", "20 j", "60 j"),
                      [(r["label"], r["vol20"], r["vol60"]) for r in vol["realised"]])
        _note(out, vol["note"])
    if corr:
        n = " (n = %d)" % corr["n"] if corr["n"] is not None else ""
        out.p("Corrélation des variations quotidiennes sur %d séances%s :" % (corr["window"], n))
        rows = [(label,) + tuple(correlation_text(x) or " " for x in corr["matrix"][i][:-1]) for i,
                label in enumerate(corr["labels"]) if i]
        out.table(("",) + tuple(corr["labels"][:-1]), rows)
        _note(out, "Corrélation observée, pas une causalité.", corr["changes"], corr["note"])


def _comovements(out, v):
    out.h("### Co-mouvements")
    for c in v["comovements"]:
        parts = ["concordance " + c["match_text"], "observé : " + c["observed_text"],
                 "concomitance " + c["concomitance_text"], c["statistics_text"]]
        others = " _Autres explications possibles : " + " ; ".join(c["alternatives"]) + "._" if c["alternatives"] else ""
        out.li("**" + c["name"] + "** : " + " · ".join(parts) + ". " + (c["substitutes"] or "") + others)
    if v["comovements_blind"]:
        out.p(v["comovements_blind"])
    if v["comovements"]:
        _note(out, v["comovements"][0]["note"])


# --- part 4 -----------------------------------------------------------------------------------------

def _scenarios(out, v):
    """One table per risk: a column per scenario, a row per field."""
    from .markdown import _legacy_risk
    number = _number_of(v, "scenarios")
    for i, (risk, legacy) in enumerate(zip(v["scenarios"], v["risks"]), 1):
        out.h("### %d.%d %s" % (number, i, risk["title"]))
        if risk["legacy"]:
            _legacy_risk(out, legacy, risk["note"])
            continue
        for head, text in (("Déclencheurs", risk["trigger"]), ("Ce qui changerait la lecture", risk["invalidation"]),
                           ("Horizon", risk["horizon"])):
            if text:
                out.li(head + " : " + text)
        texts = [dict(s["fields"]) for s in risk["scenarios"]]
        rows = [("Probabilité",) + tuple(s["probability_text"] or "non estimée" for s in risk["scenarios"])]
        rows += [("**" + head + "**",) + tuple(t.get(head) for t in texts) for head in SCENARIO_HEADS
                 if any(head in t for t in texts)]
        out.table(("",) + tuple(s["label"] for s in risk["scenarios"]), rows)
        _note(out, risk["note"])
        if risk["links"]:
            out.p(_sources_line(risk["links"]))


# --- part 5 -----------------------------------------------------------------------------------------

def _sectors(out, v):
    out.h("### Secteurs")
    for s in v["sectors"]:
        out.h("#### " + _dotted(s["name"], s["nature_label"], _refs(v, s["links"])))
        for head, texts in s["lines"]:
            for text in texts:
                out.li(head + " : " + text)
    if v["sectors_more"]:
        _note(out, "Autres secteurs de l'édition (détail dans le JSON) : " + ", ".join(v["sectors_more"]) + ".")


def _opportunities(out, v):
    opp = v["opportunities"]
    out.h("### Hypothèses de marché")
    if not opp["items"]:
        out.p("**Hypothèses de marché : aucune.** " + (opp["statement"] or ""))
    for o in opp["items"]:
        pairs = (("Hypothèse", o["thesis"]), ("Référence", o["reference"]), ("Conditions", o["conditions"]),
                 ("Risques", o["risks"]),
                 ("Invalidation", o["invalidation"]), ("Horizon", o["horizon_text"]))
        text = " ".join(head + " : " + value.rstrip(".") + "." for head, value in pairs if value)
        out.li("**" + _dotted(o["asset"], o["move_label"], sep=" — ") + ".** " + text + _links(o["links"]))
    _note(out, opp["label"])


# --- part 6 -----------------------------------------------------------------------------------------

def _agenda(out, v):
    out.h("### Agenda")
    rows = []
    for r in v["agenda_rows"]:
        title = "**" + r["title"] + "** (rendez-vous clé)" if r["key"] else r["title"]
        figures = (r["consensus"], r["previous"]) if r["single"] else (" ", " ")
        rows.append((r["day"], r["hour"] or "heure à vérifier", " ".join(x for x in (title, r["detail"], r["impact"]) if x),
                     *figures, ", ".join(_anchor(x) for x in r["links"])))
        rows += [(" ", " ", f["detail"], f["consensus"], f["previous"], " ") for f in r["figures"]]
    out.table(("Date", "Heure (Paris)", "Rendez-vous", "Consensus", "Précédent", "Source"), rows)


def _earnings(out, v):
    out.h("### Résultats d'entreprises attendus")
    out.table(("Date", "Sociétés (par capitalisation)"), [
        (r["day"], " · ".join(r["names"]) + (" · et " + _others(r["more"]) if r["more"] else ""))
        for r in v["earnings"]])


def _provenance(out, v):
    out.h("### Provenance des marchés et des calculs")
    out.table(("Source", "Instruments", "Type de donnée", "Observation (Paris)", "Vérification", "Confiance"), [
        (_anchor(r["source"]) + (" (" + r["kind"] + ")" if r["kind"] else ""),
         _dotted(r["instruments"], r["computed"], sep=" — "),
         r["types"], r["observed"], r["verification"], r["confidence"]) for r in v["provenance_families"]])
    for line in v["contradicted"]:
        out.li(line)
    if v["provenance_absent"]:
        out.p(v["provenance_absent"])
    _note(out, "Une ligne par famille de sources ; le détail par instrument est dans market_intelligence.json.")


def _sources(out, v):
    out.h("### Sources consultées")
    for group in v["source_groups"]:
        orgs = []
        for org in group["orgs"]:
            pages = (" à " if org["count"] else " ").join("[[%d]](%s)" % (p["n"], p["url"]) for p in org["pages"])
            orgs.append(org["org"] + " " + pages + (" (%d pages)" % org["count"] if org["count"] else ""))
        out.li("**" + group["group"] + "** : " + " · ".join(orgs))


def _collection(out, v):
    c = v["collection"]
    out.h("### Journal de collecte")
    out.p(c["line"])


def _production(out, v):
    out.h("### Production de l'édition")
    for line in v["production"] + [v["calendar_line"]]:
        out.li(line)


def _warnings(out, v):
    out.h("### Contrôles automatiques")
    for g in v["warning_groups"]:
        about = " : " + ", ".join(g["subjects"]) + (" et " + _others(g["more"]) if g["more"]
                                                    else "") if g["subjects"] else ""
        out.li(g["text"] + (" (%d)" % g["count"] if g["count"] > 1 else "") + about)


# The other blocks are rendered by ``markdown.RENDER``.
RENDER_FINAL = {
    "weather": _weather, "tile_rows": _tile_rows, "sectors_watch": _sectors_watch, "releases": _releases,
    "headlines": _headlines, "curves": _curves, "derived": _derived,
    "markets_table": _markets_table,
    "rotation": _rotation, "styles": _styles, "breadth": _breadth, "movers": _movers, "ideas": _ideas,
    "technicals": _technicals,
    "volatility": _volatility, "correlations": _volatility, "comovements": _comovements, "scenarios": _scenarios,
    "learning": _learning, "sectors": _sectors, "opportunities": _opportunities,
    "agenda_rows": _agenda, "earnings": _earnings, "provenance_families": _provenance, "sources": _sources,
    "collection": _collection, "production": _production, "warning_groups": _warnings,
}
