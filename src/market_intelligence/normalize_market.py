"""One market of a 0.4 snapshot: value, status, computed changes, computed verification, or why there is none.

Every row of docs/DATA_CONTRACT.md §4 about ``markets[]`` and ``markets_ext[]``. Called by ``normalize``.
"""
from __future__ import annotations

import copy
from datetime import date, timedelta

from .config import instrument_spec
from .engine import MARKETS, parse_time
from .fmt import NB, number
from .horizons import change_between, month_before, reference_at, series
from .normalize_base import (
    CLOSES_OF, IN_SESSION, business_days, find_document, french_date, is_finite, option, published_late, safe_text,
    source_entry, source_id,
)
from .normalize_blocks import morning_codes
from .normalize_select import STATUS_BY_TYPE, max_age, select, stale
from .provenance import agrees, evidence_origins

MAX_CHANGE_GAP = 3                  # [normalize] max_change_gap_business_days
MAX_OTHERS = 2
NOT_COLLECTED = "non collecté : "
NO_LICENCE = "donnée sous licence, licence non prise"
UNLISTED = "aucune observation de la source prévue"
TYPE_WORDS = {"close": "clôture", "settlement": "cours de règlement", "fixing": "fixing", "spot": "cours au comptant",
              "reference_rate": "taux de référence", "yield_curve": "courbe officielle", "intraday": "cours en séance",
              "bond_yield": "rendement obligataire", "future_last": "dernier cours du contrat"}


# --- changes ------------------------------------------------------------------------------

def _previous(row, days, spec, ctx):
    """Dated rows before the observation, by date: local history, then the bundle, then the archived series (the
    last one wins a tie: it dates its sessions). Same data type and contract; an index in session reads its closes."""
    kind = CLOSES_OF.get(row.raw["data_type"], row.raw["data_type"])
    merged, code = {}, row.raw["instrument"]
    for r in series(ctx.history.get(code), kind, spec["unit"], row.contract, before=row.day):
        merged[r["date"]] = {"date": r["date"], "close": r["close"], "where": "historique local", "document": None}
    for day, (best, _checks) in days.items():
        if day < row.day and kind == row.raw["data_type"]:
            merged[day] = {"date": day, "close": best.raw["value"], "where": "collecte", "document": best.document}
    for archived in ctx.archived.get(code, []):
        for r in archived.rows if archived.key == (kind, row.contract) else []:
            if r["date"] < row.day:
                merged[r["date"]] = {"date": r["date"], "close": r["close"], "where": "série archivée",
                                     "document": archived.document}
    return [merged[day] for day in sorted(merged)]


def _used(reference, ctx):
    """Cite the document of a reference close."""
    if reference["document"] is not None:
        ctx.cite(reference["document"], weak=True)
    return reference


def _basis(row, previous):
    word = "clôture précédente" if row.raw["data_type"] in IN_SESSION else "observation précédente de même type"
    return word + " du " + french_date(previous["date"]) + " (" + previous["where"] + ")"


def _change(row, before, spec, ctx):
    """change_value, its unit, origin and comparison basis; no change of the day from too old an observation."""
    out = {"change_value": None, "change_unit": spec["change_unit"], "change_origin": None}
    if not before:
        return out | {"comparison_basis": "aucune observation précédente de même type (" + row.raw["data_type"]
                      + ") dans la collecte ni dans l'historique local"}
    basis, limit = _basis(row, before[-1]), option(ctx.cfg, "max_change_gap_business_days", MAX_CHANGE_GAP)
    gap = business_days(before[-1]["date"], row.day)
    if gap > limit:
        return out | {"comparison_basis": basis + ", " + str(gap) + " jours ouvrés avant (maximum " + str(limit)
                      + ") : variation du jour non calculée"}
    value = change_between(_used(before[-1], ctx)["close"], row.raw["value"], spec)
    if value is None:
        return out | {"comparison_basis": basis + " : prix nul ou négatif, variation non définie"}
    return out | {"change_value": value, "change_origin": "computed", "comparison_basis": basis}


def _horizon(row, before, target, spec, ctx):
    reference = reference_at(before, target)
    value = None if reference is None else change_between(reference["close"], row.raw["value"], spec)
    if value is None:
        return None
    _used(reference, ctx)
    return {"value": value, "unit": spec["change_unit"], "origin": "computed", "reference_date": reference["date"]}


def _changes(row, before, spec, ctx):
    day = date.fromisoformat(row.day)
    return {"1w": _horizon(row, before, day - timedelta(days=7), spec, ctx),
            "1m": _horizon(row, before, month_before(day), spec, ctx)}


# --- verification ----------------------------------------------------------------------------

def _check_asof(check, row, ctx):
    """Observation time of a cross-check of the same date as the observation, or None when it is not one."""
    try:
        moment = parse_time(check.get("asof"))
    except ValueError:
        return None
    if moment > ctx.cutoff or moment.date().isoformat() != row.day:
        return None
    return check["asof"]


def _declared_checks(row, bundle, ctx):
    """(document, value, asof, note) of the usable ``cross_source`` checks of the bundle for this observation."""
    code = row.raw["instrument"]
    for check in bundle.get("checks") or []:
        if check.get("instrument") != code or check.get("name", "cross_source") != "cross_source":
            continue
        document = find_document(check.get("document"), ctx, "Recoupement " + code)
        asof = _check_asof(check, row, ctx)
        same_type = check.get("data_type") in (None, row.raw["data_type"])
        if asof is None or not same_type or not is_finite(check.get("value")) or published_late(document, ctx.cutoff):
            ctx.reject("recoupements écartés", "date, type, valeur ou publication", code)
            continue
        yield document, check["value"], asof, check.get("note")


def _verification(row, others, spec, bundle, ctx):
    """Checks, with ``agrees`` computed here, and the status the 0.3 rules give them."""
    found = list(_declared_checks(row, bundle, ctx))
    known = {document["sha256"] for document, *_rest in found}
    found += [(r.document, r.raw["value"], r.raw["observed_at"], None) for r in others
              if r.document["sha256"] not in known]
    checks = [{"source_id": ctx.cite(document), "value": value, "asof": asof,
               "agrees": agrees(value, row.raw["value"], spec["unit"], ctx.cfg),
               "note": safe_text(note) if note else None} for document, value, asof, note in found]
    wrong = next((c for c in checks if not c["agrees"]), None)
    if wrong:
        decimals = max(spec["decimals"] or 0, 2)
        note = ("hors tolérance : " + number(wrong["value"], decimals) + " contre "
                + number(row.raw["value"], decimals))
        return {"status": "contradicted", "checks": checks,
                "discrepancy": {"source_id": wrong["source_id"], "value": wrong["value"], "note": note}}
    ver = {"status": "single_source", "checks": checks, "discrepancy": None}
    sources = {source_id(d): source_entry(d) for d in ctx.documents.values()}
    item = {"value": row.raw["value"], "source_id": source_id(row.document), "verification": ver}
    if row.official or len(evidence_origins(item, sources, ctx.cfg, spec["unit"])) >= 2:
        ver["status"] = "confirmed"
    return ver


# --- other readings ------------------------------------------------------------------------------

def _reading(row, spec):
    """« Autre relevé : taux de référence du 02/12/2026 (Banque centrale européenne) : 1,1604 »."""
    publisher = row.document.get("publisher") or row.document.get("origin") or row.source
    decimals = spec["decimals"] if isinstance(spec.get("decimals"), int) else 2
    level = number(row.raw["value"], decimals) + (NB + spec["unit"] if spec["unit"] else "")
    return ("Autre relevé : " + TYPE_WORDS.get(row.raw["data_type"], row.raw["data_type"]) + " du "
            + french_date(row.day) + " (" + safe_text(publisher, 60) + ") : " + level)


def _readings(rows, spec, ctx):
    """Notes of the other recent readings of an instrument: another series, or a source it does not show."""
    recent = [row for row in rows if not stale(row, ctx)][:MAX_OTHERS]
    for row in recent:
        ctx.cite(row.document, row.raw.get("published_at"), row.raw.get("published_precision"))
    return [_reading(row, spec) for row in recent]


# --- valued and unavailable ------------------------------------------------------------------------

def _delay(raw):
    minutes = raw.get("delay_minutes")
    return minutes if is_finite(minutes) and minutes >= 0 else None


def _valued(selection, spec, bundle, ctx):
    row, days = selection.primary, selection.days
    before, raw = _previous(row, days, spec, ctx), row.raw
    item = {"instrument": raw["instrument"], "id": spec["id"], "value": raw["value"], "unit": spec["unit"],
            "data_type": raw["data_type"], "contract": copy.deepcopy(raw.get("contract")),
            "asof": raw["observed_at"], "asof_precision": raw.get("asof_precision"), "extract": raw.get("extract"),
            "source_id": ctx.cite(row.document, raw.get("published_at"), raw.get("published_precision")),
            "collector": raw.get("collector"), "status": STATUS_BY_TYPE[raw["data_type"]], "status_label": None}
    if item["status"] == "delayed":
        item["delay_minutes"] = _delay(raw)
    item |= _change(row, before, spec, ctx)
    item["changes"] = _changes(row, before, spec, ctx)
    item["verification"] = _verification(row, days[row.day][1], spec, bundle, ctx)
    return item | {"notes": " ; ".join(_readings(selection.others, spec, ctx)) or None}


def _unavailable(code, spec, note):
    return {"instrument": code, "id": spec["id"], "value": None, "unit": spec["unit"], "change_value": None,
            "change_unit": spec["change_unit"], "status": "unavailable", "asof": None, "source_id": None,
            "notes": note}


def _stale(row, ctx):
    """Note of a stale observation, also written in the collection log."""
    limit = max_age(row, ctx)
    note = ("donnée périmée (stale) : dernière observation le " + french_date(row.day) + ", plus de "
            + str(limit) + (" jours ouvrés" if limit > 1 else " jour ouvré") + " avant l'édition")
    ctx.log.append({"url": row.document["url"], "at": row.document["retrieved_at"], "status": "stale",
                    "collector": row.raw.get("collector"), "note": row.raw["instrument"] + " : " + note})
    return note


# --- why there is none -------------------------------------------------------------------------------

def licensed(code, ctx):
    """True when nothing but a licence could give the instrument: no authorised source at all, or only a
    collector that did not run."""
    conf = ctx.cfg["instruments"].get("licence", {})
    if code in conf.get("required", []):
        return True
    ran = {entry.get("id") for entry in ctx.collectors if entry.get("status") != "skipped"}
    givers = [ident for ident, codes in conf.get("unless", {}).items() if code in codes]
    return bool(givers) and not ran.intersection(givers)


def failures(ctx):
    """[(collector id, texts of its errors, instruments it gives)] of the collectors that failed, even partly."""
    out = []
    for entry in ctx.collectors:
        if entry.get("status") not in ("ok", "skipped"):
            errors = [" ".join(str(v) for v in e.values()) if isinstance(e, dict) else str(e)
                      for e in entry.get("errors") or []]
            out.append((str(entry.get("id")), errors, _gives(entry, ctx)))
    return out


def _gives(entry, ctx):
    """Instruments of a collector: what its status line says, else its configuration."""
    if entry.get("instruments"):
        return entry["instruments"]
    conf = ctx.cfg.get("collect", {}).get("collectors", {}).get(entry.get("id"), {})
    return list(conf.get("instruments", {})) if isinstance(conf.get("instruments"), dict) else []


def collector_name(ident, ctx):
    """Institution behind a collector, for a text: never an internal identifier when a name is known."""
    conf = ctx.cfg.get("collect", {}).get("collectors", {}).get(ident, {})
    entry = next((c for c in ctx.collectors if c.get("id") == ident), {})
    documents = (d.get("publisher") for d in ctx.documents.values() if d.get("collector") == ident)
    return next((name for name in (conf.get("publisher"), entry.get("publisher"), *documents) if name), ident)


def failure_text(ident, errors, ctx):
    """« Deutsche Bundesbank (HTTP 503) »."""
    return collector_name(ident, ctx) + (" (" + safe_text(errors[0]) + ")" if errors else "")


def _cause(code, ctx):
    """Why an instrument has no observation: unusable ones, licence, the failed source that gives it; the other
    failures of the day are listed, never called the cause."""
    if code in ctx.rejected:
        return "observation " + ctx.rejected[code][-1]
    if licensed(code, ctx):
        return NO_LICENCE
    failed = failures(ctx)
    for ident, errors, codes in failed:
        about = [text for text in errors if code in text]
        if code in codes or about:
            return "source en échec : " + failure_text(ident, about or errors, ctx)
    note = "aucune observation dans la collecte"
    if failed:
        note += " ; sources en échec ce jour : " + ", ".join(failure_text(i, e, ctx) for i, e, _codes in failed)
    return note


# --- markets ---------------------------------------------------------------------------------------------

def market(code, rows, bundle, ctx):
    """Snapshot entry of one instrument: valued, stale, or not collected with its cause."""
    spec = instrument_spec(code, ctx.cfg)
    if not rows:
        return _unavailable(code, spec, NOT_COLLECTED + _cause(code, ctx))
    selection = select(code, rows, ctx)
    if selection is None:
        latest = sorted(rows, key=lambda r: (r.day,) + r.rank, reverse=True)
        return _unavailable(code, spec, " ; ".join([NOT_COLLECTED + UNLISTED] + _readings(latest, spec, ctx)))
    if stale(selection.primary, ctx):
        return _unavailable(code, spec, " ; ".join([_stale(selection.primary, ctx)]
                                                   + _readings(selection.others, spec, ctx)))
    return _valued(selection, spec, bundle, ctx)


def markets(rows, bundle, ctx):
    """(the 12, the extended ones): an extended instrument appears when collected, or when an authorised
    source should have given it; the others are covered by ``crossasset.coverage``. The instruments of the
    morning band are marked."""
    core = [market(code, rows.get(code), bundle, ctx) for code in MARKETS]
    extended = [market(code, rows.get(code), bundle, ctx) for code in ctx.cfg["instruments"]["extended"]
                if code in rows or code in ctx.rejected or not licensed(code, ctx)]
    for item in extended:
        if item["instrument"] in morning_codes(ctx.cfg):
            item["morning"] = True
    return core, extended


def missing_markets(items):
    """Missing entries of the 12: not licensed, or source unavailable (failure, late or stale data)."""
    reasons = {"not_licensed": [], "source_unavailable": []}
    for item in items:
        if item["value"] is None:
            licence = item["notes"] == NOT_COLLECTED + NO_LICENCE
            reasons["not_licensed" if licence else "source_unavailable"].append(item["instrument"])
    return [{"block": "markets", "items": codes, "reason": reason} for reason, codes in reasons.items() if codes]
