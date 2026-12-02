"""Which observation is shown: priority, other readings, prices in session, change of the day. Fictitious data."""
import copy
import hashlib
import unittest

from market_intelligence import normalize as nz, normalize_select as ns
from market_intelligence.config import deep_merge, instrument_spec, load_config
from market_intelligence.engine import parse_time
from market_intelligence.provenance import check_observation
from market_intelligence.schema_v2 import find_advice

from tests.test_normalize import (  # noqa: F401
    base_config, bundle, document, hist, market, observation, run, setUpModule, without,
)

CFG = base_config()
FX = {"collect": {"priority": {"EUR/USD": ["yahoo:spot", "ecb:reference_rate"]}}}


def yahoo(data, code, value, at, data_type="spot", name="yahoo-5m", precision="exact", **extra):
    """Add one observation of a fictitious aggregator, with its document and its collector, to a bundle."""
    sha = hashlib.sha256(("fictif:" + name + code).encode()).hexdigest()
    if not any(d["sha256"] == sha for d in data["documents"]):
        data["documents"].append({
            "sha256": sha, "url": "https://example.org/" + name, "source_id": "YAHOO", "kind": "aggregator",
            "title": "Agrégateur fictif - Cours (EXEMPLE FICTIF)", "publisher": "Agrégateur fictif",
            "origin": "Agrégateur fictif", "published_at": None, "published_precision": "unknown",
            "retrieved_at": "2030-01-10T08:01:30+01:00", "http_status": 200, "content_type": "text/csv",
            "collector": "yahoo"})
    if not any(c["id"] == "yahoo" for c in data["collectors"]):
        data["collectors"].append({"id": "yahoo", "version": "1", "status": "ok", "errors": []})
    data["observations"].append({
        "instrument": code, "value": value, "unit": instrument_spec(code, nz.edition_config(CFG))["unit"],
        "data_type": data_type, "contract": None, "observed_at": at, "asof_precision": precision, "vintage": None,
        "document": sha, "extract": "EXEMPLE FICTIF;" + str(value), "collector": "yahoo"} | extra)
    return data


def spot(data=None, value=1.1625, at="2030-01-10T07:55:00+01:00", **extra):
    return yahoo(data or bundle(), "EUR/USD", value, at, **({"delay_minutes": 10} | extra))


class TestInSession(unittest.TestCase):
    """Spot, last price of a contract, level in session: « delayed », with the delay of the source."""

    def test_status_and_delay(self):
        for data_type in ("spot", "intraday"):
            m = market(run(spot(data_type=data_type)), "EUR/USD")
            self.assertEqual((m["status"], m["delay_minutes"], m["data_type"]), ("delayed", 10, data_type))
        self.assertIsNone(market(run(spot(delay_minutes=None)), "EUR/USD")["delay_minutes"])
        self.assertNotIn("delay_minutes", market(run(), "UST 10Y"))

    def test_a_future_carries_the_contract_of_the_observation(self):
        contract = {"month": "2030-03", "exchange": "EXEMPLE", "symbol": "CLH30.FIC"}
        data = yahoo(bundle(), "WTI", 70.5, "2030-01-10T07:50:00+01:00", "future_last", contract=contract, delay_minutes=10)
        s = run(data)
        m = market(s, "WTI")
        self.assertEqual((m["status"], m["contract"], m["asof_precision"]), ("delayed", contract, "exact"))
        sources = {i["id"]: i for i in s["sources"]}
        cfg = nz.edition_config(CFG)
        warnings = check_observation(m, instrument_spec("WTI", cfg), sources, parse_time(s["edition"]["asof"]), cfg, "WTI")
        self.assertEqual(warnings, [])

    def test_a_future_without_its_contract_is_not_used(self):
        for contract in (None, {}, {"month": "mars 2030"}):
            data = yahoo(bundle(), "WTI", 70.5, "2030-01-10T07:50:00+01:00", "future_last", contract=contract)
            m = market(run(data), "WTI")
            self.assertIsNone(m["value"])
            self.assertIn("sans échéance de contrat", m["notes"])

    def test_an_earlier_reading_of_the_same_source_is_not_a_cross_check(self):
        data = spot()
        yahoo(data, "EUR/USD", 1.10, "2030-01-10T00:00:00+00:00", delay_minutes=10)
        m = market(run(data, cfg=deep_merge(CFG, FX)), "EUR/USD")
        self.assertEqual((m["value"], m["verification"]["checks"], m["verification"]["status"]), (1.1625, [], "single_source"))

    def test_another_source_of_the_same_day_is_one(self):
        data = spot()
        yahoo(data, "EUR/USD", 1.10, "2030-01-10T07:50:00+01:00", name="autre", collector="autre")
        data["documents"][-1]["source_id"] = "AUTRE"
        m = market(run(data, cfg=deep_merge(CFG, FX)), "EUR/USD")
        self.assertEqual((m["value"], m["verification"]["status"]), (1.1625, "contradicted"))

    def test_a_price_in_session_is_stale_after_one_business_day(self):
        cfg = deep_merge(CFG, FX)
        self.assertEqual(market(run(spot(at="2030-01-09T22:00:00+01:00"), cfg=cfg), "EUR/USD")["data_type"], "spot")
        self.assertEqual(market(run(spot(at="2030-01-08T22:00:00+01:00"), cfg=cfg), "EUR/USD")["data_type"], "reference_rate")

    def test_after_the_cutoff(self):
        self.assertEqual(market(run(spot(at="2030-01-10T08:00:01+01:00")), "EUR/USD")["data_type"], "reference_rate")

    def test_estimates_still_have_no_rule(self):
        with self.assertRaisesRegex(ValueError, "sans règle de statut"):
            run(spot(data_type="estimate"))


class TestPriority(unittest.TestCase):
    def cfg(self, **lists):
        return deep_merge(CFG, {"collect": {"priority": lists}})

    def test_the_first_entry_wins(self):
        m = market(run(spot(), cfg=deep_merge(CFG, FX)), "EUR/USD")
        self.assertEqual((m["value"], m["data_type"], m["collector"]), (1.1625, "spot", "yahoo"))
        order = self.cfg(**{"EUR/USD": ["ecb:reference_rate", "yahoo:spot"]})
        self.assertEqual(market(run(spot(), cfg=order), "EUR/USD")["data_type"], "reference_rate")

    def test_the_next_entry_when_the_first_gives_nothing_or_is_stale(self):
        cfg = deep_merge(CFG, FX)
        self.assertEqual(market(run(cfg=cfg), "EUR/USD")["data_type"], "reference_rate")
        self.assertEqual(market(run(spot(at="2030-01-02T07:55:00+01:00"), cfg=cfg), "EUR/USD")["data_type"], "reference_rate")

    def test_all_stale(self):
        data = spot(at="2030-01-03T07:55:00+01:00")
        for o in data["observations"]:
            if o["data_type"] == "reference_rate":
                o["observed_at"] = "2030-01-02T14:15:00+01:00"
        m = market(run(data, cfg=deep_merge(CFG, FX)), "EUR/USD")
        self.assertIsNone(m["value"])
        self.assertIn("03/01/2030", m["notes"])

    def test_the_names_an_entry_may_use(self):
        data = spot()
        for entry in ("ecb_fx:reference_rate", "ecb:reference_rate", "ECB-FX", "ecb", "official"):
            m = market(run(data, cfg=self.cfg(**{"EUR/USD": [entry]})), "EUR/USD")
            self.assertEqual((m["value"], m["data_type"]), (1.1604, "reference_rate"), entry)

    def test_an_unlisted_source_is_never_shown(self):
        data = without(bundle(), "UST 10Y")
        yahoo(data, "UST 10Y", 4.11, "2030-01-09T16:00:00-05:00", "close", precision="convention")
        m = market(run(data, cfg=self.cfg(**{"UST 10Y": ["official"]})), "UST 10Y")
        self.assertIsNone(m["value"])
        self.assertIn("aucune observation de la source prévue", m["notes"])
        self.assertEqual(market(run(data), "UST 10Y")["value"], 4.11)                 # no list: whatever is collected

    def test_an_invalid_list_is_refused(self):
        for order in ("yahoo", [], [1]):
            with self.assertRaisesRegex(ValueError, "collect.priority"):
                run(cfg=self.cfg(**{"EUR/USD": order}))

    def test_without_a_list_the_latest_then_the_official_one(self):
        self.assertEqual(market(run(spot()), "EUR/USD")["data_type"], "spot")
        data = yahoo(bundle(), "UST 10Y", 4.11, "2030-01-09T16:00:00-05:00", "close", precision="convention")
        self.assertEqual(market(run(data), "UST 10Y")["value"], 4.12)

    def test_the_past_of_the_series_stays_with_the_listed_sources(self):
        data = without(bundle(), "EUR/USD")
        yahoo(data, "EUR/USD", 1.10, "2030-01-09T22:00:00+01:00", "spot", name="autre", collector="autre")
        spot(data)
        m = market(run(data, cfg=self.cfg(**{"EUR/USD": ["yahoo:spot"]})), "EUR/USD")
        self.assertEqual(m["value"], 1.1625)
        self.assertIn("YAHOO", m["source_id"])


class TestOtherReadings(unittest.TestCase):
    def test_another_type_is_a_note_not_a_cross_check(self):
        s = run(spot(), cfg=deep_merge(CFG, FX))
        m = market(s, "EUR/USD")
        self.assertEqual(m["verification"]["checks"], [])
        self.assertEqual(m["notes"], "Autre relevé : taux de référence du 09/01/2030 (BCE fictive) : 1,1604")
        self.assertTrue([i for i in s["sources"] if i["id"].startswith("ECB-FX-")])

    def test_the_same_type_and_date_is_a_cross_check(self):
        data = bundle()
        h15 = document(data, "FED-H15")["sha256"]
        data["checks"] = []
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-09"), document=h15, value=4.12,
                                         collector="fed_h15"))
        cfg = deep_merge(CFG, {"collect": {"priority": {"UST 10Y": ["ust_par_yield"]}}})
        m = market(run(data, cfg=cfg), "UST 10Y")
        self.assertEqual((len(m["verification"]["checks"]), m["notes"]), (1, None))

    def test_the_same_type_and_another_date_is_no_cross_check(self):
        data = bundle()
        h15 = document(data, "FED-H15")["sha256"]
        data["checks"] = []
        data["observations"].append(dict(observation(data, "UST 10Y", "2030-01-08"), document=h15, value=4.00,
                                         collector="fed_h15"))
        m = market(run(data), "UST 10Y")
        self.assertEqual((m["verification"]["checks"], m["verification"]["status"], m["change_value"]), ([], "confirmed", 6.0))

    def test_an_unlisted_source_of_the_same_type_and_date_is_a_cross_check(self):
        data = yahoo(bundle(), "UST 10Y", 4.12, "2030-01-09T16:00:00-05:00", "yield_curve", precision="convention")
        data["checks"] = []
        cfg = deep_merge(CFG, {"collect": {"priority": {"UST 10Y": ["official"]}}})
        m = market(run(data, cfg=cfg), "UST 10Y")
        self.assertEqual([c["agrees"] for c in m["verification"]["checks"]], [True])

    def test_a_stale_or_third_reading_is_left_out_and_no_note_gives_advice(self):
        data = spot()
        for n, name in enumerate(("a", "b", "c")):
            yahoo(data, "EUR/USD", 1.15 + n / 100, "2030-01-09T22:00:00+01:00", ("close", "fixing", "bond_yield")[n], name=name,
                  collector=name)
        yahoo(data, "EUR/USD", 1.01, "2030-01-02T22:00:00+01:00", "yield_curve", name="vieux")
        note = market(run(data, cfg=deep_merge(CFG, FX)), "EUR/USD")["notes"]
        self.assertEqual(note.count("Autre relevé"), 2)
        self.assertNotIn("1,01", note)
        self.assertIsNone(find_advice(note))

    def test_an_unavailable_instrument_says_what_else_was_read(self):
        data = without(bundle(), "UST 10Y")
        yahoo(data, "UST 10Y", 4.11, "2030-01-09T16:00:00-05:00", "close", precision="convention")
        cfg = deep_merge(CFG, {"collect": {"priority": {"UST 10Y": ["official"]}}})
        self.assertIn("Autre relevé : clôture du 09/01/2030 (Agrégateur fictif) : 4,11", market(run(data, cfg=cfg), "UST 10Y")["notes"])


class TestChangeOfTheDay(unittest.TestCase):
    def jgb(self, day, **options):
        return market(run(history={"JGB 10Y": [hist(day, 1.80, "bond_yield")]}, **options), "JGB 10Y")

    def test_three_business_days_at_most(self):
        self.assertEqual(self.jgb("2030-01-04")["change_value"], 2.0)          # 7, 8, 9
        m = self.jgb("2030-01-03")                                             # 4, 7, 8, 9
        self.assertEqual((m["change_value"], m["change_origin"], m["change_unit"]), (None, None, "pb"))
        self.assertIn("03/01/2030", m["comparison_basis"])
        self.assertIn("4 jours ouvrés", m["comparison_basis"])
        self.assertIn("non calculée", m["comparison_basis"])

    def test_configured(self):
        cfg = deep_merge(CFG, {"normalize": {"max_change_gap_business_days": 4}})
        self.assertEqual(self.jgb("2030-01-03", cfg=cfg)["change_value"], 2.0)

    def test_a_weekend_is_one_business_day(self):
        data = bundle()
        data["edition"] = {"date": "2030-01-14", "asof": "2030-01-14T08:00:00+01:00", "timezone": "Europe/Paris"}
        data["run"]["started_at"] = data["run"]["ended_at"] = "2030-01-14T08:01:00+01:00"
        yahoo(data, "EUR/USD", 1.17, "2030-01-14T07:55:00+01:00")
        m = market(run(data, history={"EUR/USD": [hist("2030-01-11", 1.16, "spot", "")]}), "EUR/USD")
        self.assertEqual(m["change_value"], 0.86)

    def test_one_week_and_one_month_do_not_depend_on_it(self):
        rows = [hist("2029-12-07", 1.70, "bond_yield"), hist("2030-01-02", 1.75, "bond_yield")]
        m = market(run(history={"JGB 10Y": rows}), "JGB 10Y")
        self.assertIsNone(m["change_value"])
        self.assertEqual((m["changes"]["1w"]["value"], m["changes"]["1m"]["value"]), (7.0, 12.0))

    def test_a_price_in_session_compares_with_the_previous_close_of_its_type(self):
        rows = [hist("2030-01-09", 1.15, "spot", ""), hist("2030-01-09", 1.1604, "reference_rate", ""),
                hist("2030-01-10", 1.30, "spot", "")]
        m = market(run(spot(), history={"EUR/USD": rows}, cfg=deep_merge(CFG, FX)), "EUR/USD")
        self.assertEqual(m["change_value"], 1.09)
        self.assertIn("clôture précédente du 09/01/2030", m["comparison_basis"])

    def test_a_contract_compares_with_itself(self):
        contract = {"month": "2030-03"}
        data = yahoo(bundle(), "WTI", 70.5, "2030-01-10T07:50:00+01:00", "future_last", contract=contract)
        rows = [hist("2030-01-09", 60.0, "future_last", "$/b", "2030-02"), hist("2030-01-09", 70.0, "future_last", "$/b", "2030-03")]
        self.assertEqual(market(run(data, history={"WTI": rows}), "WTI")["change_value"], 0.71)
        self.assertIsNone(market(run(data, history={"WTI": rows[:1]}), "WTI")["change_value"])

    def test_an_index_in_session_compares_with_its_closes(self):
        data = yahoo(bundle(), "Kospi", 3030.0, "2030-01-10T15:00:00+09:00", "intraday")
        m = market(run(data, history={"Kospi": [hist("2030-01-09", 3000.0, "close", "")]}), "Kospi")
        self.assertEqual((m["status"], m["change_value"]), ("delayed", 1.0))


class TestLicence(unittest.TestCase):
    def test_lifted_by_the_collector_that_gives_the_instrument(self):
        self.assertIn("licence", market(run(), "S&P 500")["notes"])
        data = yahoo(bundle(), "Gold", 3000.5, "2030-01-10T07:50:00+01:00", "future_last", contract={"month": "2030-02"})
        s = run(data)
        self.assertNotIn("licence", market(s, "S&P 500")["notes"])
        self.assertEqual(s["edition"]["production"]["missing"][0],
                         {"block": "markets", "items": ["S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50", "Brent", "WTI"],
                          "reason": "source_unavailable"})
        data["collectors"][-1]["status"] = "skipped"
        self.assertIn("licence", market(run(data), "S&P 500")["notes"])

    def test_csi_300_without_data_is_left_uncollected(self):
        data = yahoo(bundle(), "Gold", 3000.5, "2030-01-10T07:50:00+01:00", "future_last", contract={"month": "2030-02"})
        m = market(run(data), "CSI 300")
        self.assertEqual((m["value"], m["status"]), (None, "unavailable"))
        self.assertIn("non collecté", m["notes"])
        stale = yahoo(copy.deepcopy(data), "CSI 300", 4000.0, "2030-01-02T15:00:00+08:00", "close", precision="convention")
        self.assertIsNone(market(run(stale), "CSI 300")["value"])

    def test_credit_spreads_never_have_a_source(self):
        data = yahoo(bundle(), "Gold", 3000.5, "2030-01-10T07:50:00+01:00", "future_last", contract={"month": "2030-02"})
        self.assertIsNone(market(run(data), "US HY OAS"))


class TestModule(unittest.TestCase):
    def test_status_of_every_usable_type(self):
        self.assertEqual({t for t, s in ns.STATUS_BY_TYPE.items() if s == "delayed"}, {"spot", "future_last", "intraday"})
        self.assertNotIn("estimate", ns.STATUS_BY_TYPE)

    def test_the_lists_of_the_default_configuration_are_readable(self):
        cfg = nz.edition_config(load_config())
        for code in cfg.get("collect", {}).get("priority", {}):
            self.assertIsNotNone(instrument_spec(code, cfg), code)
            self.assertTrue(ns.priority(code, cfg))

    def test_main_type(self):
        self.assertEqual([ns.main_type(o) for o in (["yahoo:spot", "ecb:reference_rate"], ["yahoo"], None)], ["spot", None, None])


if __name__ == "__main__":
    unittest.main()
