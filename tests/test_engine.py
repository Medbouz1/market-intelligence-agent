import copy
import json
import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from market_intelligence import (
    config, crossasset, history, learning, macro, portfolio_intel, scenarios, sectors, technicals,
)
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import ANALYTICS_KEYS, parse_time, validate, build_report, portfolio_analysis
from market_intelligence.provenance import time_alignment

from tests.helpers import DEMO_V3, strip_v02
from tests.test_schema_v3 import RATE, STATEMENT, vix, with_scenarios

DEMO = json.loads((Path(__file__).parent.parent / "examples/demo_snapshot.json").read_text(encoding="utf-8"))
_ENV = mock.patch.dict(os.environ)


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


class TestMarketIntelligence(unittest.TestCase):
    def test_demo(self):
        out = build_report(DEMO)
        self.assertTrue(out["synthetic"])
        self.assertFalse(out["orders_enabled"])
        self.assertEqual(out["portfolio"]["status"], "inaccessible")

    def test_no_future_prices(self):
        bad = copy.deepcopy(DEMO)
        bad["markets"][0]["asof"] = "2026-11-18T01:00:00+01:00"
        with self.assertRaisesRegex(ValueError, "après cutoff"):
            validate(bad)

    def test_no_unknown_price_sources(self):
        bad = copy.deepcopy(DEMO)
        bad["markets"][0]["source_id"] = "ABSENT"
        with self.assertRaisesRegex(ValueError, "Source ou heure absente"):
            validate(bad)

    def test_no_nav_when_portfolio_inaccessible(self):
        bad = copy.deepcopy(DEMO)
        bad["portfolio"]["nav"] = 123
        with self.assertRaisesRegex(ValueError, "inaccessible"):
            validate(bad)

    def test_weights(self):
        out = portfolio_analysis({"status":"verified", "nav":1000, "cash":100,
             "asof":"2026-11-16T07:00:00+01:00",
             "positions":[{"ticker":"DEMO","quantity":1,"market_value":850,"currency":"USD","sector":"Technology"}]})
        self.assertEqual(out["positions"][0]["weight_pct"], 85)
        self.assertEqual(out["reconciliation_difference"], 50)
        self.assertTrue(out["warnings"])

    def test_fact_needs_source(self):
        bad = copy.deepcopy(DEMO)
        bad["summary"][0]["source_ids"] = []
        with self.assertRaisesRegex(ValueError, "sans source"):
            validate(bad)


# --- analytics of a 0.3 report (fictitious data only) ---------------------------------------

CUTOFF = parse_time(DEMO_V3["edition"]["asof"])           # 2026-11-16T08:00:00+01:00, a Monday
SOURCES = {item["id"]: item for item in DEMO_V3["sources"]}
RELEASE = {"id": "FICT-CPI-2026-10", "indicator": "Inflation fictive (IPC)", "zone": "Zone fictive",
           "period": "2026-10", "status": "published", "released_at": "2026-11-14T11:00:00+01:00",
           "scheduled_at": None, "source_id": "DEMO-OFF", "unit": "%", "decimals": 1,
           "actual": 4.1, "previous": 4.0, "revised_previous": None, "importance": "high",
           "consensus": {"value": 4.2, "source_id": "DEMO-PRESS", "asof": "2026-11-13T18:00:00+01:00"}}
SECTOR = {"name": "Semi-conducteurs", "catalysts": ["EXEMPLE FICTIF : résultats d'une société fictive"],
          "risks": [], "exposed": [], "nature": "indetermine", "source_ids": ["DEMO-PRESS"]}
NO_OPPORTUNITY = {"status": "none", "statement": "EXEMPLE FICTIF : aucune configuration ne réunit les conditions"}


def rows(closes, unit, end=date(2026, 11, 13)):
    """History rows (shape of ``history.load``) on the business days ending on ``end``."""
    days, day = [], end
    while len(days) < len(closes):
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return [{"date": d.isoformat(), "close": c, "high": None, "low": None, "volume": None, "unit": unit,
             "data_type": None, "contract": None, "source": None, "origin": "user_csv", "collected_at": None,
             "break": None} for d, c in zip(reversed(days), closes)]


def late(series, close):
    """A row dated on the cutoff day (2026-11-16): a close of that day is not known at 8:00."""
    return series + rows([close], series[-1]["unit"], end=date(2026, 11, 16))


def wave(base, step, n=30):
    return [round(base + step * ((i * 7) % 5 - 2), 4) for i in range(n)]


HISTORY = {
    "UST 2Y": late(rows(wave(3.0, 0.02), "%"), 9.9),
    "EUR/USD": late(rows(wave(1.1, 0.003), ""), 9.9),
    "Gold": late(rows(wave(2000, 5), "USD"), 9.9),
    "WTI": late(rows(wave(70, 0.5), "USD"), 9.9),
    "Bitcoin fictif": rows(wave(100, 1), ""),
}


class TestAnalytics(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.d = copy.deepcopy(DEMO_V3)

    def analytics(self, **options):
        return build_report(self.d, self.cfg, **options)["analytics"]

    def test_keys(self):
        self.assertEqual(ANALYTICS_KEYS, ("alignment", "derived", "regime", "comovements", "coverage", "releases",
                                          "scenarios", "sectors", "opportunities", "technicals", "exposures",
                                          "scenario_links", "learning"))
        self.assertEqual(tuple(self.analytics()), ANALYTICS_KEYS)

    def test_absent_before_v03(self):
        for snapshot in (DEMO, strip_v02(DEMO)):
            report = build_report(copy.deepcopy(snapshot), history=HISTORY, ledger={"due": []})
            self.assertIsNone(report["analytics"])

    def test_cross_asset(self):
        markets = crossasset.all_markets(DEMO_V3)
        a = self.analytics()
        self.assertEqual(a["alignment"], time_alignment(list(markets.values())))
        self.assertEqual(a["alignment"]["count"], 11)                   # WTI has no value
        self.assertEqual(a["derived"], crossasset.derived(markets, self.cfg))
        self.assertTrue(a["derived"])
        self.assertEqual(a["regime"], crossasset.regime(markets, self.cfg))
        self.assertEqual(a["comovements"], crossasset.comovements(markets, self.cfg))
        self.assertEqual(a["coverage"], crossasset.coverage(DEMO_V3, self.cfg))

    def test_markets_ext_enters_the_analysis(self):
        self.d["markets_ext"] = [vix()]
        a = self.analytics()
        self.assertEqual(a["alignment"]["count"], 12)
        self.assertEqual(a["coverage"]["collected"], ["VIX"])
        self.assertEqual(a["regime"], crossasset.regime(crossasset.all_markets(self.d), self.cfg))

    def test_written_blocks(self):
        self.d = with_scenarios(DEMO_V3)
        self.d.update(releases=[RELEASE], sectors=[SECTOR], opportunities=NO_OPPORTUNITY)
        a = self.analytics()
        self.assertEqual(a["releases"], macro.release_rows([RELEASE]))
        self.assertEqual(len(a["releases"]), 1)
        self.assertEqual(a["scenarios"], [scenarios.scenario_view(r, "0.3") for r in self.d["risks"]])
        self.assertEqual([s["probabilities_given"] for s in a["scenarios"]], [True, True, True])
        self.assertEqual(a["sectors"], sectors.sectors_view(self.d))
        self.assertEqual(a["opportunities"], sectors.opportunities_view(self.d, self.cfg))
        self.assertEqual(a["opportunities"]["status"], "none")

    def test_risks_without_scenarios(self):
        a = self.analytics()
        self.assertEqual([s["legacy"] for s in a["scenarios"]], [True, True, True])
        self.assertEqual((a["releases"], a["sectors"], a["opportunities"]["status"]), ([], [], None))

    def test_technicals_known_at_the_cutoff(self):
        tech = self.analytics(history=HISTORY)["technicals"]
        # Bitcoin fictif is not configured: no kind, no indicator
        self.assertEqual(sorted(tech), ["EUR/USD", "Gold", "UST 2Y", "WTI"])
        cut = history.since_break(history.until(HISTORY["UST 2Y"], "2026-11-13"))
        self.assertEqual(tech["UST 2Y"], technicals.technical_summary(cut, "rate", self.cfg, until="2026-11-13"))
        for code in tech:       # the rows of the cutoff day (close 9.9) are left out, valued or not
            self.assertEqual((tech[code]["n"], tech[code]["last_date"]), (30, "2026-11-13"), code)
        self.assertEqual(tech["UST 2Y"]["change_unit"], "pb")

    def test_technicals_stop_at_the_edition_observation(self):
        # the edition shows Gold observed on 13/11: a later row is not used even before the cutoff day
        self.d["edition"]["asof"] = "2026-11-17T08:00:00+01:00"
        rows_17 = {"Gold": rows(wave(2000, 5), "USD", end=date(2026, 11, 16))}
        tech = build_report(self.d, self.cfg, history=rows_17)["analytics"]["technicals"]
        self.assertEqual(tech["Gold"]["last_date"], "2026-11-13")
        self.assertEqual(tech["Gold"]["n"], 29)

    def test_no_history_no_technicals(self):
        self.assertEqual(self.analytics()["technicals"], {})
        self.assertEqual(self.analytics(history={"UST 2Y": []})["technicals"], {})
        only_late = {"UST 2Y": rows([3.0], "%", end=date(2026, 11, 16))}
        self.assertEqual(self.analytics(history=only_late)["technicals"], {})

    def test_comovements_read_the_history_up_to_the_cutoff(self):
        a = self.analytics(history=HISTORY)
        markets = crossasset.all_markets(DEMO_V3)
        self.assertEqual(a["comovements"], crossasset.comovements(markets, self.cfg, HISTORY, CUTOFF))
        tightening = next(c for c in a["comovements"] if c["expected"] == {"UST 2Y": 1, "EUR/USD": -1, "Gold": -1})
        # 29 daily changes from 30 closes: the closes of the cutoff day are not known at 8:00
        self.assertEqual(tightening["statistics"], {"n": 29, "insufficient": True})

    def test_portfolio(self):
        a = self.analytics()
        self.assertEqual((a["exposures"], a["scenario_links"]), (None, None))
        self.d = with_scenarios(DEMO_V3)
        self.d["risks"][0]["scenarios"]["central"]["assets"] = ["Technologie"]
        self.d.update(portfolio=copy.deepcopy(STATEMENT), fx_rates=[RATE])
        a = self.analytics()
        self.assertEqual(a["exposures"], portfolio_intel.exposures(STATEMENT, [RATE], cutoff=CUTOFF,
                                                                   sources=SOURCES, cfg=self.cfg))
        self.assertEqual(a["exposures"]["nav"], 1000.0)
        self.assertEqual(a["scenario_links"], [{"ticker": "FICT-EQ1", "risk": "Inflation", "scenario": "central",
                                                "matched": "Technologie"}])

    def test_learning_block_is_carried(self):
        self.assertIsNone(self.analytics()["learning"])
        ledger = {"due": [], "score": {"n_groups": 0, "sufficient": False}, "hypotheses": {"n": 0}}
        self.assertEqual(self.analytics(ledger=copy.deepcopy(ledger))["learning"], ledger)

    def test_pure(self):
        hist, ledger = copy.deepcopy(HISTORY), {"due": [], "score": {}, "hypotheses": {}}
        frozen = (copy.deepcopy(hist), copy.deepcopy(ledger), copy.deepcopy(self.d))
        guard = AssertionError("build_report ne lit aucun fichier")
        with mock.patch.object(history, "load", side_effect=guard), \
                mock.patch.object(learning, "due", side_effect=guard), \
                mock.patch.object(learning, "score", side_effect=guard), \
                mock.patch.object(learning, "evaluate_hypotheses", side_effect=guard):
            build_report(self.d, self.cfg, history=hist, ledger=ledger)
        self.assertEqual((hist, ledger, self.d), frozen)

    def test_cli_fields_are_never_taken_from_the_snapshot(self):
        self.d.update(generated_at="2026-11-16T08:27:00+01:00", code_version="9.9.9")
        report = build_report(self.d, self.cfg)
        self.assertNotIn("generated_at", report)
        self.assertNotIn("code_version", report)

    def test_report_is_json(self):
        self.d = with_scenarios(DEMO_V3)
        self.d.update(releases=[RELEASE], sectors=[SECTOR], opportunities=NO_OPPORTUNITY,
                      portfolio=copy.deepcopy(STATEMENT), fx_rates=[RATE], markets_ext=[vix()])
        report = build_report(self.d, self.cfg, history=HISTORY, ledger={"due": []})
        self.assertEqual(json.loads(json.dumps(report, ensure_ascii=False))["analytics"]["learning"], {"due": []})

    def test_default_configuration(self):
        self.assertEqual(build_report(copy.deepcopy(DEMO_V3))["analytics"], self.analytics())


if __name__ == "__main__":
    unittest.main()
