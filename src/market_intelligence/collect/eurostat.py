"""Eurostat: euro indicators (SDMX-CSV, one document per series), dated by the release calendar.

``vintage`` is the last update of the dataset, the only time the file gives. ``released_at`` is the last
calendar release of the indicator at or before that update, at 11:00 (Brussels), the first of the two
daily update times of the database: exact when the dataset was updated at that very time, else a convention.
"""
from __future__ import annotations

import csv
import re
from datetime import datetime, time
from zoneinfo import ZoneInfo

from . import ical
from .base import Parsed, Request, number_or_none
from .store import decode

VERSION = "1"
BRUSSELS = ZoneInfo("Europe/Brussels")
_RELEASE = time(11, 0)
_LINES = re.compile(r"[^\r\n]+")
_PERIODS = ((re.compile(r"(\d{4})-(\d{2})"), 12, "{:04d}-{:02d}"),
            (re.compile(r"(\d{4})-Q([1-4])"), 4, "{:04d}-Q{:d}"))
_COPIED = ("id", "indicator", "zone", "unit", "decimals", "importance")


def _series(settings):
    return [dict(entry, id=ident) for ident, entry in settings["series"].items()]


def requests(settings, asof):
    """The calendar first: without it no release can be dated."""
    data = [Request(settings["url"].format(key=s["key"], start=asof.year - 2), key=s["id"])
            for s in _series(settings)]
    return [Request(settings["calendar_url"], role="calendar")] + data


def period_before(period):
    """The month or the quarter before; None for another notation."""
    for pattern, last, form in _PERIODS:
        found = pattern.fullmatch(period)
        if found:
            year, rank = int(found.group(1)), int(found.group(2))
            return form.format(year, rank - 1) if rank > 1 else form.format(year - 1, last)
    return None


def _rows(text):
    """[(match of the line, {column: cell})] of the CSV."""
    lines = list(_LINES.finditer(text))
    names = next(csv.reader([lines[0].group(0)])) if lines else []
    if not {"LAST UPDATE", "TIME_PERIOD", "OBS_VALUE"} <= set(names):
        raise ValueError("fichier SDMX-CSV d'Eurostat inattendu")
    return [(line, dict(zip(names, next(csv.reader([line.group(0)]))))) for line in lines[1:]]


def _check_key(rows, key):
    """Every row is the configured series: same codes, in the order of the dataset (lower-case columns)."""
    codes = key.split("/")[1].split(".")
    for _, row in rows:
        cells = [cell for name, cell in row.items() if name.islower()]
        if cells != codes:
            raise ValueError("série inattendue : " + ".".join(cells))


def _released(titles, calendar, updated):
    """Last calendar release of the indicator at or before the last update of the dataset."""
    moments = [datetime.combine(day, _RELEASE, BRUSSELS) for title, day in calendar if title in titles]
    moments = [m for m in moments if m <= updated]
    if not moments:
        raise ValueError("date de publication introuvable dans le calendrier d'Eurostat")
    return max(moments)


def _statistic(text, rows, series, calendar):
    """The last value of the series, with the value of the period before when the line above gives it."""
    line, row = rows[-1]
    above = rows[-2] if len(rows) > 1 else None
    if above is not None and above[1]["TIME_PERIOD"] != period_before(row["TIME_PERIOD"]):
        above = None
    updated = datetime.strptime(row["LAST UPDATE"], "%d/%m/%y %H:%M:%S").replace(tzinfo=BRUSSELS)
    released = _released(series["releases"], calendar, updated)
    item = {key: series[key] for key in _COPIED}
    item.update(period=row["TIME_PERIOD"], actual=number_or_none(row["OBS_VALUE"]),
                previous=number_or_none(above[1]["OBS_VALUE"]) if above else None,
                released_at=released.isoformat(),
                released_precision="exact" if released == updated else "convention",
                vintage=updated.isoformat(), flag=row.get("OBS_FLAG") or None,
                extract=text[(above[0] if above else line).start():line.end()])
    return item, updated


def parse(body, settings, *, request, content_type="", headers=None, asof=None, state):
    text, parsed = decode(body, content_type), Parsed()
    if request.role == "calendar":
        state["calendar"] = [(title, when) for title, when, _ in ical.events(text)
                             if not isinstance(when, datetime)]
        return parsed
    if "calendar" not in state:
        raise ValueError("calendrier d'Eurostat indisponible : date de publication inconnue")
    series = next(s for s in _series(settings) if s["id"] == request.key)
    rows = [r for r in _rows(text) if number_or_none(r[1]["OBS_VALUE"]) is not None]
    if not rows:
        raise ValueError("aucune valeur dans la série " + series["id"])
    _check_key(rows, series["key"])
    parsed.add("statistics", *_statistic(text, rows, series, state["calendar"]))
    return parsed
