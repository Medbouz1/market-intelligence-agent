"""Archived price series: CSV documents read point in time. All data is fictitious."""
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from market_intelligence import series
from market_intelligence.fmt import PARIS
from test_yahoo_fakes import MemoryStore

OHLCV = """# document;ohlcv
# ticker;^FICT
# devise;USD
date;open;high;low;close;adj_close;volume
2030-01-07;100;101.5;99.25;101;100.5;1200
2030-01-08;101;;;102.1234;102.1234;
2030-01-09;102;104;101;103;103;0
"""
PANEL = """# document;panel
date;AAA;BB-B;CC.PA
2030-01-08;10.5;;7
2030-01-09;10.75;21;7.25
"""


def entry(store, text, kind="ohlcv", tz="America/New_York", close="16:00", **fields):
    sha = store.put(text.encode("utf-8"), {"content_type": "text/csv; charset=utf-8"}, "csv")
    return {"instrument": None, "ticker": "^FICT", "name": "Fictif", "role": "market", "kind": kind, "field": None,
            "tz": tz, "close_time": close, "document": sha, "collector": "yahoo"} | fields


class TestOhlcv(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()

    def test_rows_ascending_with_types_and_empty_cells(self):
        rows = series.load_ohlcv(entry(self.store, OHLCV), self.store)
        self.assertEqual([r["date"] for r in rows], ["2030-01-07", "2030-01-08", "2030-01-09"])
        self.assertEqual(rows[0], {"date": "2030-01-07", "open": 100.0, "high": 101.5, "low": 99.25, "close": 101.0,
                                   "adj_close": 100.5, "volume": 1200})
        self.assertIsNone(rows[1]["high"])
        self.assertIsNone(rows[1]["volume"])
        self.assertEqual(rows[2]["volume"], 0)
        self.assertIsInstance(rows[0]["volume"], int)

    def test_until_keeps_only_sessions_closed_at_that_moment(self):
        item = entry(self.store, OHLCV)
        new_york = ZoneInfo("America/New_York")
        before = datetime(2030, 1, 9, 15, 59, 59, tzinfo=new_york)
        at_close = datetime(2030, 1, 9, 16, 0, tzinfo=new_york)
        self.assertEqual(series.load_ohlcv(item, self.store, before)[-1]["date"], "2030-01-08")
        self.assertEqual(series.load_ohlcv(item, self.store, at_close)[-1]["date"], "2030-01-09")
        self.assertEqual(series.load_ohlcv(item, self.store, datetime(2030, 1, 10, 8, tzinfo=PARIS))[-1]["date"],
                         "2030-01-09")
        self.assertEqual(series.load_ohlcv(item, self.store, datetime(2029, 1, 1, tzinfo=timezone.utc)), [])

    def test_asian_session_of_the_day_follows_daylight_saving_in_paris(self):
        """15:30 in Tokyo is 7:30 in Paris in winter, 8:30 in summer: the same session is in, then out, at 8:00."""
        winter = entry(self.store, "date;close\n2030-01-09;1\n2030-01-10;2\n", tz="Asia/Tokyo", close="15:30")
        summer = entry(self.store, "date;close\n2030-07-09;1\n2030-07-10;2\n", tz="Asia/Tokyo", close="15:30")
        hong_kong = entry(self.store, "date;close\n2030-01-09;1\n2030-01-10;2\n# hk\n", tz="Asia/Hong_Kong",
                          close="16:10")
        at = datetime(2030, 1, 10, 8, tzinfo=PARIS)
        self.assertEqual(series.load_ohlcv(winter, self.store, at)[-1]["date"], "2030-01-10")
        self.assertEqual(series.load_ohlcv(summer, self.store, datetime(2030, 7, 10, 8, tzinfo=PARIS))[-1]["date"],
                         "2030-07-09")
        self.assertEqual(series.load_ohlcv(hong_kong, self.store, at)[-1]["date"], "2030-01-09")

    def test_columns_are_read_by_name(self):
        rows = series.load_ohlcv(entry(self.store, "close;date\n5;2030-01-07\n"), self.store)
        self.assertEqual(rows, [{"date": "2030-01-07", "open": None, "high": None, "low": None, "close": 5.0,
                                 "adj_close": None, "volume": None}])

    def test_broken_documents_are_refused_in_french(self):
        cases = {
            "date;close\n2030-01-07;x\n": "illisible",
            "date;close\n2030-01-07\n": "champs",
            "date;close\n2030-01-08;1\n2030-01-07;1\n": "croissant",
            "date;close\n2030-01-07;1\n2030-01-07;1\n": "croissant",
            "date;close\n2030-01-07;\n": "clôture absente",
            "date;close\n07/01/2030;1\n": "date",
            "date;open\n2030-01-07;1\n": "colonne",
            "# rien\n": "vide",
        }
        for text, word in cases.items():
            with self.subTest(text), self.assertRaisesRegex(ValueError, word):
                series.load_ohlcv(entry(self.store, text), self.store)

    def test_wrong_kind_and_naive_moment_are_refused(self):
        with self.assertRaisesRegex(ValueError, "panel"):
            series.load_ohlcv(entry(self.store, PANEL, kind="panel"), self.store)
        with self.assertRaisesRegex(ValueError, "fuseau"):
            series.load_ohlcv(entry(self.store, OHLCV), self.store, datetime(2030, 1, 9))
        with self.assertRaisesRegex(ValueError, "heure de clôture"):
            series.load_ohlcv(entry(self.store, OHLCV, close="25:00"), self.store, datetime(2030, 1, 9, tzinfo=PARIS))


class TestPanel(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()

    def test_one_list_per_ticker_without_the_empty_cells(self):
        data = series.load_panel(entry(self.store, PANEL, kind="panel", field="close"), self.store)
        self.assertEqual(list(data), ["AAA", "BB-B", "CC.PA"])
        self.assertEqual(data["AAA"], [("2030-01-08", 10.5), ("2030-01-09", 10.75)])
        self.assertEqual(data["BB-B"], [("2030-01-09", 21.0)])

    def test_until(self):
        item = entry(self.store, PANEL, kind="panel", tz="Europe/Paris", close="17:40")
        data = series.load_panel(item, self.store, datetime(2030, 1, 9, 12, tzinfo=PARIS))
        self.assertEqual(data["AAA"], [("2030-01-08", 10.5)])
        self.assertEqual(data["BB-B"], [])

    def test_broken_panels_are_refused(self):
        for text, word in {"ticker;AAA\n2030-01-08;1\n": "date", "date;AAA;AAA\n2030-01-08;1;2\n": "double",
                           "date;AAA\n2030-01-08;1;2\n": "champs", "date;AAA\n2030-01-08;nan\n": "illisible",
                           "date\n2030-01-08\n": "titre"}.items():
            with self.subTest(text), self.assertRaisesRegex(ValueError, word):
                series.load_panel(entry(self.store, text, kind="panel"), self.store)


class TestClosedAt(unittest.TestCase):
    def test_aware_close_of_a_session(self):
        item = {"tz": "America/New_York", "close_time": "16:00"}
        self.assertEqual(series.closed_at(item, "2030-07-09").isoformat(), "2030-07-09T16:00:00-04:00")
        self.assertEqual(series.closed_at(item, "2030-01-09").isoformat(), "2030-01-09T16:00:00-05:00")

    def test_unknown_zone(self):
        with self.assertRaisesRegex(ValueError, "fuseau"):
            series.closed_at({"tz": "Nulle/Part", "close_time": "16:00"}, "2030-07-09")


if __name__ == "__main__":
    unittest.main()
