"""Curve points, slopes and spreads of the quant block. Every figure is fictitious."""
import json
import unittest

from market_intelligence import curves as cv
from market_intelligence.quant.curve_points import curves
from market_intelligence.quant.inputs import Missing

from tests.test_quant_fakes import World, document, official, rate, sha, stored


def world():
    out = World().market(rate("UST 2Y", 3.63), rate("UST 10Y", 4.12), rate("UST 30Y", 4.74))
    out.history = {"UST 2Y": stored({"2029-12-07": 3.50, "2030-01-08": 3.64}),
                   "UST 10Y": stored({"2029-12-07": 4.00, "2030-01-08": 4.06})}
    return out


def points(found):
    return {(p["country"], p["tenor"]): p for p in found["points"]}


class TestPoints(unittest.TestCase):
    def test_latest_previous_day_and_about_one_month_before(self):
        p = points(curves(world().inputs())[0])["US", "2Y"]
        self.assertEqual((p["value"], p["prev_1d"], p["prev_1m"]), (3.63, 3.64, 3.50))
        self.assertEqual(p["refs"], {"1d": "2030-01-08", "1m": "2029-12-07"})
        self.assertEqual((p["asof"], p["date"], p["instrument"], p["label"]),
                         ("2030-01-09T15:30:00-05:00", "2030-01-09", "UST 2Y", "Treasury 2 ans"))
        self.assertEqual((p["source_ids"], p["reason"]), (["OFF-1"], None))

    def test_countries_and_tenors_in_order_configured_instruments_only(self):
        w = World().market(*[rate(p + " " + t, 4.0) for p in ("JGB", "Gilt", "UST", "Bund") for t in ("30Y", "2Y", "10Y")])
        found = curves(w.inputs())[0]["points"]
        self.assertEqual([(p["country"], p["tenor"]) for p in found],
                         [(c, t) for c in ("US", "DE", "UK", "JP") for t in ("2Y", "10Y", "30Y")])

    def test_without_history(self):
        p = points(curves(world().inputs())[0])["US", "30Y"]
        self.assertEqual((p["value"], p["prev_1d"], p["prev_1m"], p["refs"]), (4.74, None, None, {}))
        self.assertIn("historique insuffisant", p["reason"])

    def test_a_previous_observation_too_old_is_not_the_day_before(self):
        w = world()
        w.history["UST 30Y"] = stored({"2029-12-07": 4.60})
        p = points(curves(w.inputs())[0])["US", "30Y"]
        self.assertEqual((p["prev_1d"], p["prev_1m"]), (None, 4.60))
        self.assertIn("07/12/2029", p["reason"])

    def test_a_yield_not_collected_is_no_point_and_is_named(self):
        found, note = curves(world().inputs())
        self.assertEqual([p["instrument"] for p in found["points"]], ["UST 2Y", "UST 10Y", "UST 30Y"])
        self.assertIn("points absents : Bund 2 ans", note)
        self.assertNotIn("Treasury", note)
        self.assertEqual(found["note"], note)

    def test_the_observations_of_the_bundle_are_enough(self):
        w = World().market(rate("UST 2Y", 3.63))
        w.documents.append(document(sha("ust"), "UST", kind="official"))
        w.observations = [official("UST 2Y", v, d, sha("ust"))
                          for d, v in (("2029-12-07", 3.50), ("2030-01-08", 3.64), ("2030-01-09", 3.63))]
        p = points(curves(w.inputs())[0])["US", "2Y"]
        self.assertEqual((p["prev_1d"], p["prev_1m"]), (3.64, 3.50))

    def test_another_type_is_never_the_previous_point(self):
        w = world()
        w.history["UST 2Y"] = stored({"2030-01-08": 3.99}, "bond_yield")
        self.assertIsNone(points(curves(w.inputs())[0])["US", "2Y"]["prev_1d"])


class TestSlopes(unittest.TestCase):
    def test_those_of_curves(self):
        w = world()
        found = curves(w.inputs())[0]
        rows = {code: [dict(r) for r in history] for code, history in w.history.items()}
        expected = cv.curves_block(w.snapshot(), rows, w.cfg)
        self.assertEqual(found["slopes"], expected["slopes"][:3])
        self.assertEqual(found["spreads"], [r for r in expected["spreads"] if r["code"] != "Gilt-Bund 10Y"])
        slope = next(r for r in found["slopes"] if r["code"] == "US 2s10s")
        self.assertEqual((slope["value"], slope["changes"]["1d"]["value"]), (49.0, 7.0))

    def test_their_changes_use_the_bundle_too(self):
        w = World().market(rate("UST 2Y", 3.63), rate("UST 10Y", 4.12))
        w.documents.append(document(sha("ust"), "UST", kind="official"))
        w.observations = [official(code, v, "2030-01-08", sha("ust"))
                          for code, v in (("UST 2Y", 3.64), ("UST 10Y", 4.06))]
        slope = next(r for r in curves(w.inputs())[0]["slopes"] if r["code"] == "US 2s10s")
        self.assertEqual(slope["changes"]["1d"]["value"], 7.0)


    def test_a_row_without_any_leg_is_left_out_a_row_with_one_leg_says_why(self):
        found = curves(World().market(rate("UST 2Y", 3.63), rate("Bund 10Y", 2.5)).inputs())[0]
        self.assertEqual({r["code"] for r in found["slopes"]}, {"US 2s10s", "US 2s30s", "DE 2s10s", "DE 10s30s"})
        self.assertTrue(all(r["value"] is None and "non collecté" in r["reason"] for r in found["slopes"]))


class TestBlock(unittest.TestCase):
    def test_sources_and_serialisable(self):
        found, _note = curves(world().inputs())
        self.assertEqual(found["source_ids"], ["OFF-1"])
        self.assertEqual(set(found), {"points", "slopes", "spreads", "source_ids", "note"})
        json.dumps(found)

    def test_no_yield_at_all(self):
        with self.assertRaisesRegex(Missing, "aucun rendement"):
            curves(World().inputs())


if __name__ == "__main__":
    unittest.main()
