"""Sector rotation and styles of the quant block. Every figure is fictitious."""
import json
import unittest

from market_intelligence.quant.inputs import Missing
from market_intelligence.quant.relative import rotation, rotation_codes, styles

from tests.test_quant_fakes import CFG, LAST, World, bars, ramp, weekdays

US = {"role": "sector_us"}
EU = {"role": "sector_eu", "tz": "Europe/Berlin", "close_time": "17:35", "currency": "EUR"}
DAYS = weekdays(80)
# Reference dates of 2030-01-09: 2030-01-08 (1d), 2030-01-02 (5d), 2029-12-07 (1m), 2029-10-09 (3m), 2029-12-31 (ytd).
REFS = {"1d": "2030-01-08", "5d": "2030-01-02", "1m": "2029-12-07", "3m": "2029-10-09", "ytd": "2029-12-31"}


def steps(m3, m1, ytd, d5, d1, last):
    """Level at each reference date, held since the previous one; the last session at ``last``."""
    def level(day):
        for limit, value in ((REFS["3m"], m3), (REFS["1m"], m1), (REFS["ytd"], ytd), (REFS["5d"], d5), (REFS["1d"], d1)):
            if day <= limit:
                return value
        return last
    return bars([level(d) for d in DAYS], dates=DAYS)


SPY = steps(80, 100, 100, 100, 100, 110)            # 1d, 5d, 1m, ytd +10 %; 3m +37,5 %
LINES = {"XLK": steps(60, 80, 100, 96, 100, 120),   # 1m +50, 3m +100: above on both
         "XLE": steps(70, 100, 100, 100, 100, 105),        # 1m +5, 3m +50: above on three months only
         "XLF": steps(100, 100, 100, 100, 100, 120),       # 1m +20, 3m +20: above on one month only
         "XLU": steps(100, 100, 100, 100, 100, 100)}       # 1m 0, 3m 0: below on both


def world(lines=None, benchmark=SPY, **fields):
    out = World()
    if benchmark is not None:
        out.ohlcv("SPY", benchmark, role="style")
    for code, rows in (LINES if lines is None else lines).items():
        out.ohlcv(code, rows, **(US | fields))
    return out


def rows_of(found):
    return {row["code"]: row for row in found[0][0]["rows"]}


class TestRotation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = rotation(world().inputs())
        cls.universe = cls.found[0][0]
        cls.rows = rows_of(cls.found)

    def test_performances_by_hand(self):
        row = self.rows["XLK"]
        for key, value in {"1d": 20.0, "5d": 25.0, "1m": 50.0, "3m": 100.0, "ytd": 20.0,
                           "rel_1d": 10.0, "rel_1m": 40.0, "rel_3m": 62.5}.items():
            self.assertAlmostEqual(row[key], value, places=9, msg=key)
        self.assertEqual(row["refs"], REFS)

    def test_the_four_quadrants(self):
        self.assertEqual({code: row["quadrant"] for code, row in self.rows.items()},
                         {"XLK": "leader", "XLE": "weakening", "XLF": "improving", "XLU": "lagging"})

    def test_ranks_and_order(self):
        self.assertEqual([(r["code"], r["rank_1m"]) for r in self.universe["rows"]],
                         [("XLK", 1), ("XLF", 2), ("XLE", 3), ("XLU", 4)])

    def test_universe(self):
        self.assertEqual((self.universe["universe"], self.universe["benchmark"], self.universe["date"]),
                         ("US", "SPY", LAST))
        self.assertEqual(self.universe["asof"], "2030-01-09T16:00:00-05:00")
        self.assertEqual(self.universe["refs"], REFS)
        self.assertAlmostEqual(self.universe["benchmark_row"]["3m"], 37.5)
        self.assertEqual(self.universe["benchmark_row"]["code"], "SPY")
        self.assertEqual(len(self.universe["source_ids"]), 5)
        self.assertTrue(all(len(row["source_ids"]) == 2 for row in self.universe["rows"]))

    def test_labels_come_from_the_configuration(self):
        self.assertEqual(self.rows["XLK"]["label"], "Technologie")
        self.assertIn("SPDR", self.universe["label"])

    def test_absent_sectors_and_universes_are_named(self):
        self.assertIn("Santé", self.universe["note"])
        self.assertIn("EU", self.found[1])
        self.assertIn("^STOXX", self.found[1])

    def test_serialisable_and_unrounded(self):
        json.dumps(self.found)
        self.assertNotEqual(rows_of(rotation(world({"XLK": steps(60, 70, 100, 96, 100, 120)}).inputs()))["XLK"]["1m"],
                            71.43)


class TestRanks(unittest.TestCase):
    def test_ties_share_their_rank(self):
        lines = {"XLF": LINES["XLF"], "XLK": LINES["XLK"], "XLE": LINES["XLF"], "XLU": LINES["XLU"]}
        ranks = {code: row["rank_1m"] for code, row in rows_of(rotation(world(lines).inputs())).items()}
        self.assertEqual(ranks, {"XLK": 1, "XLF": 2, "XLE": 2, "XLU": 4})

    def test_equal_to_the_benchmark_is_no_quadrant(self):
        row = rows_of(rotation(world({"XLK": SPY}).inputs()))["XLK"]
        self.assertEqual((row["rel_1m"], row["rel_3m"], row["quadrant"], row["rank_1m"]), (0.0, 0.0, None, 1))
        self.assertIn("quadrant", row["reason"])

    def test_the_definition_is_the_configured_one(self):
        quadrants = CFG["quant"]["rotation"]["quadrants"]
        self.assertEqual(quadrants, {"leader": ["+", "+"], "weakening": ["+", "-"], "improving": ["-", "+"],
                                     "lagging": ["-", "-"]})
        self.assertEqual(CFG["quant"]["rotation"]["neutral_band"], 0.0)


class TestCalendars(unittest.TestCase):
    def test_the_reference_is_a_common_date(self):
        rows = [r for r in LINES["XLK"] if r["date"] != "2029-12-07"]
        row = rows_of(rotation(world({"XLK": rows}).inputs()))["XLK"]
        self.assertEqual(row["refs"]["1m"], "2029-12-06")
        self.assertAlmostEqual(row["rel_1m"], 40.0)

    def test_a_missing_previous_close(self):
        rows = [r for r in LINES["XLK"] if r["date"] != "2030-01-08"]
        row = rows_of(rotation(world({"XLK": rows}).inputs()))["XLK"]
        self.assertEqual((row["1d"], row["rel_1d"]), (None, None))
        self.assertIn("1 jour : clôture du 08/01/2030 absente", row["reason"])
        self.assertAlmostEqual(row["5d"], 25.0)

    def test_a_missing_day_inside_the_window_changes_nothing(self):
        rows = [r for r in LINES["XLK"] if r["date"] != "2030-01-04"]
        row = rows_of(rotation(world({"XLK": rows}).inputs()))["XLK"]
        self.assertAlmostEqual(row["5d"], 25.0)
        self.assertIsNone(row["reason"])

    def test_a_session_missing_from_the_benchmark(self):
        benchmark = [r for r in SPY if r["date"] != "2030-01-08"]
        found = rotation(world(benchmark=benchmark).inputs())
        row = rows_of(found)["XLK"]
        self.assertEqual((row["1d"], row["5d"]), (None, None))
        self.assertIn("séance absente de la référence", row["reason"])
        self.assertAlmostEqual(row["rel_1m"], 40.0)
        self.assertEqual((found[0][0]["benchmark_row"]["1d"], found[0][0]["benchmark_row"]["5d"]), (None, None))

    def test_a_session_that_only_one_sector_has_is_not_counted_for_it(self):
        short = {code: [r for r in rows if r["date"] != "2030-01-08"] for code, rows in LINES.items()}
        short["XLK"] = LINES["XLK"]
        rows = rows_of(rotation(world(short, benchmark=[r for r in SPY if r["date"] != "2030-01-08"]).inputs()))
        self.assertEqual((rows["XLK"]["1d"], rows["XLK"]["5d"]), (None, None))
        self.assertAlmostEqual(rows["XLF"]["1d"], 20.0)

    def test_everything_is_measured_at_the_last_session_of_the_benchmark(self):
        found = rotation(world(benchmark=SPY[:-1]).inputs())
        self.assertEqual(found[0][0]["date"], "2030-01-08")
        row = rows_of(found)["XLK"]
        self.assertEqual((row["1d"], row["refs"]["5d"]), (0.0, "2030-01-01"))        # 100 on the 7th and the 8th
        self.assertAlmostEqual(row["5d"], 100 * (100 / 96 - 1))

    def test_a_sector_without_the_last_session_is_not_measured(self):
        found = rotation(world({"XLK": LINES["XLK"], "XLB": LINES["XLU"][:-1]}).inputs())
        self.assertEqual(set(rows_of(found)), {"XLK"})
        self.assertIn("Matériaux : dernière clôture le 08/01/2030 ; ", found[0][0]["note"] + " ; ")

    def test_europe(self):
        out = World()
        out.ohlcv("^STOXX", SPY, tz="Europe/Paris", close_time="17:50")
        out.ohlcv("EXV1.DE", LINES["XLK"], **EU)
        found, note = rotation(out.inputs())
        self.assertEqual([u["universe"] for u in found], ["EU"])
        self.assertEqual((found[0]["rows"][0]["label"], found[0]["rows"][0]["quadrant"]), ("Banques", "leader"))
        self.assertIn("US", note)


class TestShort(unittest.TestCase):
    def test_short_history_gives_reasons_and_no_quadrant(self):
        out = world({"XLK": bars([100.0] * 9 + [101.0])}, benchmark=bars([100.0] * 10))
        row = rows_of(rotation(out.inputs()))["XLK"]
        self.assertEqual((row["1d"], row["5d"], row["1m"], row["3m"], row["quadrant"], row["rank_1m"]),
                         (1.0, 1.0, None, None, None, None))
        self.assertIn("1 mois, 3 mois : historique insuffisant", row["reason"])

    def test_one_session_only(self):
        out = world({"XLK": bars([101.0])}, benchmark=bars([100.0]))
        row = rows_of(rotation(out.inputs()))["XLK"]
        self.assertTrue(all(row[key] is None for key in ("1d", "5d", "1m", "3m", "ytd", "rel_1d")))

    def test_a_long_gap_in_the_last_sessions(self):
        days = weekdays(10, "2029-12-21") + weekdays(2)
        out = world({"XLK": bars([100.0] * 12, dates=days)}, benchmark=bars([100.0] * 12, dates=days))
        row = rows_of(rotation(out.inputs()))["XLK"]
        self.assertEqual((row["1d"], row["5d"]), (0.0, None))
        self.assertIn("écart de", row["reason"])

    def test_an_unadjusted_split_never_becomes_a_performance(self):
        rows = [dict(r, close=r["close"] / 2) if r["date"] >= "2030-01-03" else r for r in LINES["XLU"]]
        row = rows_of(rotation(world({"XLU": rows}).inputs()))["XLU"]
        self.assertEqual((row["1d"], row["1m"], row["3m"], row["quadrant"]), (0.0, None, None, None))
        self.assertIn("saut de cours suspect le 03/01/2030", row["note"])

    def test_nothing_at_all(self):
        with self.assertRaisesRegex(Missing, "SPY"):
            rotation(World().inputs())

    def test_a_benchmark_alone(self):
        with self.assertRaisesRegex(Missing, "US : aucune série de secteur"):
            rotation(world({}).inputs())


class TestCodes(unittest.TestCase):
    def test_configured_codes_then_those_of_the_bundle(self):
        out = world()
        out.ohlcv("XNEW", LINES["XLU"], name="Nouveau secteur", **US)
        codes = rotation_codes(out.inputs())
        self.assertEqual(codes[:2], ["SPY", "XLK"])
        self.assertIn("XNEW", codes)
        self.assertIn("EXV1.DE", codes)
        self.assertEqual(rows_of(rotation(out.inputs()))["XNEW"]["label"], "Nouveau secteur")

    def test_the_first_benchmark_with_a_series_is_used(self):
        self.assertEqual(CFG["quant"]["rotation"]["universes"]["EU"]["benchmarks"], ["^STOXX", "EXSA.DE"])
        out = World()
        out.ohlcv("EXSA.DE", SPY, **EU)
        out.ohlcv("EXV1.DE", LINES["XLK"], **EU)
        inputs = out.inputs()
        found, _note = rotation(inputs)
        self.assertEqual((found[0]["benchmark"], [r["code"] for r in found[0]["rows"]]), ("EXSA.DE", ["EXV1.DE"]))
        self.assertIn("EXSA.DE", rotation_codes(inputs))
        self.assertNotIn("^STOXX", rotation_codes(inputs))

    def test_eleven_american_sectors_are_configured(self):
        self.assertEqual(len(CFG["quant"]["rotation"]["universes"]["US"]["sectors"]), 11)


class TestStyles(unittest.TestCase):
    def world(self, **lines):
        out = World()
        for code, rows in lines.items():
            out.ohlcv(code, rows, role="style")
        return out

    def test_relative_performance_of_the_first_code(self):
        found, _note = styles(self.world(RSP=LINES["XLK"], SPY=SPY).inputs())
        self.assertEqual([(s["label"], s["codes"]) for s in found], [("Équipondéré / pondéré", ["RSP", "SPY"])])
        for key, value in {"rel_1d": 10.0, "rel_5d": 15.0, "rel_1m": 40.0}.items():
            self.assertAlmostEqual(found[0][key], value, places=9)
        self.assertEqual((found[0]["date"], found[0]["refs"]["5d"], len(found[0]["source_ids"])),
                         (LAST, "2030-01-02", 2))

    def test_the_first_available_pair_is_used(self):
        found, note = styles(self.world(IVW=LINES["XLF"], IVE=LINES["XLU"]).inputs())
        self.assertEqual(found[0]["codes"], ["IVW", "IVE"])
        self.assertAlmostEqual(found[0]["rel_1m"], 20.0)
        self.assertIn("Équipondéré / pondéré", note)

    def test_three_styles_are_configured(self):
        labels = [s["label"] for s in CFG["quant"]["styles"]]
        self.assertEqual(len(labels), 3)
        self.assertEqual(CFG["quant"]["styles"][1]["pairs"], [["IWM", "SPY"]])
        self.assertEqual(CFG["quant"]["styles"][2]["pairs"][0], ["IWF", "IWD"])

    def test_short_history(self):
        found, _note = styles(self.world(RSP=bars(ramp(3)), SPY=bars([100.0] * 3)).inputs())
        self.assertEqual((found[0]["rel_5d"], found[0]["rel_1m"]), (None, None))
        self.assertAlmostEqual(found[0]["rel_1d"], 100 * (102 / 101 - 1))
        self.assertIn("historique insuffisant", found[0]["reason"])

    def test_none_available(self):
        with self.assertRaisesRegex(Missing, "RSP"):
            styles(World().inputs())


if __name__ == "__main__":
    unittest.main()
