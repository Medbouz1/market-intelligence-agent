"""Reports of 0.4 and 0.5 editions: stage 5 (data_report), degraded, complete and failed. Fictitious data only."""
import copy
import json
import os
import unittest
from unittest import mock

from market_intelligence import config, crossasset, history, learning
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import ANALYTICS_KEYS, DATA_ANALYTICS_KEYS, build_report, data_report

from tests.helpers import DEMO, DEMO_V3, DEMO_V3_FULL, DEMO_V4, DEMO_V5, failed_edition, market, production, to_v04

_ENV = mock.patch.dict(os.environ)
CFG = None
WRITTEN = ("diagnostic", "key_event", "cross_signal")
WRITTEN_LISTS = ("summary", "macro", "risks", "morning", "watchlist", "sectors")


def setUpModule():
    global CFG
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()
    CFG = load_config()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def report(demo, **options):
    return build_report(copy.deepcopy(demo), CFG, **options)


class TestDegradedReport(unittest.TestCase):
    def setUp(self):
        self.r = report(DEMO_V4)

    def test_blocks(self):
        for key in WRITTEN:
            self.assertIsNone(self.r[key], key)
        for key in WRITTEN_LISTS:
            self.assertEqual(self.r[key], [], key)
        self.assertEqual((self.r["opportunities"], self.r["cross_asset"]), ({}, {}))
        for key in ("markets", "markets_ext", "releases", "headlines", "events", "agenda"):
            self.assertEqual(self.r[key], DEMO_V4[key], key)
        self.assertEqual(production(self.r)["mode"], "degraded")
        self.assertEqual(self.r["quality_warnings"], [])

    def test_analytics(self):
        a = self.r["analytics"]
        self.assertEqual(tuple(a), ANALYTICS_KEYS)
        self.assertEqual((a["scenarios"], a["sectors"], a["opportunities"]["status"]), ([], [], None))
        self.assertEqual(a["regime"]["label"], "Indéterminé")
        self.assertEqual([r["id"] for r in a["releases"]], [r["id"] for r in DEMO_V4["releases"]])
        self.assertEqual(len(a["derived"]), 5)
        self.assertEqual(sorted(self.r["provenance"]),
                         sorted(m["instrument"] for m in DEMO_V4["markets"] + DEMO_V4["markets_ext"]
                                if m["value"] is not None))

    def test_input_unchanged_and_json(self):
        snapshot = copy.deepcopy(DEMO_V4)
        out = build_report(snapshot, CFG)
        self.assertEqual(snapshot, DEMO_V4)
        json.dumps(out, ensure_ascii=False)

    def test_research_only(self):
        self.assertIs(self.r["research_only"], True)
        self.assertIs(self.r["orders_enabled"], False)


class TestCompleteReport(unittest.TestCase):
    def test_complete_05(self):
        r = report(DEMO_V5)
        self.assertEqual((r["schema_version"], production(r)["mode"]), ("0.5", "complete"))
        self.assertEqual(r["headlines"], DEMO_V5["headlines"])
        self.assertEqual(r["summary"], DEMO_V5["summary"])
        self.assertEqual(tuple(r["analytics"]), ANALYTICS_KEYS)
        self.assertEqual(len(r["analytics"]["scenarios"]), 3)
        self.assertTrue(all(s["probabilities_given"] is not None for s in r["analytics"]["scenarios"]))
        self.assertEqual([s["legacy"] for s in r["analytics"]["scenarios"]], [False] * 3)

    def test_rumours_never_reach_the_report(self):
        snapshot = copy.deepcopy(DEMO_V5)
        snapshot["macro"][1].update(category="rumour", text="EXEMPLE FICTIF : bruit de couloir")
        snapshot["headlines"][2].update(category="rumour", title="EXAMPLE ONLY: hearsay")
        text = json.dumps(build_report(snapshot, CFG), ensure_ascii=False)
        self.assertNotIn("bruit de couloir", text)
        self.assertNotIn("hearsay", text)

    def test_a_04_assistant_edition_is_a_03_edition(self):
        old, new = report(DEMO_V3_FULL), report(to_v04(DEMO_V3_FULL))
        for key in old:
            if key not in ("schema_version", "analytics"):
                self.assertEqual(new[key], old[key], key)
        self.assertEqual(new["headlines"], [])
        for key in ANALYTICS_KEYS:
            if key not in ("regime", "comovements", "coverage"):
                self.assertEqual(new["analytics"][key], old["analytics"][key], key)
        self.assertEqual(new["analytics"]["coverage"]["collected"], old["analytics"]["coverage"]["collected"])


class TestOlderReports(unittest.TestCase):
    def test_no_new_key(self):
        for demo in (DEMO, DEMO_V3, DEMO_V3_FULL):
            self.assertNotIn("headlines", report(demo))
            self.assertNotIn("failure", report(demo))


class TestDataReport(unittest.TestCase):
    def test_stage_five(self):
        snapshot = copy.deepcopy(DEMO_V4)
        production(snapshot).update(mode=None, missing=production(snapshot)["missing"][:1])
        out = data_report(snapshot, CFG)
        self.assertEqual(tuple(out["analytics"]), DATA_ANALYTICS_KEYS)
        for key in ("schema_version", "edition", "synthetic", "sources", "markets", "markets_ext", "releases",
                    "headlines", "events", "agenda", "portfolio", "provenance", "quality_warnings"):
            self.assertIn(key, out)
        for key in WRITTEN + WRITTEN_LISTS + ("opportunities", "cross_asset"):
            self.assertNotIn(key, out)
        self.assertIs(out["orders_enabled"], False)
        json.dumps(out, ensure_ascii=False)

    def test_same_code_as_the_final_report(self):
        for demo in (DEMO_V4, DEMO_V5, DEMO_V3_FULL):
            final, data = report(demo), data_report(copy.deepcopy(demo), CFG)
            self.assertEqual({k: final["analytics"][k] for k in DATA_ANALYTICS_KEYS}, data["analytics"])
            for key in ("provenance", "markets", "releases", "portfolio", "sources"):
                self.assertEqual(data[key], final[key], key)

    def test_history_and_ledger(self):
        rows = [{"date": "2026-11-%02d" % d, "close": 3.0 + d / 100, "break": None} for d in range(2, 27)]
        out = data_report(copy.deepcopy(DEMO_V4), CFG, history={"UST 2Y": rows}, ledger={"due": []})
        self.assertEqual(out["analytics"]["technicals"]["UST 2Y"]["n"], len(rows))
        self.assertEqual(out["analytics"]["learning"], {"due": []})

    def test_written_blocks_are_ignored(self):
        snapshot = copy.deepcopy(DEMO_V5)
        snapshot["risks"] = "pas une liste"
        snapshot["summary"] = None
        self.assertEqual(tuple(data_report(snapshot, CFG)["analytics"]), DATA_ANALYTICS_KEYS)

    def test_data_errors_block(self):
        snapshot = copy.deepcopy(DEMO_V4)
        market(snapshot, "UST 2Y")["asof"] = "2026-12-04T08:00:00+01:00"
        with self.assertRaisesRegex(ValueError, "après cutoff"):
            data_report(snapshot, CFG)

    def test_refused_before_03(self):
        with self.assertRaisesRegex(ValueError, "schéma 0.3 minimum"):
            data_report(copy.deepcopy(DEMO), CFG)

    def test_pure(self):
        guard = AssertionError("aucun fichier lu")
        with mock.patch.object(history, "load", side_effect=guard), mock.patch.object(learning, "due", side_effect=guard):
            data_report(copy.deepcopy(DEMO_V4), CFG)


class TestFailedReport(unittest.TestCase):
    def test_diagnosis_only(self):
        r = report(failed_edition())
        self.assertEqual(production(r)["mode"], "failed")
        for key in ("markets", "markets_ext", "releases", "headlines", "summary", "macro", "risks", "events", "sources"):
            self.assertEqual(r[key], [], key)
        self.assertIsNone(r["analytics"])
        self.assertEqual(r["portfolio"]["status"], "inaccessible")
        json.dumps(r, ensure_ascii=False)

    def test_nothing_of_the_rejected_data_is_published(self):
        snapshot = copy.deepcopy(DEMO_V4)
        production(snapshot).update(mode="failed")
        production(snapshot)["stages"][3]["status"] = "failed"
        r = build_report(snapshot, CFG)
        self.assertEqual((r["markets"], r["releases"], r["headlines"]), ([], [], []))
        self.assertNotIn("3.12", json.dumps(r))


class TestStrictCrossAsset(unittest.TestCase):
    """0.4 and later: a rule that needs an instrument not collected is undetermined; 0.3 unchanged."""

    def book(self, demo, **values):
        markets = crossasset.all_markets(copy.deepcopy(demo))
        for code, value in values.items():
            markets[code] = dict(markets[code], **value)
        return markets

    def test_regime_of_the_degraded_demo(self):
        reg = crossasset.regime(self.book(DEMO_V4), CFG, strict=True)
        self.assertEqual((reg["label"], reg["known"]), ("Indéterminé", 1))
        self.assertEqual(reg["rule"], "instruments non collectés : S&P 500, Nasdaq 100, VIX, Crédit HY US (écart), Or")

    def test_one_missing_instrument_is_enough(self):
        markets = crossasset.all_markets(copy.deepcopy(DEMO_V5))
        self.assertEqual(crossasset.regime(markets, CFG, strict=True)["label"], "Appétit pour le risque")
        del markets["VIX"]
        self.assertEqual(crossasset.regime(markets, CFG)["label"], "Appétit pour le risque")           # 0.3 rule
        reg = crossasset.regime(markets, CFG, strict=True)
        self.assertEqual((reg["label"], reg["rule"]), ("Indéterminé", "instrument non collecté : VIX"))

    def test_collected_without_change(self):
        markets = crossasset.all_markets(copy.deepcopy(DEMO_V5))
        markets["VIX"] = dict(markets["VIX"], change_value=None)
        reg = crossasset.regime(markets, CFG, strict=True)
        self.assertEqual((reg["label"], reg["rule"]), ("Indéterminé", "sans variation : VIX"))

    def test_an_earlier_determined_rule_still_wins(self):
        cfg = copy.deepcopy(CFG)
        cfg["regime"]["rules"] = [{"label": "Taux en hausse", "all": [["UST 2Y", 1]]},
                                  {"label": "Appétit", "all": [["S&P 500", 1]]}]
        cfg["regime"]["min_inputs"] = 1
        self.assertEqual(crossasset.regime(self.book(DEMO_V4), cfg, strict=True)["label"], "Taux en hausse")
        cfg["regime"]["rules"].reverse()
        self.assertEqual(crossasset.regime(self.book(DEMO_V4), cfg, strict=True)["label"], "Indéterminé")
        cfg["regime"]["rules"] = [{"label": "Taux en baisse", "all": [["UST 2Y", -1]]}]
        self.assertEqual(crossasset.regime(self.book(DEMO_V4), cfg, strict=True)["label"], "Mixte")

    def test_comovements(self):
        moves = {m["name"]: m["match"] for m in crossasset.comovements(self.book(DEMO_V4), CFG, strict=True)}
        self.assertEqual(set(moves.values()), {"indéterminé"})
        loose = {m["name"]: m["match"] for m in crossasset.comovements(self.book(DEMO_V4), CFG)}
        self.assertEqual(loose["Révision monétaire restrictive"], "partiel")
        full = {m["name"]: m["match"] for m in
                crossasset.comovements(crossasset.all_markets(copy.deepcopy(DEMO_V5)), CFG, strict=True)}
        self.assertEqual(full["Révision monétaire restrictive"], "oui")

    def test_reports_choose_by_version(self):
        markets = crossasset.all_markets(DEMO_V3_FULL)
        old, new = report(DEMO_V3_FULL)["analytics"], report(to_v04(DEMO_V3_FULL))["analytics"]
        self.assertEqual(old["regime"], crossasset.regime(markets, CFG))
        self.assertEqual(new["regime"], crossasset.regime(markets, CFG, strict=True))
        self.assertEqual(old["comovements"], crossasset.comovements(markets, CFG))
        self.assertEqual(new["comovements"], crossasset.comovements(markets, CFG, strict=True))


if __name__ == "__main__":
    unittest.main()
