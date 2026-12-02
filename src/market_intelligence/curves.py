"""Sovereign curve slopes (2s10s, 10s30s, 2s30s) and 10-year spreads, computed from collected yields.

Pure functions, no I/O. A row is computed only when its two legs are collected AND dated the same day (local
observation date); otherwise it says « non calculé » with both dates. Its changes (day, one week, one month)
compare with a common earlier date of the two legs in the local history, same data types, never later than
the observation. Display figures in basis points, rounded as the rest of the report (``fmt.shown``).
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import TypedDict

from .config import instrument_spec
from .crossasset import all_markets
from .engine import parse_time
from .fmt import MINUS
from .horizons import change_between, month_before, observed_day, reference_at, series
from .normalize_base import edition_config
from .provenance import data_class
from .technicals import MAX_GAP_DAYS

UNIT = "pb"
NOTE = ("Pentes et écarts calculés par le code sur des rendements datés du même jour ; descriptifs, "
        "ni prévision ni signal.")
# country: (instrument prefix, adjective of the label)
SOVEREIGNS = {"US": ("UST", "US"), "DE": ("Bund", "allemande"), "UK": ("Gilt", "britannique"),
              "JP": ("JGB", "japonaise")}
MATURITIES = ((2, 10), (10, 30), (2, 30))
SPREADS = (("UST-Bund 10Y", "US-DE", "Écart 10 ans US - Allemagne", "UST 10Y", "Bund 10Y"),
           ("Gilt-Bund 10Y", "UK-DE", "Écart 10 ans Royaume-Uni - Allemagne", "Gilt 10Y", "Bund 10Y"),
           ("UST-JGB 10Y", "US-JP", "Écart 10 ans US - Japon", "UST 10Y", "JGB 10Y"))
_YIELD = {"unit": "%", "change_unit": UNIT}
_WEAKEST = ("non vérifiée", "estimée", "agrégateur", "agence", "officielle")


class CurveChange(TypedDict):
    value: float | None
    unit: str
    reference_date: str | None
    reference_value: float | None      # the slope or spread at the reference date, in pb
    reason: str | None


class CurveRow(TypedDict):
    code: str
    label: str
    kind: str                          # slope or spread
    country: str
    minuend: str
    subtrahend: str
    value: float | None
    unit: str
    status: str                        # calculated or not_calculated
    reason: str | None
    date: str | None                   # common observation date
    dates: dict[str, str | None]
    changes: dict[str, CurveChange]    # 1d, 1w, 1m
    data_class: str | None             # weakest class of the two legs
    data_types: list[str]
    source_ids: list[str]
    notes: list[str]
    text: str


def _fr(day):
    return date.fromisoformat(day).strftime("%d/%m/%Y")


def _label(code, cfg):
    spec = instrument_spec(code, cfg)
    return spec["label"] if spec else code


def _day(item):
    valued = item is not None and item.get("value") is not None and item.get("asof")
    return observed_day(item["asof"]).isoformat() if valued else None


def _exact(high, low):
    """Exact difference of two yields, in percentage points."""
    return Decimal(str(high)) - Decimal(str(low))


# --- changes ------------------------------------------------------------------------

def _no_change(reason):
    return {"value": None, "unit": UNIT, "reference_date": None, "reference_value": None, "reason": reason}


def _common(items, day, rows_by_instrument):
    """[{date, close}] of the difference on the dates where the two legs have a row of their type before ``day``,
    and the last known date of each leg."""
    closes = []
    for item in items:
        rows = series(rows_by_instrument.get(item["instrument"]), item.get("data_type"), "%", before=day)
        closes.append({row["date"]: row["close"] for row in rows})
    days = sorted(set(closes[0]) & set(closes[1]))
    shared = [{"date": d, "close": _exact(closes[0][d], closes[1][d])} for d in days]
    return shared, [max(c, default=None) for c in closes]


def _change(current, reference):
    if reference is None:
        return _no_change("historique commun insuffisant")
    return {"value": change_between(reference["close"], current, _YIELD), "unit": UNIT,
            "reference_date": reference["date"], "reference_value": change_between(0, reference["close"], _YIELD),
            "reason": None}


def _day_change(current, shared, lasts, day):
    """Change since the previous observation, which must be the same day for the two legs."""
    if None in lasts:
        return _no_change("historique commun insuffisant")
    if lasts[0] != lasts[1]:
        return _no_change("observations précédentes de dates différentes (" + _fr(lasts[0]) + " et "
                          + _fr(lasts[1]) + ")")
    if (date.fromisoformat(day) - date.fromisoformat(lasts[0])).days > MAX_GAP_DAYS:
        return _no_change("historique commun trop ancien (" + _fr(lasts[0]) + ")")
    return _change(current, shared[-1])


def _changes(items, day, rows_by_instrument):
    current = _exact(items[0]["value"], items[1]["value"])
    shared, lasts = _common(items, day, rows_by_instrument)
    moment = date.fromisoformat(day)
    return {"1d": _day_change(current, shared, lasts, day),
            "1w": _change(current, reference_at(shared, moment - timedelta(days=7))),
            "1m": _change(current, reference_at(shared, month_before(moment)))}


# --- rows -----------------------------------------------------------------------------

def _absence(code, item, cfg):
    """« Gilt 10 ans non collecté », or the note of an instrument unavailable for another reason (stale)."""
    note = (item or {}).get("notes") or "non collecté"
    return _label(code, cfg) + (" non collecté" if note.startswith("non collecté") else " : " + note)


def _reason(codes, items, dates, cfg):
    """Why the row cannot be computed, or None."""
    absent = [_absence(code, item, cfg) for code, item in zip(codes, items) if dates[code] is None]
    if absent:
        return ", ".join(absent)
    if dates[codes[0]] != dates[codes[1]]:
        return "dates différentes (" + ", ".join(_label(c, cfg) + " : " + _fr(dates[c]) for c in codes) + ")"
    return None


def _notes(items, cfg):
    types = sorted({item.get("data_type") for item in items if item.get("data_type")})
    notes = ["types de données différents (" + ", ".join(types) + ")"] if len(types) > 1 else []
    return notes + ["valeur contredite : " + _label(item["instrument"], cfg) for item in items
                    if (item.get("verification") or {}).get("status") == "contradicted"]


def _weakest(items, sources):
    return min((data_class(item, sources) for item in items), key=_WEAKEST.index)


def curve_row(code, label, kind, country, minuend, subtrahend,
              markets_by_code, sources, rows_by_instrument, cfg) -> CurveRow:
    """One slope or spread: ``minuend`` minus ``subtrahend`` (instrument codes), from the snapshot markets."""
    codes = (minuend, subtrahend)
    items = [markets_by_code.get(c) for c in codes]
    dates = {c: _day(item) for c, item in zip(codes, items)}
    reason = _reason(codes, items, dates, cfg)
    row = {"code": code, "label": label, "kind": kind, "country": country, "minuend": minuend,
           "subtrahend": subtrahend, "value": None, "unit": UNIT, "status": "not_calculated", "reason": reason,
           "date": None, "dates": dates}
    if reason:
        return row | {"changes": {key: _no_change("valeur non calculée") for key in ("1d", "1w", "1m")},
                      "data_class": None, "data_types": [], "source_ids": [], "notes": [],
                      "text": "non calculé : " + reason}
    day = dates[minuend]
    return row | {"value": change_between(items[1]["value"], items[0]["value"], _YIELD), "status": "calculated",
                  "date": day, "changes": _changes(items, day, rows_by_instrument or {}),
                  "data_class": _weakest(items, sources),
                  "data_types": sorted({item["data_type"] for item in items}),
                  "source_ids": sorted({item["source_id"] for item in items}), "notes": _notes(items, cfg),
                  "text": "calculé : " + _label(minuend, cfg) + " " + MINUS + " " + _label(subtrahend, cfg)}


def slope_rows(markets_by_code, sources, rows_by_instrument, cfg) -> list[CurveRow]:
    """2s10s, 10s30s and 2s30s of each sovereign, in order. ``sources`` maps id to source."""
    cfg = edition_config(cfg)
    out = []
    for country, (prefix, adjective) in SOVEREIGNS.items():
        for short, long in MATURITIES:
            label = "Pente " + adjective + " " + str(short) + "-" + str(long) + " ans"
            out.append(curve_row("{} {}s{}s".format(country, short, long), label, "slope", country,
                                 "{} {}Y".format(prefix, long), "{} {}Y".format(prefix, short),
                                 markets_by_code, sources, rows_by_instrument, cfg))
    return out


def spread_rows(markets_by_code, sources, rows_by_instrument, cfg) -> list[CurveRow]:
    """10-year spreads between sovereigns, in order."""
    cfg = edition_config(cfg)
    return [curve_row(code, label, "spread", country, minuend, subtrahend, markets_by_code, sources,
                      rows_by_instrument, cfg) for code, country, label, minuend, subtrahend in SPREADS]


def curves_block(snapshot, rows_by_instrument, cfg):
    """Slopes and spreads of a snapshot: {"slopes", "spreads", "note"}. ``rows_by_instrument``: {code: rows of
    ``history.load``}. A leg observed after the cutoff raises ValueError."""
    cutoff = parse_time(snapshot["edition"]["asof"])
    markets = all_markets(snapshot)
    for code, item in markets.items():
        if item.get("value") is not None and item.get("asof") and parse_time(item["asof"]) > cutoff:
            raise ValueError("Courbes " + code + " : observation après l'heure d'arrêt")
    sources = {item["id"]: item for item in snapshot.get("sources") or []}
    return {"slopes": slope_rows(markets, sources, rows_by_instrument, cfg),
            "spreads": spread_rows(markets, sources, rows_by_instrument, cfg), "note": NOTE}
