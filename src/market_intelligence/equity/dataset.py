"""The company as the computations read it: plain rows loaded from the archived documents of a bundle.

Amounts stay in the currency of the accounts; ``fx`` converts them to the quoting currency where a value per
share is computed. Prices are in major units (pence become pounds). Nothing dated after the cutoff is loaded.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ..series import closed_at, load_ohlcv
from . import bundle as bd
from . import documents as docs
from .lines import BALANCE, CASHFLOW, INCOME, merge, periods
from .universe import currency_table, days_between, epoch_day, major, settings


@dataclass
class Company:
    """Identity, accounts, estimates and prices of one company (or of a peer, with less)."""
    ticker: str
    sheet: dict
    currency: str                                   # quoting currency, major unit
    accounts_currency: str
    scale: float = 1.0                              # factor already applied to the prices
    fx: float | None = 1.0                          # accounts currency -> quoting currency, None when unknown
    annual: list = field(default_factory=list)
    quarterly: list = field(default_factory=list)
    prices: list = field(default_factory=list)
    prices_entry: dict | None = None

    @property
    def name(self):
        return self.sheet.get("longName") or self.sheet.get("shortName") or self.ticker


@dataclass
class Dataset:
    """Everything a study reads."""
    company: Company
    asof: datetime
    mode: str
    region: str
    kind: str
    peers: list
    peers_origin: str
    benchmark: Company | None
    benchmark_label: str
    sector_etf: Company | None
    estimates: dict
    earnings: list
    dividends: list
    splits: list
    rate: dict | None
    fx: dict
    missing: list
    bundle: dict

    @property
    def price(self):
        return self.company.prices[-1]["close"]

    @property
    def price_date(self):
        return self.company.prices[-1]["date"]

    @property
    def price_time(self):
        return closed_at(self.company.prices_entry, self.price_date)


# --- reading ------------------------------------------------------------------------------------

class _Reader:
    def __init__(self, bundle, store, cfg):
        self.bundle, self.store, self.cfg = bundle, store, cfg
        self.asof = datetime.fromisoformat(bundle["asof"])

    def entry(self, ticker, name):
        return bd.item(self.bundle, ticker, name)

    def text(self, ticker, name):
        entry = self.entry(ticker, name)
        return None if entry is None else self.store.text(entry["document"])

    def sheet(self, ticker):
        text = self.text(ticker, "sheet")
        return {} if text is None else docs.read_fields(text)[1]

    def rows(self, ticker, name):
        text = self.text(ticker, name)
        return [] if text is None else docs.read_rows(text)[1]

    def statement(self, ticker, name, mapping):
        text = self.text(ticker, name)
        return [] if text is None else periods(docs.read_statement(text)[1], mapping)

    def prices(self, ticker, scale=1.0):
        entry = self.entry(ticker, "prices")
        if entry is None:
            return [], None
        rows = load_ohlcv(entry, self.store, until=self.asof)
        if scale != 1.0:
            rows = [row | {key: row[key] * scale for key in ("open", "high", "low", "close", "adj_close")
                           if row[key] is not None} for row in rows]
        return rows, entry

    def accounts(self, ticker, frequency):
        """Periods of a frequency, income, balance and cash flows joined, with at least a revenue or an equity."""
        tables = [self.statement(ticker, kind + "_" + frequency, mapping)
                  for kind, mapping in (("income", INCOME), ("balance", BALANCE), ("cashflow", CASHFLOW))]
        rows = [row for row in merge(*tables) if row.get("revenue") is not None or row.get("equity") is not None]
        return [row for row in rows if self._known(row["end"], frequency)]

    def _known(self, end, frequency):
        """In a retrospective study, accounts count only after an assumed publication delay."""
        if self.bundle["mode"] != bd.RETROSPECTIVE:
            return True
        delay = settings(self.cfg)[frequency + "_lag_days"]
        return date.fromisoformat(end) + timedelta(days=delay) <= self.asof.date()


def _fx_rates(reader):
    """{(from, to): (rate, day)} of the archived pairs."""
    out = {}
    for pair in reader.bundle.get("fx") or []:
        rows, _entry = reader.prices(pair["ticker"])
        if rows:
            out[(pair["from"], pair["to"])] = (rows[-1]["close"], rows[-1]["date"])
    return out


def convert(source, target, fx):
    """Factor from one currency to another, None when no archived rate gives it."""
    if not source or not target or source == target:
        return 1.0
    if (source, target) in fx:
        return fx[(source, target)][0]
    if (target, source) in fx:
        return 1.0 / fx[(target, source)][0]
    return None


def _company(reader, ticker, fx, full):
    sheet = reader.sheet(ticker)
    currency, scale = major(sheet.get("currency"), reader.cfg)
    prices, entry = reader.prices(ticker, scale)
    accounts_currency = sheet.get("financialCurrency") or currency
    annual = reader.accounts(ticker, "annual")
    quarterly = reader.accounts(ticker, "quarterly") if full else []
    return Company(ticker, sheet, currency, accounts_currency, scale, convert(accounts_currency, currency, fx),
                   [row for row in annual if row.get("revenue") is not None], quarterly, prices, entry)


def _market(reader, block):
    """Benchmark or sector fund: prices only."""
    if not block:
        return None
    prices, entry = reader.prices(block["ticker"])
    if not prices:
        return None
    currency = major(entry.get("currency"), reader.cfg)[0]
    return Company(block["ticker"], {"longName": block.get("label") or block["ticker"]}, currency, currency,
                   prices=prices, prices_entry=entry)


def _estimates(reader, ticker):
    """{name: {period: row}} of the archived estimates."""
    out = {}
    for name in ("eps_estimate", "revenue_estimate", "eps_trend", "eps_revisions", "recommendations"):
        rows = {row["period"]: row for row in reader.rows(ticker, name) if row.get("period")}
        if rows:
            out[name] = rows
    return out


def load(bundle, store, cfg):
    """``Dataset`` of a bundle. ValueError (French) when the company has no price."""
    reader = _Reader(bundle, store, cfg)
    fx, ticker = _fx_rates(reader), bundle["ticker"]
    company = _company(reader, ticker, fx, full=True)
    if not company.prices:
        raise ValueError("Titre " + ticker + " : aucun cours archivé")
    actions = [row for row in reader.rows(ticker, "actions") if row["date"] <= company.prices[-1]["date"]]
    peers = [_company(reader, symbol, fx, full=False) for symbol in (bundle.get("peers") or {}).get("tickers") or []]
    benchmark, rate = bundle.get("benchmark") or {}, bundle.get("rate")
    if rate:
        table = currency_table(rate["currency"], cfg)[0]
        rate = rate | {key: table[key] for key in ("market_return", "tax", "growth_cap")}
    return Dataset(
        company=company, asof=reader.asof, mode=bundle["mode"], region=bundle["region"], kind=bundle["kind"],
        peers=peers, peers_origin=(bundle.get("peers") or {}).get("origin") or "", benchmark=_market(reader, benchmark),
        benchmark_label=benchmark.get("label") or "", sector_etf=_market(reader, bundle.get("sector_etf")),
        estimates=_estimates(reader, ticker), earnings=reader.rows(ticker, "earnings_dates"),
        dividends=[{"date": a["date"], "value": a["value"] * company.scale} for a in actions if a["kind"] == "dividend"],
        splits=[a for a in actions if a["kind"] == "split"], rate=rate, fx=fx,
        missing=list(bundle["missing"]), bundle=bundle)


# --- fiscal year ----------------------------------------------------------------------------------

def add_year(day, years=1):
    """Same day of another year (29 February becomes 28)."""
    found = date.fromisoformat(day)
    try:
        return found.replace(year=found.year + years).isoformat()
    except ValueError:
        return found.replace(year=found.year + years, day=28).isoformat()


def fiscal_years(company):
    """(end of the last reported year, end of the current one), detected from the accounts, else from the sheet."""
    last = company.annual[-1]["end"] if company.annual else epoch_day(company.sheet.get("lastFiscalYearEnd"))
    if last is None:
        return None, None
    return last, add_year(last)


def fiscal_label(day):
    """« exercice clos en 01/2026 »: no assumption on how the company numbers its years."""
    return day[5:7] + "/" + day[:4]


def reporting_months(company):
    """Months between two reports of the quarterly table: 3 (quarters), 6 (half-years) or None."""
    ends = [row["end"] for row in company.quarterly if row.get("revenue") is not None]
    if len(ends) < 2:
        return None
    gap = min(days_between(a, b) for a, b in zip(ends, ends[1:]))
    return 3 if gap <= 120 else 6
