"""Sovereign slopes and 10-year spreads: every figure, date and source here is fictitious."""
import copy
import json
import unittest

from market_intelligence import curves as cv
from market_intelligence.config import load_config
from market_intelligence.normalize import normalize

from tests.test_normalize import BUNDLE, NOW

CFG = load_config()
SOURCES = {"OFF": {"id": "OFF", "kind": "official"}, "PRESS": {"id": "PRESS", "kind": "press"}}
US, DE = "15:30:00-05:00", "12:00:00+01:00"


def leg(code, value, day="2030-01-09", clock=US, **extra):
    return {"instrument": code, "value": value, "unit": "%", "data_type": "yield_curve", "contract": None,
            "asof": day + "T" + clock, "source_id": "OFF", "verification": {"status": "confirmed", "checks": []}} | extra


def book(*legs):
    return {item["instrument"]: item for item in legs}


def hist(values, data_type="yield_curve"):
    return [{"date": d, "close": v, "unit": "%", "data_type": data_type, "contract": None} for d, v in values.items()]


def slope(code, legs, rows=None, cfg=CFG):
    return next(r for r in cv.slope_rows(legs, SOURCES, rows or {}, cfg) if r["code"] == code)


def spread(code, legs, rows=None):
    return next(r for r in cv.spread_rows(legs, SOURCES, rows or {}, CFG) if r["code"] == code)


TWO_TEN = book(leg("UST 2Y", 3.63), leg("UST 10Y", 4.12), leg("UST 30Y", 4.74))
HISTORY = {"UST 2Y": hist({"2029-12-07": 3.50, "2030-01-02": 3.60, "2030-01-08": 3.64}),
           "UST 10Y": hist({"2029-12-07": 4.00, "2030-01-02": 4.02, "2030-01-08": 4.06})}


class TestDefinitions(unittest.TestCase):
    def test_three_slopes_per_sovereign_and_three_spreads(self):
        self.assertEqual([r["code"] for r in cv.slope_rows({}, {}, {}, CFG)],
                         [c + " " + m for c in ("US", "DE", "UK", "JP") for m in ("2s10s", "10s30s", "2s30s")])
        self.assertEqual([(r["code"], r["minuend"], r["subtrahend"]) for r in cv.spread_rows({}, {}, {}, CFG)],
                         [("UST-Bund 10Y", "UST 10Y", "Bund 10Y"), ("Gilt-Bund 10Y", "Gilt 10Y", "Bund 10Y"),
                          ("UST-JGB 10Y", "UST 10Y", "JGB 10Y")])

    def test_every_row_has_the_declared_fields(self):
        for row in cv.slope_rows(TWO_TEN, SOURCES, HISTORY, CFG) + cv.spread_rows({}, {}, {}, CFG):
            self.assertEqual(set(row), set(cv.CurveRow.__annotations__), row["code"])
            self.assertEqual(set(row["changes"]), {"1d", "1w", "1m"})


class TestSlopes(unittest.TestCase):
    def test_value_class_and_sources(self):
        r = slope("US 2s10s", TWO_TEN)
        self.assertEqual((r["value"], r["unit"], r["status"], r["date"], r["reason"]),
                         (49.0, "pb", "calculated", "2030-01-09", None))
        self.assertEqual((r["data_class"], r["source_ids"], r["data_types"]), ("officielle", ["OFF"], ["yield_curve"]))
        self.assertEqual((r["kind"], r["label"]), ("slope", "Pente US 2-10 ans"))
        self.assertIn("calculé : Treasury 10 ans", r["text"])
        self.assertEqual([slope(c, TWO_TEN)["value"] for c in ("US 10s30s", "US 2s30s")], [62.0, 111.0])

    def test_negative_slope_and_half_up(self):
        self.assertEqual(slope("US 2s10s", book(leg("UST 2Y", 4.0), leg("UST 10Y", 3.5)))["value"], -50.0)
        legs = book(leg("JGB 2Y", 1.000), leg("JGB 10Y", 1.815))
        self.assertEqual(slope("JP 2s10s", legs)["value"], 82.0)

    def test_the_weakest_class_wins(self):
        legs = book(leg("UST 2Y", 3.63), leg("UST 10Y", 4.12, source_id="PRESS"))
        r = slope("US 2s10s", legs)
        self.assertEqual((r["data_class"], r["source_ids"]), ("agence", ["OFF", "PRESS"]))
        legs = book(leg("UST 2Y", 3.63), leg("UST 10Y", 4.12, verification={"status": "unverified"}))
        self.assertEqual(slope("US 2s10s", legs)["data_class"], "non vérifiée")

    def test_missing_leg(self):
        for legs in (book(leg("UST 2Y", 3.63)), book(leg("UST 2Y", 3.63), {"instrument": "UST 10Y", "value": None})):
            r = slope("US 2s10s", legs)
            self.assertEqual((r["value"], r["status"], r["date"], r["data_class"], r["source_ids"]),
                             (None, "not_calculated", None, None, []))
            self.assertIn("non calculé", r["text"])
            self.assertIn("Treasury 10 ans non collecté", r["reason"])
            self.assertEqual(r["dates"], {"UST 10Y": None, "UST 2Y": "2030-01-09"})
            self.assertTrue(all(c["value"] is None for c in r["changes"].values()))

    def test_different_days_are_not_combined(self):
        r = slope("US 2s10s", book(leg("UST 2Y", 3.63, "2030-01-08"), leg("UST 10Y", 4.12)), HISTORY)
        self.assertEqual((r["value"], r["status"]), (None, "not_calculated"))
        self.assertIn("08/01/2030", r["reason"])
        self.assertIn("09/01/2030", r["reason"])
        self.assertEqual(r["dates"], {"UST 10Y": "2030-01-09", "UST 2Y": "2030-01-08"})

    def test_local_dates_count_not_utc(self):
        legs = book(leg("UST 10Y", 4.12, clock="21:30:00-05:00"), leg("JGB 10Y", 1.8, clock="01:00:00+09:00"))
        self.assertEqual(spread("UST-JGB 10Y", legs)["value"], 232.0)

    def test_mixed_types_and_contradicted_legs_are_said(self):
        legs = book(leg("UST 2Y", 3.63, data_type="bond_yield"), leg("UST 10Y", 4.12))
        r = slope("US 2s10s", legs)
        self.assertEqual(r["data_types"], ["bond_yield", "yield_curve"])
        self.assertTrue([n for n in r["notes"] if "types de données différents" in n])
        legs = book(leg("UST 2Y", 3.63), leg("UST 10Y", 4.12, verification={"status": "contradicted"}))
        self.assertTrue([n for n in slope("US 2s10s", legs)["notes"] if "contredite" in n])

    def test_the_new_instruments_need_no_prepared_configuration(self):
        legs = book(leg("Bund 10Y", 2.5), leg("Bund 30Y", 3.1), leg("Gilt 2Y", 4.0), leg("Gilt 30Y", 5.0))
        self.assertEqual(slope("DE 10s30s", legs)["value"], 60.0)
        self.assertEqual(slope("UK 2s30s", legs)["value"], 100.0)


class TestChanges(unittest.TestCase):
    def test_day_week_month(self):
        c = slope("US 2s10s", TWO_TEN, HISTORY)["changes"]
        self.assertEqual({k: (v["value"], v["reference_date"], v["reference_value"]) for k, v in c.items()},
                         {"1d": (7.0, "2030-01-08", 42.0), "1w": (7.0, "2030-01-02", 42.0),
                          "1m": (-1.0, "2029-12-07", 50.0)})
        self.assertTrue(all(v["unit"] == "pb" and v["reason"] is None for v in c.values()))

    def test_no_history(self):
        for entry in slope("US 2s10s", TWO_TEN)["changes"].values():
            self.assertIsNone(entry["value"])
            self.assertIn("historique", entry["reason"])

    def test_legs_must_share_the_reference_date(self):
        rows = {"UST 2Y": hist({"2030-01-07": 3.60}), "UST 10Y": hist({"2030-01-07": 4.05, "2030-01-08": 4.06})}
        entry = slope("US 2s10s", TWO_TEN, rows)["changes"]["1d"]
        self.assertIsNone(entry["value"])
        self.assertIn("08/01/2030", entry["reason"])
        rows["UST 2Y"] += hist({"2030-01-02": 3.6})
        rows["UST 10Y"] += hist({"2030-01-01": 4.0})
        self.assertIsNone(slope("US 2s10s", TWO_TEN, rows)["changes"]["1w"]["value"])

    def test_another_type_or_a_far_reference_never_serves(self):
        rows = {"UST 2Y": hist({"2030-01-08": 3.6}, "bond_yield"), "UST 10Y": hist({"2030-01-08": 4.0})}
        self.assertIsNone(slope("US 2s10s", TWO_TEN, rows)["changes"]["1d"]["value"])
        rows = {c: hist({"2029-10-01": v}) for c, v in (("UST 2Y", 3.0), ("UST 10Y", 4.0))}
        self.assertTrue(all(e["value"] is None for e in slope("US 2s10s", TWO_TEN, rows)["changes"].values()))

    def test_no_look_ahead(self):
        rows = {code: values + hist({"2030-01-09": 9.0, "2030-01-10": 9.0}) for code, values in HISTORY.items()}
        self.assertEqual(slope("US 2s10s", TWO_TEN, rows), slope("US 2s10s", TWO_TEN, HISTORY))

    def test_spread(self):
        legs = book(leg("UST 10Y", 4.12), leg("Bund 10Y", 2.57, clock=DE))
        rows = {"UST 10Y": HISTORY["UST 10Y"], "Bund 10Y": hist({"2030-01-08": 2.55})}
        r = spread("UST-Bund 10Y", legs, rows)
        self.assertEqual((r["kind"], r["value"], r["changes"]["1d"]["value"]), ("spread", 155.0, 4.0))


class TestBlock(unittest.TestCase):
    def test_from_a_normalized_snapshot(self):
        snapshot = normalize(copy.deepcopy(BUNDLE), CFG, now=NOW)
        frozen = copy.deepcopy(snapshot)
        block = cv.curves_block(snapshot, HISTORY, CFG)
        by_code = {r["code"]: r for r in block["slopes"] + block["spreads"]}
        self.assertEqual((len(block["slopes"]), len(block["spreads"])), (12, 3))
        self.assertEqual((by_code["US 2s10s"]["value"], by_code["DE 2s10s"]["value"]), (49.0, 49.0))
        self.assertEqual((by_code["UST-Bund 10Y"]["value"], by_code["UST-JGB 10Y"]["value"]), (155.0, 231.0))
        self.assertIn("Gilt 10 ans : donnée périmée (stale) : dernière observation le 02/01/2030",
                      by_code["Gilt-Bund 10Y"]["reason"])
        self.assertIn("Gilt 2 ans non collecté", by_code["UK 2s10s"]["reason"])
        self.assertEqual(by_code["US 2s10s"]["data_class"], "officielle")
        self.assertEqual(snapshot, frozen)
        json.dumps(block)

    def test_leg_after_the_cutoff_is_refused(self):
        snapshot = {"edition": {"asof": "2030-01-09T08:00:00+01:00"}, "sources": [], "markets": [leg("UST 10Y", 4.12)]}
        with self.assertRaisesRegex(ValueError, "après l'heure d'arrêt"):
            cv.curves_block(snapshot, {}, CFG)


if __name__ == "__main__":
    unittest.main()
