"""Sanity guards on what Yahoo returns: identity, prices, dates, magnitudes. Pure functions, French notes.

A wrong identity (name, currency, time zone) or an impossible level rejects the ticker. A session without
price is dropped and named. Anything that is only surprising is kept and flagged, never corrected.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .documents import archived, french_day
from .sessions import business_age

_SHOWN = 5                                  # dates named in a note
_RANGE_TOLERANCE = 0.0005
CROSS_TOLERANCE_PCT = 1.5                   # two measures of one move agree within it (points), or a quarter of it


@dataclass(frozen=True)
class Identity:
    """What a ticker must be."""
    name: str                               # regular expression, found in the short or in the long name
    currency: str
    timezone: str


def _listed(days):
    """The first dates of a list, and how many more."""
    text = ", ".join(days[:_SHOWN])
    return text + " et " + str(len(days) - _SHOWN) + " autre(s)" if len(days) > _SHOWN else text


# --- identity ---------------------------------------------------------------------------

def identity_issue(quote, expected):
    """Why the ticker is not the expected instrument, or None."""
    names = [name for name in (quote.short_name, quote.long_name) if name]
    if not any(re.search(expected.name, name, re.IGNORECASE) for name in names):
        return "nom inattendu (" + (" / ".join(dict.fromkeys(names)) or "absent") + ") : symbole réattribué ?"
    if quote.currency not in (None, expected.currency):
        return "devise inattendue (" + str(quote.currency) + ", " + expected.currency + " attendu)"
    if quote.timezone != expected.timezone:
        return "fuseau horaire inattendu (" + str(quote.timezone) + ", " + expected.timezone + " attendu)"
    return None


# --- rows -------------------------------------------------------------------------------

def _positive(value):
    """The price as archived, None when it is absent, nil or negative."""
    return archived(value) if value is not None and value > 0 else None


def _row(bar):
    volume = int(bar.volume) if bar.volume is not None and bar.volume >= 0 else None
    return {"date": bar.start.date().isoformat(), "open": _positive(bar.open), "high": _positive(bar.high),
            "low": _positive(bar.low), "close": _positive(bar.close), "adj_close": _positive(bar.adj_close),
            "volume": volume}


def _drop_repeated_volume(rows, notes):
    """Yahoo copies the volume of the day before into the last session of a future until it knows it."""
    if len(rows) > 1 and rows[-1]["volume"] and rows[-1]["volume"] == rows[-2]["volume"]:
        rows[-1]["volume"] = None
        notes.append(rows[-1]["date"] + " : volume identique à celui de la veille, écarté")


def clean(bars):
    """(daily rows, ascending, one per date, with the archived figures; French notes)."""
    empty, double, by_day = [], [], {}
    for bar in bars:
        row = _row(bar)
        if row["close"] is None:
            empty.append(row["date"])
            continue
        if row["date"] in by_day:
            double.append(row["date"])
        by_day[row["date"]] = row
    notes = []
    if empty:
        notes.append(str(len(empty)) + " séance(s) sans prix écartée(s) : " + _listed(empty))
    if double:
        notes.append("date(s) en double, dernière ligne gardée : " + _listed(double))
    rows = [by_day[day] for day in sorted(by_day)]
    _drop_repeated_volume(rows, notes)
    return rows, notes


# --- magnitudes -------------------------------------------------------------------------

def level_issue(value, limits):
    """Why a level cannot be in the expected unit, or None."""
    if limits is None or limits[0] <= value <= limits[1]:
        return None
    return ("niveau hors de l'intervalle plausible (" + "{:g}".format(value) + ", attendu de " + "{:g}".format(limits[0])
            + " à " + "{:g}".format(limits[1]) + ") : unité ou titre différent ?")


def change_pct(before, after):
    return (after / before - 1) * 100


def large_moves(rows, limit):
    """[(date, % change)] of the daily moves beyond ``limit`` %."""
    moves = [(b["date"], change_pct(a["close"], b["close"])) for a, b in zip(rows, rows[1:])]
    return [(day, round(move, 2)) for day, move in moves if abs(move) > limit]


def outside_range(rows):
    """Dates whose close is outside the low and the high of the day."""
    return [r["date"] for r in rows if r["high"] is not None and r["low"] is not None
            and not r["low"] * (1 - _RANGE_TOLERANCE) <= r["close"] <= r["high"] * (1 + _RANGE_TOLERANCE)]


def _move_of(rows, day):
    for before, row in zip(rows or [], (rows or [])[1:]):
        if row["date"] == day:
            return change_pct(before["close"], row["close"])
    return None


def cross_note(rows, second, ticker):
    """How the last move of a series compares with the same day of a second one."""
    day, own = rows[-1]["date"], change_pct(rows[-2]["close"], rows[-1]["close"])
    other = _move_of(second, day)
    if other is None:
        return "recoupement impossible avec " + ticker
    agrees = abs(own - other) <= max(CROSS_TOLERANCE_PCT, abs(own) / 4)
    return "recoupement " + ticker + " " + "{:+.2f}".format(other).replace(".", ",") + " % : " + (
        "concordant" if agrees else "discordant")


# --- dates ------------------------------------------------------------------------------

def stale_note(rows, today, limit):
    """Why the last session is too old, or None."""
    if business_age(rows[-1]["date"], today) <= limit:
        return None
    return ("dernière séance le " + french_day(rows[-1]["date"]) + ", plus de " + str(limit)
            + " jours ouvrés avant l'édition")


def missing_sessions(own, reference):
    """Dates of the reference exchange absent from a series that had started."""
    known = set(own)
    return [day for day in reference if own and day > own[0] and day not in known]
