"""Dossier given to the model: the computed report and the grounded facts, as referenced entries.

Every entry carries a reference (``F1``, ``MK3``…), what the model may quote (``view``), the figures reserved to the
tables (``levels``) and the snapshot sources that prove it. A written text cites references; the code turns them into
``source_ids`` and into the only figures the text may quote. No value is computed here that the report does not hold.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from ..config import instrument_spec
from ..crossasset import signs
from ..fmt import change_text, date_words, edition_day, hour_text, number, to_paris
from ..macro import change_vs_previous, release_rows
from ..schema_v2 import _iso_date
from .categories import LABELS
from .entries import Entry, compact, is_number
from .grounding import add_text, add_value, new_grounds, plain
from .quantview import horizon_rows, mover_entries, quant_entries

MOVES = {1: "hausse", -1: "baisse", 0: "stable", None: "variation inconnue"}
HORIZON_DAYS = (7, 14, 30, 90)
MAX_HEADLINES = 15
MIN_NAME = 4                   # shorter market names (« Or ») are ordinary words: no direction check on them
_HORIZON_LABELS = (("5d", "sur_5_seances"), ("mtd", "depuis_le_debut_du_mois"), ("ytd", "depuis_le_debut_de_l_annee"),
                   ("1y", "sur_un_an"), ("dist_high_52w", "ecart_au_plus_haut_52_semaines"),
                   ("dist_low_52w", "ecart_au_plus_bas_52_semaines"))
_CHANGE_UNITS = ("%", "pb", "pts")
_HORIZON_DECIMALS = {"%": 1, "pb": 0, "pts": 1}


# --- markets -------------------------------------------------------------------------------

def _horizon_texts(row):
    """Changes over the computed horizons, in the unit of the row; nothing for a unit the dossier does not know."""
    unit = row.get("unit")
    if unit not in _HORIZON_DECIMALS:
        return {}
    return {label: number(row[key], _HORIZON_DECIMALS[unit], sign=True) + " " + unit
            for key, label in _HORIZON_LABELS if is_number(row.get(key))}


def _change_texts(item):
    labels = {"1w": "sur_une_semaine", "1m": "sur_un_mois"}
    return {labels[key]: change_text(entry["value"], entry["unit"]) for key, entry in (item.get("changes") or {}).items()
            if key in labels and isinstance(entry, dict) and is_number(entry.get("value"))
            and entry.get("unit") in _CHANGE_UNITS}


def _market_levels(item, spec):
    unit = spec.get("unit") or ""
    levels = {"niveau": number(item["value"], 2 if spec.get("decimals") is None else spec["decimals"])
              + (" " + unit if unit else "")}
    if is_number(item.get("change_value")) and item.get("change_unit") in _CHANGE_UNITS:
        levels["variation"] = change_text(item["change_value"], item["change_unit"])
    return levels


def _session(item, horizon, cfg):
    """(view, level, sign) of the last finished session, for a market shown at its price of the morning."""
    session, unit = (horizon or {}).get("session"), (horizon or {}).get("unit")
    if not isinstance(session, dict) or not is_number(session.get("change")) or unit not in _CHANGE_UNITS:
        return {}, {}, None
    sign = signs({item["instrument"]: item | {"change_value": round(session["change"], 2), "change_unit": unit}}, cfg).get(
        item["instrument"])
    day = date_words(date.fromisoformat(session["date"]))
    return ({"seance_precedente": MOVES[sign] + " (" + day + ")"},
            {"seance_precedente": change_text(session["change"], unit)}, sign)


def _market_entry(ref, kind, item, sign, horizon, report, cfg):
    spec = instrument_spec(item["instrument"], cfg) or {"label": item["instrument"]}
    confidence = ((report.get("provenance") or {}).get(item["instrument"]) or {}).get("confidence") or {}
    view = {"ref": ref, "instrument": spec["label"], "classe": spec.get("asset_class"), "mouvement": MOVES[sign],
            "observation": date_words(to_paris(item["asof"]).date()) if item.get("asof") else None,
            "confiance": confidence.get("level")} | (_horizon_texts(horizon or {}) or _change_texts(item))
    session, level, before = _session(item, horizon, cfg)
    return Entry(ref, kind, compact(view | session), [item["source_id"]], _market_levels(item, spec) | level,
                 data={"code": item["instrument"], "label": spec["label"], "sign": sign, "session_sign": before,
                       "value": item["value"], "asof": item.get("asof")})


def _markets(report, quant, cfg):
    out = []
    horizons = horizon_rows(quant)
    for block, kind, prefix in (("markets", "market", "MK"), ("markets_ext", "ext", "MX")):
        items = [item for item in report.get(block) or [] if item.get("value") is not None and item.get("source_id")]
        sign_of = signs({item["instrument"]: item for item in items}, cfg)
        out += [_market_entry(prefix + str(n), kind, item, sign_of.get(item["instrument"]),
                              horizons.get(item["instrument"]), report, cfg) for n, item in enumerate(items, 1)]
    return out


# --- macro, spreads, regime -------------------------------------------------------------------

def _against(value, words):
    return words[0] if value > 0 else words[1] if value < 0 else words[2]


def _consensus_word(row):
    direction = row["surprise_direction"]
    if direction is None:
        return "consensus non disponible"
    return _against(direction, ("au-dessus du consensus", "en dessous du consensus", "conforme au consensus"))


def _release_view(ref, row, release):
    delta, when = change_vs_previous(release), row["when"]
    return {"ref": ref, "indicateur": row["indicator"], "zone": row["zone"], "periode": row["period"],
            "statut": row["status_label"], "importance": row["importance"],
            "date": date_words(to_paris(when).date()) if when else None,
            "lecture": _consensus_word(row) if row["actual_text"] else None,
            "face_au_precedent": _against(delta, ("en hausse", "en baisse", "inchangé")) if delta is not None else None,
            "sens_economique": row["higher_means"], "interet": row["why"], "actifs_sensibles": row["sensitive"]}


def _release_entry(ref, row, release):
    levels = {"realise": row["actual_text"], "consensus": row["consensus_text"], "precedent": row["previous_text"],
              "surprise": row["surprise_text"], "unite": row["unit"]}
    return Entry(ref, "release", compact(_release_view(ref, row, release)), row["source_ids"], compact(levels),
                 data={"id": row["id"], "when": row["when"], "published": row["actual_text"] is not None,
                       "has_consensus": row["consensus_text"] is not None})


def _releases(report):
    releases = report.get("releases") or []
    by_id = {release.get("id"): release for release in releases}
    return [_release_entry("RL" + str(n), row, by_id[row["id"]]) for n, row in enumerate(release_rows(releases), 1)]


def _market_sources(codes, markets):
    found = [entry.source_ids[0] for entry in markets if entry.data["code"] in codes and entry.source_ids]
    return list(dict.fromkeys(found))


def _spreads(analytics, markets):
    return [Entry("SP" + str(n), "spread", {"ref": "SP" + str(n), "ecart": item["label"]},
                  _market_sources(item["inputs"], markets),
                  {"valeur": number(item["value"], 0 if item["unit"] == "pb" else 2) + " " + (item["unit"] or "")})
            for n, item in enumerate(analytics.get("derived") or [], 1)]


def _regime(analytics, markets):
    regime = analytics.get("regime")
    if not regime:
        return []
    view = {"ref": "RG1", "regime": regime["label"], "regle": regime["rule"], "note": regime["note"]}
    return [Entry("RG1", "regime", compact(view), _market_sources(list(regime["inputs"]), markets))]


def _comovements(analytics, markets):
    words = {True: "observations concomitantes", False: "observations non concomitantes"}
    return [Entry("CM" + str(n), "comovement",
                  compact({"ref": "CM" + str(n), "nom": item["name"], "configuration_observee": item["match"],
                           "concomitance": words.get((item.get("concomitance") or {}).get("ok")),
                           "explications_de_rechange": item["alternatives"]}),
                  _market_sources(list(item["expected"]), markets), data={"name": item["name"]})
            for n, item in enumerate(analytics.get("comovements") or [], 1)]


# --- calendar, headlines, facts ---------------------------------------------------------------------

def _event_entry(ref, item, index, day):
    moment = to_paris(item["asof"]) if item.get("asof") else None
    hour = hour_text(moment) if moment else (item.get("when") if item.get("time_verified") else None)
    view = {"ref": ref, "titre": item["title"], "date": date_words(day),
            "heure": hour + " (heure de Paris)" if hour else "heure non vérifiée", "zone": item.get("zone"),
            "importance": item.get("importance"), "impact": item.get("impact"),
            "prioritaire": True if index is not None else None}
    return Entry(ref, "event", compact(view), list(item.get("source_ids") or []),
                 data={"index": index, "date": day.isoformat(), "asof": item.get("asof")})


def _events(snapshot):
    """The priority events (three, fewer in a degraded edition), then the agenda."""
    events, out = snapshot.get("events") or [], []
    for n, item in enumerate(list(events) + list(snapshot.get("agenda") or [])):
        day = _iso_date(item.get("date"))
        if day is not None:
            out.append(_event_entry("EV" + str(len(out) + 1), item, n if n < len(events) else None, day))
    return out


def _headlines(snapshot):
    return [Entry("HL" + str(n), "headline",
                  compact({"ref": "HL" + str(n), "titre": item["title"], "organisme": item.get("publisher"),
                           "langue": item.get("lang")}), [item["source_id"]] if item.get("source_id") else [])
            for n, item in enumerate((snapshot.get("headlines") or [])[:MAX_HEADLINES], 1)]


def _fact_entry(ref, fact):
    view = {"ref": ref, "texte": fact["text"], "nature": "interprétation" if fact["kind"] == "interpretation" else "fait",
            "categorie": LABELS[fact["category"]], "attribution": fact.get("attribution"), "theme": fact.get("theme"),
            "section": fact.get("section"), "zone": fact.get("zone"), "secteur": fact.get("sector"),
            "societe": fact.get("company")}
    return Entry(ref, "fact", compact(view), list(fact["source_ids"]), category=fact["category"],
                 attribution=fact.get("attribution") or "", fact_kind=fact["kind"],
                 extracts=tuple(e["extract"] for e in fact.get("evidence") or []), data={"id": fact.get("id")})


def _facts(facts):
    return [_fact_entry("F" + str(n), fact) for n, fact in enumerate((f for f in facts if not f.get("mover")), 1)]


# --- dossier -------------------------------------------------------------------------------------------

_SECTIONS = (("market", "marches"), ("ext", "marches_etendus"), ("release", "publications"), ("spread", "ecarts"),
             ("regime", "regime"), ("comovement", "comouvements"), ("quant", "mesures"), ("mover", "valeurs_en_mouvement"),
             ("event", "calendrier"), ("fact", "faits"), ("headline", "communiques_officiels"),
             ("forecast", "anticipations_echues"))


class Dossier:
    """Entries by reference, and what each set of references allows a text to quote."""

    def __init__(self, entries, header, base, cfg):
        self.entries = {entry.ref: entry for entry in entries}
        self.header, self._base, self.cfg = header, base, cfg

    def of(self, kind):
        return [entry for entry in self.entries.values() if entry.kind == kind]

    def unknown(self, refs):
        return [ref for ref in refs if ref not in self.entries]

    def sources(self, refs):
        """Snapshot source ids behind the references, in order, without duplicates."""
        return list(dict.fromkeys(sid for ref in refs for sid in self.entries[ref].source_ids))

    def horizons(self):
        return self.header["horizons_autorises"]

    def signs(self):
        """[(plain names, 1 or -1)] of the markets that moved, for the direction check. A market that went one way in
        the last session and the other way this morning is left out: both directions are true of it."""
        out = []
        for entry in self.of("market") + self.of("ext"):
            if entry.data["sign"] in (1, -1) and entry.data["session_sign"] != -entry.data["sign"]:
                names = {plain(entry.data["label"]), plain(entry.data["code"])}
                names = sorted(name for name in names if len(name) >= MIN_NAME)
                out += [(names, entry.data["sign"])] if names else []
        return out

    def grounds(self, refs, levels=False):
        """``Grounds`` of a text that cites ``refs``: the dates of the edition, and those entries only."""
        out = new_grounds(self.cfg)
        out.days, out.hours, out.years = set(self._base.days), set(self._base.hours), set(self._base.years)
        for ref in refs:
            entry = self.entries[ref]
            add_value(out, {key: value for key, value in entry.view.items() if key != "ref"})
            for extract in entry.extracts:
                add_text(out, extract)
            if levels:
                add_value(out, entry.levels)
        return out

    def is_empty(self):
        """True when there is neither a market with a known move, nor a publication, nor a fact to write about."""
        moved = [e for e in self.of("market") + self.of("ext") if e.data["sign"] is not None]
        return not moved and not self.of("fact") and not self.of("release")

    def view(self, levels=True):
        """What the model reads."""
        out = dict(self.header)
        for kind, name in _SECTIONS:
            entries = [entry.view for entry in self.of(kind)]
            if entries:
                out[name] = entries
        reserved = {entry.ref: entry.levels for entry in self.entries.values() if entry.levels}
        if levels and reserved:
            out["niveaux_reserves"] = reserved
        return out

    def text(self, levels=True):
        return json.dumps(self.view(levels), ensure_ascii=False, indent=1)


def _horizon_dates(day, events):
    days = {day + timedelta(days=n) for n in HORIZON_DAYS}
    days |= {_iso_date(entry.data["date"]) for entry in events if _iso_date(entry.data["date"]) >= day}
    return sorted(d.isoformat() for d in days)


def _not_collected(report, cfg):
    absent = [(instrument_spec(item["instrument"], cfg) or {}).get("label") or item["instrument"]
              for item in report.get("markets") or [] if item.get("value") is None]
    return absent + list(((report.get("analytics") or {}).get("coverage") or {}).get("missing") or [])


def _day_words(day):
    return date_words(day) + " " + str(day.year)


def edition_words(edition):
    """Edition date, cutoff and period in words."""
    cutoff = to_paris(edition["asof"])
    out = {"date": _day_words(cutoff.date()),
           "arret_des_donnees": _day_words(cutoff.date()) + ", " + hour_text(cutoff) + " (heure de Paris)"}
    if edition.get("period_start"):
        start = to_paris(edition["period_start"])
        out["periode_depuis"] = _day_words(start.date()) + ", " + hour_text(start)
    return out


def _base_grounds(edition, events, horizons, cfg):
    """Dates and hours that any text may quote: the edition, its calendar, the allowed horizons."""
    base = new_grounds(cfg)
    add_value(base, [edition.get("date"), edition.get("asof"), edition.get("period_start")] + horizons)
    for entry in events:
        add_value(base, [entry.data["date"], entry.data["asof"]])
        add_text(base, entry.view.get("heure", ""))
    return base


def build_dossier(snapshot, report, facts, cfg):
    """``Dossier`` of an edition: ``report`` is ``engine.data_report`` (or any report of the same shape);
    ``facts`` the grounded facts; ``snapshot`` brings the calendar, the headlines and the ``quant`` block."""
    report = report or {}
    if not report.get("markets"):
        report = report | {key: snapshot.get(key) or [] for key in ("markets", "markets_ext", "releases")}
    analytics, quant = report.get("analytics") or {}, snapshot.get("quant") or report.get("quant") or {}
    markets, events = _markets(report, quant, cfg), _events(snapshot)
    entries = (markets + _releases(report) + _spreads(analytics, markets) + _regime(analytics, markets)
               + _comovements(analytics, markets) + quant_entries(quant) + mover_entries(quant, facts) + events
               + _facts(facts) + _headlines(snapshot))
    horizons = _horizon_dates(edition_day(snapshot["edition"]["asof"]), events)
    header = {"edition": edition_words(snapshot["edition"]),
              "secteurs_configures": list((cfg.get("sectors") or {}).get("names") or []),
              "horizons_autorises": horizons, "non_collecte": _not_collected(report, cfg)}
    return Dossier(entries, header, _base_grounds(snapshot["edition"], events, horizons, cfg), cfg)
