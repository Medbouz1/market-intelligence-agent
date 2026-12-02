"""Collection, archive, reading and controls of the data of a company. No network, no heavy package."""
import csv
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from market_intelligence.collect.store import RawStore
from market_intelligence.equity import bundle as bd
from market_intelligence.equity import checks, collect, dataset, documents, frozen, lines, rates, universe
from market_intelligence.equity.client import Prices
from market_intelligence.yahoo.client import Bar, Quote, YahooError
from test_equity_support import PARIS, company, config, estimates, sheet
from test_equity_support import dataset as make
from test_equity_support import sessions, years

NEW_YORK = ZoneInfo("America/New_York")
NOW = datetime(2030, 1, 10, 18, 0, tzinfo=PARIS)


def bars(closes, last=date(2030, 1, 10), zone=NEW_YORK):
    """Daily bars ending on ``last`` (the session of that day is still open at 18:00 in Paris)."""
    out = []
    for row in sessions(closes, last):
        start = datetime.combine(date.fromisoformat(row["date"]), datetime.min.time(), zone)
        out.append(Bar(start, row["open"], row["high"], row["low"], row["close"], row["close"], row["volume"]))
    return tuple(out)


class DocumentsTests(unittest.TestCase):
    def test_statement_round_trip_keeps_full_precision_and_absent_cells(self):
        text = documents.statement_text({"Total Revenue": {"2029-12-31": 123456789012.5, "2028-12-31": 1e11},
                                         "EBIT": {"2029-12-31": -0.125}}, {"ticker": "TEST"})
        header, found = documents.read_statement(text)
        self.assertEqual(header["ticker"], "TEST")
        self.assertEqual(found["Total Revenue"], {"2028-12-31": 1e11, "2029-12-31": 123456789012.5})
        self.assertEqual(found["EBIT"], {"2029-12-31": -0.125})

    def test_fields_keep_numbers_and_texts_and_drop_the_unreadable(self):
        text = documents.fields_text({"a": 1.5, "b": "Texte; avec séparateur", "c": None, "d": float("nan")}, {})
        self.assertEqual(documents.read_fields(text)[1], {"a": 1.5, "b": "Texte, avec séparateur"})

    def test_irregular_document_is_refused(self):
        with self.assertRaises(ValueError):
            documents.read_table("a;b\n1;2;3\n")


class LinesTests(unittest.TestCase):
    def test_first_available_yahoo_line_wins_period_by_period(self):
        found = lines.periods({"Net Income Common Stockholders": {"2029-12-31": 9.0},
                               "Net Income": {"2029-12-31": 10.0, "2028-12-31": 8.0}}, lines.INCOME)
        self.assertEqual([(r["end"], r["net_income"]) for r in found], [("2028-12-31", 8.0), ("2029-12-31", 9.0)])


class UniverseTests(unittest.TestCase):
    def setUp(self):
        self.cfg = config()

    def test_region_kind_and_fund(self):
        self.assertEqual(universe.region_of("America/New_York", self.cfg), "us")
        self.assertEqual(universe.region_of("Europe/Paris", self.cfg), "eu")
        self.assertEqual(universe.region_of("Asia/Kolkata", self.cfg), "other")
        self.assertEqual(universe.kind_of({"industryKey": "banks-regional"}, self.cfg), "bank")
        self.assertEqual(universe.kind_of({"industryKey": "insurance-life"}, self.cfg), "insurer")
        self.assertEqual(universe.kind_of({"industryKey": "reit-retail"}, self.cfg), "reit")
        self.assertEqual(universe.kind_of({"industryKey": "semiconductors"}, self.cfg), "standard")
        self.assertEqual(universe.sector_etf({"industryKey": "semiconductors", "sectorKey": "technology"}, "us", self.cfg),
                         "SOXX")
        self.assertEqual(universe.sector_etf({"industryKey": "autre", "sectorKey": "technology"}, "us", self.cfg), "XLK")

    def test_pence_and_proxy_currency(self):
        self.assertEqual(universe.major("GBp", self.cfg), ("GBP", 0.01))
        self.assertEqual(universe.major("EUR", self.cfg), ("EUR", 1.0))
        table, used = universe.currency_table("CHF", self.cfg)
        self.assertEqual((used, table["rate"]), ("EUR", "Bund 10Y"))
        self.assertEqual(universe.currency_table("XXX", self.cfg)[1], "USD")


class FakeClient:
    """What ``collect`` asks to the client, from tables of the test."""
    version = "0"

    def __init__(self, sheets, prices, statements=None, estimates=None, industries=None):
        self.sheets, self.series, self.statements = sheets, prices, statements or {}
        self.tables, self.industries, self.calls, self.asked = estimates or {}, industries or {}, [], []

    def map(self, function, items):
        out = []
        for item in items:
            try:
                out.append(function(item))
            except YahooError as exc:
                out.append(exc)
        return out

    def _get(self, table, key):
        if key not in table:
            raise YahooError("absent", "not_found")
        return table[key]

    def sheet(self, ticker):
        self.asked.append(ticker)
        return self._get(self.sheets, ticker)

    def prices(self, ticker, period):
        closes, currency, zone = self._get(self.series, ticker)
        quote = Quote(ticker, bars(closes, zone=ZoneInfo(zone)), currency, ticker, ticker, zone, "NMS", None, NOW)
        return Prices(quote, [{"date": "2030-01-08", "value": 0.5}, {"date": "2030-01-10", "value": 9.0}], [])

    def statement(self, ticker, name):
        return self._get(self.statements, (ticker, name))

    def estimates(self, ticker, name):
        return self._get(self.tables, (ticker, name))

    def earnings_dates(self, ticker):
        return [{"at": "2029-11-05T16:00:00-05:00", "estimate": 1.0, "reported": 1.1, "surprise_pct": 10.0},
                {"at": "2030-02-05T16:00:00-05:00", "estimate": 1.2, "reported": None, "surprise_pct": None}]

    def industry_companies(self, key, region):
        return self._get(self.industries, region)


def income(revenue):
    return {"Total Revenue": {"2028-12-31": revenue, "2029-12-31": revenue * 1.1},
            "Operating Income": {"2028-12-31": revenue * 0.2, "2029-12-31": revenue * 0.22}}


def fake(**more):
    own = sheet()
    sheets = {"TEST": own, "AAA": sheet(symbol="AAA", longName="Alpha", marketCap=9_000.0),
              "BBB": sheet(symbol="BBB", longName="Beta", marketCap=100.0),
              "CCC": sheet(symbol="CCC", longName="Société Test SA", marketCap=10_000.0),
              "DDD.L": sheet(symbol="DDD.L", longName="Delta", exchangeTimezoneName="Europe/London")}
    series = {t: ([100.0] * 300, "USD", "America/New_York") for t in ("TEST", "AAA", "BBB", "^GSPC", "XLI")}
    statements = {("TEST", "income_annual"): income(100.0), ("AAA", "income_annual"): income(50.0)}
    tables = {("TEST", "eps_estimate"): [{"period": "0y", "avg": 1.0, "currency": "USD"}]}
    return FakeClient(sheets, series, statements, tables,
                      {"US": [("TEST", 0.5), ("AAA", 0.3), ("BBB", 0.1), ("CCC", 0.05), ("DDD.L", 0.05)]}, **more)


def no_network(url, **_kw):
    raise AssertionError("réseau interdit dans les tests")


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store, self.cfg = RawStore(Path(self.folder.name)), config()

    def collect(self, client=None, asof=NOW, **kw):
        from market_intelligence.collect.fetch import FetchError

        def broken(url, **_kw):
            error = FetchError("hors ligne")
            error.status, error.http_status = "failed", None
            raise error
        return collect.collect("TEST", asof, self.cfg, self.store, now=lambda: NOW, client=client or fake(),
                               fetcher=broken, **kw)

    def test_documents_are_archived_and_absences_named(self):
        bundle = self.collect()
        ds = dataset.load(bundle, self.store, self.cfg)
        self.assertEqual(ds.company.name, "Société Test SA")
        self.assertEqual([r["revenue"] for r in ds.company.annual], [100.0, 110.00000000000001])
        self.assertIn("TEST/balance_annual", [m["id"] for m in bundle["missing"]])
        self.assertIn("UST 10Y/rate", [m["id"] for m in bundle["missing"]])
        self.assertIsNone(ds.rate)
        self.assertTrue(all(self.store.has(item["document"]) for item in bundle["items"]))

    def test_the_open_session_is_never_a_close(self):
        ds = dataset.load(self.collect(), self.store, self.cfg)
        self.assertEqual(ds.price_date, "2030-01-09")
        self.assertEqual([d["date"] for d in ds.dividends], ["2030-01-08"])

    def test_peers_are_the_closest_companies_of_the_same_region(self):
        bundle = self.collect()
        self.assertEqual(bundle["peers"]["tickers"], ["AAA", "BBB"])
        self.assertNotIn("TEST", bundle["peers"]["tickers"])

    def test_given_peers_win(self):
        bundle = self.collect(peers=["BBB", "ZZZ"])
        self.assertEqual(bundle["peers"], {"tickers": ["BBB"], "origin": "donnés par l'utilisateur"})
        self.assertIn("ZZZ/sheet", [m["id"] for m in bundle["missing"]])

    def test_a_past_cutoff_leaves_the_undated_estimates_out(self):
        asof = datetime(2029, 6, 29, 23, 0, tzinfo=PARIS)
        bundle = self.collect(asof=asof)
        ds = dataset.load(bundle, self.store, self.cfg)
        self.assertEqual(bundle["mode"], bd.RETROSPECTIVE)
        self.assertEqual(ds.estimates, {})
        self.assertEqual(ds.price_date, "2029-06-29")
        self.assertEqual([r["end"] for r in ds.company.annual], ["2028-12-31"])
        self.assertEqual(ds.earnings, [])

    def test_not_a_share_is_refused(self):
        client = fake()
        client.sheets["TEST"] = sheet(quoteType="ETF")
        with self.assertRaisesRegex(ValueError, "une action est attendue"):
            self.collect(client)

    def test_accounts_in_another_currency_need_an_archived_rate(self):
        client = fake()
        client.sheets["TEST"] = sheet(financialCurrency="EUR")
        client.series["EURUSD=X"] = ([1.25] * 5, "USD", "Europe/London")
        ds = dataset.load(self.collect(client), self.store, self.cfg)
        self.assertAlmostEqual(ds.company.fx, 1.25)
        client.series.pop("EURUSD=X")
        without = dataset.load(self.collect(client), self.store, self.cfg)
        self.assertIsNone(without.company.fx)
        self.assertEqual(checks.currencies(without)["status"], checks.BLOCKING)

    def test_a_small_rate_is_read_the_other_way_round(self):
        client = fake()
        client.sheets["TEST"] = sheet(financialCurrency="TWD")
        client.series |= {"TWDUSD=X": ([0.0301] * 5, "USD", "Europe/London"),
                          "USDTWD=X": ([32.5] * 5, "TWD", "Europe/London")}
        bundle = self.collect(client)
        self.assertEqual(bundle["fx"], [{"from": "USD", "to": "TWD", "ticker": "USDTWD=X"}])
        self.assertAlmostEqual(dataset.load(bundle, self.store, self.cfg).company.fx, 1 / 32.5)

    def test_pence_become_pounds(self):
        client = fake()
        client.sheets["TEST"] = sheet(currency="GBp", financialCurrency="GBP", exchangeTimezoneName="Europe/London")
        client.series["TEST"] = ([1234.0] * 300, "GBp", "Europe/London")
        client.series["^STOXX"] = ([100.0] * 300, "EUR", "Europe/Zurich")
        ds = dataset.load(self.collect(client, peers=["AAA"]), self.store, self.cfg)
        self.assertEqual((ds.company.currency, round(ds.price, 2)), ("GBP", 12.34))
        self.assertEqual(ds.company.fx, 1.0)

    def test_bundle_of_another_version_is_refused(self):
        path = Path(self.folder.name) / "b.json"
        bd.save(self.collect() | {"bundle_version": "autre"}, path)
        with self.assertRaises(ValueError):
            bd.load(path)


class RateTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.cfg, self.root = config(), Path(self.folder.name)

    def history(self, day, value):
        path = self.root / "UST_10Y.csv"
        from market_intelligence import history
        row = {"date": day, "close": value, "high": None, "low": None, "volume": None, "unit": "%", "source": "UST",
               "data_type": "yield_curve", "contract": None, "vintage": day}
        keys = [c for c in history.COLUMNS]
        path = history.file_for("UST 10Y", self.root)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, keys, extrasaction="ignore")
            writer.writeheader()
            writer.writerow({k: "" if row.get(k) is None else row[k] for k in keys})

    def test_stale_history_is_not_used_and_the_yahoo_rate_says_it_is_not_official(self):
        self.history("2029-06-01", 4.2)
        store = RawStore(self.root / "raw")
        from market_intelligence.collect.fetch import FetchError

        def broken(url, **_kw):
            error = FetchError("hors ligne")
            error.status, error.http_status = "failed", None
            raise error
        found = rates.risk_free("USD", NOW, self.cfg, store, history_dir=self.root, fetcher=broken,
                                fallback=lambda ticker: ("2030-01-09", 4.5))
        self.assertAlmostEqual(found["value"], 0.045)
        self.assertEqual((found["kind"], found["currency"]), ("aggregator", "USD"))
        with self.assertRaises(rates.RateMissing):
            rates.risk_free("EUR", NOW, self.cfg, store, history_dir=self.root, fetcher=broken)


def write_folder(path, closes):
    """Small frozen folder in the form of ``equity_research/src/fetch_data.py``."""
    path = Path(path)

    def put(name, rows):
        with open(path / name, "w", encoding="utf-8", newline="") as handle:
            csv.writer(handle).writerows(rows)

    def prices(name, values):
        put(name, [["Date", "Open", "High", "Low", "Close", "Adj Close", "Volume", "Dividends", "Stock Splits"]]
            + [[row["date"] + " 00:00:00-05:00", row["open"], row["high"], row["low"], row["close"], row["close"],
                row["volume"], 0.0, 0.0] for row in sessions(values)])
    (path / "_metadata.json").write_text(json.dumps({
        "fetched_at_utc": "2030-01-10T02:00:00+00:00", "yfinance_version": "0",
        "tickers": {"main": "TEST", "peers": ["AAA"], "benchmarks": ["^GSPC", "SOXX", "^TNX"]}}), encoding="utf-8")
    for ticker in ("TEST", "AAA"):
        (path / (ticker + "_info.json")).write_text(json.dumps(sheet(symbol=ticker)), encoding="utf-8")
        put(ticker + "_income_annual.csv", [["", "2029-12-31", "2028-12-31"], ["Total Revenue", "110.0", "100.0"],
                                            ["Operating Income", "22.0", ""]])
        prices(ticker + "_daily.csv", closes)
    put("TEST_earnings_estimate.csv", [["period", "avg", "low", "high", "yearAgoEps", "numberOfAnalysts", "growth",
                                        "currency"], ["0y", "2.0", "1.8", "2.2", "1.5", "9", "0.3", "USD"]])
    put("TEST_earnings_dates.csv", [["Earnings Date", "EPS Estimate", "Reported EPS", "Surprise(%)"],
                                    ["2030-02-05 16:00:00-05:00", "0.5", "", ""],
                                    ["2029-11-05 16:00:00-05:00", "0.4", "0.5", "25.0"]])
    put("TEST_dividends.csv", [["Date", "Dividends"], ["2029-12-03 09:30:00-05:00", "0.1"]])
    prices("IDX_GSPC_daily.csv", closes)
    prices("SOXX_daily.csv", closes)
    prices("IDX_TNX_daily.csv", [4.0 + 0.001 * i for i in range(len(closes))])


class FrozenTests(unittest.TestCase):
    def test_a_frozen_folder_goes_through_the_same_documents(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as raw:
            write_folder(folder, [100.0 + 0.1 * i for i in range(300)])
            store, cfg = RawStore(Path(raw)), config()
            bundle = frozen.collect(folder, cfg, store)
            ds = dataset.load(bundle, store, cfg)
        self.assertEqual((bundle["mode"], ds.price_date), (bd.FROZEN, "2030-01-09"))
        self.assertAlmostEqual(ds.price, 129.9)
        self.assertEqual([r["revenue"] for r in ds.company.annual], [100.0, 110.0])
        self.assertNotIn("operating_income", ds.company.annual[0])
        self.assertEqual(ds.estimates["eps_estimate"]["0y"]["avg"], 2.0)
        self.assertEqual([e["reported"] for e in ds.earnings], [0.5, None])
        self.assertEqual(ds.dividends, [{"date": "2029-12-03", "value": 0.1}])
        self.assertAlmostEqual(ds.rate["value"], 0.04299)
        self.assertEqual(ds.sector_etf.ticker, "SOXX")
        self.assertIn("TEST/balance_annual", [m["id"] for m in ds.missing])

    def test_fiscal_year_is_read_in_the_accounts(self):
        own = company(annual=years([100.0, 110.0], first=2028))
        self.assertEqual(dataset.fiscal_years(own), ("2029-12-31", "2030-12-31"))
        self.assertEqual(dataset.fiscal_label("2026-01-31"), "01/2026")
        self.assertEqual(dataset.add_year("2028-02-29"), "2029-02-28")


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.cfg = config()

    def found(self, ds, ident):
        return next(c for c in checks.run(ds, self.cfg) if c["id"] == ident)

    def test_market_value_reveals_a_wrong_share_count(self):
        self.assertEqual(self.found(make(), "market_value")["status"], checks.OK)
        bad = company(info=sheet(impliedSharesOutstanding=500.0))          # ADR: ordinary shares, not receipts
        self.assertEqual(self.found(make(bad), "market_value")["status"], checks.BLOCKING)

    def test_consensus_base_detects_another_definition(self):
        est = estimates(revenue={"0y": (150.0, 140.0, 160.0, 133.1, 5)})
        self.assertEqual(self.found(make(est=est), "consensus_base")["status"], checks.OK)
        est = estimates(revenue={"0y": (110.0, 100.0, 120.0, 99.0, 5)})
        self.assertEqual(self.found(make(est=est), "consensus_base")["status"], checks.WARNING)

    def test_missing_rate_blocks_and_thin_consensus_warns(self):
        ds = make(est=estimates(eps={"+1y": (2.0, 1.9, 2.1, 1.8, 2)}))
        self.assertEqual(self.found(ds, "analysts")["status"], checks.WARNING)
        ds.rate = None
        self.assertEqual(self.found(ds, "rate")["status"], checks.BLOCKING)
        self.assertEqual([c["id"] for c in checks.blocking(checks.run(ds, self.cfg))], ["rate"])

    def test_a_jump_not_confirmed_by_the_market_is_shown(self):
        closes = [100.0] * 400 + [130.0] * 20
        found = self.found(make(company(prices=sessions(closes))), "price_jumps")
        self.assertEqual(found["status"], checks.WARNING)
        self.assertFalse(found["values"]["moves"][0]["confirmed"])
        self.assertAlmostEqual(found["values"]["moves"][0]["move"], 0.30)

    def test_old_accounts_are_signalled(self):
        own = company(annual=years([100.0, 110.0, 121.0, 133.1], first=2024))
        self.assertEqual(self.found(make(own), "statement_age")["status"], checks.WARNING)


if __name__ == "__main__":
    unittest.main()
