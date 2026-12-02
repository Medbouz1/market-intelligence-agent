"""Horizon rows and sparklines of the quant block. Every figure is fictitious."""
import copy
import json
import unittest

from market_intelligence.engine import MARKETS
from market_intelligence.quant.horizon_rows import KEYS, LABELS, horizons, sparklines
from market_intelligence.quant.inputs import grouped

from tests.test_quant_fakes import CFG, World, bars, item, ramp, rate, stored, weekdays

SPOT = {"data_type": "spot", "tz": "Europe/London", "close_time": "23:59"}
EIGHT = "2030-01-10T07:55:00+01:00"


def year(levels, n=275, base=100.0):
    """``n`` weekdays to 2030-01-09 at ``base``, except the dated ``levels``."""
    return bars([levels.get(day, base) for day in weekdays(n)], dates=weekdays(n))


LEVELS = {"2029-01-09": 96.0, "2029-06-15": 125.0, "2029-09-03": 80.0, "2029-12-31": 110.0, "2030-01-01": 108.0,
          "2030-01-02": 105.0, "2030-01-03": 101.0, "2030-01-04": 112.0, "2030-01-07": 115.0, "2030-01-08": 116.0,
          "2030-01-09": 120.0}


def rows_of(world):
    return {row["instrument"]: row for row in horizons(world.inputs())[0]}


class TestPrices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        world = World().market(item("S&P 500", 120.0))
        world.ohlcv("^GSPC", year(LEVELS), instrument="S&P 500")
        cls.row = rows_of(world)["S&P 500"]

    def test_every_horizon_by_hand(self):
        expected = {"1d": 100 * (120 / 116 - 1), "5d": 100 * (120 / 105 - 1), "mtd": 100 * (120 / 110 - 1),
                    "ytd": 100 * (120 / 110 - 1), "1y": 25.0, "dist_high_52w": -4.0, "dist_low_52w": 50.0}
        for key, value in expected.items():
            self.assertAlmostEqual(self.row[key], value, places=10, msg=key)
        self.assertEqual(self.row["streak"], 4)

    def test_values_are_not_rounded(self):
        self.assertNotEqual(self.row["1d"], round(self.row["1d"], 4))

    def test_reference_dates(self):
        self.assertEqual(self.row["refs"], {
            "1d": "2030-01-08", "5d": "2030-01-02", "mtd": "2029-12-31", "ytd": "2029-12-31", "1y": "2029-01-09",
            "dist_high_52w": "2029-06-15", "dist_low_52w": "2029-09-03", "streak": "2030-01-03"})

    def test_labels_unit_and_time(self):
        self.assertEqual((self.row["label"], self.row["unit"], self.row["group"]),
                         ("S&P 500", "%", "Actions États-Unis"))
        self.assertEqual((self.row["asof"], self.row["date"], self.row["data_type"]),
                         ("2030-01-09T16:00:00-05:00", "2030-01-09", "close"))
        self.assertEqual((self.row["reason"], self.row["reasons"], self.row["note"]), (None, {}, None))

    def test_sources_are_the_observation_and_the_series(self):
        self.assertEqual(len(self.row["source_ids"]), 2)
        self.assertIn("OFF-1", self.row["source_ids"])

    def test_serialisable(self):
        json.dumps(self.row)


class TestRates(unittest.TestCase):
    def test_basis_points_from_the_history(self):
        world = World().market(rate("UST 10Y", 4.20))
        world.history = {"UST 10Y": stored({d: LEVELS.get(d, 100.0) / 25 for d in weekdays(275)[:-1]})}
        row = rows_of(world)["UST 10Y"]
        self.assertEqual((row["unit"], row["group"], row["label"]), ("pb", "Taux", "Treasury 10 ans"))
        self.assertAlmostEqual(row["1d"], -44.0)                 # 4,20 against 116 / 25 = 4,64
        self.assertAlmostEqual(row["5d"], 0.0)                   # 105 / 25 = 4,20
        self.assertAlmostEqual(row["ytd"], -20.0)                # 110 / 25 = 4,40
        self.assertAlmostEqual(row["1y"], 36.0)                  # 96 / 25 = 3,84
        self.assertAlmostEqual(row["dist_high_52w"], -80.0)      # 125 / 25 = 5,00
        self.assertAlmostEqual(row["dist_low_52w"], 100.0)       # 80 / 25 = 3,20
        self.assertEqual((row["streak"], row["source_ids"]), (-1, ["OFF-1"]))

    def test_volatility_in_points(self):
        world = World().market(item("VIX", 16.02))
        world.ohlcv("^VIX", bars([15.5, 16.02]), instrument="VIX")
        row = rows_of(world)["VIX"]
        self.assertEqual((row["1d"], row["unit"], row["group"]), (0.52, "pts", "Volatilité"))


class TestSpot(unittest.TestCase):
    """The displayed observation (8:00) closes the series of completed daily closes of its own type."""

    def world(self, value=1.21, closes=(1.10, 1.12, 1.15, 1.18, 1.16, 1.20), **fields):
        world = World().market(item("EUR/USD", value, EIGHT, "spot"))
        world.ohlcv("EURUSD=X", bars(list(closes)), instrument="EUR/USD", **(SPOT | fields))
        return world

    def test_change_since_the_previous_completed_close(self):
        row = rows_of(self.world())["EUR/USD"]
        self.assertAlmostEqual(row["1d"], 100 * (1.21 / 1.20 - 1), places=10)
        self.assertEqual((row["refs"]["1d"], row["asof"], row["date"]), ("2030-01-09", EIGHT, "2030-01-10"))
        self.assertAlmostEqual(row["5d"], 100 * (1.21 / 1.12 - 1), places=10)

    def test_the_streak_counts_completed_sessions_only(self):
        row = rows_of(self.world())["EUR/USD"]
        self.assertEqual((row["streak"], row["refs"]["streak"]), (1, "2030-01-08"))       # 1,16 to 1,20; 1,18 to 1,16
        row = rows_of(self.world(closes=(1.10, 1.12, 1.15, 1.18, 1.22, 1.20)))["EUR/USD"]
        self.assertEqual(row["streak"], -1)

    def test_a_truncated_streak_is_a_lower_bound(self):
        row = rows_of(self.world(closes=(1.10, 1.12, 1.15)))["EUR/USD"]
        self.assertEqual(row["streak"], 2)
        self.assertEqual(row["note"], "série d'au moins 2 séances : historique tronqué")
        self.assertIn("au moins 1 séance :", rows_of(self.world(closes=(1.10, 1.12)))["EUR/USD"]["note"])

    def test_another_unit_or_series_is_not_brought_together(self):
        for value in (120.0, 0.6):
            row = rows_of(self.world(value=value))["EUR/USD"]
            self.assertTrue(all(row[key] is None for key in KEYS))
            self.assertIn("unité ou série différente", row["reason"])

    def test_a_future_of_another_month_is_not_brought_together(self):
        world = World().market(item("Gold", 2010.0, EIGHT, "future_last", contract={"month": "2030-02"}))
        world.ohlcv("GCJ30", bars([2000.0, 2005.0]), instrument="Gold", data_type="future_last",
                    contract={"month": "2030-04"})
        row = rows_of(world)["Gold"]
        self.assertEqual((row["date"], row["data_type"]), ("2030-01-09", "future_last"))
        self.assertAlmostEqual(row["1d"], 0.25)
        self.assertIn("observation affichée", row["note"])

    def future(self, closes, dates=None, shown=2010.0):
        world = World().market(item("Gold", shown, EIGHT, "future_last", contract={"month": "2030-02"}))
        rows = bars(closes, dates=dates) if dates else bars(closes)
        world.ohlcv("GCG30", rows, instrument="Gold", data_type="future_last", contract={"month": "2030-02"})
        return rows_of(world)["Gold"]

    def test_the_finished_session_goes_with_a_price_of_the_morning(self):
        row = self.future([2000.0, 2100.0, 2058.0])
        self.assertEqual((row["session"]["date"], row["session"]["reference_date"], row["session"]["close"]),
                         ("2030-01-09", "2030-01-08", 2058.0))
        self.assertAlmostEqual(row["session"]["change"], -2.0)
        self.assertAlmostEqual(row["1d"], 100 * (2010 / 2058 - 1))

    def test_no_finished_session_without_two_close_rows(self):
        self.assertIsNone(self.future([2058.0])["session"])
        self.assertIsNone(self.future([2000.0, 2058.0], ["2029-12-18", "2030-01-09"])["session"])

    def test_a_close_is_its_own_session(self):
        world = World().market(item("S&P 500", 120.0))
        world.ohlcv("^GSPC", bars([100.0, 120.0]), instrument="S&P 500")
        self.assertIsNone(rows_of(world)["S&P 500"]["session"])

    def test_reference_rate_shown_spot_series(self):
        world = World().market(item("EUR/USD", 1.19, "2030-01-09T14:15:00+01:00", "reference_rate"))
        world.ohlcv("EURUSD=X", bars([1.18, 1.20]), instrument="EUR/USD", **SPOT)
        row = rows_of(world)["EUR/USD"]
        self.assertEqual((row["data_type"], row["date"]), ("spot", "2030-01-09"))
        self.assertIn("observation affichée", row["note"])
        self.assertNotIn("OFF-1", row["source_ids"])

    def test_the_history_of_the_displayed_type_comes_before_another_series(self):
        world = World().market(item("EUR/USD", 1.19, "2030-01-09T14:15:00+01:00", "reference_rate"))
        world.ohlcv("EURUSD=X", bars([1.18, 1.20]), instrument="EUR/USD", **SPOT)
        world.history = {"EUR/USD": stored({"2030-01-08": 1.17}, "reference_rate", "")}
        row = rows_of(world)["EUR/USD"]
        self.assertEqual(row["data_type"], "reference_rate")
        self.assertAlmostEqual(row["1d"], 100 * (1.19 / 1.17 - 1))


class TestDailyClose(unittest.TestCase):
    """Without an intraday price, the observation is the daily close of the same series (its settlement, a close)."""

    def row(self, item_type, series_type, value=2005.0, **contract):
        world = World().market(item("Gold", value, data_type=item_type, contract=contract.get("shown")))
        world.ohlcv("GC", bars([2000.0, 2000.0, 2005.0]), instrument="Gold", data_type=series_type,
                    contract=contract.get("held"))
        world.history = {"Gold": stored({"2030-01-08": 1.0}, item_type, "$/oz")}
        return rows_of(world)["Gold"]

    def test_a_settlement_belongs_to_the_series_of_its_future(self):
        month = {"month": "2030-02"}
        row = self.row("settlement", "future_last", shown=month, held=month)
        self.assertEqual((row["1d"], row["data_type"], row["streak"], row["note"]), (0.25, "settlement", 1, None))

    def test_a_close_belongs_to_the_spot_series(self):
        row = self.row("close", "spot")
        self.assertEqual((row["1d"], row["data_type"]), (0.25, "close"))

    def test_another_contract_does_not(self):
        row = self.row("settlement", "future_last", shown={"month": "2030-04"}, held={"month": "2030-02"})
        self.assertIn("observation affichée", row["note"])

    def test_a_value_that_is_not_that_close_is_refused(self):
        self.assertIn("contredit", self.row("close", "spot", value=2050.0)["reason"])


class TestCoherence(unittest.TestCase):
    def test_a_series_that_contradicts_the_observation_of_the_same_day(self):
        world = World().market(item("S&P 500", 120.0))
        world.ohlcv("^GSPC", bars([115.0, 121.0]), instrument="S&P 500")
        row = rows_of(world)["S&P 500"]
        self.assertTrue(all(row[key] is None for key in KEYS))
        self.assertIn("contredit", row["reason"])
        self.assertIn("09/01/2030", row["reason"])

    def test_within_the_tolerance_the_observation_is_the_level(self):
        world = World().market(item("S&P 500", 120.0))
        world.ohlcv("^GSPC", bars([100.0, 120.05]), instrument="S&P 500")
        self.assertEqual(rows_of(world)["S&P 500"]["1d"], 20.0)

    def test_the_series_never_goes_past_the_observation_shown(self):
        world = World().market(item("S&P 500", 115.0, "2030-01-08T16:00:00-05:00"))
        world.ohlcv("^GSPC", bars([100.0, 115.0, 200.0]), instrument="S&P 500")
        row = rows_of(world)["S&P 500"]
        self.assertEqual((row["date"], row["1d"]), ("2030-01-08", 15.0))


class TestMissing(unittest.TestCase):
    def test_short_history_gives_reasons(self):
        world = World().market(item("S&P 500", 120.0))
        world.ohlcv("^GSPC", bars([100.0, 120.0]), instrument="S&P 500")
        row = rows_of(world)["S&P 500"]
        self.assertEqual((row["1d"], row["streak"]), (20.0, 1))
        self.assertEqual({key for key in KEYS if row[key] is None}, {"5d", "mtd", "ytd", "1y", "dist_high_52w",
                                                                    "dist_low_52w"})
        self.assertEqual(set(row["reasons"]), {"5d", "mtd", "ytd", "1y", "dist_high_52w", "dist_low_52w"})
        self.assertEqual(row["reasons"]["5d"], "historique insuffisant (n = 2, 6 requis)")
        self.assertIn("avant le 01/01/2030", row["reasons"]["ytd"])
        self.assertEqual(row["reason"], "5 séances, mois, année, 1 an, plus haut 52 semaines, plus bas 52 semaines : "
                                        "historique depuis le 08/01/2030 (n = 2)")

    def test_one_observation_and_nothing_else(self):
        row = rows_of(World().market(item("S&P 500", 120.0)))["S&P 500"]
        self.assertTrue(all(row[key] is None for key in KEYS))
        self.assertEqual(row["refs"], {})
        self.assertEqual(set(row["reasons"]), set(KEYS))

    def test_a_long_gap_before_the_last_session(self):
        world = World().market(item("S&P 500", 120.0))
        world.ohlcv("^GSPC", bars([100.0, 120.0], dates=["2029-12-20", "2030-01-09"]), instrument="S&P 500")
        row = rows_of(world)["S&P 500"]
        self.assertIsNone(row["1d"])
        self.assertIn("20/12/2029", row["reasons"]["1d"])
        self.assertIn("écart de 20 j", row["reason"])

    def test_a_null_or_negative_price_gives_no_return(self):
        world = World().market(item("WTI", 20.0, data_type="future_last", contract={"month": "2030-02"}))
        world.ohlcv("CLG30", bars([-37.63, 20.0]), instrument="WTI", data_type="future_last",
                    contract={"month": "2030-02"})
        row = rows_of(world)["WTI"]
        self.assertIsNone(row["1d"])
        self.assertIn("nul ou négatif", row["reasons"]["1d"])

    def test_the_twelve_are_always_there_the_others_when_known(self):
        rows = rows_of(World())
        self.assertEqual(set(rows), set(MARKETS))
        self.assertIn("non collecté", rows["Gold"]["reason"])
        self.assertEqual((rows["Gold"]["asof"], rows["Gold"]["source_ids"]), (None, []))

    def test_an_instrument_without_observation_but_with_a_series(self):
        world = World()
        world.ohlcv("^KS11", bars([101.0, 100.0, 101.0], end="2030-01-10"), instrument="Kospi", tz="Asia/Seoul",
                    close_time="15:30")
        row = rows_of(world)["Kospi"]
        self.assertEqual((row["date"], row["1d"], row["asof"]), ("2030-01-10", 1.0, "2030-01-10T15:30:00+09:00"))
        self.assertIsNone(row["note"])

    def test_all_null_is_said_once_in_the_note_of_the_block(self):
        rows, note = horizons(World().inputs())
        self.assertEqual(len(rows), 12)
        self.assertIn("12 instruments sans aucun horizon", note)

    def test_nothing_to_say(self):
        world = World().market(*[item(code, 100.0, data_type="close") for code in MARKETS])
        for n, code in enumerate(MARKETS):
            world.ohlcv("T" + str(n), year(LEVELS | {"2030-01-09": 100.0}), instrument=code)
        rows, note = horizons(world.inputs())
        self.assertIsNone(note)
        self.assertTrue(all(row["reason"] is None for row in rows))


class TestOrder(unittest.TestCase):
    def test_configured_groups_then_the_others(self):
        world = World().market(item("VIX", 16.0), item("S&P 500", 100.0), rate("UST 10Y", 4.0),
                               item("DAX", 100.0), item("DXY", 100.0))
        rows = horizons(world.inputs())[0]
        groups = list(dict.fromkeys(row["group"] for row in rows))
        self.assertEqual(groups, ["Actions États-Unis", "Actions Europe", "Taux", "Devises", "Matières premières",
                                  "Volatilité"])
        self.assertEqual([r["instrument"] for r in rows][:2], ["S&P 500", "Nasdaq 100"])

    def test_every_configured_instrument_exists_once(self):
        from market_intelligence.config import instrument_spec
        from market_intelligence.normalize_base import edition_config
        codes = [code for group in CFG["quant"]["horizons"]["groups"] for code in group["instruments"]]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual([c for c in codes if instrument_spec(c, edition_config(CFG)) is None], [])
        self.assertLessEqual(set(MARKETS), set(codes))

    def test_an_instrument_of_no_group_takes_its_asset_class(self):
        world = World(cfg=copy.deepcopy(CFG)).market(item("DAX", 100.0))
        world.cfg["quant"]["horizons"]["groups"] = [{"name": "Essai", "instruments": ["S&P 500"]}]
        groups = {r["instrument"]: r["group"] for r in horizons(world.inputs())[0]}
        self.assertEqual((groups["S&P 500"], groups["DAX"], groups["UST 2Y"]), ("Essai", "Actions", "Taux"))


class TestGrouped(unittest.TestCase):
    def test_keys_of_one_reason_are_brought_together(self):
        self.assertIsNone(grouped({}, LABELS))
        self.assertEqual(grouped({"1y": "court", "ytd": "ancien", "5d": "court"}, LABELS),
                         "5 séances, 1 an : court ; année : ancien")
        self.assertEqual(grouped(dict.fromkeys(KEYS, "non collecté"), LABELS), "non collecté")


class TestSparklines(unittest.TestCase):
    def test_the_last_sixty_closes_ascending(self):
        world = World()
        world.ohlcv("^GSPC", bars(ramp(80)), instrument="S&P 500")
        lines, note, ids = sparklines(world.inputs(), ["S&P 500"])
        self.assertEqual((len(lines["S&P 500"]), lines["S&P 500"][0], lines["S&P 500"][-1]), (60, 120.0, 179.0))
        self.assertIsNone(note)
        self.assertEqual(len(ids), 1)

    def test_a_shorter_line_is_said(self):
        world = World()
        world.ohlcv("^GSPC", bars(ramp(34)), instrument="S&P 500")
        lines, note, _ids = sparklines(world.inputs(), ["S&P 500"])
        self.assertEqual(len(lines["S&P 500"]), 34)
        self.assertIn("S&P 500 (34)", note)

    def test_too_short_or_absent_gives_no_line(self):
        world = World()
        world.ohlcv("^GSPC", bars(ramp(19)), instrument="S&P 500")
        lines, note, ids = sparklines(world.inputs(), ["S&P 500", "XLK"])
        self.assertEqual((lines, ids), ({}, []))
        self.assertIn("S&P 500", note)
        self.assertIn("XLK", note)

    def test_the_line_restarts_after_a_long_gap(self):
        world = World()
        dates = weekdays(40, "2029-11-01") + weekdays(25)
        world.ohlcv("^GSPC", bars(ramp(65), dates=dates), instrument="S&P 500")
        self.assertEqual(sparklines(world.inputs(), ["S&P 500"])[0]["S&P 500"], ramp(25, 140.0))

    def test_an_intraday_observation_is_not_a_close(self):
        world = World().market(item("EUR/USD", 9.9, EIGHT, "spot"))
        world.ohlcv("EURUSD=X", bars(ramp(30)), instrument="EUR/USD", **SPOT)
        self.assertEqual(sparklines(world.inputs(), ["EUR/USD"])[0]["EUR/USD"][-1], 129.0)


if __name__ == "__main__":
    unittest.main()
