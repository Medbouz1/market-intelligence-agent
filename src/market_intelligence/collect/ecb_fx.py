"""ECB: euro foreign exchange reference rates (XML, last 90 days).

Daily concertation around 14:10 (Frankfurt), published around 16:00: conventions of the ECB page.
A reference rate of the day before, never a spot at 8:00.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from .base import Parsed, Request, add_observation, number_or_none
from .store import decode

VERSION = "1"
FRANKFURT = ZoneInfo("Europe/Berlin")
_CONCERTATION, _PUBLISHED = time(14, 10), time(16, 0)
_DAY = re.compile(r"<Cube\s+time=[\"'](\d{4}-\d{2}-\d{2})[\"']\s*>(.*?)</Cube>", re.DOTALL)
_RATE = re.compile(r"<Cube\s+currency=[\"']([A-Z]{3})[\"']\s+rate=[\"']([\d.]+)[\"']\s*/>")


def requests(settings, asof):
    return [Request(settings["url"])]


def parse(body, settings, *, request=None, content_type="", headers=None, asof=None, state=None):
    text = decode(body, content_type)
    if "European Central Bank" not in text[:2000]:
        raise ValueError("fichier des taux de référence de la BCE inattendu")
    parsed = Parsed()
    wanted = {currency: instrument for instrument, currency in settings["instruments"].items()}
    for block in _DAY.finditer(text):
        day = date.fromisoformat(block.group(1))
        for rate in _RATE.finditer(text, block.start(2), block.end(2)):
            if rate.group(1) not in wanted or number_or_none(rate.group(2)) is None:
                continue
            add_observation(parsed, wanted[rate.group(1)], rate.group(2), data_type="reference_rate",
                            observed=datetime.combine(day, _CONCERTATION, FRANKFURT), precision="convention",
                            known_at=datetime.combine(day, _PUBLISHED, FRANKFURT),
                            extract=text[block.start():rate.end()])
    if not parsed.items:
        raise ValueError("aucun taux de référence lu")
    return parsed
