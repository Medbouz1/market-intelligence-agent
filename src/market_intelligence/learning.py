"""Forecast ledger (outside git): scenarios, market hypotheses, resolutions, scores, hypothetical returns.

Evaluation stage. Pure functions plus three JSONL files in a local folder (``[ledger] dir``, outside
git): ``forecasts.jsonl``, ``hypotheses.jsonl`` and ``resolutions.jsonl``. Writing is append-only and
idempotent. The code never guesses an outcome: resolutions come from the snapshot (``resolutions``),
written by the agent with their sources. Measures are published only from ``[ledger] min_resolved``
observations. ``block`` is what an edition carries: the ledger and the history as known at its cutoff,
so that an old edition regenerated later shows nothing recorded after it. No network, no orders, no advice.
"""
from __future__ import annotations

import argparse
import importlib
import json
import math
import re
import statistics
import sys
from datetime import date, datetime
from pathlib import Path

from .config import get_config, instrument_spec, load_config
from .engine import parse_time
from .fmt import MINUS, NB, PARIS, edition_day, number
from .normalize_base import CLOSES_OF
from .schema_v2 import find_advice

SCENARIO_KEYS = ("central", "favorable", "adverse")
OUTCOMES = {"central", "favorable", "adverse", "invalidated", "unresolved"}
MOVES = {"hausse": 1, "baisse": -1}
FORECASTS, HYPOTHESES, RESOLUTIONS = "forecasts.jsonl", "hypotheses.jsonl", "resolutions.jsonl"
MIN_PROBABILITY = 1e-6          # log-loss floor for a scenario given 0 % that happened
EVALUATED_KINDS = ("price", "rate", "spread")
_PB_PER_UNIT = {"%": 100, "pb": 1}           # level unit of a rate or a spread → basis points
_FORECAST_ID = re.compile(r"(\d{4}-\d{2}-\d{2}):r([1-9]\d*):(central|favorable|adverse)")
_ID_FORMAT = "AAAA-MM-JJ:r<risque>:<scénario> attendu"
_HISTORY_MODULE, _SERIES_MODULE = __package__ + ".history", __package__ + ".history_series"


# --- identifiers ---------------------------------------------------------------------

def _day(value):
    """A calendar day given as a date or an ISO string ``AAAA-MM-JJ``."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError("Date invalide (AAAA-MM-JJ attendu) : " + repr(value))


def _index(value, what):
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError("Numéro de " + what + " invalide (entier à partir de 1) : " + repr(value))
    return value


def forecast_id(day_iso, risk_index, key):
    """Identifier ``AAAA-MM-JJ:r<i>:<key>`` of one scenario; risks are numbered from 1."""
    day = _day(day_iso)
    _index(risk_index, "risque")
    if key not in SCENARIO_KEYS:
        raise ValueError("Scénario inconnu : " + repr(key) + " (central, favorable ou adverse)")
    return day.isoformat() + ":r" + str(risk_index) + ":" + key


def hypothesis_id(day_iso, index):
    """Identifier ``AAAA-MM-JJ:o<i>`` of one market hypothesis; numbered from 1."""
    return _day(day_iso).isoformat() + ":o" + str(_index(index, "hypothèse"))


def _parse_forecast_id(fid):
    """(day, risk index, scenario key) of a forecast identifier, or None when malformed."""
    match = _FORECAST_ID.fullmatch(fid) if isinstance(fid, str) else None
    if match is None:
        return None
    try:
        day = date.fromisoformat(match.group(1))
    except ValueError:
        return None
    return day, int(match.group(2)), match.group(3)


def group_of(fid):
    """Group ``AAAA-MM-JJ:r<i>`` (edition and risk) of a forecast identifier."""
    parsed = _parse_forecast_id(fid)
    if parsed is None:
        raise ValueError("Identifiant d'anticipation invalide (" + _ID_FORMAT + ") : " + repr(fid))
    return parsed[0].isoformat() + ":r" + str(parsed[1])


# --- records from a report -------------------------------------------------------------

def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _edition_date(report):
    return edition_day(report["edition"]["asof"]).isoformat()


def _created_at(report):
    return report.get("generated_at") or report["edition"].get("produced_at")


def _observations(report):
    """{code: observation} of the valued entries of markets and markets_ext."""
    items = (report.get("markets") or []) + (report.get("markets_ext") or [])
    return {item["instrument"]: item for item in items if isinstance(item, dict) and _number(item.get("value"))}


def _reference_levels(report):
    """{code: value} of the valued observations of markets and markets_ext."""
    return {code: item["value"] for code, item in _observations(report).items()}


def _horizon(value, day, where):
    """``horizon_end`` as ISO text; refused when malformed or before the edition day."""
    try:
        end = _day(value).isoformat()
    except ValueError:
        raise ValueError(where + " : horizon_end AAAA-MM-JJ obligatoire") from None
    if end < day:
        raise ValueError(where + " : horizon_end antérieur à l'édition (" + end + " < " + day + ")")
    return end


def _probability(value, where):
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 100:
        raise ValueError(where + " : probabilité entière de 0 à 100 attendue")
    return value


def _forecast(day, index, risk, key, scenario, context):
    fid = forecast_id(day, index, key)
    if not isinstance(scenario, dict):
        raise ValueError("Anticipation " + fid + " : scénario attendu sous forme d'objet")
    return {"forecast_id": fid, "edition_date": day, "edition_asof": context["asof"], "risk_index": index,
            "risk_title": risk.get("title"), "scenario": key,
            "probability": _probability(scenario.get("probability"), "Anticipation " + fid),
            "horizon_end": _horizon(scenario.get("horizon_end"), day, "Anticipation " + fid),
            "triggers": scenario.get("triggers") or [], "invalidation": scenario.get("invalidation"),
            "reference_levels": dict(context["levels"]), "created_at": context["created"]}


def _check_probabilities(records, group):
    """All three scenarios with a probability, or none; when given, they sum to exactly 100 (§2.6)."""
    given = [r["probability"] for r in records if r["probability"] is not None]
    if not given:
        return
    if len(given) < len(SCENARIO_KEYS):
        raise ValueError("Anticipations " + group + " : probabilités toutes renseignées ou toutes absentes "
                         "(trois scénarios attendus)")
    if sum(given) != 100:
        raise ValueError("Anticipations " + group + " : somme des probabilités égale à " + str(sum(given))
                         + ", 100 attendu")


def forecasts_from_report(report):
    """One ledger record per scenario of each risk that has scenarios (risks numbered from 1)."""
    day = _edition_date(report)
    context = {"asof": report["edition"]["asof"], "levels": _reference_levels(report),
               "created": _created_at(report)}
    records = []
    for index, risk in enumerate(report.get("risks") or [], 1):
        scenarios = risk.get("scenarios") if isinstance(risk, dict) else None
        if not scenarios:
            continue
        group = [_forecast(day, index, risk, key, scenarios[key], context) for key in SCENARIO_KEYS if key in scenarios]
        _check_probabilities(group, day + ":r" + str(index))
        records += group
    return records


def _reference_fields(item, observation, where):
    """Time, data type and contract month of the observation behind the reference level (history conventions).

    Taken only when the reference level is that observation's value; None otherwise.
    """
    obs = observation if observation and item.get("reference_level") == observation.get("value") else {}
    asof, contract = obs.get("asof") or None, obs.get("contract")
    if asof is not None:
        try:
            parse_time(asof)
        except ValueError as exc:
            raise ValueError(where + " : heure d'observation de la référence : " + str(exc)) from None
    return {"reference_asof": asof, "reference_data_type": obs.get("data_type") or None,
            "reference_contract": (contract.get("month") if isinstance(contract, dict) else None) or None}


def hypotheses_from_report(report):
    """One ledger record per market hypothesis of ``opportunities`` (status ``some``), numbered from 1."""
    block = report.get("opportunities") or {}
    if not isinstance(block, dict) or block.get("status") != "some":
        return []
    day, created, observations = _edition_date(report), _created_at(report), _observations(report)
    records = []
    for index, item in enumerate(block.get("items") or [], 1):
        hid = hypothesis_id(day, index)
        where = "Hypothèse " + hid
        records.append({"hypothesis_id": hid, "edition_date": day, "asset": item.get("asset"),
                        "instrument": item.get("instrument"), "expected_move": item.get("expected_move"),
                        "reference_level": item.get("reference_level"),
                        "horizon_end": _horizon(item.get("horizon_end"), day, where), "created_at": created}
                       | _reference_fields(item, observations.get(item.get("instrument"))
                                         if isinstance(item.get("instrument"), str) else None, where))
    return records


# --- JSONL ledger -------------------------------------------------------------------------

def _read_jsonl(path):
    """Records of a JSONL ledger file ([] when absent); a malformed line is an error.

    Lines end with "\\n" only: ``str.splitlines`` would also cut at U+2028, U+2029, U+0085, which
    ``json.dumps(ensure_ascii=False)`` leaves unescaped inside strings. ``read_text`` already turns
    "\\r\\n" into "\\n".
    """
    path = Path(path)
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError("Registre corrompu : " + path.name + " : encodage UTF-8 attendu") from None
    records = []
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            record = None
        if not isinstance(record, dict):
            raise ValueError("Registre corrompu : " + path.name + ", ligne " + str(n))
        records.append(record)
    return records


def _append(path, records):
    """Append records as UTF-8 JSON lines, creating the folder; a missing final newline is repaired."""
    path.parent.mkdir(parents=True, exist_ok=True)
    unterminated = path.is_file() and path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n" if unterminated else "")
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _split_new(records, existing, key):
    """(records whose ``key`` is not in the ledger yet, number already there)."""
    known = {item.get(key) for item in existing}
    added, already = [], 0
    for item in records:
        if item[key] in known:
            already += 1
        else:
            added.append(item)
            known.add(item[key])
    return added, already


def _refuse_synthetic(report, allow_synthetic):
    if report.get("synthetic") and not allow_synthetic:
        raise ValueError("Données fictives : le registre des anticipations n'enregistre que les éditions réelles")


def record(report, directory, allow_synthetic=False):
    """Append the report's scenarios and hypotheses to the ledger; idempotent by identifier."""
    _refuse_synthetic(report, allow_synthetic)
    folder = Path(directory)
    new_f, old_f = _split_new(forecasts_from_report(report), _read_jsonl(folder / FORECASTS), "forecast_id")
    new_h, old_h = _split_new(hypotheses_from_report(report), _read_jsonl(folder / HYPOTHESES), "hypothesis_id")
    _append(folder / FORECASTS, new_f)
    _append(folder / HYPOTHESES, new_h)
    return {"forecasts_added": len(new_f), "forecasts_existing": old_f,
            "hypotheses_added": len(new_h), "hypotheses_existing": old_h}


# --- resolutions ----------------------------------------------------------------------------

def _check_resolved_at(value, day, cutoff, where):
    if not value:
        raise ValueError(where + " : date de résolution (resolved_at) obligatoire")
    try:
        resolved = parse_time(value)
    except ValueError as exc:
        raise ValueError(where + " : resolved_at : " + str(exc)) from None
    if resolved > cutoff:
        raise ValueError(where + " : résolue après le cutoff")
    if resolved.astimezone(PARIS).date() < day:
        raise ValueError(where + " : résolue avant l'édition de l'anticipation")


def _check_evidence(item, outcome, sources, where):
    """Known sources always; evidence text and sources required unless the outcome is unresolved."""
    ids, evidence = item.get("source_ids"), item.get("evidence")
    if ids is not None and not isinstance(ids, list):
        raise ValueError(where + " : sources (source_ids) : liste attendue")
    for ref in ids or []:
        if not isinstance(ref, str) or ref not in sources:
            raise ValueError(where + " : source inconnue : " + str(ref))
    if evidence is not None and not isinstance(evidence, str):
        raise ValueError(where + " : preuve (evidence) : texte attendu")
    word = find_advice(evidence) if evidence else None
    if word:
        raise ValueError(where + " : recommandation interdite (evidence) : " + word)
    if outcome == "unresolved":
        return
    if not (evidence or "").strip():
        raise ValueError(where + " : preuve (evidence) obligatoire")
    if not ids:
        raise ValueError(where + " : sources (source_ids) obligatoires")


def _check_resolution(item, n, sources, cutoff):
    """(group, outcome) of the n-th resolution, or ValueError."""
    if not isinstance(item, dict):
        raise ValueError("Résolution " + str(n) + " : objet attendu")
    fid = item.get("forecast_id")
    parsed = _parse_forecast_id(fid)
    if parsed is None:
        raise ValueError("Résolution " + str(n) + " : identifiant d'anticipation invalide (" + _ID_FORMAT
                         + ") : " + repr(fid))
    where = "Résolution " + fid
    edition = cutoff.astimezone(PARIS).date()
    if parsed[0] >= edition:        # the forecasts of the edition being collected do not exist yet
        raise ValueError(where + " : anticipation du " + parsed[0].isoformat() + " non antérieure à l'édition du "
                         + edition.isoformat())
    outcome = item.get("outcome")
    if not isinstance(outcome, str) or outcome not in OUTCOMES:
        raise ValueError(where + " : issue inconnue " + repr(outcome)
                         + " (central, favorable, adverse, invalidated ou unresolved)")
    _check_resolved_at(item.get("resolved_at"), parsed[0], cutoff, where)
    _check_evidence(item, outcome, sources, where)
    return group_of(fid), outcome


def check_resolutions(data, sources, cutoff, cfg=None):
    """Check the snapshot's ``resolutions``; one outcome per group (date:risk). ``cfg`` is unused.

    The signature fits ``schema_v3.MODULE_CHECKS``; the outcome names the scenario that happened.
    """
    block = data.get("resolutions") or []
    if not isinstance(block, list):
        raise ValueError("Résolutions (resolutions) : liste attendue")
    outcomes, warnings = {}, []
    for n, item in enumerate(block, 1):
        group, outcome = _check_resolution(item, n, sources, cutoff)
        if group in outcomes:
            if outcomes[group] != outcome:
                raise ValueError("Résolutions : issues contradictoires pour " + group
                                 + " (" + outcomes[group] + ", " + outcome + ")")
            warnings.append("Résolutions : " + group + " résolu deux fois (même issue)")
        outcomes[group] = outcome
    return warnings


def _final_outcomes(lines):
    """{group: outcome} of the recorded resolutions other than ``unresolved``."""
    final = {}
    for line in lines:
        outcome = line.get("outcome")
        if outcome == "unresolved":
            continue
        group = group_of(line.get("forecast_id"))
        if final.get(group, outcome) != outcome:
            raise ValueError("Registre : issues contradictoires pour " + group)
        final[group] = outcome
    return final


def _resolution_line(item, day, recorded_at):
    fid = item["forecast_id"]
    return {"forecast_id": fid, "group": group_of(fid), "outcome": item["outcome"],
            "resolved_at": item["resolved_at"], "evidence": item.get("evidence"),
            "source_ids": list(item.get("source_ids") or []), "recorded_edition": day, "recorded_at": recorded_at}


def _new_resolutions(lines, existing):
    """Lines to append: duplicates skipped, ``unresolved`` superseded, contradictions refused."""
    final = _final_outcomes(existing)
    seen = {(line.get("forecast_id"), line.get("outcome")) for line in existing}
    added = []
    for line in lines:
        group, outcome = line["group"], line["outcome"]
        if group in final:
            if outcome not in (final[group], "unresolved"):
                raise ValueError("Registre : issue contradictoire pour " + group + " (" + final[group]
                                 + " déjà enregistrée, " + outcome + " reçue)")
            continue
        if (line["forecast_id"], outcome) in seen:
            continue
        added.append(line)
        seen.add((line["forecast_id"], outcome))
        if outcome != "unresolved":
            final[group] = outcome
    return added


def _issued_at(recorded):
    """Issue time of a recorded forecast: its edition cutoff, else its creation time; None when unknown."""
    for key in ("edition_asof", "created_at"):
        if recorded.get(key):
            try:
                return parse_time(recorded[key])
            except ValueError:
                raise ValueError("Registre : " + key + " invalide pour " + str(recorded.get("forecast_id"))) from None
    return None


def _check_against_ledger(item, known):
    """The resolved forecast is in the ledger and the outcome comes strictly after it was issued."""
    fid = item["forecast_id"]
    recorded = known.get(fid)
    if recorded is None:
        raise ValueError("Résolution : anticipation inconnue du registre : " + fid)
    resolved, issued = parse_time(item["resolved_at"]), _issued_at(recorded)
    if issued is not None and resolved <= issued:
        raise ValueError("Résolution " + fid + " : résolue avant l'émission de l'anticipation ("
                         + issued.isoformat() + ")")
    if issued is None and resolved.astimezone(PARIS).date() <= _ledger_day(recorded.get("edition_date"), fid,
                                                                           "edition_date"):
        raise ValueError("Résolution " + fid + " : heure d'émission inconnue, une issue du jour de l'édition "
                         "ne peut pas lui être postérieure avec certitude")


def record_resolutions(report, directory, allow_synthetic=False):
    """Append the report's resolutions to ``resolutions.jsonl``; returns the number added.

    Each resolution must name a forecast of the ledger and come strictly after its issue (cutoff of
    its edition, else ``created_at``). Idempotent by forecast: a group already resolved is skipped
    when the outcome is the same and refused when it differs. Nothing is written when one is refused.
    """
    _refuse_synthetic(report, allow_synthetic)
    sources = {item.get("id"): item for item in report.get("sources") or []}
    check_resolutions(report, sources, parse_time(report["edition"]["asof"]))
    folder, items = Path(directory), report.get("resolutions") or []
    known = {item.get("forecast_id"): item for item in _read_jsonl(folder / FORECASTS)} if items else {}
    for item in items:
        _check_against_ledger(item, known)
    day = _edition_date(report)
    path = folder / RESOLUTIONS
    lines = [_resolution_line(item, day, _created_at(report)) for item in items]
    added = _new_resolutions(lines, _read_jsonl(path))
    if added:
        _append(path, added)
    return len(added)


# --- point in time --------------------------------------------------------------------------

def _cutoff(asof):
    """Edition cutoff given as an ISO text or an aware datetime; None (no cut) as is."""
    return parse_time(asof) if isinstance(asof, str) else asof


def _ledger_time(record, field, ident):
    try:
        return parse_time(record[field])
    except ValueError:
        raise ValueError("Registre : " + field + " invalide pour " + str(ident)) from None


def _known_record(record, ident, cutoff):
    """A forecast or a hypothesis counts when an earlier edition issued it and it was recorded by the cutoff."""
    if record.get("edition_asof"):
        if _ledger_time(record, "edition_asof", ident) >= cutoff:
            return False
    elif _ledger_day(record.get("edition_date"), ident, "edition_date") >= cutoff.astimezone(PARIS).date():
        return False
    return not record.get("created_at") or _ledger_time(record, "created_at", ident) <= cutoff


def _known_resolution(line, cutoff):
    """An outcome counts when it was established by the cutoff and recorded by an earlier edition, at a time
    (``recorded_at``, absent from the first lines) that precedes the cutoff."""
    fid = line.get("forecast_id")
    if not line.get("resolved_at") or _ledger_time(line, "resolved_at", fid) > cutoff:
        return False
    edition = line.get("recorded_edition")
    if edition and _ledger_day(edition, fid, "recorded_edition") >= cutoff.astimezone(PARIS).date():
        return False
    return not line.get("recorded_at") or _ledger_time(line, "recorded_at", fid) <= cutoff


def _records(directory, name, key, cutoff):
    """Forecasts or hypotheses of the ledger, those known at the cutoff when there is one."""
    records = _read_jsonl(Path(directory) / name)
    return records if cutoff is None else [r for r in records if _known_record(r, r.get(key), cutoff)]


def _known_row(row, code, cutoff):
    """A close counts when it is dated before the cutoff day (Paris), since a close of that day is published
    later, and when it was collected by the cutoff (imported rows carry no collection time)."""
    if row["date"] >= cutoff.astimezone(PARIS).date().isoformat():
        return False
    if not row.get("collected_at"):
        return True
    try:
        return parse_time(row["collected_at"]) <= cutoff
    except ValueError:
        raise ValueError("Historique " + code + " : collected_at invalide (" + row["date"] + ")") from None


# --- due forecasts and scores -------------------------------------------------------------

def _ledger_day(value, ident, field="horizon_end"):
    try:
        return _day(value)
    except ValueError:
        raise ValueError("Registre : " + field + " invalide pour " + str(ident)) from None


def _groups(forecasts):
    """{group: {edition_date, risk_index, risk_title, forecasts: {scenario: record}}}."""
    groups = {}
    for item in forecasts:
        fid = item.get("forecast_id")
        group = group_of(fid)
        entry = groups.setdefault(group, {"edition_date": item.get("edition_date"),
                                          "risk_index": item.get("risk_index"),
                                          "risk_title": item.get("risk_title"), "forecasts": {}})
        entry["forecasts"][fid.rsplit(":", 1)[1]] = item
    return groups


def _ledger(directory, cutoff=None):
    """(groups, final outcomes) of the ledger, as known at the cutoff when there is one."""
    lines = _read_jsonl(Path(directory) / RESOLUTIONS)
    known = lines if cutoff is None else [line for line in lines if _known_resolution(line, cutoff)]
    return _groups(_records(directory, FORECASTS, "forecast_id", cutoff)), _final_outcomes(known)


def due(directory, day, asof=None):
    """Groups (date:risk) whose latest scenario horizon is on or before ``day``, without an outcome;
    ``asof`` (an edition's cutoff) leaves out what was issued or recorded after it."""
    day = _day(day)
    groups, final = _ledger(directory, _cutoff(asof))
    rows = []
    for group, entry in groups.items():
        records = [entry["forecasts"][k] for k in SCENARIO_KEYS if k in entry["forecasts"]]
        horizon = max(_ledger_day(r.get("horizon_end"), r["forecast_id"]) for r in records)
        if group in final or horizon > day:
            continue
        rows.append({"group": group, "edition_date": entry["edition_date"], "risk_index": entry["risk_index"],
                     "risk_title": entry["risk_title"], "horizon_end": horizon.isoformat(),
                     "forecast_ids": [r["forecast_id"] for r in records]})
    return sorted(rows, key=lambda r: (r["horizon_end"], r["edition_date"] or "", r["risk_index"] or 0))


def _probabilities(entry):
    """{scenario: probability in %} when the three scenarios carry one summing to 100, else None.

    A group recorded by an earlier version with an inconsistent distribution is left unscored.
    """
    probs = {k: entry["forecasts"][k].get("probability") for k in SCENARIO_KEYS if k in entry["forecasts"]}
    if len(probs) != len(SCENARIO_KEYS) or not all(_number(p) and 0 <= p <= 100 for p in probs.values()):
        return None
    return probs if sum(probs.values()) == 100 else None


def _brier(scored):
    if not scored:
        return None
    return statistics.fmean(sum((probs[k] / 100 - (k == outcome)) ** 2 for k in SCENARIO_KEYS)
                            for probs, outcome in scored)


def _log_loss(scored):
    if not scored:
        return None
    return statistics.fmean(-math.log(max(probs[outcome] / 100, MIN_PROBABILITY)) for probs, outcome in scored)


def _hit_rate(scored):
    """Share of groups whose most probable scenario happened; groups with a tied maximum are left out."""
    hits = []
    for probs, outcome in scored:
        leaders = [k for k in SCENARIO_KEYS if probs[k] == max(probs.values())]
        if len(leaders) == 1:
            hits.append(leaders[0] == outcome)
    return sum(hits) / len(hits) if hits else None


def _calibration(scored):
    """Per 10-point probability bin: count, mean forecast and observed frequency (both in %)."""
    bins = {}
    for probs, outcome in scored:
        for key in SCENARIO_KEYS:
            low = min(int(probs[key] // 10 * 10), 90)
            bins.setdefault(low, []).append((probs[key], key == outcome))
    return [{"bin": str(low) + "-" + str(low + 10), "n": len(items),
             "predicted_mean": statistics.fmean(p for p, _ in items),
             "observed_freq": 100 * sum(hit for _, hit in items) / len(items)}
            for low, items in sorted(bins.items())]


def _sample_message(n, minimum, subject, unit):
    if n < minimum:
        return ("Échantillon insuffisant (n = " + str(n) + " < " + str(minimum) + ") : aucune conclusion sur "
                + subject + ".")
    return "Mesuré sur n = " + str(n) + " " + unit + "."


def score(directory, cfg, asof=None):
    """Brier, log-loss, hit rate and calibration over the groups resolved to a scenario with probabilities.

    The metrics are always computed; below ``[ledger] min_resolved`` scored groups (one resolution each),
    ``sufficient`` is False and the message says that no conclusion can be drawn: ``block`` then takes
    them out. ``asof`` (an edition's cutoff) leaves out what was issued or recorded after it.
    """
    cfg = get_config() if cfg is None else cfg
    groups, final = _ledger(directory, _cutoff(asof))
    scored, invalidated, unscored = [], 0, 0
    for group, entry in groups.items():
        outcome = final.get(group)
        if outcome == "invalidated":
            invalidated += 1
        elif outcome in SCENARIO_KEYS:
            probs = _probabilities(entry)
            if probs is None:
                unscored += 1
            else:
                scored.append((probs, outcome))
    minimum, n = cfg["ledger"]["min_resolved"], len(scored)
    return {"brier": _brier(scored), "log_loss": _log_loss(scored), "hit_rate": _hit_rate(scored),
            "calibration": _calibration(scored), "n_groups": len(groups), "n_resolved": n,
            "n_invalidated": invalidated, "n_unscored": unscored, "sufficient": n >= minimum,
            "message": _sample_message(n, minimum, "la qualité des anticipations", "groupes")}


# --- local history --------------------------------------------------------------------------

def _close(value, label, day):
    """Close of a history row as a finite float, None when empty."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        close = math.nan if isinstance(value, bool) else float(value)
    except (TypeError, ValueError):
        close = math.nan
    if not math.isfinite(close):
        raise ValueError("Historique " + label + " : clôture non numérique (" + day + ")")
    return close


def _normalise_rows(raw, label):
    """History rows sorted by date, with an ISO ``date`` string and a float (or None) ``close``."""
    rows = []
    for row in raw or []:
        value = row.get("date")
        text = value.isoformat()[:10] if isinstance(value, date) else str(value or "").strip()[:10]
        try:
            _day(text)
        except ValueError:
            raise ValueError("Historique " + label + " : date invalide " + repr(value)) from None
        rows.append(dict(row, date=text, close=_close(row.get("close"), label, text)))
    return sorted(rows, key=lambda r: r["date"])


def load_history(code, directory):
    """``history.load(code, directory)``: local rows of an instrument, [] when it has no file.

    Imported late (history imports technicals and config), through ``sys.modules`` so that a test
    can stand in for it.
    """
    return importlib.import_module(_HISTORY_MODULE).load(code, directory)


def _series(hyp, directory):
    """Rows of the series of the reference level (``history_series``); the plain file when its type is unknown."""
    code, data_type = hyp["instrument"], hyp.get("reference_data_type")
    if not data_type:
        return load_history(code, directory)
    return importlib.import_module(_SERIES_MODULE).load(code, data_type, directory, hyp.get("reference_contract"))


# --- hypothetical returns ---------------------------------------------------------------------

def _level(value):
    return float(value) if _number(value) else None


def _not_evaluable(hyp, cfg):
    """(spec, None) when the hypothesis can be measured, else (None, reason in French)."""
    code = hyp.get("instrument")
    if not isinstance(code, str) or not code.strip():
        return None, "instrument non renseigné"
    level = _level(hyp.get("reference_level"))
    if level is None:
        return None, "niveau de référence absent ou non numérique"
    spec = instrument_spec(code, cfg)
    if spec is None:
        return None, "instrument inconnu de la configuration : " + code
    if spec.get("kind") not in EVALUATED_KINDS:
        return None, "nature d'instrument non évaluée (" + str(spec.get("kind")) + ")"
    if spec["kind"] == "price" and level <= 0:
        return None, "niveau de référence non positif"
    if spec["kind"] != "price" and spec.get("unit") not in _PB_PER_UNIT:
        return None, "unité non convertible en points de base (" + str(spec.get("unit")) + ")"
    if hyp.get("expected_move") not in MOVES:
        return None, "mouvement attendu inconnu (hausse ou baisse) : " + repr(hyp.get("expected_move"))
    return spec, None


def _fingerprint(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _reference_date(rows, hyp):
    """History date of the reference: its recorded observation day (date as written, like ``history``),
    else the last close strictly before the edition day (a close of that day is mostly observed after
    the cutoff), else the edition day."""
    hid, asof = hyp.get("hypothesis_id"), hyp.get("reference_asof")
    if asof:
        try:
            return parse_time(asof).date().isoformat()
        except ValueError:
            raise ValueError("Registre : reference_asof invalide pour " + str(hid)) from None
    edition = hyp["edition_date"]
    before = [r["date"] for r in rows if r["date"] < edition]
    return before[-1] if before else edition


def _series_break(rows, hyp, exit_row):
    """True when the contract or the data type changes between the reference and the exit close,
    the recorded contract and data type of the reference included."""
    start = _reference_date(rows, hyp)
    window = [r for r in rows if start <= r["date"] <= exit_row["date"]]
    for field in ("contract", "data_type"):
        values = {_fingerprint(r[field]) for r in window if r.get(field)}
        if hyp.get("reference_" + field):
            values.add(_fingerprint(CLOSES_OF.get(hyp["reference_" + field], hyp["reference_" + field])))
        if len(values) > 1:
            return True
    return False


def _measure(hyp, spec, exit_row, cost):
    """Signed return in % net of costs (price), or signed change in basis points (rate, spread)."""
    sign, level, close = MOVES[hyp["expected_move"]], _level(hyp["reference_level"]), exit_row["close"]
    entry = {"hypothesis_id": hyp.get("hypothesis_id"), "instrument": hyp["instrument"], "kind": spec["kind"],
             "expected_move": hyp["expected_move"], "reference_level": level,
             "exit_date": exit_row["date"], "exit_close": close}
    if spec["kind"] == "price":
        value = 100 * (sign * (close / level - 1) - cost)
        return dict(entry, return_pct=value, hit=value > 0)
    value = sign * (close - level) * _PB_PER_UNIT[spec["unit"]]
    return dict(entry, change_pb=value, hit=value > 0)


def _rows(hyp, day, cutoff, history_directory, loader):
    """History rows of the hypothesis's instrument up to ``day``, those known at the cutoff when there is one."""
    code = hyp["instrument"]
    raw = loader(code, history_directory) if loader else _series(hyp, history_directory)
    rows = [r for r in _normalise_rows(raw, code) if r["date"] <= day.isoformat()]
    return rows if cutoff is None else [r for r in rows if _known_row(r, code, cutoff)]


def _assess(hyp, cfg, day, history_directory, loader, cost, cutoff=None):
    """("not_due" | "excluded" | "pending" | "price" | "rate", detail) for one recorded hypothesis."""
    hid = hyp.get("hypothesis_id")
    horizon = _ledger_day(hyp.get("horizon_end"), hid)
    if horizon > day:
        return "not_due", None
    edition = _ledger_day(hyp.get("edition_date"), hid, "edition_date").isoformat()
    if horizon.isoformat() < edition:           # recorded by an earlier version: no exit can follow it
        return "excluded", {"hypothesis_id": hid, "reason": "horizon_end " + horizon.isoformat()
                            + " antérieur à l'édition du " + edition}
    spec, reason = _not_evaluable(hyp, cfg)
    if reason:
        return "excluded", {"hypothesis_id": hid, "reason": reason}
    rows = _rows(hyp, day, cutoff, history_directory, loader)
    exit_row = next((r for r in rows if r["date"] >= horizon.isoformat() and r["date"] > edition
                     and r["close"] is not None), None)
    if exit_row is None:
        return "pending", hid
    if _series_break(rows, dict(hyp, edition_date=edition), exit_row):
        return "excluded", {"hypothesis_id": hid, "reason": "rupture de série (contrat ou type de donnée) "
                                                            "entre la référence et la sortie"}
    return ("price" if spec["kind"] == "price" else "rate"), _measure(hyp, spec, exit_row, cost)


def _max_drawdown(values):
    """Largest fall (≤ 0) of the cumulative sum from its running peak, the peak starting at 0."""
    total = peak = worst = 0.0
    for value in values:
        total += value
        peak = max(peak, total)
        worst = min(worst, total - peak)
    return worst


def _share_positive(values):
    return sum(v > 0 for v in values) / len(values) if values else None


def _chronological(entries):
    return sorted(entries, key=lambda e: (e["exit_date"], e["hypothesis_id"] or ""))


def _price_summary(entries, minimum):
    values = [e["return_pct"] for e in entries]
    n = len(values)
    return {"n": n, "mean_return_pct": statistics.fmean(values) if values else None,
            "hit_rate": _share_positive(values), "volatility_pct": statistics.stdev(values) if n >= 2 else None,
            "max_drawdown_pct": _max_drawdown(values) if values else None, "sufficient": n >= minimum,
            "message": _sample_message(n, minimum, "le rendement des hypothèses de marché", "hypothèses de marché")}


def _rate_summary(entries, minimum):
    values = [e["change_pb"] for e in entries]
    n = len(values)
    return {"n": n, "mean_change_pb": statistics.fmean(values) if values else None,
            "hit_rate": _share_positive(values), "sufficient": n >= minimum, "items": entries,
            "message": _sample_message(n, minimum, "les hypothèses de taux et d'écarts",
                                       "hypothèses de taux et d'écarts")}


def evaluate_hypotheses(directory, history_directory, cfg, day, loader=None, asof=None):
    """Hypothetical outcome of each due market hypothesis, from the local history known on ``day``.

    Exit close: first history row dated on or after ``horizon_end``, strictly after the edition day
    and not after ``day``. Prices: signed return net of ``2 × cost_bps``; rates and spreads: signed
    change in basis points, without cost, reported apart in ``rate_moves``. Without ``loader(code,
    history_directory)``, the rows are those of the series of the reference level (data type and
    contract), the plain file when they are unknown. A hypothesis without an exit close yet is
    counted in ``pending``; a contract or data-type change between the reference (recorded
    observation, else the last close before the edition day) and the exit excludes it (series break).
    ``asof`` (an edition's cutoff) leaves out the hypotheses and the closes known only after it.
    """
    cfg = get_config() if cfg is None else cfg
    day, cutoff = _day(day), _cutoff(asof)
    cost, minimum = 2 * cfg["ledger"]["cost_bps"] / 10000, cfg["ledger"]["min_resolved"]
    found = {"not_due": [], "excluded": [], "pending": [], "price": [], "rate": []}
    for hyp in _records(directory, HYPOTHESES, "hypothesis_id", cutoff):
        status, detail = _assess(hyp, cfg, day, history_directory, loader, cost, cutoff)
        found[status].append(detail)
    returns = _chronological(found["price"])
    return _price_summary(returns, minimum) | {
        "returns": returns, "rate_moves": _rate_summary(_chronological(found["rate"]), minimum),
        "pending": len(found["pending"]), "pending_ids": found["pending"],
        "excluded": found["excluded"], "not_due": len(found["not_due"])}


# --- block of an edition ------------------------------------------------------------------------

_SCORES = ("brier", "log_loss", "hit_rate", "calibration")
_RETURNS = ("mean_return_pct", "hit_rate", "volatility_pct", "max_drawdown_pct", "returns")
_MOVES_PB = ("mean_change_pb", "hit_rate", "items")


def _published(measures, keys):
    """The measures, without the scores (``keys``) while the sample is below the threshold."""
    return measures if measures["sufficient"] else {k: v for k, v in measures.items() if k not in keys}


def _to_settle(entry):
    """What settles a due group: its trajectories with their triggers, the edition that issued them and its levels."""
    records = [entry["forecasts"][k] for k in SCENARIO_KEYS if k in entry["forecasts"]]
    return {"issued_at": records[0].get("edition_asof") or records[0].get("created_at"),
            "reference_levels": records[0].get("reference_levels") or {},
            "trajectories": [{k: r.get(k) for k in ("scenario", "horizon_end", "triggers", "invalidation")}
                             for r in records]}


def block(directory, history_directory, cfg, asof):
    """Learning block an edition carries: due forecasts (with what settles them), scores and hypothetical
    returns as known at its cutoff ``asof`` (ISO text or aware datetime). Scores below the sample threshold
    are taken out: only the counts and the message stay."""
    cutoff = _cutoff(asof)
    day = cutoff.astimezone(PARIS).date()
    groups, _final = _ledger(directory, cutoff)
    hypotheses = evaluate_hypotheses(directory, history_directory, cfg, day, asof=cutoff)
    moves = _published(hypotheses["rate_moves"], _MOVES_PB)
    return {"due": [row | _to_settle(groups[row["group"]]) for row in due(directory, day, cutoff)],
            "score": _published(score(directory, cfg, cutoff), _SCORES),
            "hypotheses": _published(hypotheses, _RETURNS) | {"rate_moves": moves}}


# --- command line -------------------------------------------------------------------------------

def _percent(share):
    return number(100 * share, 0) + " %"


def _due_lines(groups):
    if not groups:
        return ["Aucune anticipation échue à résoudre."]
    lines = ["Anticipations échues à résoudre : " + str(len(groups))
             + " (issue à établir dans le bloc resolutions, avec ses sources)"]
    return lines + ["- " + g["group"] + " « " + _one_line(g["risk_title"]) + " » : horizon échu le "
                    + g["horizon_end"] for g in groups]


def _one_line(title):
    """A title on one console line: any whitespace run, line separators included, becomes a space."""
    return " ".join(str(title or "").split()) or "sans titre"


def _score_lines(s):
    lines = ["Qualité des anticipations : " + s["message"],
             "Groupes enregistrés : " + str(s["n_groups"]) + " ; notés : " + str(s["n_resolved"])
             + " ; invalidés : " + str(s["n_invalidated"]) + " ; résolus sans probabilité : "
             + str(s["n_unscored"]) + "."]
    if not s["sufficient"]:
        return lines
    hit = ("indéterminé (égalités seulement)" if s["hit_rate"] is None
           else _percent(s["hit_rate"]) + " des groupes (égalités exclues)")
    lines.append("Score de Brier : " + number(s["brier"], 3) + " ; log-loss : " + number(s["log_loss"], 3)
                 + " ; scénario le plus probable réalisé : " + hit + ".")
    lines.append("Calibration (tranche : nombre, probabilité moyenne, fréquence observée) :")
    return lines + ["- " + b["bin"] + " % : n = " + str(b["n"]) + ", prévu " + number(b["predicted_mean"], 1)
                    + " %, observé " + number(b["observed_freq"], 1) + " %" for b in s["calibration"]]


def _hypothesis_lines(e):
    lines = ["Hypothèses de marché (rendement hypothétique à l'horizon, coûts déduits) : " + e["message"]]
    if e["sufficient"]:
        vol = "non calculable (n < 2)" if e["volatility_pct"] is None else number(e["volatility_pct"], 2) + " %"
        lines.append("Rendement moyen : " + number(e["mean_return_pct"], 2, sign=True) + " % ; taux de réussite : "
                     + _percent(e["hit_rate"]) + " ; volatilité : " + vol + " ; drawdown maximal : "
                     + number(e["max_drawdown_pct"], 2) + " %.")
    moves = e["rate_moves"]
    lines.append("Hypothèses de taux et d'écarts (variation signée en pb, sans coût) : " + moves["message"])
    if moves["sufficient"]:
        lines.append("Variation moyenne : " + number(moves["mean_change_pb"], 1, sign=True)
                     + " pb ; taux de réussite : " + _percent(moves["hit_rate"]) + ".")
    lines.append("En attente d'historique de sortie : " + str(e["pending"]) + ". Non évaluables : "
                 + str(len(e["excluded"])) + ". Non échues : " + str(e["not_due"]) + ".")
    return lines + ["- " + x["hypothesis_id"] + " : " + x["reason"] for x in e["excluded"]]


def _evaluation_lines(ledger, history, cfg, day):
    return (["Évaluation des anticipations au " + day.isoformat() + " (registre : " + str(ledger)
             + ", historique : " + str(history) + ")", ""]
            + _due_lines(due(ledger, day)) + [""] + _score_lines(score(ledger, cfg)) + [""]
            + _hypothesis_lines(evaluate_hypotheses(ledger, history, cfg, day))
            + ["", "Mesures descriptives du passé, sans valeur prédictive."])


def _emit(text):
    """Print ``text``; on a console that cannot encode it, plain minus and spaces stand in."""
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        text = text.replace(MINUS, "-").replace(NB, " ").encode(encoding, "replace").decode(encoding)
    print(text)


def main(argv=None):
    """market-intelligence-eval [--ledger D] [--history H] [--config C] [--date AAAA-MM-JJ]."""
    parser = argparse.ArgumentParser(prog="market-intelligence-eval",
                                     description="Suivi des anticipations : échues, scores, hypothèses de marché")
    parser.add_argument("--ledger", type=Path, help="dossier du registre (défaut : [ledger] dir)")
    parser.add_argument("--history", type=Path, help="dossier de l'historique local (défaut : [history] dir)")
    parser.add_argument("--config", type=Path, help="configuration fusionnée avec celle par défaut")
    parser.add_argument("--date", help="jour d'évaluation AAAA-MM-JJ (défaut : aujourd'hui, heure de Paris)")
    args = parser.parse_args(argv)
    try:
        day = _day(args.date) if args.date else datetime.now(PARIS).date()
    except ValueError as exc:
        parser.error(str(exc))
    try:
        cfg = load_config(args.config)
        ledger = args.ledger or Path(cfg["ledger"]["dir"])
        history = args.history or Path(cfg["history"]["dir"])
        lines = _evaluation_lines(ledger, history, cfg, day)
    except ValueError as exc:
        print("ERREUR : " + str(exc), file=sys.stderr)
        return 1
    _emit("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
