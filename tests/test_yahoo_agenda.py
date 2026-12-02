"""Economic calendar, earnings and press titles: point in time, figures, labels. All data is fictitious."""
import unittest
from datetime import datetime, timedelta
from unittest import mock

from market_intelligence.fmt import PARIS
from market_intelligence.yahoo import agenda, news
from market_intelligence.yahoo.client import YahooError
from market_intelligence.yahoo.documents import Archive
from test_yahoo_fakes import ASOF, NOW, FakeClient, MemoryStore, cfg, utc


def event(name, region="US", at=None, period="Dec", **figures):
    return {"event": name, "region": region, "time": at or utc(2030, 1, 9, 13, 30), "period": period, "actual": None,
            "expected": None, "last": None, "revised": None} | figures


def company(ticker, day, cap=3e11, timing="AMC", name=None, hour=21):
    return {"ticker": ticker, "company": name or ticker + " Fictive Corp", "marketcap": cap,
            "start": utc(2030, 1, day, hour), "timing": timing, "eps_estimate": 1.25, "eps_reported": None,
            "surprise_pct": None}


def run(events=(), earnings=(), **options):
    store, configuration = MemoryStore(), cfg()
    configuration["yahoo"]["calendar"].update(options)
    archive = Archive(store, "YAHOO", "yahoo", "x")
    client = FakeClient(events=events if isinstance(events, YahooError) else list(events),
                        earnings=earnings if isinstance(earnings, YahooError) else list(earnings))
    return agenda.collect(configuration, client, archive, ASOF, lambda: NOW), store, archive


def entries(out, kind="economic"):
    return [e for e in out.calendar if e["kind"] == kind]


class TestEconomic(unittest.TestCase):
    def test_a_published_figure(self):
        out, store, _archive = run([event("CPI YY, NSA", actual=3.1, last=2.9, revised=None)])
        found = entries(out)[0]
        expected = {"kind": "economic", "title": "CPI YY, NSA", "label": "Inflation (CPI), variation annuelle",
                    "zone": "États-Unis", "region": "US", "event_id": "US-CPI-YOY|2029-12|2030-01-09", "period": "2029-12",
                    "unit": "%", "decimals": 1, "importance": "high", "actual": 3.1, "expected": None, "previous": 2.9,
                    "revised": None, "start": "2030-01-09T14:30:00+01:00", "time_verified": True,
                    "publisher": "Yahoo Finance", "collector": "yahoo", "lang": "en",
                    "url": "https://finance.yahoo.com/calendar/economic/"}
        self.assertEqual({k: found.get(k) for k in expected}, expected)
        self.assertNotIn("date", found)
        self.assertIn(found["extract"] + "\n", store.text(found["document"]))
        self.assertIn(found["title"], found["extract"])
        self.assertIn("2030-01-09", found["extract"])

    def test_previous_is_as_first_published_and_revised_is_what_it_became(self):
        """Checked on real rows: « Last » does not move when the release brings a figure in « Revised »."""
        found = entries(run([event("Retail Sales MM", actual=0.5, last=-0.2, revised=-0.6)])[0])[0]
        self.assertEqual((found["previous"], found["revised"]), (-0.2, -0.6))
        found = entries(run([event("Retail Sales MM", actual=0.5, last=-0.6, revised=-0.6)])[0])[0]
        self.assertEqual((found["previous"], found["revised"]), (-0.6, None))

    def test_nothing_published_after_the_cutoff(self):
        """The realised figure and the revision of the previous one come out together, after the cutoff."""
        late = event("CPI YY, NSA", at=utc(2030, 1, 10, 8, 30), actual=3.1, expected=3.0, last=2.9, revised=2.7)
        out, store, _archive = run([late])
        found = entries(out)[0]
        self.assertEqual((found["actual"], found["expected"], found["previous"], found["revised"]), (None, 3.0, 2.9, None))
        text = store.text(found["document"])
        self.assertNotIn(";3.1;", text)
        self.assertNotIn(";2.7;", text)
        self.assertIn("# retirees;1 publication(s) postérieure(s) à l'arrêt, sans leurs valeurs\n", text)

    def test_a_figure_at_the_cutoff_is_not_known(self):
        found = entries(run([event("CPI YY, NSA", at=utc(2030, 1, 10, 7, 0), actual=3.1, revised=2.7)])[0])[0]
        self.assertEqual((found["actual"], found["revised"]), (None, None))
        found = entries(run([event("CPI YY, NSA", at=utc(2030, 1, 10, 6, 59), actual=3.1)])[0])[0]
        self.assertEqual(found["actual"], 3.1)

    def test_midnight_is_an_unknown_time(self):
        """Yahoo writes 00:00 UTC for « some time that day »: a date, no figure of the day itself."""
        out, _store, _archive = run([event("Exports YY", "CN", utc(2030, 1, 10), actual=5.0, last=4.0),
                                     event("CPI YY", "CN", utc(2030, 1, 9), actual=0.5, last=0.4)])
        today, before = sorted(entries(out), key=lambda e: e["date"], reverse=True)
        self.assertEqual((today["date"], today["time_verified"], today["actual"]), ("2030-01-10", False, None))
        self.assertEqual((before["date"], before["actual"]), ("2030-01-09", 0.5))
        self.assertNotIn("start", today)

    def test_an_event_repeated_day_after_day_is_one_entry(self):
        out, _store, _archive = run([event("Trade Balance USD", "CN", utc(2030, 1, day)) for day in (14, 12, 13)])
        found = entries(out)
        self.assertEqual([(e["date"], e.get("date_end")) for e in found], [("2030-01-12", "2030-01-14")])

    def test_flash_and_final_of_one_month_are_two_events(self):
        found = entries(run([event("HCOB Comp Final PMI", "EU", utc(2030, 1, 15, 9), "Jan", last=51.4),
                             event("HCOB Comp Flash PMI *", "EU", utc(2030, 1, 9, 9), "Jan", actual=51.4)])[0])
        self.assertEqual([(e["event_id"], e["actual"]) for e in found],
                         [("EZ-PMI|2030-01|2030-01-09", 51.4), ("EZ-PMI|2030-01|2030-01-15", None)])

    def test_a_zero_is_a_figure_for_a_change_and_a_hole_for_a_level(self):
        found = {e["title"]: e for e in entries(run([event("CPI MM, SA", actual=0.0, last=0.0),
                                                     event("U Mich Sentiment Final", actual=0.0, last=0.0)])[0])}
        self.assertEqual((found["CPI MM, SA"]["actual"], found["CPI MM, SA"]["previous"]), (0.0, 0.0))
        self.assertEqual((found["U Mich Sentiment Final"]["actual"], found["U Mich Sentiment Final"]["previous"]),
                         (None, None))

    def test_marks_of_the_source_do_not_prevent_the_mapping(self):
        found = entries(run([event("HICP Flash YY *", "EU", actual=2.0)])[0])[0]
        self.assertEqual((found["label"], found["zone"], found["title"]),
                         ("Inflation (IPCH), estimation rapide, variation annuelle", "Zone euro", "HICP Flash YY *"))

    def test_only_the_indicators_of_the_table_are_kept(self):
        out, store, archive = run([event("Redbook YY *", actual=5.0), event("CPI YY, NSA"), event("CPI YY, NSA", "BR")])
        self.assertEqual([e["title"] for e in entries(out)], ["CPI YY, NSA"])
        text = store.text(archive.documents[0]["sha256"])
        self.assertIn("Redbook YY", text)                        # archived, so that the table can grow
        self.assertNotIn(";BR;", text)

    def test_periods(self):
        for text, at, period in (("Nov", utc(2030, 1, 9), "2029-11"), ("Jan", utc(2030, 1, 9), "2030-01"),
                                 ("Dec", utc(2030, 1, 9), "2029-12"), ("Q4", utc(2030, 1, 9), "2029-Q4"),
                                 ("Q1", utc(2030, 4, 9), "2030-Q1"), ("Dec", utc(2029, 11, 29), "2029-12"),
                                 ("N/A", utc(2030, 1, 9), None), (None, utc(2030, 1, 9), None)):
            self.assertEqual(agenda.period_of(text, at.date()), period, text)

    def test_a_weekly_figure_has_no_period(self):
        found = entries(run([event("Initial Jobless Clm *", period=None, actual=201.0)])[0])[0]
        self.assertEqual((found["period"], found["event_id"]), (None, "US-CLAIMS|2030-01-09"))

    def test_a_duplicate_line_is_kept_once(self):
        self.assertEqual(len(entries(run([event("CPI YY, NSA"), event("CPI YY, NSA")])[0])), 1)

    def test_a_failed_call_is_an_error_and_the_rest_goes_on(self):
        out, _store, _archive = run(YahooError("limite de débit de Yahoo", "blocked"), [company("FIC", 11)])
        self.assertEqual((entries(out), len(entries(out, "earnings"))), ([], 1))
        self.assertIn("calendrier économique : limite de débit", out.errors[0])

    def test_absence_of_consensus_is_said(self):
        out, _store, _archive = run([event("CPI YY, NSA", actual=3.1)])
        self.assertTrue(any("consensus absent" in note for note in out.notes))


class TestEarnings(unittest.TestCase):
    def test_a_result_to_come(self):
        out, store, _archive = run(earnings=[company("FIC", 11)])
        found = entries(out, "earnings")[0]
        expected = {"kind": "earnings", "title": "Résultats : FIC Fictive Corp (FIC)", "ticker": "FIC",
                    "name": "FIC Fictive Corp", "date": "2030-01-11", "time_verified": False, "timing": "AMC",
                    "eps_estimate": 1.25, "marketcap_usd": 3e11, "importance": "low", "zone": "États-Unis",
                    "url": "https://finance.yahoo.com/calendar/earnings/"}
        self.assertEqual({k: found.get(k) for k in expected}, expected)
        self.assertIn(found["extract"] + "\n", store.text(found["document"]))
        self.assertIn(found["title"], found["extract"])

    def test_the_date_is_the_one_of_new_york(self):
        """21:00 in New York on the 10th is already the 11th in Paris."""
        found = entries(run(earnings=[company("FIC", 11, hour=1)])[0], "earnings")[0]
        self.assertEqual(found["date"], "2030-01-10")

    def test_next_sessions_only_largest_first(self):
        rows = [company("OLD", 9), company("LATE", 25), company("BIG", 14, 9e11), company("SML", 14, 3e10)]
        out, _store, _archive = run(earnings=rows, earnings_max=1)
        self.assertEqual([e["ticker"] for e in entries(out, "earnings")], ["BIG"])

    def test_placeholder_times_are_not_times(self):
        rows = [company("AAA", 11, timing="TNS"), company("BBB", 11, timing="BMO")]
        found = {e["ticker"]: e for e in entries(run(earnings=rows)[0], "earnings")}
        self.assertEqual((found["AAA"]["timing"], found["BBB"]["timing"]), (None, "BMO"))

    def test_one_line_per_company(self):
        rows = [company("FIC-A", 11, 2e11, name="Fictive Corp"), company("FIC-B", 11, 3e11, name="Fictive Corp")]
        self.assertEqual([e["ticker"] for e in entries(run(earnings=rows)[0], "earnings")], ["FIC-B"])

    def test_a_name_that_looks_like_advice_is_replaced_by_the_ticker(self):
        guard = mock.patch.object(agenda, "find_advice", lambda text: "interdit" if "Interdite" in text else None)
        with guard:
            found = entries(run(earnings=[company("FIC", 11, name="Société Interdite")])[0], "earnings")[0]
        self.assertEqual((found["title"], found["name"]), ("Résultats : FIC", "FIC"))


def article(title="Titre fictif", provider="Reuters", at=None, url="https://example.org/a", updated=None):
    at = at or utc(2030, 1, 10, 5)
    return {"title": title, "provider": provider, "type": "STORY", "url": url, "published_at": at,
            "updated_at": updated or at}


def titles(rows, **options):
    store, configuration = MemoryStore(), cfg()
    configuration["yahoo"]["news"].update({"tickers": ["^GSPC"]} | options)
    archive = Archive(store, "YAHOO", "yahoo", "x")
    client = FakeClient(news={"^GSPC": rows} if not isinstance(rows, dict) else rows)
    return news.collect(configuration, client, archive, ASOF, lambda: NOW), store, archive


class TestNews(unittest.TestCase):
    def test_a_title_is_a_lead(self):
        out, store, archive = titles([article("Titre ; avec « S&P 500 »")])
        found = out.headlines[0]
        expected = {"title": "Titre ; avec « S&P 500 »", "publisher": "Reuters", "lang": "en",
                    "published_at": "2030-01-10T06:00:00+01:00", "published_precision": "exact",
                    "url": "https://example.org/a", "collector": "yahoo", "kind": "lead"}
        self.assertEqual({k: found.get(k) for k in expected}, expected)
        self.assertIn(found["title"], found["extract"])
        self.assertIn(found["extract"] + "\n", store.text(found["document"]))
        self.assertEqual(archive.documents[0]["kind"], "aggregator")

    def test_nothing_after_the_cutoff_nor_too_old(self):
        rows = [article("trop tard", at=utc(2030, 1, 10, 7, 1), url="https://example.org/1"),
                article("mis à jour trop tard", updated=utc(2030, 1, 10, 9), url="https://example.org/2"),
                article("vieux", at=utc(2030, 1, 7), url="https://example.org/3"),
                article("sans date", url="https://example.org/4") | {"published_at": None}]
        out, store, archive = titles(rows)
        self.assertEqual((out.headlines, archive.documents), ([], []))

    def test_live_pages_change_their_title_afterwards(self):
        out, _store, _archive = titles([article(url="https://example.org/markets/live/a")])
        self.assertEqual(out.headlines, [])

    def test_providers_of_the_configuration_only(self):
        rows = [article("a", "Blog inconnu", url="https://example.org/1"), article("b", url="https://example.org/2")]
        self.assertEqual([h["title"] for h in titles(rows)[0].headlines], ["b"])
        self.assertEqual(len(titles(rows, providers=[])[0].headlines), 2)

    def test_https_and_once_each_newest_first(self):
        rows = [article("a", url="https://example.org/1", at=utc(2030, 1, 10, 4)),
                article("a", url="https://example.org/1", at=utc(2030, 1, 10, 4)),
                article("b", url="https://example.org/2"), article("c", url="http://example.org/3")]
        self.assertEqual([h["title"] for h in titles(rows)[0].headlines], ["b", "a"])

    def test_at_most_max_items(self):
        rows = [article(str(n), url="https://example.org/" + str(n)) for n in range(9)]
        self.assertEqual(len(titles(rows, max_items=4)[0].headlines), 4)

    def test_a_failed_ticker_does_not_stop_the_others(self):
        out, _store, _archive = titles({"^GSPC": YahooError("x", "failed"), "CL=F": [article()]},
                                       tickers=["^GSPC", "CL=F"])
        self.assertEqual((len(out.headlines), len(out.errors)), (1, 1))


class TestWindow(unittest.TestCase):
    def test_dates_asked_to_yahoo(self):
        first, last = agenda.window(ASOF, {"days_back": 4, "days_ahead": 10})
        self.assertEqual((first, last), ("2030-01-06", "2030-01-21"))

    def test_next_sessions(self):
        days = agenda.next_sessions(datetime(2030, 1, 10, 8, tzinfo=PARIS), 5)
        self.assertEqual([d.isoformat() for d in days],
                         ["2030-01-10", "2030-01-11", "2030-01-14", "2030-01-15", "2030-01-16"])
        self.assertTrue(all(b - a <= timedelta(days=3) for a, b in zip(days, days[1:])))


if __name__ == "__main__":
    unittest.main()
