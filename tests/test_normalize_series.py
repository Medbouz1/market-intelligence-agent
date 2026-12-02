"""Archived daily series (bundle ``series``): changes, horizons, seeding of the local history. Fictitious data.

``market_intelligence.series`` is another module: a fake one, with the same contract, stands in here."""
import copy
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from market_intelligence import history, history_series as hs, horizons, normalize as nz, technicals
from market_intelligence.config import deep_merge
from market_intelligence.fmt import PARIS

from tests.test_normalize import base_config, bundle, hist, market, run, setUpModule  # noqa: F401
from tests.test_normalize_select import FX, spot, yahoo

CFG = base_config()
CUTOFF = datetime(2030, 1, 10, 8, tzinfo=PARIS)
STORE = object()


def closes(*pairs):
    """Rows of ``load_ohlcv``: date, open, high, low, close, volume."""
    return [{"date": d, "open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 10.0} for d, c in pairs]


def weekdays(last, count):
    out, day = [], date.fromisoformat(last)
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day -= timedelta(days=1)
    return out[::-1]


class Reader:
    """Fake ``market_intelligence.series``: rows by ticker, calls recorded."""

    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def module(self):
        module = types.ModuleType("market_intelligence.series")
        module.load_ohlcv = self.load_ohlcv
        return module

    def load_ohlcv(self, entry, store, until=None):
        self.calls.append((entry["ticker"], store, until))
        found = self.rows[entry["ticker"]]
        if isinstance(found, Exception):
            raise found
        return copy.deepcopy(found)


class Case(unittest.TestCase):
    def reader(self, **rows):
        reader = Reader({key.replace("_", "="): value for key, value in rows.items()})
        patch = mock.patch.dict(sys.modules, {"market_intelligence.series": reader.module()})
        patch.start()
        self.addCleanup(patch.stop)
        return reader

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "history"


def series(data, code, ticker, data_type="close", unit=None, contract=None, **extra):
    """Add a series entry (and its document) to a bundle."""
    yahoo(data, "Gold", 1.0, "2030-01-10T09:00:00+01:00", "close", name="serie-" + ticker)          # its document only
    data["observations"].pop()
    sha = data["documents"][-1]["sha256"]
    data.setdefault("series", []).append({
        "instrument": code, "ticker": ticker, "name": code, "role": "market", "kind": "ohlcv", "field": None,
        "unit": unit, "currency": "USD", "data_type": data_type, "tz": "America/New_York", "close_time": "16:00",
        "contract": contract, "sector": None, "index": None, "document": sha, "collector": "yahoo"} | extra)
    return data


WTI = {"month": "2030-03", "exchange": "EXEMPLE", "symbol": "CLH30.FIC"}


def wti(data=None):
    return yahoo(data or bundle(), "WTI", 70.5, "2030-01-10T07:50:00+01:00", "future_last", contract=WTI, delay_minutes=10)


class TestChanges(Case):
    def test_a_price_in_session_against_the_last_completed_close(self):
        reader = self.reader(EURUSD_X=closes(("2030-01-08", 1.14), ("2030-01-09", 1.15)))
        data = series(spot(), "EUR/USD", "EURUSD=X", "spot")
        m = market(run(data, cfg=deep_merge(CFG, FX), store=STORE), "EUR/USD")
        self.assertEqual((m["change_value"], m["change_origin"]), (1.09, "computed"))
        self.assertEqual(m["comparison_basis"], "clôture précédente du 09/01/2030 (série archivée)")
        self.assertEqual(reader.calls, [("EURUSD=X", STORE, CUTOFF)])

    def test_the_contract_own_series_never_the_continuous_one(self):
        self.reader(CL_F=closes(("2030-01-09", 60.0)), CLH30=closes(("2030-01-02", 69.0), ("2030-01-09", 70.0)))
        data = series(wti(), "WTI", "CL=F", "future_last", "$/b")
        series(data, "WTI", "CLH30", "future_last", "$/b", WTI)
        m = market(run(data, store=STORE), "WTI")
        self.assertEqual((m["change_value"], m["changes"]["1w"]["value"]), (0.71, 2.17))

    def test_the_session_date_of_the_series_wins_over_the_day_of_an_observation(self):
        """A close at midnight UTC bears the date of the next day: the archived series says which session it is."""
        self.reader(BTC=closes(("2030-01-08", 98000.0), ("2030-01-09", 100000.0)))
        data = yahoo(bundle(), "BTC-USD", 101000.0, "2030-01-10T07:55:00+01:00", "spot")
        yahoo(data, "BTC-USD", 98000.0, "2030-01-09T00:00:00+00:00", "spot", precision="convention")
        yahoo(data, "BTC-USD", 100000.0, "2030-01-10T00:00:00+00:00", "spot", precision="convention")
        m = market(run(series(data, "BTC-USD", "BTC", "spot", "$"), store=STORE), "BTC-USD")
        self.assertEqual((m["value"], m["change_value"]), (101000.0, 1.0))
        self.assertIn("09/01/2030 (série archivée)", m["comparison_basis"])

    def test_a_close_against_the_close_before(self):
        self.reader(GSPC=closes(("2029-12-07", 980.0), ("2030-01-02", 990.0), ("2030-01-08", 1000.0), ("2030-01-09", 1010.0)))
        data = yahoo(bundle(), "S&P 500", 1010.0, "2030-01-09T16:00:00-05:00", "close", precision="convention")
        m = market(run(series(data, "S&P 500", "GSPC"), store=STORE), "S&P 500")
        self.assertEqual((m["change_value"], m["changes"]["1w"]["value"], m["changes"]["1m"]["value"]), (1.0, 2.02, 3.06))
        self.assertIn("08/01/2030", m["comparison_basis"])

    def test_the_series_of_a_change_is_a_source(self):
        self.reader(GSPC=closes(("2030-01-08", 1000.0), ("2030-01-09", 1010.0)))
        data = yahoo(bundle(), "S&P 500", 1010.0, "2030-01-09T16:00:00-05:00", "close", precision="convention")
        series(data, "S&P 500", "GSPC")
        ids = {s["document"] for s in run(data, store=STORE)["sources"]}
        self.assertIn(data["series"][0]["document"], ids)

    def test_without_the_store_the_local_history_still_serves_and_it_is_said(self):
        reader = self.reader()
        data = series(spot(), "EUR/USD", "EURUSD=X", "spot")
        s = run(data, cfg=deep_merge(CFG, FX), history={"EUR/USD": [hist("2030-01-09", 1.15, "spot", "")]})
        self.assertIn("historique local", market(s, "EUR/USD")["comparison_basis"])
        self.assertEqual(reader.calls, [])
        note = next(x for x in s["edition"]["production"]["stages"] if x["name"] == "normalize")["note"]
        self.assertIn("séries archivées non lues", note)

    def test_a_broken_or_foreign_series_never_stops_the_edition(self):
        self.reader(GSPC=ValueError("document illisible"), X=closes(("2030-01-09", 1.0)), Y=closes(("2030-01-09", 1.0)),
                    CL_F=closes(("2030-01-09", 60.0)))
        data = bundle()
        series(data, "S&P 500", "GSPC")
        series(data, "Inconnu", "X")
        series(data, "Gold", "Y", "future_last", "pb", WTI)
        series(data, "WTI", "CL=F", "future_last", "$/b")
        s = run(data, store=STORE)
        note = next(x for x in s["edition"]["production"]["stages"] if x["name"] == "normalize")["note"]
        for text in ("document illisible", "instrument inconnu", "unité", "échéance"):
            self.assertIn(text, note)
        self.assertEqual(market(s, "UST 10Y")["change_value"], 6.0)

    def test_without_the_series_module(self):
        with mock.patch.dict(sys.modules, {"market_intelligence.series": None}):
            s = run(series(bundle(), "S&P 500", "GSPC"), store=STORE)
        note = next(x for x in s["edition"]["production"]["stages"] if x["name"] == "normalize")["note"]
        self.assertIn("séries archivées", note)

    def test_other_roles_and_panels_are_not_read(self):
        reader = self.reader()
        data = bundle()
        series(data, None, "XLK", role="sector_us")
        series(data, "S&P 500", "PANEL", kind="panel", role="panel", field="close")
        run(data, store=STORE)
        self.assertEqual(reader.calls, [])

    def test_rows_dated_after_the_cutoff_day_or_unreadable_are_dropped(self):
        rows = closes(("2030-01-08", 1000.0), ("2030-01-09", 1010.0), ("2030-01-11", 2000.0))
        rows += [{"date": date(2030, 1, 7), "close": 990.0, "high": None, "low": None, "open": None, "volume": None},
                 {"date": "2030-01-06", "close": None}, {"date": "hier", "close": 1.0}]
        self.reader(GSPC=rows)
        data = yahoo(bundle(), "S&P 500", 1010.0, "2030-01-09T16:00:00-05:00", "close", precision="convention")
        ctx_rows = run(series(data, "S&P 500", "GSPC"), store=STORE)
        self.assertEqual(market(ctx_rows, "S&P 500")["change_value"], 1.0)


class TestSeed(Case):
    def test_daily_closes_with_high_and_low(self):
        self.reader(GSPC=closes(("2030-01-08", 1000.0), ("2030-01-09", 1010.0)))
        out = nz.seed_history(series(bundle(), "S&P 500", "GSPC"), CFG, self.dir, store=STORE)
        rows = history.load("S&P 500", self.dir)
        self.assertEqual([(r["date"], r["close"], r["high"], r["low"], r["data_type"], r["origin"]) for r in rows],
                         [("2030-01-08", 1000.0, 1001.0, 999.0, "close", "series"),
                          ("2030-01-09", 1010.0, 1011.0, 1009.0, "close", "series")])
        self.assertTrue(rows[0]["source"].startswith("YAHOO-"))
        self.assertEqual(rows[0]["collected_at"], "2030-01-10T08:01:30+01:00")
        self.assertEqual((out["conflicts"], out["excluded"]), ([], []))

    def test_the_average_true_range_works(self):
        days = weekdays("2030-01-09", 40)
        self.reader(GSPC=closes(*((d, 1000.0 + n) for n, d in enumerate(days))))
        nz.seed_history(series(bundle(), "S&P 500", "GSPC"), CFG, self.dir, store=STORE)
        rows = hs.load("S&P 500", "close", self.dir)
        self.assertIsNotNone(technicals.technical_summary(rows, "price", CFG, until="2030-01-09")["atr14"])

    def test_one_history_per_data_type(self):
        self.reader(EURUSD_X=closes(("2030-01-08", 1.14), ("2030-01-09", 1.15)))
        nz.seed_history(series(spot(), "EUR/USD", "EURUSD=X", "spot"), deep_merge(CFG, FX), self.dir, store=STORE)
        self.assertEqual([r["close"] for r in hs.load("EUR/USD", "spot", self.dir)], [1.14, 1.15])
        self.assertEqual([r["close"] for r in hs.load("EUR/USD", "reference_rate", self.dir)], [1.15, 1.1604])
        self.assertEqual(sorted(p.name for p in self.dir.iterdir() if p.name.startswith("EUR")),
                         ["EUR_USD.reference_rate.csv", "EUR_USD.spot.csv"])
        self.assertEqual(history.load("EUR/USD", self.dir), [])

    def test_one_history_per_contract(self):
        self.reader(CLH30=closes(("2030-01-09", 70.0)), CLJ30=closes(("2030-01-09", 71.0)), CL_F=closes(("2030-01-09", 60.0)))
        data = series(wti(), "WTI", "CLH30", "future_last", "$/b", WTI)
        series(data, "WTI", "CLJ30", "future_last", "$/b", {"month": "2030-04"})
        series(data, "WTI", "CL=F", "future_last", "$/b")
        out = nz.seed_history(data, CFG, self.dir, store=STORE)
        self.assertEqual([r["close"] for r in hs.load("WTI", "future_last", self.dir, "2030-03")], [70.0])
        self.assertEqual([r["close"] for r in hs.load("WTI", "future_last", self.dir, "2030-04")], [71.0])
        self.assertEqual(len([e for e in out["excluded"] if "échéance" in e]), 1)

    def test_a_price_in_session_is_never_seeded(self):
        nz.seed_history(spot(), deep_merge(CFG, FX), self.dir)
        self.assertEqual(hs.load("EUR/USD", "spot", self.dir), [])

    def test_the_secondary_series_is_kept_whole_the_shown_one_before_its_last_day(self):
        nz.seed_history(spot(), deep_merge(CFG, FX), self.dir)
        self.assertEqual([r["date"] for r in hs.load("EUR/USD", "reference_rate", self.dir)], ["2030-01-08", "2030-01-09"])
        nz.seed_history(bundle(), CFG, self.dir / "b")
        self.assertEqual([r["date"] for r in hs.load("EUR/USD", "reference_rate", self.dir / "b")], ["2030-01-08"])

    def test_an_unlisted_source_is_not_seeded(self):
        data = yahoo(bundle(), "UST 10Y", 4.0, "2030-01-08T16:00:00-05:00", "close", precision="convention")
        cfg = deep_merge(CFG, {"collect": {"priority": {"UST 10Y": ["official"]}}})
        nz.seed_history(data, cfg, self.dir)
        self.assertEqual(hs.keys("UST 10Y", self.dir), [])

    def test_existing_files_keep_their_rows(self):
        history.append_rows("S&P 500", [{"date": "2030-01-08", "close": 1000.4, "unit": None, "data_type": "close",
                                         "origin": "edition"}], self.dir)
        self.reader(GSPC=closes(("2030-01-07", 995.0), ("2030-01-08", 1000.0), ("2030-01-09", 1010.0)))
        out = nz.seed_history(series(bundle(), "S&P 500", "GSPC"), CFG, self.dir, store=STORE)
        self.assertEqual([r["close"] for r in history.load("S&P 500", self.dir)], [995.0, 1000.4, 1010.0])
        self.assertEqual(len(out["conflicts"]), 1)

    def test_the_same_figure_with_more_decimals_completes_the_stored_row(self):
        history.append_rows("S&P 500", [{"date": "2030-01-08", "close": 1000.63, "unit": None, "data_type": "close",
                                         "origin": "edition"}], self.dir)
        self.reader(GSPC=closes(("2030-01-08", 1000.6299)))
        out = nz.seed_history(series(bundle(), "S&P 500", "GSPC"), CFG, self.dir, store=STORE)
        self.assertEqual((out["enriched"], out["conflicts"]), (1, []))
        self.assertIsNotNone(history.load("S&P 500", self.dir)[0]["high"])

    def test_idempotent_and_pure(self):
        self.reader(GSPC=closes(("2030-01-08", 1000.0)))
        data = series(bundle(), "S&P 500", "GSPC")
        frozen = copy.deepcopy(data)
        nz.seed_history(data, CFG, self.dir, store=STORE)
        again = nz.seed_history(data, CFG, self.dir, store=STORE)
        self.assertEqual((again["added"], again["enriched"], again["conflicts"]), (0, 0, []))
        self.assertEqual(data, frozen)

    def test_incoherent_high_and_low_are_not_stored(self):
        rows = closes(("2030-01-08", 1000.0))
        rows[0].update(high=900.0, low=1100.0)
        rows += [{"date": "2030-01-09", "close": 1010.0, "high": float("nan"), "low": 1.0, "volume": None}]
        self.reader(GSPC=rows)
        nz.seed_history(series(bundle(), "S&P 500", "GSPC"), CFG, self.dir, store=STORE)
        self.assertEqual([(r["high"], r["low"]) for r in history.load("S&P 500", self.dir)], [(None, None), (None, None)])

    def test_a_contradicted_day_stays_out_of_the_series_too(self):
        self.reader(GSPC=closes(("2030-01-08", 1000.0), ("2030-01-09", 1010.0)))
        data = yahoo(bundle(), "S&P 500", 1010.0, "2030-01-09T16:00:00-05:00", "close", precision="convention")
        yahoo(data, "S&P 500", 1100.0, "2030-01-09T16:00:00-05:00", "close", name="autre", precision="convention",
              collector="autre")
        data["documents"][-1]["source_id"] = "AUTRE"
        out = nz.seed_history(series(data, "S&P 500", "GSPC"), CFG, self.dir, store=STORE)
        self.assertEqual([r["date"] for r in history.load("S&P 500", self.dir)], ["2030-01-08"])
        self.assertTrue([e for e in out["excluded"] if "contredite" in e])

    def test_the_failures_are_listed(self):
        self.reader(GSPC=ValueError("document illisible"))
        out = nz.seed_history(series(bundle(), "S&P 500", "GSPC"), CFG, self.dir, store=STORE)
        self.assertTrue([e for e in out["excluded"] if "document illisible" in e])

    def test_the_first_edition_then_has_everything(self):
        days = weekdays("2030-01-09", 280)
        self.reader(EURUSD_X=closes(*((d, round(1.0 + n / 1000, 4)) for n, d in enumerate(days))))
        data = series(spot(value=1.30), "EUR/USD", "EURUSD=X", "spot")
        cfg = deep_merge(CFG, FX)
        nz.seed_history(data, cfg, self.dir, store=STORE)
        s = run(data, cfg=cfg, history={"EUR/USD": hs.load_all("EUR/USD", self.dir)})
        m = market(s, "EUR/USD")
        self.assertIsNotNone(m["change_value"])
        self.assertIsNotNone(m["changes"]["1m"])
        rows = hs.load_edition(s, self.dir, cfg)
        block = horizons.horizons_block(s, rows, cfg)["EUR/USD"]["values"]
        self.assertTrue(all(block[key]["value"] is not None for key in horizons.KEYS), block)
        technical = technicals.technical_summary(rows["EUR/USD"], "price", cfg, until="2030-01-09")
        self.assertIsNotNone(technical["sma"][200])


class TestHorizonsInSession(unittest.TestCase):
    def test_an_index_in_session_closes_its_daily_series(self):
        rows = [hist("2030-01-0" + str(d), 3000.0 + d, "close", "") for d in (2, 3, 4, 7, 8, 9)]
        item = {"instrument": "Kospi", "value": 3030.0, "unit": "", "data_type": "intraday", "contract": None,
                "asof": "2030-01-10T15:00:00+09:00"}
        out = horizons.for_item(item, rows, {"unit": "", "change_unit": "%"}, CUTOFF)
        self.assertEqual((out["last"], out["values"]["run"]["value"]), (3030.0, 6))


if __name__ == "__main__":
    unittest.main()
