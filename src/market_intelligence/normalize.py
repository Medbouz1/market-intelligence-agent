"""Collection bundle -> data blocks of a 0.4 snapshot (docs/DATA_CONTRACT.md §4). No network, no AI.

``normalize`` computes what the assistant used to declare: market status, changes, verification status.
It never invents: a missing, late or stale value is None with its reason. Nothing observed or published
after the edition cutoff is used. A contract error raises ``ValueError`` (French message); an item of a
secondary block (``normalize_blocks``) that cannot be used is left out and named in the note of the
``normalize`` stage. Written blocks are not produced here. ``seed_history`` feeds the local history with
the earlier rows of the bundle.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import history as hist
from . import normalize_blocks as blocks
from .config import instrument_spec
from .engine import MARKETS, parse_time
from .fmt import PARIS, number
from .horizons import change_between, month_before, observed_day, reference_at, series
from .normalize_base import (
    build_context, cited_sources, edition_config, find_document, french_date, is_finite, is_text, item_late,
    published_late, safe_text, source_entry, source_id, vintage_key,
)
from .provenance import DATA_TYPES, agrees, evidence_origins
from .technicals import MAX_GAP_DAYS

__all__ = ["SCHEMA_VERSION", "edition_config", "normalize", "seed_history", "source_entry", "source_id"]
SCHEMA_VERSION = "0.4"
STATUS_BY_TYPE = {"yield_curve": "reference", "bond_yield": "reference", "reference_rate": "reference",
                  "fixing": "fixing", "close": "close", "settlement": "close"}
MAX_AGE = 3                         # [instruments.staleness] default_business_days
NOT_COLLECTED = "non collecté : "
NO_LICENCE = "donnée sous licence, licence non prise"


@dataclass(frozen=True)
class _Row:
    """One usable observation and its document."""
    raw: dict
    document: dict
    day: str                                         # observation date, in the offset as written
    index: int

    @property
    def contract(self):
        return (self.raw.get("contract") or {}).get("month")

    @property
    def key(self):
        return self.raw["data_type"], self.contract

    @property
    def rank(self):
        return self.document.get("kind") == "official", -self.index


# --- observations ---------------------------------------------------------------------

def _check_observation(obs, ctx):
    """Contract errors of one observation."""
    code = obs.get("instrument")
    spec = instrument_spec(code, ctx.cfg)
    if spec is None:
        raise ValueError("Observation : instrument inconnu de la configuration : " + str(code))
    kind = obs.get("data_type")
    if kind not in DATA_TYPES or kind not in STATUS_BY_TYPE:
        raise ValueError("Observation " + code + " : type de donnée sans règle de statut (" + str(kind) + ")")
    if not is_finite(obs.get("value")):
        raise ValueError("Observation " + code + " : valeur non numérique")
    if (obs.get("unit") or "") != (spec["unit"] or ""):
        raise ValueError("Observation " + code + " : unité « " + str(obs.get("unit")) + " », « "
                         + str(spec["unit"]) + " » attendu")


def _late(obs, document, ctx):
    """Why an observation was not known at the cutoff, or None."""
    moment = parse_time(obs["observed_at"])
    today = ctx.day.isoformat()
    if moment > ctx.cutoff:
        return "observée après l'heure d'arrêt"
    if obs.get("asof_precision") == "date" and observed_day(obs["observed_at"]).isoformat() >= today:
        return "datée du jour de l'arrêt, heure inconnue : peut-être après l'heure d'arrêt"
    if published_late(document, ctx.cutoff):
        return "document publié après l'heure d'arrêt"
    return item_late(obs, ctx.cutoff)


def _rows(bundle, ctx):
    """{code: usable rows in bundle order}; the late ones go to ``ctx.rejected``."""
    out = {}
    for n, obs in enumerate(bundle.get("observations") or []):
        _check_observation(obs, ctx)
        document = find_document(obs.get("document"), ctx, "Observation " + obs["instrument"])
        late = _late(obs, document, ctx)
        if late:
            ctx.rejected.setdefault(obs["instrument"], []).append(late)
        else:
            day = observed_day(obs["observed_at"]).isoformat()
            out.setdefault(obs["instrument"], []).append(_Row(obs, document, day, n))
    ctx.info += [code + " : " + str(len(reasons)) + " observation(s) ignorée(s) (" + reasons[-1] + ")"
                 for code, reasons in ctx.rejected.items()]
    return out


def _best(rows):
    """(primary row of one day of one series, rows that cross-check it): official first, then bundle order;
    within a source, a row of an older vintage is superseded, not a cross-check."""
    newest = {}
    for row in rows:
        sid = row.document["source_id"]
        newest[sid] = max(newest.get(sid, ""), vintage_key(row.raw.get("vintage")))
    live = [r for r in rows if vintage_key(r.raw.get("vintage")) == newest[r.document["source_id"]]]
    primary = max(live, key=lambda r: r.rank)
    return primary, [r for r in live if r is not primary and not (
        r.document["source_id"] == primary.document["source_id"] and r.raw["value"] == primary.raw["value"])]


def _by_day(rows):
    """{day: (primary, cross-checking rows)} of the series of the latest observation (one data type, one
    contract), the latest day last."""
    latest = max(rows, key=lambda r: (r.day,) + r.rank)
    days = {}
    for row in rows:
        if row.key == latest.key:
            days.setdefault(row.day, []).append(row)
    return {day: _best(days[day]) for day in sorted(days)}


# --- one market -----------------------------------------------------------------------

def _business_age(day, today):
    """Weekdays after ``day`` up to ``today`` included."""
    span = (today - date.fromisoformat(day)).days
    return sum(1 for n in range(span) if (today - timedelta(days=n)).weekday() < 5)


def _max_age(row, ctx):
    conf = ctx.cfg["instruments"].get("staleness", {})
    default = conf.get("default_business_days", MAX_AGE)
    by_type = conf.get("data_type", {}).get(row.raw["data_type"], default)
    return conf.get("instrument", {}).get(row.raw["instrument"], by_type)


def _previous(row, days, spec, ctx):
    """Dated rows of the same series before the observation, by date: history, then bundle (which wins a tie)."""
    stored = series(ctx.history.get(row.raw["instrument"]), row.raw["data_type"], spec["unit"], row.contract,
                    before=row.day)
    merged = {r["date"]: {"date": r["date"], "close": r["close"], "where": "historique local"} for r in stored}
    merged |= {day: {"date": day, "close": best.raw["value"], "where": "collecte"}
               for day, (best, _checks) in days.items() if day < row.day}
    return [merged[day] for day in sorted(merged)]


def _change(row, before, spec):
    """change_value, its unit, origin and comparison basis."""
    out = {"change_value": None, "change_unit": spec["change_unit"], "change_origin": None}
    if not before:
        return out | {"comparison_basis": "aucune observation précédente de même type (" + row.raw["data_type"]
                      + ") dans la collecte ni dans l'historique local"}
    previous = before[-1]
    basis = "observation précédente de même type du " + french_date(previous["date"]) + " (" + previous["where"] + ")"
    gap = (date.fromisoformat(row.day) - date.fromisoformat(previous["date"])).days
    if gap > MAX_GAP_DAYS:
        basis += ", " + str(gap) + " jours avant : pas une variation quotidienne"
    value = change_between(previous["close"], row.raw["value"], spec)
    if value is None:
        return out | {"comparison_basis": basis + " : prix nul ou négatif, variation non définie"}
    return out | {"change_value": value, "change_origin": "computed", "comparison_basis": basis}


def _horizon(row, before, target, spec):
    reference = reference_at(before, target)
    value = None if reference is None else change_between(reference["close"], row.raw["value"], spec)
    if value is None:
        return None
    return {"value": value, "unit": spec["change_unit"], "origin": "computed", "reference_date": reference["date"]}


def _changes(row, before, spec):
    day = date.fromisoformat(row.day)
    return {"1w": _horizon(row, before, day - timedelta(days=7), spec),
            "1m": _horizon(row, before, month_before(day), spec)}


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
            ctx.notes.append(code + " : recoupement écarté (date, type, valeur ou publication : "
                             + str(check.get("source_id")) + ")")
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
    if row.document.get("kind") == "official" or len(evidence_origins(item, sources, ctx.cfg, spec["unit"])) >= 2:
        ver["status"] = "confirmed"
    return ver


def _valued(row, days, spec, bundle, ctx):
    before, raw = _previous(row, days, spec, ctx), row.raw
    item = {"instrument": raw["instrument"], "id": spec["id"], "value": raw["value"], "unit": spec["unit"],
            "data_type": raw["data_type"], "contract": copy.deepcopy(raw.get("contract")), "asof": raw["observed_at"],
            "asof_precision": raw.get("asof_precision"), "extract": raw.get("extract"),
            "source_id": ctx.cite(row.document, raw.get("published_at"), raw.get("published_precision")),
            "collector": raw.get("collector"),
            "status": STATUS_BY_TYPE[raw["data_type"]], "status_label": None}
    return (item | _change(row, before, spec)
            | {"changes": _changes(row, before, spec),
               "verification": _verification(row, days[row.day][1], spec, bundle, ctx), "notes": None})


def _unavailable(code, spec, note):
    return {"instrument": code, "id": spec["id"], "value": None, "unit": spec["unit"], "change_value": None,
            "change_unit": spec["change_unit"], "status": "unavailable", "asof": None, "source_id": None,
            "notes": note}


def _stale(row, limit, ctx):
    """Note of a stale observation, also written in the collection log."""
    note = ("donnée périmée (stale) : dernière observation le " + french_date(row.day) + ", plus de " + str(limit)
            + " jours ouvrés avant l'édition")
    ctx.log.append({"url": row.document["url"], "at": row.document["retrieved_at"], "status": "stale",
                    "collector": row.raw.get("collector"), "note": row.raw["instrument"] + " : " + note})
    return note


def _licensed(code, cfg):
    return code in cfg["instruments"].get("licence", {}).get("required", [])


def _failures(ctx):
    """[(collector id, texts of its errors, instruments it declares)] of the collectors that failed, even partly."""
    out = []
    for entry in ctx.collectors:
        if entry.get("status") not in ("ok", "skipped"):
            errors = [" ".join(str(v) for v in e.values()) if isinstance(e, dict) else str(e)
                      for e in entry.get("errors") or []]
            out.append((str(entry.get("id")), errors, entry.get("instruments") or []))
    return out


def _failure_text(name, errors, word=""):
    return name + word + (" (" + safe_text(errors[0]) + ")" if errors else "")


def _cause(code, ctx):
    """Why an instrument has no observation: late ones, licence, the failed collector that names it; the other
    failures of the day are listed, never called the cause."""
    if code in ctx.rejected:
        return "observation " + ctx.rejected[code][-1]
    if _licensed(code, ctx.cfg):
        return NO_LICENCE
    failures = _failures(ctx)
    for name, errors, codes in failures:
        about = [text for text in errors if code in text]
        if code in codes or about:
            return "collecteur " + _failure_text(name, about or errors, " en échec")
    note = "aucune observation dans la collecte"
    if failures:
        note += " ; collecteurs en échec ce jour : " + ", ".join(_failure_text(n, e) for n, e, _codes in failures)
    return note


def _market(code, rows, bundle, ctx):
    """Snapshot entry of one instrument: valued, stale, or not collected with its cause."""
    spec = instrument_spec(code, ctx.cfg)
    if not rows:
        return _unavailable(code, spec, NOT_COLLECTED + _cause(code, ctx))
    days = _by_day(rows)
    row = days[max(days)][0]
    limit = _max_age(row, ctx)
    if _business_age(row.day, ctx.day) > limit:
        return _unavailable(code, spec, _stale(row, limit, ctx))
    return _valued(row, days, spec, bundle, ctx)


def _markets(rows, bundle, ctx):
    """(the 12, the extended ones): an extended instrument appears when collected, or when an authorised
    source should have given it (no licence needed); the others are covered by ``crossasset.coverage``."""
    core = [_market(code, rows.get(code), bundle, ctx) for code in MARKETS]
    extended = [_market(code, rows.get(code), bundle, ctx) for code in ctx.cfg["instruments"]["extended"]
                if code in rows or code in ctx.rejected or not _licensed(code, ctx.cfg)]
    return core, extended


# --- edition and production --------------------------------------------------------------

def _log(bundle, ctx):
    out = []
    for entry in (bundle.get("log") or []) + ctx.log:
        note = entry.get("note")
        out.append(dict(entry, note=safe_text(note)) if is_text(note) else dict(entry))
    return out


def _collect_stage(bundle, ctx):
    """Outcome of the collection, with the collectors not « ok »; failed when nothing was read."""
    failures = _failures(ctx)
    status = "failed" if not ctx.documents else "partial" if failures else "ok"
    note = " ; ".join(name + (" : " + safe_text(errors[0]) if errors else "") for name, errors, _codes in failures)
    return {"name": "collect", "status": status, "started_at": bundle["run"]["started_at"],
            "ended_at": bundle["run"]["ended_at"], "note": note or None}


def _missing_markets(items, ctx):
    """Missing entries of the 12: not licensed, or source unavailable (failure, late or stale data)."""
    reasons = {"not_licensed": [], "source_unavailable": []}
    for item in items:
        if item["value"] is None:
            licence = item["notes"] == NOT_COLLECTED + NO_LICENCE
            reasons["not_licensed" if licence else "source_unavailable"].append(item["instrument"])
    return [{"block": "markets", "items": codes, "reason": reason} for reason, codes in reasons.items() if codes]


def _missing_critical(ctx):
    """Failed critical collectors: marked so by the collection, or named (collector or source id) in
    ``[collect] critical_sources``."""
    critical, down = set(ctx.cfg.get("collect", {}).get("critical_sources", [])), []
    for entry in ctx.collectors:
        name = str(entry.get("id"))
        names = {name, entry.get("source_id")} | {d["source_id"] for d in ctx.documents.values()
                                                  if d.get("collector") == name}
        if entry.get("status") == "failed" and (entry.get("critical") is True or critical & names):
            down.append(name)
    return [{"block": "sources", "items": down, "reason": "source_unavailable"}] if down else []


def _missing_events(bundle, events):
    if len(events) == blocks.MAX_EVENTS:
        return []
    return [{"block": "events", "reason": "input_missing" if bundle.get("calendar") else "source_unavailable"}]


def _edition(bundle, missing, stages, ctx):
    collection = {"started_at": bundle["run"]["started_at"], "ended_at": bundle["run"]["ended_at"],
                  "pages_opened": len(ctx.documents), "log": _log(bundle, ctx)}
    budget = ctx.cfg.get("collect", {}).get("budget_pages")
    if budget is not None:
        collection["budget_pages"] = budget
    return {"date": bundle["edition"]["date"], "asof": bundle["edition"]["asof"], "timezone": "Europe/Paris",
            "period_start": ctx.period_start.isoformat(), "collection": collection,
            "production": {"pipeline": "automated", "bundle_id": bundle.get("bundle_id"), "stages": stages,
                           "missing": missing}}


def normalize(bundle, cfg, history=None, *, period_start=None, now=None):
    """Data blocks of a 0.4 snapshot. ``history``: {code: rows of ``history.load``}; ``period_start``: cutoff of
    the previous edition (ISO text or datetime), by default the previous business day at 08:00 in Paris;
    ``now``: time written in the ``normalize`` stage (the clock by default). ``edition.production.mode`` is
    left to ``schema_v4.finalize_mode``."""
    started = now or datetime.now(PARIS)
    ctx = build_context(bundle, cfg, history, period_start)
    rows = _rows(bundle, ctx)
    markets, extended = _markets(rows, bundle, ctx)
    releases = blocks.releases(bundle, ctx)
    events, agenda = blocks.calendar(bundle, ctx)
    headlines = blocks.headlines(bundle, ctx)
    missing = _missing_markets(markets, ctx) + _missing_critical(ctx) + _missing_events(bundle, events)
    stage = {"name": "normalize", "status": "partial" if ctx.notes else "ok", "started_at": started.isoformat(),
             "ended_at": (now or datetime.now(PARIS)).isoformat(),
             "note": " ; ".join(ctx.notes + ctx.info) or None}
    return {"schema_version": SCHEMA_VERSION,
            "edition": _edition(bundle, missing, [_collect_stage(bundle, ctx), stage], ctx),
            "synthetic": False, "sources": cited_sources(ctx), "markets": markets, "markets_ext": extended,
            "releases": releases, "headlines": headlines, "events": events, "agenda": agenda,
            "portfolio": {"status": "inaccessible"}}


# --- local history -------------------------------------------------------------------------

def seed_history(bundle, cfg, history_dir):
    """Append the earlier rows of the bundle (before the latest observation of each instrument, same data
    type) to the local history: append-only, an existing value is kept and the conflict reported.

    Estimated times and contradicted values stay out. Returns the dict of ``history.append_from_report``.
    """
    ctx = build_context(bundle, cfg, None, None)
    result = {"added": 0, "skipped": 0, "enriched": 0, "conflicts": [], "breaks": [], "excluded": []}
    for code, rows in _rows(bundle, ctx).items():
        days = _by_day(rows)
        incoming = []
        for day, (row, others) in list(days.items())[:-1]:
            reason = _seed_issue(row, others, code, ctx)
            if reason:
                result["excluded"].append(code + " " + day + " : non enregistré dans l'historique : " + reason)
            else:
                incoming.append(_seed_row(row))
        added = hist.append_rows(code, incoming, history_dir)
        for key in ("added", "skipped", "enriched"):
            result[key] += added[key]
        result["conflicts"] += added["conflicts"]
        result["breaks"] += [code] if added["new_break"] else []
    return result


def _seed_issue(row, others, code, ctx):
    unit = instrument_spec(code, ctx.cfg)["unit"]
    if row.raw.get("asof_precision") == "estimated":
        return "heure d'observation estimée"
    if any(not agrees(r.raw["value"], row.raw["value"], unit, ctx.cfg) for r in others):
        return "valeur contredite"
    return None


def _seed_row(row):
    return {"date": row.day, "close": float(row.raw["value"]), "unit": row.raw.get("unit") or None,
            "data_type": row.raw["data_type"], "contract": row.contract, "source": source_id(row.document),
            "origin": "official" if row.document.get("kind") == "official" else "edition",
            "collected_at": row.document["retrieved_at"]}
