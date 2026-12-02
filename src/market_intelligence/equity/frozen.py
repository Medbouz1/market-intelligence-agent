"""Frozen data folder (CSV and JSON files saved by ``equity_research/src/fetch_data.py``) as a bundle.

The folder holds what Yahoo gave on one day: the study is computed as of that day, through the same path as a
live one. Standard library only. Nothing is fetched.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ..yahoo.guards import clean
from ..yahoo.client import Bar
from ..yahoo.sessions import completed
from . import bundle as bd
from .documents import number
from .lines import ESTIMATES, INFO
from .universe import currency_table, kind_of, region_of, region_table, session_of

_STATEMENTS = ("income_annual", "income_quarterly", "balance_annual", "balance_quarterly", "cashflow_annual",
               "cashflow_quarterly")
_ESTIMATES = {"eps_estimate": "earnings_estimate", "revenue_estimate": "revenue_estimate", "eps_trend": "eps_trend",
              "eps_revisions": "eps_revisions", "recommendations": "recommendations_summary"}
_PRICES = ("Open", "High", "Low", "Close", "Adj Close", "Volume")


def _rows(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _file_name(ticker):
    return ticker.replace("^", "IDX_")


class Folder:
    """Reads the files of a frozen folder."""

    def __init__(self, path):
        self.path = Path(path)
        self.meta = json.loads((self.path / "_metadata.json").read_text(encoding="utf-8"))
        self.read_at = datetime.fromisoformat(self.meta["fetched_at_utc"])

    def _path(self, ticker, name):
        return self.path / (_file_name(ticker) + "_" + name)

    def has(self, ticker, name):
        return self._path(ticker, name).is_file()

    def sheet(self, ticker):
        found = json.loads(self._path(ticker, "info.json").read_text(encoding="utf-8"))
        kept = {key: found[key] for key in INFO if isinstance(found.get(key), (int, float, str))
                and not isinstance(found.get(key), bool)}
        if isinstance(found.get("isEarningsDateEstimate"), bool):
            kept["isEarningsDateEstimate"] = int(found["isEarningsDateEstimate"])
        return kept

    def statement(self, ticker, name):
        out = {}
        for row in _rows(self._path(ticker, name + ".csv")):
            line = row.pop("")
            values = {day: number(cell) for day, cell in row.items()}
            values = {day: value for day, value in values.items() if value is not None}
            if values:
                out[line] = values
        return out

    def estimates(self, ticker, name):
        out = []
        for row in _rows(self._path(ticker, _ESTIMATES[name] + ".csv")):
            out.append({key: (row.get(key) or None) if key in ("period", "currency") else number(row.get(key))
                        for key in ESTIMATES[name]})
        return out

    def earnings(self, ticker):
        out = [{"at": row["Earnings Date"].replace(" ", "T"), "estimate": number(row["EPS Estimate"]),
                "reported": number(row["Reported EPS"]), "surprise_pct": number(row["Surprise(%)"])}
               for row in _rows(self._path(ticker, "earnings_dates.csv"))]
        return sorted(out, key=lambda row: row["at"])

    def actions(self, ticker, name, column):
        if not self.has(ticker, name + ".csv"):
            return []
        return [{"date": row["Date"][:10], "value": number(row[column])}
                for row in _rows(self._path(ticker, name + ".csv"))]

    def bars(self, path):
        """Daily bars; the zone of the file is an offset, the session date is the one written."""
        out = []
        for row in _rows(path):
            start = datetime.fromisoformat(row["Date"].replace(" ", "T"))
            out.append(Bar(start, *(number(row.get(name)) for name in _PRICES)))
        return tuple(out)

    def prices(self, ticker):
        return self.bars(self._path(ticker, "daily.csv"))


def _add_prices(builder, ticker, bars, zone, currency, label=None):
    rows, notes = clean(bars)
    rows, note = completed(rows, session_of(zone, builder.cfg), builder.asof, builder.now())
    builder.add_prices(ticker, rows, builder.now(), zone=zone, currency=currency, label=label,
                       notes=notes + ([note] if note else []))
    return rows


def _add_company(builder, folder, ticker, sheet):
    builder.add_sheet(ticker, sheet, folder.read_at)
    for name in _STATEMENTS:
        if folder.has(ticker, name + ".csv"):
            builder.add_statement(ticker, name, folder.statement(ticker, name), folder.read_at)
        else:
            builder.missing(ticker, name, "absent du dossier figé")


def _add_estimates(builder, folder, ticker):
    for name, file in _ESTIMATES.items():
        if folder.has(ticker, file + ".csv"):
            builder.add_estimates(ticker, name, folder.estimates(ticker, name), folder.read_at)
        else:
            builder.missing(ticker, name, "absent du dossier figé")
    if folder.has(ticker, "earnings_dates.csv"):
        builder.add_earnings(ticker, folder.earnings(ticker), folder.read_at)


def _add_fx(builder, folder):
    """Pairs of the folder (« FX_USDTWD_daily.csv »)."""
    out = []
    for path in sorted(folder.path.glob("FX_*_daily.csv")):
        pair = path.name[3:9]
        symbol = pair + "=X"
        zone = "Europe/London"
        _add_prices(builder, symbol, folder.bars(path), zone, pair[3:])
        out.append({"from": pair[:3], "to": pair[3:], "ticker": symbol})
    return out


def _rate(builder, folder, currency, zone, cfg):
    """Rate of the frozen day: the Yahoo ticker of the configuration, when the folder holds it."""
    table, used = currency_table(currency, cfg)
    ticker = table.get("fallback")
    if not ticker or not folder.has(ticker, "daily.csv"):
        builder.missing(table["rate"], "rate", "absent du dossier figé")
        return None
    rows, _notes = clean(folder.prices(ticker))
    rows, _note = completed(rows, session_of(zone, cfg), builder.asof, builder.now())
    return {"instrument": table["rate"], "value": rows[-1]["close"] / 100.0, "date": rows[-1]["date"],
            "source": "Yahoo Finance (" + ticker + ")", "document": None, "kind": "aggregator",
            "note": "taux du dossier figé", "currency": used, "erp": table["erp"],
            "terminal_growth": table["terminal_growth"]}


def collect(path, cfg, store, *, sector_etf=None):
    """Bundle of the main company of a frozen folder, as of the day the folder was made."""
    folder = Folder(path)
    names = folder.meta["tickers"]
    ticker, peers = names["main"], names["peers"]
    sheet = folder.sheet(ticker)
    zone = sheet["exchangeTimezoneName"]
    asof = folder.read_at.astimezone(ZoneInfo("Europe/Paris"))
    builder = bd.Builder(ticker, asof, cfg, store, now=lambda: folder.read_at, mode=bd.FROZEN,
                         library="yfinance " + folder.meta["yfinance_version"], collector="equity-frozen")
    region = region_of(zone, cfg)
    place = region_table(region, cfg)
    _add_company(builder, folder, ticker, sheet)
    _add_estimates(builder, folder, ticker)
    rows = _add_prices(builder, ticker, folder.prices(ticker), zone, sheet["currency"])
    limit = rows[-1]["date"]
    builder.add_actions(ticker, [a for a in folder.actions(ticker, "dividends", "Dividends") if a["date"] <= limit],
                        [a for a in folder.actions(ticker, "splits", "Stock Splits") if a["date"] <= limit],
                        folder.read_at)
    for peer in peers:
        found = folder.sheet(peer)
        builder.add_sheet(peer, found, folder.read_at)
        builder.add_statement(peer, "income_annual", folder.statement(peer, "income_annual"), folder.read_at)
        _add_prices(builder, peer, folder.prices(peer), found["exchangeTimezoneName"], found["currency"])
    _add_prices(builder, place["benchmark"], folder.prices(place["benchmark"]), zone, sheet["currency"],
                place["benchmark_label"])
    fund = sector_etf or next((t for t in names["benchmarks"] if not t.startswith("^")), None)
    if fund:
        _add_prices(builder, fund, folder.prices(fund), zone, sheet["currency"])
    builder.set(region=region, kind=kind_of(sheet, cfg), peers={"tickers": peers, "origin": "dossier figé"},
                fx=_add_fx(builder, folder), rate=_rate(builder, folder, sheet["currency"], zone, cfg),
                benchmark={"ticker": place["benchmark"], "label": place["benchmark_label"]},
                sector_etf={"ticker": fund} if fund else None, calls=[])
    return builder.bundle()
