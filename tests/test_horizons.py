"""Computed horizons: every figure and date here is fictitious."""
import copy
import unittest
from datetime import date, datetime, timedelta, timezone

from market_intelligence import horizons as hz
from market_intelligence.config import load_config

RATE = {"kind": "rate", "unit": "%", "change_unit": "pb"}
PRICE = {"kind": "price", "unit": "$/oz", "change_unit": "%"}


def row(day, close, data_type="yield_curve", unit="%", contract=None):
    return {"date": day, "close": close, "unit": unit, "data_type": data_type, "contract": contract, "break": None}


def daily(start, closes, **fields):
    """One row per weekday from ``start``."""
    out, day = [], date.fromisoformat(start)
    for close in closes:
        while day.weekday() >= 5:
            day += timedelta(days=1)
        out.append(row(day.isoformat(), close, **fields))
        day += timedelta(days=1)
    return out


def item(day, value, **extra):
    return {"instrument": "UST 10Y", "value": value, "unit": "%", "data_type": "yield_curve", "contract": None,
            "asof": day + "T15:30:00-05:00"} | extra


class TestSeries(unittest.TestCase):
    def test_one_type_one_unit_one_contract_in_date_order(self):
        rows = [row("2030-01-04", 4.2), row("2030-01-02", 4.0), row("2030-01-03", 9.9, data_type="spot"),
                row("2030-01-07", 420.0, unit="pb"), row("2030-01-08", 4.4, contract="2030-03")]
        self.assertEqual([r["date"] for r in hz.series(rows, "yield_curve", "%")], ["2030-01-02", "2030-01-04"])
        self.assertEqual([r["date"] for r in hz.series(rows, "yield_curve", "%", contract="2030-03")], ["2030-01-08"])

    def test_rows_without_type_are_never_mixed_in(self):
        self.assertEqual(hz.series([row("2030-01-02", 4.0, data_type=None)], "yield_curve", "%"), [])

    def test_empty_and_absent_unit_are_the_same(self):
        rows = [row("2030-01-02", 1.15, data_type="reference_rate", unit=None)]
        self.assertEqual(len(hz.series(rows, "reference_rate", "")), 1)

    def test_before_and_until(self):
        rows = daily("2030-01-07", [1, 2, 3, 4])
        self.assertEqual([r["close"] for r in hz.series(rows, "yield_curve", "%", before="2030-01-09")], [1, 2])
        self.assertEqual([r["close"] for r in hz.series(rows, "yield_curve", "%", until="2030-01-09")], [1, 2, 3])


class TestChangeBetween(unittest.TestCase):
    def test_rates_in_basis_points_half_up(self):
        self.assertEqual(hz.change_between(4.06, 4.12, RATE), 6.0)
        self.assertEqual(hz.change_between(1.230, 1.235, RATE), 1.0)        # 0,5 pb rounds up
        self.assertEqual(hz.change_between(1.235, 1.230, RATE), -1.0)
        self.assertEqual(str(hz.change_between(1.2311, 1.2310, RATE)), "0.0")   # never -0.0

    def test_prices_in_percent_two_decimals(self):
        self.assertEqual(hz.change_between(1.1500, 1.1604, PRICE), 0.9)
        self.assertEqual(hz.change_between(100.0, 100.125, PRICE), 0.13)

    def test_spreads_and_points(self):
        self.assertEqual(hz.change_between(300, 310.4, {"kind": "spread", "unit": "pb", "change_unit": "pb"}), 10.0)
        self.assertEqual(hz.change_between(15.5, 16.02, {"kind": "vol", "unit": "", "change_unit": "pts"}), 0.52)

    def test_no_return_from_a_null_or_negative_price(self):
        self.assertIsNone(hz.change_between(0, 5, PRICE))
        self.assertIsNone(hz.change_between(-3, 5, PRICE))


class TestReferences(unittest.TestCase):
    def test_month_before_is_clamped(self):
        self.assertEqual(hz.month_before(date(2030, 3, 31)), date(2030, 2, 28))
        self.assertEqual(hz.month_before(date(2030, 1, 15)), date(2029, 12, 15))

    def test_reference_is_the_last_row_on_or_before_the_target(self):
        rows = daily("2030-01-07", [1, 2, 3, 4, 5])
        self.assertEqual(hz.reference_at(rows, date(2030, 1, 13))["date"], "2030-01-11")
        self.assertEqual(hz.reference_at(rows, date(2030, 1, 9))["close"], 3)

    def test_a_reference_too_old_for_its_label_is_refused(self):
        rows = daily("2030-01-07", [1])
        self.assertIsNotNone(hz.reference_at(rows, date(2030, 1, 14)))
        self.assertIsNone(hz.reference_at(rows, date(2030, 1, 15)))
        self.assertIsNone(hz.reference_at(rows, date(2030, 1, 6)))


class TestLastDay(unittest.TestCase):
    def test_a_date_is_included_and_a_cutoff_excludes_its_paris_day(self):
        self.assertEqual(hz.last_day("2030-01-09"), date(2030, 1, 9))
        self.assertEqual(hz.last_day("2030-01-09T08:00:00+01:00"), date(2030, 1, 8))
        self.assertEqual(hz.last_day(datetime(2030, 1, 8, 23, 30, tzinfo=timezone.utc)), date(2030, 1, 8))

    def test_invalid(self):
        for value in ("hier", "2030-02-30", "2030-01-09T08:00:00", None):
            with self.assertRaisesRegex(ValueError, "Date de coupure"):
                hz.last_day(value)


class TestHorizons(unittest.TestCase):
    """52 weeks and more of daily rows: 2029-01-01 to Wednesday 2030-01-09."""

    @classmethod
    def setUpClass(cls):
        levels = {"2029-06-15": 4.80, "2029-09-03": 3.50, "2029-12-31": 4.10, "2030-01-01": 4.06, "2030-01-02": 4.05,
                  "2030-01-03": 4.01, "2030-01-04": 4.12, "2030-01-07": 4.15, "2030-01-08": 4.16, "2030-01-09": 4.20}
        cls.rows = [dict(r, close=levels.get(r["date"], r["close"])) for r in daily("2029-01-01", [4.00] * 268)]

    def out(self, asof="2030-01-09", rows=None):
        return hz.compute(self.rows if rows is None else rows, RATE, asof, data_type="yield_curve")

    def test_fixture_ends_on_the_expected_day(self):
        self.assertEqual((self.rows[-1]["date"], self.rows[-1]["close"]), ("2030-01-09", 4.20))

    def test_all_keys_with_one_shape(self):
        out = self.out()
        self.assertEqual(tuple(out["values"]), hz.KEYS)
        for key, entry in out["values"].items():
            self.assertEqual(set(entry), {"value", "unit", "reference_date", "reference_value", "reason", "partial"}, key)
        self.assertEqual((out["last"], out["last_date"], out["data_type"]), (4.20, "2030-01-09", "yield_curve"))

    def test_five_sessions(self):
        e = self.out()["values"]["sessions_5"]
        self.assertEqual((e["value"], e["unit"], e["reference_date"], e["reference_value"]),
                         (15.0, "pb", "2030-01-02", 4.05))

    def test_week_month_year_to_date(self):
        v = self.out()["values"]
        self.assertEqual((v["wtd"]["value"], v["wtd"]["reference_date"]), (8.0, "2030-01-04"))
        self.assertEqual((v["mtd"]["value"], v["mtd"]["reference_date"]), (10.0, "2029-12-31"))
        self.assertEqual((v["ytd"]["value"], v["ytd"]["reference_date"]), (10.0, "2029-12-31"))

    def test_52_week_extremes(self):
        v = self.out()["values"]
        self.assertEqual((v["high_52w"]["value"], v["high_52w"]["reference_date"], v["high_52w"]["reference_value"]),
                         (-60.0, "2029-06-15", 4.80))
        self.assertEqual((v["low_52w"]["value"], v["low_52w"]["reference_date"]), (70.0, "2029-09-03"))

    def test_run_of_same_sign_days(self):
        e = self.out()["values"]["run"]
        self.assertEqual((e["value"], e["unit"], e["reference_date"], e["partial"]), (4, "séances", "2030-01-03", False))

    def test_run_down_and_flat(self):
        down = daily("2030-01-07", [4.3, 4.4, 4.2, 4.1])
        e = self.out("2030-01-10", down)["values"]["run"]
        self.assertEqual((e["value"], e["reference_date"], e["partial"]), (-2, "2030-01-08", False))
        e = self.out("2030-01-08", daily("2030-01-07", [4.3, 4.3]))["values"]["run"]
        self.assertEqual((e["value"], e["reference_date"]), (0, "2030-01-07"))

    def test_run_reaching_the_start_of_the_series_is_a_lower_bound(self):
        e = self.out("2030-01-09", daily("2030-01-07", [4.1, 4.2, 4.3]))["values"]["run"]
        self.assertEqual((e["value"], e["partial"]), (2, True))

    def test_no_look_ahead(self):
        past = [r for r in self.rows if r["date"] <= "2029-11-30"]
        self.assertEqual(self.out("2029-11-30"), self.out("2029-11-30", past))
        self.assertEqual(self.out("2029-12-01T08:00:00+01:00"), self.out("2029-11-30"))
        self.assertEqual(self.out("2029-11-30")["last_date"], "2029-11-30")

    def test_input_is_not_modified(self):
        frozen = copy.deepcopy(self.rows)
        self.out()
        self.assertEqual(self.rows, frozen)

    def test_insufficient_history_says_why(self):
        v = self.out("2030-01-09", daily("2030-01-07", [4.1, 4.2, 4.3]))["values"]
        for key in ("sessions_5", "wtd", "mtd", "ytd", "high_52w", "low_52w"):
            self.assertIsNone(v[key]["value"], key)
            self.assertIsNone(v[key]["reference_date"], key)
            self.assertIn("historique insuffisant", v[key]["reason"], key)

    def test_one_or_no_row(self):
        for rows in ([], daily("2030-01-07", [4.1])):
            v = self.out("2030-01-09", rows)["values"]
            self.assertTrue(all(e["value"] is None and e["reason"] for e in v.values()))

    def test_reference_before_the_period_too_old(self):
        rows = daily("2029-12-03", [4.0]) + daily("2030-01-07", [4.1, 4.2])
        v = self.out("2030-01-08", rows)["values"]
        self.assertIsNone(v["ytd"]["value"])
        self.assertIn("2029-12-03", v["ytd"]["reason"])

    def test_gap_in_the_last_sessions(self):
        rows = daily("2029-12-10", [4.0, 4.1]) + daily("2030-01-07", [4.1, 4.2, 4.3, 4.4])
        e = self.out("2030-01-10", rows)["values"]["sessions_5"]
        self.assertIsNone(e["value"])
        self.assertIn("écart", e["reason"])

    def test_weekly_series_has_no_sessions(self):
        rows = [row((date(2029, 11, 5) + timedelta(days=7 * i)).isoformat(), 4.0 + i / 100) for i in range(10)]
        v = self.out("2030-01-09", rows)["values"]
        for key in ("sessions_5", "run"):
            self.assertIsNone(v[key]["value"])
            self.assertIn("non quotidien", v[key]["reason"])

    def test_extremes_refused_across_a_long_gap(self):
        rows = [r for r in self.rows if not "2029-05-01" <= r["date"] <= "2029-05-20"]
        v = self.out(rows=rows)["values"]
        self.assertIsNone(v["high_52w"]["value"])
        self.assertIn("écart", v["high_52w"]["reason"])

    def test_price_distance_in_percent(self):
        rows = [dict(r, unit="$/oz", data_type="fixing", close=r["close"] * 100) for r in self.rows]
        v = hz.compute(rows, PRICE, "2030-01-09", data_type="fixing")["values"]
        self.assertEqual((v["high_52w"]["value"], v["high_52w"]["unit"]), (-12.5, "%"))

    def test_default_type_is_the_last_one(self):
        rows = self.rows[:-1] + [row("2030-01-09", 4.2, data_type="bond_yield")]
        out = hz.compute(rows, RATE, "2030-01-09")
        self.assertEqual(out["data_type"], "bond_yield")
        self.assertIsNone(out["values"]["wtd"]["value"])


class TestItem(unittest.TestCase):
    def test_the_edition_observation_closes_the_series(self):
        rows = daily("2030-01-01", [4.0, 4.05, 4.07, 4.12, 4.15, 4.16])          # to Tuesday 2030-01-08
        out = hz.for_item(item("2030-01-09", 4.20), rows, RATE, "2030-01-10T08:00:00+01:00")
        self.assertEqual((out["last_date"], out["values"]["sessions_5"]["value"],
                          out["values"]["sessions_5"]["reference_date"]), ("2030-01-09", 15.0, "2030-01-02"))

    def test_rows_dated_after_the_observation_are_ignored(self):
        rows = daily("2030-01-01", [4.0, 4.05, 4.07, 4.12, 4.15, 4.16, 9.0, 9.0])
        out = hz.for_item(item("2030-01-09", 4.20), rows, RATE, "2030-01-20T08:00:00+01:00")
        self.assertEqual((out["last"], out["values"]["run"]["value"]), (4.20, 6))

    def test_unavailable_item(self):
        self.assertIsNone(hz.for_item({"instrument": "UST 10Y", "value": None}, [], RATE, "2030-01-10T08:00:00+01:00"))

    def test_observation_after_the_cutoff_is_refused(self):
        with self.assertRaisesRegex(ValueError, "après"):
            hz.for_item(item("2030-01-09", 4.2), [], RATE, "2030-01-09T08:00:00+01:00")

    def test_block_covers_the_valued_instruments_only(self):
        snapshot = {"edition": {"asof": "2030-01-10T08:00:00+01:00"},
                    "markets": [item("2030-01-09", 4.20), {"instrument": "Gold", "value": None}],
                    "markets_ext": [item("2030-01-09", 4.9, instrument="UST 30Y")]}
        rows = daily("2030-01-01", [4.0, 4.05, 4.07, 4.12, 4.15, 4.16])
        out = hz.horizons_block(snapshot, {"UST 10Y": rows}, load_config())
        self.assertEqual(set(out), {"UST 10Y", "UST 30Y"})
        self.assertEqual(out["UST 10Y"]["values"]["run"]["value"], 6)
        self.assertTrue(all(e["value"] is None for e in out["UST 30Y"]["values"].values()))


if __name__ == "__main__":
    unittest.main()
