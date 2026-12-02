"""What the research order gives to a session: the dossier with its figures, the official releases of the day with
their address, and the questions to answer, ranked by the code.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, time

from ..config import instrument_spec
from ..engine import parse_time
from ..fmt import PARIS, change_text, date_words, shown, to_paris
from ..scenarios import _trigger_texts
from ..schema_v2 import _iso_date
from .dossier import _market_levels, build_dossier, edition_words
from .entries import Entry, compact, is_number
from .grounding import plain

MAX_MARKETS, MAX_EXTENDED, MAX_RELEASES, MAX_MOVERS, MAX_HEADLINES, MAX_EVENTS = 6, 3, 6, 8, 5, 3
MAX_FORECASTS = 6                   # the last ones to have come due: two editions
_IMPORTANCE = {"high": 0, "medium": 1, "low": 2}


def _move_score(item, cfg):
    """Displayed change over the instrument's threshold; 0 when unknown."""
    spec = instrument_spec(item["instrument"], cfg)
    if spec is None or not is_number(item.get("change_value")) or not spec.get("threshold"):
        return 0.0
    return abs(shown(item["change_value"], spec["change_unit"])) / spec["threshold"]


def _largest(items, limit, cfg):
    """Valued items that moved by at least their threshold, the largest first."""
    moved = [item for item in items or [] if item.get("value") is not None and _move_score(item, cfg) >= 1]
    return sorted(moved, key=lambda item: -_move_score(item, cfg))[:limit]


def _market_questions(report, cfg):
    for item in (_largest(report.get("markets"), MAX_MARKETS, cfg)
                 + _largest(report.get("markets_ext"), MAX_EXTENDED, cfg)):
        day = " (" + date_words(to_paris(item["asof"]).date()) + ")" if item.get("asof") else ""
        yield ("Qu'est-ce qui explique la variation de " + instrument_spec(item["instrument"], cfg)["label"] + " : "
               + change_text(item["change_value"], item["change_unit"]) + day + " ?")


def _release_questions(dossier):
    entries = sorted(dossier.of("release"), key=lambda e: _IMPORTANCE.get(e.view.get("importance"), 3))
    for entry in entries[:MAX_RELEASES]:
        name = entry.view["indicateur"] + ", " + entry.view["zone"] + ", " + entry.view["periode"]
        if entry.data["published"]:
            yield "Que dit le communiqué et quelle réaction les sources rapportent-elles : " + name + " (" + entry.ref + ") ?"
        if not entry.data["has_consensus"]:
            yield "Quel consensus, daté avant la publication : " + name + " (" + entry.ref + ") ?"


def _mover_questions(dossier):
    for entry in dossier.of("mover")[:MAX_MOVERS]:
        yield ("Quelle raison publiée pour " + entry.view["societe"] + ", " + entry.levels["variation"] + " ("
               + entry.ref + ") ?")


def _other_questions(dossier):
    for entry in dossier.of("headline")[:MAX_HEADLINES]:
        yield "Que contient d'important le communiqué « " + entry.view["titre"] + " » (" + entry.ref + ") ?"
    for entry in [e for e in dossier.of("event") if e.data["index"] is not None][:MAX_EVENTS]:
        yield "Qu'attendent les sources de « " + entry.view["titre"] + " », " + entry.view["date"] + " (" + entry.ref + ") ?"


# --- due forecasts ------------------------------------------------------------------------------

def _trajectory(item):
    return {"issue": item["scenario"], "echeance": item["horizon_end"], "invalidation": item["invalidation"],
            "declencheurs": _trigger_texts(item["triggers"])}


def _named_levels(levels, text, cfg):
    """Levels, at the edition that made the forecast, of the markets that its triggers name."""
    out = {}
    for code, value in levels.items():
        spec = instrument_spec(code, cfg)
        if spec and re.search(r"(?<!\w)" + re.escape(plain(spec["label"])) + r"(?!\w)", text):
            out[spec["label"]] = _market_levels({"value": value}, spec)["niveau"]
    return out


def _forecast_entry(ref, row, cfg):
    """One due forecast (``learning.block``): its trajectories, the edition that made it and its levels then."""
    issued = (parse_time(row["issued_at"]) if row["issued_at"] else
              datetime.combine(_iso_date(row["edition_date"]), time(23, 59, 59), PARIS))
    paths = [_trajectory(item) for item in row["trajectories"]]
    levels = _named_levels(row["reference_levels"], plain(json.dumps(paths, ensure_ascii=False)), cfg)
    view = {"ref": ref, "risque": row["risk_title"] or "sans titre", "trajectoires": paths, "niveaux_de_l_edition": levels,
            "edition": edition_words({"asof": issued.isoformat()})["arret_des_donnees"]}
    return Entry(ref, "forecast", compact(view), data={"id": row["forecast_ids"][0], "issued": issued,
                                                       "end": _iso_date(row["horizon_end"])})


def _forecasts(report, cfg):
    due = (((report or {}).get("analytics") or {}).get("learning") or {}).get("due") or []
    return [_forecast_entry("AN" + str(n), row, cfg) for n, row in enumerate(due[-MAX_FORECASTS:], 1)]


def _forecast_questions(dossier):
    for entry in dossier.of("forecast"):
        yield ("Quelle trajectoire s'est réalisée depuis le " + entry.view["edition"] + " pour « " + entry.view["risque"]
               + " » (" + entry.ref + ") ?")


def _headlines(dossier, bundle):
    """Official headlines with the address of their release."""
    known = {item.get("title"): item for item in (bundle or {}).get("headlines") or []}
    out = []
    for entry in dossier.of("headline"):
        item = known.get(entry.view["titre"]) or {}
        out.append(compact(entry.view | {"url": item.get("url"), "publie": item.get("published_at")}))
    return out


def research_view(snapshot, bundle, report, cfg):
    """(``Dossier``, JSON text) of the research order."""
    dossier = build_dossier(snapshot, report, [], cfg)
    dossier.entries |= {entry.ref: entry for entry in _forecasts(report, cfg)}
    source = report if report and report.get("markets") else snapshot
    questions = (list(_market_questions(source, cfg)) + list(_release_questions(dossier))
                 + list(_forecast_questions(dossier)) + list(_mover_questions(dossier))
                 + list(_other_questions(dossier)))
    view = dossier.view(levels=True) | {"priorites": questions}
    headlines = _headlines(dossier, bundle)
    if headlines:
        view["communiques_officiels"] = headlines
    return dossier, json.dumps(view, ensure_ascii=False, indent=1)
