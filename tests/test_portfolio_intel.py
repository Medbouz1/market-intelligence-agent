"""portfolio_intel: statement checks, currency conversion, exposures, scenario links. Fictitious data only."""
import copy
import os
import unittest
from unittest import mock

from market_intelligence import config, schema_v3
from market_intelligence.config import deep_merge, load_config, reset_cache
from market_intelligence.engine import build_report, parse_time, portfolio_analysis, validate
from market_intelligence.portfolio_intel import (
    REGISTERS, check_portfolio, check_portfolio_v3, convert, exposures, scenario_links,
)
from market_intelligence.schema_v2 import find_advice

from tests.helpers import DEMO_V3

_ENV = mock.patch.dict(os.environ)


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


CUTOFF = parse_time(DEMO_V3["edition"]["asof"])          # 2026-11-16T08:00:00+01:00 (fictitious edition)
SOURCES = {item["id"]: item for item in DEMO_V3["sources"]}

# Fictitious positions, base EUR, NAV 10 000: 3 000 EUR + 2 200 USD (2 000 EUR) + 2 500 EUR + 1 600 GBP
# (2 000 EUR) + 500 of cash. Weights: 30 %, 20 %, 25 %, 20 %.
POSITIONS = [
    {"ticker": "FICT-EQ1", "quantity": 10, "market_value": 3000, "currency": "EUR",
     "sector": "Technologie", "asset_class": "Actions"},
    {"ticker": "FICT-EQ2", "quantity": 20, "market_value": 2200, "currency": "USD",
     "sector": "Énergie", "asset_class": "Actions"},
    {"ticker": "FICT-BD1", "quantity": 25, "market_value": 2500, "currency": "EUR",
     "asset_class": "Obligations", "duration": 4},
    {"ticker": "FICT-BD2", "quantity": 16, "market_value": 1600, "currency": "GBP",
     "sector": "Souverain", "asset_class": "Obligations", "duration": 8},
]
# EURUSD = 1,10 dollar per euro (inverse use); GBPEUR = 1,25 euro per pound (direct use).
FX_RATES = [
    {"pair": "EURUSD", "rate": 1.10, "source_id": "DEMO-OFF", "asof": "2026-11-13T16:00:00+01:00"},
    {"pair": "GBPEUR", "rate": 1.25, "source_id": "DEMO-OFF", "asof": "2026-11-13T16:00:00+01:00"},
]


def line(ticker, value, currency="EUR", **extra):
    """One fictitious position."""
    return dict({"ticker": ticker, "quantity": 1, "market_value": value, "currency": currency}, **extra)


def rated(**change):
    """FX_RATES with the EURUSD quote changed."""
    return [dict(FX_RATES[0], **change), FX_RATES[1]]


def portfolio(positions=None, **extra):
    """A verified, fictitious statement observed the evening before the cutoff."""
    p = {"status": "verified", "nav": 10000, "cash": 500, "asof": "2026-11-15T22:00:00+01:00",
         "base_currency": "EUR", "realtime": False,
         "positions": copy.deepcopy(POSITIONS if positions is None else positions)}
    p.update(extra)
    return p


def snapshot(fx_rates=FX_RATES, **extra):
    """The 0.3 demo with a verified fictitious portfolio and, by default, its sourced rates."""
    data = copy.deepcopy(DEMO_V3)
    data["portfolio"] = portfolio(**extra)
    if fx_rates is not None:
        data["fx_rates"] = copy.deepcopy(fx_rates)
    return data


def scenario(*assets):
    return {"hypothesis": "EXEMPLE FICTIF", "assets": list(assets)}


RISKS = [
    {"title": "Risque fictif A", "trigger": "EXEMPLE", "invalidation": "EXEMPLE",
     "scenarios": {"central": scenario("usd", "Or"), "favorable": scenario(),
                   "adverse": scenario("OBLIGATIONS")}},
    {"title": "Risque fictif B", "trigger": "EXEMPLE", "invalidation": "EXEMPLE",
     "scenarios": {"central": scenario("UST 2Y"), "favorable": scenario("energie", "fict-eq1"),
                   "adverse": scenario()}},
    {"title": "Risque fictif C (0.2, sans scénarios)", "trigger": "EXEMPLE", "invalidation": "EXEMPLE"},
]


class TestRegisters(unittest.TestCase):
    def test_four_registers(self):
        self.assertEqual(REGISTERS, ("Analyse de marché", "Analyse de portefeuille",
                                     "Hypothèse de marché", "Recommandation : aucune"))

    def test_registers_carry_no_advice(self):
        for label in REGISTERS[:3]:
            self.assertIsNone(find_advice(label))
        self.assertTrue(REGISTERS[3].endswith("aucune"))


class TestCheckPortfolio(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()

    def check(self, data, cfg=None):
        return check_portfolio_v3(data, CUTOFF, self.cfg if cfg is None else cfg)

    def assertBlocked(self, data, pattern, cfg=None):
        with self.assertRaisesRegex(ValueError, pattern):
            self.check(data, cfg)

    def test_fixture_passes_the_engine(self):
        self.assertEqual(validate(snapshot()), [])
        report = build_report(snapshot())
        self.assertEqual(report["fx_rates"], FX_RATES)          # carried for exposures at render time
        self.assertEqual(report["portfolio"]["status"], "verified")

    def test_plugged_into_validate_blocks_a_rate_after_the_cutoff(self):
        late = rated(asof="2026-11-16T09:00:00+01:00")
        with mock.patch.object(schema_v3, "MODULE_CHECKS", [("portfolio", check_portfolio)]):
            self.assertEqual(validate(snapshot()), [])
            with self.assertRaisesRegex(ValueError, "taux observé après le cutoff"):
                validate(snapshot(fx_rates=late))
            with self.assertRaisesRegex(ValueError, "taux de change trop ancien"):
                validate(snapshot(fx_rates=rated(asof="2019-01-02T16:00:00+01:00")))

    def test_converted_statement_has_no_warning(self):
        self.assertEqual(self.check(snapshot()), [])

    def test_missing_rates_warn_for_each_foreign_position(self):
        warnings = self.check(snapshot(fx_rates=None))
        self.assertEqual(len(warnings), 2)
        for ticker, warning in zip(("FICT-EQ2", "FICT-BD2"), warnings):
            self.assertIn("conversion impossible : poids non calculés", warning)
            self.assertIn(ticker, warning)

    def test_one_missing_rate(self):
        warnings = self.check(snapshot(fx_rates=FX_RATES[:1]))
        self.assertEqual(len(warnings), 1)
        self.assertIn("FICT-BD2", warnings[0])
        self.assertIn("GBP", warnings[0])

    def test_base_currency_positions_need_no_rate(self):
        data = snapshot(fx_rates=None, positions=[POSITIONS[0], POSITIONS[2]])
        self.assertEqual(self.check(data), [])

    def test_warnings_carry_no_advice(self):
        for warning in self.check(snapshot(fx_rates=None)):
            self.assertIsNone(find_advice(warning))

    def test_statement_too_old(self):
        self.assertBlocked(snapshot(asof="2026-11-10T07:00:00+01:00"), "relevé de portefeuille trop ancien")

    def test_statement_exactly_at_the_limit(self):
        self.assertEqual(self.check(snapshot(asof="2026-11-11T08:00:00+01:00")), [])

    def test_age_limit_comes_from_configuration(self):
        old = snapshot(asof="2026-11-10T07:00:00+01:00")
        self.assertEqual(self.check(old, deep_merge(self.cfg, {"portfolio": {"max_age_days": 10}})), [])
        self.assertBlocked(snapshot(), "trop ancien", deep_merge(self.cfg, {"portfolio": {"max_age_days": 0}}))

    def test_invalid_age_limit(self):
        self.assertBlocked(snapshot(), "max_age_days", {"portfolio": {"max_age_days": -1}})
        self.assertBlocked(snapshot(), "max_age_days", {"portfolio": {}})

    def test_statement_after_cutoff(self):
        self.assertBlocked(snapshot(asof="2026-11-16T09:00:00+01:00"), "après le cutoff")

    def test_base_currency_required(self):
        data = snapshot()
        del data["portfolio"]["base_currency"]
        self.assertBlocked(data, "base_currency")
        self.assertBlocked(snapshot(base_currency="euro"), "base_currency")

    def test_nav_must_be_a_positive_number(self):
        self.assertBlocked(snapshot(nav="10000"), "NAV")
        self.assertBlocked(snapshot(nav=-5), "NAV")

    def test_fx_rates_must_be_a_list(self):
        self.assertBlocked(snapshot(fx_rates={"pair": "EURUSD"}), "fx_rates")

    def test_malformed_fx_rates(self):
        good = FX_RATES[0]
        cases = [
            ("not a dict", "Taux de change, entrée 1"),
            (dict(good, pair="EUR/USD"), "paire"),
            (dict(good, pair="EUREUR"), "paire"),
            (dict(good, pair=None), "paire"),
            (dict(good, rate=0), "taux"),
            (dict(good, rate=-1.1), "taux"),
            (dict(good, rate=True), "taux"),
            (dict(good, rate="1.10"), "taux"),
            (dict(good, source_id="ABSENT"), "source"),
            ({k: v for k, v in good.items() if k != "source_id"}, "source"),
            ({k: v for k, v in good.items() if k != "asof"}, "heure"),
            (dict(good, asof="2026-11-13"), "heure"),
            (dict(good, asof="2026-11-16T08:30:00+01:00"), "après le cutoff"),
        ]
        for entry, pattern in cases:
            with self.subTest(entry=entry):
                self.assertBlocked(snapshot(fx_rates=[entry]), pattern)

    def test_duplicate_pair_in_either_direction(self):
        inverse = dict(FX_RATES[0], pair="USDEUR", rate=0.91)
        self.assertBlocked(snapshot(fx_rates=FX_RATES + [inverse]), "en double")

    def test_stale_fx_rate_blocked(self):
        stale = rated(asof="2019-01-02T16:00:00+01:00")       # seven years before the edition
        self.assertBlocked(snapshot(fx_rates=stale), r"entrée 1 \(EURUSD\) : taux de change trop ancien")

    def test_fx_rate_exactly_at_the_age_limit(self):
        self.assertEqual(self.check(snapshot(fx_rates=rated(asof="2026-11-11T08:00:00+01:00"))), [])
        self.assertBlocked(snapshot(fx_rates=rated(asof="2026-11-11T07:59:00+01:00")), "trop ancien")

    def test_fx_age_limit_comes_from_configuration(self):
        older = rated(asof="2026-11-08T08:00:00+01:00")       # 8 days, default maximum 5
        self.assertBlocked(snapshot(fx_rates=older), "taux de change trop ancien")
        wider = deep_merge(self.cfg, {"portfolio": {"max_age_days": 10}})
        self.assertEqual(self.check(snapshot(fx_rates=older), wider), [])

    def test_ticker_required(self):
        for ticker in (None, "", "  ", 7203, ["FICT"]):
            with self.subTest(ticker=ticker):
                positions = copy.deepcopy(POSITIONS)
                positions[1]["ticker"] = ticker
                self.assertBlocked(snapshot(positions=positions), "position 2 : ticker obligatoire")
        positions = copy.deepcopy(POSITIONS)
        del positions[1]["ticker"]
        self.assertBlocked(snapshot(positions=positions), "position 2 : ticker obligatoire")

    def test_cash_must_be_a_number(self):
        for cash in ("500", True, float("nan")):
            with self.subTest(cash=cash):
                self.assertBlocked(snapshot(cash=cash), "cash")
        data = snapshot()
        del data["portfolio"]["cash"]
        self.assertEqual(self.check(data), [])

    def test_optional_position_fields(self):
        cases = [
            ({"duration": -1}, "duration"),
            ({"duration": "4"}, "duration"),
            ({"duration": True}, "duration"),
            ({"sector": " "}, "sector"),
            ({"asset_class": 3}, "asset_class"),
            ({"currency": "usd"}, "devise"),
            ({"market_value": "3000"}, "market_value"),
        ]
        for change, pattern in cases:
            with self.subTest(change=change):
                positions = copy.deepcopy(POSITIONS)
                positions[0].update(change)
                self.assertBlocked(snapshot(positions=positions), pattern)

    def test_zero_duration_and_missing_optional_fields_accepted(self):
        positions = [{"ticker": "FICT-MM", "quantity": 1, "market_value": 100, "currency": "EUR", "duration": 0}]
        self.assertEqual(self.check(snapshot(positions=positions)), [])

    def test_inaccessible_portfolio_ignores_fx_rates(self):
        data = copy.deepcopy(DEMO_V3)
        data["fx_rates"] = [{"pair": "EUR/USD", "value": 1.1, "source_id": "DEMO-OFF"}]
        self.assertEqual(self.check(data), [])
        validate(data)

    def test_default_configuration(self):
        self.assertEqual(check_portfolio_v3(snapshot(), CUTOFF), [])

    def test_module_check_signature(self):
        data = snapshot(fx_rates=None)
        sources = {item["id"]: item for item in data["sources"]}
        self.assertEqual(check_portfolio(data, sources, CUTOFF, self.cfg), self.check(data))


class TestConvert(unittest.TestCase):
    def test_same_currency(self):
        self.assertEqual(convert(1234, "EUR", "EUR", []), 1234.0)
        self.assertIsInstance(convert(1234, "EUR", "EUR", None), float)

    def test_base_then_currency_pair_divides(self):
        self.assertAlmostEqual(convert(1100, "USD", "EUR", FX_RATES), 1000.0)

    def test_currency_then_base_pair_multiplies(self):
        self.assertAlmostEqual(convert(1600, "GBP", "EUR", FX_RATES), 2000.0)

    def test_missing_rate(self):
        self.assertIsNone(convert(100, "JPY", "EUR", FX_RATES))
        self.assertIsNone(convert(100, "USD", "EUR", []))
        self.assertIsNone(convert(100, "USD", "EUR", None))

    def test_other_base(self):
        self.assertAlmostEqual(convert(1000, "EUR", "USD", FX_RATES), 1100.0)
        self.assertIsNone(convert(1000, "GBP", "USD", FX_RATES))   # no cross rate is ever derived

    def test_ambiguous_quotes_blocked(self):
        for extra in (dict(FX_RATES[0], pair="USDEUR", rate=2.0), dict(FX_RATES[0], rate=1.2)):
            with self.subTest(extra=extra):
                with self.assertRaisesRegex(ValueError, "en double : EUR/USD"):
                    convert(100, "USD", "EUR", FX_RATES + [extra])

    def test_invalid_rate_for_the_pair_blocked(self):
        for rate in (0, -1.1, "1.10", True, None):
            with self.subTest(rate=rate):
                with self.assertRaisesRegex(ValueError, "taux"):
                    convert(100, "USD", "EUR", rated(rate=rate))
        self.assertEqual(convert(100, "EUR", "EUR", rated(rate=0)), 100.0)   # base currency: no rate used


class TestExposures(unittest.TestCase):
    def test_converted_breakdowns(self):
        out = exposures(portfolio(), FX_RATES)
        self.assertTrue(out["converted"])
        self.assertEqual(out["base_currency"], "EUR")
        self.assertEqual(out["nav"], 10000.0)
        self.assertEqual(out["by_currency"], {"EUR": 55.0, "USD": 20.0, "GBP": 20.0})
        self.assertEqual(out["by_sector"], {"Technologie": 30.0, "Non renseigné": 25.0,
                                            "Énergie": 20.0, "Souverain": 20.0})
        self.assertEqual(out["by_asset_class"], {"Actions": 50.0, "Obligations": 45.0})
        self.assertEqual(out["unconverted"], [])
        self.assertEqual(out["warnings"], [])

    def test_breakdowns_sorted_by_weight(self):
        out = exposures(portfolio(), FX_RATES)
        self.assertEqual(list(out["by_currency"]), ["EUR", "GBP", "USD"])
        self.assertEqual(list(out["by_sector"]), ["Technologie", "Non renseigné", "Énergie", "Souverain"])

    def test_top5_and_hhi(self):
        out = exposures(portfolio(), FX_RATES)
        self.assertEqual(out["top5"], [("FICT-EQ1", 30.0), ("FICT-BD1", 25.0),
                                       ("FICT-BD2", 20.0), ("FICT-EQ2", 20.0)])
        self.assertEqual(out["hhi"], 0.2325)                 # 0,3² + 0,25² + 0,2² + 0,2²

    def test_top5_keeps_five_largest_lines(self):
        positions = [{"ticker": "FICT-" + str(n), "quantity": 1, "market_value": 100 * n, "currency": "EUR"}
                     for n in range(1, 8)]                   # 100 … 700, total 2 800
        out = exposures(portfolio(positions, nav=2800, cash=0), [])
        self.assertEqual([t for t, _ in out["top5"]], ["FICT-7", "FICT-6", "FICT-5", "FICT-4", "FICT-3"])
        self.assertEqual(out["top5"][0], ("FICT-7", 25.0))

    def test_hhi_single_line_and_equal_lines(self):
        single = [{"ticker": "FICT-ONE", "quantity": 1, "market_value": 1000, "currency": "EUR"}]
        self.assertEqual(exposures(portfolio(single, nav=1000, cash=0), [])["hhi"], 1.0)
        equal = [dict(single[0], ticker="FICT-" + str(n), market_value=250) for n in range(4)]
        self.assertEqual(exposures(portfolio(equal, nav=1000, cash=0), [])["hhi"], 0.25)

    def test_same_ticker_lines_are_one_line(self):
        lines = [{"ticker": "FICT-DUP", "quantity": 1, "market_value": 500, "currency": "EUR"},
                 {"ticker": "FICT-DUP", "quantity": 1, "market_value": 500, "currency": "EUR"}]
        out = exposures(portfolio(lines, nav=1000, cash=0), [])
        self.assertEqual(out["top5"], [("FICT-DUP", 100.0)])
        self.assertEqual(out["hhi"], 1.0)

    def test_rate_sensitivity(self):
        self.assertEqual(exposures(portfolio(), FX_RATES)["rate_sensitivity"], 2.6)   # 0,25×4 + 0,2×8

    def test_rate_sensitivity_needs_every_bond_duration(self):
        positions = copy.deepcopy(POSITIONS)
        del positions[3]["duration"]
        out = exposures(portfolio(positions), FX_RATES)
        self.assertIsNone(out["rate_sensitivity"])
        self.assertTrue(any("duration absente" in w and "FICT-BD2" in w for w in out["warnings"]))

    def test_rate_sensitivity_without_bonds(self):
        out = exposures(portfolio(POSITIONS[:2], nav=5500), FX_RATES)     # 3 000 + 2 000 + 500 of cash
        self.assertIsNone(out["rate_sensitivity"])
        self.assertEqual(out["warnings"], [])

    def test_bond_classes_recognised_by_their_wording(self):
        lines = [line("FICT-EQ1", 2500, asset_class="Actions"),
                 line("FICT-BD1", 2500, asset_class="Obligations", duration=4),
                 line("FICT-BD3", 4000, asset_class="Obligations souveraines"),
                 line("FICT-BD4", 1000, asset_class="ETF obligataire")]
        out = exposures(portfolio(lines, cash=0), [])
        self.assertIsNone(out["rate_sensitivity"])
        self.assertEqual(out["warnings"],
                         ["Sensibilité aux taux non calculée : duration absente (FICT-BD3, FICT-BD4)"])

    def test_bond_wording_in_french_and_english(self):
        for label in ("Bond ETF", "US Treasuries", "Fixed income", "Revenus fixes", "Obligations convertibles",
                      "OBLIGATAIRE", "Gilts"):
            with self.subTest(label=label):
                lines = [line("FICT-BD1", 500, asset_class="Obligations", duration=4),
                         line("FICT-BDX", 500, asset_class=label)]
                out = exposures(portfolio(lines, nav=1000, cash=0), [])
                self.assertIsNone(out["rate_sensitivity"])
                self.assertEqual(out["warnings"],
                                 ["Sensibilité aux taux non calculée : duration absente (FICT-BDX)"])

    def test_unidentified_classes_limit_the_sensitivity(self):
        lines = [line("FICT-EQ1", 3000, asset_class="Actions"),
                 line("FICT-BD1", 2500, asset_class="Obligations", duration=4),
                 line("FICT-MX", 2000, asset_class="Fonds diversifié"),
                 line("FICT-NC", 2000)]
        out = exposures(portfolio(lines), [])
        self.assertEqual(out["rate_sensitivity"], 1.0)                    # 0,25 × 4
        expected = ("Sensibilité aux taux limitée aux lignes identifiées comme obligataires : "
                    "classe d'actifs absente ou non reconnue (FICT-MX, FICT-NC)")
        self.assertEqual(out["warnings"], [expected])
        self.assertIsNone(find_advice(expected))

    def test_known_non_bond_classes_need_no_warning(self):
        labels = ("Actions", "Equity", "Liquidités", "Monétaire", "Matières premières", "Immobilier", "Or",
                  "Crypto-actifs", "Devises")
        lines = [line("FICT-" + str(n), 100, asset_class=label) for n, label in enumerate(labels)]
        out = exposures(portfolio(lines, nav=100 * len(labels), cash=0), [])
        self.assertIsNone(out["rate_sensitivity"])
        self.assertEqual(out["warnings"], [])

    def test_text_tickers_are_distinct_lines(self):
        lines = [line("7203", 500), line("6758", 500)]
        out = exposures(portfolio(lines, nav=1000, cash=0), [])
        self.assertEqual(out["top5"], [("6758", 50.0), ("7203", 50.0)])
        self.assertEqual(out["hhi"], 0.5)

    def test_invalid_tickers_never_merge(self):
        for lines in ([line(7203, 500), line(6758, 500)], [line(None, 500), line(None, 500)],
                      [line("", 500), line("FICT-A", 500)]):
            with self.subTest(lines=lines):
                with self.assertRaisesRegex(ValueError, "position 1 : ticker obligatoire"):
                    exposures(portfolio(lines, nav=1000, cash=0), [])

    def test_positions_are_checked(self):
        for change, pattern in (({"market_value": "500"}, "market_value"), ({"currency": "eur"}, "devise"),
                                ({"duration": -1}, "duration")):
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError, pattern):
                    exposures(portfolio([line("FICT-A", 500, **change)], nav=500, cash=0), [])

    def test_rates_are_checked_before_use(self):
        cases = [
            (FX_RATES + [dict(FX_RATES[0], pair="USDEUR", rate=2.0)], "en double"),
            (rated(pair="EUR/USD"), "paire"),
            (rated(rate=0), "taux"),
            ([{k: v for k, v in FX_RATES[0].items() if k != "source_id"}, FX_RATES[1]], "source"),
            (rated(asof="2026-11-13"), "heure"),
            ({"pair": "EURUSD"}, "liste"),
        ]
        for rates, pattern in cases:
            with self.subTest(rates=rates):
                with self.assertRaisesRegex(ValueError, pattern):
                    exposures(portfolio(), rates)

    def test_rates_checked_against_the_edition_when_given(self):
        context = {"cutoff": CUTOFF, "sources": SOURCES, "cfg": load_config()}
        cases = [
            (portfolio(), rated(asof="2027-01-01T00:00:00+01:00"), "taux observé après le cutoff"),
            (portfolio(), rated(source_id="NOPE"), "source"),
            (portfolio(), rated(asof="2019-01-02T16:00:00+01:00"), "taux de change trop ancien"),
            (portfolio(asof="2026-11-10T07:00:00+01:00"), FX_RATES, "relevé de portefeuille trop ancien"),
        ]
        for p, rates, pattern in cases:
            with self.subTest(pattern=pattern):
                with self.assertRaisesRegex(ValueError, pattern):
                    exposures(p, rates, **context)
        self.assertEqual(exposures(portfolio(), FX_RATES, **context), exposures(portfolio(), FX_RATES))

    def test_inaccessible_ignores_fx_rates(self):
        out = exposures({"status": "inaccessible"}, [{"pair": "EUR/USD", "value": 1.1}], cutoff=CUTOFF)
        self.assertFalse(out["converted"])

    def test_without_rates_weights_only_convertible_lines(self):
        out = exposures(portfolio(), [])
        self.assertFalse(out["converted"])
        self.assertEqual(out["unconverted"], ["FICT-EQ2", "FICT-BD2"])
        self.assertEqual(out["by_currency"], {"EUR": 55.0})
        self.assertEqual(out["by_asset_class"], {"Actions": 30.0, "Obligations": 25.0})
        self.assertEqual(out["top5"], [("FICT-EQ1", 30.0), ("FICT-BD1", 25.0)])
        self.assertEqual(out["hhi"], 0.1525)
        self.assertIsNone(out["rate_sensitivity"])           # a bond line has no weight
        conversions = [w for w in out["warnings"] if "conversion impossible : poids non calculés" in w]
        self.assertEqual(len(conversions), 2)
        self.assertTrue(any("non convertie" in w and "FICT-BD2" in w for w in out["warnings"]))
        for warning in out["warnings"]:
            self.assertIsNone(find_advice(warning))

    def test_nothing_convertible(self):
        line = [{"ticker": "FICT-JP", "quantity": 1, "market_value": 100, "currency": "JPY"}]
        out = exposures(portfolio(line), FX_RATES)
        self.assertFalse(out["converted"])
        self.assertEqual((out["by_currency"], out["top5"], out["hhi"]), ({}, [], None))

    def test_inaccessible(self):
        out = exposures({"status": "inaccessible"}, FX_RATES)
        self.assertFalse(out["converted"])
        self.assertIsNone(out["nav"])
        self.assertEqual((out["by_currency"], out["by_sector"], out["by_asset_class"]), ({}, {}, {}))
        self.assertEqual((out["top5"], out["hhi"], out["rate_sensitivity"]), ([], None, None))
        self.assertIsNone(out["reconciliation"])
        self.assertIn("non accessible", out["warnings"][0])

    def test_verified_needs_base_currency_and_positive_nav(self):
        with self.assertRaisesRegex(ValueError, "base_currency"):
            exposures(portfolio(base_currency=None), FX_RATES)
        with self.assertRaisesRegex(ValueError, "NAV"):
            exposures(portfolio(nav=0), FX_RATES)


class TestReconciliation(unittest.TestCase):
    def test_converted_positions_and_cash_match_the_nav(self):
        out = exposures(portfolio(), FX_RATES)                  # 3 000 + 2 000 + 2 500 + 2 000 + 500
        self.assertEqual(out["reconciliation"], 0.0)
        self.assertEqual(out["warnings"], [])

    def test_engine_figure_adds_currencies(self):
        # engine.portfolio_analysis (0.1/0.2 contract) adds 2 200 USD and 1 600 GBP as if they were euros.
        self.assertEqual(portfolio_analysis(portfolio())["reconciliation_difference"], 200.0)
        self.assertEqual(exposures(portfolio(), FX_RATES)["reconciliation"], 0.0)

    def test_gap_beyond_tolerance_warns(self):
        out = exposures(portfolio(nav=11000), FX_RATES)
        self.assertEqual(out["reconciliation"], 1000.0)
        gaps = [w for w in out["warnings"] if w.startswith("Écart NAV / positions converties + liquidités : ")]
        self.assertEqual(len(gaps), 1)
        self.assertIn("EUR", gaps[0])
        self.assertIsNone(find_advice(gaps[0]))

    def test_gap_within_tolerance(self):
        out = exposures(portfolio(nav=10005), FX_RATES)         # tolerance max(1, NAV / 1 000) = 10,005
        self.assertEqual(out["reconciliation"], 5.0)
        self.assertEqual(out["warnings"], [])

    def test_without_cash_field(self):
        p = portfolio(nav=9500)
        del p["cash"]
        self.assertEqual(exposures(p, FX_RATES)["reconciliation"], 0.0)

    def test_not_computed_when_a_line_has_no_rate(self):
        out = exposures(portfolio(), FX_RATES[:1])
        self.assertIsNone(out["reconciliation"])
        self.assertIn("Rapprochement NAV / positions + liquidités non calculé : lignes non converties (FICT-BD2)",
                      out["warnings"])

    def test_cash_must_be_a_number(self):
        for cash in ("500", True, float("inf")):
            with self.subTest(cash=cash):
                with self.assertRaisesRegex(ValueError, "cash"):
                    exposures(portfolio(cash=cash), FX_RATES)


class TestScenarioLinks(unittest.TestCase):
    def test_links_by_ticker_sector_asset_class_and_currency(self):
        links = scenario_links(portfolio(), RISKS)
        expected = [
            {"ticker": "FICT-EQ1", "risk": "Risque fictif B", "scenario": "favorable", "matched": "fict-eq1"},
            {"ticker": "FICT-EQ2", "risk": "Risque fictif A", "scenario": "central", "matched": "usd"},
            {"ticker": "FICT-EQ2", "risk": "Risque fictif B", "scenario": "favorable", "matched": "energie"},
            {"ticker": "FICT-BD1", "risk": "Risque fictif A", "scenario": "adverse", "matched": "OBLIGATIONS"},
            {"ticker": "FICT-BD2", "risk": "Risque fictif A", "scenario": "adverse", "matched": "OBLIGATIONS"},
        ]
        self.assertEqual(links, expected)

    def test_one_link_when_several_fields_match_the_same_asset(self):
        line = [{"ticker": "FICT-X", "quantity": 1, "market_value": 1, "currency": "EUR",
                 "sector": "Obligations", "asset_class": "obligations"}]
        self.assertEqual(len(scenario_links(portfolio(line), RISKS)), 1)

    def test_repeated_asset_gives_one_link(self):
        risks = [{"title": "Risque fictif D", "scenarios": {"central": scenario("EUR", "eur", "EUR")}}]
        links = scenario_links(portfolio(POSITIONS[:1]), risks)
        self.assertEqual([link["matched"] for link in links], ["EUR", "eur"])

    def test_no_partial_match(self):
        line = [{"ticker": "FICT-ORX", "quantity": 1, "market_value": 1, "currency": "EUR"}]
        self.assertEqual(scenario_links(portfolio(line), RISKS), [])

    def test_risks_without_scenarios(self):
        self.assertEqual(scenario_links(portfolio(), RISKS[2:]), [])
        self.assertEqual(scenario_links(portfolio(), []), [])

    def test_inaccessible(self):
        self.assertEqual(scenario_links({"status": "inaccessible"}, RISKS), [])

    def test_positions_need_a_text_ticker(self):
        for ticker in (None, 7203):
            with self.subTest(ticker=ticker):
                with self.assertRaisesRegex(ValueError, "ticker obligatoire"):
                    scenario_links(portfolio([line(ticker, 1)]), RISKS)

    def test_untitled_risk_is_numbered(self):
        risks = [{"scenarios": {"central": scenario("EUR")}}]
        links = scenario_links(portfolio(POSITIONS[:1]), risks)
        self.assertEqual(links, [{"ticker": "FICT-EQ1", "risk": "Risque 1", "scenario": "central", "matched": "EUR"}])


if __name__ == "__main__":
    unittest.main()
