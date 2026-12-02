"""Returns, risk, technical levels and the reduced backtest, on series whose results are known."""
import math
import unittest

from market_intelligence.equity import backtest, technical
from market_intelligence.equity import returns as rt
from test_equity_support import company, dataset, drift, sessions


def points(values):
    return [(r["date"], r["close"]) for r in sessions(values)]


class ReturnTests(unittest.TestCase):
    def test_drawdown_episodes(self):
        found = rt.drawdown_episodes(points([100, 120, 90, 80, 119, 121, 130, 100]), -0.20)
        self.assertEqual(len(found), 2)
        self.assertAlmostEqual(found[0]["fall"], 80 / 120 - 1)
        self.assertIsNotNone(found[0]["recovery"])
        self.assertIsNone(found[1]["recovery"])
        self.assertAlmostEqual(rt.max_drawdown([100, 120, 90, 130]), -0.25)

    def test_performance_needs_the_whole_window(self):
        self.assertIsNone(rt.performance(points([100.0] * 200), 1))
        closes = drift(300, 100.0, 0.001)
        found = rt.performance(points(closes), 1)
        self.assertAlmostEqual(found["volatility"], 0.0, places=9)
        self.assertGreater(found["cagr"], 0.25)

    def test_value_at_risk_of_a_symmetric_series(self):
        closes = [100.0]
        for i in range(1400):
            closes.append(closes[-1] * (1.01 if i % 2 else 0.99))
        found = rt.value_at_risk(points(closes), 5, 0.95)
        self.assertAlmostEqual(found["historical"], 0.01, places=6)
        self.assertAlmostEqual(found["expected_shortfall"], 0.01, places=6)

    def test_rolling_volatility_is_the_direct_one(self):
        closes = [100 * math.exp(0.01 * math.sin(i)) for i in range(120)]
        self.assertAlmostEqual(rt.volatility_series(closes, 20)[-1], rt.volatility(closes, 20), places=10)
        self.assertEqual(len(rt.volatility_series(closes, 20)), 100)

    def test_dividends_count_when_every_row_has_them(self):
        rows = sessions([100.0, 100.0])
        rows[0]["adj_close"] = 98.0
        self.assertEqual([v for _, v in rt.series(rows)], [98.0, 100.0])
        rows[1]["adj_close"] = None
        self.assertEqual([v for _, v in rt.series(rows)], [100.0, 100.0])


class TechnicalTests(unittest.TestCase):
    def test_scores_of_a_rising_and_of_a_falling_series(self):
        up, down = drift(300, 100.0, 0.002), drift(300, 100.0, -0.002)
        self.assertEqual(technical.trend_score(up, 50, 200), 4)
        self.assertEqual(technical.trend_score(down, 50, 200), 0)
        self.assertIsNone(technical.trend_score(up[:100], 50, 200))

    def test_running_mean_and_crossing(self):
        self.assertEqual(technical.sma_series([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])
        closes = drift(300, 100.0, 0.002) + drift(200, 180.0, -0.004)
        found = technical.last_cross(sessions(closes))
        self.assertFalse(found["up"])

    def test_levels_group_the_pivots(self):
        closes = [100 + 10 * math.sin(i / 8) for i in range(400)]
        found = technical.levels(sessions(closes))
        self.assertTrue(any(abs(item["level"] / 111.1 - 1) < 0.02 for item in found))
        self.assertTrue(any(abs(item["level"] / 89.1 - 1) < 0.02 for item in found))
        self.assertEqual(found, sorted(found, key=lambda item: -item["level"]))

    def test_momentum_leaves_the_last_month_out(self):
        closes = [100.0] * 279 + [200.0] * 21
        self.assertAlmostEqual(technical.momentum_12_1(points(closes)), 0.0)

    def test_snapshot_without_benchmark_nor_volume(self):
        own = company(prices=[r | {"volume": None} for r in sessions(drift(400, 100.0, 0.001))])
        ds = dataset(own)
        ds.benchmark = None
        found = technical.snapshot(ds)
        self.assertIsNone(found["money_flow"])
        self.assertIsNone(found["vs_market_1y"])
        self.assertAlmostEqual(found["from_high"], 0.0)


class BacktestTests(unittest.TestCase):
    def test_holding_is_the_return_of_the_share_less_one_entry(self):
        rows = sessions(drift(900, 100.0, 0.0004))
        found = backtest.run("x", "X", rows)["rules"]["hold"]
        closes = [r["close"] for r in rows]
        total = closes[-1] / rows[252]["open"] * (1 - backtest.COST)
        self.assertAlmostEqual((1 + found["cagr"]) ** ((len(rows) - 252) / 252), total, places=3)
        self.assertEqual((found["entries"], found["exposure"]), (1, 1.0))

    def test_a_signal_is_executed_at_the_next_open(self):
        rows = [{"date": "d" + str(i), "open": o, "close": c} for i, (o, c) in enumerate(
            [(10.0, 10.0), (10.0, 10.0), (12.0, 12.0), (12.0, 15.0)])]
        found = backtest.simulate(rows, [0.0, 1.0, 1.0, 1.0], 1)            # decided at the close of day 1
        self.assertEqual(found[0][1], 0.0)
        self.assertAlmostEqual(found[1][1], 0.0 - backtest.COST)            # bought at 12, the night is not earned
        self.assertAlmostEqual(found[2][1], 15 / 12 - 1)

    def test_the_rule_steps_aside_when_the_trend_breaks(self):
        closes = drift(700, 100.0, 0.001) + drift(400, 200.0, -0.003)
        found = backtest.run("x", "X", sessions(closes))["rules"]
        self.assertGreater(found["trend"]["max_drawdown"], found["hold"]["max_drawdown"])
        self.assertLess(found["trend"]["exposure"], 1.0)

    def test_a_short_history_is_not_tested(self):
        self.assertIsNone(backtest.run("x", "X", sessions([100.0] * 300)))


if __name__ == "__main__":
    unittest.main()
