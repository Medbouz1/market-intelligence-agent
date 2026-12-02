"""Volatility and correlations of the quant block. Every figure is fictitious."""
import copy
import json
import math
import unittest

from market_intelligence.config import instrument_spec
from market_intelligence.crossasset import _CAUSAL, _plain
from market_intelligence.normalize_base import edition_config
from market_intelligence.quant.correlations import correlations
from market_intelligence.quant.inputs import Missing
from market_intelligence.quant.volatility import volatility

from tests.test_quant_fakes import CFG, LAST, PARIS_CLOSE, World, bars, item, ramp, rate, stored, weekdays


def vix_world(closes, vix3m=(22.0, 25.0), end3m=LAST):
    world = World()
    world.ohlcv("^VIX", bars(list(closes)), instrument="VIX")
    if vix3m:
        world.ohlcv("^VIX3M", bars(list(vix3m), end=end3m))
    return world


def compound(returns, first=100.0):
    """Prices whose successive simple returns are ``returns``."""
    out = [first]
    for r in returns:
        out.append(out[-1] * (1 + r))
    return out


class TestVix(unittest.TestCase):
    def test_levels_and_term_ratio_by_hand(self):
        found, note = volatility(vix_world([18.0, 20.0]).inputs())
        self.assertEqual((found["vix"], found["vix_prev"], found["vix3m"], found["term_ratio"]), (20.0, 18.0, 25.0, 0.8))
        self.assertEqual((found["date"], found["asof"], found["refs"]),
                         (LAST, "2030-01-09T16:00:00-05:00", {"vix_prev": "2030-01-08"}))
        self.assertEqual(len(found["source_ids"]), 2)
        json.dumps(found)

    def test_the_two_indices_must_be_of_the_same_session(self):
        found, _note = volatility(vix_world([18.0, 20.0], end3m="2030-01-08").inputs())
        self.assertEqual((found["vix3m"], found["term_ratio"]), (None, None))
        self.assertIn("08/01/2030", found["reason"])

    def test_without_the_three_month_index(self):
        found, _note = volatility(vix_world([18.0, 20.0], vix3m=None).inputs())
        self.assertEqual((found["vix"], found["term_ratio"]), (20.0, None))
        self.assertIn("VIX 3 mois : série absente", found["reason"])

    def test_a_previous_close_too_old(self):
        world = World()
        world.ohlcv("^VIX", bars([18.0, 20.0], dates=["2029-12-20", LAST]), instrument="VIX")
        found, _note = volatility(world.inputs())
        self.assertEqual((found["vix"], found["vix_prev"]), (20.0, None))
        self.assertIn("20/12/2029", found["reason"])

    def test_without_vix_the_rest_is_still_there(self):
        world = World()
        world.ohlcv("^GSPC", bars(ramp(30)), instrument="S&P 500")
        found, note = volatility(world.inputs())
        self.assertIsNone(found["vix"])
        self.assertEqual([r["instrument"] for r in found["realised"]], ["S&P 500"])
        self.assertIn("VIX", found["reason"])

    def test_nothing(self):
        with self.assertRaisesRegex(Missing, "VIX"):
            volatility(World().inputs())


class TestPercentile(unittest.TestCase):
    def pctile(self, closes):
        return volatility(vix_world(closes).inputs())[0]

    def test_share_of_the_previous_year_below_by_hand(self):
        self.assertEqual(self.pctile([20.0] * 270 + [25.0])["vix_pctile_1y"], 100.0)
        self.assertEqual(self.pctile([20.0] * 270 + [15.0])["vix_pctile_1y"], 0.0)
        alternate = [10.0 if i % 2 else 30.0 for i in range(270)]
        self.assertEqual(self.pctile(alternate + [20.0])["vix_pctile_1y"], 50.0)

    def test_ties_count_for_half(self):
        self.assertEqual(self.pctile([20.0] * 271)["vix_pctile_1y"], 50.0)

    def test_only_the_last_52_weeks_count(self):
        self.assertEqual(self.pctile([99.0] * 10 + [20.0] * 260 + [25.0])["vix_pctile_1y"], 100.0)
        self.assertEqual(self.pctile([20.0] * 270 + [25.0])["pctile_n"], 260)

    def test_less_than_a_year_gives_no_percentile(self):
        found = self.pctile([20.0] * 200 + [25.0])
        self.assertIsNone(found["vix_pctile_1y"])
        self.assertIn("52 semaines requises", found["reason"])

    def test_too_many_missing_sessions(self):
        world = World()
        days = weekdays(271)
        world.ohlcv("^VIX", bars([20.0] * 271, dates=days)[::2], instrument="VIX")
        found, _note = volatility(world.inputs())
        self.assertIsNone(found["vix_pctile_1y"])
        self.assertIn("n = 130", found["reason"])


class TestRealised(unittest.TestCase):
    def realised(self, closes, code="S&P 500", **fields):
        world = World()
        world.ohlcv("T", bars(closes), instrument=code, **fields)
        return {r["instrument"]: r for r in volatility(world.inputs())[0]["realised"]}[code]

    def test_by_hand(self):
        step = math.exp(0.01)
        closes = [100.0 if i % 2 == 0 else 100.0 * step for i in range(21)]        # ten times +1 %, ten times -1 %
        row = self.realised(closes)
        self.assertAlmostEqual(row["vol20"], math.sqrt(20 / 19) * math.sqrt(252), places=9)
        self.assertEqual((row["vol60"], row["unit"], row["date"]), (None, "%", LAST))
        self.assertIn("60 séances : historique insuffisant (n = 21, 61 requis)", row["reason"])

    def test_sixty_sessions(self):
        row = self.realised([100.0] * 61)
        self.assertEqual((row["vol20"], row["vol60"], row["reason"]), (0.0, 0.0, None))

    def test_rates_in_basis_points_when_configured(self):
        world = World(cfg=copy.deepcopy(CFG)).market(rate("UST 10Y", 4.0))
        world.cfg["quant"]["volatility"]["realised"] = ["UST 10Y"]
        world.history = {"UST 10Y": stored({d: 4.0 for d in weekdays(30)[:-1]})}
        row = next(r for r in volatility(world.inputs())[0]["realised"] if r["instrument"] == "UST 10Y")
        self.assertEqual((row["unit"], row["vol20"], row["source_ids"]), ("pb", 0.0, ["OFF-1"]))

    def test_a_gap_or_a_non_daily_series_gives_no_volatility(self):
        world = World()
        days = weekdays(15, "2029-12-07") + weekdays(15)
        world.ohlcv("T", bars(ramp(30), dates=days), instrument="S&P 500")
        row = volatility(world.inputs())[0]["realised"][0]
        self.assertIsNone(row["vol20"])
        self.assertIn("n = 15", row["reason"])
        world = World()
        world.ohlcv("T", bars(ramp(60), dates=weekdays(120)[1::2]), instrument="S&P 500")
        self.assertIn("non quotidien", volatility(world.inputs())[0]["realised"][0]["reason"])

    def test_a_null_price_has_no_logarithm(self):
        row = self.realised([100.0] * 60 + [0.0])
        self.assertEqual((row["vol20"], row["vol60"]), (None, None))
        self.assertIn("nul ou négatif", row["reason"])

    def test_configured_instruments_are_prices(self):
        """The block has no unit in its contract: every default volatility is in %."""
        for code in CFG["quant"]["volatility"]["realised"]:
            self.assertEqual(instrument_spec(code, edition_config(CFG))["kind"], "price", code)

    def test_absent_series_are_named_once(self):
        world = World()
        world.ohlcv("^GSPC", bars(ramp(70)), instrument="S&P 500")
        _found, note = volatility(world.inputs())
        self.assertIn("Nasdaq 100", note)
        self.assertNotIn("S&P 500", note)


# --- correlations -----------------------------------------------------------------------------

UP, DOWN = 0.01, -0.02


def pattern(n, *cycle):
    return [cycle[i % len(cycle)] for i in range(n)]


def pair_world(a, b, codes=("S&P 500", "Euro Stoxx 50"), dates=(None, None), cfg=CFG):
    world = World(cfg=copy.deepcopy(cfg))
    world.cfg["quant"]["correlations"] |= {"pairs": [list(codes)], "matrix": []}
    for n, (code, closes, days) in enumerate(zip(codes, (a, b), dates)):
        if closes is not None:
            world.ohlcv("T" + str(n), bars(closes, dates=days), instrument=code)
    return world


def pair(world):
    found, _note = correlations(world.inputs())
    return found["pairs"][0]


class TestCorrelations(unittest.TestCase):
    def test_same_and_opposite_moves(self):
        moves = pattern(60, UP, DOWN, 0.005)
        same = pair(pair_world(compound(moves), compound(moves, 50.0)))
        self.assertAlmostEqual(same["value"], 1.0)
        self.assertEqual((same["n"], same["a"], same["b"]), (60, "S&P 500", "Euro Stoxx 50"))
        opposite = pair(pair_world(compound(moves), compound([-m for m in moves])))
        self.assertAlmostEqual(opposite["value"], -1.0)

    def test_unrelated_moves_by_hand(self):
        a, b = pattern(60, 0.01, 0.01, -0.01, -0.01), pattern(60, 0.01, -0.01, 0.01, -0.01)
        self.assertAlmostEqual(pair(pair_world(compound(a), compound(b)))["value"], 0.0)

    def test_a_known_coefficient_by_hand(self):
        # cycle of 4: a = (1, 1, -1, -1), b = (1, 1, 1, -3); means 0; sum ab = 4, sum a2 = 4, sum b2 = 12: 4 / sqrt(48)
        a, b = pattern(60, 0.01, 0.01, -0.01, -0.01), pattern(60, 0.01, 0.01, 0.01, -0.03)
        self.assertAlmostEqual(pair(pair_world(compound(a), compound(b)))["value"], 4 / math.sqrt(48))

    def test_the_previous_window_is_the_one_just_before(self):
        first, last = pattern(60, UP, DOWN, 0.005), pattern(60, UP, DOWN, 0.005)
        world = pair_world(compound(first + last), compound([-m for m in first] + last))
        found = pair(world)
        self.assertAlmostEqual(found["value"], 1.0)
        self.assertAlmostEqual(found["value_prev"], -1.0)
        self.assertEqual((found["n"], found["n_prev"]), (60, 60))

    def test_a_partial_previous_window_is_null(self):
        moves = pattern(119, UP, DOWN, 0.005)
        found = pair(pair_world(compound(moves), compound(moves)))
        self.assertEqual((found["value_prev"], found["n_prev"]), (None, 59))
        self.assertAlmostEqual(found["value"], 1.0)

    def test_below_the_minimum_sample_the_value_is_null(self):
        moves = pattern(59, UP, DOWN, 0.005)
        found = pair(pair_world(compound(moves), compound(moves)))
        self.assertEqual((found["value"], found["n"], found["value_prev"], found["ci95"]), (None, 59, None, None))
        self.assertIn("historique commun insuffisant (n = 59, 60 requis)", found["reason"])

    def test_the_sample_is_never_below_the_configured_minimum(self):
        world = pair_world(compound(pattern(50, UP, DOWN)), compound(pattern(50, UP, DOWN)))
        world.cfg["quant"]["correlations"]["window"] = 20
        with self.assertRaisesRegex(Missing, "fenêtre"):
            correlations(world.inputs())

    def test_a_constant_series_has_no_correlation(self):
        found = pair(pair_world(compound(pattern(60, UP, DOWN)), [100.0] * 61))
        self.assertEqual((found["value"], found["n"]), (None, 60))
        self.assertIn("constante", found["reason"])

    def test_confidence_interval_of_the_coefficient(self):
        a, b = pattern(60, 0.01, 0.01, -0.01, -0.01), pattern(60, 0.01, -0.01, 0.01, -0.01)
        low, high = pair(pair_world(compound(a), compound(b)))["ci95"]
        self.assertAlmostEqual(high, math.tanh(1.96 / math.sqrt(57)), places=9)           # r = 0
        self.assertAlmostEqual(low, -high)


class TestSynchronised(unittest.TestCase):
    def test_changes_run_between_common_dates_only(self):
        """Without its missing days, the second series has the same changes as the first between common dates."""
        days = weekdays(80)
        closes = compound(pattern(79, UP, DOWN, 0.007, -0.003))
        kept = [i for i in range(80) if i not in (40, 41, 55, 70)]
        world = pair_world(closes, [closes[i] * 3 for i in kept], dates=(days, [days[i] for i in kept]))
        found = pair(world)
        self.assertAlmostEqual(found["value"], 1.0)
        self.assertEqual(found["n"], 60)

    def test_the_sample_counts_common_dates(self):
        days = weekdays(65)
        closes = compound(pattern(64, UP, DOWN, 0.007))
        found = pair(pair_world(closes, closes[::2], dates=(days, days[::2])))
        self.assertEqual((found["value"], found["n"]), (None, 32))

    def test_the_last_common_date_is_the_date_of_the_pair(self):
        days = weekdays(80)
        closes = compound(pattern(79, UP, DOWN, 0.007))
        found = pair(pair_world(closes, closes[:-1], dates=(days, days[:-1])))
        self.assertEqual(found["date"], "2030-01-08")

    def test_no_common_date(self):
        found = pair(pair_world(ramp(5), ramp(5), dates=(weekdays(5), weekdays(5, "2030-01-02"))))
        self.assertEqual((found["value"], found["n"], found["date"]), (None, 0, None))

    def test_an_interval_longer_than_a_week_is_left_out(self):
        days = weekdays(40, "2029-10-26") + weekdays(40)
        moves = pattern(79, UP, DOWN, 0.007)
        found = pair(pair_world(compound(moves), compound(moves), dates=(days, days)))
        self.assertEqual(found["n"], 60)
        world = pair_world(compound(moves[:60]), compound(moves[:60]), dates=(days[:30] + days[-31:],) * 2)
        self.assertEqual(pair(world)["n"], 59)

    def test_rates_by_their_differences(self):
        moves = pattern(60, 0.01, -0.02, 0.005)
        days = weekdays(61)
        yields = [4.0]
        for m in moves:
            yields.append(round(yields[-1] + m, 6))
        world = pair_world(compound(moves), None, codes=("S&P 500", "UST 10Y"))
        world.market(rate("UST 10Y", yields[-1]))
        world.history = {"UST 10Y": stored(dict(zip(days[:-1], yields)))}
        found = pair(world)
        self.assertAlmostEqual(found["value"], 1.0)
        self.assertEqual(found["label_b"], "Treasury 10 ans")
        self.assertIn("OFF-1", found["source_ids"])

    def test_gap_between_the_two_closing_times(self):
        moves = pattern(60, UP, DOWN, 0.005)
        world = World(cfg=copy.deepcopy(CFG))
        world.cfg["quant"]["correlations"] |= {"pairs": [["S&P 500", "Euro Stoxx 50"]], "matrix": []}
        world.ohlcv("^GSPC", bars(compound(moves)), instrument="S&P 500")
        world.ohlcv("^STOXX50E", bars(compound(moves)), instrument="Euro Stoxx 50", **PARIS_CLOSE)
        self.assertEqual(pair(world)["gap_hours"], 4.5)


class TestBlock(unittest.TestCase):
    def test_missing_series_are_null_pairs_grouped_in_the_note(self):
        found, note = correlations(pair_world(ramp(70), None).inputs())
        self.assertEqual((found["pairs"][0]["value"], found["pairs"][0]["n"]), (None, 0))
        self.assertIn("Euro Stoxx 50", found["pairs"][0]["reason"])
        self.assertIn("S&P 500 / Euro Stoxx 50", note)

    def test_window_sources_and_wording(self):
        moves = pattern(60, UP, DOWN, 0.005)
        found, _note = correlations(pair_world(compound(moves), compound(moves)).inputs())
        self.assertEqual((found["window"], len(found["source_ids"])), (60, 2))
        self.assertIn("pas une causalité", found["statement"])
        texts = [found["statement"]] + [p["reason"] or "" for p in found["pairs"]]
        self.assertFalse([t for t in texts if _CAUSAL.search(_plain(t))])
        json.dumps(found)

    def test_a_stale_pair(self):
        world = pair_world(ramp(70), ramp(70), dates=(weekdays(70, "2030-01-07"), weekdays(70)))
        self.assertIsNotNone(pair(world)["value"])
        world = pair_world(ramp(70), compound(pattern(69, UP, DOWN)), dates=(weekdays(70), weekdays(70, "2030-01-02")))
        self.assertIn("trop ancienne", pair(world)["reason"])

    def test_two_fresh_series_without_a_recent_common_date(self):
        days = weekdays(70, "2029-12-20") + ["2030-01-10"]
        world = pair_world(ramp(90), None, dates=(weekdays(90), None))
        world.ohlcv("^N225", bars(ramp(71), dates=days), instrument="Euro Stoxx 50", tz="Asia/Tokyo",
                    close_time="15:30")
        self.assertEqual(pair(world)["reason"], "dernière date commune trop ancienne (20/12/2029)")

    def test_the_configured_pairs_come_first_then_the_rest_of_the_matrix(self):
        world = pair_world(ramp(70), ramp(70))
        world.cfg["quant"]["correlations"] = {"window": 60, "pairs": [["Gold", "S&P 500"]],
                                              "matrix": ["S&P 500", "Euro Stoxx 50", "Gold"]}
        found, _note = correlations(world.inputs())
        self.assertEqual([(p["a"], p["b"]) for p in found["pairs"]],
                         [("Gold", "S&P 500"), ("S&P 500", "Euro Stoxx 50"), ("Euro Stoxx 50", "Gold")])

    def test_configured_pairs_exist_and_are_distinct(self):
        conf = CFG["quant"]["correlations"]
        pairs = conf["pairs"]
        for a, b in pairs:
            self.assertNotEqual(a, b)
            for code in (a, b):
                self.assertIsNotNone(instrument_spec(code, edition_config(CFG)), code)
                self.assertIn(code, conf["matrix"])
        self.assertEqual(len({frozenset(p) for p in pairs}), len(pairs))
        self.assertEqual(len(set(conf["matrix"])), len(conf["matrix"]))
        for expected in (["S&P 500", "UST 10Y"], ["S&P 500", "EUR/USD"], ["Gold", "UST 10Y"],
                         ["Brent", "Euro Stoxx 50"], ["VIX", "S&P 500"]):
            self.assertIn(expected, pairs)

    def test_a_code_may_be_a_ticker(self):
        moves = pattern(60, UP, DOWN, 0.005)
        world = World(cfg=copy.deepcopy(CFG))
        world.cfg["quant"]["correlations"] |= {"pairs": [["HYG", "SPY"]], "matrix": []}
        for code in ("HYG", "SPY"):
            world.ohlcv(code, bars(compound(moves)), role="style")
        self.assertAlmostEqual(pair(world)["value"], 1.0)

    def test_nothing_can_be_computed(self):
        with self.assertRaisesRegex(Missing, "aucun couple"):
            correlations(World().inputs())


if __name__ == "__main__":
    unittest.main()
