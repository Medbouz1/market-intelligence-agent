"""Entries read from the ``quant`` block of the snapshot (schema 0.6): rotation, styles, breadth, volatility,
correlations, earnings and movers. Every sub-block may be absent; nothing is computed here, only displayed.
"""
from __future__ import annotations

from ..fmt import change_text, date_words, number
from ..schema_v2 import _iso_date
from .entries import Entry, compact, is_number, percent, points, whole

QUADRANTS = {"leader": "en tête", "improving": "en amélioration", "weakening": "en perte de vitesse",
             "lagging": "en retard"}
MAX_CORRELATIONS, MAX_EARNINGS, MAX_MOVERS = 12, 12, 10


def _rows(block):
    """Rows of a list, given as such or wrapped ({"rows": …})."""
    if isinstance(block, dict):
        block = block.get("rows")
    return [row for row in block or [] if isinstance(row, dict)]


def horizon_rows(quant):
    """{instrument: horizon row}."""
    return {row.get("instrument"): row for row in _rows(quant.get("horizons"))}


def _sources(block):
    return [sid for sid in block.get("source_ids") or [] if isinstance(sid, str)]


def _rotation(quant):
    for universe in _rows(quant.get("rotation")):
        for row in _rows(universe.get("rows")):
            yield ({"mesure": "rotation sectorielle", "univers": universe.get("label") or universe.get("universe"),
                    "secteur": row.get("label"), "position": QUADRANTS.get(row.get("quadrant")),
                    "ecart_a_l_indice_sur_un_jour": points(row.get("rel_1d")),
                    "ecart_a_l_indice_sur_un_mois": points(row.get("rel_1m")),
                    "ecart_a_l_indice_sur_trois_mois": points(row.get("rel_3m"))}, _sources(universe), universe)


def _styles(quant):
    for row in _rows(quant.get("styles")):
        yield ({"mesure": "style", "comparaison": row.get("label"), "sur_un_jour": points(row.get("rel_1d")),
                "sur_5_seances": points(row.get("rel_5d")), "sur_un_mois": points(row.get("rel_1m"))}, _sources(row), row)


def _breadth(quant):
    for row in _rows(quant.get("breadth")):
        yield ({"mesure": "largeur du marché", "indice": row.get("index"), "valeurs_suivies": whole(row.get("covered")),
                "en_hausse": whole(row.get("advancers")), "en_baisse": whole(row.get("decliners")),
                "au_dessus_de_la_moyenne_50_jours": percent(row.get("above_ma50_pct"), sign=False),
                "au_dessus_de_la_moyenne_200_jours": percent(row.get("above_ma200_pct"), sign=False),
                "plus_hauts_52_semaines": whole(row.get("new_high_52w")),
                "plus_bas_52_semaines": whole(row.get("new_low_52w")),
                "mediane_du_jour": percent(row.get("median_1d"))}, _sources(row), row)


def _volatility(quant):
    block = quant.get("volatility")
    if not isinstance(block, dict):
        return
    ratio = block.get("term_ratio")
    yield ({"mesure": "volatilité implicite", "structure_par_terme": number(ratio, 2) if is_number(ratio) else None,
            "rang_sur_un_an": percent(block.get("vix_pctile_1y"), 0, sign=False)}, _sources(block), block)


def _correlations(quant):
    block = quant.get("correlations")
    if not isinstance(block, dict):
        return
    for row in _rows(block.get("pairs"))[:MAX_CORRELATIONS]:
        if is_number(row.get("value")):
            yield ({"mesure": "corrélation des variations quotidiennes",
                    "entre": [row.get("label_a") or row.get("a"), row.get("label_b") or row.get("b")],
                    "valeur": number(row["value"], 2), "seances": whole(row.get("n") or block.get("window")),
                    "valeur_precedente": number(row["value_prev"], 2) if is_number(row.get("value_prev")) else None},
                   _sources(row) or _sources(block), row)


def _earnings(quant):
    for row in _rows(quant.get("earnings"))[:MAX_EARNINGS]:
        day = _iso_date(row.get("date"))
        if day is not None:
            yield ({"mesure": "résultats à venir", "societe": row.get("name") or row.get("ticker"),
                    "date": date_words(day)}, _sources(row), {})


def quant_entries(quant):
    """``QT`` entries, in the order of the block."""
    found = []
    for read in (_rotation, _styles, _breadth, _volatility, _correlations, _earnings):
        found += [(compact(view), sources, measured.get("asof")) for view, sources, measured in read(quant)]
    found = [item for item in found if len(item[0]) > 2]
    return [Entry("QT" + str(n), "quant", {"ref": "QT" + str(n)} | view, sources, data={"asof": asof})
            for n, (view, sources, asof) in enumerate(found, 1)]


# --- movers -----------------------------------------------------------------------------------

def _idea_rows(quant):
    """[(row, universe)] of the new trading ideas."""
    return [(row, group) for group in _rows(quant.get("ideas")) for row in _rows(group.get("new"))]


def mover_rows(quant):
    """[(row, universe)] of the movers, the largest moves first within each universe and side, then the other ideas."""
    out = []
    for universe in _rows(quant.get("movers")):
        rows = _rows(universe.get("up"))[:MAX_MOVERS] + _rows(universe.get("down"))[:MAX_MOVERS]
        out += [(row, universe) for row in rows if row.get("ticker") and is_number(row.get("change_1d"))]
    known = {row["ticker"] for row, _universe in out}
    return out + [(row, group) for row, group in _idea_rows(quant) if row["ticker"] not in known]


def mover_text(row, universe):
    """Move as the edition prints it: « +4,2 % (séance du lundi 30 novembre) »; that of an idea is its whole fall."""
    day = _iso_date(universe.get("date") or str(universe.get("asof") or "")[:10])
    text = (change_text(row["fall"], "%") + " en " + str(universe["rule"]["fall_sessions"]) + " séances" if "fall" in row
            else change_text(row["change_1d"], "%"))
    return text + " (séance du " + date_words(day) + ")" if day else text


def mover_entries(quant, facts):
    """``MV`` entries; the reasons come from the grounded research, never from the move itself."""
    reasons = {fact["mover"]: fact for fact in facts if fact.get("mover")}
    ideas = {row["ticker"]: group.get("universe") for row, group in _idea_rows(quant)}
    out = []
    for n, (row, universe) in enumerate(mover_rows(quant), 1):
        known, move = reasons.get(row["ticker"]), row.get("fall", row["change_1d"])
        view = {"ref": "MV" + str(n), "societe": row.get("name") or row["ticker"], "code": row["ticker"],
                "indice": universe.get("universe"), "secteur": row.get("sector"),
                "mouvement": "hausse" if move > 0 else "baisse" if move < 0 else "stable",
                "trading_idea": ideas.get(row["ticker"]),
                "raison": known["reason"] if known else None}
        sources = _sources(universe) + (list(known["source_ids"]) if known else [])
        out.append(Entry("MV" + str(n), "mover", compact(view), list(dict.fromkeys(sources)),
                         {"variation": mover_text(row, universe)},
                         extracts=tuple(e["extract"] for e in known["evidence"]) if known else (),
                         data={"row": row, "universe": universe, "reason": known}))
    return out
