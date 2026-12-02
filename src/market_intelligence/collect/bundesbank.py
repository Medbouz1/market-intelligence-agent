"""Deutsche Bundesbank: daily yield of the current Federal security, by maturity (SDMX-ML, flow BBSSY).

One document per series. The yield of an individual bond (``bond_yield``), computed on the Bundesbank
reference prices, set around midday in Frankfurt: neither an estimated curve nor a market close.
``validFromDate`` dates the last update of the series, hence the publication of its last observation.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .base import Parsed, Request, add_observation, history_start, number_or_none
from .store import decode

VERSION = "1"
FRANKFURT = ZoneInfo("Europe/Berlin")
_MIDDAY, _END = time(12, 0), time(23, 59)
_SERIES = re.compile(r"<generic:Value id=\"BBK_ID\" value=\"([^\"]+)\"")
_UPDATED = re.compile(r"\bvalidFromDate=\"([^\"]+)\"")
_OBS = re.compile(r"<generic:ObsDimension value=\"(\d{4}-\d{2}-\d{2})\"\s*(?:/>|></generic:ObsDimension>)\s*"
                  r"<generic:ObsValue value=\"([^\"]*)\"\s*(?:/>|></generic:ObsValue>)")


def requests(settings, asof):
    start = history_start(settings, asof).isoformat()
    return [Request(settings["url"].format(series=series, start=start), key=instrument)
            for instrument, series in settings["instruments"].items()]


def _last_update(text):
    found = _UPDATED.search(text)
    try:
        moment = datetime.fromisoformat(found.group(1)) if found else None
    except ValueError:
        return None
    return moment if moment is not None and moment.utcoffset() is not None else None


def _published(day, last, updated):
    """(moment the yield was public, True when the source gives the time)."""
    if day == last and updated is not None and day <= updated.date() <= day + timedelta(days=4):
        return updated, True
    return datetime.combine(day, _END, FRANKFURT), False


def parse(body, settings, *, request, content_type="", headers=None, asof=None, state=None):
    text = decode(body, content_type)
    series = settings["instruments"][request.key].replace("/", ".")
    if _SERIES.findall(text) != [series]:
        raise ValueError("série inattendue (attendue : " + series + ")")
    rows = [m for m in _OBS.finditer(text) if number_or_none(m.group(2)) is not None]
    if not rows:
        raise ValueError("aucune observation dans la série " + series)
    last = max(date.fromisoformat(m.group(1)) for m in rows)
    updated, parsed = _last_update(text), Parsed()
    for row in rows:
        day = date.fromisoformat(row.group(1))
        known_at, exact = _published(day, last, updated)
        add_observation(parsed, request.key, row.group(2), data_type="bond_yield",
                        observed=datetime.combine(day, _MIDDAY, FRANKFURT), precision="convention",
                        known_at=known_at, exact=exact, extract=row.group(0))
    return parsed
