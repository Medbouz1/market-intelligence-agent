"""Where the research may look: dated titles of the press, and the sites that stay closed. A title proves nothing.

The titles come from the bundle (press feeds, Yahoo) and from a search by name for each stock that moved. A run gathers
them once and keeps them: resumed after the answer of a session, it gives the same order. A model without browser adds
its own searches (``searched``, see ``agent``).
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta
from urllib.parse import urlsplit

from ..engine import parse_time
from .grounding import plain, squash

MAX_COMPANIES, PER_COMPANY, PER_PUBLISHER, MAX_GENERAL = 40, 3, 10, 60
HOURS, WEEKEND = 36, 48                                # age of a title at the cutoff; more on a Monday
MIN_TRIES = 3
_GENERIC = {"company", "corporation", "group", "holding", "holdings", "inc", "markets", "plc", "the"}
_REFUSED = ("blocked", "failed", "paywall", "summary_only")          # says something of the site, not of one page


def _companies(snapshot):
    """{name: ticker} of the stocks whose move wants a cause: the trading ideas, then the largest moves."""
    quant = snapshot.get("quant") or {}
    rows = [row for group in quant.get("movers") or [] for row in (group.get("up") or []) + (group.get("down") or [])]
    rows.sort(key=lambda row: -abs(row.get("change_1d") or 0))
    rows = [row for group in quant.get("ideas") or [] for row in group["new"]] + rows
    return dict(list({row["name"]: row["ticker"] for row in rows if row.get("name")}.items())[:MAX_COMPANIES])


def _named(row, name):
    """True when the title says the name of the company, without « Company », « Group »… and cut to two words."""
    words = [word for word in re.findall(r"\w+", plain(name)) if word not in _GENERIC][:2]
    return re.search(r"\b" + r"\W+".join(map(re.escape, words)) + r"\b", plain(row["title"])) is not None


def _lead(title, publisher, published_at, url, lang, company):
    return {"title": squash(title), "publisher": squash(publisher or ""), "published_at": published_at, "url": url, "lang": lang,
            "company": company}


def _usable(rows, oldest, asof):
    """Rows of one search that are dated within the window and lead to a page; a failed search is its exception."""
    return [row for row in (rows if isinstance(rows, list) else ()) if row["title"] and row["published_at"]
            and str(row["url"] or "").startswith("https://") and oldest <= row["published_at"] <= asof]


def _of_companies(snapshot, oldest, asof, search):
    wanted = _companies(snapshot) if search else {}
    found = search(list(wanted)) if wanted else {}
    for name, ticker in wanted.items():
        kept = [row for row in _usable(found.get(name), oldest, asof) if ticker in row["tickers"] or _named(row, name)]
        for row in sorted(kept, key=lambda row: (_named(row, name), row["published_at"]), reverse=True)[:PER_COMPANY]:
            yield _lead(row["title"], row["provider"], row["published_at"].isoformat(), row["url"], "en", name)


def _general(bundle, oldest, asof):
    rows = [item for item in (bundle or {}).get("headlines") or [] if item.get("kind") == "lead" and not item.get("after_cutoff")
            and oldest <= parse_time(item["published_at"]) <= asof]
    seen = Counter()
    for item in sorted(rows, key=lambda item: parse_time(item["published_at"]), reverse=True):
        seen[item["publisher"]] += 1
        if seen[item["publisher"]] <= PER_PUBLISHER:
            yield _lead(item["title"], item["publisher"], item["published_at"], item["url"], item.get("lang"), None)


def _numbered(leads, known=()):
    """The leads that say something new, numbered after the known ones: the same dispatch relayed elsewhere counts once."""
    out, seen = [], {mark for lead in known for mark in (lead["url"], plain(lead["title"]))}
    for lead in leads:
        marks = {lead["url"], plain(lead["title"])}
        if not marks & seen:
            seen |= marks
            out.append({"id": "L" + str(len(known) + len(out) + 1)} | lead)
    return out


def oldest_title(asof):
    return asof - timedelta(hours=HOURS + (0 if asof.weekday() else WEEKEND))


def searched(words, search, known, oldest, asof):
    """New leads of free searches, to add to the ``known`` ones."""
    found = search(words) if words else {}
    return _numbered((_lead(row["title"], row["provider"], row["published_at"].isoformat(), row["url"], "en", None)
                      for word in words for row in _usable(found.get(word), oldest, asof)), known)


def gather(snapshot, bundle, asof, search):
    """[{"id": "L1", "title", "publisher", "published_at", "url", "lang", "company"}]: the companies first, then the day.

    ``search``: {name: rows of ``YahooClient.search``, or the exception of that search} for a list of names, or None."""
    oldest = oldest_title(asof)
    return _numbered(list(_of_companies(snapshot, oldest, asof, search)) + list(_general(bundle, oldest, asof))[:MAX_GENERAL])


def closed_sites(log):
    """Sites of a page log that refused every page: set aside until their failures leave the log, never banned."""
    refused, opened = Counter(), set()
    for entry in log:
        host = (urlsplit(entry["url"]).hostname or "").removeprefix("www.")
        if entry["status"] in _REFUSED:
            refused[host] += 1
        elif entry["status"] == "ok":
            opened.add(host)
    return sorted(host for host, count in refused.items() if host and count >= MIN_TRIES and host not in opened)
