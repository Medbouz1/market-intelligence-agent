"""Instruments, extra titles, sectors: fetch, guards, series and observations. All data is fictitious."""
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from market_intelligence import series
from market_intelligence.fmt import PARIS
from market_intelligence.provenance import DATA_TYPES, value_in_extract
from market_intelligence.yahoo import markets, specs
from market_intelligence.yahoo.client import Bar, YahooError
from market_intelligence.yahoo.documents import Archive
from market_intelligence.yahoo.contracts import business_days_before, contract_of
from market_intelligence.yahoo.markets import last_bar
from test_yahoo_fakes import (
    ASOF, LAST, NOW, FakeClient, MemoryStore, cfg, daily, five_minutes, quote, ramp, weekdays,
)

NEW_YORK, LONDON = ZoneInfo("America/New_York"), ZoneInfo("Europe/London")
NAMES = {"^GSPC": "S&P 500", "^FCHI": "CAC 40", "^STOXX50E": "EURO STOXX 50 I", "^N225": "Nikkei 225",
         "^HSI": "HANG SENG INDEX", "EURUSD=X": "EUR/USD", "DX-Y.NYB": "US Dollar Index", "CLH30.NYM": "Crude Oil Mar 30",
         "000300.SS": "CSI 300 Index", "XLK": "Technology Select Sector", "SPY": "SPDR S&P 500 ETF Trust"}
SPECS = {spec.ticker: spec for spec in specs.build(cfg())[0]}


def fx_hours(last_close=1.10):
    """Hourly bars of three currency days; each day closes 0.01 above the one before, the last at ``last_close``."""
    start = datetime(2030, 1, 6, 17, tzinfo=NEW_YORK)
    bars = []
    for day in range(3):
        for hour in range(24):
            at = (start + timedelta(days=day, hours=hour)).astimezone(LONDON)
            price = last_close - 0.01 * (2 - day)
            bars.append(Bar(at, price, price + 0.001, price - 0.001, price, price, 0))
    return tuple(bars)


def run(quotes, only, infos=None, store=None, asof=ASOF, now=NOW, configuration=None, client=None):
    """(outcome of the markets stage, store, client) for the tickers ``only``."""
    store = store or MemoryStore()
    client = client or FakeClient(quotes, infos)
    configuration = configuration or cfg()
    archive = Archive(store, "YAHOO", "yahoo", "yfinance fictive")
    chosen = [s for s in specs.build(configuration)[0] if s.ticker in only]
    return markets.collect(chosen, client, archive, configuration["yahoo"], asof, lambda: now), store, client


def index(ticker, closes, tz="America/New_York", currency="USD", **options):
    return {(ticker, "1d"): quote(ticker, daily(closes, tz, **options), NAMES[ticker], currency, tz)}


def observation(outcome, code):
    """The latest observation of an instrument."""
    found = [o for o in outcome.observations if o["instrument"] == code]
    return max(found, key=lambda o: o["observed_at"]) if found else None


def entry(outcome, ticker):
    return next((e for e in outcome.series if e["ticker"] == ticker), None)


class TestSpecs(unittest.TestCase):
    def test_one_spec_per_ticker_in_known_roles(self):
        found, notes = specs.build(cfg())
        self.assertEqual(notes, [])
        self.assertEqual(len({s.ticker for s in found}), len(found))
        self.assertEqual({s.role for s in found}, {"market", "sector_us", "sector_eu", "style"})
        self.assertTrue(all(s.data_type in DATA_TYPES for s in found))
        self.assertEqual(len([s for s in found if s.role == "sector_us"]), 11)

    def test_the_twelve_rates_are_left_to_the_official_sources(self):
        codes = {s.code for s in SPECS.values()}
        self.assertFalse([c for c in codes if c and c.split(" ")[0] in ("UST", "Bund", "Gilt", "JGB")])
        for code in ("S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50", "EUR/USD", "Gold", "Brent", "WTI"):
            self.assertIn(code, codes)

    def test_an_instrument_the_universe_does_not_know_is_left_out(self):
        configuration = cfg()
        configuration["yahoo"]["instruments"]["Inconnu"] = dict(configuration["yahoo"]["instruments"]["VIX"], ticker="^X")
        found, notes = specs.build(configuration)
        self.assertNotIn("^X", {s.ticker for s in found})
        self.assertIn("Inconnu", notes[0])

    def test_unknown_session_or_kind_is_a_configuration_error(self):
        for change, word in (({"session": "lune"}, "séance"), ({"kind": "autre"}, "nature")):
            configuration = cfg()
            configuration["yahoo"]["instruments"]["VIX"].update(change)
            with self.assertRaisesRegex(ValueError, word):
                specs.build(configuration)

    def test_a_ticker_asked_twice_gives_one_series(self):
        configuration = cfg()
        configuration["yahoo"]["styles"]["tickers"].append(["XLK", "Doublon", "us", "USD", "x"])
        found, notes = specs.build(configuration)
        self.assertEqual([s.role for s in found if s.ticker == "XLK"], ["sector_us"])
        self.assertIn("XLK", notes[0])


class TestIndex(unittest.TestCase):
    def setUp(self):
        days = weekdays(30) + [datetime(2030, 1, 10).date()]
        bars = daily(ramp(30) + [5000.0], days=days)             # the last bar is the open session of the day
        self.out, self.store, _client = run({("^GSPC", "1d"): quote("^GSPC", bars, "S&P 500")}, ["^GSPC"],
                                            configuration=cfg(instruments=self.low_range()))

    @staticmethod
    def low_range():
        conf = cfg()["yahoo"]["instruments"]
        conf["S&P 500"]["range"] = [1, 10000]
        return conf

    def test_the_last_completed_close_is_an_observation(self):
        obs = observation(self.out, "S&P 500")
        self.assertEqual((obs["value"], obs["unit"], obs["data_type"], obs["contract"]), (129.0, "", "close", None))
        self.assertEqual((obs["observed_at"], obs["asof_precision"]), ("2030-01-09T16:00:00-05:00", "convention"))
        self.assertEqual((obs["published_at"], obs["published_precision"]), ("2030-01-09T16:15:00-05:00", "exact"))
        self.assertEqual((obs["collector"], obs["delay_minutes"], obs["flags"]), ("yahoo", 15, []))

    def test_its_proof_is_a_line_of_the_archived_document(self):
        obs = observation(self.out, "S&P 500")
        self.assertEqual(obs["extract"], "2030-01-09;129;130;128;129;129;1000")
        self.assertIn(obs["extract"] + "\n", self.store.text(obs["document"]))
        self.assertTrue(value_in_extract(obs["value"], obs["extract"]))

    def test_the_reference_of_the_change_is_the_close_before(self):
        self.assertEqual(observation(self.out, "S&P 500")["reference"],
                         {"value": 128.0, "date": "2030-01-08", "observed_at": "2030-01-08T16:00:00-05:00",
                          "data_type": "close", "document": observation(self.out, "S&P 500")["document"],
                          "extract": "2030-01-08;128;129;127;128;128;1000"})

    def test_one_observation_per_instrument(self):
        self.assertEqual(len(self.out.observations), 1)

    def test_the_series_holds_completed_sessions_only(self):
        item = entry(self.out, "^GSPC")
        rows = series.load_ohlcv(item, self.store)
        self.assertEqual((rows[-1]["date"], rows[-1]["close"], len(rows)), (LAST, 129.0, 30))
        expected = {"instrument": "S&P 500", "name": "S&P 500", "role": "market", "kind": "ohlcv", "field": None,
                    "unit": "", "currency": "USD", "data_type": "close", "tz": "America/New_York",
                    "close_time": "16:00", "contract": None, "sector": None, "index": None, "collector": "yahoo"}
        self.assertEqual({k: item[k] for k in expected}, expected)

    def test_the_document_says_what_it_is(self):
        text = self.store.text(entry(self.out, "^GSPC")["document"])
        for line in ("# ticker;^GSPC", "# devise;USD", "# fuseau;America/New_York", "# consulte;2030-01-10T08:05:00+01:00",
                     "# arret;2030-01-10T08:00:00+01:00", "# ecartees;1 séance(s) non terminée(s) à l'arrêt"):
            self.assertIn(line + "\n", text)

    def test_the_document_is_public_before_the_cutoff(self):
        document = self.out.archive.documents[0]
        self.assertEqual(document["published_at"], "2030-01-09T22:15:00+01:00")
        self.assertEqual(document["title"], "Yahoo Finance - S&P 500 (^GSPC), séances quotidiennes")


class TestAsia(unittest.TestCase):
    def asia(self, ticker, tz, currency, asof=ASOF, end="2030-01-10"):
        data = {(ticker, "1d"): quote(ticker, daily(ramp(10, 40000), tz, end=end), NAMES[ticker], currency, tz,
                                      retrieved=asof + timedelta(minutes=5))}
        return run(data, [ticker], asof=asof, now=asof + timedelta(minutes=5))[0]

    def test_tokyo_of_the_day_is_in_and_hong_kong_is_out(self):
        self.assertEqual(observation(self.asia("^N225", "Asia/Tokyo", "JPY"), "Nikkei 225")["observed_at"],
                         "2030-01-10T15:30:00+09:00")
        self.assertEqual(observation(self.asia("^HSI", "Asia/Hong_Kong", "HKD"), "Hang Seng")["observed_at"],
                         "2030-01-09T16:10:00+08:00")

    def test_in_summer_tokyo_of_the_day_is_out(self):
        asof = datetime(2030, 7, 10, 8, tzinfo=PARIS)
        out = self.asia("^N225", "Asia/Tokyo", "JPY", asof, "2030-07-10")
        self.assertEqual(observation(out, "Nikkei 225")["observed_at"], "2030-07-09T15:30:00+09:00")


class TestFx(unittest.TestCase):
    def setUp(self):
        minutes = five_minutes(datetime(2030, 1, 10, 8, 0, tzinfo=PARIS), [1.1010, 1.1020, 1.1031])
        data = {("EURUSD=X", "60m"): quote("EURUSD=X", fx_hours(), "EUR/USD", "USD", "Europe/London"),
                ("EURUSD=X", "5m"): quote("EURUSD=X", minutes, "EUR/USD", "USD", "Europe/London")}
        self.out, self.store, _client = run(data, ["EURUSD=X"])

    def test_last_bar_ended_before_the_cutoff(self):
        obs = observation(self.out, "EUR/USD")
        self.assertEqual((obs["value"], obs["data_type"], obs["asof_precision"]), (1.102, "spot", "exact"))
        self.assertEqual(obs["observed_at"], "2030-01-10T08:00:00+01:00")
        self.assertEqual((obs["delay_minutes"], obs["published_at"]), (0, "2030-01-10T08:00:00+01:00"))
        self.assertTrue(obs["extract"].startswith("2030-01-10T07:55:00+01:00;2030-01-10T08:00:00+01:00;"))
        self.assertIn(obs["extract"] + "\n", self.store.text(obs["document"]))

    def test_change_reference_is_the_new_york_close_of_the_day_before(self):
        reference = observation(self.out, "EUR/USD")["reference"]
        self.assertEqual((reference["value"], reference["date"], reference["observed_at"]),
                         (1.1, LAST, "2030-01-09T17:00:00-05:00"))
        self.assertIn(reference["extract"], self.store.text(reference["document"]))

    def test_daily_series_is_rebuilt_and_says_so(self):
        item = entry(self.out, "EURUSD=X")
        self.assertEqual((item["tz"], item["close_time"], item["data_type"]), ("America/New_York", "17:00", "spot"))
        rows = series.load_ohlcv(item, self.store)
        self.assertEqual([(r["date"], r["close"]) for r in rows],
                         [("2030-01-07", 1.08), ("2030-01-08", 1.09), ("2030-01-09", 1.1)])
        text = self.store.text(item["document"])
        hourly = next(d for d in self.out.archive.documents if "barres horaires" in d["title"])
        self.assertIn("# calcul;clôtures à 17:00 (America/New_York) calculées par le code", text)
        self.assertIn(hourly["sha256"], text)

    def test_nothing_after_the_cutoff_is_archived(self):
        for document in self.out.archive.documents:
            self.assertNotIn("1.1031", self.store.text(document["sha256"]))

    def test_no_earlier_observation_of_another_type(self):
        self.assertEqual(len([o for o in self.out.observations if o["instrument"] == "EUR/USD"]), 1)

    def test_without_intraday_the_last_daily_close_is_used_and_flagged(self):
        data = {("EURUSD=X", "60m"): quote("EURUSD=X", fx_hours(), "EUR/USD", "USD", "Europe/London")}
        out, _store, _client = run(data, ["EURUSD=X"])
        obs = observation(out, "EUR/USD")
        self.assertEqual((obs["value"], obs["data_type"], obs["observed_at"]),
                         (1.1, "close", "2030-01-09T17:00:00-05:00"))
        self.assertIn("barres de 5 minutes indisponibles", obs["flags"][0])
        self.assertTrue(any("EUR/USD" in e for e in out.errors))


class TestFuture(unittest.TestCase):
    INFO = {"CLF30.NYM": {"exchangeDataDelayedBy": 10},                   # expired: Yahoo gives no date any more
            "CLG30.NYM": {"expireIsoDate": "2030-01-11T00:00:00Z"},       # expires tomorrow: already rolled
            "CLH30.NYM": {"expireIsoDate": "2030-02-15T00:00:00Z", "exchangeDataDelayedBy": 10},       # in 36 days
            "CL=F": {"underlyingSymbol": "CLJ30.NYM"}}

    def data(self, name="Crude Oil Mar 30"):
        minutes = five_minutes(datetime(2030, 1, 10, 8, 0, tzinfo=PARIS), [60.0, 60.5, 61.0, 61.5, 62.0])
        days = weekdays(40) + [datetime(2030, 1, 10).date()]
        bars = daily(ramp(40, 20, 1) + [99.0], days=days)
        return {("CLH30.NYM", "1d"): quote("CLH30.NYM", bars, name),
                ("CLH30.NYM", "5m"): quote("CLH30.NYM", minutes, name)}

    def test_exact_contract_and_delayed_last_price(self):
        out, _store, client = run(self.data(), ["CL=F"], self.INFO)
        obs = observation(out, "WTI")
        self.assertEqual(obs["contract"], {"month": "2030-03", "exchange": "NYMEX", "symbol": "CLH30.NYM",
                                           "name": "NYMEX CL"})
        self.assertEqual((obs["value"], obs["data_type"], obs["unit"]), (60.5, "future_last", "$/b"))
        self.assertEqual((obs["observed_at"], obs["delay_minutes"]), ("2030-01-10T07:50:00+01:00", 10))
        self.assertEqual(obs["published_at"], "2030-01-10T08:00:00+01:00")
        self.assertNotIn(("history 1d", "CL=F"), client.asked)

    def test_change_reference_is_the_same_contract(self):
        out, _store, _client = run(self.data(), ["CL=F"], self.INFO)
        reference = observation(out, "WTI")["reference"]
        self.assertEqual((reference["value"], reference["date"], reference["data_type"]), (59.0, LAST, "settlement"))

    def test_a_contract_without_a_trade_since_the_last_close_gives_that_close(self):
        for start in (datetime(2030, 1, 8, 14, 40, tzinfo=PARIS), datetime(2030, 1, 9, 22, 55, tzinfo=PARIS)):
            data = self.data()
            data["CLH30.NYM", "5m"] = quote("CLH30.NYM", five_minutes(start, [57.0]), "Crude Oil Mar 30")
            out, _store, _client = run(data, ["CL=F"], self.INFO)
            obs = observation(out, "WTI")
            self.assertEqual((obs["value"], obs["data_type"], obs["observed_at"], obs["reference"]["value"], obs["flags"]),
                             (59.0, "settlement", "2030-01-09T17:00:00-05:00", 58.0, []))

    def test_the_series_is_that_contract(self):
        out, store, _client = run(self.data(), ["CL=F"], self.INFO)
        item = entry(out, "CLH30.NYM")
        self.assertEqual((item["instrument"], item["contract"]["symbol"], item["data_type"]),
                         ("WTI", "CLH30.NYM", "future_last"))
        self.assertEqual(series.load_ohlcv(item, store)[-1]["close"], 59.0)

    def test_the_contract_is_proved_by_an_archived_document(self):
        out, store, _client = run(self.data(), ["CL=F"], self.INFO)
        document = next(d for d in out.archive.documents if "contrats" in d["title"])
        self.assertIn("CL=F;CLH30.NYM;2030-03;NYMEX;10;2030-02-15;échéance la plus proche", store.text(document["sha256"]))
        self.assertEqual(entry(out, "CLH30.NYM")["name"], "WTI (NYMEX CL)")

    def test_without_the_exact_contract_nothing_is_collected(self):
        for infos in ({"GC=F": {"shortName": "Gold"}}, {"GC=F": {"underlyingSymbol": "???"}}, {}):
            out, _store, _client = run({}, ["GC=F", "CL=F"], infos)
            self.assertEqual(out.observations, [])
            for code in ("WTI", "Gold"):
                self.assertTrue(any(code in error for error in out.errors))

    def test_the_nearest_month_is_kept_until_two_business_days_before_it_expires(self):
        data = {}
        for symbol, name in (("CLG30.NYM", "Crude Oil Feb 30"), ("CLH30.NYM", "Crude Oil Mar 30")):
            data[(symbol, "1d")] = quote(symbol, daily(ramp(40, 20), end="2030-01-09"), name)
        infos = {"CLG30.NYM": {"expireIsoDate": "2030-01-22T00:00:00Z"}, "CLH30.NYM": {"expireIsoDate": "2030-02-20"}}
        for day, symbol in ((10, "CLG30.NYM"), (17, "CLG30.NYM"), (18, "CLH30.NYM")):
            asof = datetime(2030, 1, day, 8, tzinfo=PARIS)
            out, _store, _client = run(data, ["CL=F"], infos, asof=asof, now=asof + timedelta(minutes=5))
            self.assertEqual(observation(out, "WTI")["contract"]["symbol"], symbol, day)

    def test_an_unreadable_candidate_never_lets_a_later_month_pass(self):
        infos = {"CLG30.NYM": YahooError("délai dépassé", "failed"), "CLH30.NYM": {"expireIsoDate": "2030-02-20"}}
        out, _store, _client = run(self.data(), ["CL=F"], infos)
        self.assertIsNone(observation(out, "WTI"))
        for symbol, expiry in (("CLH30.NYM", "2030-02-16"), ("CLJ30.NYM", "2030-03-20")):
            out, _store, _client = run(self.data(), ["CL=F"], {symbol: {"expireIsoDate": expiry}})
            self.assertIsNone(observation(out, "WTI"))
            self.assertIn("échéance la plus proche illisible", out.errors[0])

    def test_business_days_before(self):
        self.assertEqual(business_days_before(date(2030, 1, 22), 2), date(2030, 1, 18))
        self.assertEqual(business_days_before(date(2030, 1, 22), 0), date(2030, 1, 22))

    def test_metals_follow_the_contract_of_yahoo(self):
        data = {("GCG30.CMX", "1d"): quote("GCG30.CMX", daily(ramp(40, 2000)), "Gold Feb 30")}
        infos = {"GC=F": {"underlyingSymbol": "GCG30.CMX", "exchangeDataDelayedBy": 10}}
        out, _store, client = run(data, ["GC=F"], infos)
        self.assertEqual(observation(out, "Gold")["contract"]["name"], "COMEX GC")
        self.assertNotIn(("info", "GCG30.CMX"), client.asked)

    def test_without_a_named_contract_the_most_traded_is_shown(self):
        """On Monday mornings Yahoo names none: « GC.CMX »."""
        def shown(january, february, april):
            infos = {"GC=F": {"underlyingSymbol": "GC.CMX"}, "GCF30.CMX": {"expireIsoDate": "2030-01-29"} | january,
                     "GCG30.CMX": {"expireIsoDate": "2030-02-26", "exchangeDataDelayedBy": 10} | february,
                     "GCJ30.CMX": {"expireIsoDate": "2030-04-26"} | april, "GCK30.CMX": {"volume": 10 ** 9}}
            data = {(symbol, "1d"): quote(symbol, daily(ramp(40, 2000)), name) for symbol, name in
                    (("GCF30.CMX", "Gold Jan 30"), ("GCG30.CMX", "Gold Feb 30"), ("GCJ30.CMX", "Gold Apr 30"))}
            return run(data, ["GC=F"], infos)

        out, store, _client = shown({"volume": 900}, {"volume": 90000, "openInterest": 2}, {"volume": 5000, "openInterest": 9})
        self.assertEqual(observation(out, "Gold")["contract"]["symbol"], "GCG30.CMX")
        document = next(d for d in out.archive.documents if "contrats" in d["title"])
        self.assertIn("GC=F;GCG30.CMX;2030-02;COMEX;10;2030-02-26;contrat le plus échangé", store.text(document["sha256"]))
        out, _store, _client = shown({"openInterest": 1}, {"openInterest": 2}, {"openInterest": 9})
        self.assertEqual(observation(out, "Gold")["contract"]["symbol"], "GCJ30.CMX")

    def test_without_a_named_contract_an_unreadable_candidate_gives_nothing(self):
        infos = {"GC=F": {"underlyingSymbol": "GC.CMX"}, "GCF30.CMX": {"expireIsoDate": "2030-01-29", "volume": 900},
                 "GCG30.CMX": YahooError("délai dépassé", "failed")}
        data = {("GCF30.CMX", "1d"): quote("GCF30.CMX", daily(ramp(40, 2000)), "Gold Jan 30")}
        out, _store, _client = run(data, ["GC=F"], infos)
        self.assertIsNone(observation(out, "Gold"))
        self.assertIn("délai dépassé", out.errors[0])

    def test_a_name_of_another_month_is_rejected(self):
        out, _store, _client = run(self.data("Crude Oil Apr 30"), ["CL=F"], self.INFO)
        self.assertIsNone(observation(out, "WTI"))
        self.assertTrue(any("échéance" in error for error in out.errors))

    def test_contract_of(self):
        self.assertEqual(contract_of("GCG27.CMX"), {"month": "2027-02", "exchange": "COMEX", "symbol": "GCG27.CMX",
                                                    "name": "COMEX GC"})
        self.assertEqual(contract_of("RTYZ26.CME")["month"], "2026-12")
        for bad in ("CLA30.NYM", "CL=F", "CLH30", None, "CLH30.XXX"):
            self.assertIsNone(contract_of(bad))

    def test_an_index_future_of_the_morning_band(self):
        minutes = five_minutes(datetime(2030, 1, 10, 7, 45, tzinfo=PARIS), [5000.0])
        data = {("ESH30.CME", "1d"): quote("ESH30.CME", daily(ramp(30, 4900, 2)), "E-Mini S&P 500 Mar 30"),
                ("ESH30.CME", "5m"): quote("ESH30.CME", minutes, "E-Mini S&P 500 Mar 30")}
        infos = {"ES=F": {"underlyingSymbol": "ESH30.CME", "exchangeDataDelayedBy": 10}}
        out, _store, _client = run(data, ["ES=F"], infos)
        obs = observation(out, "ES=F")
        self.assertEqual((obs["value"], obs["observed_at"]), (5000.0, "2030-01-10T07:50:00+01:00"))
        self.assertEqual((obs["reference"]["value"], obs["contract"]["month"]), (4958.0, "2030-03"))


class TestSpotIndex(unittest.TestCase):
    def test_the_dollar_index_is_read_in_five_minutes(self):
        minutes = five_minutes(datetime(2030, 1, 10, 7, 55, tzinfo=PARIS), [104.1, 104.2, 104.3])
        data = {("DX-Y.NYB", "1d"): quote("DX-Y.NYB", daily(ramp(30, 90, 0.5)), "ICE US Dollar Index",
                                          long_name="US Dollar Index"),
                ("DX-Y.NYB", "5m"): quote("DX-Y.NYB", minutes, "ICE US Dollar Index", long_name="US Dollar Index")}
        out, _store, _client = run(data, ["DX-Y.NYB"])
        obs = observation(out, "DXY")
        self.assertEqual((obs["value"], obs["data_type"], obs["observed_at"]),
                         (104.1, "spot", "2030-01-10T07:50:00+01:00"))
        self.assertEqual(obs["reference"]["data_type"], "close")


class TestLastBar(unittest.TestCase):
    def bars(self, *starts):
        return tuple(Bar(datetime(2030, 1, 10, h, m, tzinfo=PARIS), 1, 1, 1, h + m / 100, None, 1) for h, m in starts)

    def chosen(self, bars, asof=ASOF, now=NOW, delay=0, grace=60):
        found = last_bar(bars, asof, now, timedelta(minutes=delay), timedelta(minutes=5), timedelta(seconds=grace))
        return found[0].strftime("%H:%M") if found else None

    def test_a_bar_counts_once_ended(self):
        self.assertEqual(self.chosen(self.bars((7, 50), (7, 55), (8, 0))), "08:00")
        self.assertEqual(self.chosen(self.bars((7, 50), (7, 56))), "07:55")

    def test_a_delayed_feed_is_known_later(self):
        """10 minutes late: at 8:00 the world has seen the market of 7:50."""
        self.assertEqual(self.chosen(self.bars((7, 40), (7, 45), (7, 50), (7, 55)), delay=10), "07:50")

    def test_a_bar_just_ended_may_still_change(self):
        now = datetime(2030, 1, 10, 8, 0, 5, tzinfo=PARIS)
        self.assertEqual(self.chosen(self.bars((7, 45), (7, 50), (7, 55)), now=now), "07:55")

    def test_bars_without_price_are_skipped(self):
        empty = Bar(datetime(2030, 1, 10, 7, 55, tzinfo=PARIS), None, None, None, None)
        self.assertEqual(self.chosen(self.bars((7, 50)) + (empty,)), "07:55")
        self.assertIsNone(self.chosen((empty,)))
        self.assertIsNone(self.chosen(()))


class TestRejections(unittest.TestCase):
    def test_a_currency_yahoo_does_not_give_is_noted(self):
        """The Euro Stoxx 50 around a public holiday."""
        data = {("^GSPC", "1d"): quote("^GSPC", daily(ramp(30, 5000)), "S&P 500", None)}
        out, store, _client = run(data, ["^GSPC"])
        self.assertEqual(observation(out, "S&P 500")["value"], 5029.0)
        self.assertIn("S&P 500 (^GSPC) : devise non donnée par Yahoo, USD attendue", out.notes)
        self.assertNotIn("None", store.text(entry(out, "^GSPC")["document"]))

    def test_a_reused_symbol_gives_nothing(self):
        out, _store, _client = run({("^GSPC", "1d"): quote("^GSPC", daily(ramp(30, 5000)), "Autre indice")}, ["^GSPC"])
        self.assertEqual((out.observations, out.series), ([], []))
        self.assertIn("S&P 500 (^GSPC) : nom inattendu", out.errors[0])

    def test_wrong_currency_zone_or_level(self):
        for options, word in (({"currency": "EUR"}, "devise"), ({"tz": "Europe/Paris"}, "fuseau")):
            data = {("^GSPC", "1d"): quote("^GSPC", daily(ramp(30, 5000)), "S&P 500", **options)}
            self.assertIn(word, run(data, ["^GSPC"])[0].errors[0])
        data = {("^GSPC", "1d"): quote("^GSPC", daily(ramp(30, 5)), "S&P 500")}
        self.assertIn("unité", run(data, ["^GSPC"])[0].errors[0])

    def test_incoherent_closes_reject_the_series(self):
        bars = tuple(Bar(b.start, 100, 101, 99, 150, 150, 1) for b in daily(ramp(30, 5000)))
        data = {("^GSPC", "1d"): quote("^GSPC", tuple(Bar(b.start, 5000, 5001, 4999, 6000, 6000, 1) for b in bars),
                                       "S&P 500")}
        out, _store, _client = run(data, ["^GSPC"])
        self.assertIn("hors de l'intervalle du jour", out.errors[0])

    def test_a_missing_ticker_does_not_stop_the_others(self):
        out, _store, _client = run(index("^FCHI", ramp(30, 8000), "Europe/Paris", "EUR"), ["^GSPC", "^FCHI"])
        self.assertIsNotNone(observation(out, "CAC 40"))
        self.assertIn("S&P 500 (^GSPC)", out.errors[0])

    def test_an_optional_instrument_fails_as_a_note(self):
        data = {("000300.SS", "1d"): quote("000300.SS", daily([4000], "Asia/Shanghai", end="2030-01-09"), "CSI 300 Index",
                                           "CNY", "Asia/Shanghai")}
        out, _store, _client = run(data, ["000300.SS"])
        self.assertEqual((out.errors, out.observations), ([], []))
        self.assertIn("CSI 300 (000300.SS) : historique insuffisant (1 séance", out.notes[0])


class TestFlags(unittest.TestCase):
    def test_a_huge_move_is_kept_flagged_and_cross_checked(self):
        data = index("^GSPC", ramp(29, 5000, 0) + [6000.0]) | index("SPY", ramp(29, 500, 0) + [598.0])
        data[("SPY", "1d")] = quote("SPY", daily(ramp(29, 500, 0) + [598.0]), NAMES["SPY"])
        out, _store, _client = run(data, ["^GSPC"])
        obs = observation(out, "S&P 500")
        self.assertEqual(obs["value"], 6000.0)
        self.assertIn("+20,00 %", obs["flags"][0])
        self.assertIn("recoupement SPY +19,60 % : concordant", obs["flags"][0])
        self.assertTrue(any("S&P 500" in note for note in out.notes))

    def test_a_huge_move_in_the_past_is_a_note_only(self):
        out, _store, _client = run(index("^GSPC", ramp(15, 5000, 0) + ramp(15, 6000, 0)), ["^GSPC"])
        self.assertEqual(observation(out, "S&P 500")["flags"], [])
        self.assertTrue(any("variation" in note and "+20,00 %" in note for note in out.notes))

    def test_dropped_prices_are_noted(self):
        bars = list(daily(ramp(30, 5000)))
        bars[10] = Bar(bars[10].start, 0, 0, 0, 0, 0, 0)
        out, _store, _client = run({("^GSPC", "1d"): quote("^GSPC", bars, "S&P 500")}, ["^GSPC"])
        self.assertTrue(any("sans prix" in note for note in out.notes))

    def test_a_stale_series_is_flagged_and_logged_as_such(self):
        out, _store, _client = run(index("^GSPC", ramp(30, 5000), end="2030-01-03"), ["^GSPC"])
        self.assertIn("jours ouvrés", observation(out, "S&P 500")["flags"][0])
        self.assertEqual(out.stale, {"^GSPC"})

    def test_a_session_missing_while_the_exchange_was_open_is_flagged(self):
        days = [d for d in weekdays(30) if d.isoformat() != LAST]
        data = index("^FCHI", ramp(30, 8000), "Europe/Paris", "EUR")
        data[("^STOXX50E", "1d")] = quote("^STOXX50E", daily(ramp(29, 6000), "Europe/Zurich", days=days),
                                          "EURO STOXX 50 I", "EUR", "Europe/Zurich")
        out, _store, _client = run(data, ["^FCHI", "^STOXX50E"])
        obs = observation(out, "Euro Stoxx 50")
        self.assertEqual(obs["observed_at"][:10], "2030-01-08")
        self.assertIn("09/01/2030", obs["flags"][0])
        self.assertIn("place ouverte", obs["flags"][0])
        self.assertEqual(observation(out, "CAC 40")["flags"], [])


class TestCredit(unittest.TestCase):
    def test_a_credit_fund_of_the_table_is_its_last_close(self):
        data = {("HYG", "1d"): quote("HYG", daily(ramp(30, 70, 0.1)), "iShares iBoxx $ High Yield Corp")}
        out, _store, _client = run(data, ["HYG"])
        obs = observation(out, "HYG")
        self.assertEqual((obs["value"], obs["unit"], obs["data_type"]), (72.9, "$", "close"))
        self.assertEqual(entry(out, "HYG")["unit"], "$")


class TestSectors(unittest.TestCase):
    def test_sector_entry(self):
        data = {("XLK", "1d"): quote("XLK", daily(ramp(30, 200)), "Technology Select Sector SPDR")}
        out, _store, _client = run(data, ["XLK"])
        item = entry(out, "XLK")
        self.assertEqual((item["role"], item["instrument"], item["sector"], item["benchmark"], item["name"]),
                         ("sector_us", None, "Technology", "SPY", "Technologie"))
        self.assertEqual(out.observations, [])


class TestErrors(unittest.TestCase):
    def test_a_rate_limit_is_reported(self):
        client = FakeClient({("^GSPC", "1d"): YahooError("limite de débit de Yahoo", "blocked")})
        out, _store, _client = run({}, ["^GSPC"], client=client)
        self.assertIn("limite de débit", out.errors[0])


if __name__ == "__main__":
    unittest.main()
