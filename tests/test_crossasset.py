"""Cross-asset analysis of schema 0.3. Every figure, date, title and source here is fictitious."""
import copy
import os
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

from market_intelligence import config, crossasset as ca, history
from market_intelligence.config import deep_merge, instrument_spec, load_config
from market_intelligence.engine import parse_time
from market_intelligence.fmt import MINUS, NB

from tests.helpers import DEMO_V3

CFG = None
CUTOFF = parse_time(DEMO_V3["edition"]["asof"])
SOURCES = {s["id"]: s for s in DEMO_V3["sources"]}
ASOF = "2026-11-13T16:00:00-05:00"


def setUpModule():
    global CFG
    with mock.patch.dict(os.environ):
        os.environ.pop(config.ENV_VAR, None)
        CFG = load_config()


def vix(**extra):
    """A valued, fictitious VIX observation that passes every 0.3 rule without warning."""
    item = {"instrument": "VIX", "value": 15.5, "unit": "", "data_type": "close", "asof_precision": "convention",
            "asof": "2026-11-13T16:15:00-05:00", "change_value": 0.52, "change_unit": "pts",
            "change_origin": "published", "verification": {"status": "single_source", "checks": []},
            "extract": "EXEMPLE FICTIF : VIX 15,50", "source_id": "DEMO-AGG", "status": "close"}
    item.update(extra)
    return item


def book(changes, asof=ASOF):
    """{code: valued observation} with the given daily changes (None: value without change)."""
    out = {}
    for code, change in changes.items():
        unit = instrument_spec(code, CFG)["change_unit"]
        out[code] = {"instrument": code, "value": 1.0, "change_value": change,
                     "change_unit": None if change is None else unit, "asof": asof}
    return out


def level(code, value, asof=ASOF):
    return {"instrument": code, "value": value, "change_value": None, "asof": asof}


def levels(*items):
    return {item["instrument"]: item for item in items}


def with_cfg(override):
    return deep_merge(CFG, override)


class TestCheckMarketsExt(unittest.TestCase):
    def check(self, *items):
        return ca.check_markets_ext({"markets_ext": list(items)}, SOURCES, CUTOFF, CFG)

    def assertInvalid(self, pattern, *items):
        with self.assertRaisesRegex(ValueError, pattern):
            self.check(*items)

    def test_absent_or_empty(self):
        self.assertEqual(ca.check_markets_ext({}, SOURCES, CUTOFF, CFG), [])
        self.assertEqual(ca.check_markets_ext({"markets_ext": None}, SOURCES, CUTOFF, CFG), [])
        self.assertEqual(self.check(), [])

    def test_valid(self):
        dax = {"instrument": "DAX", "value": None, "status": "unavailable", "change_value": None}
        self.assertEqual(self.check(vix(), dax), [])

    def test_not_a_list(self):
        with self.assertRaisesRegex(ValueError, "^markets_ext : liste attendue$"):
            ca.check_markets_ext({"markets_ext": {"VIX": vix()}}, SOURCES, CUTOFF, CFG)

    def test_instrument_required(self):
        self.assertInvalid("^markets_ext, entrée 2 : instrument absent$", vix(), {"value": 1.0})
        self.assertInvalid("^markets_ext, entrée 1 : instrument absent$", "VIX")
        self.assertInvalid("^markets_ext, entrée 1 : instrument absent$", vix(instrument=" "))

    def test_instrument_known_in_extended_configuration(self):
        self.assertInvalid("^markets_ext : instrument inconnu de la configuration : Bitcoin fictif$",
                           vix(instrument="Bitcoin fictif"))
        self.assertInvalid("^markets_ext : instrument inconnu de la configuration : Bitcoin fictif$",
                           {"instrument": "Bitcoin fictif", "value": None, "status": "unavailable"})

    def test_core_instruments_refused(self):
        self.assertInvalid("^markets_ext : S&P 500 figure déjà dans le tableau des marchés \\(markets\\)$",
                           vix(instrument="S&P 500"))
        self.assertInvalid("^markets_ext : WTI figure déjà", {"instrument": "WTI", "value": None,
                                                              "status": "unavailable"})

    def test_duplicates_refused(self):
        self.assertInvalid("^markets_ext : instrument en double : VIX$", vix(), vix())

    def test_null_value_is_unavailable_without_change(self):
        self.assertInvalid("^markets_ext DAX : valeur absente : statut unavailable obligatoire$",
                           {"instrument": "DAX", "value": None})
        self.assertInvalid("^markets_ext DAX : variation sans valeur$",
                           {"instrument": "DAX", "value": None, "status": "unavailable", "change_value": 0.3})

    def test_value_numeric(self):
        self.assertInvalid("^markets_ext VIX : cotation non numérique$", vix(value="15,5"))
        self.assertInvalid("^markets_ext VIX : cotation non numérique$", vix(value=True))

    def test_value_with_unavailable_status(self):
        self.assertInvalid("^markets_ext VIX : valeur avec statut unavailable$", vix(status="unavailable"))

    def test_source_known(self):
        self.assertInvalid("^markets_ext VIX : source inconnue \\(NOPE\\)$", vix(source_id="NOPE"))
        self.assertInvalid("^markets_ext VIX : source inconnue \\(None\\)$", vix(source_id=None))

    def test_observation_time(self):
        self.assertInvalid("^markets_ext VIX : heure d'observation \\(asof\\) absente$", vix(asof=None))
        self.assertInvalid("^markets_ext VIX : observation après cutoff$", vix(asof="2026-11-16T08:30:00+01:00"))
        self.assertEqual(self.check(vix(asof="2026-11-16T08:00:00+01:00", collected_at="2026-11-16T08:00:00+01:00")),
                         [])

    def test_change_unit_follows_configuration(self):
        self.assertInvalid("^markets_ext VIX : unité de variation invalide \\(pts attendu\\)$", vix(change_unit="%"))
        self.assertInvalid("^markets_ext UST 30Y : unité de variation invalide \\(pb attendu\\)$",
                           vix(instrument="UST 30Y", value=4.5, change_value=3, change_unit="%",
                               extract="EXEMPLE FICTIF : 30 ans 4,50 %"))
        self.assertEqual(self.check(vix(change_value=None, change_unit=None)), [])

    def test_provenance_rules_delegated(self):
        self.assertInvalid("^markets_ext VIX : donnée non vérifiée présentée comme confirmée$",
                           vix(verification={"status": "confirmed", "checks": []}))
        self.assertInvalid("^markets_ext VIX : type de donnée \\(data_type\\) absent ou inconnu$",
                           vix(data_type="guess"))
        self.assertInvalid("^markets_ext VIX : recommandation interdite \\(notes\\) : acheter$",
                           vix(notes="EXEMPLE FICTIF : il faut acheter la volatilité"))

    def test_warnings_delegated(self):
        old = vix(asof="2026-11-12T16:15:00-05:00", extract=None)
        self.assertEqual(self.check(old), ["markets_ext VIX : extrait de la source absent (extract)",
                                           "markets_ext VIX : donnée ancienne (82 h, seuil 72 h)"])


class TestAllMarketsAndSigns(unittest.TestCase):
    def test_all_markets(self):
        report = {"markets": [level("S&P 500", 1.0)], "markets_ext": [vix()]}
        merged = ca.all_markets(report)
        self.assertEqual(list(merged), ["S&P 500", "VIX"])
        self.assertIs(merged["VIX"], report["markets_ext"][0])
        self.assertEqual(list(ca.all_markets({"markets": [level("Gold", 2.0)]})), ["Gold"])
        self.assertEqual(len(ca.all_markets(DEMO_V3)), 12)

    def test_signs_use_threshold_of_each_instrument(self):
        signs = ca.signs(book({"S&P 500": 0.65, "CAC 40": -0.07, "UST 2Y": 5, "Bund 10Y": -3,
                               "Gold": None, "VIX": 0.52, "US HY OAS": -4}), CFG)
        self.assertEqual(signs, {"S&P 500": 1, "CAC 40": 0, "UST 2Y": 1, "Bund 10Y": -1,
                                 "Gold": None, "VIX": 1, "US HY OAS": 0})

    def test_signs_decided_on_displayed_change(self):
        # 0,245 % is displayed 0,25 % and 1,5 pb is displayed 2 pb: both reach their threshold.
        self.assertEqual(ca.signs(book({"S&P 500": 0.245, "UST 2Y": 1.5, "Bund 2Y": -1.49}), CFG),
                         {"S&P 500": 1, "UST 2Y": 1, "Bund 2Y": 0})

    def test_signs_without_value_or_unknown_instrument(self):
        items = {"WTI": {"instrument": "WTI", "value": None, "change_value": None},
                 "Bitcoin fictif": {"instrument": "Bitcoin fictif", "value": 1.0, "change_value": 3.0,
                                    "change_unit": "%"}}
        self.assertEqual(ca.signs(items, CFG), {"WTI": None, "Bitcoin fictif": None})


class TestDerived(unittest.TestCase):
    def test_us_slope_in_basis_points(self):
        out = ca.derived(levels(level("UST 10Y", 3.2), level("UST 2Y", 3.0)), CFG)
        self.assertEqual(out, [{"code": "US 2s10s", "label": "Pente US 2-10 ans", "value": 20.0, "unit": "pb",
                                "inputs": ["UST 10Y", "UST 2Y"], "gap_hours": 0.0, "aligned": True,
                                "text": "calculé : Treasury 10 ans " + MINUS + " Treasury 2 ans"}])

    def test_rounding_is_exact_and_half_up(self):
        self.assertEqual(ca.derived(levels(level("UST 10Y", 4.27), level("UST 2Y", 4.13)), CFG)[0]["value"], 14.0)
        self.assertEqual(ca.derived(levels(level("UST 10Y", 3.205), level("UST 2Y", 3.0)), CFG)[0]["value"], 21.0)
        inverted = ca.derived(levels(level("Bund 10Y", 2.2), level("Bund 2Y", 2.3)), CFG)[0]
        self.assertEqual((inverted["code"], inverted["value"]), ("DE 2s10s", -10.0))
        flat = ca.derived(levels(level("Bund 10Y", 2.196), level("Bund 2Y", 2.2)), CFG)[0]["value"]
        self.assertEqual(str(flat), "0.0")      # -0,4 pb rounds to 0, never to -0

    def test_only_when_both_values_exist(self):
        self.assertEqual(ca.derived(levels(level("UST 10Y", 3.2)), CFG), [])
        self.assertEqual(ca.derived(levels(level("UST 10Y", 3.2), dict(level("UST 2Y", 3.0), value=None)), CFG), [])
        with_30y = ca.derived(levels(level("UST 10Y", 3.2), level("UST 2Y", 3.0), level("UST 30Y", 3.45)), CFG)
        self.assertEqual([d["code"] for d in with_30y], ["US 2s10s", "US 10s30s"])
        self.assertEqual(with_30y[1]["value"], 25.0)
        self.assertEqual(with_30y[1]["text"], "calculé : Treasury 30 ans " + MINUS + " Treasury 10 ans")

    def test_configuration_order(self):
        out = ca.derived(ca.all_markets(DEMO_V3), CFG)
        self.assertEqual([(d["code"], d["value"], d["aligned"]) for d in out],
                         [("US 2s10s", 20.0, True), ("DE 2s10s", 20.0, True),
                          ("US-DE 2Y", 100.0, True), ("US-DE 10Y", 100.0, True)])

    def test_observation_gap(self):
        near = ca.derived(levels(level("UST 10Y", 3.2), level("Bund 10Y", 2.2, "2026-11-13T17:30:00+01:00")), CFG)[0]
        self.assertEqual((near["gap_hours"], near["aligned"]), (4.5, True))
        self.assertNotIn("écart", near["text"])
        far = ca.derived(levels(level("UST 10Y", 3.2), level("Bund 10Y", 2.2, "2026-11-13T09:00:00+01:00")), CFG)[0]
        self.assertEqual((far["code"], far["gap_hours"], far["aligned"]), ("US-DE 10Y", 13.0, False))
        self.assertEqual(far["text"], "calculé : Treasury 10 ans " + MINUS + " Bund 10 ans ; observations non "
                         "simultanées (13,0" + NB + "h d'écart)")
        edge = ca.derived(levels(level("UST 10Y", 3.2), level("Bund 10Y", 2.2, "2026-11-13T16:00:00+01:00")), CFG)[0]
        self.assertEqual((edge["gap_hours"], edge["aligned"]), (6.0, True))

    def test_same_unit_spread(self):
        cfg = with_cfg({"derived": [{"code": "HY-IG", "label": "Écart HY - IG fictif", "minuend": "US HY OAS",
                                     "subtrahend": "US IG OAS", "unit": "pb"}]})
        out = ca.derived(levels(level("US HY OAS", 350), level("US IG OAS", 100)), cfg)
        self.assertEqual((out[0]["value"], out[0]["unit"]), (250.0, "pb"))

    def test_configuration_errors(self):
        mixed = with_cfg({"derived": [{"code": "X", "label": "X", "minuend": "S&P 500", "subtrahend": "UST 2Y",
                                       "unit": "pb"}]})
        with self.assertRaisesRegex(ValueError, "^Écart calculé X : unités incompatibles \\(sans unité et %\\)$"):
            ca.derived(levels(level("S&P 500", 1000), level("UST 2Y", 3.0)), mixed)
        unknown = with_cfg({"derived": [{"code": "Y", "label": "Y", "minuend": "Bitcoin fictif",
                                         "subtrahend": "UST 2Y", "unit": "pb"}]})
        with self.assertRaisesRegex(ValueError, "^Écart calculé Y : instrument inconnu de la configuration : "
                                                "Bitcoin fictif$"):
            ca.derived(levels(level("Bitcoin fictif", 1.0), level("UST 2Y", 3.0)), unknown)
        wrong_unit = with_cfg({"derived": [{"code": "Z", "label": "Z", "minuend": "UST 10Y", "subtrahend": "UST 2Y",
                                            "unit": "%"}]})
        with self.assertRaisesRegex(ValueError, "^Écart calculé Z : unité configurée % différente de l'unité "
                                                "calculée pb$"):
            ca.derived(levels(level("UST 10Y", 3.2), level("UST 2Y", 3.0)), wrong_unit)


class TestRegime(unittest.TestCase):
    CITED = ["S&P 500", "Nasdaq 100", "VIX", "US HY OAS", "Gold", "UST 10Y"]

    def test_risk_appetite(self):
        r = ca.regime(book({"S&P 500": 0.5, "Nasdaq 100": 0.8, "VIX": -0.6, "US HY OAS": -6, "Gold": 0.1,
                            "UST 10Y": -1}), CFG)
        self.assertEqual(r, {"label": "Appétit pour le risque",
                             "rule": "toutes : S&P 500 en hausse, Nasdaq 100 en hausse ; aucune : VIX en hausse, "
                                     "Crédit HY US (écart) en hausse",
                             "inputs": {"S&P 500": 1, "Nasdaq 100": 1, "VIX": -1, "US HY OAS": -1, "Gold": 0,
                                        "UST 10Y": 0},
                             "known": 6, "note": "Règle descriptive appliquée aux variations affichées, non prédictive."})
        self.assertEqual(list(r["inputs"]), self.CITED)

    def test_none_condition_violated_gives_default(self):
        r = ca.regime(book({"S&P 500": 0.5, "Nasdaq 100": 0.8, "VIX": 0.6, "US HY OAS": -6}), CFG)
        self.assertEqual((r["label"], r["rule"]), ("Mixte", "aucune règle vérifiée : libellé par défaut"))

    def test_risk_aversion_needs_one_any_condition(self):
        r = ca.regime(book({"S&P 500": -0.5, "Nasdaq 100": -0.9, "Gold": 0.4}), CFG)
        self.assertEqual((r["label"], r["known"]), ("Aversion au risque", 3))
        self.assertEqual(r["rule"], "toutes : S&P 500 en baisse ; au moins une : VIX en hausse, Crédit HY US (écart) "
                                    "en hausse, Or en hausse, Treasury 10 ans en baisse")
        r = ca.regime(book({"S&P 500": -0.5, "Nasdaq 100": -0.9, "Gold": -0.4, "UST 10Y": 3}), CFG)
        self.assertEqual(r["label"], "Mixte")

    def test_unknown_sign_does_not_violate_none(self):
        r = ca.regime(book({"S&P 500": 0.5, "Nasdaq 100": 0.8, "Gold": 0.0}), CFG)
        self.assertEqual((r["label"], r["known"]), ("Appétit pour le risque", 3))
        self.assertEqual((r["inputs"]["VIX"], r["inputs"]["US HY OAS"]), (None, None))

    def test_unknown_sign_is_false_for_all_and_any(self):
        cfg = with_cfg({"regime": {"min_inputs": 1, "rules": [
            {"label": "Test fictif A", "all": [["VIX", 1], ["S&P 500", 1]]},
            {"label": "Test fictif B", "all": [["S&P 500", 1]], "any": [["VIX", 1]]}]}})
        r = ca.regime(book({"S&P 500": 0.5}), cfg)
        self.assertEqual((r["label"], r["known"]), ("Mixte", 1))
        r = ca.regime(book({"S&P 500": 0.5, "VIX": 0.7}), cfg)
        self.assertEqual(r["label"], "Test fictif A")

    def test_undetermined_below_min_inputs(self):
        r = ca.regime(book({"S&P 500": 0.5, "Nasdaq 100": 0.8, "CAC 40": 1.0}), CFG)
        self.assertEqual((r["label"], r["rule"], r["known"]),
                         ("Indéterminé", "moins de 3 entrées disponibles (n = 2)", 2))
        self.assertEqual(ca.regime({}, CFG)["label"], "Indéterminé")

    def test_demo(self):
        r = ca.regime(ca.all_markets(DEMO_V3), CFG)
        self.assertEqual((r["label"], r["known"]), ("Appétit pour le risque", 3))

    def test_malformed_condition(self):
        cfg = with_cfg({"regime": {"rules": [{"label": "Cassée", "all": [["S&P 500", 2]]}]}})
        with self.assertRaisesRegex(ValueError, "^Configuration invalide : condition de régime attendue "
                                                "\\[instrument, signe\\] : "):
            ca.regime(book({"S&P 500": 0.5}), cfg)


class TestCorrelation(unittest.TestCase):
    def test_values(self):
        self.assertAlmostEqual(ca.correlation([1, 2, 3], [2, 4, 6]), 1.0)
        self.assertAlmostEqual(ca.correlation([1, 2, 3], [6, 4, 2]), -1.0)
        self.assertAlmostEqual(ca.correlation([1, 2, 3, 4], [1, 3, 2, 4]), 0.8)

    def test_zero_variance(self):
        self.assertIsNone(ca.correlation([0.1, 0.1, 0.1], [1, 2, 3]))
        self.assertIsNone(ca.correlation([1, 2, 3], [5, 5, 5]))

    def test_preconditions(self):
        with self.assertRaisesRegex(ValueError, "^Corrélation : séries de longueurs différentes$"):
            ca.correlation([1, 2, 3], [1, 2])
        with self.assertRaisesRegex(ValueError, "^Corrélation : au moins 3 points nécessaires$"):
            ca.correlation([1, 2], [2, 1])
        for bad in (float("nan"), float("inf"), True, "2"):
            with self.assertRaisesRegex(ValueError, "^Corrélation : valeur non numérique ou non finie$"):
                ca.correlation([1, bad, 3], [1, 2, 3])

    def test_floating_point_noise_is_zero_variance(self):
        # +10 % each day: the float returns differ only by rounding noise (about 1e-16).
        closes = [100, 110, 121, 133.1, 146.41, 161.051]
        noisy = [b / a - 1 for a, b in zip(closes, closes[1:])]
        self.assertGreater(max(noisy), min(noisy))
        self.assertIsNone(ca.correlation(noisy, [1, 2, 3, 4, 5]))
        self.assertIsNone(ca.correlation([1, 2, 3, 4, 5], noisy))

    def test_tiny_and_huge_values(self):
        self.assertAlmostEqual(ca.correlation([1e-300, 1e-300, 2e-300], [1, 2, 3]), 0.8660254037844387)
        self.assertAlmostEqual(ca.correlation([1e308, -1e308, 1e308], [1, -1, 1]), 1.0)
        self.assertIsNone(ca.correlation([0, 0, 0], [1, 2, 3]))


def days(n, start=date(2026, 9, 1)):
    return [start + timedelta(days=k) for k in range(n)]


def walk(start, steps):
    """Levels starting at ``start`` and moving by each of ``steps``."""
    out = [start]
    for step in steps:
        out.append(out[-1] + step)
    return out


def row(day, close, **extra):
    """A history row as ``history.load`` returns it (ISO date, float close, break flag)."""
    return dict({"date": day.isoformat(), "close": float(close), "break": None}, **extra)


PAIR = {"history": {"min_points": {"correlation": 3}},
        "comovements": [{"name": "Test fictif", "expected": {"UST 2Y": 1, "Bund 2Y": 1}}]}


class TestComovements(unittest.TestCase):
    def find(self, out, name):
        return next(c for c in out if c["name"] == name)

    def test_match(self):
        base = {"UST 2Y": 5, "EUR/USD": -0.58}
        cases = [({**base, "Gold": -0.5}, "oui"), ({**base, "Gold": None}, "partiel"),
                 ({"UST 2Y": -5, "EUR/USD": -0.58, "Gold": 0.5}, "partiel"),
                 ({"UST 2Y": -5, "EUR/USD": 0.58, "Gold": 0.5}, "non"),
                 ({"UST 2Y": 0, "EUR/USD": 0.0}, "non"),
                 ({"UST 2Y": 5}, "indéterminé"), ({}, "indéterminé")]
        for changes, expected in cases:
            out = self.find(ca.comovements(book(changes), CFG), "Révision monétaire restrictive")
            self.assertEqual(out["match"], expected, msg=str(changes))

    def test_block(self):
        out = ca.comovements(book({"UST 2Y": 5, "EUR/USD": -0.58}), CFG)
        self.assertEqual([c["name"] for c in out], ["Révision monétaire restrictive", "Fuite vers la qualité",
                                                    "Reflation"])
        first = out[0]
        self.assertEqual(first["expected"], {"UST 2Y": 1, "EUR/USD": -1, "Gold": -1})
        self.assertEqual(first["observed"], {"UST 2Y": 1, "EUR/USD": -1, "Gold": None})
        self.assertEqual(first["concomitance"], {"spread_hours": 0.0, "ok": True})
        self.assertEqual(first["statistics"], {"n": 0, "insufficient": True})
        self.assertEqual(first["alternatives"], ["dollar porté par la géopolitique", "flux de fin de mois",
                                                 "données propres à la zone euro"])
        self.assertEqual(first["note"], "Corrélation observée, pas une causalité.")

    def test_concomitance(self):
        markets = book({"UST 2Y": 5, "Gold": -0.5})
        markets.update(book({"EUR/USD": -0.58}, asof="2026-11-16T07:30:00+01:00"))
        first = ca.comovements(markets, CFG)[0]
        self.assertEqual(first["concomitance"], {"spread_hours": 57.5, "ok": False})
        lonely = ca.comovements(book({"UST 2Y": 5}), CFG)[0]
        self.assertEqual(lonely["concomitance"], {"spread_hours": None, "ok": None})

    def test_demo(self):
        out = ca.comovements(ca.all_markets(DEMO_V3), CFG)
        self.assertEqual([c["match"] for c in out], ["partiel", "non", "partiel"])
        self.assertEqual(out[0]["concomitance"], {"spread_hours": 57.5, "ok": False})

    def test_statistics_with_history(self):
        cfg = with_cfg({"history": {"min_points": {"correlation": 5}},
                        "comovements": [{"name": "Test fictif", "expected": {"UST 2Y": 1, "EUR/USD": -1, "Gold": -1},
                                         "alternatives": ["EXEMPLE FICTIF"]}]})
        d = days(6)
        rate = [0, 1, 3, 6, 10, 15]               # differences 1, 2, 3, 4, 5
        price = [100, 200, 300, 400, 500, 600]    # differences constant, returns decreasing
        history = {"UST 2Y": list(zip(d, rate)), "EUR/USD": list(zip(d, price)),
                   "Gold": list(reversed(list(zip(d, [10 * p for p in price]))))}
        stats = ca.comovements(book({"UST 2Y": 5}), cfg, history, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 5, "correlations": {"UST 2Y / EUR/USD": -0.9, "UST 2Y / Gold": -0.9}})

    def test_statistics_aligned_by_date(self):
        cfg = with_cfg({"history": {"min_points": {"correlation": 5}},
                        "comovements": [{"name": "Test fictif", "expected": {"UST 2Y": 1, "EUR/USD": -1}}]})
        d = days(7)
        rate = list(zip(d, [0, 1, 3, 6, 10, 15, 21]))
        price = list(zip(d[:3] + d[4:], [100, 200, 300, 500, 600, 700]))   # one day missing
        stats = ca.comovements(book({}), cfg, {"UST 2Y": rate, "EUR/USD": price}, CUTOFF)[0]
        self.assertEqual(stats["statistics"], {"n": 4, "insufficient": True})
        self.assertEqual(stats["alternatives"], [])

    def test_statistics_insufficient(self):
        cfg = with_cfg({"history": {"min_points": {"correlation": 5}}})
        d = days(6)
        history = {"UST 2Y": list(zip(d, [0, 1, 3, 6, 10, 15])), "EUR/USD": list(zip(d, [1, 2, 3, 4, 5, 6])),
                   "Gold": list(zip(d[:4], [1, 2, 3, 5]))}
        stats = ca.comovements(book({}), cfg, history, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 3, "insufficient": True})
        self.assertEqual(ca.comovements(book({}), cfg, {})[0]["statistics"], {"n": 0, "insufficient": True})
        default_min = ca.comovements(book({}), CFG, history, CUTOFF)[0]["statistics"]
        self.assertEqual(default_min, {"n": 3, "insufficient": True})

    def test_zero_variance_pair(self):
        cfg = with_cfg(PAIR)
        d = days(4)
        history = {"UST 2Y": list(zip(d, [1, 2, 4, 7])), "Bund 2Y": list(zip(d, [1, 2, 3, 4]))}
        stats = ca.comovements(book({}), cfg, history, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 3, "correlations": {"UST 2Y / Bund 2Y": None}})

    def test_constant_change_is_zero_variance_despite_float_noise(self):
        cfg = with_cfg({"history": {"min_points": {"correlation": 5}},
                        "comovements": [{"name": "Test fictif", "expected": {"UST 2Y": 1, "Gold": -1}}]})
        d = days(6)
        varied = list(zip(d, [1, 2, 4, 7, 11, 16]))
        gold = list(zip(d, [100, 110, 121, 133.1, 146.41, 161.051]))      # +10 % each day
        stats = ca.comovements(book({}), cfg, {"UST 2Y": varied, "Gold": gold}, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 5, "correlations": {"UST 2Y / Gold": None}})
        ust = list(zip(d, [3.0, 3.1, 3.2, 3.3, 3.4, 3.5]))                   # +10 pb each day
        stats = ca.comovements(book({}), cfg, {"UST 2Y": ust, "Gold": list(zip(d, [1, 2, 4, 7, 11, 16]))},
                               CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 5, "correlations": {"UST 2Y / Gold": None}})

    def test_history_needs_the_cutoff(self):
        history = {"UST 2Y": list(zip(days(4), [1, 2, 4, 7]))}
        with self.assertRaisesRegex(ValueError, "^Co-mouvements : historique fourni sans cutoff : clôtures "
                                                "postérieures aux données impossibles à écarter$"):
            ca.comovements(book({}), CFG, history)
        with self.assertRaisesRegex(ValueError, "^Co-mouvements : cutoff avec fuseau horaire attendu$"):
            ca.comovements(book({}), CFG, history, CUTOFF.replace(tzinfo=None))
        with self.assertRaisesRegex(ValueError, "^Co-mouvements : cutoff avec fuseau horaire attendu$"):
            ca.comovements(book({}), CFG, history, "2026-11-16T08:00:00+01:00")
        self.assertEqual(ca.comovements(book({}), CFG)[0]["statistics"], {"n": 0, "insufficient": True})
        self.assertEqual(ca.comovements(book({}), CFG, {})[0]["statistics"], {"n": 0, "insufficient": True})

    def test_no_look_ahead_after_the_cutoff(self):
        # Cutoff 16/11/2026 08:00 Paris; the history runs to 29/11: the 15 closes up to 15/11 move
        # together, the later ones in opposite directions. Only the first 14 changes may count.
        d = days(29, date(2026, 11, 1))
        steps = list(range(1, 29))
        ust = walk(0, steps)
        bund = walk(0, steps[:14] + [-s for s in steps[14:]])
        history = {"UST 2Y": list(zip(d, ust)), "Bund 2Y": list(zip(d, bund))}
        stats = ca.comovements(book({}), with_cfg(PAIR), history, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 14, "correlations": {"UST 2Y / Bund 2Y": 1.0}})

    def test_close_of_the_cutoff_day_needs_its_observation_time(self):
        d = days(5, date(2026, 11, 12))                     # 12/11 to 16/11, the cutoff day
        ust = [row(day, v) for day, v in zip(d, [1, 2, 4, 7, 11])]
        bund = [row(day, v) for day, v in zip(d, [1, 3, 4, 8, 9])]

        def n():
            return ca.comovements(book({}), with_cfg(PAIR), {"UST 2Y": ust, "Bund 2Y": bund}, CUTOFF)[0][
                "statistics"]["n"]

        self.assertEqual(n(), 3)                            # 16/11 without observation time: excluded
        before = "2026-11-16T07:30:00+01:00"
        ust[-1]["asof"] = bund[-1]["asof"] = before
        self.assertEqual(n(), 4)                            # observed before 08:00: kept
        bund[-1]["asof"] = "2026-11-16T08:30:00+01:00"
        self.assertEqual(n(), 3)                            # observed after the cutoff: excluded
        bund[-1]["asof"] = before
        bund[-2]["asof"] = "2026-11-16T09:00:00+01:00"     # dated 15/11 but observed after the cutoff
        self.assertEqual(n(), 2)

    def test_statistics_never_cross_a_break(self):
        # A contract roll of the Bund 2Y on 5/9 creates a jump that must not enter the correlation.
        d = days(10)
        steps = [1, 2, 3, 4, 5, 6, 7, 8, 9]
        ust = list(zip(d, walk(0, steps)))
        bund_levels = walk(0, [9, -8, 7, 50] + steps[4:])
        bund = [row(day, v, **({"break": "1"} if k == 4 else {})) for k, (day, v) in enumerate(zip(d, bund_levels))]
        stats = ca.comovements(book({}), with_cfg(PAIR), {"UST 2Y": ust, "Bund 2Y": bund}, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 5, "correlations": {"UST 2Y / Bund 2Y": 1.0}})

    def test_break_after_the_cutoff_is_ignored(self):
        d = days(6, date(2026, 11, 12))                     # 12/11 to 17/11
        ust = list(zip(d, [1, 2, 4, 7, 11, 16]))
        bund = [row(day, v) for day, v in zip(d, [1, 2, 4, 7, 11, 100])]
        bund[-1]["break"] = "1"                             # roll on 17/11, after the cutoff
        stats = ca.comovements(book({}), with_cfg(PAIR), {"UST 2Y": ust, "Bund 2Y": bund}, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 3, "correlations": {"UST 2Y / Bund 2Y": 1.0}})

    def test_rows_of_the_local_history(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "Bund_2Y.csv"), "w", encoding="utf-8", newline="") as handle:
                handle.write("date,close,contract\n2026-09-01,0,FICTIF-SEP\n2026-09-02,9,FICTIF-SEP\n"
                             "2026-09-03,1,FICTIF-SEP\n2026-09-04,50,FICTIF-DEC\n2026-09-05,51,FICTIF-DEC\n"
                             "2026-09-06,53,FICTIF-DEC\n2026-09-07,56,FICTIF-DEC\n")
            rows = history.load("Bund 2Y", folder)
        ust = list(zip(days(7), [0, 5, 6, 7, 8, 10, 13]))
        stats = ca.comovements(book({}), with_cfg(PAIR), {"UST 2Y": ust, "Bund 2Y": rows}, CUTOFF)[0]["statistics"]
        self.assertEqual(stats, {"n": 3, "correlations": {"UST 2Y / Bund 2Y": 1.0}})

    def test_history_errors(self):
        cfg = with_cfg({"history": {"min_points": {"correlation": 3}},
                        "comovements": [{"name": "Test fictif", "expected": {"UST 2Y": 1, "EUR/USD": -1}}]})
        d = days(4)
        rate = list(zip(d, [1, 2, 4, 7]))

        def run(series):
            return ca.comovements(book({}), cfg, series, CUTOFF)

        with self.assertRaisesRegex(ValueError, "^Historique EUR/USD : clôture nulle, rendement impossible"):
            run({"UST 2Y": rate, "EUR/USD": list(zip(d, [1, 0, 2, 3]))})
        with self.assertRaisesRegex(ValueError, "^Historique EUR/USD : date en double"):
            run({"UST 2Y": rate, "EUR/USD": [(d[0], 1), (d[0], 2), (d[1], 3), (d[2], 4)]})
        with self.assertRaisesRegex(ValueError, "^Historique UST 2Y : clôture non numérique"):
            run({"UST 2Y": [(d[0], 1), (d[1], "2")], "EUR/USD": rate})
        with self.assertRaisesRegex(ValueError, "^Historique UST 2Y : clôture non numérique"):
            run({"UST 2Y": [(d[0], 1), (d[1], float("inf"))], "EUR/USD": rate})
        with self.assertRaisesRegex(ValueError, "^Historique EUR/USD : variation hors limites \\(2026-09-02\\)$"):
            run({"UST 2Y": rate, "EUR/USD": list(zip(d, [1e-300, 1e300, 1, 2]))})
        with self.assertRaisesRegex(ValueError, "^Historique UST 2Y : date invalide \\(2026-13-01\\)$"):
            run({"UST 2Y": [("2026-13-01", 1), (d[1], 2)], "EUR/USD": rate})
        with self.assertRaisesRegex(ValueError, "^Historique UST 2Y : date invalide"):
            run({"UST 2Y": [(parse_time("2026-09-01T08:00:00+01:00"), 1), (d[1], 2)], "EUR/USD": rate})
        with self.assertRaisesRegex(ValueError, "^Historique UST 2Y : point attendu \\(date, clôture\\) ou ligne "
                                                "d'historique$"):
            run({"UST 2Y": [(d[0], 1, 2)], "EUR/USD": rate})
        with self.assertRaisesRegex(ValueError, "^Horodatage ISO 8601 invalide"):
            run({"UST 2Y": [row(d[0], 1, asof="hier"), row(d[1], 2)], "EUR/USD": rate})

    def test_malformed_expected_sign(self):
        cfg = with_cfg({"comovements": [{"name": "Cassé", "expected": {"UST 2Y": 2}}]})
        with self.assertRaisesRegex(ValueError, "^Configuration invalide : co-mouvement Cassé : signe attendu "
                                                "-1, 0 ou 1 \\(UST 2Y\\)$"):
            ca.comovements(book({}), cfg)


class TestCheckReadings(unittest.TestCase):
    def readings(self, *items):
        return {"cross_asset": {"readings": list(items)}}

    def check(self, *items, cfg=None):
        return ca.check_readings(self.readings(*items), SOURCES, CUTOFF, cfg or CFG)

    def assertInvalid(self, pattern, *items):
        with self.assertRaisesRegex(ValueError, pattern):
            self.check(*items)

    def assertAccepted(self, *items):
        self.assertEqual(self.check(*items), [])

    VALID = (
        {"kind": "correlation", "text": "EXEMPLE FICTIF : le 2 ans et le dollar ont monté ensemble.",
         "computed": True, "comovement": "Révision monétaire restrictive"},
        {"kind": "correlation", "text": "EXEMPLE FICTIF : corrélation relevée par l'agence.",
         "source_ids": ["DEMO-PRESS"]},
        {"kind": "attributed", "text": "EXEMPLE FICTIF : selon l'agence, l'emploi a porté les taux.",
         "source_ids": ["DEMO-PRESS"]},
        {"kind": "hypothesis", "text": "EXEMPLE FICTIF : la hausse du dollar pourrait refléter une révision "
                                       "monétaire.", "alternatives": ["flux de fin de mois"]},
    )

    def test_valid(self):
        self.assertEqual(ca.check_readings(self.readings(*self.VALID), SOURCES), [])
        self.assertEqual(ca.check_readings({}, SOURCES), [])
        self.assertEqual(ca.check_readings({"cross_asset": {}}, SOURCES), [])
        self.assertEqual(ca.check_readings({"cross_asset": None}, SOURCES), [])

    def test_fits_module_checks_signature(self):
        self.assertEqual(ca.check_readings(self.readings(*self.VALID), SOURCES, CUTOFF, CFG), [])

    def test_containers(self):
        with self.assertRaisesRegex(ValueError, "^cross_asset : objet attendu$"):
            ca.check_readings({"cross_asset": []}, SOURCES)
        with self.assertRaisesRegex(ValueError, "^cross_asset : lectures \\(readings\\) : liste attendue$"):
            ca.check_readings({"cross_asset": {"readings": {}}}, SOURCES)

    def test_kind_and_text(self):
        self.assertInvalid("^Lecture cross-asset 1 : nature \\(kind\\) absente ou inconnue$",
                           {"kind": "fact", "text": "EXEMPLE FICTIF", "source_ids": ["DEMO-PRESS"]})
        self.assertInvalid("^Lecture cross-asset 2 : nature \\(kind\\) absente ou inconnue$", self.VALID[0], "texte")
        self.assertInvalid("^Lecture cross-asset 1 : texte vide$", dict(self.VALID[2], text=" "))

    def test_attributed_needs_known_sources(self):
        self.assertInvalid("^Lecture cross-asset 1 : lecture attribuée sans source \\(source_ids\\)$",
                           dict(self.VALID[2], source_ids=[]))
        self.assertInvalid("^Lecture cross-asset 1 : source inconnue \\(NOPE\\)$",
                           dict(self.VALID[2], source_ids=["DEMO-PRESS", "NOPE"]))
        self.assertInvalid("^Lecture cross-asset 1 : source_ids : liste d'identifiants attendue$",
                           dict(self.VALID[2], source_ids="DEMO-PRESS"))

    def test_hypothesis_needs_alternatives(self):
        for alternatives in (None, [], [" "], "flux"):
            self.assertInvalid("^Lecture cross-asset 1 : hypothèse sans explications alternatives \\(alternatives\\)$",
                               dict(self.VALID[3], alternatives=alternatives))

    def test_correlation_needs_source_or_computation(self):
        self.assertInvalid("^Lecture cross-asset 1 : corrélation sans source ni calcul \\(computed\\)$",
                           dict(self.VALID[0], computed=False))
        self.assertInvalid("^Lecture cross-asset 1 : corrélation sans source ni calcul \\(computed\\)$",
                           dict(self.VALID[0], computed="true"))
        self.assertInvalid("^Lecture cross-asset 1 : source inconnue \\(NOPE\\)$",
                           dict(self.VALID[0], source_ids=["NOPE"]))

    def test_no_advice(self):
        self.assertInvalid("^Lecture cross-asset 1 : recommandation interdite \\(text\\) : acheter$",
                           dict(self.VALID[3], text="EXEMPLE FICTIF : il faudrait acheter du dollar"))
        self.assertInvalid("^Lecture cross-asset 1 : recommandation interdite \\(alternatives\\) : vendre$",
                           dict(self.VALID[3], alternatives=["EXEMPLE FICTIF : vendre l'or"]))
        self.assertInvalid("^Lecture cross-asset 1 : recommandation interdite \\(note\\) : renforcer$",
                           dict(self.VALID[2], note="EXEMPLE FICTIF : renforcer les taux"))

    # --- a computed correlation is the code's, never a figure written by the AI ---------------

    def test_computed_correlation_names_a_configured_comovement(self):
        for absent in (None, "", " ", 3):
            self.assertInvalid("^Lecture cross-asset 1 : corrélation calculée sans co-mouvement de la configuration "
                               "\\(comovement\\)$", dict(self.VALID[0], comovement=absent))
        no_field = {key: value for key, value in self.VALID[0].items() if key != "comovement"}
        self.assertInvalid("^Lecture cross-asset 1 : corrélation calculée sans co-mouvement", no_field)
        self.assertInvalid("^Lecture cross-asset 1 : co-mouvement inconnu de la configuration : Rallye fictif$",
                           dict(self.VALID[0], comovement="Rallye fictif"))
        cfg = with_cfg({"comovements": [{"name": "Test fictif", "expected": {"UST 2Y": 1, "EUR/USD": -1}}]})
        self.assertEqual(self.check(dict(self.VALID[0], comovement="Test fictif"), cfg=cfg), [])
        with self.assertRaisesRegex(ValueError, "co-mouvement inconnu de la configuration : Révision monétaire "
                                                "restrictive$"):
            self.check(self.VALID[0], cfg=cfg)

    def test_computed_correlation_carries_no_figure(self):
        self.assertInvalid("^Lecture cross-asset 1 : corrélation calculée : chiffre interdit \\(text\\) : 0,93 ; la "
                           "statistique vient du code$",
                           dict(self.VALID[0], text="EXEMPLE FICTIF : le 2 ans et le dollar ont monté ensemble "
                                                    "(corrélation 0,93)."))
        for text, figure in (("corrélation de -0.5", "0.5"), ("corrélation de 93 %", "93"),
                             ("sur 60 séances", "60"), ("r = 1", "1")):
            self.assertInvalid("^Lecture cross-asset 1 : corrélation calculée : chiffre interdit \\(text\\) : "
                               + figure + " ;", dict(self.VALID[0], text="EXEMPLE FICTIF : " + text))
        self.assertInvalid("^Lecture cross-asset 1 : corrélation calculée : chiffre interdit \\(note\\) : 0,8 ;",
                           dict(self.VALID[0], note="EXEMPLE FICTIF : r de 0,8"))

    def test_instrument_names_are_not_figures(self):
        text = ("EXEMPLE FICTIF : le S&P 500, le Nasdaq 100, le CAC 40, l'Euro Stoxx 50, l'UST 2Y, le Bund 10Y, "
                "le Treasury 10 ans, le 2-10 ans, le US 2s10s, le Nikkei 225, le Russell 2000, le S&P500 et le "
                "10 ans ont monté ensemble.")
        self.assertAccepted(dict(self.VALID[0], text=text))

    def test_sourced_correlation_may_quote_its_figure(self):
        self.assertAccepted(dict(self.VALID[1], text="EXEMPLE FICTIF : l'agence relève une corrélation de 0,8."))

    # --- causality is never stated without a source ---------------------------------------

    CAUSAL = (("la hausse du 2 ans a provoqué celle du dollar", "provoque"),
              ("la hausse du 2 ans entraîne celle du dollar", "entraine"),
              ("le dollar s'explique par le 2 ans", "explique"),
              ("le dollar monte à cause de l'emploi", "a cause de"),
              ("le dollar monte en raison du 2 ans", "en raison du"),
              ("la hausse du dollar est due à la Fed", "due a"),
              ("la hausse du dollar, causée par la Fed", "causee par"),
              ("l'or recule sous l'effet du dollar", "sous l'effet du"),
              ("l'or recule grâce au dollar", "grace au"),
              ("l'or recule suite à la Fed", "suite a"),
              ("l'or recule à la suite de la Fed", "a la suite de"),
              ("le dollar, porté par le 2 ans, monte", "porte par"),
              ("le dollar, soutenu par le 2 ans, monte", "soutenu par"))

    def test_correlation_never_states_a_cause(self):
        for text, word in self.CAUSAL:
            self.assertInvalid("^Lecture cross-asset 1 : causalité affirmée dans une corrélation \\(text\\) : "
                               + word + "$", dict(self.VALID[1], text="EXEMPLE FICTIF : " + text))
        self.assertInvalid("^Lecture cross-asset 1 : causalité affirmée dans une corrélation \\(text\\) : provoque$",
                           dict(self.VALID[0], text="EXEMPLE FICTIF : la hausse du 2 ans a provoqué la hausse du "
                                                    "dollar."))
        self.assertInvalid("^Lecture cross-asset 1 : causalité affirmée dans une corrélation \\(note\\) : entraine$",
                           dict(self.VALID[1], note="EXEMPLE FICTIF : l'un entraîne l'autre"))

    def test_attributed_reading_may_state_the_cause_of_its_source(self):
        for text, _word in self.CAUSAL:
            self.assertAccepted(dict(self.VALID[2], text="EXEMPLE FICTIF : selon l'agence, " + text))

    def test_hypothesis_states_a_cause_only_in_the_conditional(self):
        self.assertInvalid("^Lecture cross-asset 1 : causalité affirmée hors conditionnel \\(text\\) : provoque$",
                           dict(self.VALID[3], text="EXEMPLE FICTIF : la hausse du 2 ans a provoqué celle du dollar, "
                                                    "ce qui pourrait durer."))
        self.assertInvalid("^Lecture cross-asset 1 : causalité affirmée hors conditionnel \\(text\\) : en raison de$",
                           dict(self.VALID[3], text="EXEMPLE FICTIF : la hausse du dollar pourrait refléter une "
                                                    "révision monétaire. Le dollar monte en raison de l'emploi."))
        for text in ("la hausse du dollar pourrait s'expliquer par une révision monétaire",
                     "la hausse du dollar serait due à une révision monétaire",
                     "la hausse du dollar pourrait être due à une révision monétaire",
                     "une révision monétaire provoquerait ce mouvement",
                     "le dollar pourrait monter en raison de l'emploi"):
            self.assertAccepted(dict(self.VALID[3], text="EXEMPLE FICTIF : " + text + "."))
        self.assertAccepted(dict(self.VALID[3], alternatives=["EXEMPLE FICTIF : hausse due aux flux de fin de mois"]))

    def test_hypothesis_is_written_in_the_conditional(self):
        self.assertInvalid("^Lecture cross-asset 1 : hypothèse non formulée au conditionnel \\(text\\)$",
                           dict(self.VALID[3], text="le dollar va monter."))
        self.assertInvalid("^Lecture cross-asset 1 : hypothèse non formulée au conditionnel \\(text\\)$",
                           dict(self.VALID[3], text="EXEMPLE FICTIF : la hausse du dollar reflète une révision "
                                                    "monétaire."))
        for verb in ("pourraient", "serait", "traduirait", "faudrait"):
            self.assertAccepted(dict(self.VALID[3], text="EXEMPLE FICTIF : ce mouvement " + verb + " refléter un "
                                                         "flux."))

    def test_no_affirmative_future(self):
        cases = (("pourrait monter, puis va continuer", "va continuer"),
                 ("pourrait monter, et les taux vont s'apprécier", "vont s'apprecier"),
                 ("pourrait refléter une révision que la Fed confirmera", "confirmera"),
                 ("pourrait monter et sera soutenu", "sera"),
                 ("pourrait monter et rebondira", "rebondira"),
                 ("pourrait monter puis descendra", "descendra"),
                 ("pourrait monter puis poursuivra", "poursuivra"),
                 ("pourrait monter et les taux baisseront", "baisseront"))
        for text, word in cases:
            self.assertInvalid("^Lecture cross-asset 1 : futur affirmatif \\(text\\) : " + word + "$",
                               dict(self.VALID[3], text="EXEMPLE FICTIF : le dollar " + text + "."))
        self.assertInvalid("^Lecture cross-asset 1 : futur affirmatif \\(alternatives\\) : continuera$",
                           dict(self.VALID[3], alternatives=["EXEMPLE FICTIF : la hausse continuera"]))
        self.assertInvalid("^Lecture cross-asset 1 : futur affirmatif \\(text\\) : vont continuer$",
                           dict(self.VALID[1], text="EXEMPLE FICTIF : le 2 ans et le dollar vont continuer à "
                                                    "monter ensemble."))
        self.assertAccepted(dict(self.VALID[3], text="EXEMPLE FICTIF : la lira pourrait refléter un flux ; le dollar "
                                                     "va bien, la Fed va de l'avant."))
        self.assertAccepted(dict(self.VALID[2], text="EXEMPLE FICTIF : selon l'agence, la Fed baissera ses taux."))

    def test_finding_examples_are_refused(self):
        self.assertInvalid("^Lecture cross-asset 1 : ", {
            "kind": "correlation", "computed": True,
            "text": "EXEMPLE FICTIF : la hausse du 2 ans a provoqué la hausse du dollar (corrélation 0,93)."})
        self.assertInvalid("^Lecture cross-asset 1 : hypothèse non formulée au conditionnel \\(text\\)$",
                           {"kind": "hypothesis", "text": "le dollar va monter.", "alternatives": ["x"]})


class TestCoverage(unittest.TestCase):
    def test_collected_and_missing(self):
        dax = {"instrument": "DAX", "value": None, "status": "unavailable"}
        out = ca.coverage({"markets_ext": [dax, vix()]}, CFG)
        labels = [instrument_spec(code, CFG)["label"] for code in CFG["instruments"]["extended"]]
        self.assertEqual(out["collected"], ["VIX"])
        self.assertEqual(out["missing"], [label for label in labels if label != "VIX"])
        self.assertIn("DAX", out["missing"])
        self.assertIn("Treasury 30 ans", out["missing"])

    def test_nothing_collected(self):
        out = ca.coverage({}, CFG)
        self.assertEqual(out["collected"], [])
        self.assertEqual(len(out["missing"]), len(CFG["instruments"]["extended"]))
        self.assertEqual(out["missing"][0], "Dow Jones")


class TestPurity(unittest.TestCase):
    def test_inputs_unchanged(self):
        snapshot = copy.deepcopy(DEMO_V3)
        snapshot["markets_ext"] = [vix()]
        frozen = copy.deepcopy(snapshot)
        markets = ca.all_markets(snapshot)
        ca.signs(markets, CFG)
        ca.derived(markets, CFG)
        ca.regime(markets, CFG)
        series = {"UST 2Y": [(date(2026, 9, 1), 3.0)], "Bund 2Y": [row(date(2026, 9, 1), 2.0, **{"break": "1"})]}
        frozen_series = copy.deepcopy(series)
        ca.comovements(markets, CFG, series, CUTOFF)
        self.assertEqual(series, frozen_series)
        readings = {"cross_asset": {"readings": list(TestCheckReadings.VALID)}}
        frozen_readings = copy.deepcopy(readings)
        ca.check_readings(readings, SOURCES, CUTOFF, CFG)
        self.assertEqual(readings, frozen_readings)
        ca.coverage(snapshot, CFG)
        ca.check_markets_ext(snapshot, SOURCES, CUTOFF, CFG)
        self.assertEqual(snapshot, frozen)


if __name__ == "__main__":
    unittest.main()
