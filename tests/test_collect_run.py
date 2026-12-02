"""collect.run: a whole run on archived excerpts with a fake fetcher, extra collectors, command line. No network."""
import contextlib
import copy
import functools
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from market_intelligence.collect import run as module
from market_intelligence.collect.bundle import BUNDLE_VERSION, load_bundle, validate_bundle
from market_intelligence.collect.fetch import USER_AGENT, FetchError, Response
from market_intelligence.collect.run import collect, collectors, main
from market_intelligence.collect.store import RawStore
from market_intelligence.config import deep_merge, load_config
from market_intelligence.provenance import LOG_STATUSES
from market_intelligence.schema_v2 import find_advice

from tests.test_collect_parsers import boe_archive

FIXTURES = Path(__file__).parent / "fixtures" / "collect"
ASOF = datetime.fromisoformat("2026-12-02T08:00:00+01:00")
NOW = datetime.fromisoformat("2026-12-02T08:00:30+01:00")
DAY = date(2026, 12, 2)
ROUTES = (
    ("par-yield-curve-rates-2026", "ust_par_yield_2026.xml", "application/xml"),
    ("eurofxref-hist-90d", "ecb_eurofxref_90d.xml", "text/xml"),
    ("000000WT0202", "bundesbank_bund_2y.xml", "application/xml"),
    ("000000WT1010", "bundesbank_bund_10y.xml", "application/xml"),
    ("latest-yield-curve-data.zip", None, "application/x-zip-compressed"),
    ("historical/jgbcme_all", "mof_jgbcme_all.csv", "text/csv"),
    ("jgbcme.csv", "mof_jgbcme.csv", "text/csv"),
    ("press_all", "fed_press_all.xml", "text/xml"),
    ("rss/press", "ecb_press.xml", "application/rss+xml"),
    ("eventsIcal", "eurostat_calendar.ics", "text/plain"),
    ("prc_hicp_minr/M.RCH_A.TOTAL.EA", "eurostat_hicp.csv", "text/csv"),
    ("une_rt_m", "eurostat_unemployment.csv", "text/csv"),
    ("namq_10_gdp", "eurostat_gdp.csv", "text/csv"),
    ("sts_inpr_m", "eurostat_indprod.csv", "text/csv"),
)
RATE = {"decimals": 3, "unit": "%", "change_unit": "pb", "threshold": 2, "asset_class": "taux", "kind": "rate"}
V4 = {"instruments": {"extended_v4": {name: dict(RATE, label=name, id=name) for name in (
    "Bund 30Y", "Gilt 2Y", "Gilt 10Y", "Gilt 30Y", "JGB 2Y", "JGB 10Y", "JGB 30Y")}}}
# In these tests a v4 instrument is declared only when the test says so.
BARE = {"extended_v4": {}}


class FakeNetwork:
    """Serves the excerpts; anything else is a 404. Records the calls."""

    def __init__(self, changes=None):
        self.changes, self.calls = changes or {}, []

    def __call__(self, url, *, allowed_hosts, timeout_s, max_bytes, user_agent):
        self.calls.append((url, tuple(allowed_hosts), timeout_s, max_bytes, user_agent))
        for part, name, kind in ROUTES:
            if part in url:
                change = self.changes.get(part, lambda body: body)
                if isinstance(change, Exception):
                    raise change
                body = change((FIXTURES / name).read_bytes() if name else boe_archive())
                return Response(url, 200, kind, {"content-type": kind}, body, NOW)
        raise FetchError("réponse HTTP 404", "not_found", 404)


class RunCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = RawStore(self.folder / "raw")
        self.cfg = load_config()
        self.cfg["instruments"].update(copy.deepcopy(BARE))
        self.v4 = deep_merge(self.cfg, V4)

    def run_collect(self, network=None, cfg=None, asof=ASOF, now=NOW, day=DAY, extra=()):
        return collect(day, asof, cfg or self.cfg, self.store, now=now, fetcher=network or FakeNetwork(),
                       extra_collectors=extra)

    def entry(self, bundle, ident):
        return next(c for c in bundle["collectors"] if c["id"] == ident)

    def observed(self, bundle, instrument):
        return [o for o in bundle["observations"] if o["instrument"] == instrument]


class CollectTest(RunCase):
    def test_bundle_shape_and_validation(self):
        bundle = self.run_collect()
        self.assertEqual(bundle["bundle_version"], BUNDLE_VERSION)
        self.assertRegex(bundle["bundle_id"], r"^2026-12-02_0800_[0-9a-f]{8}$")
        self.assertEqual(bundle["edition"], {"date": "2026-12-02", "asof": "2026-12-02T08:00:00+01:00",
                                             "timezone": "Europe/Paris"})
        self.assertEqual(bundle["run"]["started_at"], "2026-12-02T08:00:30+01:00")
        self.assertRegex(bundle["run"]["config_hash"], r"^sha256:[0-9a-f]{64}$")
        self.assertEqual((bundle["checks"], bundle["series"]), ([], []))
        self.assertIsInstance(validate_bundle(bundle, self.store, self.cfg), list)
        self.assertEqual(json.loads(json.dumps(bundle)), bundle)

    def test_observations(self):
        bundle = self.run_collect()
        last = {name: self.observed(bundle, name)[-1] for name in ("UST 10Y", "EUR/USD", "Bund 10Y")}
        self.assertEqual({k: v["value"] for k, v in last.items()},
                         {"UST 10Y": 5.06, "EUR/USD": 1.0907, "Bund 10Y": 3.28})
        self.assertEqual((last["UST 10Y"]["unit"], last["UST 10Y"]["collector"]), ("%", "ust_par_yield"))
        self.assertEqual([o["observed_at"][:10] for o in self.observed(bundle, "UST 10Y")],
                         ["2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01"])
        for item in bundle["observations"]:
            self.assertIn(item["extract"], self.store.text(item["document"]))
            self.assertNotIn("after_cutoff", item)

    def test_documents(self):
        bundle = self.run_collect()
        docs = {d["source_id"]: d for d in bundle["documents"]}
        ust = docs["UST-YIELD"]
        self.assertEqual((ust["published_at"], ust["published_precision"]), ("2026-12-01T20:44:54+00:00", "exact"))
        self.assertEqual((ust["kind"], ust["http_status"], ust["collector"]), ("official", 200, "ust_par_yield"))
        self.assertEqual(docs["ECB-FX"]["published_at"], "2026-12-01")
        self.assertEqual(docs["ESTAT-CALENDAR"]["published_precision"], "unknown")
        self.assertEqual(self.store.meta(ust["sha256"])["url"], ust["url"])
        self.assertTrue(all(" - " in d["title"] for d in bundle["documents"]))

    def test_headlines_calendar_and_statistics(self):
        bundle = self.run_collect()
        titles = [h["title"] for h in bundle["headlines"]]
        self.assertTrue(any(t.startswith("Federal Reserve Board finalizes") for t in titles))
        self.assertIn("Unemployment", [c["title"] for c in bundle["calendar"]])
        stats = {s["id"]: s for s in bundle["statistics"]}
        self.assertEqual((stats["EZ-HICP-YOY"]["actual"], stats["EZ-HICP-YOY"]["zone"]), (3.7, "Zone euro"))
        self.assertNotIn("after_cutoff", stats["EZ-HICP-YOY"])

    def test_after_cutoff_items_stay_marked(self):
        bundle = self.run_collect()
        late = [h for h in bundle["headlines"] if h.get("after_cutoff")]
        self.assertEqual({h["published_at"][:10] for h in late}, {"2026-12-02"})
        stats = {s["id"]: s for s in bundle["statistics"]}
        self.assertTrue(stats["EZ-UNEMPLOYMENT"]["after_cutoff"])
        self.assertTrue(any("postérieur" in w for w in validate_bundle(bundle, self.store, self.cfg)))

    def test_point_in_time_of_an_earlier_edition(self):
        asof = datetime.fromisoformat("2026-12-01T08:00:00+01:00")
        bundle = self.run_collect(asof=asof, day="2026-12-01", cfg=self.v4)
        marked = {(o["instrument"][:3], o["observed_at"][:10]) for o in bundle["observations"] if o.get("after_cutoff")}
        # The curve of 30 November of the Bank of England, and the JGB of 1 December, were not public yet.
        self.assertEqual(marked, {("UST", "2026-12-01"), ("EUR", "2026-12-01"), ("Bun", "2026-12-01"),
                                  ("JGB", "2026-12-01"), ("Gil", "2026-11-30")})
        doc = next(d for d in bundle["documents"] if d["source_id"] == "ECB-FX")
        self.assertEqual(doc["published_at"], "2026-11-30")
        validate_bundle(bundle, self.store, self.cfg | self.v4)

    def test_unknown_instruments_are_ignored_with_a_note(self):
        cfg = deep_merge(self.cfg, {"collect": {"collectors": {"ecb_fx": {"instruments": {"EUR/GBP": "GBP"}}}}})
        bundle = self.run_collect(cfg=cfg)
        self.assertNotIn("EUR/GBP", {o["instrument"] for o in bundle["observations"]})
        note = next(e["note"] for e in bundle["log"] if e["collector"] == "ecb_fx")
        self.assertIn("EUR/GBP", note)
        self.assertEqual(self.entry(bundle, "mof_jgb")["status"], "skipped")
        self.assertIn("JGB 10Y", self.entry(bundle, "mof_jgb")["notes"][0])
        self.assertIn("Bund 30Y", self.entry(bundle, "bundesbank")["notes"][0])
        self.assertEqual(self.entry(bundle, "bundesbank")["instruments"], ["Bund 2Y", "Bund 10Y"])

    def test_no_request_for_unknown_instruments(self):
        network = FakeNetwork()
        self.run_collect(network)
        urls = [c[0] for c in network.calls]
        self.assertFalse(any("mof.go.jp" in u or "WT3030" in u or "bankofengland" in u for u in urls))

    def test_the_instruments_of_0_4_are_collected(self):
        bundle = self.run_collect(cfg=self.v4)
        self.assertEqual([(o["value"], o["observed_at"]) for o in self.observed(bundle, "JGB 10Y")][-1],
                         (2.724, "2026-12-01T15:00:00+09:00"))
        self.assertEqual(len(self.observed(bundle, "JGB 10Y")), 5)
        self.assertEqual(self.entry(bundle, "mof_jgb")["documents"], 2)
        self.assertEqual(self.observed(bundle, "Gilt 10Y")[-1]["value"], 5.2345678901234567)
        self.assertEqual(self.entry(bundle, "boe_gilts")["instruments"], ["Gilt 2Y", "Gilt 10Y", "Gilt 30Y"])
        validate_bundle(bundle, self.store, self.v4)

    def test_one_download_per_url_and_configured_limits(self):
        network = FakeNetwork()
        self.run_collect(network)
        urls = [c[0] for c in network.calls]
        self.assertEqual(len(urls), len(set(urls)))
        _, hosts, timeout_s, max_bytes, agent = network.calls[0]
        self.assertEqual((hosts, timeout_s, max_bytes, agent),
                         (("home.treasury.gov",), 20, 8000000, USER_AGENT))
        network = FakeNetwork()
        self.run_collect(network, cfg=deep_merge(self.cfg, {"collect": {"user_agent": "demo/1"}}))
        self.assertEqual({c[4] for c in network.calls}, {"demo/1"})

    def test_log_statuses_and_times(self):
        bundle = self.run_collect()
        for entry in bundle["log"]:
            self.assertIn(entry["status"], LOG_STATUSES)
            self.assertTrue(entry["url"].startswith("https://"))
            self.assertIsNone(find_advice(entry["note"] or ""))
        missing = [e for e in bundle["log"] if "rates-2025" in e["url"]]
        self.assertEqual([e["status"] for e in missing], ["not_found"])

    def test_an_early_start_or_a_wrong_day_is_refused(self):
        early = ASOF - timedelta(minutes=1)
        for kw, word in (({"now": early}, "avant l'heure d'arrêt"), ({"day": "2026-12-03"}, "jour de l'édition"),
                         ({"asof": datetime(2026, 12, 2, 8)}, "fuseau")):
            with self.subTest(word), self.assertRaisesRegex(ValueError, word):
                self.run_collect(**kw)

    def test_a_second_run_gives_another_bundle_and_rewrites_nothing(self):
        first = self.run_collect()
        files = {p: p.stat().st_mtime_ns for p in (self.folder / "raw").rglob("*") if p.is_file()}
        second = self.run_collect(now=lambda: NOW + timedelta(minutes=5))
        self.assertNotEqual(first["bundle_id"], second["bundle_id"])
        for path, stamp in files.items():
            self.assertEqual(path.stat().st_mtime_ns, stamp)

    def test_the_configuration_given_is_not_modified(self):
        before = copy.deepcopy(self.v4)
        self.run_collect(cfg=self.v4)
        self.assertEqual(self.v4, before)


class FailureTest(RunCase):
    def test_one_failing_collector_never_stops_the_others(self):
        bundle = self.run_collect(FakeNetwork({
            "par-yield-curve-rates-2026": FetchError("réponse HTTP 403", "blocked", 403),
            "eurofxref-hist-90d": lambda body: b"<html>maintenance</html>"}))
        self.assertEqual(self.entry(bundle, "ust_par_yield")["status"], "failed")
        self.assertEqual(self.entry(bundle, "ecb_fx")["status"], "failed")
        self.assertTrue(self.observed(bundle, "Bund 10Y"))
        statuses = {e["url"]: e["status"] for e in bundle["log"]}
        self.assertEqual([s for u, s in statuses.items() if "rates-2026" in u], ["blocked"])
        self.assertEqual([s for u, s in statuses.items() if "eurofxref" in u], ["failed"])
        warnings = validate_bundle(bundle, self.store, self.cfg)
        self.assertIn("source critique indisponible : UST-YIELD", warnings)

    def test_a_document_is_archived_even_when_it_cannot_be_read(self):
        bundle = self.run_collect(FakeNetwork({"eurofxref-hist-90d": lambda body: b"<html>maintenance</html>"}))
        doc = next(d for d in bundle["documents"] if d["source_id"] == "ECB-FX")
        self.assertEqual(self.store.get(doc["sha256"]), b"<html>maintenance</html>")

    def test_unexpected_errors_are_contained(self):
        with mock.patch("market_intelligence.collect.ust.parse", side_effect=RuntimeError("bug")):
            bundle = self.run_collect()
        self.assertEqual(self.entry(bundle, "ust_par_yield")["status"], "failed")
        self.assertIn("RuntimeError", self.entry(bundle, "ust_par_yield")["errors"][0])
        with mock.patch("market_intelligence.collect.ust.requests", side_effect=KeyError("url")):
            bundle = self.run_collect()
        self.assertEqual(self.entry(bundle, "ust_par_yield")["status"], "failed")
        self.assertTrue(self.observed(bundle, "EUR/USD"))

    def test_an_error_of_the_machine_never_prints_a_local_path(self):
        error = PermissionError(5, "Accès refusé", r"C:\Users\quelqu'un\raw\ab")
        with mock.patch("market_intelligence.collect.ust.parse", side_effect=error):
            text = json.dumps(self.run_collect(), ensure_ascii=False)
        self.assertIn("Accès refusé", text)
        self.assertNotIn("quelqu'un", text)

    def test_an_unexpected_error_of_one_fetch_stops_its_collector_only(self):
        bundle = self.run_collect(FakeNetwork({"par-yield-curve-rates-2026": RuntimeError("inattendu")}))
        self.assertEqual(self.entry(bundle, "ust_par_yield")["status"], "failed")
        self.assertTrue(self.observed(bundle, "Bund 10Y"))

    def test_an_item_without_proof_is_refused_not_kept(self):
        real = module.importlib.import_module("market_intelligence.collect.ecb_fx").parse

        def wrong(*args, **kwargs):
            parsed = real(*args, **kwargs)
            parsed.items[0].data["value"] = 9.9999
            return parsed
        with mock.patch("market_intelligence.collect.ecb_fx.parse", wrong):
            bundle = self.run_collect()
        self.assertEqual(self.entry(bundle, "ecb_fx")["status"], "partial")
        self.assertNotIn(9.9999, [o["value"] for o in bundle["observations"]])
        validate_bundle(bundle, self.store, self.cfg)

    def test_partial_when_one_document_is_missing(self):
        bundle = self.run_collect(FakeNetwork({"000000WT0202": FetchError("erreur réseau : délai")}))
        entry = self.entry(bundle, "bundesbank")
        self.assertEqual(entry["status"], "partial")
        self.assertTrue(entry["errors"][0].startswith("Bund 2Y : erreur réseau"))

    def test_unknown_module_is_refused(self):
        cfg = deep_merge(self.cfg, {"collect": {"collectors": {"x": {"enabled": True, "module": "os"}}}})
        network = FakeNetwork()
        with self.assertRaisesRegex(ValueError, "module inconnu"):
            self.run_collect(network, cfg=cfg)
        self.assertEqual(network.calls, [])

    def test_disabled_collector(self):
        cfg = deep_merge(self.cfg, {"collect": {"collectors": {"ust_par_yield": {"enabled": False}}}})
        self.assertNotIn("ust_par_yield", [ident for ident, _, _ in collectors(cfg)])

    def test_delay_between_two_requests_to_a_host(self):
        network = module._Network(module.fetch, self.cfg["collect"])
        with mock.patch.object(module.time, "sleep") as sleep:
            network._wait("www.ecb.europa.eu")
            network._wait("home.treasury.gov")
            network._wait("www.ecb.europa.eu")
        self.assertEqual(sleep.call_count, 1)
        self.assertGreater(sleep.call_args.args[0], 4)


class ExtraCollectorTest(RunCase):
    """Callables ``(ctx) -> partial bundle`` merged into the bundle, each one isolated."""

    LINE = "2026-12-01;7000.5;7010.25;6990.1;7005.75"

    def partial(self, ctx, ident="yahoo", **changes):
        """FICTITIOUS partial bundle: one document, one observation, one series."""
        text = "EXEMPLE FICTIF " + ident + "\n" + self.LINE + "\n"
        sha = ctx.store.put(text.encode(), {"url": "https://example.org/" + ident, "content_type": "text/csv"}, "csv")
        document = {"sha256": sha, "url": "https://example.org/" + ident, "source_id": ident.upper(),
                    "title": "Fournisseur fictif - Cours", "publisher": "Fournisseur fictif", "kind": "aggregator",
                    "published_at": None, "published_precision": "unknown", "retrieved_at": ctx.now().isoformat(),
                    "http_status": 200, "content_type": "text/csv", "collector": ident}
        observation = {"instrument": "S&P 500", "value": 7005.75, "unit": "", "data_type": "close", "contract": None,
                       "observed_at": "2026-12-01T16:00:00-05:00", "asof_precision": "convention",
                       "vintage": "2026-12-01", "document": sha, "extract": self.LINE, "collector": ident}
        series = {"instrument": "S&P 500", "ticker": "^X", "name": "S&P 500", "role": "market", "kind": "ohlcv",
                  "unit": "", "currency": "USD", "data_type": "close", "tz": "America/New_York",
                  "close_time": "16:00", "contract": None, "sector": None, "index": None, "document": sha,
                  "collector": ident}
        log = {"url": "https://example.org/" + ident, "at": ctx.now().isoformat(), "status": "ok",
               "collector": ident, "note": None}
        part = {"collectors": [{"id": ident, "version": "1", "status": "ok", "errors": []}], "documents": [document],
                "observations": [observation], "series": [series], "headlines": [], "calendar": [],
                "statistics": [], "log": [log]}
        for key, change in changes.items():
            change(part[key][0])
        return part

    def test_context(self):
        seen = []
        self.run_collect(cfg=self.v4, extra=[lambda ctx: seen.append(ctx) or {}])
        ctx = seen[0]
        self.assertEqual((ctx.edition_date, ctx.asof, ctx.store), (DAY, ASOF, self.store))
        self.assertEqual((ctx.now(), ctx.run), (NOW, {"started_at": NOW, "ended_at": None}))
        self.assertIn("JGB 10Y", ctx.cfg["instruments"]["extended"])
        self.assertIs(ctx["asof"], ctx.asof)
        with self.assertRaises(AttributeError):
            ctx.unknown
        for word in ("edition_date", "asof", "cfg", "store", "now", "run", "started_at"):
            self.assertIn("``" + word if word != "started_at" else '"started_at"', collect.__doc__)

    def test_merge(self):
        bundle = self.run_collect(extra=[self.partial])
        entry = self.entry(bundle, "yahoo")
        self.assertEqual((entry["status"], entry["documents"], entry["observations"], entry["series"]),
                         ("ok", 1, 1, 1))
        self.assertEqual(self.observed(bundle, "S&P 500")[0]["value"], 7005.75)
        self.assertEqual(bundle["series"][0]["ticker"], "^X")
        self.assertEqual([e["status"] for e in bundle["log"] if e["collector"] == "yahoo"], ["ok"])
        self.assertTrue(self.observed(bundle, "UST 10Y"))
        self.assertEqual(validate_bundle(bundle, self.store, self.cfg),
                         validate_bundle(self.run_collect(), self.store, self.cfg))
        self.assertEqual(json.loads(json.dumps(bundle)), bundle)

    def test_failures_are_isolated(self):
        def broken(ctx):
            raise RuntimeError("bug")

        def other(ctx):
            return ["liste"]
        bundle = self.run_collect(extra=[broken, other, self.partial])
        self.assertEqual(self.entry(bundle, "broken")["errors"], ["RuntimeError : bug"])
        self.assertEqual((self.entry(bundle, "broken")["status"], self.entry(bundle, "other")["status"]),
                         ("failed", "failed"))
        self.assertEqual(self.entry(bundle, "yahoo")["status"], "ok")
        self.assertTrue(self.observed(bundle, "EUR/USD"))
        validate_bundle(bundle, self.store, self.cfg)

    def test_a_refused_item_does_not_discard_the_others(self):
        cases = {"observations": lambda o: o.update(value=1.0), "series": lambda s: s.update(rows=[1]),
                 "log": lambda e: e.update(status="parfait")}
        for key, change in cases.items():
            with self.subTest(key):
                bundle = self.run_collect(extra=[lambda ctx: self.partial(ctx, **{key: change})])
                entry = self.entry(bundle, "yahoo")
                self.assertEqual((entry["status"], len(entry["errors"])), ("partial", 1))
                validate_bundle(bundle, self.store, self.cfg)

    def test_a_refused_document_takes_its_items_with_it(self):
        bundle = self.run_collect(extra=[lambda ctx: self.partial(
            ctx, documents=lambda d: d.update(url="http://example.org"))])
        entry = self.entry(bundle, "yahoo")
        self.assertEqual((entry["status"], entry["documents"], entry["observations"]), ("failed", 0, 0))
        self.assertEqual(self.observed(bundle, "S&P 500"), [])
        validate_bundle(bundle, self.store, self.cfg)

    def test_late_items_are_marked_by_the_code(self):
        bundle = self.run_collect(extra=[lambda ctx: self.partial(
            ctx, observations=lambda o: o.update(observed_at="2026-12-02T08:00:10+01:00"))])
        self.assertTrue(self.observed(bundle, "S&P 500")[0]["after_cutoff"])
        validate_bundle(bundle, self.store, self.cfg)

    def test_unknown_blocks_and_orphans_are_reported(self):
        def odd(ctx):
            part = self.partial(ctx)
            part["observations"].append(dict(part["observations"][0], collector="ecb_fx"))
            return part | {"prices": [1]}
        errors = self.entry(self.run_collect(extra=[odd]), "yahoo")["errors"]
        self.assertTrue(any("prices" in e for e in errors))
        self.assertTrue(any("sans collecteur" in e for e in errors))

    def test_an_identifier_already_taken_is_refused(self):
        bundle = self.run_collect(extra=[lambda ctx: self.partial(ctx, "ecb_fx")])
        self.assertEqual(len([c for c in bundle["collectors"] if c["id"] == "ecb_fx"]), 1)
        self.assertIn("déjà pris", self.entry(bundle, "<lambda>")["errors"][0])
        validate_bundle(bundle, self.store, self.cfg)

    def test_default_identifier_and_window(self):
        def named(ctx):
            part = self.partial(ctx, "named")
            part["documents"][0]["retrieved_at"] = "2026-12-02T08:05:00+01:00"
            del part["collectors"]
            return part
        bundle = self.run_collect(extra=[named])
        self.assertEqual(self.entry(bundle, "named")["status"], "ok")
        self.assertEqual(bundle["run"]["ended_at"], "2026-12-02T08:05:00+01:00")
        validate_bundle(bundle, self.store, self.cfg)

    def test_a_reading_in_the_last_second_stays_in_the_window(self):
        moment = NOW.replace(microsecond=900000)
        bundle = self.run_collect(now=lambda: moment, extra=[self.partial])
        self.assertEqual(bundle["run"]["ended_at"], "2026-12-02T08:00:31+01:00")
        self.assertEqual(self.entry(bundle, "yahoo")["status"], "ok")
        validate_bundle(bundle, self.store, self.cfg)

    def test_calendar_entry_dated_in_another_zone(self):
        def agenda(ctx):
            part = self.partial(ctx, "agenda")
            part["calendar"] = [{"title": "EXEMPLE FICTIF", "publisher": "Fournisseur fictif", "time_verified": True,
                                 "start": "2026-12-02T00:30:00+01:00", "zone": "États-Unis", "importance": "low",
                                 "url": "https://example.org", "document": part["documents"][0]["sha256"],
                                 "extract": "EXEMPLE FICTIF agenda\n2026-12-01", "collector": "agenda"}]
            return part
        bundle = self.run_collect(extra=[agenda])
        self.assertEqual([c["title"] for c in bundle["calendar"] if c["collector"] == "agenda"], ["EXEMPLE FICTIF"])
        validate_bundle(bundle, self.store, self.cfg)

    def test_headlines_and_statistics(self):
        def press(ctx):
            part = self.partial(ctx, "press")
            sha = part["documents"][0]["sha256"]
            part["headlines"] = [{"title": "EXEMPLE FICTIF", "publisher": "Fournisseur fictif", "lang": "fr",
                                  "published_at": at, "published_precision": precision, "url": "https://example.org/" + at,
                                  "document": sha, "extract": "EXEMPLE FICTIF press", "collector": "press"}
                                 for at, precision in (("2026-12-02T07:00:00+01:00", "exact"),
                                                       ("2026-12-02T08:30:00+01:00", "exact"),
                                                       ("2026-12-03", "date"))]
            return part
        bundle = self.run_collect(extra=[press])
        found = {h["published_at"]: h.get("after_cutoff", False) for h in bundle["headlines"]
                 if h["collector"] == "press"}
        self.assertEqual(found, {"2026-12-02T07:00:00+01:00": False, "2026-12-02T08:30:00+01:00": True,
                                 "2026-12-03": True})
        validate_bundle(bundle, self.store, self.cfg)


class CliTest(RunCase):
    def run_main(self, network, *args):
        out, err = io.StringIO(), io.StringIO()
        fake = functools.partial(collect, now=lambda: NOW, fetcher=network)
        argv = ["--date", "2026-12-02", "--raw-dir", str(self.folder / "raw"),
                "--out", str(self.folder / "bundle.json"), *args]
        with mock.patch.object(module, "collect", fake), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_success(self):
        code, out, _ = self.run_main(FakeNetwork())
        self.assertEqual(code, 0)
        bundle = load_bundle(self.folder / "bundle.json")
        self.assertEqual(bundle["edition"]["asof"], "2026-12-02T08:00:00+01:00")
        for entry in bundle["collectors"]:
            self.assertEqual(sum(line.startswith(entry["id"] + " : ") for line in out.splitlines()), 1)
        self.assertIn("ust_par_yield : partiel", out)
        self.assertIn("observation(s)", out)
        self.assertIsNone(find_advice(out))

    def test_no_observation(self):
        def down(url, **kwargs):
            raise FetchError("erreur réseau : délai")
        code, out, _ = self.run_main(down)
        self.assertEqual(code, 1)
        self.assertIn("ust_par_yield : échec", out)
        self.assertEqual(load_bundle(self.folder / "bundle.json")["observations"], [])

    def test_refused_before_the_cutoff(self):
        code, _, err = self.run_main(FakeNetwork(), "--cutoff", "09:30")
        self.assertEqual(code, 1)
        self.assertIn("avant l'heure d'arrêt", err)
        self.assertFalse((self.folder / "bundle.json").exists())

    def test_config_option(self):
        path = self.folder / "c.toml"
        path.write_text("[collect.collectors.ust_par_yield]\nenabled = false\n", encoding="utf-8")
        code, out, _ = self.run_main(FakeNetwork(), "--config", str(path))
        self.assertEqual(code, 0)
        self.assertNotIn("ust_par_yield", out)


class ConfigurationTest(unittest.TestCase):
    """Rules on the packaged [collect] section: official hosts over https, never a prohibited site."""

    FORBIDDEN = ("stoxx.com", "nasdaq.com", "euronext.com", "cmegroup.com", "yahoo", "investing.com", "bls.gov",
                 "_iadb", "stlouisfed", "tradingeconomics", "tradingview")

    def setUp(self):
        self.section = load_config()["collect"]

    def test_hosts(self):
        for ident, settings, _ in collectors(load_config()):
            urls = [settings[k] for k in ("url", "history_url", "calendar_url", "page") if k in settings]
            self.assertTrue(urls, ident)
            for url in urls:
                self.assertTrue(url.startswith("https://"), url)
                self.assertIn(url.split("/")[2], settings["allowed_hosts"])
                self.assertFalse(any(name in url.casefold() for name in self.FORBIDDEN), url)

    def test_fields(self):
        ids = []
        for ident, settings, loaded in collectors(load_config()):
            self.assertTrue(loaded.VERSION)
            self.assertEqual(settings["kind"], "official", ident)
            self.assertTrue(settings["title"].startswith(settings["publisher"] + " - "), ident)
            ids.append(settings["source_id"])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(set(self.section["critical_sources"]), set(ids))

    def test_statistics_belong_to_a_collector(self):
        for ident, conf in self.section["statistics"].items():
            self.assertIn(conf["collector"], self.section["collectors"], ident)
            self.assertIn(conf["importance"], ("high", "medium", "low"))

    def test_priorities_name_a_collector_and_its_data_type(self):
        known = set(self.section["collectors"]) | {"yahoo"}
        for code, wanted in self.section["priority"].items():
            for entry in wanted:
                name, _, data_type = entry.partition(":")
                self.assertIn(name, known, code)
                self.assertIn(data_type, ("spot", "reference_rate", "yield_curve", "bond_yield"), code)

    def test_local_data_stays_out_of_git(self):
        ignored = (Path(__file__).parent.parent / ".gitignore").read_text(encoding="utf-8").split()
        for path in (self.section["raw_dir"], self.section["out"]):
            self.assertIn(path.split("/")[0] + "/", ignored)

    def test_console_script(self):
        text = (Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('market-intelligence-collect = "market_intelligence.collect.run:main"', text)


if __name__ == "__main__":
    unittest.main()
