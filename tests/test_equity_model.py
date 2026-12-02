"""Accounts, scenarios, cash flows, residual income and multiples: results computed by hand on round figures."""
import math
import unittest

from market_intelligence.equity import capm, dcf, forecast, maths, relative, residual, valuation
from market_intelligence.equity import fundamentals as fu
from market_intelligence.equity import returns as rt
from test_equity_support import company, config, dataset, drift, estimates, sessions, sheet, year_row, years

CFG = config()
CONF = CFG["equity"]
NEXT = {"0y": (150.0, 140.0, 160.0, 133.1, 10), "+1y": (165.0, 150.0, 180.0, 150.0, 10)}
EPS = {"0y": (2.2, 2.0, 2.4, 2.0, 10), "+1y": (2.4, 2.1, 2.7, 2.2, 10)}


def study(**kw):
    ds = dataset(**kw)
    return ds, fu.profile(ds.company)


class MathsTests(unittest.TestCase):
    def test_quantile_solve_growth_and_scale(self):
        self.assertEqual(maths.quantile([1, 2, 3, 4, 5], 0.25), 2.0)
        self.assertAlmostEqual(maths.solve(lambda x: x * x - 2, 0, 2), math.sqrt(2), places=5)
        self.assertIsNone(maths.solve(lambda x: x * x + 1, 0, 2))
        self.assertAlmostEqual(maths.cagr(100.0, 133.1, 3), 0.10)
        self.assertIsNone(maths.cagr(-1.0, 2.0, 3))
        self.assertEqual([maths.scale(x, 0.0, 0.2) for x in (-1, 0.1, 5, None)], [0.0, 5.0, 10.0, None])
        self.assertEqual(maths.scale(0.06, 0.12, 0.0), 5.0)                 # lower is better

    def test_a_change_from_a_loss_has_no_percentage(self):
        self.assertIsNone(maths.change(5.0, -2.0))


class FundamentalsTests(unittest.TestCase):
    def test_annual_ratios_by_hand(self):
        table = fu.ratios(years([100.0, 110.0]))
        self.assertIsNone(table[0]["roe"])
        second = table[1]
        self.assertAlmostEqual(second["revenue_growth"], 0.10)
        self.assertAlmostEqual(second["operating_margin"], 0.20)
        self.assertAlmostEqual(second["roe"], 16.5 / 52.5)                  # average equity (50 + 55) / 2
        self.assertAlmostEqual(second["roic"], 16.5 / 63.0)                 # average capital (60 + 66) / 2
        self.assertAlmostEqual(second["fcf_to_income"], (16.5 - 2.2) / 16.5)
        self.assertAlmostEqual(second["net_debt"], 0.0)
        self.assertAlmostEqual(second["dso"], 36.5)
        self.assertIsNone(second["coverage"])                              # no interest: no cover, not an infinite one

    def test_trailing_months_prefer_four_quarters(self):
        quarters = [year_row(end, 30.0) for end in ("2029-03-31", "2029-06-30", "2029-09-30", "2029-12-31")]
        own = company(quarterly=quarters)
        found = fu.trailing(own)
        self.assertEqual((found["basis"], found["revenue"]), ("quarters", 120.0))
        self.assertEqual(fu.operating_margin(own)[0], 0.20)

    def test_a_quarter_known_only_by_the_sheet_is_derived_and_says_so(self):
        quarters = [year_row(end, 30.0) for end in ("2029-03-31", "2029-06-30", "2029-09-30")]
        info = sheet(mostRecentQuarter=1893369600, totalRevenue=126.0, grossMargins=0.5, profitMargins=0.15)   # 31/12/2029
        own = company(annual=years([100.0, 110.0], first=2027), quarterly=quarters, info=info)
        self.assertEqual(fu.trailing(own)["basis"], "sheet")
        derived = fu.derived_quarter(own)
        self.assertAlmostEqual(derived["revenue"], 36.0)
        self.assertTrue(derived["derived"])
        info["totalRevenue"] = 400.0                                       # implausible: refused, not derived
        self.assertIsNone(fu.derived_quarter(own))

    def test_half_years_are_never_summed_as_quarters(self):
        own = company(quarterly=[year_row("2029-06-30", 60.0), year_row("2029-12-31", 70.0)])
        self.assertEqual(fu.last_quarters(own), [])
        self.assertEqual(fu.trailing(own)["basis"], "annual")

    def test_balance_takes_the_sheet_only_when_it_is_more_recent(self):
        info = sheet(mostRecentQuarter=1893369600, totalCash=50.0, totalDebt=20.0)
        own = company(annual=years([100.0, 110.0], first=2027), info=info)
        self.assertEqual(fu.balance(own)["net_debt"], -30.0)
        own = company(annual=years([100.0, 110.0], first=2028), info=info)
        self.assertAlmostEqual(fu.balance(own)["net_debt"], 0.0)


class CapitalTests(unittest.TestCase):
    def test_beta_of_a_series_that_moves_twice_as_much(self):
        market = [100.0]
        own = [50.0]
        for i in range(900):
            move = 0.012 if i % 7 in (0, 3) else -0.007 if i % 5 == 0 else 0.001
            market.append(market[-1] * (1 + move))
        rows = sessions(market)
        weekly = rt.weekly([(r["date"], r["close"]) for r in rows])
        levels, level = {weekly[0][0]: 50.0}, 50.0
        for (_, a), (day, b) in zip(weekly, weekly[1:]):
            level *= 1 + 2 * (b / a - 1)
            levels[day] = level
        own = [(day, levels[day]) for day, _ in weekly]
        found = rt.beta(own, [(r["date"], r["close"]) for r in rows])
        self.assertAlmostEqual(found["beta"], 2.0, places=6)

    def test_cost_of_capital_by_hand(self):
        ds, profile = study()
        ds.benchmark = None                                                # default beta 1
        found = capm.cost_of_capital(ds, profile, CFG)
        ds.rate = ds.rate | {"market_return": 0.085}
        self.assertAlmostEqual(found["erp"], 0.045)
        self.assertAlmostEqual(found["ke"], 0.04 + 1.0 * 0.045)
        weight = 13.31 / (13.31 + 100.0 * ds.price)                         # debt over debt plus market value
        self.assertAlmostEqual(found["debt_weight"], weight)
        self.assertAlmostEqual(found["kd"], 0.04 + 0.015)                   # no interest in the accounts: default spread
        self.assertAlmostEqual(found["wacc"], (1 - weight) * 0.085 + weight * 0.055 * 0.75)

    def test_the_premium_narrows_when_the_rate_rises_down_to_a_floor(self):
        ds, profile = study()
        ds.benchmark = None
        ds.rate = ds.rate | {"value": 0.07}
        self.assertAlmostEqual(capm.cost_of_capital(ds, profile, CFG)["erp"], CONF["capm"]["erp_min"])


class ForecastTests(unittest.TestCase):
    conf = CONF["scenarios"]

    def test_high_growth_fades_faster(self):
        self.assertAlmostEqual(forecast.persistence(0.0, self.conf), 0.80)
        self.assertAlmostEqual(forecast.persistence(0.08, self.conf), 0.35 + 0.45 * math.exp(-0.08 / 0.15))
        self.assertLess(forecast.persistence(0.60, self.conf), 0.36)

    def test_path_of_growth_by_hand(self):
        covered = [{"avg": 0.10, "low": 0.08, "high": 0.12, "analysts": 9}]
        path = forecast.growth_path("base", covered, 0.02, 0.05, self.conf)
        self.assertEqual(len(path), 10)
        kept = 0.35 + 0.45 * math.exp(-0.08 / 0.15)
        self.assertAlmostEqual(path[1], 0.02 + kept * 0.08)
        bear = forecast.growth_path("bear", covered, 0.02, 0.05, self.conf)
        lower = 0.35 + 0.45 * math.exp(-0.06 / 0.15) - 0.10
        self.assertAlmostEqual(bear[1], 0.02 + lower * 0.06 - 0.05)          # shock of one deviation, once
        self.assertLess(abs(path[-1] - 0.02), 0.01)

    def test_the_fade_never_starts_farther_than_the_last_covered_year(self):
        self.assertAlmostEqual(forecast.fade_start([0.05, -0.03], 0.04, 0.025), 0.01)   # one-off fall: mean of both
        self.assertAlmostEqual(forecast.fade_start([0.96, 0.71], 1.00, 0.03), 0.71)     # boom: the last year, not the mean

    def test_consensus_growth_is_taken_on_its_own_base(self):
        est = estimates(revenue={"0y": (220.0, 200.0, 240.0, 200.0, 8), "+1y": (242.0, 220.0, 260.0, 220.0, 8)})
        ds = dataset(est=est)                                              # reported 133.1, consensus base 200
        found = forecast.revenue_consensus(ds, CFG)
        self.assertAlmostEqual(found[0]["avg"], 0.10)
        self.assertAlmostEqual(found[1]["avg"], 0.10)
        self.assertAlmostEqual(found[0]["low"], 200.0 / 200.0 - 1)
        self.assertAlmostEqual(found[1]["low"], 220.0 / 200.0 - 1)            # low of year two over low of year one

    def test_a_consensus_year_already_published_is_dropped(self):
        est = estimates(revenue={"0y": (133.0, 130.0, 136.0, 121.0, 8), "+1y": (146.3, 140.0, 150.0, 133.0, 8)})
        found = forecast.revenue_consensus(dataset(est=est), CFG)
        self.assertEqual([row["period"] for row in found], ["+1y"])
        self.assertAlmostEqual(found[0]["avg"], 0.10)

    def test_bounds_keep_the_smaller_gap_and_thin_consensus_takes_a_step(self):
        est = estimates(revenue={"0y": (200.0, 120.0, 300.0, 133.1, 8)}, eps={"0y": (2.0, 1.9, 2.1, 1.8, 8)})
        found = forecast.revenue_consensus(dataset(est=est), CFG)[0]
        self.assertAlmostEqual(found["low"], 200.0 * 0.95 / 133.1 - 1)
        self.assertAlmostEqual(found["high"], 200.0 * 1.05 / 133.1 - 1)
        thin = forecast.revenue_consensus(dataset(est=estimates(revenue={"0y": (200.0, 1.0, 900.0, 133.1, 1)})), CFG)[0]
        self.assertAlmostEqual(thin["low"], 200.0 * 0.97 / 133.1 - 1)

    def test_margin_goes_half_way_to_the_history_and_never_above_the_best(self):
        ds, profile = study(own=company(annual=[year_row("2026-12-31", 100.0, 0.10), year_row("2027-12-31", 110.0, 0.10),
                                                year_row("2028-12-31", 121.0, 0.10), year_row("2029-12-31", 133.1, 0.20)]))
        found = forecast.margin_target(ds, profile, self.conf)
        self.assertAlmostEqual(found["base"], 0.5 * 0.10 + 0.5 * 0.20)
        self.assertAlmostEqual(found["sigma"], 0.15 * 0.25)                  # deviation 5 points, cap: a quarter of 15 %
        self.assertAlmostEqual(found["bear"], 0.15 - 0.0375)
        self.assertAlmostEqual(found["bull"], 0.1875)

    def test_implied_margin_takes_half_of_the_consensus(self):
        ds, profile = study(est=estimates(revenue=NEXT, eps=EPS))
        covered, eps = forecast.revenue_consensus(ds, CFG), forecast.eps_consensus(ds)
        growth = 150.0 / 133.1 - 1
        implied = (2.2 / 2.0) / (1 + growth)
        self.assertAlmostEqual(forecast.covered_margins(profile, covered, eps, self.conf)[0],
                               0.20 * (1 + 0.5 * (implied - 1)))

    def test_cash_conversion_counts_stock_pay_as_a_cost(self):
        ds = dataset()
        self.assertAlmostEqual(forecast.cash_conversion(ds, self.conf)[0], 0.13 / 0.15)
        paid = dataset(own=company(annual=years([100.0, 110.0, 121.0, 133.1], sbc=3.0)))
        rows = [(0.13 * r - 3.0) / (0.15 * r) for r in (100.0, 110.0, 121.0, 133.1)]
        self.assertAlmostEqual(forecast.cash_conversion(paid, self.conf)[0], maths.median(rows))

    def test_long_term_growth_follows_the_rate_and_is_capped(self):
        rate = {"value": 0.033, "growth_cap": 0.03}
        self.assertAlmostEqual(forecast.terminal_growth(rate, self.conf)["base"], 0.023)
        self.assertAlmostEqual(forecast.terminal_growth(rate | {"value": 0.06}, self.conf)["base"], 0.03)

    def test_new_capital_earns_the_cost_of_capital_in_bear(self):
        self.assertAlmostEqual(forecast.terminal_conversion("bear", 0.02, 0.10, 0.30, self.conf), 0.8)
        self.assertAlmostEqual(forecast.terminal_conversion("base", 0.02, 0.10, 0.30, self.conf), 1 - 0.02 / 0.20)
        self.assertAlmostEqual(forecast.terminal_conversion("bull", 0.02, 0.10, 0.30, self.conf), 1 - 0.02 / 0.30)

    def test_no_path_for_a_loss_nor_for_negative_cash_flows(self):
        ds, profile = study(own=company(annual=years([100.0, 110.0, 121.0, 133.1], margin=-0.05)))
        self.assertIn("négatif", forecast.build(ds, profile, capm.cost_of_capital(ds, profile, CFG), CFG)["reason"])
        heavy = years([100.0, 110.0, 121.0, 133.1])
        for row in heavy:
            row["fcf"] = -1.0
        ds, profile = study(own=company(annual=heavy))
        self.assertIn("flux", forecast.build(ds, profile, capm.cost_of_capital(ds, profile, CFG), CFG)["reason"])


def flat(flow=10.0, growth=0.02, n=10, first=2030):
    """Scenario with the same flow every year."""
    return {"terminal_growth": growth, "years": [
        {"end": str(first + i) + "-12-31", "growth": 0.0, "revenue": 100.0, "margin": 0.2, "tax": 0.25, "conversion": 2 / 3,
         "profit": 15.0, "fcff": flow, "source": "consensus" if i < 1 else "décroissance"} for i in range(n)]}


def bridge(**kw):
    base = {"net_debt": 0.0, "other_claims": 0.0, "minority_share": 0.0, "shares": 10.0, "fx": 1.0,
            "balance_date": "2029-12-31", "valuation_date": "2029-12-31", "price": 10.0}
    return dcf.Bridge(**(base | kw))


class DcfTests(unittest.TestCase):
    def test_closed_form(self):
        flows = 10 * 1.1 ** 0.5 * (1 - 1.1 ** -10) / 0.1                    # mid-year annuity
        terminal = 10 * 1.02 / 0.08 * 1.1 ** -10
        found = dcf.value(flat(), 0.10, bridge())
        self.assertAlmostEqual(found["ev"], flows + terminal, delta=0.08)     # a year is 365.25 days
        self.assertAlmostEqual(found["per_share"], (flows + terminal) / 10, delta=0.01)
        self.assertAlmostEqual(found["terminal_share"], terminal / (flows + terminal), places=3)

    def test_debt_minorities_and_exchange_rate(self):
        ev = dcf.value(flat(), 0.10, bridge())["ev"]
        found = dcf.value(flat(), 0.10, bridge(net_debt=20.0, other_claims=5.0, minority_share=0.25, fx=1.5))
        self.assertAlmostEqual(found["per_share"], (ev - 20) * 0.75 / 10 * 1.5)   # minority share above its book value
        found = dcf.value(flat(), 0.10, bridge(net_debt=20.0, other_claims=50.0, minority_share=0.25))
        self.assertAlmostEqual(found["per_share"], (ev - 70) / 10)
        self.assertEqual(dcf.per_share(flat(), 0.10, bridge(net_debt=1e6)), 0.0)

    def test_the_year_under_way_counts_from_the_balance_sheet(self):
        moments, _ = dcf.timing(flat()["years"], bridge(balance_date="2030-06-30", valuation_date="2030-11-30"))
        self.assertAlmostEqual(moments[0][0], 184 / 365.25, places=4)         # July to December
        self.assertAlmostEqual(moments[0][1], 31 / 365.25 / 2, places=4)
        self.assertAlmostEqual(moments[1][1], 31 / 365.25 + 0.5, places=4)

    def test_rate_too_close_to_growth_gives_nothing(self):
        self.assertIsNone(dcf.value(flat(), 0.03, bridge()))

    def test_what_the_price_implies(self):
        own = dcf.per_share(flat(), 0.10, bridge())
        self.assertAlmostEqual(dcf.implied_return(flat(), bridge(price=own)), 0.10, places=4)
        growing = dcf.with_growth(flat(), 0.06, 100.0, kept=1)
        price = dcf.per_share(growing, 0.10, bridge())
        self.assertAlmostEqual(dcf.implied_growth(flat(), 0.10, bridge(price=price), 100.0, kept=1), 0.06, places=4)
        self.assertAlmostEqual(dcf.implied_margin(flat(), 0.10, bridge(price=own)), 0.20, places=3)

    def test_sensitivity_falls_with_the_rate_and_rises_with_growth(self):
        grid = dcf.sensitivity(flat(), 0.10, bridge(), [-0.01, 0.0, 0.01], [-0.01, 0.0, 0.01])["values"]
        self.assertTrue(grid[0][0] > grid[1][0] > grid[2][0])
        self.assertTrue(grid[1][0] < grid[1][1] < grid[1][2])

    def test_minority_share_of_the_profit(self):
        rows = [{"net_income": 80.0, "minority_income": -20.0}, {"net_income": 60.0, "minority_income": -40.0},
                {"net_income": 70.0}]
        self.assertAlmostEqual(dcf.minority_share(rows), 0.30)
        self.assertEqual(dcf.minority_share([{"net_income": 5.0}]), 0.0)


class ResidualTests(unittest.TestCase):
    def params(self, **kw):
        return {"book": 100.0, "covered": [], "start": 0.15, "payout": 1.0, "shock": 0.0, "first_end": "2030-12-31",
                "horizon": 10} | kw

    def test_a_return_equal_to_the_cost_of_equity_is_worth_the_book(self):
        scenario = {"params": self.params(start=0.10), "persistence": 0.8}
        self.assertAlmostEqual(residual.value(scenario, 0.10, "2029-12-31")["per_share"], 100.0)

    def test_fading_excess_by_hand(self):
        scenario = {"params": self.params(), "persistence": 0.5}
        expected = 100.0 + sum(100 * 0.05 * 0.5 ** (i + 1) * 1.1 ** -(i + 0.5) for i in range(10))
        expected += 100 * 0.05 * 0.5 ** 10 * 0.5 / (1.1 - 0.5) * 1.1 ** -10
        self.assertAlmostEqual(residual.value(scenario, 0.10, "2029-12-31")["per_share"], expected, delta=0.02)

    def test_covered_years_follow_the_consensus_and_profits_kept_grow_the_book(self):
        rows = residual.path(self.params(covered=[12.0, 13.0], payout=0.5), 0.10, 0.5)
        self.assertAlmostEqual(rows[0]["roe"], 0.12)
        self.assertAlmostEqual(rows[1]["book"], 106.0)
        self.assertAlmostEqual(rows[2]["roe"], 0.10 + 0.5 * (13.0 / 106.0 - 0.10))

    def test_lasting_return_implied_by_the_price(self):
        self.assertAlmostEqual(residual.implied_roe(100.0, 0.10, 0.02, 150.0), 0.14)


def peer(ticker, **more):
    return company(ticker=ticker, info=sheet(symbol=ticker, longName=ticker, totalCash=0.0, totalDebt=0.0,
                                             totalRevenue=1000.0, ebitda=500.0, **more), prices=[], annual=[])


class RelativeTests(unittest.TestCase):
    def study(self, own_info=None, peers=None, **kw):
        info = sheet(**({"totalCash": 0.0, "totalDebt": 0.0, "totalRevenue": 1000.0, "ebitda": 1000.0, "trailingEps": 10.0}
                        | (own_info or {})))
        own = company(info=info, prices=sessions([100.0] * 800))
        peers = [peer(t, forwardPE=p, marketCap=10_000.0) for t, p in (("A", 18.0), ("B", 20.0), ("C", 30.0))] \
            if peers is None else peers
        ds = dataset(own, peers=peers, est=estimates(eps={"+1y": (10.0, 9.0, 12.0, 9.0, 8)}), **kw)
        return ds, fu.profile(ds.company)

    def test_half_of_the_gap_is_a_mispricing(self):
        ds, profile = self.study()
        found = relative.build(ds, profile, "standard", False, CFG)
        parts = {p["multiple"]: p for p in found["parts"]}
        self.assertAlmostEqual(parts["pe_forward"]["own"], 10.0)             # 100 / 10
        self.assertAlmostEqual(parts["pe_forward"]["ratio"], 2.0)             # median of the peers 20
        self.assertAlmostEqual(parts["ev_ebitda"]["own"], 10.0)
        self.assertAlmostEqual(parts["ev_ebitda"]["ratio"], 2.0)
        self.assertAlmostEqual(found["base"], 100.0 * math.sqrt(2.0))
        spread = CONF["relative"]["dispersion_default"]
        self.assertAlmostEqual(found["scenarios"]["bear"]["per_share"], found["base"] * 0.9 * math.exp(-spread))
        self.assertAlmostEqual(found["scenarios"]["bull"]["per_share"], found["base"] * 1.2 * math.exp(spread))

    def test_a_ratio_is_bounded(self):
        ds, profile = self.study(peers=[peer(t, forwardPE=90.0, marketCap=90_000.0) for t in "ABC"])
        found = relative.build(ds, profile, "standard", False, CFG)
        self.assertEqual({p["bounded"] for p in found["parts"]}, {2.0})

    def test_two_peers_are_not_a_reference(self):
        ds, profile = self.study(peers=[peer("A", forwardPE=20.0, marketCap=10_000.0)])
        self.assertIn("reason", relative.build(ds, profile, "standard", False, CFG))

    def test_net_debt_counts_in_enterprise_multiples(self):
        own = {"ev": 12_000.0, "market_value": 10_000.0, "ev_ebitda": 12.0}
        self.assertAlmostEqual(relative._equity_ratio("ev_ebitda", 18.0, own, 2_000.0), (18_000.0 - 2_000.0) / 10_000.0)

    def test_value_at_another_price_is_consistent(self):
        ds, profile = self.study()
        found = relative.build(ds, profile, "standard", False, CFG)
        same = relative.at_price(found, 100.0, CONF["relative"])
        self.assertAlmostEqual(same["base"], found["base"])
        lower = relative.at_price(found, 81.0, CONF["relative"])              # both ratios would be 2.47: bounded at 2
        self.assertAlmostEqual(lower["base"], 81.0 * math.sqrt(2.0))
        higher = relative.at_price(found, 125.0, CONF["relative"])            # ratios 1.6
        self.assertAlmostEqual(higher["base"], 125.0 * math.sqrt(1.6))

    def test_own_history_counts_an_announcement_from_the_next_day(self):
        events = [{"at": "20%02d-%02d-10T16:05:00-05:00" % (y, m), "estimate": 1.0, "reported": 2.5, "surprise_pct": 0.0}
                  for y in (27, 28, 29) for m in (2, 5, 8, 11)]
        events[-1]["reported"] = 5.0                                        # known from 11/11/2029 on
        ds, _profile = self.study(earnings=events, own_info={"trailingEps": 12.5})
        found = relative.own_history(ds, CFG)
        series = dict(found["series"])
        self.assertAlmostEqual(series["2029-11-09"], 10.0)
        self.assertAlmostEqual(series["2029-11-12"], 8.0)
        self.assertAlmostEqual(found["current"], 8.0)

    def test_an_earnings_series_of_another_scale_is_not_used(self):
        events = [{"at": "20%02d-%02d-10T16:05:00-05:00" % (y, m), "estimate": 1.0, "reported": 100.0, "surprise_pct": 0.0}
                  for y in (27, 28, 29) for m in (2, 5, 8, 11)]
        ds, _profile = self.study(earnings=events)
        self.assertIsNone(relative.own_history(ds, CFG))                     # 400 against 10; annual accounts: 0.2


class ValuationTests(unittest.TestCase):
    def evaluate(self, **kw):
        ds, profile = study(**kw)
        return ds, profile, valuation.evaluate(ds, profile, CFG)

    def test_profitable_company_gets_flows_and_an_ordered_range(self):
        own = company(info=sheet(marketCap=1_000.0, impliedSharesOutstanding=100.0), prices=sessions(drift(800, 8.0)))
        _ds, _profile, found = self.evaluate(own=own, est=estimates(revenue=NEXT, eps=EPS))
        self.assertEqual(found["intrinsic"]["method"], valuation.DCF)
        fair = found["fair"]
        self.assertTrue(fair["bear"] < fair["low"] < fair["base"] < fair["high"] < fair["bull"])
        self.assertAlmostEqual(fair["central"], 0.25 * fair["bear"] + 0.5 * fair["base"] + 0.25 * fair["bull"])

    def test_bank_gets_residual_income_and_no_enterprise_value(self):
        own = company(info=sheet(industryKey="banks-regional", bookValue=100.0, payoutRatio=0.5))
        _ds, _profile, found = self.evaluate(own=own, kind="bank", est=estimates(eps=EPS))
        self.assertEqual(found["intrinsic"]["method"], valuation.RESIDUAL)
        self.assertNotIn("ev_ebitda", [p["multiple"] for p in found["relative"]["parts"]])

    def test_asset_light_financial_company_is_treated_as_a_standard_one(self):
        _ds, profile, found = self.evaluate(kind="financial")               # equity is half of the assets
        self.assertEqual(found["kind"], "standard")
        self.assertEqual(valuation.refine_kind("bank", profile, CFG), "bank")

    def test_loss_making_company_is_not_forced_into_flows_or_earnings(self):
        own = company(annual=years([100.0, 110.0, 121.0, 133.1], margin=-0.10),
                      info=sheet(marketCap=200.0, totalCash=0.0, totalDebt=0.0, totalRevenue=133.1), prices=sessions([2.0] * 800))
        peers = [peer(t, marketCap=m) for t, m in (("A", 2000.0), ("B", 3000.0), ("C", 4000.0))]
        _ds, _profile, found = self.evaluate(own=own, peers=peers)
        self.assertTrue(found["loss_making"])
        self.assertIsNone(found["intrinsic"]["method"])
        self.assertEqual([p["multiple"] for p in found["relative"]["parts"]], ["ev_sales"])
        self.assertIsNotNone(found["intrinsic"]["price_needs"]["margin"])

    def test_heavy_investment_falls_back_on_residual_income(self):
        rows = years([100.0, 110.0, 121.0, 133.1])
        for row in rows:
            row["fcf"] = -5.0
        own = company(annual=rows, info=sheet(bookValue=90.0))
        _ds, _profile, found = self.evaluate(own=own, est=estimates(eps=EPS))
        self.assertEqual(found["intrinsic"]["method"], valuation.RESIDUAL)
        self.assertIn("flux", found["intrinsic"]["instead_of"])

    def test_property_company_has_no_flows(self):
        _ds, _profile, found = self.evaluate(kind="reit")
        self.assertIn("foncière", found["intrinsic"]["reason"])

    def test_an_adr_is_worth_the_same_whatever_the_currency_of_its_accounts(self):
        est = estimates(revenue=NEXT, eps=EPS)
        info = sheet(marketCap=1_000.0)
        plain = company(info=info, prices=sessions(drift(800, 8.0)))
        rows = []
        for row in plain.annual:
            rows.append({k: v * 32.0 if isinstance(v, float) and k not in ("tax_rate", "shares", "shares_diluted") else v
                         for k, v in row.items()})
        foreign = company(annual=rows, info=info, prices=sessions(drift(800, 8.0)), fx=1 / 32.0, accounts_currency="TWD")
        other = {name: {p: {k: v * 32.0 if k in ("avg", "low", "high", "yearAgoRevenue") else "TWD" if k == "currency" else v
                            for k, v in row.items()} for p, row in table.items()} if name == "revenue_estimate" else table
                 for name, table in est.items()}
        a = self.evaluate(own=plain, est=est)[2]
        b = self.evaluate(own=foreign, est=other, fx={("USD", "TWD"): (32.0, "2030-01-09")})[2]
        for name in ("bear", "base", "bull"):
            self.assertAlmostEqual(a["scenarios"][name]["intrinsic_raw"], b["scenarios"][name]["intrinsic_raw"], places=6)

    def test_without_rate_there_is_no_value(self):
        ds, profile = study()
        ds.rate = None
        found = valuation.evaluate(ds, profile, CFG)
        self.assertIsNone(found["fair"])
        self.assertIn("taux", found["intrinsic"]["reason"])

    def test_a_value_far_from_the_price_is_brought_back_to_the_bound(self):
        conf = CONF["weights"]
        values = [(0.25, 100.0), (0.5, 400.0), (0.25, 700.0)]
        self.assertAlmostEqual(valuation.bound_factor(values, 100.0, conf), 0.5)       # 400 -> 200
        self.assertAlmostEqual(valuation.bound_factor(values, 400.0, conf), 1.0)
        self.assertAlmostEqual(valuation.bound_factor(values, 1600.0, conf), 2.0)      # 400 -> 800

    def test_expected_return_of_a_share_at_its_value_is_the_cost_of_equity(self):
        self.assertAlmostEqual(valuation.expected_return(100.0, 100.0, 0.09, 0.5), 0.09)
        self.assertAlmostEqual(valuation.expected_return(120.0, 100.0, 0.09, 0.5), 1.09 * 1.10 - 1)

    def test_range_at_the_present_price_is_the_range(self):
        own = company(info=sheet(marketCap=1_000.0), prices=sessions(drift(800, 8.0)))
        ds, _profile, found = self.evaluate(own=own, est=estimates(revenue=NEXT, eps=EPS))
        again = valuation.at_price(found, ds.price, CFG)
        for key in ("low", "central", "high"):
            self.assertAlmostEqual(again[key], found["fair"][key])


if __name__ == "__main__":
    unittest.main()
