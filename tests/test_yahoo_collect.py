"""collect_yahoo: partial bundle, isolation of the stages, and the real collection layer. All data is fictitious."""
import tempfile
import unittest
from datetime import datetime
from unittest import mock

from market_intelligence import normalize
from market_intelligence.collect.bundle import validate_bundle
from market_intelligence.collect.fetch import FetchError
from market_intelligence.collect.run import collect
from market_intelligence.collect.store import RawStore
from market_intelligence.engine import parse_time
from market_intelligence.fmt import PARIS
from market_intelligence.provenance import LOG_STATUSES
from market_intelligence.schema_v2 import find_advice
from market_intelligence.yahoo import collect as module
from market_intelligence.yahoo.client import YahooError
from market_intelligence.yahoo.collect import collect_yahoo
from test_yahoo_agenda import article, company, event
from test_yahoo_fakes import ASOF, NOW, FakeClient, cfg, context, daily, five_minutes, quote, ramp
from test_yahoo_markets import NAMES, fx_hours, index
from test_yahoo_panels import folder

KEYS = {"collectors", "documents", "observations", "series", "headlines", "calendar", "log"}


def quotes():
    """A small market: two indices, a currency, a future, a sector, two members."""
    minutes = five_minutes(datetime(2030, 1, 10, 7, 55, tzinfo=PARIS), [1.1010, 1.1020])
    oil = five_minutes(datetime(2030, 1, 10, 7, 45, tzinfo=PARIS), [60.0, 60.5])
    out = index("^GSPC", ramp(40, 5000)) | index("^FCHI", ramp(40, 8000), "Europe/Paris", "EUR")
    out |= {("EURUSD=X", "60m"): quote("EURUSD=X", fx_hours(), "EUR/USD", "USD", "Europe/London"),
            ("EURUSD=X", "5m"): quote("EURUSD=X", minutes, "EUR/USD", "USD", "Europe/London"),
            ("CLH30.NYM", "1d"): quote("CLH30.NYM", daily(ramp(40, 20)), NAMES["CLH30.NYM"]),
            ("CLH30.NYM", "5m"): quote("CLH30.NYM", oil, NAMES["CLH30.NYM"]),
            ("XLK", "1d"): quote("XLK", daily(ramp(40, 200)), NAMES["XLK"])}
    for n, (ticker, name) in enumerate({"AAA": "Alpha Fictive", "BB-B": "Beta Fictive", "CCC": "Gamma Fictive",
                                        "DDD": "Delta Fictive"}.items()):
        out[(ticker, "1d")] = quote(ticker, daily(ramp(40, 50 + n)), name)
    return out


def client(**options):
    infos = {"CLH30.NYM": {"expireIsoDate": "2030-02-15T00:00:00Z", "exchangeDataDelayedBy": 10}}
    defaults = {"quotes": quotes(), "infos": infos, "events": [event("CPI YY, NSA", actual=3.1, last=2.9)],
                "earnings": [company("FIC", 11)], "news": {"^GSPC": [article()]}}
    return FakeClient(**(defaults | options))


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = cfg()
        self.cfg["yahoo"]["panels"] = self.cfg["yahoo"]["panels"] | {
            "dir": folder(self),
            "indices": {"Fictif 4": {"ticker": "^FIC", "file": "liste.csv", "session": "us", "currency": "USD"}}}
        wanted = ("S&P 500", "CAC 40", "EUR/USD", "WTI")
        self.cfg["yahoo"]["instruments"] = {k: v for k, v in self.cfg["yahoo"]["instruments"].items() if k in wanted}
        self.cfg["yahoo"]["extra"] = {}
        self.cfg["yahoo"]["styles"] = {"tickers": []}
        self.cfg["yahoo"]["sectors"] = {"us": self.cfg["yahoo"]["sectors"]["us"] | {
            "tickers": [["XLK", "Technologie", "Technology", "Technology Select"]]}}
        self.cfg["yahoo"]["news"]["tickers"] = ["^GSPC"]


class TestPartialBundle(Base):
    def run_yahoo(self, fake=None, store=None):
        self.ctx = context(self.cfg, store=store)
        return collect_yahoo(self.ctx, client=fake or client())

    def test_only_the_lists_of_the_bundle(self):
        out = self.run_yahoo()
        self.assertEqual(set(out), KEYS)
        self.assertEqual([c["id"] for c in out["collectors"]], ["yahoo"])
        for key in KEYS - {"collectors"}:
            self.assertTrue(out[key], key)
            self.assertTrue(all(item["collector"] == "yahoo" for item in out[key]), key)

    def test_the_status_line_of_the_collector(self):
        entry = self.run_yahoo()["collectors"][0]
        self.assertEqual((entry["status"], entry["errors"], entry["source_id"], entry["critical"]),
                         ("ok", [], "YAHOO", False))
        self.assertEqual(entry["instruments"], ["S&P 500", "CAC 40", "EUR/USD", "WTI"])
        self.assertEqual(entry["library"], "yfinance fictive 0")

    def test_every_extract_is_in_its_document_and_nothing_is_after_the_cutoff(self):
        out = self.run_yahoo()
        for key in ("observations", "calendar", "headlines"):
            for item in out[key]:
                self.assertIn(item["extract"], self.ctx.store.text(item["document"]))
        for item in out["observations"]:
            self.assertLessEqual(parse_time(item["observed_at"]), ASOF)
            self.assertLessEqual(parse_time(item["published_at"]), ASOF)
        self.assertFalse([e for e in out["series"] if "rows" in e])

    def test_the_log_holds_every_call_the_members_together(self):
        fake = client()
        out = self.run_yahoo(fake)
        self.assertTrue(all(e["status"] in LOG_STATUSES and e["url"].startswith("https://") for e in out["log"]))
        self.assertFalse([e for e in out["log"] if find_advice(e["note"] or "")])
        members = [e for e in out["log"] if "membres" in e["note"]]
        self.assertEqual(len(members), 1)
        self.assertIn("4 appels, 4 lus", members[0]["note"])
        self.assertLess(len(out["log"]), len(fake.calls))
        self.assertTrue(any("^GSPC" in e["note"] and "40 ligne" in e["note"] for e in out["log"]))

    def test_the_calls_are_archived_one_by_one(self):
        fake = client()
        out = self.run_yahoo(fake)
        document = next(d for d in out["documents"] if "journal des appels" in d["title"])
        text = self.ctx.store.text(document["sha256"])
        answered = [call for call in fake.calls if call.status == "ok"]
        self.assertEqual(len([line for line in text.splitlines() if ";ok;" in line]), len(answered))
        self.assertEqual(len(text.splitlines()) - 4, len(fake.calls))

    def test_a_failure_makes_the_collection_partial_and_names_the_instrument(self):
        fake = client()
        del fake.quotes[("^GSPC", "1d")]
        entry = self.run_yahoo(fake)["collectors"][0]
        self.assertEqual(entry["status"], "partial")
        self.assertIn("S&P 500 (^GSPC)", entry["errors"][0])

    def test_nothing_at_all_is_a_failure(self):
        out = self.run_yahoo(FakeClient({}, {}, YahooError("x"), YahooError("x")))
        self.assertEqual((out["collectors"][0]["status"], out["observations"], out["series"]), ("failed", [], []))
        self.assertTrue(out["log"])

    def test_a_broken_stage_does_not_stop_the_others(self):
        with mock.patch.object(module.panels, "collect", side_effect=KeyError("cassé")):
            out = self.run_yahoo()
        self.assertTrue(out["observations"])
        self.assertTrue(any("membres des indices" in e and "KeyError" in e for e in out["collectors"][0]["errors"]))

    def test_disabled_or_without_library(self):
        self.cfg["yahoo"]["enabled"] = False
        out = self.run_yahoo()
        self.assertEqual((out["collectors"][0]["status"], set(out)), ("skipped", {"collectors"}))
        self.cfg["yahoo"]["enabled"] = True
        with mock.patch.object(module, "YahooClient", side_effect=YahooError("bibliothèque yfinance absente")):
            out = collect_yahoo(context(self.cfg))
        self.assertEqual(out["collectors"][0]["status"], "failed")
        self.assertIn("yfinance absente", out["collectors"][0]["errors"][0])

    def test_optional_stages_can_be_switched_off(self):
        for name in ("panels", "calendar", "news"):
            self.cfg["yahoo"][name]["enabled"] = False
        fake = client()
        out = self.run_yahoo(fake)
        self.assertEqual((out["calendar"], out["headlines"]), ([], []))
        self.assertFalse([kind for kind, _ticker in fake.asked if kind in ("events", "earnings", "news")])

    def test_the_context_may_be_a_plain_dict(self):
        out = collect_yahoo(dict(context(self.cfg)), client=client())
        self.assertEqual(out["collectors"][0]["status"], "ok")


def no_network(url, **options):
    raise FetchError("réseau coupé (test)")


class TestWithTheCollection(Base):
    """The partial bundle goes through the checks of the real collection layer and the normalisation."""

    def setUp(self):
        super().setUp()
        handle = tempfile.TemporaryDirectory()
        self.addCleanup(handle.cleanup)
        self.store = RawStore(handle.name)
        self.bundle = collect("2030-01-10", ASOF, self.cfg, self.store, now=NOW, fetcher=no_network,
                              extra_collectors=(lambda ctx: collect_yahoo(ctx, client=client()),))
        self.snapshot = normalize.normalize(self.bundle, self.cfg, store=self.store, now=NOW)

    def market(self, code):
        return next(m for m in self.snapshot["markets"] + self.snapshot["markets_ext"] if m["instrument"] == code)

    def test_every_item_is_accepted(self):
        entry = next(c for c in self.bundle["collectors"] if c["id"] == "yahoo")
        self.assertEqual((entry["status"], entry["errors"]), ("ok", []))
        self.assertEqual(len(self.bundle["observations"]), 4)
        self.assertEqual(len(self.bundle["series"]), 7)
        self.assertEqual(len(self.bundle["calendar"]), 2)
        validate_bundle(self.bundle, self.store, self.cfg)

    def test_values_and_changes_of_the_snapshot(self):
        self.assertEqual((self.market("S&P 500")["value"], self.market("S&P 500")["status"]), (5039.0, "close"))
        self.assertEqual(self.market("S&P 500")["change_value"], 0.02)
        euro = self.market("EUR/USD")
        self.assertEqual((euro["value"], euro["status"], euro["change_value"]), (1.102, "delayed", 0.18))
        oil = self.market("WTI")
        self.assertEqual((oil["value"], oil["contract"]["symbol"], oil["delay_minutes"]), (60.5, "CLH30.NYM", 10))
        self.assertEqual(oil["change_value"], 2.54)

    def test_no_point_in_time_warning_for_yahoo_sources(self):
        for source in self.snapshot["sources"]:
            if source["id"].startswith("YAHOO"):
                self.assertEqual(source["published_precision"], "exact", source["title"])

    def test_calendar_lines_are_understood(self):
        release = next(r for r in self.snapshot["releases"] if r["id"].startswith("US-CPI-YOY"))
        self.assertEqual((release["actual"], release["previous"], release["period"], release["consensus"]),
                         (3.1, 2.9, "2029-12", None))


if __name__ == "__main__":
    unittest.main()
