"""Archived price series of a bundle (``series``): rows read from their documents, point in time.

The bundle says what a series is; its rows live in a document of the raw store: CSV with « ; » separators
and decimal points, comment lines starting with « # », then a header. ``ohlcv``: one line per session.
``panel``: one line per date, one column per ticker. A session counts only once it is closed: its date at
``close_time`` in ``tz`` (half days included: never earlier than the real close) must not come after ``until``.
A broken document raises ``ValueError`` (French message). No network, no pandas.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SEPARATOR = ";"
COMMENT = "#"
OHLCV_COLUMNS = ("date", "open", "high", "low", "close", "adj_close", "volume")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _where(entry):
    return "Série " + str(entry.get("ticker") or entry.get("name") or entry.get("instrument"))


# --- sessions ---------------------------------------------------------------------------

def _clock(entry):
    """(zone, closing time) of a series entry."""
    try:
        zone = ZoneInfo(entry["tz"])
    except (KeyError, TypeError, ValueError, OSError, ZoneInfoNotFoundError) as exc:
        raise ValueError(_where(entry) + " : fuseau horaire inconnu (" + str(entry.get("tz")) + ")") from exc
    try:
        return zone, time.fromisoformat(entry["close_time"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(_where(entry) + " : heure de clôture invalide (" + str(entry.get("close_time")) + ")") from exc


def closed_at(entry, day):
    """Aware time of the close of the session ``day`` (ISO date or date)."""
    zone, close = _clock(entry)
    return datetime.combine(date.fromisoformat(day) if isinstance(day, str) else day, close, zone)


def _last_day(entry, until):
    """Last session (ISO date) closed at ``until``, or None without a limit."""
    if until is None:
        return None
    if until.utcoffset() is None:
        raise ValueError(_where(entry) + " : heure d'arrêt sans fuseau horaire")
    zone, close = _clock(entry)
    day = until.astimezone(zone).date()
    if datetime.combine(day, close, zone) > until:
        day -= timedelta(days=1)
    return day.isoformat()


# --- documents --------------------------------------------------------------------------

def _table(entry, store, kind):
    """(columns, rows of cells) of the document of a series."""
    if entry.get("kind") != kind:
        raise ValueError(_where(entry) + " : nature « " + str(entry.get("kind")) + " », « " + kind + " » attendue")
    lines = [line for line in store.text(entry["document"]).splitlines() if line and not line.startswith(COMMENT)]
    if not lines:
        raise ValueError(_where(entry) + " : document vide")
    columns = lines[0].split(SEPARATOR)
    rows = [line.split(SEPARATOR) for line in lines[1:]]
    for cells in rows:
        if len(cells) != len(columns):
            raise ValueError(_where(entry) + " : " + str(len(cells)) + " champs pour " + str(len(columns))
                             + " colonnes (" + cells[0] + ")")
    return columns, rows


def _number(text, where):
    """Finite number of a cell, None when it is empty."""
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise ValueError(where + " : valeur illisible (" + text[:40] + ")")
    return value


def _check_dates(days, entry):
    for text in days:
        try:
            valid = _DAY.fullmatch(text) is not None and date.fromisoformat(text) is not None
        except ValueError:
            valid = False
        if not valid:
            raise ValueError(_where(entry) + " : date invalide (" + text[:40] + ")")
    if any(b <= a for a, b in zip(days, days[1:])):
        raise ValueError(_where(entry) + " : dates non croissantes")


def _known(rows, days, entry, until):
    """The rows of the sessions closed at ``until``."""
    last = _last_day(entry, until)
    return [row for row, day in zip(rows, days) if last is None or day <= last]


# --- loaders ----------------------------------------------------------------------------

def _session(cells, places, entry):
    where = _where(entry) + " " + cells[places["date"]]
    row = {"date": cells[places["date"]]}
    for key in OHLCV_COLUMNS[1:]:
        row[key] = _number(cells[places[key]], where) if key in places else None
    if row["close"] is None:
        raise ValueError(where + " : clôture absente")
    if row["volume"] is not None and row["volume"].is_integer():
        row["volume"] = int(row["volume"])
    return row


def load_ohlcv(entry, store, until=None):
    """Sessions of an ``ohlcv`` series closed at ``until``, ascending: dicts of ``OHLCV_COLUMNS``.

    ``date`` is an ISO date; ``adj_close`` (dividends reinvested, as computed by the source) and every other
    figure but ``close`` may be None.
    """
    columns, rows = _table(entry, store, "ohlcv")
    places = {name: n for n, name in enumerate(columns)}
    if "date" not in places or "close" not in places:
        raise ValueError(_where(entry) + " : colonne date ou close absente")
    days = [cells[places["date"]] for cells in rows]
    _check_dates(days, entry)
    return [_session(cells, places, entry) for cells in _known(rows, days, entry, until)]


def load_panel(entry, store, until=None):
    """{ticker: [(ISO date, value), ...]} of a ``panel`` series, sessions closed at ``until``, ascending."""
    columns, rows = _table(entry, store, "panel")
    tickers = columns[1:]
    if columns[0] != "date" or not tickers:
        raise ValueError(_where(entry) + " : colonne date puis un titre par colonne attendus")
    if len(set(tickers)) != len(tickers):
        raise ValueError(_where(entry) + " : titre en double")
    _check_dates([cells[0] for cells in rows], entry)
    out = {ticker: [] for ticker in tickers}
    for cells in _known(rows, [cells[0] for cells in rows], entry, until):
        for ticker, text in zip(tickers, cells[1:]):
            value = _number(text, _where(entry) + " " + ticker + " " + cells[0])
            if value is not None:
                out[ticker].append((cells[0], value))
    return out
