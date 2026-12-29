"""Presentation model shared by the PDF and the text edition.

Turns a validated report into display-ready blocks, ordered in the six parts of
ARCHITECTURE_CIBLE §4 (``parts``). Every text is plain (unescaped) and has French
typography applied. Nothing here computes a market change from two values: the
weather mean is the only aggregate; every other figure comes from the snapshot or
from the analytics computed by the engine. A market level or change has one block
only: the tiles for the 12 markets, the extended table for ``markets_ext``.
Links are deduplicated by source id, never by organisation (audit R-03).
"""
from __future__ import annotations

import re
from collections import Counter
from urllib.parse import urlparse
from datetime import date, timedelta

from . import view_production as prod_view
from .config import instrument_spec
from .crossasset import UNDETERMINED
from .engine import MARKETS, at_least, config_for, parse_time
from .fmt import (
    _MONTHS, INSTRUMENTS, NB, WEATHER_GROUPS, abs_text, change_text, date_long, date_words, day_label,
    direction, edition_day, hour_text, month_abbr, morning_threshold, number, shown, status_text, to_paris, typo,
)
from .portfolio_intel import REGISTERS
from .provenance import origin_of, publication_day
from .scenarios import scenario_view
from .sectors import NO_RECOMMENDATION

DIRECTION_WORD = {1: "Hausse", -1: "Baisse", 0: "Stable", None: "Indisponible"}
SIGN_WORD = {1: "en hausse", -1: "en baisse", 0: "stable", None: "indisponible"}
SOURCE_GROUPS = (
    ("official", "Sources officielles"),
    ("press", "Presse et agences"),
    ("aggregator", "Agrégateurs, pour recoupement"),
    ("calendar", "Calendriers"),
    ("estimate", "Estimations"),
    (None, "Autres sources"),
)
KNOWN_KINDS = {kind for kind, _ in SOURCE_GROUPS if kind}
TIMELINE_DAYS = 9
SAFETY = "Recherche web publique · aucune connexion IBKR · aucun ordre"
VIGILANCE = "Points de vigilance, pas des recommandations."
LEGEND = ("Les observations ne sont pas simultanées : chaque statut indique la nature et la date de la donnée. "
          "Gris : variation inférieure au seuil (actions 0,25 %, taux 2 pb, EUR/USD 0,20 %, "
          "or et pétrole 0,30 %).")
OTHER_FACTS = "Autres faits"
CALCULATED = "(calculé)"

PART_TITLES = ("Tableau de bord", "Intelligence macroéconomique", "Analyse cross-asset",
               "Risques et scénarios", "Secteurs, valeurs et portefeuille", "Agenda, sources et limites")
PART_BLOCKS = (
    ("stamp", "degraded", "diagnostic", "regime", "weather", "tile_rows", "morning", "key_event", "watchlist",
     "sectors_watch"),
    ("releases", "headlines", "macro", "upcoming"),
    ("summary", "bars", "markets_ext", "coverage", "derived", "alignment", "comovements", "readings", "technicals"),
    ("scenarios", "cross_signal", "learning"),
    ("sectors", "opportunities", "registers", "portfolio", "exposures"),
    ("timeline", "events", "provenance", "sources", "collection", "limits", "calendar", "production", "warnings"),
)
# Four tiles per row at most: a fifth leaves too little room for the badge, the data type and the Paris
# time with the Linux font (DejaVu Sans), and texts would be cut.
TILE_ROWS = (("Actions", ("S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50")),
             ("Taux", ("UST 2Y", "UST 10Y", "Bund 2Y", "Bund 10Y")),
             ("Change et matières premières", ("EUR/USD", "Gold", "Brent", "WTI")))
ASSET_CLASSES = (("actions", "Actions"), ("taux", "Taux"), ("devises", "Devises"),
                 ("matieres_premieres", "Matières premières"), ("volatilite", "Volatilité"), ("credit", "Crédit"),
                 ("cryptoactifs", "Cryptoactifs"))
OTHER_CLASS = "Autres"
PRECISION_WORDS = {"exact": "heure exacte", "convention": "heure conventionnelle", "date": "date seule",
                   "estimated": "heure estimée"}
DATA_TYPE_WORDS = {"close": "Clôture", "settlement": "Règlement", "fixing": "Fixing",
                   "reference_rate": "Taux de référence", "yield_curve": "Courbe officielle",
                   "bond_yield": "Rendement obligataire", "spot": "Spot", "future_last": "Dernier cours du contrat",
                   "intraday": "Séance", "estimate": "Estimation"}
VERIFICATION_WORDS = {"confirmed": "confirmée", "single_source": "source unique",
                      "contradicted": "contradictoire, écart documenté", "unverified": "non vérifiée",
                      "estimated": "estimée"}
CHANGE_UNITS = ("%", "pb", "pts")
HORIZON_WORDS = (("1w", "1 sem."), ("1m", "1 mois"))
READING_LABELS = {"correlation": "Corrélation observée", "attributed": "Lecture attribuée", "hypothesis": "Hypothèse"}
INTERPRETATION_LABELS = {"interpretation": "Lecture attribuée", "hypothesis": "Hypothèse"}
MATCH_WORDS = {"oui": "oui", "partiel": "partielle", "non": "non", "indéterminé": "indéterminée"}
READ_MODE_WORDS = {"verbatim": "texte intégral", "browser": "lecture dans le navigateur", "summary": "résumé seulement"}
LOG_WORDS = (("ok", "consultée"), ("failed", "échec"), ("paywall", "accès payant"), ("not_found", "introuvable"),
             ("stale", "périmée"), ("summary_only", "résumé seulement"), ("blocked", "bloquée"))
OUTCOME_WORDS = {"central": "scénario central", "favorable": "scénario favorable", "adverse": "scénario défavorable",
                 "invalidated": "invalidée", "unresolved": "non résolue"}
PUBLISHED = "publié"
MISSING_SCENARIOS = "Scénarios non renseignés pour ce risque : ni scénario central ni probabilités."
NO_LEDGER = "Suivi des anticipations : registre non fourni pour cette génération."
NO_TECHNICALS = "Indicateurs techniques : historique insuffisant pour cette édition (aucun indicateur calculé)."
NO_OPPORTUNITY = "Aucune hypothèse de marché formulée pour cette édition."
ABSENT_REGISTER = "bloc absent de cette édition (voir « Limites des données », partie 6)."
_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")


# --- small helpers ------------------------------------------------------------------------

def _t(text):
    return typo(text) if isinstance(text, str) and text.strip() else None


def _texts(values):
    return [typo(v) for v in values or [] if isinstance(v, str) and v.strip()]


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _join(*parts):
    return " · ".join(p for p in parts if p)


def _paris(iso):
    """Paris time of an ISO timestamp; None when absent or unreadable (some 0.1 editions)."""
    try:
        return to_paris(iso) if iso else None
    except ValueError:
        return None


def _clock(dt, day):
    """« 8h14 », preceded by « 02/12 » when the moment is not on the edition day."""
    return hour_text(dt) if dt.date() == day else dt.strftime("%d/%m") + " " + hour_text(dt)


def _day_hour(dt):
    return dt.strftime("%d/%m") + " " + hour_text(dt)


def _moment(dt, day):
    """« 30/11 à 22h20 » (with the year when it is not the edition's)."""
    return dt.strftime("%d/%m" if dt.year == day.year else "%d/%m/%Y") + " à " + hour_text(dt)


def _month_words(text):
    """« novembre 2026 » for « 2026-11 »; any other text as written."""
    match = _MONTH.fullmatch(text or "")
    return _MONTHS[int(match.group(2)) - 1] + " " + match.group(1) if match else (text or None)


def _hours(value):
    """Hours with at most two decimals, trailing zeros removed: « 17,25 h », « 9,5 h », « 0 h »."""
    text = number(value, 2)
    return (text.rstrip("0").rstrip(",") if "," in text else text) + NB + "h"


def _iso_day(text):
    try:
        return date.fromisoformat(text).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return text


def _label(code, cfg):
    spec = instrument_spec(code, cfg)
    return spec["label"] if spec else code


# --- links: one per source id (audit R-03) -------------------------------------------------

def _org(source):
    return source.get("title", "").partition(" - ")[0].strip() or source["id"]


def _link(sid, source):
    org = _org(source)
    return {"id": sid, "org": org, "label": org, "url": source["url"]}


def _numbered(links):
    """Several pages of one organisation: « Org (1) », « Org (2) », so that none is merged away."""
    counts, rank = Counter(x["org"] for x in links), Counter()
    for x in links:
        if counts[x["org"]] > 1:
            rank[x["org"]] += 1
            x["label"] = x["org"] + " (" + str(rank[x["org"]]) + ")"
    return links


def _links(ids, sources):
    out, seen = [], set()
    for ref in ids or []:
        if ref in seen or sources.get(ref) is None:
            continue
        seen.add(ref)
        out.append(_link(ref, sources[ref]))
    return _numbered(out)


# --- header -------------------------------------------------------------------------------

def _research_end(edition):
    """End of the research: ``collection.ended_at`` when given, else ``produced_at`` (0.2), else None."""
    return _paris((edition.get("collection") or {}).get("ended_at")) or _paris(edition.get("produced_at"))


def _stamp(report, asof, day):
    """Honest timestamps: data cutoff, collection window, generation time (ARCHITECTURE_CIBLE §2.1)."""
    edition = report["edition"]
    coll = edition.get("collection") or {}
    start, end = _paris(coll.get("started_at")), _paris(coll.get("ended_at"))
    research, generated = _research_end(edition), _paris(report.get("generated_at"))
    parts = ["Données arrêtées à " + hour_text(asof)]
    if start and end:
        parts.append("collecte " + _clock(start, day) + "–" + _clock(end, day))
    if generated and generated.date() != day and at_least(report.get("schema_version"), "0.4"):
        parts.append("rapport généré le " + _moment(generated, day))
    elif generated:
        parts.append("rapport généré à " + _clock(generated, day))
    research = "Recherche terminée à " + _clock(research, day) if research and not (start and end) else None
    return {"text": " · ".join(parts), "produced": research}


def _header(report, asof, day):
    edition = report["edition"]
    period, research = edition.get("period_start"), _research_end(edition)
    return {
        "version": report.get("schema_version", "0.1"), "synthetic": report["synthetic"],
        "date_iso": day.isoformat(), "time_hm": asof.strftime("%H:%M"), "title_date": date_long(day),
        "edition_hour": hour_text(asof),
        "period_text": ("Période couverte : depuis " + ("l'édition du " if edition.get("previous_edition", True) else "le ")
                        + date_words(to_paris(period).date())
                        + " (" + hour_text(to_paris(period)) + ")") if period else None,
        "produced_text": "Recherche terminée à " + _clock(research, day) if research else None,
        "stamp": _stamp(report, asof, day), "safety": prod_view.safety(report, SAFETY),
    }


# --- part 1: dashboard ------------------------------------------------------------------------

def _observed(item):
    """Observation time in Paris, « 30/11 22h00 »; the date as written when only the date is known."""
    if item.get("value") is None or not item.get("asof"):
        return None
    if item.get("asof_precision") == "date":
        try:
            return parse_time(item["asof"]).strftime("%d/%m")
        except ValueError:
            return None
    dt = _paris(item["asof"])
    return _day_hour(dt) if dt else None


def _horizons(item):
    """(word, entry) of the valued 1-week and 1-month changes."""
    entries = [(word, (item.get("changes") or {}).get(key)) for key, word in HORIZON_WORDS]
    return [(word, e) for word, e in entries
            if isinstance(e, dict) and _num(e.get("value")) and e.get("unit") in CHANGE_UNITS]


def _all_computed(report):
    """True when a 0.4 edition holds 1-week or 1-month changes, all computed: said once, in the legend."""
    items = report["markets"] + (report.get("markets_ext") or [])
    found = [e for item in items for _word, e in _horizons(item)]
    return (at_least(report.get("schema_version"), "0.4") and bool(found)
            and all(e.get("origin") == "computed" for e in found))


def _changes_text(item, said=False):
    """« 1 sem. +1,80 % · 1 mois +3,10 % » from ``changes`` (a computed one says so, unless ``said`` once)."""
    parts = []
    for word, entry in _horizons(item):
        text = word + " " + change_text(entry["value"], entry["unit"])
        parts.append(text + (" " + CALCULATED if entry.get("origin") == "computed" and not said else ""))
    return " · ".join(parts) or None


def _quality(item, prov):
    """Observation time, data class and computed confidence of one market (None before 0.3)."""
    valued = item.get("value") is not None
    p = prov.get(item["instrument"]) if valued else None
    return {"observed_text": _observed(item),
            "precision_text": PRECISION_WORDS.get(item.get("asof_precision")) if valued else None,
            "data_class": p["data_class"] if p else None,
            "confidence": p["confidence"]["level"] if p else None,
            "confidence_reasons": list(p["confidence"]["reasons"]) if p else [],
            "computed": item.get("change_origin") == "computed",
            "changes_text": _changes_text(item) if valued else None}


def _tile(item, sources, prov, causes):
    code = item["instrument"]
    spec = INSTRUMENTS[code]
    src = sources.get(item.get("source_id"))
    tile = {"code": code, "label": spec.label, "unit": spec.unit,
            "source": _link(item["source_id"], src) if src else None,
            "notes": _t(item.get("notes"))} | _quality(item, prov)
    if item.get("value") is None:
        return tile | {"value_text": "Indisponible", "unit": "", "direction": None, "change_text": "",
                       "abs_text": "", "status_text": "Non vérifié"} | _uncollected(code, causes, "status_text")
    change = item.get("change_value")
    if change is None:
        tile.update(direction=None, change_text=_t(item.get("change")) or "")
    else:
        tile.update(direction=direction(shown(change, item["change_unit"]), spec.threshold),
                    change_text=change_text(change, item["change_unit"]))
    tile["value_text"] = number(item["value"], spec.decimals)
    tile["abs_text"] = (abs_text(item["change_abs"], item.get("change_abs_unit", ""), spec.abs_decimals)
                        if item.get("change_abs") is not None else "")
    tile["status_text"] = _t(item.get("status_label")) or status_text(item["status"], item.get("asof"))
    return tile


def _uncollected(code, causes, key):
    """« Non collecté » and its short cause, for an instrument the edition lists as missing (0.4); else nothing."""
    if code not in causes:
        return {}
    return {"value_text": prod_view.NOT_COLLECTED, key: prod_view.REASON_SHORT[causes[code]]}


def _tile_rows(tiles):
    """The tiles in three titled rows of four: equities; rates; currency and commodities."""
    by_code = {t["code"]: t for t in tiles}
    rows = [{"title": title, "tiles": [by_code[c] for c in codes if c in by_code]} for title, codes in TILE_ROWS]
    return [row for row in rows if row["tiles"]]


def _group_word(group, causes):
    """« Non collecté » for a group whose instruments are all listed as missing (0.4), else « Indisponible »."""
    codes = [code for code, spec in INSTRUMENTS.items() if spec.group == group]
    return prod_view.NOT_COLLECTED if all(code in causes for code in codes) else DIRECTION_WORD[None]


def _weather(markets, causes):
    by_group = {}
    for item in markets:
        spec = INSTRUMENTS.get(item["instrument"])
        if spec and item.get("value") is not None and item.get("change_value") is not None:
            by_group.setdefault(spec.group, []).append((item["change_value"], item["change_unit"], spec))
    if not by_group:
        return []
    chips = []
    for group in WEATHER_GROUPS:
        values = by_group.get(group, [])
        if values:
            mean = sum(shown(v, unit) for v, unit, _ in values) / len(values)
            d = direction(mean, values[0][2].threshold)
        else:
            d = None
        # no figures here: the tiles right below already show each change
        word = _group_word(group, causes) if d is None else DIRECTION_WORD[d]
        chips.append({"name": group, "direction": d, "main": word, "detail": ""})
    return chips


def _regime(analytics, cfg):
    """Market regime with its inputs (signs only, no figure) and the descriptive-rule note."""
    reg = (analytics or {}).get("regime")
    if not reg:
        return None
    stand_in = {s["code"]: s["label"] for s in reg.get("substituted") or []}
    inputs = [{"code": code, "label": stand_in.get(code) or _label(code, cfg), "direction": sign,
               "word": SIGN_WORD.get(sign)} for code, sign in reg["inputs"].items()]
    return {"label": reg["label"], "rule": reg["rule"], "inputs": inputs, "known": reg["known"],
            "undetermined": reg["label"] == UNDETERMINED, "note": reg["note"],
            "substitutes": _substitutes_text(reg, cfg)}


def _substitutes_text(block, cfg):
    """« X tient lieu de Y, non collecté. » for the stand-ins a regime or a co-movement used (0.4), else None."""
    used = block.get("substituted") or []
    return " ".join(s["label"] + " tient lieu de « " + _label(s["code"], cfg) + " », non collecté." for s in used) or None


def _morning(items):
    out = []
    for item in items:
        value_text, note = _t(item.get("value_text")) or "", _t(item.get("note")) or ""
        change = item.get("change_value")
        if change is None:
            out.append({"name": _t(item["label"]), "direction": None, "main": value_text, "detail": note})
        else:
            unit = item["change_unit"]
            out.append({"name": _t(item["label"]), "direction": direction(shown(change, unit), morning_threshold(unit)),
                        "main": change_text(change, unit), "detail": _join(value_text, note)})
    return out


def _event_date(event):
    """`date` (0.2), else the Paris date of `asof`; None when neither is readable (some 0.1 editions)."""
    try:
        if event.get("date"):
            return date.fromisoformat(event["date"])
        if event.get("asof"):
            return to_paris(event["asof"]).date()
    except ValueError:
        pass
    return None


def _event_hour(event):
    if event.get("verified") and event.get("asof"):
        try:
            return hour_text(to_paris(event["asof"]))
        except ValueError:
            return None
    return None


def _key_event(report, day, sources):
    ke = report.get("key_event")
    if not ke:
        return None
    event = report["events"][ke["event_index"]]
    when_day = _event_date(event)
    if when_day == day:
        heading, words = "Le rendez-vous clé du jour", "aujourd'hui"
    else:
        heading = "Le prochain rendez-vous clé"
        words = "demain" if when_day == day + timedelta(days=1) else date_words(when_day)
    hour = _event_hour(event)
    when = words + " · " + (hour + " (heure de Paris)" if hour else "heure à vérifier")
    return {"heading": heading, "title": _t(event["title"]), "when": when,
            "why": _t(ke["why"]), "watch": _t(ke["watch"]),
            "links": _links(list(dict.fromkeys((event.get("source_ids") or []) + (ke.get("source_ids") or []))), sources)}


def _sectors_watch(analytics):
    """Names and nature of the sectors of interest only (the detail lives in part 5)."""
    return [{"name": s["name"], "nature_label": s["nature_label"]} for s in (analytics or {}).get("sectors") or []]


# --- part 2: macroeconomic intelligence -------------------------------------------------------

def _blocks(items, sources, themes=False):
    """Claims; consecutive facts of one theme (and one category) are merged, keeping every cited page. ``themes``
    (0.6): the readings and the hypotheses keep their theme too."""
    merged = []
    for item in items:
        kind, theme, category = item["kind"], item.get("theme") or None, prod_view.category(item)
        last = merged[-1] if merged else None
        if (kind == "fact" and theme and last and last["kind"] == "fact" and last["theme"] == theme
                and last["category"] == category):
            last["text"] += " " + _t(item["text"])
            last["ids"] += list(item.get("source_ids") or [])
            continue
        merged.append({"kind": kind, "theme": theme if themes or kind == "fact" else None, "text": _t(item["text"]),
                       "ids": list(item.get("source_ids") or []), "category": category})
    return [{"kind": b["kind"], "theme": b["theme"], "text": b["text"], "links": _links(b["ids"], sources),
             "category": b["category"]} for b in merged]


def _macro(items, sources):
    if not any(item.get("section") for item in items):
        return [{"title": None, "blocks": _blocks(items, sources)}] if items else []
    order, groups = [], {}
    for item in items:
        title = item.get("section") or OTHER_FACTS
        if title not in groups:
            groups[title] = []
            order.append(title)
        groups[title].append(item)
    if OTHER_FACTS in order:
        order.remove(OTHER_FACTS)
        order.append(OTHER_FACTS)
    return [{"title": _t(title), "blocks": _blocks(groups[title], sources)} for title in order]


def _reading(block):
    if not isinstance(block, dict) or not _t(block.get("text")):
        return None
    kind = block.get("kind")
    return {"kind": kind, "label": INTERPRETATION_LABELS.get(kind, "Lecture"), "text": _t(block["text"])}


def _release_details(row):
    """Context of a published release: why it matters, what a higher value means, what was priced in, reaction."""
    reaction = row["reaction"] or {}
    window = " (" + reaction["window"] + ")" if reaction.get("window") else ""
    pairs = (("Pourquoi c'est important : ", row["why"]), ("Une valeur plus haute signifie : ", row["higher_means"]),
             ("Ce que le marché intégrait : ", (row["priced_in"] or {}).get("text")),
             ("Réaction" + window + " : ", reaction.get("text")))
    return [head + _t(text) for head, text in pairs if _t(text)]


def _release_head(row):
    return {"id": row["id"], "label": _t(row["indicator"]), "zone": _t(row["zone"]),
            "period_text": _month_words(row["period"]), "unit_text": "en " + row["unit"] if row["unit"] else None,
            "importance": row["importance"]}


def _published(row, sources):
    return _release_head(row) | {
        "actual": row["actual_text"], "consensus": row["consensus_text"], "previous": row["previous_text"],
        "surprise": row["surprise_text"], "surprise_direction": row["surprise_direction"], "delta": row["delta_text"],
        "reading": _reading(row["interpretation"]), "details": _release_details(row),
        "links": _links(row["source_ids"], sources)}


def _when_words(iso):
    dt = _paris(iso)
    return date_words(dt.date()) + ", " + hour_text(dt) if dt else "date à vérifier"


def _upcoming(row, sources):
    consensus = "consensus : " + row["consensus_text"] if row["consensus_text"] else "consensus non disponible"
    previous = " ; précédent : " + row["previous_text"] if row["previous_text"] else ""
    return _release_head(row) | {
        "when_text": _when_words(row["when"]), "consensus_line": consensus + previous,
        "why": _t(row["why"]), "reading": _reading(row["interpretation"]),
        "links": _links(row["source_ids"], sources)}


def _releases(analytics, sources):
    """(published rows, upcoming rows) from ``macro.release_rows``, already ordered by the engine."""
    rows = (analytics or {}).get("releases") or []
    return ([_published(r, sources) for r in rows if r["status_label"] == PUBLISHED],
            [_upcoming(r, sources) for r in rows if r["status_label"] != PUBLISHED])


# --- part 3: cross-asset -----------------------------------------------------------------------

def _bars(markets):
    pct, pb = [], []
    for code in MARKETS:
        item = next((m for m in markets if m["instrument"] == code), None)
        if not item or item.get("value") is None or item.get("change_value") is None:
            continue
        spec = INSTRUMENTS[code]
        value = item["change_value"]
        bar = (spec.label, value, direction(shown(value, spec.change_unit), spec.threshold))
        (pb if spec.change_unit == "pb" else pct).append(bar)
    pct.sort(key=lambda bar: bar[1], reverse=True)
    return pct, pb


def _type_text(item):
    """« Règlement, échéance février 2027 (ICE) »; None before 0.3."""
    word = DATA_TYPE_WORDS.get(item.get("data_type"))
    contract = item.get("contract") if isinstance(item.get("contract"), dict) else {}
    if word and contract.get("month"):
        word += ", échéance " + _month_words(contract["month"])
        word += " (" + contract["exchange"] + ")" if contract.get("exchange") else ""
    return word


def _level_text(value, spec):
    decimals = spec["decimals"] if isinstance(spec.get("decimals"), int) else 2
    return number(value, decimals) + (NB + spec["unit"] if spec.get("unit") else "")


def _ext_change(item, spec):
    change, unit = item.get("change_value"), item.get("change_unit")
    if not _num(change) or unit not in CHANGE_UNITS:
        return {"direction": None, "change_text": ""}
    threshold = spec["threshold"] if spec.get("threshold") is not None else morning_threshold(unit)
    return {"direction": direction(shown(change, unit), threshold), "change_text": change_text(change, unit)}


def _ext_row(item, sources, prov, cfg, causes, said):
    code = item["instrument"]
    spec = instrument_spec(code, cfg) or {"label": code}
    src = sources.get(item.get("source_id"))
    row = {"code": code, "label": spec["label"], "asset_class": spec.get("asset_class"),
           "source": _link(item["source_id"], src) if src else None, "type_text": _type_text(item),
           "notes": _t(item.get("notes"))} | _quality(item, prov)
    if item.get("value") is None:
        return (row | {"value_text": "Indisponible", "direction": None, "change_text": "", "type_text": None}
                | _uncollected(code, causes, "type_text"))
    return (row | {"value_text": _level_text(item["value"], spec), "changes_text": _changes_text(item, said)}
            | _ext_change(item, spec))


def _markets_ext(report, sources, prov, cfg, causes):
    """Extended markets grouped by asset class, in the configuration's class order (without those of the morning
    band, already on page 1)."""
    said = _all_computed(report)
    rows = [_ext_row(item, sources, prov, cfg, causes, said) for item in prod_view.table_markets(report)]
    known = [key for key, _ in ASSET_CLASSES]
    groups = [(title, [r for r in rows if r["asset_class"] == key]) for key, title in ASSET_CLASSES]
    groups.append((OTHER_CLASS, [r for r in rows if r["asset_class"] not in known]))
    return [{"title": title, "rows": members} for title, members in groups if members]


def _coverage(analytics):
    cov = (analytics or {}).get("coverage")
    if not cov:
        return None
    missing = list(cov["missing"])
    text = (str(len(cov["collected"])) + " instrument(s) de l'univers étendu collecté(s) ; "
            + ("non collectés : " + ", ".join(missing) + "." if missing else "aucun instrument non collecté."))
    return {"collected": len(cov["collected"]), "missing": missing, "text": text}


def _derived(analytics):
    out = []
    for d in (analytics or {}).get("derived") or []:
        decimals = 0 if d["unit"] == "pb" else 2
        out.append({"code": d["code"], "label": _t(d["label"]),
                    "value_text": number(d["value"], decimals) + (NB + d["unit"] if d["unit"] else ""),
                    "text": d["text"], "gap_text": "écart d'heures : " + _hours(d["gap_hours"]),
                    "aligned": d["aligned"]})
    return out


def _alignment(analytics, cfg):
    a = (analytics or {}).get("alignment")
    if not a or a.get("spread_hours") is None:
        return None
    tolerance = cfg["time"]["alignment_tolerance_hours"]
    aligned = a["spread_hours"] <= tolerance
    text = ("Écart maximal entre les heures d'observation : " + _hours(a["spread_hours"]) + ", entre "
            + _label(a["earliest"], cfg) + " et " + _label(a["latest"], cfg) + " (" + str(a["count"])
            + " observations).")
    note = ("Dans la tolérance de " + _hours(tolerance) + "." if aligned else
            "Au-delà de la tolérance de " + _hours(tolerance) + " : toute comparaison entre ces marchés porte "
            "sur des heures différentes.")
    return {"spread_hours": a["spread_hours"], "aligned": aligned, "text": text, "note": note}


def _signs_text(signs, cfg):
    return ", ".join(_label(code, cfg) + " " + SIGN_WORD.get(sign, "indisponible") for code, sign in signs.items())


def _statistics_text(stats):
    if stats.get("insufficient"):
        return "historique insuffisant (n = " + str(stats.get("n", 0)) + ")"
    pairs = ["r(" + pair + ") = " + ("indéfini" if r is None else number(r, 2))
             for pair, r in stats.get("correlations", {}).items()]
    return "corrélation des variations quotidiennes sur n = " + str(stats["n"]) + " : " + " ; ".join(pairs)


def _concomitance_text(conc):
    if conc.get("ok") is None:
        return "indéterminée"
    return ("oui" if conc["ok"] else "non") + " (" + _hours(conc["spread_hours"]) + " d'écart)"


def _unreadable(move):
    return move["match"] == "indéterminé" and any(sign is None for sign in move["observed"].values())


def _comovements(moves, cfg):
    return [{"name": c["name"], "expected_text": _signs_text(c["expected"], cfg),
             "observed_text": _signs_text(c["observed"], cfg), "match_text": MATCH_WORDS.get(c["match"], c["match"]),
             "concomitance_text": _concomitance_text(c["concomitance"]),
             "statistics_text": _statistics_text(c["statistics"]), "alternatives": _texts(c["alternatives"]),
             "note": c["note"], "substitutes": _substitutes_text(c, cfg)} for c in moves]


def _comovements_part(report, analytics, cfg):
    """Co-movements; from 0.4 on, those that cannot be read give one line with what they lack."""
    moves = (analytics or {}).get("comovements") or []
    blind = [c for c in moves if _unreadable(c)] if at_least(report.get("schema_version"), "0.4") else []
    texts = [c["name"] + " (" + ", ".join(_label(code, cfg) for code, sign in c["observed"].items() if sign is None)
             + ")" for c in blind]
    return {"comovements": _comovements([c for c in moves if c not in blind], cfg),
            "comovements_blind": ("Indéterminés, faute d'instrument collecté ou de variation : " + " ; ".join(texts) + "."
                                  if texts else None)}


def _readings(report, sources):
    block = report.get("cross_asset") if isinstance(report.get("cross_asset"), dict) else {}
    return [{"kind": r["kind"], "label": READING_LABELS[r["kind"]], "text": _t(r["text"]),
             "comovement": r.get("comovement"), "alternatives": [a.rstrip(".") for a in _texts(r.get("alternatives"))],
             "links": _links(r.get("source_ids"), sources)} for r in block.get("readings") or []]


def _trend(summary):
    return " · ".join("MM" + str(p) + " : " + pos for p, pos in summary["price_vs_sma"].items() if pos) or None


def _tech_row(code, s, cfg):
    """One row of descriptive indicators; the last close itself is not printed (it is not the edition's level)."""
    spec = instrument_spec(code, cfg) or {}
    unit = s["change_unit"]
    level = (lambda x: None if x is None else _level_text(x, spec))
    return {"code": code, "label": spec.get("label") or code, "n": s["n"], "last_date": _iso_day(s["last_date"]),
            "trend": _trend(s), "rsi": None if s["rsi14"] is None else number(s["rsi14"], 1),
            "macd": None if not s["macd"] else number(s["macd"]["hist"], 2, sign=True),
            "hv20": None if s["hv20"] is None else number(s["hv20"], 1) + NB + unit,
            "momentum": None if s["momentum20"] is None else number(s["momentum20"], 2, sign=True) + NB + unit,
            "support": level(s["support"]), "resistance": level(s["resistance"]),
            "missing": list(s["missing"]), "notes": list(s.get("notes") or [])}


def _technicals(analytics, cfg):
    if analytics is None:
        return None
    tech = analytics.get("technicals") or {}
    if not tech:
        return {"rows": [], "message": NO_TECHNICALS}
    return {"rows": [_tech_row(code, s, cfg) for code, s in tech.items()], "message": None}


# --- part 4: risks and scenarios ----------------------------------------------------------------

def _scenario(entry, sources):
    p = entry["probability"]
    end = " (échéance " + _iso_day(entry["horizon_end"]) + ")" if entry["horizon_end"] else ""
    return entry | {"probability_text": None if p is None else str(p) + NB + "%",
                    "horizon_text": ((entry["horizon"] or "") + end).strip() or None,
                    "links": _links(entry["source_ids"], sources)}


def _risk(sv, version, sources):
    """A risk and its paths; before 0.3 the two legacy paths without note (rendered as before)."""
    note = sv["note"]
    if sv["legacy"]:
        note = MISSING_SCENARIOS if at_least(version, "0.3") else None
    return {"title": sv["title"], "trigger": sv["trigger"], "invalidation": sv["invalidation"],
            "legacy": sv["legacy"], "probabilities_given": sv["probabilities_given"], "note": note,
            "scenarios": [_scenario(s, sources) for s in sv["scenarios"]]}


def _scenarios(report, analytics, version, sources):
    views = (analytics or {}).get("scenarios") or [scenario_view(r, version) for r in report["risks"]]
    return [_risk(sv, version, sources) for sv in views]


def _resolution(item, sources):
    return {"forecast_id": item.get("forecast_id"), "outcome_text": OUTCOME_WORDS.get(item.get("outcome")),
            "evidence": _t(item.get("evidence")), "links": _links(item.get("source_ids"), sources)}


def _score_lines(score):
    """The sample message; the scores themselves only once the sample is sufficient."""
    lines = [score["message"]] if score.get("message") else []
    if score.get("sufficient") and score.get("brier") is not None:
        hit = "indéterminé" if score.get("hit_rate") is None else number(100 * score["hit_rate"], 0) + NB + "%"
        lines.append("Score de Brier : " + number(score["brier"], 3) + " ; log-loss : "
                     + number(score["log_loss"], 3) + " ; scénario le plus probable réalisé : " + hit + ".")
    return lines


def _due(group):
    return (group["group"] + " « " + " ".join(str(group.get("risk_title") or "sans titre").split())
            + " » : horizon échu le " + _iso_day(group["horizon_end"]))


def _learning(report, analytics, sources):
    if analytics is None:
        return None
    ledger = analytics.get("learning")
    resolutions = [_resolution(r, sources) for r in report.get("resolutions") or []]
    if not ledger:
        return {"provided": False, "message": NO_LEDGER, "resolutions": resolutions}
    hypotheses = (ledger.get("hypotheses") or {}).get("message")
    settled = {str(r["forecast_id"]).rpartition(":")[0] for r in resolutions}
    return {"provided": True, "message": None, "resolutions": resolutions,
            "due": [_due(g) for g in ledger.get("due") or [] if g["group"] not in settled],
            "score_lines": _score_lines(ledger.get("score") or {}),
            "hypotheses_lines": [hypotheses] if hypotheses else []}


# --- part 5: sectors, opportunities, registers, portfolio -------------------------------------------

def _sourced(view_block, raw_block, sources):
    if not view_block:
        return None
    return {"text": view_block["text"], "links": _links((raw_block or {}).get("source_ids"), sources)}


def _sector(view, raw, sources):
    return {"name": view["name"], "nature_label": view["nature_label"], "nature_rationale": view["nature_rationale"],
            "catalysts": view["catalysts"], "risks": view["risks"], "exposed": view["exposed"],
            "relative_performance": _sourced(view["relative_performance"], raw.get("relative_performance"), sources),
            "flows": _sourced(view["flows"], raw.get("flows"), sources),
            "links": _links(raw.get("source_ids"), sources)}


def _sectors(report, analytics, sources):
    views = (analytics or {}).get("sectors") or []
    return [_sector(v, raw, sources) for v, raw in zip(views, report.get("sectors") or [])]


def _opportunity(item, raw, valued, sources):
    """A market hypothesis; its reference level points to the table when the instrument is shown there."""
    instrument = item["instrument"]
    reference = (("niveau observé de " + instrument + " dans les tableaux") if instrument in valued
                 else item["reference_text"])
    return {"asset": item["asset"], "move_label": item["move_label"], "thesis": item["thesis"],
            "reference": reference, "conditions": item["conditions"], "risks": item["risks"],
            "invalidation": item["invalidation"], "horizon_text": item["horizon_text"],
            "links": _links(raw.get("source_ids"), sources)}


def _opportunities(report, analytics, sources):
    if analytics is None or "opportunities" in prod_view.absent_blocks(report):
        return None
    opp = analytics["opportunities"]
    raw = (report.get("opportunities") or {}).get("items") or []
    valued = {m["instrument"] for m in report["markets"] + (report.get("markets_ext") or [])
              if m.get("value") is not None}
    items = [_opportunity(i, r, valued, sources) for i, r in zip(opp["items"], raw)]
    return {"status": opp["status"], "statement": opp["statement"] or (None if items else NO_OPPORTUNITY),
            "items": items, "label": opp["label"]}


def _portfolio_register(p, exposures):
    if p["status"] == "inaccessible":
        return "IBKR non accessible : aucune position lue, aucune exposition calculée."
    if exposures:
        return "relevé fourni par l'utilisateur ; expositions calculées et liens avec les scénarios ci-dessous."
    return "relevé fourni par l'utilisateur ; positions et poids ci-dessous."


def _registers(report, opportunities, exposures):
    """The four registers of portfolio_intel.REGISTERS, each with what this edition holds."""
    count = len((opportunities or {}).get("items") or [])
    hypotheses = (str(count) + " hypothèse(s), chacune avec ses conditions et son invalidation." if count
                  else ABSENT_REGISTER if "opportunities" in prod_view.absent_blocks(report)
                  else "aucune hypothèse formulée pour cette édition.")
    written = {"summary", "macro", "risks"} - prod_view.absent_blocks(report)
    texts = ("parties 1 à 4 : faits sourcés, lectures attribuées, corrélations observées et scénarios." if written
             else "données sourcées et calculs ; les blocs rédigés absents sont listés en partie 6.",
             _portfolio_register(report["portfolio"], exposures), hypotheses,
             NO_RECOMMENDATION.removeprefix(REGISTERS[3] + ". "))
    return [{"name": name, "text": text} for name, text in zip(REGISTERS, texts)]


def _weights(mapping):
    return [(label, number(value, 2) + NB + "%") for label, value in mapping.items()]


def _exposures(analytics):
    exp = (analytics or {}).get("exposures")
    if not exp:
        return None
    links = [{"ticker": x["ticker"], "risk": _t(x["risk"]), "scenario": x["scenario"], "matched": x["matched"]}
             for x in analytics.get("scenario_links") or []]
    return {"base": exp["base_currency"], "by_currency": _weights(exp["by_currency"]),
            "by_sector": _weights(exp["by_sector"]), "by_asset_class": _weights(exp["by_asset_class"]),
            "top5": [(t, number(w, 2) + NB + "%") for t, w in exp["top5"]],
            "hhi": None if exp["hhi"] is None else number(exp["hhi"], 4),
            "rate_sensitivity": None if exp["rate_sensitivity"] is None else number(exp["rate_sensitivity"], 2),
            "unconverted": list(exp["unconverted"]), "warnings": list(exp["warnings"]), "links": links}


# --- part 6: agenda, provenance, sources, limits ---------------------------------------------------

def _timeline(report, day):
    entries = []
    key_index = (report.get("key_event") or {}).get("event_index")
    for n, event in enumerate(report["events"]):
        when = _event_date(event)
        if when is not None:
            entries.append((when, event["title"], _event_hour(event) or "heure à vérifier", n == key_index))
    for item in report.get("agenda") or []:
        verified = item.get("time_verified") and item.get("when")
        entries.append((date.fromisoformat(item["date"]), item["title"],
                        item["when"] if verified else "heure à vérifier", False))
    if not entries:
        return None
    days = []
    for i in range(TIMELINE_DAYS):
        d = day + timedelta(days=i)
        days.append({"date": d.isoformat(), "label": day_label(d), "weekend": d.weekday() >= 5, "today": i == 0})
    items, outside = [], []
    for when, title, sub, key in entries:
        offset = (when - day).days
        if 0 <= offset < TIMELINE_DAYS:
            items.append({"day": offset, "title": _t(title), "sub": _t(sub), "key": key})
        else:
            outside.append(_t(title) + " (" + when.strftime("%d/%m") + ")")
    return {"days": days, "items": items, "outside": outside}


def _events(report, sources):
    out = []
    for event in report["events"]:
        when_day = _event_date(event)
        hour = _event_hour(event)
        out.append({"day": str(when_day.day) if when_day else "",
                    "month": month_abbr(when_day) if when_day else "",
                    "title": _t(event["title"]), "when": hour + " (heure de Paris)" if hour else None,
                    "impact": _t(event.get("impact")) or "", "verified": bool(event.get("verified")),
                    "links": _links(event.get("source_ids"), sources)})
    return out


def _check_text(check, sources):
    src = sources.get(check.get("source_id"))
    name = _org(src) if src else str(check.get("source_id"))
    return name + (" concordant" if check.get("agrees") else " divergent")


def _discrepancy_text(item, sources, spec):
    """The documented gap of a contradicted value: the divergent value (its only place) and the note."""
    gap = (item.get("verification") or {}).get("discrepancy")
    if not isinstance(gap, dict):
        return _t(gap)
    src = sources.get(gap.get("source_id"))
    value = _level_text(gap["value"], spec) if _num(gap.get("value")) else None
    head = "valeur divergente : " + value + (" (" + _org(src) + ")" if src else "") if value else None
    return _join(head, _t(gap.get("note")))


def _verification(item, sources, spec):
    ver = item.get("verification") or {}
    word = VERIFICATION_WORDS.get(ver.get("status"))
    if not word:
        return None
    checks = [_check_text(c, sources) for c in ver.get("checks") or [] if isinstance(c, dict)]
    text = word + (" ; recoupements : " + ", ".join(checks) if checks else "")
    gap = _discrepancy_text(item, sources, spec) if ver["status"] == "contradicted" else None
    return text + (" ; " + gap if gap else "")


def _confidence_text(p):
    return p["confidence"]["level"] + " — " + " ; ".join(p["confidence"]["reasons"]) if p else None


def _collected(item, src):
    dt = _paris(item.get("collected_at") or (src or {}).get("retrieved_at"))
    return _day_hour(dt) if dt else None


def _origins(src, p, cfg):
    if p and p.get("origins"):
        return ", ".join(p["origins"])
    return origin_of(src, cfg) if src else None


def _provenance_row(item, sources, prov, cfg):
    """Provenance of one market, without its level or change (those live in the tiles or the extended table)."""
    code = item["instrument"]
    spec = instrument_spec(code, cfg) or {"label": code}
    row = {"code": code, "label": spec["label"], "notes": _t(item.get("notes"))}
    if item.get("value") is None:
        return row | {"type_text": None, "observed": "indisponible", "collected": None, "source": None,
                      "origins": None, "verification": None, "confidence": None, "basis": None}
    src, p, quality = sources.get(item.get("source_id")), prov.get(code), _quality(item, prov)
    return row | {"type_text": _type_text(item) or status_text(item.get("status"), None),
                  "observed": _join(quality["observed_text"], quality["precision_text"]),
                  "collected": _collected(item, src), "source": _link(item["source_id"], src) if src else None,
                  "origins": _origins(src, p, cfg), "verification": _verification(item, sources, spec),
                  "confidence": _confidence_text(p), "basis": _t(item.get("comparison_basis"))}


def _provenance(report, sources, prov, cfg, causes):
    """One row per market; an instrument listed as missing (0.4) has no provenance: named on one line apart."""
    items = report["markets"] + (report.get("markets_ext") or [])
    return [_provenance_row(item, sources, prov, cfg) for item in items if item["instrument"] not in causes]


def _provenance_absent(report, cfg, causes):
    items = report["markets"] + (report.get("markets_ext") or [])
    labels = [_label(i["instrument"], cfg) for i in items if i["instrument"] in causes]
    return ("Non collectés (causes ci-dessous, « Limites des données ») : " + ", ".join(labels) + "."
            if labels else None)


def _provenance_notes(rows, merged):
    """(label, comparison basis and notes) per market; ``merged`` (automated edition) joins the markets
    that share the same text, since the code writes one basis for a whole collection."""
    notes = [(r["label"], _joined(r["basis"] and "Base : " + r["basis"], r["notes"])) for r in rows]
    notes = [(label, text) for label, text in notes if text]
    if not merged:
        return notes
    by_text = {}
    for label, text in notes:
        by_text.setdefault(text, []).append(label)
    return [(", ".join(labels), text) for text, labels in by_text.items()]


def _joined(*parts):
    return " — ".join(p for p in parts if p)


def _published_text(source, day):
    precision = source.get("published_precision")
    if precision == "unknown":
        return "date de publication inconnue"
    if precision == "date":
        try:
            return "publiée le " + publication_day(source.get("published_at")).strftime("%d/%m") + " (heure inconnue)"
        except ValueError:
            return None
    dt = _paris(source.get("published_at"))
    return "publiée le " + _moment(dt, day) if dt else None


def _source_item(s, cfg, day):
    org, origin = _t(_org(s)), origin_of(s, cfg)
    retrieved = _paris(s.get("retrieved_at"))
    return {"id": s["id"], "org": org, "title": _t(s.get("title", "").partition(" - ")[2].strip()), "url": s["url"],
            "origin": _t(origin) if origin and origin.casefold() != (org or "").casefold() else None,
            "published_text": _published_text(s, day),
            "retrieved_text": "consultée le " + _moment(retrieved, day) if retrieved else None,
            "read_mode_text": READ_MODE_WORDS.get(s.get("read_mode"))}


def _by_org(members):
    """The sources, those of one organisation together (its first one gives the place)."""
    order = {}
    for s in members:
        order.setdefault(_org(s), len(order))
    return sorted(members, key=lambda s: order[_org(s)])


def _sources(items, cfg, day, numbered=False, by_org=False):
    """Sources by class, each source id once, with its publication, consultation, read mode and origin;
    ``numbered`` (0.4 editions with headlines) numbers them in reading order, ``by_org`` (0.6) keeps the
    pages of one organisation together."""
    unique, seen = [], set()
    for s in items:
        if s["id"] not in seen:
            seen.add(s["id"])
            unique.append(s)
    groups = []
    for kind, name in SOURCE_GROUPS:
        members = [s for s in unique if (s.get("kind") if s.get("kind") in KNOWN_KINDS else None) == kind]
        members = _by_org(members) if by_org else members
        if members:
            groups.append({"group": name, "items": [_source_item(s, cfg, day) for s in members]})
    for n, item in enumerate([item for group in groups for item in group["items"]], 1):
        item["number"] = n if numbered else None
    return groups


def _failure(entry, words, day):
    at = _paris(entry.get("at"))
    return {"status": words.get(entry.get("status"), str(entry.get("status"))), "url": entry.get("url"),
            "at": _clock(at, day) if at else None, "note": _t(entry.get("note"))}


def _collection(edition, day):
    """Collection log: count per status and every entry that did not succeed."""
    coll = edition.get("collection")
    if not isinstance(coll, dict):
        return None
    log = [e for e in coll.get("log") or [] if isinstance(e, dict)]
    counts, words = Counter(e.get("status") for e in log), dict(LOG_WORDS)
    opened, budget = coll.get("pages_opened"), coll.get("budget_pages")
    pages = (str(opened) + " pages ouvertes" + (" sur " + str(budget) + " prévues" if budget is not None else "")
             if opened is not None else None)
    failures = [e for e in log if e.get("status") != "ok"]
    return {"counts_text": " · ".join(w + " : " + str(counts[k]) for k, w in LOG_WORDS if counts[k]) or "aucune entrée",
            "failures": [_failure(e, words, day) for e in failures], "pages_text": pages,
            "grouped": len(failures) > MAX_LISTED_FAILURES, "failure_groups": _failure_groups(failures, words)}


MAX_LISTED_FAILURES = 8   # beyond this, failures are summarised by status and site (full log in the JSON)


def _failure_groups(failures, words):
    """[{status, count, sites}] in the order of LOG_WORDS; sites are unique host names, in order."""
    groups = []
    for key, word in LOG_WORDS:
        sites = []
        entries = [e for e in failures if e.get("status") == key]
        for e in entries:
            host = urlparse(e.get("url") or "").netloc.lower()
            host = host[4:] if host.startswith("www.") else host
            if host and host not in sites:
                sites.append(host)
        if entries:
            groups.append({"status": word, "count": len(entries), "sites": sites})
    return groups


def _limits(report, cfg, prov, coverage, alignment):
    """What the edition lacks: unavailable or uncollected markets, weak data, timing gaps, summary reads."""
    items = report["markets"] + (report.get("markets_ext") or [])
    lines, listed = prod_view.missing_lines(report, cfg), prod_view.missing_instruments(report)
    missing = [_label(i["instrument"], cfg) for i in items
               if i.get("value") is None and i["instrument"] not in listed]
    if missing:
        lines.append("Indisponibles : " + ", ".join(missing) + ".")
    if coverage and coverage["missing"]:
        lines.append("Univers étendu : " + str(len(coverage["missing"])) + " instrument(s) non collecté(s), liste en "
                     "partie 3." if prod_view.is_automated(report)
                     else "Non collectés (univers étendu) : " + ", ".join(coverage["missing"]) + ".")
    weak = [_label(code, cfg) + " (" + " ; ".join(p["confidence"]["reasons"]) + ")"
            for code, p in prov.items() if p["confidence"]["level"] == "faible"]
    if weak:
        lines.append("Confiance faible : " + ", ".join(weak) + ".")
    if alignment and not alignment["aligned"]:
        lines.append("Observations non simultanées au-delà de la tolérance (voir la simultanéité, partie 3).")
    summaries = [_org(s) for s in report["sources"] if s.get("read_mode") == "summary"]
    if summaries:
        lines.append("Lues en résumé seulement, aucun chiffre publiable : " + ", ".join(summaries) + ".")
    if _t(report["edition"].get("notes")):
        lines.append("Notes de l'édition : " + _t(report["edition"]["notes"]))
    return lines


def _collection_text(coll, day):
    start, end = _paris(coll.get("started_at")), _paris(coll.get("ended_at"))
    if not (start and end):
        return None
    pages, budget = coll.get("pages_opened"), coll.get("budget_pages")
    extra = (" · " + str(pages) + " pages ouvertes sur " + str(budget) + " prévues"
             if pages is not None and budget is not None else "")
    return "de " + _clock(start, day) + " à " + _clock(end, day) + extra


def _calendar(report, asof, day):
    """Edition timeline: cutoff, period, collection, production, generation, code and schema versions."""
    edition = report["edition"]
    period, produced = _paris(edition.get("period_start")), _paris(edition.get("produced_at"))
    generated = _paris(report.get("generated_at"))
    shown = (lambda dt: "le " + _moment(dt, day) if dt.date() != day and at_least(report.get("schema_version"), "0.4")
             else _clock(dt, day))
    rows = [("Données arrêtées (cutoff)", date_words(day) + " " + str(day.year) + " à " + hour_text(asof)),
            ("Période couverte", "depuis le " + date_words(period.date()) + " à " + hour_text(period) if period else None),
            ("Collecte", _collection_text(edition.get("collection") or {}, day)),
            ("Rédaction terminée", shown(produced) if produced else None),
            ("Rapport généré", shown(generated) if generated else None),
            ("Version du code", report.get("code_version")),
            ("Schéma du snapshot", report.get("schema_version", "0.1"))]
    return [{"label": label, "value": value} for label, value in rows if value]


# --- assembly ---------------------------------------------------------------------------------------

def _present(view, name):
    if name == "bars":
        return bool(view["bars_pct"] or view["bars_pb"])
    if name == "comovements":
        return bool(view["comovements"] or view["comovements_blind"])
    return bool(view.get(name))


def _parts(view, part_blocks=PART_BLOCKS):
    return [{"number": n, "title": title, "blocks": [b for b in blocks if _present(view, b)]}
            for n, (title, blocks) in enumerate(zip(PART_TITLES, part_blocks), 1)]


def _dashboard(report, ctx):
    sources, markets, causes = ctx["sources"], report["markets"], ctx["causes"]
    by_code = {m["instrument"]: m for m in markets}
    tiles = [_tile(by_code[code], sources, ctx["prov"], causes) for code in MARKETS if code in by_code]
    diag, watch, morning = report.get("diagnostic"), report.get("watchlist") or [], report.get("morning") or []
    said = _all_computed(report)
    for tile in tiles if said else ():
        tile["changes_text"] = tile["changes_text"] and _changes_text(by_code[tile["code"]], said)
    return {
        "tile_note": prod_view.COMPUTED_NOTE if said else None,
        "degraded": prod_view.degraded(report),
        "diagnostic": {"text": _t(diag["text"]), "links": _links(diag.get("source_ids"), sources)} if diag else None,
        "regime": _regime(ctx["analytics"], ctx["cfg"]), "weather": _weather(markets, causes),
        "tiles": tiles, "tile_rows": _tile_rows(tiles), "morning": _morning(morning),
        "morning_links": _links([ref for m in morning for ref in m.get("source_ids", [])], sources),
        "key_event": _key_event(report, ctx["day"], sources),
        "watchlist": [{"name": _t(w["name"]), "direction": w["direction"], "move": _t(w["move_text"]),
                       "reason": _t(w["reason"])} for w in watch],
        "watch_links": _links([ref for w in watch for ref in w.get("source_ids", [])], sources),
        "sectors_watch": _sectors_watch(ctx["analytics"]),
        "notes": [(INSTRUMENTS[code].label, _t(by_code[code]["notes"])) for code in MARKETS
                  if by_code.get(code, {}).get("notes")],
    }


def _macro_part(report, ctx):
    published, upcoming = _releases(ctx["analytics"], ctx["sources"])
    numbers = {s["id"]: s["number"] for group in ctx["source_groups"] for s in group["items"]}
    headlines, more = prod_view.headlines(report, ctx["sources"], numbers, ctx["cfg"])
    automated = prod_view.is_automated(report)
    bare = automated and all(not (r["details"] or r["reading"]) for r in published)
    release_links = _links([ref for r in (ctx["analytics"] or {}).get("releases") or [] if r["status_label"] == PUBLISHED
                            for ref in r["source_ids"]], ctx["sources"]) if bare else []
    for row in published if bare else ():
        row["links"] = []                       # named once, under the table
    no_consensus = automated and all(r["consensus"] is None for r in published)
    return {"releases": published, "release_links": release_links, "no_consensus": no_consensus,
            "headlines": headlines, "headlines_more": more, "macro": _macro(report["macro"], ctx["sources"]), "upcoming": upcoming}


def _cross_part(report, ctx):
    sources, analytics, cfg = ctx["sources"], ctx["analytics"], ctx["cfg"]
    bars_pct, bars_pb = _bars(report["markets"])
    if prod_view.is_automated(report):          # one bar compares nothing
        bars_pct, bars_pb = (bars if len(bars) > 1 else [] for bars in (bars_pct, bars_pb))
    current = analytics is not None
    return {"summary": _blocks(report["summary"], sources, at_least(ctx["version"], "0.6")), "bars_pct": bars_pct, "bars_pb": bars_pb,
            "markets_ext": _markets_ext(report, sources, ctx["prov"], cfg, ctx["causes"]) if current else [],
            "coverage": _coverage(analytics), "derived": _derived(analytics), "alignment": _alignment(analytics, cfg),
            "readings": _readings(report, sources) if current else [],
            "technicals": _technicals(analytics, cfg)} | _comovements_part(report, analytics, cfg)


def _risk_part(report, ctx):
    sources, analytics = ctx["sources"], ctx["analytics"]
    cross = report.get("cross_signal")
    if isinstance(cross, dict):
        cross = cross.get("text")
    return {"risks": [{"title": _t(r["title"]), "trigger": _t(r.get("trigger")), "downside": _t(r.get("downside")),
                       "upside": _t(r.get("upside")), "invalidation": _t(r.get("invalidation"))}
                      for r in report["risks"]],
            "scenarios": _scenarios(report, analytics, ctx["version"], sources), "cross_signal": _t(cross),
            "learning": _learning(report, analytics, sources)}


def _portfolio_part(report, ctx):
    sources, analytics = ctx["sources"], ctx["analytics"]
    opportunities, exposures = _opportunities(report, analytics, sources), _exposures(analytics)
    return {"sectors": _sectors(report, analytics, sources), "opportunities": opportunities,
            "registers": _registers(report, opportunities, exposures), "portfolio": report["portfolio"],
            "exposures": exposures}


def _sources_part(report, ctx, cross):
    sources, cfg, day = ctx["sources"], ctx["cfg"], ctx["day"]
    provenance = _provenance(report, sources, ctx["prov"], cfg, ctx["causes"])
    return {"timeline": _timeline(report, day), "events": _events(report, sources), "provenance": provenance,
            "provenance_absent": _provenance_absent(report, cfg, ctx["causes"]),
            "provenance_notes": _provenance_notes(provenance, prod_view.is_automated(report)),
            "sources": ctx["source_groups"], "collection": _collection(report["edition"], day),
            "limits": _limits(report, cfg, ctx["prov"], cross["coverage"], cross["alignment"]),
            "calendar": _calendar(report, ctx["asof"], day), "production": prod_view.production_lines(report),
            "warnings": report.get("quality_warnings", [])}


def _failed(report, asof, day, cfg):
    """Display model of a failed edition (0.4): the header and its diagnosis, nothing else."""
    view = _header(report, asof, day) | {"degraded": None, "failure": prod_view.failure(report, cfg),
                                         "collection": _collection(report["edition"], day)}
    view["parts"] = [{"number": None, "title": prod_view.FAILED_PART, "blocks": ["failure"]}]
    return view


def build_view(report, cfg=None):
    """Display model of a validated report: every block by key, plus ``parts`` (the six parts of
    ARCHITECTURE_CIBLE §4 in order, each with its number, title and the names of its present blocks).
    ``cfg`` (labels, units, tolerances, origins) defaults to ``config.get_config()``. A failed edition
    has one part, its diagnosis (``failure``)."""
    asof, day = to_paris(report["edition"]["asof"]), edition_day(report["edition"]["asof"])
    version = report.get("schema_version", "0.1")
    cfg = config_for(version, cfg)
    if prod_view.is_failed(report):
        return _failed(report, asof, day, cfg)
    final = at_least(version, "0.6")
    if final:
        from . import view_final                # imported here: the older editions do without it
        report = view_final.clean(report)
    ctx = {"asof": asof, "day": day, "version": version, "cfg": cfg,
           "sources": {s["id"]: s for s in report["sources"]}, "prov": report.get("provenance") or {},
           "analytics": report.get("analytics") if at_least(version, "0.3") else None,
           "causes": prod_view.missing_instruments(report),
           "source_groups": _sources(report["sources"], cfg, day, by_org=final, numbered=final or (
               at_least(version, "0.4") and bool(report.get("headlines"))))}
    cross = _cross_part(report, ctx)
    view = (_header(report, asof, day) | _dashboard(report, ctx) | _macro_part(report, ctx) | cross
            | _risk_part(report, ctx) | _portfolio_part(report, ctx) | _sources_part(report, ctx, cross))
    view["category_legend"], view["layout"] = prod_view.category_legend(view), "standard"
    if final:
        words = {row["code"]: row for row in view["provenance"]}
        view = view_final.overlay(view, report, ctx, lambda ids: _links(ids, ctx["sources"]), words)
    view["parts"] = _parts(view, view_final.PART_BLOCKS if final else PART_BLOCKS)
    return view_final.arrange(view) if final else view
