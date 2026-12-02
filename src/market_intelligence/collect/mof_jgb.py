"""Japan Ministry of Finance: JGB yields on a constant maturity basis (CSV, current month and history).

Curve formed on the JSDA reference prices of 15:00 Tokyo; published the next business day at 9:30 Tokyo: the
next weekday, or the next date of the files when it is later (Japanese holidays). The last row of the current
month is dated by the Last-Modified time of the file.
"""
from __future__ import annotations

import csv
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .base import Parsed, Request, add_observation, history_start, last_modified, next_business_day, number_or_none
from .store import decode

VERSION = "1"
TOKYO = ZoneInfo("Asia/Tokyo")
_PRICES, _PUBLISHED = time(15, 0), time(9, 30)
_ROW = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2}),[^\r\n]*", re.MULTILINE)


def requests(settings, asof):
    """The current month first, then the history of the previous months."""
    return [Request(settings["url"], role="current"), Request(settings["history_url"], role="history")]


def _columns(text, wanted):
    """{instrument: column index} from the « Date,1Y,2Y,… » header."""
    for line in text.splitlines()[:5]:
        cells = [c.strip() for c in line.split(",")]
        if cells[0] == "Date":
            missing = [c for c in wanted.values() if c not in cells]
            if missing:
                raise ValueError("colonnes absentes : " + ", ".join(missing))
            return {instrument: cells.index(name) for instrument, name in wanted.items()}
    raise ValueError("en-tête du fichier des taux JGB introuvable")


def _published(day, last, modified, following):
    """(moment the yields were public, True when the file gives the time); ``following``: next date of the files."""
    if day == last and modified is not None and day < modified.astimezone(TOKYO).date() <= day + timedelta(days=7):
        return modified, True
    return datetime.combine(max(next_business_day(day), following), _PUBLISHED, TOKYO), False


def parse(body, settings, *, request=None, content_type="", headers=None, asof, state=None):
    text = decode(body, content_type)
    columns, parsed = _columns(text, settings["instruments"]), Parsed()
    rows = [(date(*(int(part) for part in row.groups())), row.group(0)) for row in _ROW.finditer(text)]
    oldest, last = history_start(settings, asof), max((day for day, _ in rows), default=None)
    modified = last_modified(headers) if request is not None and request.role == "current" else None
    state = {} if state is None else state
    days = state["days"] = sorted({day for day, _ in rows} | set(state.get("days", ())))
    following = dict(zip(days, days[1:]))
    for day, line in rows:
        if day < oldest:
            continue
        cells = next(csv.reader([line]))
        known_at, exact = _published(day, last, modified, following.get(day, day))
        for instrument, index in columns.items():
            if index >= len(cells) or number_or_none(cells[index]) is None:
                continue
            add_observation(parsed, instrument, cells[index], data_type="yield_curve",
                            observed=datetime.combine(day, _PRICES, TOKYO), precision="convention",
                            known_at=known_at, exact=exact, extract=line)
    return parsed
