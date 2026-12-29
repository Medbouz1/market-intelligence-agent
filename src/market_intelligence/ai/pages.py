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
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from ..collect.fetch import USER_AGENT, FetchError, fetch
from ..engine import parse_time
from .documents import plain_text

WORKERS = 6
PAUSES = (2, 6)                         # seconds before robots.txt is asked again when the server fails
MIN_TEXT = 400                          # characters: below, only a teaser was served
_PAID = re.compile(r'"isAccessibleForFree"\s*:\s*"?false', re.I)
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


def rules(url, get):
    """robots.txt of the site of ``url``; without one, everything is open. ``FetchError`` when it cannot be read.

    shortcut: the parser of the standard library ignores the « * » inside a path, to revisit if a site relies on them."""
    out, lines = RobotFileParser(), []
    for pause in (*PAUSES, None):
        try:
            lines = get(urljoin(url, "/robots.txt"), allowed_hosts=hosts_of(url)).body.decode("utf-8", "replace").splitlines()
        except FetchError as exc:
            if exc.status != "not_found" and exc.http_status != 200:          # 200: an empty file
                if pause is not None and (exc.http_status or 0) >= 500:
                    time.sleep(pause)
                    continue
                raise FetchError("robots.txt illisible (" + str(exc) + ")", "blocked") from exc
        break
    out.parse(lines)
    return out


def allowed(url, site):
    """``FetchError`` when the rules of the site close the address to robots."""
    if not site.can_fetch(USER_AGENT, url):
        raise FetchError("robots.txt ferme cette page aux robots", "blocked")


def decoded(response):
    """Text of a response; ``FetchError`` for a binary document."""
    kind = response.content_type.split(";")[0].strip().lower()
    if not (kind.startswith("text/") or "xml" in kind or "json" in kind or not kind):
        raise FetchError("document non textuel : il n'est pas lisible ici")
    charset = response.content_type.partition("charset=")[2].split(";")[0].strip().strip('"') or "utf-8"
    try:
        return response.body.decode(charset, errors="replace")
    except LookupError:                                # a charset Python does not know
        return response.body.decode("utf-8", errors="replace")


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
    if _PAID.search(html):
        raise FetchError("article payant", "paywall")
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
            out[url] = Page(exc.status, datetime.now(timezone.utc), str(exc))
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
