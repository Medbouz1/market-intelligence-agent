"""Archived CSV documents: figures, fields, headers, raw store entries. All data is fictitious."""
import unittest
from datetime import datetime, timedelta

from market_intelligence import series
from market_intelligence.fmt import PARIS
from market_intelligence.provenance import value_in_extract
from market_intelligence.yahoo import documents
from market_intelligence.yahoo.documents import Archive, archived, field, figure, quote_url
from test_yahoo_fakes import ASOF, NOW, MemoryStore


class TestFigures(unittest.TestCase):
    def test_single_precision_noise_is_removed(self):
        """Yahoo's prices are single-precision numbers: 7404.2 arrives as 7404.200195."""
        for value, text in {7404.200195: "7404.2", 27523.769531: "27523.77", 3638.10009765625: "3638.1",
                            1.0866479873657227: "1.0866", 161.3150024: "161.315", 60632.730469: "60632.73",
                            104.69499969: "104.695", 0.00012345: "0.0001", 5.0: "5", 750123.4: "750123.4",
                            12345678.9: "12345679"}.items():
            self.assertEqual(figure(value), text)
            self.assertEqual(archived(value), float(text))

    def test_at_most_four_decimals_half_up(self):
        self.assertEqual(figure(1.00005), "1.0001")
        self.assertEqual(figure(-0.00001), "0")
        self.assertEqual(figure(-1.5), "-1.5")
        self.assertEqual(figure(0), "0")
        self.assertEqual(figure(60000.0), "60000")

    def test_absent_is_empty(self):
        self.assertEqual(figure(None), "")

    def test_integers_are_kept_whole(self):
        self.assertEqual(figure(5674420000), "5674420000")

    def test_text_fields_cannot_break_a_line(self):
        self.assertEqual(field("a;b\n c"), "a, b c")
        self.assertEqual(field(None), "")


class TestTable(unittest.TestCase):
    ROWS = [{"date": "2030-01-08", "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "adj_close": 1.25, "volume": 10},
            {"date": "2030-01-09", "open": None, "high": None, "low": None, "close": 1.75, "adj_close": 1.75,
             "volume": None}]

    def test_ohlcv_document_round_trip(self):
        text, lines = documents.ohlcv(self.ROWS, {"ticker": "^F", "devise": "USD", "fuseau": "America/New_York"})
        self.assertTrue(text.startswith("# document;ohlcv\n# ticker;^F\n# devise;USD\n"))
        self.assertIn("\ndate;open;high;low;close;adj_close;volume\n", text)
        self.assertEqual(lines["2030-01-09"], "2030-01-09;;;;1.75;1.75;")
        self.assertIn(lines["2030-01-08"] + "\n", text)
        store = MemoryStore()
        sha = store.put(text.encode("utf-8"), {}, "csv")
        entry = {"ticker": "^F", "kind": "ohlcv", "document": sha, "tz": "America/New_York", "close_time": "16:00"}
        self.assertEqual(series.load_ohlcv(entry, store), self.ROWS)

    def test_the_extract_quotes_the_value(self):
        _text, lines = documents.ohlcv(self.ROWS, {})
        self.assertTrue(value_in_extract(1.75, lines["2030-01-09"]))

    def test_panel_document_round_trip(self):
        text = documents.panel({"AAA": {"2030-01-08": 1.5, "2030-01-09": 1.6}, "BB-B": {"2030-01-09": 20}}, {"indice": "F"})
        store = MemoryStore()
        entry = {"kind": "panel", "document": store.put(text.encode("utf-8"), {}, "csv")}
        self.assertEqual(series.load_panel(entry, store), {"AAA": [("2030-01-08", 1.5), ("2030-01-09", 1.6)],
                                                           "BB-B": [("2030-01-09", 20.0)]})

    def test_a_free_text_last_column_keeps_its_separators(self):
        text, lines = documents.table("news", {}, ("at", "title"), [("08:00", "Titre ; suite")], free_last=True)
        self.assertEqual(lines, ["08:00;Titre ; suite"])
        self.assertIn(lines[0], text)


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.archive = Archive(self.store, "YAHOO", "yahoo", "yfinance 9.9")

    def put(self, text="x", **options):
        return self.archive.put(text, **({"url": quote_url("^F", "history"), "title": "Fictif (^F), séances",
                                          "retrieved_at": NOW} | options))

    def test_document_of_the_bundle(self):
        sha = self.put(published_at=ASOF - timedelta(hours=10))
        self.assertEqual(self.archive.documents, [{
            "sha256": sha, "url": "https://finance.yahoo.com/quote/%5EF/history/", "source_id": "YAHOO",
            "title": "Yahoo Finance - Fictif (^F), séances", "publisher": "Yahoo Finance", "origin": "Yahoo Finance",
            "kind": "aggregator", "published_at": "2030-01-09T22:00:00+01:00", "published_precision": "exact",
            "retrieved_at": "2030-01-10T08:05:00+01:00", "http_status": None,
            "content_type": "text/csv; charset=utf-8", "collector": "yahoo"}])
        self.assertEqual(self.store.text(sha), "x")
        meta = self.store.meta(sha)
        self.assertEqual((meta["library"], meta["ext"], meta["collector"]), ("yfinance 9.9", "csv", "yahoo"))

    def test_unknown_publication(self):
        self.put()
        document = self.archive.documents[0]
        self.assertEqual((document["published_at"], document["published_precision"]), (None, "unknown"))

    def test_same_content_is_one_document(self):
        self.assertEqual(self.put(), self.put())
        self.assertEqual(len(self.archive.documents), 1)

    def test_times_are_written_in_paris_to_the_second(self):
        self.put(retrieved_at=datetime(2030, 7, 1, 6, 0, 0, 999999, tzinfo=PARIS))
        self.assertEqual(self.archive.documents[0]["retrieved_at"], "2030-07-01T06:00:00+02:00")


if __name__ == "__main__":
    unittest.main()
