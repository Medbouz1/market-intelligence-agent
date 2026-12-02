"""Refresh the lists of index members from Wikipedia: ``python -m market_intelligence.yahoo.wikipedia``.

One request per page to the public API of en.wikipedia.org, nothing else. Wikipedia's text is under CC BY-SA
4.0: each list names its page, its revision and what was changed. A table that does not look like the expected
one is refused and the list already there is kept. Not used by an edition, which only reads the archived lists.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from .. import __version__

API = "https://en.wikipedia.org/w/api.php"
LICENCE = "CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)"
USER_AGENT = "market-intelligence-agent/" + __version__
MAX_BYTES, TIMEOUT_S = 5_000_000, 30
US_TICKER = re.compile(r"[A-Z]{1,5}(-[A-Z])?")
EURO_TICKER = re.compile(r"[A-Z0-9]{1,6}(-[A-Z]{1,3})?\.(PA|DE|AS|MI|MC|BR|HE|IR|LS|VI)")


@dataclass(frozen=True)
class Page:
    """Where the members of an index are, and what a plausible table looks like."""
    title: str
    symbol: str                             # column names of the table
    name: str
    sector: str
    count: tuple
    ticker: re.Pattern
    file: str


PAGES = {
    "S&P 500": Page("List of S&P 500 companies", "Symbol", "Security", "GICS Sector", (495, 510), US_TICKER,
                    "constituents_sp500.csv"),
    "Nasdaq 100": Page("List of NASDAQ-100 companies", "Ticker", "Company", "ICB Industry", (98, 104), US_TICKER,
                       "constituents_nasdaq100.csv"),
    "CAC 40": Page("CAC 40", "Ticker", "Company", "Sector", (40, 40), EURO_TICKER, "constituents_cac40.csv"),
    "Euro Stoxx 50": Page("EURO STOXX 50", "Ticker", "Name", "Sector", (50, 50), EURO_TICKER,
                          "constituents_eurostoxx50.csv"),
}


# --- page ---------------------------------------------------------------------------------

class _Tables(HTMLParser):
    """Rows of the table whose id is « constituents », notes and styles left out."""

    def __init__(self):
        super().__init__()
        self.rows, self._depth, self._cell, self._skip = [], 0, None, 0

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._depth += 1 if self._depth or dict(attrs).get("id") == "constituents" else 0
        elif tag in ("sup", "style", "script"):
            self._skip += 1
        elif self._depth == 1 and tag == "tr":
            self.rows.append([])
        elif self._depth == 1 and tag in ("td", "th") and self.rows:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag == "table" and self._depth:
            self._depth -= 1
        elif tag in ("sup", "style", "script"):
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th") and self._cell is not None:
            self.rows[-1].append(" ".join("".join(self._cell).split()))
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None and not self._skip:
            self._cell.append(data)


def _columns(header, page):
    places = {name: n for n, name in enumerate(header)}
    for name in (page.symbol, page.name, page.sector):
        if name not in places:
            raise ValueError(page.title + " : colonne absente (" + name + ")")
    return places


def members(html, page):
    """[(ticker, name, sector)] of the page; ``ValueError`` when the table is not the expected one."""
    parser = _Tables()
    parser.feed(html)
    if not parser.rows:
        raise ValueError(page.title + " : table des membres introuvable")
    places, out = _columns(parser.rows[0], page), []
    for cells in parser.rows[1:]:
        if len(cells) < len(parser.rows[0]):
            continue
        ticker = cells[places[page.symbol]]
        ticker = ticker.replace(".", "-") if page.ticker is US_TICKER else ticker
        if not page.ticker.fullmatch(ticker):
            raise ValueError(page.title + " : symbole inattendu (" + ticker + ")")
        out.append((ticker, *(cells[places[c]].replace(";", ",") for c in (page.name, page.sector))))
    low, high = page.count
    if not low <= len(out) <= high:
        raise ValueError(page.title + " : nombre de membres inattendu (" + str(len(out)) + ")")
    if len({ticker for ticker, _name, _sector in out}) != len(out):
        raise ValueError(page.title + " : symbole en double")
    return out


def fetch(url, user_agent):
    """Body of an API answer of en.wikipedia.org."""
    if not url.startswith(API + "?"):
        raise ValueError("Adresse refusée : " + url)
    request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:
        body = reply.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("Réponse trop volumineuse : " + url)
    return body


def read(page, *, get=fetch, user_agent=USER_AGENT):
    """(title, revision, members) of a page."""
    query = {"action": "parse", "page": page.title, "prop": "text|revid", "redirects": "1", "format": "json",
             "formatversion": "2"}
    answer = json.loads(get(API + "?" + urllib.parse.urlencode(query), user_agent))
    if "parse" not in answer:
        raise ValueError(page.title + " : " + str((answer.get("error") or {}).get("info", "réponse inattendue")))
    found = answer["parse"]
    return found["title"], found["revid"], members(found["text"], page)


def listing(index, page, title, revision, rows, today):
    """Text of the archived list."""
    link = "https://en.wikipedia.org/w/index.php?" + urllib.parse.urlencode({"title": title, "oldid": revision})
    head = {"index": index, "source": "Wikipedia, « " + title + " », révision " + str(revision), "url": link,
            "licence": LICENCE, "modifications": "trois colonnes gardées, symboles au format Yahoo",
            "consulte": today.isoformat(), "membres": len(rows)}
    lines = ["# " + key + ";" + str(value) for key, value in head.items()] + ["ticker;name;sector"]
    return "\n".join(lines + [";".join(row) for row in rows]) + "\n"


# --- command line ---------------------------------------------------------------------------

def _parser():
    parser = argparse.ArgumentParser(prog="python -m market_intelligence.yahoo.wikipedia",
                                     description="Mettre à jour les listes de membres des indices (Wikipedia).")
    parser.add_argument("--out", type=Path, required=True, help="dossier des listes (constituents_*.csv)")
    parser.add_argument("--user-agent", default=USER_AGENT, help="identité du client (défaut : " + USER_AGENT + ")")
    return parser


def main(argv=None, *, get=fetch):
    """Write every list that can be read; exit code 1 when one could not."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    failed = 0
    for index, page in PAGES.items():
        try:
            title, revision, rows = read(page, get=get, user_agent=args.user_agent)
            path = args.out / page.file
            path.write_text(listing(index, page, title, revision, rows, date.today()), encoding="utf-8", newline="\n")
            print(index + " : " + str(len(rows)) + " membres, révision " + str(revision))
        except (ValueError, KeyError, OSError, urllib.error.URLError) as exc:
            failed = 1
            print(index + " : liste inchangée (" + str(exc) + ")", file=sys.stderr)
    return failed


if __name__ == "__main__":
    sys.exit(main())
