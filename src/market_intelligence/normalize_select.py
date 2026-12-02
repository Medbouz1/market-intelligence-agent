"""Which observation of an instrument an edition shows: contract checks, point in time, configured priority.

``usable_rows`` keeps the observations known at the cutoff; ``select`` chooses one per instrument
(``[collect.priority]``, else the latest, official first) with the days of its series and the cross-checks
of each day. Called by ``normalize`` and ``normalize_series``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple

from .config import instrument_spec
from .engine import parse_time
from .horizons import observed_day
from .normalize_base import business_days, find_document, is_finite, item_late, month_of, published_late, vintage_key
from .provenance import CONTRACT_TYPES, DATA_TYPES

STATUS_BY_TYPE = {"yield_curve": "reference", "bond_yield": "reference", "reference_rate": "reference",
                  "fixing": "fixing", "close": "close", "settlement": "close",
                  "spot": "delayed", "future_last": "delayed", "intraday": "delayed"}
MAX_AGE = 3                         # [instruments.staleness] default_business_days


@dataclass(frozen=True)
class Row:
    """One usable observation and its document."""
    raw: dict
    document: dict
    day: str                                         # observation date, in the offset as written
    moment: datetime
    index: int

    @property
    def contract(self):
        return month_of(self.raw.get("contract"))

    @property
    def key(self):
        """Series of the observation: data type and contract month."""
        return self.raw["data_type"], self.contract

    @property
    def source(self):
        return self.document["source_id"]

    @property
    def official(self):
        return self.document.get("kind") == "official"

    @property
    def rank(self):
        """Order inside one day: official first, then the latest time, then the bundle order."""
        return self.official, self.moment, -self.index


class Selection(NamedTuple):
    primary: Row
    days: dict                                       # day -> (row, its cross-checks) of the primary's series
    others: list                                     # latest row of every other series or source


# --- usable observations ----------------------------------------------------------------

def _check(obs, ctx):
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


def _unusable(obs, document, ctx):
    """Why an observation is not used: no contract month, or not known at the cutoff; None otherwise."""
    if obs["data_type"] in CONTRACT_TYPES and month_of(obs.get("contract")) is None:
        return "sans échéance de contrat"
    if parse_time(obs["observed_at"]) > ctx.cutoff:
        return "observée après l'heure d'arrêt"
    if obs.get("asof_precision") == "date" and observed_day(obs["observed_at"]) >= ctx.day:
        return "datée du jour de l'arrêt, heure inconnue : peut-être après l'heure d'arrêt"
    if published_late(document, ctx.cutoff):
        return "document publié après l'heure d'arrêt"
    return item_late(obs, ctx.cutoff)


def usable_rows(bundle, ctx):
    """{code: usable rows in bundle order}; the others go to ``ctx.rejected``, counted in the stage note."""
    out = {}
    for n, obs in enumerate(bundle.get("observations") or []):
        _check(obs, ctx)
        document = find_document(obs.get("document"), ctx, "Observation " + obs["instrument"])
        reason = _unusable(obs, document, ctx)
        if reason:
            ctx.rejected.setdefault(obs["instrument"], []).append(reason)
        else:
            moment = parse_time(obs["observed_at"])
            row = Row(obs, document, observed_day(obs["observed_at"]).isoformat(), moment, n)
            out.setdefault(obs["instrument"], []).append(row)
    ctx.info += [code + " : " + str(len(reasons)) + " observation(s) ignorée(s) (" + reasons[-1] + ")"
                 for code, reasons in ctx.rejected.items()]
    return out


# --- staleness ------------------------------------------------------------------------------

def max_age(row, ctx):
    """Maximum age of an observation, in business days: instrument, then data type, then default."""
    conf = ctx.cfg["instruments"].get("staleness", {})
    default = conf.get("default_business_days", MAX_AGE)
    by_type = conf.get("data_type", {}).get(row.raw["data_type"], default)
    return conf.get("instrument", {}).get(row.raw["instrument"], by_type)


def stale(row, ctx):
    return business_days(row.day, ctx.day) > max_age(row, ctx)


# --- priority ---------------------------------------------------------------------------------

def priority(code, cfg):
    """``[collect.priority]`` list of an instrument, None without one."""
    order = cfg.get("collect", {}).get("priority", {}).get(code)
    if order is None:
        return None
    if not isinstance(order, list) or not order or not all(isinstance(e, str) and e.strip() for e in order):
        raise ValueError("Configuration invalide : [collect.priority] " + code
                         + " : liste « collecteur:type » attendue")
    return order


def _gives(who, collector, document):
    """True when ``who`` names a collector or a source (or their family: « ecb » for « ecb_fx »), or the nature
    of the document (« official »)."""
    who = who.strip().casefold()
    if who == document.get("kind"):
        return True
    names = (str(name).casefold() for name in (collector, document.get("source_id")) if name)
    return any(name == who or name.startswith((who + "_", who + "-")) for name in names)


def place(collected, document, order):
    """Rank of an observation or a series in a priority list (« collector:type », or « collector »), None when
    it is not in it."""
    for n, entry in enumerate(order):
        who, _, kind = entry.partition(":")
        if kind.strip() in ("", collected.get("data_type")) and _gives(who, collected.get("collector"), document):
            return n
    return None


def main_type(order):
    """Data type of the first entry of a priority list, when it gives one."""
    kind = order[0].partition(":")[2].strip() if order else ""
    return kind or None


# --- selection --------------------------------------------------------------------------------

def _best(rows, eligible, source):
    """(row of one day of one series, rows that cross-check it), None without an eligible row: the preferred
    source first. Within a source, an older vintage or an earlier time is superseded, not a cross-check."""
    newest = {}
    for row in rows:
        newest[row.source] = max(newest.get(row.source, ""), vintage_key(row.raw.get("vintage")))
    live = [r for r in rows if vintage_key(r.raw.get("vintage")) == newest[r.source]]
    choice = [r for r in live if r.index in eligible]
    if not choice:
        return None
    primary = max(choice, key=lambda r: (r.source == source,) + r.rank)
    return primary, [r for r in live if r is not primary and not _superseded(r, primary)]


def _superseded(row, primary):
    """A copy, or an earlier reading, of the same source."""
    return row.source == primary.source and (row.moment != primary.moment or row.raw["value"] == primary.raw["value"])


def days_of(rows, key, eligible, source, last):
    """{day: (row, its cross-checks)} of one series up to ``last``, in date order."""
    days = {}
    for row in rows:
        if row.key == key and row.day <= last:
            days.setdefault(row.day, []).append(row)
    found = {day: _best(days[day], eligible, source) for day in sorted(days)}
    return {day: pair for day, pair in found.items() if pair}


def eligible_rows(code, rows, cfg):
    """[(rank, row)] of the rows an instrument may show."""
    order = priority(code, cfg)
    if order is None:
        return [(0, row) for row in rows]
    return [(n, row) for n, row in ((place(row.raw, row.document, order), row) for row in rows) if n is not None]


def _other_rows(rows, primary):
    """Latest row of every other series or source, the latest first; the days of the primary's own series before
    it are its past, not another reading."""
    latest = {}
    for row in rows:
        if row.key == primary.key and row.day <= primary.day:
            continue
        ident = (row.source, row.key)
        if ident not in latest or (row.day,) + row.rank > (latest[ident].day,) + latest[ident].rank:
            latest[ident] = row
    return sorted(latest.values(), key=lambda r: (r.day,) + r.rank, reverse=True)


def select(code, rows, ctx):
    """Selection of an instrument; None when no row may be shown.

    The first entry of the priority list with an observation that is not stale wins; when all are stale, the
    latest one (the caller marks it)."""
    ranked = eligible_rows(code, rows, ctx.cfg)
    if not ranked:
        return None
    latest = [max((row for m, row in ranked if m == n), key=lambda r: (r.day,) + r.rank)
              for n in sorted({n for n, _row in ranked})]
    chosen = next((row for row in latest if not stale(row, ctx)), None) or max(latest, key=lambda r: r.day)
    days = days_of(rows, chosen.key, {row.index for _n, row in ranked}, chosen.source, chosen.day)
    primary = days[chosen.day][0]
    return Selection(primary, days, _other_rows(rows, primary))
