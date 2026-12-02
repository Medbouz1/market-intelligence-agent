"""What every collector shares: requests, parsed items and the moment each item became public.

A collector module has ``VERSION``, ``requests(settings, asof)`` and a pure
``parse(body, settings, *, request, content_type, headers, asof, state)``: no I/O, ``ValueError``
(French) when the document is not the expected one. ``state`` is shared by the documents of one run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from ..fmt import PARIS

MISSING = ("", ".", "-", ":")


@dataclass(frozen=True)
class Request:
    """One document to fetch; ``key`` names what it holds (instrument, series), ``role`` its use."""
    url: str
    key: str | None = None
    role: str = "data"


@dataclass(frozen=True)
class Item:
    """A parsed item and ``known_at``, the moment it was public (None for a calendar entry)."""
    kind: str
    data: dict
    known_at: datetime | None = None


@dataclass
class Parsed:
    items: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def add(self, kind, data, known_at=None):
        self.items.append(Item(kind, data, known_at))


def universe(cfg):
    """The configuration with the 0.4 instruments (``[instruments.extended_v4]``) in the extended universe.

    The configuration given is not modified; a key of ``[instruments.extended]`` wins.
    """
    instruments = cfg.get("instruments", {})
    extended = dict(instruments.get("extended", {}))
    for code, spec in instruments.get("extended_v4", {}).items():
        extended[code] = {**spec, **extended.get(code, {})}
    return {**cfg, "instruments": {**instruments, "extended": extended}}


def history_start(settings, asof):
    """First day wanted from a document that offers history."""
    return (asof - timedelta(days=settings["history_days"])).date()


def next_business_day(day):
    """The next weekday (public holidays are not known)."""
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def last_modified(headers):
    """Time of the Last-Modified header (aware), or None."""
    try:
        moment = parsedate_to_datetime((headers or {}).get("last-modified") or "")
    except (TypeError, ValueError):
        return None
    return moment if moment.utcoffset() is not None else None


def publication(known_at, exact):
    """``published_at`` fields: the time when the source gives it, else the Paris day."""
    if exact:
        return {"published_at": known_at.isoformat(), "published_precision": "exact"}
    return {"published_at": known_at.astimezone(PARIS).date().isoformat(), "published_precision": "date"}


def add_observation(parsed, instrument, figure, *, data_type, observed, precision, known_at, extract, exact=False):
    """Add one market observation; ``figure`` is the number as the document writes it."""
    parsed.add("observations", {
        "instrument": instrument, "value": float(figure), "data_type": data_type, "contract": None,
        "observed_at": observed.isoformat(), "asof_precision": precision, **publication(known_at, exact),
        "vintage": known_at.astimezone(timezone.utc).date().isoformat(), "extract": extract}, known_at)


def number_or_none(text):
    """Float of a figure, None for an empty cell or a missing-value mark."""
    text = text.strip()
    if text in MISSING:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError("valeur illisible : " + text[:40]) from exc
