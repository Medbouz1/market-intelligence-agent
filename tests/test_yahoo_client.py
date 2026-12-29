"""yfinance wrapper: plain rows, retries, budget, log. A fake module, no network, no pandas."""
import builtins
import math
import threading
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

from market_intelligence.provenance import LOG_STATUSES
from market_intelligence.yahoo import client as module
from market_intelligence.yahoo.client import Bar, YahooClient, YahooError, _with_last_close
from test_yahoo_fakes import NOW

NEW_YORK = ZoneInfo("America/New_York")
SETTINGS = {"max_workers": 3, "min_interval_s": 0, "timeout_s": 7, "retries": 2, "backoff_s": 2, "budget_s": 100,
            "cache_dir": ""}


class Frame:
    """The two things the wrapper reads of a DataFrame."""

    def __init__(self, columns, rows):
        self.columns, self.rows = columns, rows

    def __len__(self):
        return len(self.rows)

    def to_dict(self, orient):
        assert orient == "split"
        return {"columns": self.columns, "index": [r[0] for r in self.rows], "data": [list(r[1:]) for r in self.rows]}


class Stamp:
    """A pandas timestamp: converted by ``to_pydatetime``."""

    def __init__(self, moment):
        self.moment = moment

    def to_pydatetime(self):
        return self.moment


class YFRateLimitError(Exception):
    pass


class YFPricesMissingError(Exception):
    pass


class HTTPError(Exception):
    pass


COLUMNS = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
DAY = datetime(2030, 1, 9, tzinfo=NEW_YORK)
META = {"currency": "USD", "shortName": "Fictif 500", "longName": "Indice Fictif 500", "exchangeName": "FIC",
        "exchangeTimezoneName": "America/New_York", "regularMarketTime": Stamp(datetime(2030, 1, 9, 16, 5, tzinfo=NEW_YORK))}


def price_frame(rows=None):
    return Frame(COLUMNS, rows or [(Stamp(DAY), 1.0, 2.0, 0.5, 1.5, 1.25, 10), (Stamp(DAY + timedelta(days=1)), math.nan,
                                   math.nan, math.nan, math.nan, math.nan, math.nan)])


class Clock:
    """A clock that only moves when one sleeps."""

    def __init__(self):
        self.now, self.slept, self.lock = 0.0, [], threading.Lock()

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        with self.lock:
            self.slept.append(seconds)
            self.now += seconds


class Library(SimpleNamespace):
    """A fake yfinance module; ``answers`` maps a ticker to a frame, an exception or a list of them."""

    def __init__(self, answers=None, **extra):
        self.asked = []
        config = SimpleNamespace(debug=SimpleNamespace(hide_exceptions=True))
        super().__init__(__version__="9.9", config=config, answers=answers or {}, **extra)
        library = self

        class Ticker:
            def __init__(self, ticker):
                self.ticker, self.history_metadata, self.info = ticker, META, library.infos.get(ticker)

            def history(self, **options):
                library.asked.append((self.ticker, options))
                answer = library.answers[self.ticker]
                if isinstance(answer, list):
                    answer = answer.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return answer

            def get_news(self, count):
                return library.articles[:count]

        class Search:
            def __init__(self, query, **options):
                library.asked.append((query, options))
                self.news = library.found

        class YfData:
            def get(self, **options):
                library.asked.append(options)
                return SimpleNamespace(json=lambda: {"news": library.found})
        self.Ticker, self.Search, self.data = Ticker, Search, SimpleNamespace(YfData=YfData)

    infos, articles, found = {}, [], []


def client(library, clock=None, **settings):
    clock = clock or Clock()
    return YahooClient(SETTINGS | settings, module=library, sleep=clock.sleep, clock=clock, now=lambda: NOW)


class TestHistory(unittest.TestCase):
    def test_plain_rows_and_identity(self):
        library = Library({"^F": price_frame()})
        quote = client(library).history("^F", period="2y", interval="1d")
        bar = quote.bars[0]
        self.assertEqual((bar.start, bar.open, bar.close, bar.adj_close, bar.volume), (DAY, 1.0, 1.5, 1.25, 10))
        self.assertEqual((quote.currency, quote.short_name, quote.long_name, quote.timezone, quote.exchange),
                         ("USD", "Fictif 500", "Indice Fictif 500", "America/New_York", "FIC"))
        self.assertEqual(quote.market_time, datetime(2030, 1, 9, 16, 5, tzinfo=NEW_YORK))
        self.assertEqual(quote.retrieved_at, NOW)

    def test_the_empty_close_of_a_share_takes_the_last_price_of_that_day(self):
        bars = (Bar(DAY - timedelta(days=1), 1.0, 1.0, 1.0, 1.0), Bar(DAY, None, None, None, None))
        meta = {"instrumentType": "EQUITY", "regularMarketPrice": 395.45}
        closed = DAY.replace(hour=16)
        self.assertEqual([(b.close, b.volume) for b in _with_last_close(bars, meta, closed)], [(1.0, None), (395.45, None)])
        for other, at in ((meta, closed + timedelta(days=1)), (meta, None), (meta | {"instrumentType": "FUTURE"}, closed),
                          (meta | {"regularMarketPrice": None}, closed)):
            self.assertIs(_with_last_close(bars, other, at), bars)
        self.assertEqual(_with_last_close(bars[:1], meta, closed), bars[:1])        # a known close is never replaced

    def test_missing_figures_are_none(self):
        bar = client(Library({"^F": price_frame()})).history("^F").bars[1]
        self.assertEqual((bar.open, bar.close, bar.volume), (None, None, None))

    def test_prices_are_asked_unadjusted_with_a_timeout(self):
        library = Library({"^F": price_frame()})
        client(library).history("^F", period="5d", interval="5m", prepost=True)
        self.assertEqual(library.asked, [("^F", {"period": "5d", "interval": "5m", "prepost": True,
                                                 "auto_adjust": False, "actions": False, "timeout": 7})])
        self.assertIs(library.config.debug.hide_exceptions, False)

    def test_an_empty_frame_is_not_found(self):
        with self.assertRaisesRegex(YahooError, "aucune ligne") as caught:
            client(Library({"^F": Frame(COLUMNS, [])})).history("^F")
        self.assertEqual(caught.exception.status, "not_found")

    def test_naive_times_are_refused(self):
        with self.assertRaisesRegex(YahooError, "fuseau"):
            client(Library({"^F": price_frame([(Stamp(datetime(2030, 1, 9)), 1, 1, 1, 1, 1, 1)])})).history("^F")


class TestRetries(unittest.TestCase):
    def test_rate_limit_is_retried_after_a_growing_pause(self):
        clock = Clock()
        library = Library({"^F": [YFRateLimitError("Too Many Requests"), YFRateLimitError("again"), price_frame()]})
        self.assertEqual(len(client(library, clock).history("^F").bars), 2)
        self.assertEqual(clock.slept, [2, 6])

    def test_rate_limit_that_lasts_is_blocked(self):
        subject = client(Library({"^F": [YFRateLimitError("x")] * 3}))
        with self.assertRaises(YahooError) as caught:
            subject.history("^F")
        self.assertEqual(caught.exception.status, "blocked")
        self.assertEqual(subject.rate_limited, 3)

    def test_a_missing_ticker_is_not_retried(self):
        for error in (YFPricesMissingError("$^F: no price data"), HTTPError("HTTP Error 404: ")):
            library = Library({"^F": [error]})
            with self.assertRaises(YahooError) as caught:
                client(library).history("^F")
            self.assertEqual((caught.exception.status, len(library.asked)), ("not_found", 1))

    def test_another_error_is_retried_then_failed(self):
        library = Library({"^F": [OSError("réseau"), OSError("réseau"), OSError("réseau")]})
        with self.assertRaisesRegex(YahooError, "OSError") as caught:
            client(library).history("^F")
        self.assertEqual((caught.exception.status, len(library.asked)), ("failed", 3))

    def test_budget(self):
        clock = Clock()
        subject = client(Library({"^F": price_frame()}), clock, budget_s=10)
        clock.now = 11
        with self.assertRaisesRegex(YahooError, "budget de temps"):
            subject.history("^F")
        self.assertEqual(subject.calls[-1].status, "failed")

    def test_no_retry_beyond_the_budget(self):
        clock = Clock()
        library = Library({"^F": [YFRateLimitError("x")] * 3})
        with self.assertRaisesRegex(YahooError, "budget de temps"):
            client(library, clock, budget_s=5, backoff_s=20).history("^F")
        self.assertEqual(len(library.asked), 1)
        self.assertLess(clock.now, 10)

    def test_starts_are_spaced(self):
        clock = Clock()
        subject = client(Library({"^F": price_frame()}), clock, min_interval_s=0.5)
        for _n in range(3):
            subject.history("^F")
        self.assertEqual(clock.slept, [0.5, 0.5])


class TestLog(unittest.TestCase):
    def test_every_call_is_logged_with_its_outcome(self):
        library = Library({"^F": price_frame(), "^G": [YFPricesMissingError("rien")],
                           "^H": [OSError("x"), price_frame()]})
        subject = client(library)
        subject.history("^F", interval="1d")
        for ticker in ("^G", "^H"):
            try:
                subject.history(ticker)
            except YahooError:
                pass
        self.assertEqual([(c.kind, c.ticker, c.status, c.rows) for c in subject.calls],
                         [("history 1d", "^F", "ok", 2), ("history 1d", "^G", "not_found", 0),
                          ("history 1d", "^H", "ok", 2)])
        self.assertIn("2 essais", subject.calls[2].note)
        self.assertTrue(all(c.status in LOG_STATUSES and c.at == NOW for c in subject.calls))


class TestMap(unittest.TestCase):
    def test_results_in_order_and_errors_isolated(self):
        library = Library({"^F": price_frame(), "^G": [YFPricesMissingError("rien")]})
        subject = client(library)
        out = subject.map(subject.history, ["^F", "^G", "^F"])
        self.assertEqual([type(o).__name__ for o in out], ["Quote", "YahooError", "Quote"])

    def test_an_unexpected_error_does_not_stop_the_others(self):
        def broken(item):
            return {"a": 1}[item]
        out = client(Library()).map(broken, ["a", "b"])
        self.assertEqual(out[0], 1)
        self.assertEqual(out[1].status, "failed")
        self.assertIn("KeyError", str(out[1]))

    def test_bounded_concurrency(self):
        running, seen, lock = [0], [], threading.Lock()
        gate = threading.Event()

        def task(_item):
            with lock:
                running[0] += 1
                seen.append(running[0])
            gate.wait(0.05)
            with lock:
                running[0] -= 1
        client(Library(), max_workers=2).map(task, range(8))
        self.assertLessEqual(max(seen), 2)


class TestOthers(unittest.TestCase):
    def test_info(self):
        library = Library()
        library.infos = {"F=F": {"underlyingSymbol": "FH30.FIC"}}
        self.assertEqual(client(library).info("F=F")["underlyingSymbol"], "FH30.FIC")
        with self.assertRaises(YahooError) as caught:
            client(library).info("G=F")
        self.assertEqual(caught.exception.status, "not_found")

    def test_news(self):
        library = Library()
        library.articles = [
            {"content": {"title": " Titre  un ", "provider": {"displayName": "Agence"}, "contentType": "STORY",
                         "pubDate": "2030-01-10T06:00:00Z", "displayTime": "2030-01-10T06:30:00Z",
                         "canonicalUrl": {"url": "https://example.org/1"}}},
            {"title": "ancien format", "provider": None, "pubDate": None}]
        rows = client(library).news("^F", 5)
        self.assertEqual(rows[0], {"title": "Titre un", "provider": "Agence", "type": "STORY",
                                   "url": "https://example.org/1",
                                   "published_at": datetime(2030, 1, 10, 6, tzinfo=timezone.utc),
                                   "updated_at": datetime(2030, 1, 10, 6, 30, tzinfo=timezone.utc)})
        self.assertEqual((rows[1]["provider"], rows[1]["published_at"]), (None, None))

    def test_a_search_by_name_gives_dated_titles_with_their_tickers(self):
        library = Library()
        library.found = [{"title": "Fictif  chute", "publisher": "Agence", "link": "https://example.org/1", "type": "STORY",
                          "providerPublishTime": 1894255200, "relatedTickers": ["F.PA"]}, {"title": "sans date"}]
        rows = client(library).search("Fictif SA", 4)
        self.assertEqual(library.asked, [("Fictif SA", {"max_results": 1, "news_count": 4, "lists_count": 0, "timeout": 7})])
        at = datetime(2030, 1, 10, 6, tzinfo=timezone.utc)
        self.assertEqual(rows[0], {"title": "Fictif chute", "provider": "Agence", "type": "STORY", "url": "https://example.org/1",
                                   "published_at": at, "updated_at": at, "tickers": ["F.PA"]})
        self.assertEqual((rows[1]["published_at"], rows[1]["tickers"]), (None, []))
        self.assertEqual(client(library).search("Fictif SA", 4, "fr-FR"), rows)              # the French edition
        asked = library.asked[-1]
        self.assertEqual({key: asked["params"][key] for key in ("q", "newsCount", "lang", "region")},
                         {"q": "Fictif SA", "newsCount": 4, "lang": "fr-FR", "region": "FR"})
        self.assertEqual(asked["timeout"], 7)


class Query(SimpleNamespace):
    """A fake CalendarQuery."""

    def __init__(self, operator, operands):
        super().__init__(operator=operator, operands=operands)

    def append(self, operand):
        self.operands.append(operand)


def calendar_library(pages, clean_only=False):
    """A fake module whose calendar answers page by page; ``clean_only`` hides the private hooks."""
    library = Library()
    library.offsets = []
    library.calendars = SimpleNamespace(CalendarQuery=Query)

    class Calendars:
        def __init__(self, start, end):
            library.window = (start, end)

        def _get_startdatetime_operators(self, start=None, end=None):
            return Query("and", [])

        def _cleanup_df(self, calendar_type, frame):
            return library.cleaned

        def get_economic_events_calendar(self, limit, offset):
            library.offsets.append(offset)
            library.query = self._get_startdatetime_operators()
            frame = pages[offset // limit]
            if isinstance(frame, Exception):
                raise frame
            return frame if clean_only else self._cleanup_df("economic_event", frame)

        def get_earnings_calendar(self, market_cap, filter_most_active, limit):
            library.earnings_asked = (market_cap, filter_most_active, limit)
            return pages[0]
    library.Calendars = Calendars
    library.cleaned = Frame([], [])
    return library


RAW = ["Event", "Country Code", "Event Time", "For", "Actual", "Market Expectation", "Prior to This", "Revised from"]


def raw_page(rows):
    return Frame(RAW, [(n,) + row for n, row in enumerate(rows)])


class TestCalendar(unittest.TestCase):
    def test_raw_events_keep_the_zeros(self):
        """yfinance replaces 0 by « missing »: a monthly inflation of 0,0 % would be lost."""
        library = calendar_library([raw_page([("CPI MM *", "EU", "2030-01-09T10:00:00.000Z", "Dec", "0", None, "-0.1",
                                               "0.2")])])
        rows = client(library).events("2030-01-06", "2030-01-21", ["US", "EU"])
        self.assertEqual(rows, [{"event": "CPI MM *", "region": "EU",
                                 "time": datetime(2030, 1, 9, 10, tzinfo=timezone.utc), "period": "Dec",
                                 "actual": 0.0, "expected": None, "last": -0.1, "revised": 0.2}])
        self.assertEqual(library.window, ("2030-01-06", "2030-01-21"))

    def test_the_query_names_the_regions(self):
        library = calendar_library([raw_page([])])
        client(library).events("2030-01-06", "2030-01-21", ["US", "EU"])
        regions = library.query.operands[-1]
        self.assertEqual(regions.operator, "or")
        self.assertEqual([q.operands for q in regions.operands], [["country_code", "US"], ["country_code", "EU"]])

    def test_pages_are_read_until_a_short_one(self):
        line = ("CPI", "US", "2030-01-09T10:00:00.000Z", None, None, None, None, None)
        library = calendar_library([raw_page([line] * 100), raw_page([line] * 100), raw_page([line] * 3)])
        self.assertEqual(len(client(library).events("a", "b", ["US"])), 203)
        self.assertEqual(library.offsets, [0, 100, 200])

    def test_public_columns_are_understood_too(self):
        """If the private hooks disappear from yfinance, the cleaned table is read as it is."""
        columns = ["Region", "Event Time", "For", "Actual", "Expected", "Last", "Revised"]
        stamp = Stamp(datetime(2030, 1, 9, 10, tzinfo=timezone.utc))
        page = Frame(columns, [("CPI", "US", stamp, "Dec", 1.5, math.nan, 1.25, math.nan)])
        rows = client(calendar_library([page], clean_only=True)).events("a", "b", ["US"])
        self.assertEqual((rows[0]["event"], rows[0]["actual"], rows[0]["expected"], rows[0]["last"]),
                         ("CPI", 1.5, None, 1.25))

    def test_earnings(self):
        columns = ["Company", "Marketcap", "Event Name", "Event Start Date", "Timing", "EPS Estimate", "Reported EPS",
                   "Surprise(%)"]
        stamp = Stamp(datetime(2030, 1, 10, 21, tzinfo=timezone.utc))
        page = Frame(columns, [("FIC", "Fictive Corp", 3.2e11, "Q4 Earnings", stamp, "AMC", 1.2, math.nan, math.nan)])
        library = calendar_library([page])
        rows = client(library).earnings("2030-01-09", "2030-01-16", 2e10)
        self.assertEqual(rows, [{"ticker": "FIC", "company": "Fictive Corp", "marketcap": 3.2e11,
                                 "start": datetime(2030, 1, 10, 21, tzinfo=timezone.utc), "timing": "AMC",
                                 "eps_estimate": 1.2, "eps_reported": None, "surprise_pct": None}])
        self.assertEqual(library.earnings_asked, (2e10, False, 100))


class TestLibrary(unittest.TestCase):
    def test_absent_library_is_a_clear_french_error(self):
        real = builtins.__import__

        def without(name, *args, **kwargs):
            if name == "yfinance":
                raise ImportError(name)
            return real(name, *args, **kwargs)
        with mock.patch.object(builtins, "__import__", without), self.assertRaisesRegex(YahooError, "extra « market »"):
            module.load_library("")

    def test_the_cache_folder_is_configurable(self):
        seen = []
        library = Library(set_tz_cache_location=seen.append)
        client(library, cache_dir="dossier")
        self.assertEqual(seen, ["dossier"])


if __name__ == "__main__":
    unittest.main()
