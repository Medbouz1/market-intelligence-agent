"""Bundle of an equity study: what was collected, where each document is archived, what is missing and why.

The rows live in the archived documents of the raw store, never in the bundle. The live collector and the
adapter of frozen data both fill a ``Builder``: the rest of the study does not know which one ran.
"""
from __future__ import annotations

from ..runstate import read_json, write_json
from ..series import OHLCV_COLUMNS
from ..yahoo.documents import Archive, figure, quote_url, stamp, table
from . import documents as docs
from .lines import ESTIMATES
from .universe import session_of

BUNDLE_VERSION = "equity-1"
LIVE, FROZEN, RETROSPECTIVE = "live", "frozen", "retrospective"
EARNINGS = ("at", "estimate", "reported", "surprise_pct")
ACTIONS = ("date", "kind", "value")
TITLES = {
    "sheet": "fiche d'information", "prices": "cours quotidiens", "actions": "dividendes et divisions",
    "income_annual": "compte de résultat annuel", "income_quarterly": "compte de résultat trimestriel",
    "balance_annual": "bilan annuel", "balance_quarterly": "bilan trimestriel",
    "cashflow_annual": "flux de trésorerie annuels", "cashflow_quarterly": "flux de trésorerie trimestriels",
    "eps_estimate": "consensus de bénéfice par action", "revenue_estimate": "consensus de chiffre d'affaires",
    "eps_trend": "évolution du consensus", "eps_revisions": "révisions du consensus",
    "recommendations": "recommandations des analystes", "earnings_dates": "dates de publication des résultats",
}


class Builder:
    """Accumulates the items of one study; every ``add_*`` archives a document."""

    def __init__(self, ticker, asof, cfg, store, *, now, library, mode, collector="equity-yahoo"):
        self.ticker, self.asof, self.cfg, self.now, self.mode = ticker, asof, cfg, now, mode
        self.library = library
        self.archive = Archive(store, "YAHOO", collector, library)
        self.items, self.absent, self.extra = [], [], {}

    def _header(self, ticker, retrieved_at, **more):
        return {"ticker": ticker, "library": self.library, "retrieved_at": stamp(retrieved_at)} | more

    def _add(self, ticker, name, kind, text, retrieved_at, page="", **entry):
        sha = self.archive.put(text, url=quote_url(ticker, page), title=ticker + ", " + TITLES.get(name, name),
                               retrieved_at=retrieved_at)
        self.items.append({"id": ticker + "/" + name, "ticker": ticker, "name": name, "kind": kind,
                           "document": sha} | entry)

    def missing(self, ticker, name, reason):
        self.absent.append({"id": ticker + "/" + name, "reason": reason})

    def add_sheet(self, ticker, fields, retrieved_at):
        self._add(ticker, "sheet", "fields", docs.fields_text(fields, self._header(ticker, retrieved_at)), retrieved_at)

    def add_statement(self, ticker, name, lines, retrieved_at, currency=None):
        header = self._header(ticker, retrieved_at, statement=name, currency=currency or "")
        self._add(ticker, name, "statement", docs.statement_text(lines, header), retrieved_at, "financials")

    def add_estimates(self, ticker, name, rows, retrieved_at):
        text = docs.rows_text(name, ESTIMATES[name], rows, self._header(ticker, retrieved_at))
        self._add(ticker, name, "rows", text, retrieved_at, "analysis")

    def add_earnings(self, ticker, rows, retrieved_at):
        text = docs.rows_text("earnings_dates", EARNINGS, rows, self._header(ticker, retrieved_at))
        self._add(ticker, "earnings_dates", "rows", text, retrieved_at, "analysis")

    def add_prices(self, ticker, rows, retrieved_at, *, zone, currency, label=None, notes=()):
        """Daily rows already cleaned and cut at the cutoff (dicts of ``OHLCV_COLUMNS``)."""
        session = session_of(zone, self.cfg)
        header = self._header(ticker, retrieved_at, currency=currency or "", timezone=zone)
        cells = [[row["date"]] + [figure(row[key]) for key in OHLCV_COLUMNS[1:]] for row in rows]
        text = table("ohlcv", header, OHLCV_COLUMNS, cells)[0]
        self._add(ticker, "prices", "ohlcv", text, retrieved_at, "history", tz=zone, close_time=session.close,
                  currency=currency, label=label, notes=list(notes))

    def add_actions(self, ticker, dividends, splits, retrieved_at):
        rows = [{"date": row["date"], "kind": "dividend", "value": row["value"]} for row in dividends]
        rows += [{"date": row["date"], "kind": "split", "value": row["value"]} for row in splits]
        if rows:
            text = docs.rows_text("actions", ACTIONS, sorted(rows, key=lambda row: (row["date"], row["kind"])),
                                  self._header(ticker, retrieved_at))
            self._add(ticker, "actions", "rows", text, retrieved_at, "history")

    def set(self, **values):
        """Fields of the bundle other than items (peers, benchmark, sector fund, rate, fx, calls)."""
        self.extra.update(values)

    def bundle(self):
        documents = list(self.archive.documents)
        rate = self.extra.get("rate") or {}
        if rate.get("document"):
            documents.append({"sha256": rate["document"], "url": rate.get("url"), "source_id": "TAUX",
                              "title": rate.get("title"), "publisher": rate["source"], "origin": rate["source"],
                              "kind": rate["kind"], "retrieved_at": rate.get("retrieved_at")})
        return {"bundle_version": BUNDLE_VERSION, "ticker": self.ticker, "asof": stamp(self.asof), "mode": self.mode,
                "library": self.library, "items": self.items, "documents": documents,
                "missing": self.absent} | self.extra


def item(bundle, ticker, name):
    """Entry of the bundle, or None."""
    return next((entry for entry in bundle["items"] if entry["ticker"] == ticker and entry["name"] == name), None)


def save(bundle, path):
    write_json(path, bundle)


def load(path):
    bundle = read_json(path)
    if bundle.get("bundle_version") != BUNDLE_VERSION:
        raise ValueError("Version de collecte inconnue : " + str(bundle.get("bundle_version")))
    return bundle
