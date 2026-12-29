"""Filings of a US company with the SEC, as leads of its study: official, free, open to robots.

The release of the results is an exhibit of a « current report » (form 8-K, item 2.02): the index of the filing names it.
Other events are told in the report itself. Addresses and forms: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
"""
from __future__ import annotations

import json
import re
from datetime import timedelta

from ..collect.fetch import fetch
from ..engine import parse_time
from .texts import day

HOSTS = {"www.sec.gov", "data.sec.gov"}
TICKERS = "https://www.sec.gov/files/company_tickers.json"
HISTORY = "https://data.sec.gov/submissions/CIK{:010d}.json"
FOLDER = "https://www.sec.gov/Archives/edgar/data/{}/{}/"
RELEASES = {"2.02": "Résultats publiés", "7.01": "Communication aux investisseurs"}             # the text is an exhibit
EVENTS = {"1.01": "Accord important", "1.02": "Fin d'un accord important", "2.01": "Acquisition ou cession", "2.05": "Restructuration",
          "4.02": "Comptes à ne plus utiliser", "5.02": "Dirigeants", "8.01": "Autre événement"}
REPORTS = {"10-Q": "Rapport trimestriel", "10-K": "Rapport annuel"}                               # the last one of each
QUARTER = timedelta(days=120)
MAX_CURRENT, MAX_EXHIBITS = 8, 3
_NOT_TEXT = re.compile(r"R\d+\.html?|.*-index(-headers)?\.html?", re.I)


def _exhibits(folder, primary, read):
    names = [item["name"] for item in read(folder + "index.json")["directory"]["item"]]
    return [name for name in names if name.lower().endswith((".htm", ".html")) and name != primary
            and not _NOT_TEXT.fullmatch(name)][:MAX_EXHIBITS] or [primary]


def _subject(row):
    """(what the filing says, whether its text is an exhibit), or None when it is of no use to a study."""
    if row["form"] in REPORTS:
        return REPORTS[row["form"]], False
    items = row["items"].split(",") if row["form"] == "8-K" else ()
    names = [RELEASES.get(item) or EVENTS.get(item) for item in items if item in RELEASES or item in EVENTS]
    return (names[0], any(item in RELEASES for item in items)) if names else None


def _kept(rows, asof):
    """The current reports of a quarter, then the last quarterly and annual reports; the results before the rest."""
    current, reports = [], {}
    for row in sorted(rows, key=lambda row: parse_time(row["acceptanceDateTime"]), reverse=True):
        if parse_time(row["acceptanceDateTime"]) > asof or _subject(row) is None:
            continue
        if row["form"] in REPORTS:
            reports.setdefault(row["form"], row)
        elif asof - parse_time(row["acceptanceDateTime"]) <= QUARTER:
            current.append(row)
    current.sort(key=lambda row: "2.02" not in row["items"].split(","))
    return current[:MAX_CURRENT] + [reports[form] for form in REPORTS if form in reports]


def leads(ticker, asof, get=fetch):
    """[lead], in the shape of ``ai.leads``; none for a company that does not file with the SEC."""
    def read(url):
        return json.loads(get(url, allowed_hosts=HOSTS).body)
    number = None if "." in ticker else next((row["cik_str"] for row in read(TICKERS).values() if row["ticker"] == ticker), None)
    if number is None:
        return []
    history, out = read(HISTORY.format(number)), []
    recent = history["filings"]["recent"]
    for row in _kept([dict(zip(recent, cells)) for cells in zip(*recent.values())], asof):
        subject, exhibit = _subject(row)
        folder, filed = FOLDER.format(number, row["accessionNumber"].replace("-", "")), parse_time(row["acceptanceDateTime"])
        for name in _exhibits(folder, row["primaryDocument"], read) if exhibit else [row["primaryDocument"]]:
            out.append({"id": "HL" + str(len(out) + 1), "url": folder + name, "publisher": history["name"], "kind": "official",
                        "title": subject + ", pièce " + name + " du dépôt " + row["form"] + " du " + day(filed.date().isoformat()),
                        "published_at": filed.isoformat(), "published_precision": "exact", "lang": "en", "company": None})
    return out
