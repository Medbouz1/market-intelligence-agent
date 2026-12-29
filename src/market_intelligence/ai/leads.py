"""Where the research may look: dated titles of the press, and the sites that stay closed. A title proves nothing.

The titles come from the bundle (press feeds, Yahoo) and from a search by name for each stock that moved. A run gathers
them once and keeps them: resumed after the answer of a session, it gives the same order. A model without browser adds
its own searches (``searched``, see ``agent``). A study looks for one company over a quarter (``of_company``).
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta
from urllib.parse import urlsplit

from ..engine import parse_time
from ..yahoo.client import ENGLISH
from .grounding import plain, squash

MAX_COMPANIES, PER_COMPANY, PER_PUBLISHER, MAX_GENERAL = 40, 3, 10, 60
HOURS, WEEKEND = 36, 48                                # age of a title at the cutoff; more on a Monday
MIN_TRIES = 3
QUARTER, PER_SEARCH = timedelta(days=100), 12          # a study: age of a title, titles kept per search
TOPICS = ("earnings", "results", "CEO")                # the words that follow a name in a title
# Edition of Yahoo for the exchange of a ticker (« AIR.PA »), beside the English one: its press follows the company closely.
EDITIONS, OTHER_EDITION = {"PA": "fr-FR", "BR": "fr-FR", "DE": "de-DE", "MI": "it-IT", "MC": "es-ES"}, "en-GB"
_GENERIC = {"company", "corporation", "group", "holding", "holdings", "inc", "markets", "plc", "the"}
_LEGAL = {"a", "ab", "ag", "asa", "co", "corp", "e", "incorporated", "limited", "ltd", "n", "nv", "p", "s", "sa", "se", "spa", "v"}
_LINKS = {"and", "de", "of"}
_REFUSED = ("blocked", "failed", "paywall", "summary_only")          # says something of the site, not of one page


def _companies(snapshot):
    """{name: ticker} of the stocks whose move wants a cause: the trading ideas, then the largest moves."""
    quant = snapshot.get("quant") or {}
    rows = [row for group in quant.get("movers") or [] for row in (group.get("up") or []) + (group.get("down") or [])]
    rows.sort(key=lambda row: -abs(row.get("change_1d") or 0))
    rows = [row for group in quant.get("ideas") or [] for row in group["new"]] + rows
    return dict(list({row["name"]: row["ticker"] for row in rows if row.get("name")}.items())[:MAX_COMPANIES])


def short_name(name):
    """The name as a title writes it: two words, without « Company », « Group »… nor the legal form at the end."""
    words = [word for word in re.finditer(r"\w+", name) if plain(word[0]) not in _GENERIC]
    while len(words) > 1 and plain(words[-1][0]) in _LEGAL:
        words.pop()
    words = [word for word in words if plain(word[0]) not in _LINKS][:2]
    return name[words[0].start():words[-1].end()] if words else name


def _named(row, name):
    """True when the title says the name of the company."""
    words = re.findall(r"\w+", plain(short_name(name)))
    return re.search(r"\b" + r"\W+".join(map(re.escape, words)) + r"\b", plain(row["title"])) is not None


def _lead(title, publisher, published_at, url, lang, company):
    return {"title": squash(title), "publisher": squash(publisher or ""), "published_at": published_at, "url": url, "lang": lang,
            "company": company}


def _usable(rows, oldest, asof):
    """Rows of one search that are dated within the window and lead to a page; a failed search is its exception."""
    return [row for row in (rows if isinstance(rows, list) else ()) if row["title"] and row["published_at"]
            and str(row["url"] or "").startswith("https://") and oldest <= row["published_at"] <= asof]


def _about(words, search, oldest, asof, limit):
    """Leads about companies, for {words to search: (name, ticker)}: ``limit`` titles per search.

    A company listed in Europe is also searched, by its short name, in the edition of its exchange. The titles that say the
    name come before those that only carry the ticker."""
    if not words or search is None:
        return
    queries = [(ENGLISH, word, *company) for word, company in words.items()]
    queries += [(EDITIONS.get(ticker.rpartition(".")[2], OTHER_EDITION), short_name(name), name, ticker)
                for name, ticker in dict.fromkeys(words.values()) if "." in ticker]
    found = {lang: search([query[1] for query in queries if query[0] == lang], lang) for lang in dict.fromkeys(q[0] for q in queries)}
    for lang, query, name, ticker in queries:
        kept = [row for row in _usable(found[lang].get(query), oldest, asof) if ticker in row["tickers"] or _named(row, name)]
        for row in sorted(kept, key=lambda row: (_named(row, name), row["published_at"]), reverse=True)[:limit]:
            yield _lead(row["title"], row["provider"], row["published_at"].isoformat(), row["url"], lang[:2], name)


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
    oldest, moved = oldest_title(asof), {name: (name, ticker) for name, ticker in _companies(snapshot).items()}
    return _numbered(list(_about(moved, search, oldest, asof, PER_COMPANY)) + list(_general(bundle, oldest, asof))[:MAX_GENERAL])


def of_company(name, ticker, asof, search):
    """Leads of a study: the titles of a quarter by the name alone, then with the words of its results."""
    short = short_name(name)
    words = [name] + [stem + " " + topic for stem in dict.fromkeys((short, short.split()[0])) for topic in TOPICS]
    return _numbered(_about(dict.fromkeys(words, (name, ticker)), search, asof - QUARTER, asof, PER_SEARCH))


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
