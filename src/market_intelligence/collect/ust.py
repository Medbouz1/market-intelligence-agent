"""U.S. Treasury: daily par yield curve, yearly XML file (Atom/OData).

Yields read on the official par curve, from quotations taken at or near 15:30 New York. The entry's
``updated`` time is its publication when it falls on the day of the curve or the next one; otherwise
the documented « usually available by 6:00 PM Eastern Time » is used, to the date.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .base import Parsed, Request, add_observation, history_start, number_or_none
from .store import decode

VERSION = "1"
NEW_YORK = ZoneInfo("America/New_York")
_QUOTED, _AVAILABLE = time(15, 30), time(18, 0)
_ENTRY = re.compile(r"<entry>.*?</entry>", re.DOTALL)
_DATE = re.compile(r"<d:NEW_DATE\b[^>]*>(\d{4}-\d{2}-\d{2})T[^<]*</d:NEW_DATE>")
_UPDATED = re.compile(r"<updated>([^<]+)</updated>")


def requests(settings, asof):
    """One file per calendar year of the wanted history, most recent first."""
    last = asof.astimezone(NEW_YORK).year
    first = history_start(settings, asof).year
    return [Request(settings["url"].format(year=year)) for year in range(last, first - 1, -1)]


def _published(entry, day):
    """(moment the curve was public, True when the source gives the time)."""
    found = _UPDATED.search(entry)
    if found:
        updated = datetime.fromisoformat(found.group(1).replace("Z", "+00:00"))
        if updated.utcoffset() is not None and day <= updated.astimezone(NEW_YORK).date() <= day + timedelta(days=1):
            return updated, True
    return datetime.combine(day, _AVAILABLE, NEW_YORK), False


def _field(name):
    return re.compile("<d:" + re.escape(name) + r"\b[^>]*>([^<]*)</d:" + re.escape(name) + ">")


def parse(body, settings, *, request=None, content_type="", headers=None, asof=None, state=None):
    text = decode(body, content_type)
    if "<feed" not in text[:500]:
        raise ValueError("flux XML du Trésor américain inattendu")
    fields = {instrument: _field(name) for instrument, name in settings["instruments"].items()}
    parsed = Parsed()
    for entry in _ENTRY.findall(text):
        found = _DATE.search(entry)
        if not found:
            raise ValueError("entrée du flux sans date (NEW_DATE)")
        day = date.fromisoformat(found.group(1))
        known_at, exact = _published(entry, day)
        for instrument, pattern in fields.items():
            value = pattern.search(entry, found.end())
            if value is None or number_or_none(value.group(1)) is None:
                continue
            add_observation(parsed, instrument, value.group(1), data_type="yield_curve",
                            observed=datetime.combine(day, _QUOTED, NEW_YORK), precision="convention",
                            known_at=known_at, exact=exact, extract=entry[found.start():value.end()])
    return parsed
