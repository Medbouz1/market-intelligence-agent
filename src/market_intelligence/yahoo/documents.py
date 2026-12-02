"""CSV documents of the Yahoo collector: what is archived in the raw store, and how it is written.

yfinance gives tables, not files: each result is archived as a CSV with « ; » separators, decimal points,
comment lines « # key;value » (ticker, currency, zone, time of reading) and one header line.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from datetime import date
from urllib.parse import quote

from ..fmt import PARIS
from ..series import OHLCV_COLUMNS

CONTENT_TYPE = "text/csv; charset=utf-8"
PUBLISHER = "Yahoo Finance"
SITE = "https://finance.yahoo.com"
DECIMALS, SIGNIFICANT = 4, 7                # Yahoo's prices are single-precision: 7 significant digits


# --- figures and fields -----------------------------------------------------------------

def figure(value):
    """Text of a number: 7 significant digits, at most 4 decimals, no useless zero; '' when absent."""
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    number = Decimal(repr(value))
    if number == 0:
        return "0"
    places = max(0, min(DECIMALS, SIGNIFICANT - 1 - number.adjusted()))
    rounded = number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return "0" if rounded == 0 else format(rounded.normalize(), "f")


def archived(value):
    """The number as archived: the one the report shows, the one the document quotes."""
    return None if value is None else float(figure(value))


def field(text):
    """Text of one cell, on one line and without separator."""
    return "" if text is None else " ".join(str(text).replace(";", ", ").split())


def french_day(day):
    """« 09/01/2030 » for an ISO date."""
    return date.fromisoformat(day).strftime("%d/%m/%Y")


def stamp(moment):
    """ISO time in Paris, to the second."""
    return moment.astimezone(PARIS).isoformat(timespec="seconds")


def quote_url(ticker, page=""):
    """Public page of a ticker, for the reader who wants to check."""
    return SITE + "/quote/" + quote(ticker, safe="") + "/" + (page + "/" if page else "")


# --- documents --------------------------------------------------------------------------

def table(kind, header, columns, rows, free_last=False):
    """(text of a document, its data lines). ``free_last``: the last cell is a quotation, kept as it is."""
    comments = ["# document;" + kind] + ["# " + key + ";" + field(value) for key, value in header.items()]
    lines = []
    for row in rows:
        cells = [field(cell) for cell in row]
        if free_last:
            cells[-1] = " ".join(str(row[-1]).split())
        lines.append(";".join(cells))
    return "\n".join(comments + [";".join(columns)] + lines) + "\n", lines


def ohlcv(rows, header):
    """(text, {date: line}) of the document of daily rows."""
    cells = [[row["date"]] + [figure(row[key]) for key in OHLCV_COLUMNS[1:]] for row in rows]
    text, lines = table("ohlcv", header, OHLCV_COLUMNS, cells)
    return text, {row["date"]: line for row, line in zip(rows, lines)}


def panel(values, header):
    """Text of the document of a panel: {ticker: {date: value}}, one line per date, one column per ticker."""
    tickers = list(values)
    days = sorted({day for points in values.values() for day in points})
    rows = [[day] + [figure(values[ticker].get(day)) for ticker in tickers] for day in days]
    return table("panel", header, ["date"] + tickers, rows)[0]


class Archive:
    """Puts the documents of a run in the raw store and lists them for the bundle."""

    def __init__(self, store, source_id, collector, library):
        self.store, self.source_id, self.collector, self.library = store, source_id, collector, library
        self._documents = {}

    @property
    def documents(self):
        return list(self._documents.values())

    def put(self, text, *, url, title, retrieved_at, published_at=None):
        """SHA-256 of the archived text; ``published_at``: moment when its last figure was public."""
        meta = {"url": url, "http_status": None, "content_type": CONTENT_TYPE, "headers": {},
                "retrieved_at": stamp(retrieved_at), "collector": self.collector, "library": self.library}
        sha = self.store.put(text.encode("utf-8"), meta, "csv")
        self._documents.setdefault(sha, {
            "sha256": sha, "url": url, "source_id": self.source_id, "title": PUBLISHER + " - " + title,
            "publisher": PUBLISHER, "origin": PUBLISHER, "kind": "aggregator",
            "published_at": stamp(published_at) if published_at else None,
            "published_precision": "exact" if published_at else "unknown", "retrieved_at": stamp(retrieved_at),
            "http_status": None, "content_type": CONTENT_TYPE, "collector": self.collector})
        return sha
