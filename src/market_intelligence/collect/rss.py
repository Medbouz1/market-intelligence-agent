"""Press feeds (RSS 2.0): titles, times and links, never their text. A title of the press is a lead, not a release."""
from __future__ import annotations

import re
from datetime import timedelta
from email.utils import parsedate_to_datetime

from .base import Parsed, Request
from .bundle import plain
from .store import decode

VERSION = "1"
_ITEM = re.compile(r"<item\b[^>]*>.*?</item>", re.DOTALL)


def _tag(item, name):
    found = re.search("<" + name + r"\b[^>]*>(.*?)</" + name + ">", item, re.DOTALL)
    return plain(found.group(1)) if found else ""


def _published(item):
    try:
        moment = parsedate_to_datetime(_tag(item, "pubDate"))
    except (ValueError, TypeError):
        return None
    return moment if moment.utcoffset() is not None else None


def requests(settings, asof):
    return [Request(settings["url"])]


def parse(body, settings, *, request=None, content_type="", headers=None, asof, state=None):
    text = decode(body, content_type)
    if "<rss" not in text[:500]:
        raise ValueError("flux RSS inattendu")
    parsed, oldest = Parsed(), asof - timedelta(days=settings["max_age_days"])
    for item in _ITEM.findall(text):
        title, link, published = _tag(item, "title"), _tag(item, "link"), _published(item)
        if not title or not link.startswith("https://") or published is None:
            parsed.notes.append("communiqué sans titre, lien HTTPS ou date : ignoré")
            continue
        if published >= oldest:
            parsed.add("headlines", {
                "title": title, "publisher": settings["publisher"], "published_at": published.isoformat(),
                "published_precision": "exact", "url": link, "lang": settings["lang"], "extract": item}
                | ({"kind": "lead"} if settings["kind"] == "press" else {}), published)
    return parsed
