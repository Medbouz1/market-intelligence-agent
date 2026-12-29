"""Pages of the press opened by the code, for a model that cannot browse and for ``market_intelligence.read``.

robots.txt is obeyed (unreadable, the site stays closed), an article that declares itself paid is left closed, no account,
no bypass. A page changed after the cutoff proves nothing about the hour of the edition: it is set aside.
"""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from urllib.parse import unquote, urljoin, urlsplit

from ..collect.fetch import FetchError, fetch
from ..engine import parse_time
from ..normalize_base import safe_text
from .documents import plain_text

WORKERS = 6
PAUSES = (2, 6)                         # seconds before robots.txt is asked again when the server fails
MIN_TEXT = 400                          # characters: below, only a teaser was served
# What a publisher declares of a paid article: in its structured data, or in one tag.
_PAID = re.compile(r'''"isAccessibleForFree"\s*:\s*"?(?:https?://schema\.org/)?false|'''
                   r'''<\w+\b(?=[^>]*(?:isAccessibleForFree|article:content_tier))[^>]*\bcontent\s*=\s*["']?(?:false|locked)\b''', re.I)
_CHANGED = re.compile(r'"dateModified"\s*:\s*"([^"]+)"')


@dataclass(frozen=True)
class Page:
    """What came of an address: ``status`` and ``note`` go to the page log, ``text`` is empty unless « ok »."""
    status: str
    at: datetime
    note: str = ""
    text: str = ""
    body: bytes = b""
    content_type: str = ""


def hosts_of(url):
    """The host of an address, with and without « www. »."""
    host = (urlsplit(url).hostname or "").lower()
    return {host, host[4:] if host.startswith("www.") else "www." + host}


def _for_every_robot(text):
    """[(allowed, path)] that a robots.txt gives to every robot (RFC 9309): its « * » groups add up, a blank line means nothing.

    The parser of the standard library ends a group at a blank line, and follows the first rule instead of the longest."""
    found, agents, naming = [], [], False
    for line in text.splitlines():
        key, _, value = (part.strip() for part in line.partition("#")[0].partition(":"))
        if key.lower() == "user-agent":
            agents, naming = [*agents, value] if naming else [value], True
        elif key.lower() in ("allow", "disallow"):
            naming = False
            if "*" in agents and value:
                found.append((key.lower() == "allow", unquote(value)))
    return found


def rules(url, get):
    """Rules of the site of ``url`` for robots; without a robots.txt, everything is open. ``FetchError`` when it cannot be read."""
    text = ""
    for pause in (*PAUSES, None):
        try:
            text = get(urljoin(url, "/robots.txt"), allowed_hosts=hosts_of(url)).body.decode("utf-8-sig", "replace")
        except FetchError as exc:
            if exc.status != "not_found" and exc.http_status != 200:          # 200: an empty file
                if pause is not None and (exc.http_status or 0) >= 500:
                    time.sleep(pause)
                    continue
                raise FetchError("robots.txt illisible (" + str(exc) + ")", "blocked") from exc
        break
    return _for_every_robot(text)


def _covers(rule, path):
    """A rule covers the paths that start with it; its « * » is any text, its final « $ » the end."""
    pattern = re.sub(r"[\[?]", r"[\g<0>]", rule)
    return fnmatchcase(path, pattern[:-1] if rule.endswith("$") else pattern + "*")


def allowed(url, site):
    """``FetchError`` when the rules of the site close the address to robots: the longest one that covers it decides."""
    parts = urlsplit(url)
    path = unquote((parts.path or "/") + ("?" + parts.query if parts.query else ""))
    if not max(((len(rule), free) for free, rule in site if _covers(rule, path)), default=(0, True))[1]:
        raise FetchError("robots.txt ferme cette page aux robots", "blocked")


def decoded(response):
    """Text of a response; ``FetchError`` for a binary document, a paid article, or tags that never close (hours of reading)."""
    kind = response.content_type.split(";")[0].strip().lower()
    if not (kind.startswith("text/") or "xml" in kind or "json" in kind or not kind):
        raise FetchError("document non textuel : il n'est pas lisible ici")
    charset = response.content_type.partition("charset=")[2].split(";")[0].strip().strip('"') or "utf-8"
    try:
        text = response.body.decode(charset, errors="replace")
    except (LookupError, UnicodeError):                # a charset Python does not know
        text = response.body.decode("utf-8", errors="replace")
    if text.count("<") > text.count(">") + 1000:
        raise FetchError("page illisible")
    if _PAID.search(text):
        raise FetchError("article payant", "paywall")
    return text


def article_text(html):
    """Plain text of the longest <article>, else of <main>, else of the whole page."""
    for tag in ("article", "main"):
        blocks = re.findall("<" + tag + r"\b.*?</" + tag + ">", html, re.S | re.I)
        text = max(map(plain_text, blocks), key=len, default="")
        if len(text) >= MIN_TEXT:
            return text
    return plain_text(html)


def _changed_after(html, cutoff):
    found = _CHANGED.search(html)
    try:
        return found is not None and parse_time(found[1]) > cutoff
    except ValueError:
        return False


def _open(url, site, cutoff, get):
    allowed(url, site)
    response = get(url, allowed_hosts=hosts_of(url))
    html = decoded(response)
    if _changed_after(html, cutoff):
        raise FetchError("page modifiée après l'arrêt des données", "stale")
    text = article_text(html)
    if len(text) < MIN_TEXT:
        raise FetchError("texte absent ou trop court", "summary_only")
    return Page("ok", response.retrieved_at, "", text, response.body, response.content_type)


def _visit(urls, cutoff, get):
    """Pages of one site, one after the other: never two requests at once to the same site."""
    out, site = {}, None
    for url in urls:
        try:
            site = site or rules(url, get)
            out[url] = _open(url, site, cutoff, get)
        except FetchError as exc:
            out[url] = Page(exc.status, datetime.now(timezone.utc), safe_text(str(exc)))
            if site is None:                           # robots.txt itself: the answer holds for every page of the site
                return dict.fromkeys(urls, out[url])
    return out


def open_pages(urls, cutoff, get=fetch):
    """{address: ``Page``}, several sites at a time."""
    sites = {}
    for url in dict.fromkeys(urls):
        sites.setdefault(urlsplit(url).hostname, []).append(url)
    with ThreadPoolExecutor(WORKERS) as pool:
        return {url: page for group in pool.map(lambda group: _visit(group, cutoff, get), sites.values())
                for url, page in group.items()}
