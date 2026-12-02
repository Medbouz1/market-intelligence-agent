"""Technical indicators: pure functions on fictitious series (no real market data)."""
import math
import statistics
import unittest
from datetime import date, timedelta

from market_intelligence.schema_v2 import find_advice
from market_intelligence.technicals import (
    atr, drawdown, ema, hist_vol, macd, momentum, relative_strength, rsi, sma,
    support_resistance, technical_summary,
)

CFG = {"history": {"min_points": {
    "sma20": 20, "sma50": 50, "sma100": 100, "sma200": 200, "rsi14": 15, "macd": 35,
    "atr14": 15, "hv20": 21, "momentum20": 21, "correlation": 60}}}


def spaced(n, step=1, start=date(2030, 1, 1)):
    """``n`` ISO dates ``step`` calendar days apart."""
    return [(start + timedelta(days=step * i)).isoformat() for i in range(n)]


def business_days(n, start=date(2030, 1, 1)):
    """``n`` ISO dates, Monday to Friday only."""
    out, day = [], start
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def rows_from(closes, highs=None, lows=None, unit="", dates=None):
    """Fictitious history rows, one per calendar day from 2030-01-01 unless ``dates`` is given."""
    dates = dates or spaced(len(closes))
    out = []
    for i, close in enumerate(closes):
        out.append({"date": dates[i], "close": close,
                    "high": highs[i] if highs else None, "low": lows[i] if lows else None,
                    "volume": None, "unit": unit, "data_type": None, "contract": None,
                    "source": "FICTIF", "origin": "user_csv", "collected_at": None, "break": None})
    return out


def all_none(summary):
    """True when no indicator of the summary is computed."""
    values = list(summary["sma"].values()) + list(summary["price_vs_sma"].values())
    values += [summary[k] for k in ("rsi14", "macd", "atr14", "hv20", "momentum20", "support", "resistance")]
    return all(v is None for v in values)


class TestMovingAverages(unittest.TestCase):
    def test_sma_last_window(self):
        self.assertEqual(sma([1.0, 2.0, 3.0, 4.0, 5.0], 3), 4.0)

    def test_sma_insufficient(self):
        self.assertIsNone(sma([1.0, 2.0], 3))
        self.assertIsNone(sma([], 1))

    def test_sma_invalid_period(self):
        with self.assertRaisesRegex(ValueError, "Période"):
            sma([1.0, 2.0], 0)

    def test_ema_seeded_by_sma(self):
        # seed = mean(1, 2, 3) = 2, alpha = 0.5 -> 3 -> 4
        self.assertAlmostEqual(ema([1.0, 2.0, 3.0, 4.0, 5.0], 3), 4.0)
        self.assertAlmostEqual(ema([1.0, 2.0, 3.0], 3), 2.0)

    def test_ema_insufficient(self):
        self.assertIsNone(ema([1.0, 2.0], 3))

    def test_ema_constant(self):
        self.assertAlmostEqual(ema([7.0] * 30, 10), 7.0)


class TestRsi(unittest.TestCase):
    def test_rising_series_is_100(self):
        self.assertEqual(rsi([float(i) for i in range(15)]), 100.0)

    def test_no_decline_is_100(self):
        self.assertEqual(rsi([5.0] * 15), 100.0)

    def test_falling_series_is_0(self):
        self.assertAlmostEqual(rsi([float(30 - i) for i in range(15)]), 0.0)

    def test_needs_n_plus_one_points(self):
        self.assertIsNone(rsi([float(i) for i in range(14)]))

    def test_wilder_smoothing_small_case(self):
        # changes +1, -1, +1 ; seed avg gain 0.5, avg loss 0.5 ; then 0.75 / 0.25 -> RS 3 -> 75
        self.assertAlmostEqual(rsi([1.0, 2.0, 1.0, 2.0], 2), 75.0)

    def test_wilder_seed_is_simple_mean(self):
        # changes +1, -0.5, +1, -0.5 ; n = 3: seed 2/3 and 1/6 ; then 4/9 and 5/18 -> RS 1.6
        self.assertAlmostEqual(rsi([10.0, 11.0, 10.5, 11.5, 11.0], 3), 100 - 100 / 2.6)


class TestMacd(unittest.TestCase):
    def test_linear_series(self):
        self.assertEqual(tuple(round(x, 10) for x in macd([1.0, 2, 3, 4, 5, 6], 2, 3, 2)), (0.5, 0.5, 0.0))

    def test_hand_computed(self):
        m, s, h = macd([1.0, 2, 3, 4, 10], 2, 3, 2)
        self.assertAlmostEqual(m, 4 / 3)
        self.assertAlmostEqual(s, 19 / 18)
        self.assertAlmostEqual(h, 5 / 18)

    def test_minimum_length(self):
        self.assertIsNotNone(macd([1.0, 2, 3, 4], 2, 3, 2))
        self.assertIsNone(macd([1.0, 2, 3], 2, 3, 2))
        self.assertIsNone(macd([float(i) for i in range(33)]))
        self.assertIsNotNone(macd([float(i) for i in range(34)]))

    def test_constant_series(self):
        self.assertEqual(tuple(round(x, 12) for x in macd([3.0] * 40)), (0.0, 0.0, 0.0))

    def test_fast_must_be_shorter(self):
        with self.assertRaisesRegex(ValueError, "MACD"):
            macd([1.0] * 50, 26, 12, 9)


class TestAtr(unittest.TestCase):
    CLOSES = [10.0, 11.0, 12.0, 12.5]
    HIGHS = [10.5, 11.5, 13.0, 12.8]
    LOWS = [9.5, 10.0, 11.5, 12.0]

    def test_wilder_atr(self):
        # TR = 1.5, 2.0 -> seed 1.75 ; TR 0.8 -> (1.75 + 0.8) / 2
        self.assertAlmostEqual(atr(self.HIGHS[:3], self.LOWS[:3], self.CLOSES[:3], 2), 1.75)
        self.assertAlmostEqual(atr(self.HIGHS, self.LOWS, self.CLOSES, 2), 1.275)

    def test_missing_high_low(self):
        self.assertIsNone(atr(None, None, self.CLOSES, 2))
        self.assertIsNone(atr([10.5, None, 13.0, 12.8], self.LOWS, self.CLOSES, 2))

    def test_insufficient(self):
        self.assertIsNone(atr(self.HIGHS[:2], self.LOWS[:2], self.CLOSES[:2], 2))

    def test_lengths_must_match(self):
        with self.assertRaisesRegex(ValueError, "ATR"):
            atr(self.HIGHS, self.LOWS[:3], self.CLOSES, 2)


class TestVolatilityAndMomentum(unittest.TestCase):
    def test_price_volatility_uses_log_returns(self):
        expected = statistics.stdev([math.log(1.1), math.log(0.9)]) * math.sqrt(252) * 100
        self.assertAlmostEqual(hist_vol([100.0, 110.0, 99.0], 2), expected)
        self.assertAlmostEqual(hist_vol([50.0, 100.0, 110.0, 99.0], 2), expected)

    def test_rate_volatility_in_basis_points(self):
        expected = statistics.stdev([5.0, -3.0]) * math.sqrt(252)
        self.assertAlmostEqual(hist_vol([3.00, 3.05, 3.02], 2, kind="rate"), expected)
        self.assertAlmostEqual(hist_vol([300.0, 305.0, 302.0], 2, kind="spread"), expected)
        self.assertAlmostEqual(hist_vol([300.0, 305.0, 302.0], 2, kind="rate", unit="pb"), expected)

    def test_vol_index_in_points(self):
        expected = statistics.stdev([1.0, -2.0]) * math.sqrt(252)
        self.assertAlmostEqual(hist_vol([15.0, 16.0, 14.0], 2, kind="vol"), expected)

    def test_volatility_insufficient_or_undefined(self):
        self.assertIsNone(hist_vol([100.0, 101.0], 2))
        self.assertIsNone(hist_vol([100.0, 0.0, 101.0], 2))
        self.assertEqual(hist_vol([5.0] * 21), 0.0)

    def test_unknown_kind(self):
        with self.assertRaisesRegex(ValueError, "Nature de série inconnue"):
            hist_vol([1.0, 2.0, 3.0], 2, kind="taux")
        with self.assertRaisesRegex(ValueError, "Nature de série inconnue"):
            momentum([1.0, 2.0, 3.0], 2, kind="taux")

    def test_momentum(self):
        self.assertAlmostEqual(momentum([100.0, 105.0, 110.0], 2), 10.0)
        self.assertAlmostEqual(momentum([3.00, 3.10, 3.25], 2, kind="rate"), 25.0)
        self.assertAlmostEqual(momentum([300.0, 310.0, 320.0], 2, kind="spread"), 20.0)
        self.assertAlmostEqual(momentum([15.0, 18.0, 20.0], 2, kind="vol"), 5.0)

    def test_momentum_insufficient_or_undefined(self):
        self.assertIsNone(momentum([100.0, 105.0], 2))
        self.assertIsNone(momentum([0.0, 105.0, 110.0], 2))

    def test_relative_strength(self):
        self.assertAlmostEqual(relative_strength([100.0, 110.0, 120.0], [100.0, 100.0, 105.0], 2), 15.0)
        self.assertIsNone(relative_strength([100.0, 110.0], [100.0, 105.0], 2))

    def test_relative_strength_needs_aligned_series(self):
        with self.assertRaisesRegex(ValueError, "Force relative"):
            relative_strength([100.0, 110.0, 120.0], [100.0, 105.0], 2)


class TestLevels(unittest.TestCase):
    def test_support_resistance_excludes_last_close(self):
        self.assertEqual(support_resistance([5.0, 1.0, 9.0, 3.0, 100.0], 3), (1.0, 9.0))

    def test_support_resistance_insufficient(self):
        self.assertIsNone(support_resistance([1.0, 2.0, 3.0], 3))

    def test_support_resistance_invalid_window(self):
        with self.assertRaisesRegex(ValueError, "Période"):
            support_resistance([1.0, 2.0, 3.0], 0)

    def test_drawdown(self):
        max_dd, current = drawdown([100.0, 120.0, 90.0, 110.0])
        self.assertAlmostEqual(max_dd, -25.0)
        self.assertAlmostEqual(current, (110 / 120 - 1) * 100)
        self.assertEqual(drawdown([1.0, 2.0, 3.0]), (0.0, 0.0))

    def test_drawdown_undefined(self):
        self.assertIsNone(drawdown([]))
        self.assertIsNone(drawdown([1.0, -1.0, 2.0]))


class TestTechnicalSummary(unittest.TestCase):
    def test_short_history_lists_reasons(self):
        summary = technical_summary(rows_from([100.0 + i for i in range(12)]), "price", CFG)
        self.assertEqual(summary["n"], 12)
        self.assertEqual(summary["last"], 111.0)
        self.assertEqual(summary["last_date"], "2030-01-12")
        self.assertEqual(summary["sma"], {20: None, 50: None, 100: None, 200: None})
        self.assertEqual(summary["price_vs_sma"], {20: None, 50: None, 100: None, 200: None})
        for key in ("rsi14", "macd", "atr14", "hv20", "momentum20", "support", "resistance"):
            self.assertIsNone(summary[key], key)
        self.assertIn("MM200 : historique insuffisant (n = 12, 200 requis)", summary["missing"])
        self.assertIn("MM20 : historique insuffisant (n = 12, 20 requis)", summary["missing"])
        self.assertIn("RSI 14 : historique insuffisant (n = 12, 15 requis)", summary["missing"])
        self.assertIn("MACD : historique insuffisant (n = 12, 35 requis)", summary["missing"])
        self.assertIn("ATR : plus haut/plus bas non disponibles", summary["missing"])
        for reason in summary["missing"]:
            self.assertIsNone(find_advice(reason), reason)

    def test_full_history(self):
        closes = [100.0 + i + (3.0 if i % 2 else -3.0) for i in range(250)]
        rows = rows_from(closes, [c + 1 for c in closes], [c - 1 for c in closes])
        summary = technical_summary(rows, "price", CFG)
        self.assertEqual(summary["missing"], [])
        self.assertAlmostEqual(summary["sma"][20], sum(closes[-20:]) / 20)
        self.assertEqual(summary["price_vs_sma"][200], "au-dessus")
        self.assertAlmostEqual(summary["rsi14"], rsi(closes))
        self.assertEqual(summary["macd"]["hist"], macd(closes)[2])
        self.assertAlmostEqual(summary["atr14"], atr([c + 1 for c in closes], [c - 1 for c in closes], closes))
        self.assertAlmostEqual(summary["hv20"], hist_vol(closes))
        self.assertAlmostEqual(summary["momentum20"], momentum(closes))
        self.assertEqual((summary["support"], summary["resistance"]), support_resistance(closes))
        self.assertEqual(summary["change_unit"], "%")

    def test_falling_series_is_below(self):
        summary = technical_summary(rows_from([300.0 - i for i in range(60)]), "price", CFG)
        self.assertEqual(summary["price_vs_sma"][50], "au-dessous")
        self.assertIsNone(summary["price_vs_sma"][100])

    def test_thresholds_from_config(self):
        cfg = {"history": {"min_points": dict(CFG["history"]["min_points"], sma20=30)}}
        summary = technical_summary(rows_from([100.0 + i for i in range(25)]), "price", cfg)
        self.assertIsNone(summary["sma"][20])
        self.assertIn("MM20 : historique insuffisant (n = 25, 30 requis)", summary["missing"])

    def test_config_cannot_go_below_the_formula(self):
        cfg = {"history": {"min_points": dict(CFG["history"]["min_points"], rsi14=5)}}
        summary = technical_summary(rows_from([100.0 + i for i in range(10)]), "price", cfg)
        self.assertIsNone(summary["rsi14"])
        self.assertIn("RSI 14 : historique insuffisant (n = 10, 15 requis)", summary["missing"])

    def test_rate_series_in_basis_points(self):
        closes = [3.0 + 0.01 * i for i in range(30)]
        summary = technical_summary(rows_from(closes, unit="%"), "rate", CFG)
        self.assertAlmostEqual(summary["momentum20"], 20.0)
        self.assertAlmostEqual(summary["hv20"], 0.0, places=6)
        self.assertEqual(summary["change_unit"], "pb")

    def test_atr_uses_trailing_run_with_high_low(self):
        closes = [100.0 + i for i in range(40)]
        highs = [None] * 20 + [c + 1 for c in closes[20:]]
        lows = [None] * 20 + [c - 1 for c in closes[20:]]
        summary = technical_summary(rows_from(closes, highs, lows), "price", CFG)
        self.assertAlmostEqual(summary["atr14"], atr(highs[20:], lows[20:], closes[20:]))

    def test_atr_short_trailing_run(self):
        closes = [100.0 + i for i in range(40)]
        highs = [None] * 35 + [c + 1 for c in closes[35:]]
        lows = [None] * 35 + [c - 1 for c in closes[35:]]
        summary = technical_summary(rows_from(closes, highs, lows), "price", CFG)
        self.assertIsNone(summary["atr14"])
        self.assertIn("ATR : historique insuffisant (n = 5 avec plus haut/plus bas, 15 requis)",
                      summary["missing"])

    def test_last_row_without_high_low(self):
        closes = [100.0 + i for i in range(40)]
        highs = [c + 1 for c in closes[:-1]] + [None]
        lows = [c - 1 for c in closes[:-1]] + [None]
        summary = technical_summary(rows_from(closes, highs, lows), "price", CFG)
        self.assertIsNone(summary["atr14"])
        self.assertIn("ATR : plus haut/plus bas non disponibles", summary["missing"])

    def test_empty_history(self):
        summary = technical_summary([], "price", CFG)
        self.assertEqual(summary["n"], 0)
        self.assertIsNone(summary["last"])
        self.assertIsNone(summary["last_date"])
        self.assertIn("MM20 : historique insuffisant (n = 0, 20 requis)", summary["missing"])

    def test_non_positive_price(self):
        closes = [100.0 + i for i in range(30)]
        closes[25] = 0.0
        summary = technical_summary(rows_from(closes), "price", CFG)
        self.assertIsNone(summary["hv20"])
        self.assertTrue(any(r.startswith("Volatilité 20 j : prix nul ou négatif") for r in summary["missing"]))

    def test_unknown_kind(self):
        with self.assertRaisesRegex(ValueError, "Nature de série inconnue"):
            technical_summary(rows_from([1.0] * 5), "action", CFG)

    def test_missing_close_or_unsorted_dates(self):
        rows = rows_from([1.0, 2.0, 3.0])
        rows[1]["close"] = None
        with self.assertRaisesRegex(ValueError, "clôture manquante"):
            technical_summary(rows, "price", CFG)
        rows = rows_from([1.0, 2.0, 3.0])
        rows[0], rows[2] = rows[2], rows[0]
        with self.assertRaisesRegex(ValueError, "ordre chronologique"):
            technical_summary(rows, "price", CFG)

    def test_invalid_row_date(self):
        rows = rows_from([1.0, 2.0, 3.0], dates=["2030-01-01", "02/01/2030", "2030-01-03"])
        with self.assertRaisesRegex(ValueError, "date invalide « 02/01/2030 »"):
            technical_summary(rows, "price", CFG)

    def test_no_notes_on_regular_history(self):
        self.assertEqual(technical_summary(rows_from([100.0 + i for i in range(30)]), "price", CFG)["notes"], [])


class TestUnits(unittest.TestCase):
    """A series is read in one unit only: % and pb never mix (fictitious credit spread)."""

    def test_several_units_raise(self):
        rows = rows_from([0.95] * 10 + [95.0] * 10, unit="%")
        for row in rows[10:]:
            row["unit"] = "pb"
        with self.assertRaisesRegex(ValueError, r"plusieurs unités dans la série \(%, pb\)"):
            technical_summary(rows, "spread", CFG)

    def test_spread_rows_without_unit_mixed_with_pb(self):
        # 29 unlabelled closes in % (0.901 ... 0.929) then one close in pb: no conversion is assumed
        rows = rows_from([0.901 + 0.001 * i for i in range(29)] + [95.0])
        rows[-1]["unit"] = "pb"
        summary = technical_summary(rows, "spread", CFG)
        self.assertTrue(all_none(summary))
        self.assertEqual(summary["missing"], [
            "Unité : 29 ligne(s) sans unité dans une série en pb : conversion en points de base "
            "non vérifiable, indicateurs non calculés"])
        self.assertEqual((summary["n"], summary["last"]), (30, 95.0))

    def test_rate_rows_all_labelled(self):
        summary = technical_summary(rows_from([3.0 + 0.01 * i for i in range(30)], unit="%"), "rate", CFG)
        self.assertAlmostEqual(summary["momentum20"], 20.0)

    def test_price_rows_without_unit_are_accepted(self):
        rows = rows_from([100.0 + i for i in range(30)])
        rows[-1]["unit"] = "$/b"
        summary = technical_summary(rows, "price", CFG)
        self.assertAlmostEqual(summary["momentum20"], momentum([100.0 + i for i in range(30)]))


class TestCadence(unittest.TestCase):
    """Indicators labelled in days and annualised with sqrt(252) need daily observations."""

    def test_weekly_closes_are_not_daily(self):
        closes = [100.0 * math.exp(0.01 * math.sin(i)) for i in range(221)]
        summary = technical_summary(rows_from(closes, dates=spaced(221, 7)), "price", CFG)
        self.assertTrue(all_none(summary))
        for label in ("MM20", "MM200", "RSI 14", "MACD", "Volatilité 20 j", "Momentum 20 j",
                      "Supports et résistances"):
            self.assertIn(label + " : historique non quotidien (écart médian 7 j)", summary["missing"])
        for reason in summary["missing"]:
            self.assertIsNone(find_advice(reason), reason)

    def test_every_other_day_is_not_daily(self):
        summary = technical_summary(rows_from([100.0 + i for i in range(30)], dates=spaced(30, 2)), "price", CFG)
        self.assertIsNone(summary["hv20"])
        self.assertIn("Volatilité 20 j : historique non quotidien (écart médian 2 j)", summary["missing"])

    def test_business_days_are_daily(self):
        closes = [100.0 + i + (3.0 if i % 2 else -3.0) for i in range(250)]
        rows = rows_from(closes, [c + 1 for c in closes], [c - 1 for c in closes], dates=business_days(250))
        summary = technical_summary(rows, "price", CFG)
        self.assertEqual(summary["missing"], [])
        self.assertAlmostEqual(summary["hv20"], hist_vol(closes))
        self.assertAlmostEqual(summary["sma"][200], sma(closes, 200))

    def test_weekly_window_only_for_the_long_average(self):
        # 180 weekly closes then 60 daily ones: MM20 and MM50 daily, MM200 not
        dates = spaced(180, 7) + spaced(60, 1, date(2030, 1, 1) + timedelta(days=7 * 180))
        closes = [100.0 + 0.1 * i for i in range(240)]
        summary = technical_summary(rows_from(closes, dates=dates), "price", CFG)
        self.assertAlmostEqual(summary["sma"][50], sma(closes, 50))
        self.assertIsNone(summary["sma"][200])
        self.assertIn("MM200 : historique non quotidien (écart médian 7 j)", summary["missing"])

    def test_hole_cuts_the_series(self):
        # 40 daily closes to 2030-02-09, nothing for 11 days, 25 daily closes from 2030-02-20
        dates = spaced(40) + spaced(25, 1, date(2030, 2, 20))
        closes = [100.0 + i + (2.0 if i % 3 else -2.0) for i in range(65)]
        summary = technical_summary(rows_from(closes, dates=dates), "price", CFG)
        self.assertEqual(summary["n"], 65)
        self.assertEqual(summary["notes"], ["Écart de 11 j entre le 2030-02-09 et le 2030-02-20 : "
                                            "indicateurs calculés sur les 25 lignes depuis le 2030-02-20"])
        self.assertAlmostEqual(summary["sma"][20], sma(closes, 20))
        self.assertIsNone(summary["sma"][50])
        self.assertIn("MM50 : historique insuffisant (n = 25, 50 requis)", summary["missing"])
        self.assertAlmostEqual(summary["rsi14"], rsi(closes[-25:]))
        self.assertAlmostEqual(summary["hv20"], hist_vol(closes))
        self.assertIsNone(summary["macd"])
        self.assertIsNone(find_advice(" ".join(summary["notes"])))

    def test_a_week_without_data_is_not_a_hole(self):
        dates = spaced(30) + spaced(20, 1, date(2030, 2, 6))      # 2030-01-30 -> 2030-02-06: 7 days
        summary = technical_summary(rows_from([100.0 + i for i in range(50)], dates=dates), "price", CFG)
        self.assertEqual(summary["notes"], [])
        self.assertIsNotNone(summary["sma"][50])

    def test_atr_does_not_cross_a_hole(self):
        dates = spaced(30) + spaced(10, 1, date(2030, 3, 1))
        closes = [100.0 + i for i in range(40)]
        rows = rows_from(closes, [c + 1 for c in closes], [c - 1 for c in closes], dates=dates)
        summary = technical_summary(rows, "price", CFG)
        self.assertIsNone(summary["atr14"])
        self.assertIn("ATR : historique insuffisant (n = 10 avec plus haut/plus bas, 15 requis)", summary["missing"])


class TestPointInTime(unittest.TestCase):
    """An edition never sees closes dated after its cutoff."""

    def test_rows_after_the_cutoff_raise(self):
        rows = rows_from([80.0 + i for i in range(10)])           # 2030-01-01 -> 2030-01-10
        with self.assertRaisesRegex(ValueError, "ligne du 2030-01-03 postérieure à la date de coupure 2030-01-02"):
            technical_summary(rows, "price", CFG, until="2030-01-02")

    def test_rows_up_to_the_cutoff(self):
        rows = rows_from([80.0 + i for i in range(10)])
        summary = technical_summary(rows[:2], "price", CFG, until="2030-01-02")
        self.assertEqual((summary["last_date"], summary["last"]), ("2030-01-02", 81.0))
        self.assertEqual(technical_summary(rows, "price", CFG, until=None)["last_date"], "2030-01-10")

    def test_invalid_cutoff(self):
        for bad in ("02/01/2030", "2030-02-30", "20300102"):
            with self.assertRaisesRegex(ValueError, "Date de coupure invalide"):
                technical_summary(rows_from([1.0]), "price", CFG, until=bad)


if __name__ == "__main__":
    unittest.main()
