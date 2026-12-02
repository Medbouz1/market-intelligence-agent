"""Calls to Yahoo of an equity study, on the bounded client of the newsletter (retries, budget, log of calls).

Tables come out as plain rows; pandas is never imported here. One ``Ticker`` is kept per symbol, so that the
library reads each page of Yahoo once.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..yahoo.client import Quote, YahooClient, YahooError, _bars, _moment, _number, _records, _text
from .lines import ESTIMATES, INFO

STATEMENT_NAMES = {
    "income_annual": "income_stmt", "income_quarterly": "quarterly_income_stmt",
    "balance_annual": "balance_sheet", "balance_quarterly": "quarterly_balance_sheet",
    "cashflow_annual": "cashflow", "cashflow_quarterly": "quarterly_cashflow",
}
ESTIMATE_NAMES = {
    "eps_estimate": "earnings_estimate", "revenue_estimate": "revenue_estimate", "eps_trend": "eps_trend",
    "eps_revisions": "eps_revisions", "recommendations": "recommendations_summary",
}
_EARNINGS = {"estimate": "eps estimate", "reported": "reported eps", "surprise_pct": "surprise(%)"}


@dataclass(frozen=True)
class Prices:
    """Daily bars of a ticker, its identity, and the dividends and splits of the period."""
    quote: Quote
    dividends: list = field(default_factory=list)
    splits: list = field(default_factory=list)


def _day(value):
    """ISO date of a column label (timestamp or text)."""
    return value.date().isoformat() if hasattr(value, "date") else str(value)[:10]


def statement_rows(frame):
    """{line: {ISO period end: value}} of a statement table."""
    data = frame.to_dict("split")
    days = [_day(column) for column in data["columns"]]
    out = {}
    for name, cells in zip(data["index"], data["data"]):
        values = {day: _number(cell) for day, cell in zip(days, cells)}
        out[str(name)] = {day: value for day, value in values.items() if value is not None}
    return {name: values for name, values in out.items() if values}


def estimate_rows(frame, columns):
    """Rows of a table of estimates; the period may be its index."""
    out = []
    wanted = {name.lower(): name for name in columns}
    for index, row in _records(frame):
        found = {wanted[key]: value for key, value in row.items() if key in wanted}
        found.setdefault("period", index)
        out.append({name: _text(found.get(name)) if name in ("period", "currency") else _number(found.get(name))
                    for name in columns})
    return out


def earnings_rows(frame):
    """[{"at": ISO time, estimate, reported, surprise_pct}] of the announcements, oldest first."""
    out = []
    for index, row in _records(frame):
        moment = _moment(index)
        if moment is not None:
            out.append({"at": moment.isoformat()} | {key: _number(row.get(name)) for key, name in _EARNINGS.items()})
    return sorted(out, key=lambda item: item["at"])


def _actions(frame, name):
    return [{"date": _day(stamp), "value": row[name]} for stamp, row in _records(frame)
            if _number(row.get(name)) not in (None, 0.0)]


class EquityClient(YahooClient):
    """What an equity study asks to Yahoo. ``settings``: the ``[equity.yahoo]`` section."""

    def __init__(self, settings, **kw):
        super().__init__(settings, **kw)
        self._handles = {}

    def _handle(self, ticker):
        return self._handles.setdefault(ticker, self._module.Ticker(ticker))

    def _frame(self, kind, ticker, read, convert):
        def call():
            frame = read(self._handle(ticker))
            if frame is None or getattr(frame, "empty", True):
                raise YahooError("tableau vide", "not_found")
            return convert(frame)
        return self._do(kind, ticker, call)

    def prices(self, ticker, period):
        """``Prices`` of a ticker: closes adjusted for splits, not for dividends (``adj_close`` is)."""
        def call():
            handle = self._handle(ticker)
            frame = handle.history(period=period, interval="1d", auto_adjust=False, actions=True,
                                   timeout=self._settings["timeout_s"])
            bars, meta = _bars(frame), handle.history_metadata or {}
            quote = Quote(ticker, bars, _text(meta.get("currency")), _text(meta.get("shortName")),
                          _text(meta.get("longName")), _text(meta.get("exchangeTimezoneName")),
                          _text(meta.get("exchangeName")), _moment(meta.get("regularMarketTime")), self._now())
            return Prices(quote, _actions(frame, "dividends"), _actions(frame, "stock splits"))
        return self._do("prices", ticker, call, lambda found: len(found.quote.bars))

    def sheet(self, ticker):
        """Fields of the information sheet that the study reads."""
        def call():
            found = self._handle(ticker).info or {}
            kept = {key: found[key] for key in INFO if isinstance(found.get(key), (int, float, str))
                    and not isinstance(found.get(key), bool)}
            if isinstance(found.get("isEarningsDateEstimate"), bool):
                kept["isEarningsDateEstimate"] = int(found["isEarningsDateEstimate"])
            if not kept.get("quoteType"):
                raise YahooError("fiche vide", "not_found")
            return kept
        return self._do("info", ticker, call)

    def statement(self, ticker, name):
        return self._frame(name, ticker, lambda handle: getattr(handle, STATEMENT_NAMES[name]), statement_rows)

    def estimates(self, ticker, name):
        return self._frame(name, ticker, lambda handle: getattr(handle, ESTIMATE_NAMES[name]),
                           lambda frame: estimate_rows(frame, ESTIMATES[name]))

    def earnings_dates(self, ticker, limit=44):
        return self._frame("earnings_dates", ticker, lambda handle: handle.get_earnings_dates(limit=limit),
                           earnings_rows)

    def industry_companies(self, key, region):
        """[(ticker, weight)] of the largest companies of an industry listed in a region (ISO code)."""
        def call():
            frame = self._module.Industry(key, region=region).top_companies
            if frame is None or frame.empty:
                raise YahooError("liste vide", "not_found")
            return [(str(index), _number(row.get("market weight"))) for index, row in _records(frame)]
        return self._do("industry", key + " " + region, call)
