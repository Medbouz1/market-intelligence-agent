"""Sessions, sanity guards and FX days: pure functions on plain rows. All data is fictitious."""
import unittest
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from market_intelligence.fmt import PARIS
from market_intelligence.yahoo import fx, guards
from market_intelligence.yahoo.client import Bar
from market_intelligence.yahoo.sessions import Session, business_age, completed
from test_yahoo_fakes import ASOF, LAST, NOW, daily, quote, weekdays

US = Session("America/New_York", "16:00", 15)
TOKYO = Session("Asia/Tokyo", "15:30", 20)
HONG_KONG = Session("Asia/Hong_Kong", "16:10", 15)
SHANGHAI = Session("Asia/Shanghai", "15:00", 15)
NEW_YORK, LONDON = ZoneInfo("America/New_York"), ZoneInfo("Europe/London")


def rows(closes, tz="America/New_York", **options):
    return guards.clean(daily(closes, tz, **options))[0]


def days(kept):
    return [r["date"] for r in kept]


class TestSessions(unittest.TestCase):
    def test_close_follows_the_time_zone_of_the_exchange(self):
        self.assertEqual(US.closed_at("2030-07-09").isoformat(), "2030-07-09T16:00:00-04:00")
        self.assertEqual(US.closed_at(date(2030, 1, 9)).isoformat(), "2030-01-09T16:00:00-05:00")
        self.assertEqual(US.known_at("2030-01-09").isoformat(), "2030-01-09T16:15:00-05:00")

    def test_open_session_is_never_a_close(self):
        """At 18:00 in Paris the New York bar of the day exists but the session is open."""
        kept, note = completed(rows([1, 2, 3]), US, datetime(2030, 1, 9, 18, tzinfo=PARIS),
                               datetime(2030, 1, 9, 18, 1, tzinfo=PARIS))
        self.assertEqual(days(kept), ["2030-01-07", "2030-01-08"])
        self.assertIn("1 séance", note)

    def test_publication_delay_counts(self):
        """16:00 in New York is 22:00 in Paris; the delayed close is known at 22:15."""
        late = datetime(2030, 1, 9, 23, tzinfo=PARIS)
        for minute, last in ((10, "2030-01-08"), (15, "2030-01-09")):
            kept, _note = completed(rows([1, 2, 3]), US, datetime(2030, 1, 9, 22, minute, tzinfo=PARIS), late)
            self.assertEqual(days(kept)[-1], last)

    def test_asia_at_eight_in_paris(self):
        asof, now = ASOF, NOW
        for session, tz, included in ((TOKYO, "Asia/Tokyo", True), (HONG_KONG, "Asia/Hong_Kong", False),
                                      (SHANGHAI, "Asia/Shanghai", False)):
            kept, _note = completed(rows([1, 2, 3], tz, end="2030-01-10"), session, asof, now)
            self.assertEqual(days(kept)[-1] == "2030-01-10", included, tz)

    def test_asia_in_summer_time(self):
        """15:30 in Tokyo is 8:30 in Paris in summer: the session of the day is not known at 8:00."""
        asof = datetime(2030, 7, 10, 8, tzinfo=PARIS)
        kept, _note = completed(rows([1, 2], "Asia/Tokyo", end="2030-07-10"), TOKYO, asof, asof + timedelta(minutes=5))
        self.assertEqual(days(kept), ["2030-07-09"])

    def test_a_later_run_does_not_see_more(self):
        """The edition of 8:00 produced at 13:00: Hong Kong has closed, it stays out."""
        kept, _note = completed(rows([1, 2], "Asia/Hong_Kong", end="2030-01-10"), HONG_KONG, ASOF,
                                datetime(2030, 1, 10, 13, tzinfo=PARIS))
        self.assertEqual(days(kept), ["2030-01-09"])

    def test_bar_still_moving_after_the_close_is_dropped(self):
        """Delayed data: Yahoo's last trade is before the close although the close has passed."""
        asof = datetime(2030, 1, 10, 8, tzinfo=PARIS)
        data = rows([1, 2], "Asia/Tokyo", end="2030-01-10")
        tokyo = ZoneInfo("Asia/Tokyo")
        for minute, last in ((10, "2030-01-09"), (30, "2030-01-10")):
            traded = datetime(2030, 1, 10, 15, minute, tzinfo=tokyo)
            kept, _note = completed(data, TOKYO, asof, NOW, traded)
            self.assertEqual(days(kept)[-1], last)

    def test_half_day_seen_the_next_morning_is_kept(self):
        """A session closed early has an early last trade: it counts once the usual close is well past."""
        traded = datetime(2030, 1, 9, 13, 5, tzinfo=NEW_YORK)
        kept, _note = completed(rows([1, 2, 3]), US, ASOF, NOW, traded)
        self.assertEqual(days(kept)[-1], "2030-01-09")

    def test_business_age(self):
        self.assertEqual(business_age("2030-01-09", date(2030, 1, 10)), 1)
        self.assertEqual(business_age("2030-01-04", date(2030, 1, 7)), 1)       # Friday to Monday
        self.assertEqual(business_age("2030-01-10", date(2030, 1, 10)), 0)


class TestClean(unittest.TestCase):
    def test_rows_are_dated_by_the_exchange_and_rounded_once(self):
        bars = (Bar(datetime(2030, 1, 9, tzinfo=NEW_YORK), 7368.470215, 7417.359863, 7350.22998, 7404.200195,
                    7404.200195, 5674420000.0),)
        cleaned, notes = guards.clean(bars)
        self.assertEqual(cleaned, [{"date": "2030-01-09", "open": 7368.47, "high": 7417.36, "low": 7350.23,
                                    "close": 7404.2, "adj_close": 7404.2, "volume": 5674420000}])
        self.assertEqual(notes, [])

    def test_zero_or_missing_close_is_dropped_with_a_note(self):
        good, zero, none = daily([10, 11, 12])
        bad = (good, Bar(zero.start, 0, 0, 0, 0, 0, 0), Bar(none.start, 1, 1, 1, None, None, 5))
        cleaned, notes = guards.clean(bad)
        self.assertEqual(days(cleaned), ["2030-01-07"])
        self.assertIn("2 séance(s) sans prix écartée(s)", notes[0])
        self.assertIn("2030-01-08", notes[0])

    def test_other_absent_figures_become_none(self):
        bar = daily([10])[0]
        cleaned, _notes = guards.clean((Bar(bar.start, 0, None, -1, 10, None, -5),))
        self.assertEqual({k: cleaned[0][k] for k in ("open", "high", "low", "adj_close", "volume")},
                         dict.fromkeys(("open", "high", "low", "adj_close", "volume")))

    def test_duplicate_dates_keep_the_last_bar(self):
        first, second = daily([10, 11])
        cleaned, notes = guards.clean((first, Bar(first.start, 9, 9, 9, 9, 9, 9), second))
        self.assertEqual([(r["date"], r["close"]) for r in cleaned], [("2030-01-08", 9.0), ("2030-01-09", 11.0)])
        self.assertIn("en double", notes[0])

    def test_rows_are_sorted(self):
        first, second = daily([10, 11])
        self.assertEqual(days(guards.clean((second, first))[0]), ["2030-01-08", "2030-01-09"])

    def test_repeated_volume_of_the_last_session_is_not_a_volume(self):
        a, b, c = daily([10, 11, 12], volume=500)
        cleaned, notes = guards.clean((a, Bar(b.start, 1, 1, 1, 11, 11, 700), Bar(c.start, 1, 1, 1, 12, 12, 700)))
        self.assertEqual([r["volume"] for r in cleaned], [500, 700, None])
        self.assertIn("volume", notes[0])


class TestIdentity(unittest.TestCase):
    EXPECTED = guards.Identity(name="^Fictif 500$", currency="USD", timezone="America/New_York")

    def check(self, **fields):
        return guards.identity_issue(quote("^F", daily([1, 2]), **({"name": "Fictif 500"} | fields)), self.EXPECTED)

    def test_the_expected_instrument_passes(self):
        self.assertIsNone(self.check())
        self.assertIsNone(self.check(name="FICTIF 500", long_name="Fictif 500"))

    def test_a_reused_symbol_is_rejected_by_its_name(self):
        self.assertIn("nom inattendu", self.check(name="Autre chose", long_name="Rien à voir"))
        self.assertIn("Autre chose", self.check(name="Autre chose", long_name="Rien à voir"))

    def test_currency_and_time_zone(self):
        self.assertIn("devise", self.check(currency="EUR"))
        self.assertIn("devise", self.check(currency=None))
        self.assertIn("fuseau", self.check(tz="Europe/Paris"))


class TestMagnitude(unittest.TestCase):
    def test_level_out_of_range_is_a_unit_problem(self):
        self.assertIsNone(guards.level_issue(100.0, (50, 200)))
        self.assertIn("unité", guards.level_issue(10000.0, (50, 200)))
        self.assertIsNone(guards.level_issue(10000.0, None))

    def test_large_moves_are_listed_not_removed(self):
        data = rows([100, 120, 121])
        self.assertEqual(guards.large_moves(data, 15), [("2030-01-08", 20.0)])
        self.assertEqual(guards.large_moves(data, 25), [])

    def test_close_outside_the_range_of_the_day(self):
        """The anomaly of Yahoo's daily FX bars: the close is not in the day."""
        data = rows([100, 101, 102])
        data[1]["close"] = 150.0
        self.assertEqual(guards.outside_range(data), ["2030-01-08"])

    def test_cross_check_of_a_large_move(self):
        own, second = rows([100, 120]), rows([10, 12.1])
        self.assertIn("concordant", guards.cross_note(own, second, "SPY"))
        self.assertIn("discordant", guards.cross_note(own, rows([10, 10.1]), "SPY"))
        self.assertIn("impossible", guards.cross_note(own, rows([10, 12], end="2030-01-08"), "SPY"))
        self.assertIn("impossible", guards.cross_note(own, None, "SPY"))


class TestDates(unittest.TestCase):
    def test_stale_series(self):
        self.assertIsNone(guards.stale_note(rows([1, 2]), date(2030, 1, 10), 3))
        self.assertIn("08/01/2030", guards.stale_note(rows([1, 2], end="2030-01-08"), date(2030, 1, 14), 3))

    def test_session_missing_while_the_exchange_was_open(self):
        """Yahoo's EURO STOXX 50 skips the Swiss holidays although Paris trades."""
        reference = [d.isoformat() for d in weekdays(10)]
        own = [d for d in reference if d != "2030-01-07"]
        self.assertEqual(guards.missing_sessions(own, reference), ["2030-01-07"])
        self.assertEqual(guards.missing_sessions(own[:-1], reference), ["2030-01-07", LAST])
        self.assertEqual(guards.missing_sessions(reference[4:], reference), [])        # starts later: not a hole
        self.assertEqual(guards.missing_sessions(reference, own), [])                  # an extra session is kept


class TestFxDays(unittest.TestCase):
    """Yahoo's daily FX close is the price of the beginning of the day: the days are rebuilt from hourly bars."""

    def points(self, start, closes):
        return tuple(Bar(start.astimezone(LONDON) + timedelta(hours=n), c, c + 0.1, c - 0.1, c, c, 0)
                     for n, c in enumerate(closes))

    def test_a_day_ends_at_five_in_new_york(self):
        bars = self.points(datetime(2030, 1, 7, 17, tzinfo=NEW_YORK), [1.0 + n / 100 for n in range(48)])
        out = fx.days(bars)
        self.assertEqual([r["date"] for r in out], ["2030-01-08", "2030-01-09"])
        self.assertEqual((out[0]["open"], out[0]["close"]), (1.0, 1.23))
        self.assertEqual((out[0]["high"], out[0]["low"]), (1.33, 0.9))
        self.assertIsNone(out[0]["volume"])

    def test_sunday_evening_belongs_to_monday_and_friday_ends_the_week(self):
        sunday = datetime(2030, 1, 6, 17, tzinfo=NEW_YORK)
        friday_evening = datetime(2030, 1, 11, 17, tzinfo=NEW_YORK)
        bars = self.points(sunday, [1.0] * 24) + self.points(friday_evening, [2.0] * 3)
        self.assertEqual([r["date"] for r in fx.days(bars)], ["2030-01-07"])

    def test_new_york_daylight_saving(self):
        """The week when only the United States have changed their clocks: 17:00 in New York is 21:00 in London."""
        bars = self.points(datetime(2030, 3, 11, 17, tzinfo=NEW_YORK), [1.0 + n / 100 for n in range(24)])
        out = fx.days(bars)
        self.assertEqual([(r["date"], r["close"]) for r in out], [("2030-03-12", 1.23)])
        self.assertEqual(bars[-1].start.hour, 20)

    def test_a_day_that_stops_before_the_afternoon_is_left_out(self):
        bars = self.points(datetime(2030, 1, 7, 17, tzinfo=NEW_YORK), [1.0] * 12)
        self.assertEqual(fx.days(bars), [])

    def test_points_without_price_are_ignored(self):
        good = self.points(datetime(2030, 1, 7, 17, tzinfo=NEW_YORK), [1.0] * 24)
        hole = Bar(good[-1].start, None, None, None, None, None, None)
        self.assertEqual(fx.days(good[:-1] + (hole,))[0]["close"], 1.0)

    def test_utc_bars_give_the_same_days(self):
        bars = self.points(datetime(2030, 1, 7, 17, tzinfo=NEW_YORK), [1.0 + n / 100 for n in range(24)])
        utc = tuple(Bar(b.start.astimezone(timezone.utc), b.open, b.high, b.low, b.close, None, None) for b in bars)
        self.assertEqual(fx.days(utc), fx.days(bars))


if __name__ == "__main__":
    unittest.main()
