"""Official release calendars (iCalendar): dates, and times only when the file gives them."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..fmt import PARIS
from .base import Parsed, Request
from .bundle import plain
from .store import decode

VERSION = "1"
_EVENT = re.compile(r"BEGIN:VEVENT\r?\n.*?END:VEVENT", re.DOTALL)
_LINE = r"^{name}(;[^:\r\n]*)?:([^\r\n]*(?:\r?\n[ \t][^\r\n]*)*)"
_START = re.compile(_LINE.format(name="DTSTART"), re.MULTILINE)
_SUMMARY = re.compile(_LINE.format(name="SUMMARY"), re.MULTILINE)
_TZID = re.compile(r";TZID=\"?([^;\":]+)")


def _when(found):
    """A date (all-day event) or an aware datetime; None when the time has no known zone."""
    params, value = found.group(1) or "", found.group(2).strip()
    if "T" not in value:
        return datetime.strptime(value, "%Y%m%d").date()
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    zone = _TZID.search(params)
    if zone is None:
        return None
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo(zone.group(1)))
    except (ZoneInfoNotFoundError, ValueError):
        return None


def events(text):
    """(title, date or aware datetime, extract) of every readable event."""
    if "BEGIN:VCALENDAR" not in text[:200]:
        raise ValueError("calendrier iCalendar inattendu")
    out = []
    for block in _EVENT.findall(text):
        start, summary = _START.search(block), _SUMMARY.search(block)
        when = _when(start) if start else None
        if when is None or summary is None or not plain(summary.group(2)):
            continue
        extract = block[min(start.start(), summary.start()):max(start.end(), summary.end())]
        out.append((plain(summary.group(2)), when, extract))
    return out


def importance(title, settings):
    """Level of the first configured pattern found in the title."""
    for pattern, level in settings["importance"]:
        if re.search(pattern, title, re.IGNORECASE):
            return level
    return settings["default_importance"]


def requests(settings, asof):
    return [Request(settings["url"])]


def parse(body, settings, *, request=None, content_type="", headers=None, asof, state=None):
    first = asof.astimezone(PARIS).date()
    last, parsed = first + timedelta(days=settings["days_ahead"]), Parsed()
    for title, when, extract in events(decode(body, content_type)):
        timed = isinstance(when, datetime)
        day = when.astimezone(PARIS).date() if timed else when
        if not first <= day <= last:
            continue
        moment = {"start": when.isoformat()} if timed else {"date": when.isoformat()}
        parsed.add("calendar", {
            "title": title, "publisher": settings["publisher"], **moment, "time_verified": timed,
            "zone": settings["zone"], "importance": importance(title, settings),
            "url": settings["page"], "lang": settings["lang"], "extract": extract})
    return parsed
