"""Synthetic companies of the equity tests: round figures, so that the expected results are computed by hand."""
import copy
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from market_intelligence.config import load_config
from market_intelligence.equity.dataset import Company, Dataset

PARIS = ZoneInfo("Europe/Paris")
ASOF = datetime(2030, 1, 10, 18, 0, tzinfo=PARIS)
ENTRY = {"kind": "ohlcv", "ticker": "TEST", "tz": "America/New_York", "close_time": "16:00"}
_CFG = None


def config():
    """A copy of the default configuration."""
    global _CFG
    if _CFG is None:
        _CFG = load_config()
    return copy.deepcopy(_CFG)


def sessions(closes, last=date(2030, 1, 9)):
    """Daily rows on weekdays ending at ``last``, one per close."""
    days, day = [], last
    while len(days) < len(closes):
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    rows = []
    for day, close in zip(reversed(days), closes):
        rows.append({"date": day.isoformat(), "open": close, "high": close * 1.01, "low": close * 0.99,
                     "close": close, "adj_close": close, "volume": 1_000_000})
    return rows


def drift(n, start=100.0, daily=0.0005, wave=0.0):
    """Closes with a constant daily growth and an alternating wave (a volatility that can be computed)."""
    out, price = [], start
    for i in range(n):
        out.append(price * (1 + (wave if i % 2 else -wave)))
        price *= 1 + daily
    return out


def year_row(end, revenue, margin=0.20, tax=0.25, **more):
    """One fiscal year whose ratios are round: net income = revenue x margin x (1 - tax), no interest."""
    operating = revenue * margin
    income = operating * (1 - tax)
    row = {"end": end, "revenue": revenue, "cost_of_revenue": revenue * 0.5, "gross_profit": revenue * 0.5,
           "operating_income": operating, "ebit": operating, "ebitda": operating + revenue * 0.04,
           "depreciation": revenue * 0.04, "interest_expense": 0.0, "tax_rate": tax, "pretax": operating,
           "net_income": income, "shares_diluted": 100.0, "assets": revenue, "current_assets": revenue * 0.4,
           "current_liabilities": revenue * 0.2, "inventory": revenue * 0.1, "receivables": revenue * 0.1,
           "payables": revenue * 0.05, "cash": revenue * 0.1, "debt": revenue * 0.1, "equity": revenue * 0.5,
           "shares": 100.0, "ocf": income + revenue * 0.04, "capex": -revenue * 0.06, "fcf": income - revenue * 0.02,
           "sbc": 0.0, "da": revenue * 0.04, "buybacks": 0.0, "dividends": -income * 0.2}
    return row | more


def years(revenues, first=2025, **more):
    """Fiscal years ending on 31 December."""
    return [year_row(str(first + i) + "-12-31", revenue, **more) for i, revenue in enumerate(revenues)]


def sheet(**more):
    base = {"symbol": "TEST", "longName": "Société Test SA", "quoteType": "EQUITY", "exchange": "NMS",
            "fullExchangeName": "NasdaqGS", "exchangeTimezoneName": "America/New_York", "currency": "USD",
            "financialCurrency": "USD", "sector": "Industrials", "sectorKey": "industrials",
            "industry": "Specialty Industrial Machinery", "industryKey": "specialty-industrial-machinery",
            "country": "United States", "sharesOutstanding": 100.0, "impliedSharesOutstanding": 100.0,
            "marketCap": 10_000.0, "currentPrice": 100.0, "numberOfAnalystOpinions": 12.0}
    return base | more


def company(annual=None, prices=None, quarterly=(), info=None, fx=1.0, accounts_currency="USD", ticker="TEST"):
    rows = prices if prices is not None else sessions(drift(800))
    return Company(ticker, info or sheet(), "USD", accounts_currency, 1.0, fx,
                   years([100.0, 110.0, 121.0, 133.1]) if annual is None else annual, list(quarterly), rows,
                   ENTRY | {"ticker": ticker})


def estimates(revenue=None, eps=None, trend=None, revisions=None):
    """Consensus tables: ``revenue`` and ``eps`` are {period: (avg, low, high, year ago, analysts)}."""
    out = {}
    if revenue:
        out["revenue_estimate"] = {p: {"period": p, "avg": v[0], "low": v[1], "high": v[2], "yearAgoRevenue": v[3],
                                       "numberOfAnalysts": v[4], "currency": "USD"} for p, v in revenue.items()}
    if eps:
        out["eps_estimate"] = {p: {"period": p, "avg": v[0], "low": v[1], "high": v[2], "yearAgoEps": v[3],
                                   "numberOfAnalysts": v[4], "currency": "USD"} for p, v in eps.items()}
    if trend:
        out["eps_trend"] = {p: {"period": p, "current": v[0], "90daysAgo": v[1], "currency": "USD"}
                            for p, v in trend.items()}
    if revisions:
        out["eps_revisions"] = {p: {"period": p, "upLast30days": v[0], "downLast30days": v[1]}
                                for p, v in revisions.items()}
    return out


def rate(value=0.04):
    return {"instrument": "UST 10Y", "value": value, "date": "2030-01-09", "source": "U.S. Department of the Treasury",
            "kind": "official", "document": None, "note": None, "currency": "USD", "market_return": 0.085, "tax": 0.25,
            "growth_cap": 0.03}


def dataset(own=None, *, kind="standard", peers=(), est=None, benchmark=None, etf=None, earnings=(), dividends=(),
            rf=None, missing=(), mode="live", fx=None):
    own = own or company()
    n = len(own.prices)
    market = benchmark or company(prices=sessions(drift(n, 1000.0, 0.0003, 0.002)), ticker="^GSPC", annual=[])
    return Dataset(company=own, asof=ASOF, mode=mode, region="us", kind=kind, peers=list(peers),
                   peers_origin="tests", benchmark=market, benchmark_label="S&P 500", sector_etf=etf,
                   estimates=est or {}, earnings=list(earnings), dividends=list(dividends), splits=[],
                   rate=rate() if rf is None else rf, fx=fx or {}, missing=list(missing), bundle={"items": []})


class SupportTests(unittest.TestCase):
    def test_sessions_are_weekdays_in_order(self):
        rows = sessions([1.0, 2.0, 3.0])
        self.assertEqual([r["date"] for r in rows], ["2030-01-07", "2030-01-08", "2030-01-09"])

    def test_year_row_is_round(self):
        row = year_row("2029-12-31", 100.0)
        self.assertAlmostEqual(row["net_income"], 15.0)
        self.assertAlmostEqual(row["ocf"] + row["capex"], row["fcf"])


if __name__ == "__main__":
    unittest.main()
