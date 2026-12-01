"""The complete 0.3 demo (examples/demo_snapshot_v3.json): every block of ARCHITECTURE_CIBLE §2,
entirely fictitious, valid without any unexpected warning, built and rendered."""
import copy
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from market_intelligence import config, crossasset, learning, macro, portfolio_intel, scenarios, sectors
from market_intelligence.config import load_config
from market_intelligence.engine import MARKETS, build_report, parse_time, validate
from market_intelligence.markdown import render_markdown
from market_intelligence.pdf import render_pdf
from market_intelligence.provenance import describe, evidence_origins, independent_origins

from tests.helpers import DEMO, DEMO_V3_FULL, strip_v02

DEMO_PATH = Path(__file__).resolve().parents[1] / "examples" / "demo_snapshot_v3.json"
CFG = None

# The only warning left, on purpose: the research runs from 8h14 to 8h25 for data stopped at 8h00,
# the normal production case that the rule displays (ARCHITECTURE_CIBLE §2.1).
EXPECTED_WARNINGS = ["recherche terminée après le cutoff (données arrêtées à 8h00, collecte jusqu'à 8h25)"]

# The checks of the 0.3 modules (signature of schema_v3.MODULE_CHECKS), run directly so that the demo
# stays warning-free whichever of them is registered in schema_v3.
MODULE_CHECKS = (
    ("releases", macro.check_releases),
    ("markets_ext", crossasset.check_markets_ext),
    ("cross_asset", crossasset.check_readings),
    ("scenarios", scenarios.check_scenarios),
    ("sectors", lambda data, sources, cutoff, cfg: sectors.check_sectors(data, sources, cfg)),
    ("opportunities", sectors.check_opportunities),
    ("resolutions", learning.check_resolutions),
    ("portfolio", portfolio_intel.check_portfolio),
)


def setUpModule():
    global CFG
    with mock.patch.dict(os.environ):
        os.environ.pop(config.ENV_VAR, None)
        CFG = load_config()


def demo():
    return copy.deepcopy(DEMO_V3_FULL)


def sources_of(data):
    return {s["id"]: s for s in data["sources"]}


def cutoff_of(data):
    return parse_time(data["edition"]["asof"])


def valued(items):
    return [m for m in items if m.get("value") is not None]


class TestValidation(unittest.TestCase):
    def test_demo_is_a_synthetic_v03_snapshot(self):
        d = demo()
        self.assertEqual(d["schema_version"], "0.3")
        self.assertIs(d["synthetic"], True)

    def test_validates_with_only_the_expected_warning(self):
        self.assertEqual(validate(demo(), CFG), EXPECTED_WARNINGS)

    def test_every_module_check_passes_without_warning(self):
        d = demo()
        for block, check in MODULE_CHECKS:
            with self.subTest(block=block):
                self.assertEqual(check(d, sources_of(d), cutoff_of(d), CFG), [])

    def test_validation_does_not_change_the_snapshot(self):
        d = demo()
        validate(d, CFG)
        self.assertEqual(d, DEMO_V3_FULL)


class TestBuild(unittest.TestCase):
    def setUp(self):
        self.report = build_report(demo(), CFG)

    def test_report_carries_the_03_blocks(self):
        r = self.report
        self.assertEqual(r["schema_version"], "0.3")
        self.assertEqual(r["quality_warnings"], EXPECTED_WARNINGS)
        for key in ("markets_ext", "releases", "sectors", "resolutions"):
            with self.subTest(key=key):
                self.assertEqual(r[key], DEMO_V3_FULL[key])
        self.assertEqual(r["cross_asset"], DEMO_V3_FULL["cross_asset"])
        self.assertEqual(r["opportunities"], DEMO_V3_FULL["opportunities"])

    def test_report_stays_research_only(self):
        self.assertIs(self.report["research_only"], True)
        self.assertIs(self.report["orders_enabled"], False)
        self.assertEqual(self.report["portfolio"]["status"], "inaccessible")

    def test_provenance_is_computed_for_every_valued_market(self):
        codes = [m["instrument"] for m in valued(DEMO_V3_FULL["markets"] + DEMO_V3_FULL["markets_ext"])]
        self.assertEqual(sorted(self.report["provenance"]), sorted(codes))

    def test_confidence_levels_follow_the_evidence(self):
        levels = {code: p["confidence"]["level"] for code, p in self.report["provenance"].items()}
        self.assertEqual(levels["S&P 500"], "élevée")       # two independent origins agree
        self.assertEqual(levels["UST 2Y"], "élevée")        # official source, conventional time
        self.assertEqual(levels["Brent"], "moyenne")        # two relays of one origin: a single origin
        self.assertEqual(levels["Gold"], "faible")          # contradicted, gap documented
        self.assertEqual(levels["US HY OAS"], "faible")     # estimate

    def test_markdown_renders(self):
        text = render_markdown(self.report)
        self.assertIn("EXEMPLE", text)

    def test_pdf_renders(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "demo.pdf"
            render_pdf(self.report, out)
            self.assertGreater(out.stat().st_size, 0)


class TestAnalysis(unittest.TestCase):
    """The analysis modules run on the demo and give the readings its texts rely on."""

    def setUp(self):
        self.d = demo()
        self.by_code = crossasset.all_markets(self.d)

    def test_every_configured_spread_is_computed(self):
        spreads = crossasset.derived(self.by_code, CFG)
        self.assertEqual([s["code"] for s in spreads], [e["code"] for e in CFG["derived"]])

    def test_regime_is_determined(self):
        self.assertEqual(crossasset.regime(self.by_code, CFG)["label"], "Appétit pour le risque")

    def test_comovements_run_without_history(self):
        moves = {m["name"]: m for m in crossasset.comovements(self.by_code, CFG)}
        self.assertEqual(moves["Révision monétaire restrictive"]["match"], "oui")
        self.assertIs(moves["Révision monétaire restrictive"]["concomitance"]["ok"], False)
        self.assertTrue(all(m["statistics"]["insufficient"] for m in moves.values()))

    def test_coverage_lists_the_extended_instruments_not_collected(self):
        cov = crossasset.coverage(self.d, CFG)
        unavailable = [m["instrument"] for m in self.d["markets_ext"] if m.get("value") is None]
        labels = [CFG["instruments"]["extended"][code]["label"] for code in unavailable]
        self.assertTrue(set(labels) <= set(cov["missing"]))
        self.assertEqual(len(cov["collected"]), len(valued(self.d["markets_ext"])))

    def test_release_rows_are_built(self):
        rows = macro.release_rows(self.d["releases"])
        self.assertEqual([r["status_label"] for r in rows], ["publié"] * 3 + ["à venir"] * 3)

    def test_sector_and_opportunity_views_are_built(self):
        self.assertEqual(len(sectors.sectors_view(self.d)), 4)
        view = sectors.opportunities_view(self.d, CFG)
        self.assertEqual((view["status"], view["items"]), ("none", []))
        self.assertEqual(view["label"], sectors.OPPORTUNITY_LABEL)


class TestBlocks(unittest.TestCase):
    """Each block of ARCHITECTURE_CIBLE §2 is present, with the cases the demo is meant to show."""

    def setUp(self):
        self.d = demo()
        self.sources = sources_of(self.d)

    def test_edition_collection(self):
        e = self.d["edition"]
        coll = e["collection"]
        for key in ("started_at", "ended_at", "pages_opened", "budget_pages", "log"):
            with self.subTest(key=key):
                self.assertIsNotNone(coll.get(key))
        self.assertLessEqual(parse_time(coll["started_at"]), parse_time(coll["ended_at"]))
        self.assertLessEqual(parse_time(coll["ended_at"]), parse_time(e["produced_at"]))
        self.assertLessEqual(coll["pages_opened"], coll["budget_pages"])
        self.assertTrue({"ok", "paywall", "summary_only", "failed"} <= {x["status"] for x in coll["log"]})
        self.assertIsNotNone(e.get("period_start"))

    def test_sources_cover_every_class_and_field(self):
        items = self.d["sources"]
        self.assertEqual({s["kind"] for s in items}, {"official", "press", "aggregator", "calendar", "estimate"})
        for s in items:
            with self.subTest(source=s["id"]):
                for key in ("origin", "published_precision", "retrieved_at", "read_mode"):
                    self.assertIn(key, s)
                self.assertTrue(s["url"].startswith("https://example.org/"))
        self.assertEqual({s["published_precision"] for s in items}, {"exact", "date", "unknown"})
        self.assertEqual({s["read_mode"] for s in items}, {"verbatim", "browser", "summary"})

    def test_two_relays_of_one_origin_count_once(self):
        by_origin = {}
        for s in self.d["sources"]:
            by_origin.setdefault(s["origin"], []).append(s)
        relays = [group for group in by_origin.values()
                  if len(group) >= 2 and len({s["title"].partition(" - ")[0] for s in group}) >= 2]
        self.assertTrue(relays, "au moins deux relais (organismes différents) d'une même origine")
        self.assertEqual(len(independent_origins([s["id"] for s in relays[0]], self.sources, CFG)), 1)

    def test_markets_hold_the_twelve_instruments_with_their_provenance(self):
        markets = self.d["markets"]
        self.assertEqual([m["instrument"] for m in markets], list(MARKETS))
        for m in valued(markets):
            with self.subTest(market=m["instrument"]):
                for key in ("data_type", "asof_precision", "change_origin", "verification", "extract"):
                    self.assertIn(key, m)
                if m["data_type"] in ("settlement", "future_last"):
                    self.assertRegex(m["contract"]["month"], r"^\d{4}-\d{2}$")
        self.assertTrue([m for m in markets if m.get("value") is None and m["status"] == "unavailable"])
        self.assertTrue([m for m in markets if m.get("changes", {}).get("1w") and m["changes"].get("1m")])
        self.assertTrue([m for m in valued(markets) if m["data_type"] == "settlement"])
        self.assertTrue([m for m in valued(markets) if m["change_origin"] == "computed"])

    def test_verification_cases(self):
        markets = valued(self.d["markets"])
        status = {m["instrument"]: m["verification"]["status"] for m in markets}
        self.assertTrue({"confirmed", "single_source", "contradicted"} <= set(status.values()))
        confirmed_by_two = [m for m in markets if m["verification"]["status"] == "confirmed"
                            and self.sources[m["source_id"]]["kind"] != "official"
                            and len(evidence_origins(m, self.sources, CFG)) >= 2]
        self.assertTrue(confirmed_by_two, "une confirmation par deux origines indépendantes")
        contradicted = [m for m in markets if m["verification"]["status"] == "contradicted"]
        self.assertTrue(all(m["verification"]["discrepancy"] for m in contradicted))

    def test_extended_markets(self):
        ext = self.d["markets_ext"]
        codes = {m["instrument"] for m in ext}
        self.assertGreaterEqual(len(ext), 10)
        self.assertTrue({"DXY", "UST 30Y", "VIX", "US HY OAS"} <= codes)
        self.assertGreaterEqual(len([m for m in ext if m.get("value") is None]), 2)
        self.assertTrue(codes <= set(CFG["instruments"]["extended"]))

    def test_releases(self):
        published = [r for r in self.d["releases"] if r["status"] == "published"]
        upcoming = [r for r in self.d["releases"] if r["status"] == "upcoming"]
        self.assertEqual((len(published), len(upcoming)), (3, 3))
        for r in published:
            with self.subTest(release=r["id"]):
                for key in ("consensus", "previous", "reaction", "priced_in", "interpretation"):
                    self.assertIsNotNone(r.get(key))
        self.assertTrue([r for r in published if r.get("revised_previous") is not None])
        better_but_short = [r for r in published if macro.change_vs_previous(r) > 0 and macro.surprise(r) < 0]
        self.assertTrue(better_but_short, "meilleure que le précédent mais inférieure au consensus")
        self.assertTrue(all(r.get("actual") is None for r in upcoming))

    def test_readings_one_of_each_kind(self):
        readings = self.d["cross_asset"]["readings"]
        self.assertEqual(sorted(r["kind"] for r in readings), ["attributed", "correlation", "hypothesis"])
        hypothesis = next(r for r in readings if r["kind"] == "hypothesis")
        self.assertTrue(hypothesis["alternatives"])

    def test_risks_and_scenarios(self):
        risks = self.d["risks"]
        self.assertEqual(len(risks), 3)
        views = [scenarios.scenario_view(r, "0.3") for r in risks]
        self.assertTrue(all([s["key"] for s in v["scenarios"]] == list(scenarios.KEYS) for v in views))
        self.assertEqual(sorted(v["probabilities_given"] for v in views), [False, True, True])
        without = next(v for v in views if not v["probabilities_given"])
        self.assertEqual(without["note"], scenarios.NO_PROBABILITY_NOTE)
        self.assertTrue(all(sc.get("probability") is None
                            for r in risks if r is risks[views.index(without)]
                            for sc in r["scenarios"].values()))

    def test_sectors_and_opportunities(self):
        names = [s["name"] for s in self.d["sectors"]]
        self.assertEqual(len(names), 4)
        self.assertTrue(set(names) <= set(CFG["sectors"]["names"]))
        self.assertEqual(self.d["opportunities"]["status"], "none")
        self.assertTrue(self.d["opportunities"]["statement"].strip())

    def test_page_one_and_calendar_blocks(self):
        d = self.d
        self.assertTrue(d["diagnostic"]["text"] and d["diagnostic"]["source_ids"])
        self.assertIn(d["key_event"]["event_index"], (0, 1, 2))
        for key in ("watchlist", "morning", "agenda", "summary", "macro", "resolutions"):
            with self.subTest(key=key):
                self.assertTrue(d[key])
        self.assertEqual(len(d["events"]), 3)

    def test_portfolio_is_inaccessible(self):
        p = self.d["portfolio"]
        self.assertEqual(p["status"], "inaccessible")
        self.assertFalse(p.get("positions"))
        self.assertIsNone(p.get("nav"))


class TestFictitious(unittest.TestCase):
    """Nothing real in the demo: fictitious labels, example.org links, no local path, no e-mail address."""

    def setUp(self):
        self.raw = DEMO_PATH.read_text(encoding="utf-8")

    def test_every_url_is_on_example_org(self):
        urls = re.findall(r"https?://[^\s\"]+", self.raw)
        self.assertTrue(urls)
        self.assertTrue(all(u.startswith("https://example.org/") for u in urls), urls)

    def test_texts_say_example(self):
        self.assertGreaterEqual(self.raw.count("EXEMPLE FICTIF"), 20)

    def test_no_local_path_nor_email(self):
        self.assertNotRegex(self.raw, r"[A-Za-z]:\\\\|/Users/|/home/|\\\\Users")
        self.assertNotRegex(self.raw, r"[\w.+-]+@[\w-]+\.[\w.]+")

    def test_file_is_plain_utf8_json(self):
        self.assertEqual(json.loads(self.raw), DEMO_V3_FULL)


class TestBackwardCompatibility(unittest.TestCase):
    """The 0.1 and 0.2 demos still validate and build next to the 0.3 one."""

    def test_older_demos_still_build(self):
        for name, snapshot in (("0.2", DEMO), ("0.1", strip_v02(DEMO))):
            with self.subTest(version=name):
                report = build_report(copy.deepcopy(snapshot), CFG)
                self.assertEqual(report["releases"], [])
                self.assertEqual(report["provenance"], {})


if __name__ == "__main__":
    unittest.main()
