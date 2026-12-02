"""Computed horizons of one series of the local history: 5 sessions, week, month and year to date,
distance to the 52-week extremes, current run of same-sign days.

Pure functions, no I/O. A series is one instrument, ONE data type, one unit and one contract: types are
never mixed. No look-ahead: only the rows known at ``asof`` count. A horizon that cannot be computed is
None with its reason, never a partial figure; each computed one names its reference date. The series
primitives (``series``, ``change_between``, ``reference_at``) also serve ``normalize`` and ``curves``.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

from .config import instrument_spec
from .engine import parse_time
from .fmt import PARIS, shown
from .normalize_base import CLOSES_OF, edition_config
from .technicals import MAX_GAP_DAYS, _not_daily

KEYS = ("sessions_5", "wtd", "mtd", "ytd", "high_52w", "low_52w", "run")
SESSIONS = 5
YEAR_DAYS = 364                      # 52 weeks
RUN_UNIT = "séances"
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


# --- series primitives ------------------------------------------------------------

def observed_day(iso):
    """Observation date of an ISO time, in the offset as written (the rule of ``history``)."""
    return parse_time(iso).date()


def series(rows, data_type, unit, contract=None, before=None, until=None):
    """Rows of one data type, unit and contract month, by date, dated before ``before`` and on or before
    ``until`` (AAAA-MM-JJ) when given. A row without a type belongs to no series."""
    out = [row for row in rows or []
           if data_type and row.get("data_type") == data_type and (row.get("unit") or "") == (unit or "")
           and (row.get("contract") or None) == (contract or None)
           and (before is None or row["date"] < before) and (until is None or row["date"] <= until)]
    return sorted(out, key=lambda row: row["date"])


def change_between(before, after, spec):
    """Change from ``before`` to ``after`` in the instrument's ``change_unit``, exact on decimals then rounded
    as displayed (``fmt.shown``: % and pts to 2 decimals, pb to 0); None for a return on a price <= 0."""
    a, b, unit = Decimal(str(before)), Decimal(str(after)), spec["change_unit"]
    if unit == "%":
        if a <= 0:
            return None
        raw = (b / a - 1) * 100
    else:
        raw = (b - a) * (100 if unit == "pb" and spec.get("unit") == "%" else 1)
    return shown(raw, unit) + 0.0               # + 0.0 turns -0.0 into 0.0


def month_before(day):
    """Same day one calendar month earlier, clamped to the end of a shorter month."""
    year, month = (day.year, day.month - 1) if day.month > 1 else (day.year - 1, 12)
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def reference_at(rows, target, tolerance=MAX_GAP_DAYS):
    """Last of the dated ``rows`` on or before ``target``, at most ``tolerance`` days older, else None:
    a reference far older than its label (one week, one month) would misname the change."""
    known = [row for row in rows if row["date"] <= target.isoformat()]
    if not known or (target - date.fromisoformat(known[-1]["date"])).days > tolerance:
        return None
    return known[-1]


def last_day(asof):
    """Last usable row date: ``asof`` itself for a date (AAAA-MM-JJ); for a time (ISO text or datetime), the
    day before it in Paris, because a value dated on the cutoff day is published after it."""
    try:
        if isinstance(asof, str) and _DAY.fullmatch(asof):
            return date.fromisoformat(asof)
        moment = asof if isinstance(asof, datetime) else parse_time(asof)
        if moment.utcoffset() is None:
            raise ValueError(str(asof))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Date de coupure invalide « " + str(asof) + " » (AAAA-MM-JJ ou heure avec fuseau)") from exc
    return moment.astimezone(PARIS).date() - timedelta(days=1)


# --- horizons ---------------------------------------------------------------------

def _entry(value=None, unit=None, reference=None, reason=None, partial=False):
    return {"value": value, "unit": unit, "reference_date": reference["date"] if reference else None,
            "reference_value": reference["close"] if reference else None, "reason": reason, "partial": partial}


def _none(reason):
    return _entry(reason=reason)


def _days(rows):
    return [date.fromisoformat(row["date"]) for row in rows]


def _long_gap(rows):
    """Reason naming the last gap longer than MAX_GAP_DAYS between two rows, or None."""
    for a, b in reversed(list(zip(rows, rows[1:]))):
        gap = (date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days
        if gap > MAX_GAP_DAYS:
            return "écart de " + str(gap) + " j entre le " + a["date"] + " et le " + b["date"]
    return None


def _changed(reference, last, spec):
    value = change_between(reference["close"], last["close"], spec)
    if value is None:
        return _none("prix de référence nul ou négatif (" + reference["date"] + ")")
    return _entry(value, spec["change_unit"], reference)


def _sessions(rows, spec):
    window = rows[-(SESSIONS + 1):]
    if len(window) <= SESSIONS:
        return _none("historique insuffisant (n = " + str(len(rows)) + ", " + str(SESSIONS + 1) + " requis)")
    broken = _long_gap(window) or _not_daily(_days(window))
    return _none(broken) if broken else _changed(window[0], rows[-1], spec)


def _since(rows, start, spec):
    """Change since the last observation before ``start`` (first day of the period)."""
    before = [row for row in rows if row["date"] < start.isoformat()]
    if not before:
        return _none("historique insuffisant : aucune observation avant le " + start.isoformat())
    reference = reference_at(before, start - timedelta(days=1))
    if reference is None:
        return _none("observation de référence trop ancienne (" + before[-1]["date"] + ", avant le "
                     + start.isoformat() + ")")
    return _changed(reference, rows[-1], spec)


def _extreme(rows, pick, spec):
    """Distance of the last close to the highest or lowest close of 52 weeks (the latest one on a tie)."""
    last = date.fromisoformat(rows[-1]["date"])
    start = last - timedelta(days=YEAR_DAYS)
    if date.fromisoformat(rows[0]["date"]) > start + timedelta(days=MAX_GAP_DAYS):
        return _none("historique insuffisant : première observation le " + rows[0]["date"] + ", 52 semaines requises")
    window = [row for row in rows if row["date"] >= start.isoformat()]
    broken = _long_gap(window)
    if broken:
        return _none(broken)
    level = pick(row["close"] for row in window)
    return _changed([row for row in window if row["close"] == level][-1], rows[-1], spec)


def _sign(a, b):
    diff = Decimal(str(b["close"])) - Decimal(str(a["close"]))
    return (diff > 0) - (diff < 0)


def _run(rows):
    """Signed number of consecutive daily changes of the same sign up to the last row (0: last change nil);
    ``partial`` when the known series stops before the run does."""
    if len(rows) < 2:
        return _none("historique insuffisant (n = " + str(len(rows)) + ", 2 requis)")
    tail = rows[-(SESSIONS + 1):]
    irregular = _not_daily(_days(tail)) if len(tail) > SESSIONS else None
    if irregular:
        return _none(irregular)
    if _long_gap(rows[-2:]):
        return _none(_long_gap(rows[-2:]))
    sign, start = _sign(rows[-2], rows[-1]), len(rows) - 2
    if sign == 0:
        return _entry(0, RUN_UNIT, rows[-2])
    while start > 0 and not _long_gap(rows[start - 1:start + 1]) and _sign(rows[start - 1], rows[start]) == sign:
        start -= 1
    partial = start == 0 or _long_gap(rows[start - 1:start + 1]) is not None
    return _entry(sign * (len(rows) - 1 - start), RUN_UNIT, rows[start], partial=partial)


def compute(rows, spec, asof, *, data_type=None, contract=None):
    """Horizons of the series known at ``asof`` (a date, included, or a cutoff time: see ``last_day``).

    ``spec`` gives ``unit`` and ``change_unit``; ``data_type`` defaults to that of the last known row.
    Returns {"last", "last_date", "data_type", "values": {key: entry}}, the keys of ``KEYS``; an entry is
    {"value", "unit", "reference_date", "reference_value", "reason", "partial"}.
    """
    until = last_day(asof).isoformat()
    known = sorted((row for row in rows or [] if row["date"] <= until), key=lambda row: row["date"])
    if data_type is None and known:
        data_type = known[-1].get("data_type")
    kept = series(known, data_type, spec.get("unit"), contract)
    out = {"last": kept[-1]["close"] if kept else None, "last_date": kept[-1]["date"] if kept else None,
           "data_type": data_type}
    if not kept:
        return out | {"values": {key: _none("historique insuffisant (n = 0)") for key in KEYS}}
    last = date.fromisoformat(kept[-1]["date"])
    values = (_sessions(kept, spec), _since(kept, last - timedelta(days=last.weekday()), spec),
              _since(kept, last.replace(day=1), spec), _since(kept, last.replace(month=1, day=1), spec),
              _extreme(kept, max, spec), _extreme(kept, min, spec), _run(kept))
    return out | {"values": dict(zip(KEYS, values))}


def contract_month(item):
    """Contract month of a market item (history column ``contract``), or None."""
    contract = item.get("contract")
    return (contract.get("month") if isinstance(contract, dict) else None) or None


def for_item(item, rows, spec, cutoff):
    """Horizons of one valued market of a snapshot: the history rows before its observation, closed by the
    observation itself. None when the market is unavailable; ValueError when observed after ``cutoff``."""
    if item.get("value") is None:
        return None
    moment = cutoff if isinstance(cutoff, datetime) else parse_time(cutoff)
    if parse_time(item["asof"]) > moment:
        raise ValueError("Horizons " + str(item.get("instrument")) + " : observation après l'heure d'arrêt")
    day, contract = observed_day(item["asof"]).isoformat(), contract_month(item)
    kind = CLOSES_OF.get(item.get("data_type"), item.get("data_type"))
    current = {"date": day, "close": item["value"], "unit": spec.get("unit"), "data_type": kind,
               "contract": contract}
    before = series(rows, kind, spec.get("unit"), contract, before=day)
    return compute(before + [current], spec, day, data_type=kind, contract=contract)


def horizons_block(snapshot, rows_by_instrument, cfg):
    """{code: horizons} of the valued markets of a snapshot; ``rows_by_instrument``: {code: history rows}."""
    cfg = edition_config(cfg)
    cutoff = parse_time(snapshot["edition"]["asof"])
    out = {}
    for item in list(snapshot.get("markets") or []) + list(snapshot.get("markets_ext") or []):
        spec = instrument_spec(item["instrument"], cfg)
        if spec is not None and item.get("value") is not None:
            out[item["instrument"]] = for_item(item, (rows_by_instrument or {}).get(item["instrument"]), spec, cutoff)
    return out
