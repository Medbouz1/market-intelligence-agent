"""Company results to come, passed through from the calendar of the bundle: nothing is computed, nothing is added.

An entry is a result when it says so (``kind`` « earnings ») or names a ticker; ``bundle["earnings"]`` is read in
the same way. Kept from the day of the edition over ``[quant.earnings] days_ahead`` days, the largest companies
first when there are more than ``max_items``, shown by day. An earnings estimate is an expectation, not a fact.
"""
from __future__ import annotations

from datetime import date, timedelta

from ..engine import parse_time
from ..normalize_base import ISO_DAY, is_finite, is_text, item_late
from .inputs import Missing

_TIMINGS = {"BMO": "avant ouverture", "AMC": "après clôture", "TNS": None}


def _first(entry, *keys):
    return next((entry[key] for key in keys if entry.get(key) not in (None, "")), None)


def _day(entry):
    """Date of a result: the date, else the local day of the announced time; None when unreadable."""
    value = _first(entry, "date", "start")
    try:
        if isinstance(value, str) and ISO_DAY.fullmatch(value):
            return date.fromisoformat(value)
        return parse_time(value).date()
    except ValueError:
        return None


def _timing(entry):
    text = _first(entry, "timing")
    return _TIMINGS.get(text, text) if is_text(text) else None


def _number(value):
    return value if is_finite(value) else None


def _is_result(entry):
    return entry.get("kind") == "earnings" or is_text(_first(entry, "ticker", "symbol"))


def _row(inputs, entry, day):
    return {"ticker": _first(entry, "ticker", "symbol"), "name": _first(entry, "name", "company"),
            "date": day.isoformat(), "timing": _timing(entry), "eps_estimate": _number(_first(entry, "eps_estimate")),
            "marketcap_usd": _number(_first(entry, "marketcap_usd", "marketcap")),
            "source_ids": [inputs.cite(entry)], "note": None}


def _wanted(inputs, conf):
    """[(entry, day)] of the results of the window, one per company and day."""
    entries = (inputs.bundle.get("calendar") or []) + (inputs.bundle.get("earnings") or [])
    last, seen, out = inputs.day + timedelta(days=conf["days_ahead"]), set(), []
    for entry in entries:
        if not isinstance(entry, dict) or not _is_result(entry) or item_late(entry, inputs.cutoff):
            continue
        day, ticker = _day(entry), _first(entry, "ticker", "symbol")
        if day is None or not inputs.day <= day <= last or not is_text(ticker) or (ticker, day) in seen:
            continue
        seen.add((ticker, day))
        out.append((entry, day))
    return out


def earnings(inputs):
    """(rows, note): results to come, by day then by size; ``Missing`` without any."""
    conf, rows, refused = inputs.settings["earnings"], [], 0
    for entry, day in _wanted(inputs, conf):
        try:
            rows.append(_row(inputs, entry, day))
        except Missing:
            refused += 1
    if not rows:
        raise Missing("aucune publication de résultats dans l'agenda de la collecte")
    rows.sort(key=lambda row: (-(row["marketcap_usd"] or 0), row["ticker"]))
    kept, rest = rows[:conf["max_items"]], len(rows) - conf["max_items"]
    kept.sort(key=lambda row: (row["date"], -(row["marketcap_usd"] or 0), row["ticker"]))
    others = " autres sociétés" if rest > 1 else " autre société"
    notes = [str(rest) + others + " de moindre taille"] if rest > 0 else []
    notes += [str(refused) + " entrée(s) sans document utilisable"] if refused else []
    return kept, " ; ".join(notes) or None
