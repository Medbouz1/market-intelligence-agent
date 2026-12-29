import os
import re
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from market_intelligence import config
from market_intelligence.config import get_config, instrument_spec, load_config, reset_cache
from market_intelligence.engine import MARKETS
from market_intelligence.fmt import NB, change_text, morning_threshold, shown
from market_intelligence.schema_v2 import find_advice

ROOT = Path(__file__).parent.parent
SPEC_KEYS = {"code", "label", "decimals", "unit", "change_unit", "threshold", "asset_class",
             "kind", "id", "freshness_hours", "group"}
CORE_IDS = {"S&P 500": "SPX", "Nasdaq 100": "NDX", "CAC 40": "PX1", "Euro Stoxx 50": "SX5E",
            "UST 2Y": "US2Y", "UST 10Y": "US10Y", "Bund 2Y": "DE2Y", "Bund 10Y": "DE10Y",
            "EUR/USD": "EURUSD", "Gold": "XAU", "Brent": "BRN", "WTI": "WTI"}
EXTENDED = {
    # code: (label, decimals, unit, change_unit, threshold, asset_class, kind)
    "Dow Jones": ("Dow Jones", 2, "", "%", 0.25, "actions", "price"),
    "Russell 2000": ("Russell 2000", 2, "", "%", 0.25, "actions", "price"),
    "DAX": ("DAX", 2, "", "%", 0.25, "actions", "price"),
    "Nikkei 225": ("Nikkei 225", 2, "", "%", 0.25, "actions", "price"),
    "Hang Seng": ("Hang Seng", 2, "", "%", 0.25, "actions", "price"),
    "CSI 300": ("CSI 300", 2, "", "%", 0.25, "actions", "price"),
    "Kospi": ("Kospi", 2, "", "%", 0.25, "actions", "price"),
    "UST 30Y": ("Treasury 30 ans", 2, "%", "pb", 2, "taux", "rate"),
    "DXY": ("Dollar index (DXY)", 2, "", "%", 0.20, "devises", "price"),
    "USD/JPY": ("USD/JPY", 2, "", "%", 0.20, "devises", "price"),
    "GBP/USD": ("GBP/USD", 4, "", "%", 0.20, "devises", "price"),
    "Silver": ("Argent", 2, "$/oz", "%", 0.30, "matieres_premieres", "price"),
    "Natural gas": ("Gaz naturel (Henry Hub)", 3, "$/MMBtu", "%", 0.50, "matieres_premieres", "price"),
    "Copper": ("Cuivre", 3, "$/lb", "%", 0.30, "matieres_premieres", "price"),
    "TTF": ("Gaz européen (TTF)", 2, "€/MWh", "%", 0.50, "matieres_premieres", "price"),
    "Aluminium": ("Aluminium", 0, "$/t", "%", 0.30, "matieres_premieres", "price"),
    "Wheat": ("Blé (Chicago)", 2, "cts/boisseau", "%", 0.30, "matieres_premieres", "price"),
    "VIX": ("VIX", 2, "", "pts", 0.50, "volatilite", "vol"),
    "MOVE": ("MOVE (volatilité des Treasuries)", 2, "", "pts", 2.0, "volatilite", "vol"),
    "US IG OAS": ("Crédit IG US (écart)", 0, "pb", "pb", 2, "credit", "spread"),
    "US HY OAS": ("Crédit HY US (écart)", 0, "pb", "pb", 5, "credit", "spread"),
}


def default_config():
    """The packaged configuration, whatever MI_CONFIG says in the caller's environment."""
    with mock.patch.dict(os.environ):
        os.environ.pop(config.ENV_VAR, None)
        return load_config()


class ConfigCase(unittest.TestCase):
    """Runs each test without MI_CONFIG and with an empty configuration cache."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(config.ENV_VAR, None)
        reset_cache()
        self.addCleanup(reset_cache)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, text, name="override.toml"):
        path = Path(self.tmp.name) / name
        path.write_text(text, encoding="utf-8")
        return path


class TestDefaultConfig(ConfigCase):
    def test_sections(self):
        cfg = load_config()
        for key in ("time", "verification", "sources", "instruments", "derived", "regime", "comovements",
                    "history", "ledger", "sectors", "portfolio", "report"):
            self.assertIn(key, cfg)

    def test_time_and_verification(self):
        cfg = load_config()
        self.assertEqual(cfg["time"], {"alignment_tolerance_hours": 6, "default_freshness_hours": 72})
        self.assertEqual(cfg["verification"], {"level_relative_tolerance": 0.001, "level_tolerance_pb": 1.0,
                                               "change_tolerance_pct": 0.05, "change_tolerance_pb": 1.0})

    def test_origin_patterns(self):
        patterns = load_config()["sources"]["origin_patterns"]
        self.assertEqual([name for _, name in patterns],
                         ["Reuters", "Bloomberg", "AFP", "Associated Press", "Dow Jones", "Xinhua"])
        self.assertEqual(patterns[2][0], r"\bafp\b|agence france-presse")
        for pattern, _ in patterns:
            re.compile(pattern)

    def test_core_instruments(self):
        core = load_config()["instruments"]["core"]
        self.assertEqual(set(core), set(MARKETS))
        self.assertEqual({code: entry["id"] for code, entry in core.items()}, CORE_IDS)
        for code, entry in core.items():
            self.assertIn(entry["asset_class"], {"actions", "taux", "devises", "matieres_premieres"}, code)
            self.assertIn(entry["kind"], {"price", "rate"}, code)
            self.assertEqual(entry["freshness_hours"], 30 if code == "EUR/USD" else 72, code)
        self.assertEqual((core["UST 10Y"]["asset_class"], core["UST 10Y"]["kind"]), ("taux", "rate"))
        self.assertEqual(core["Gold"]["asset_class"], "matieres_premieres")
        self.assertEqual(core["EUR/USD"]["asset_class"], "devises")

    def test_extended_instruments(self):
        extended = load_config()["instruments"]["extended"]
        self.assertEqual(set(extended), set(EXTENDED))
        for code, (label, decimals, unit, change_unit, threshold, asset_class, kind) in EXTENDED.items():
            entry = extended[code]
            self.assertEqual((entry["label"], entry["decimals"], entry["unit"], entry["change_unit"],
                              entry["threshold"], entry["asset_class"], entry["kind"]),
                             (label, decimals, unit, change_unit, threshold, asset_class, kind), code)
            self.assertTrue(entry["id"], code)
            self.assertEqual(entry["freshness_hours"], 72, code)

    def test_derived(self):
        cfg = load_config()
        derived = cfg["derived"]
        self.assertEqual([d["code"] for d in derived], ["US 2s10s", "US 10s30s", "DE 2s10s", "US-DE 2Y", "US-DE 10Y"])
        self.assertEqual(derived[0], {"code": "US 2s10s", "label": "Pente US 2-10 ans",
                                      "minuend": "UST 10Y", "subtrahend": "UST 2Y", "unit": "pb"})
        self.assertEqual(derived[3]["label"], "Écart de taux 2 ans US - Allemagne")
        for d in derived:
            self.assertIsNotNone(instrument_spec(d["minuend"], cfg), d["code"])
            self.assertIsNotNone(instrument_spec(d["subtrahend"], cfg), d["code"])

    def test_regime(self):
        cfg = load_config()
        regime = cfg["regime"]
        self.assertEqual((regime["min_inputs"], regime["default_label"]), (3, "Mixte"))
        risk_on, risk_off = regime["rules"]
        self.assertEqual(risk_on, {"label": "Appétit pour le risque", "all": [["S&P 500", 1], ["Nasdaq 100", 1]],
                                   "none": [["VIX", 1], ["US HY OAS", 1]]})
        self.assertEqual(risk_off, {"label": "Aversion au risque", "all": [["S&P 500", -1]],
                                    "any": [["VIX", 1], ["US HY OAS", 1], ["Gold", 1], ["UST 10Y", -1]]})
        for rule in regime["rules"]:
            for key in ("all", "any", "none"):
                for code, sign in rule.get(key, []):
                    self.assertIsNotNone(instrument_spec(code, cfg), code)
                    self.assertIn(sign, (1, -1))

    def test_comovements(self):
        cfg = load_config()
        names = [c["name"] for c in cfg["comovements"]]
        self.assertEqual(names, ["Révision monétaire restrictive", "Fuite vers la qualité", "Reflation"])
        first = cfg["comovements"][0]
        self.assertEqual(first["expected"], {"UST 2Y": 1, "EUR/USD": -1, "Gold": -1})
        self.assertEqual(first["alternatives"], ["dollar porté par la géopolitique", "flux de fin de mois",
                                                 "données propres à la zone euro"])
        self.assertEqual(cfg["comovements"][1]["expected"], {"S&P 500": -1, "UST 10Y": -1, "Gold": 1, "VIX": 1})
        self.assertEqual(cfg["comovements"][2]["alternatives"], ["choc d'offre pétrolier", "hausse des primes de terme"])
        for item in cfg["comovements"]:
            for code in item["expected"]:
                self.assertIsNotNone(instrument_spec(code, cfg), code)

    def test_history_ledger_and_others(self):
        cfg = load_config()
        self.assertEqual(cfg["history"]["dir"], "history")
        self.assertEqual(cfg["history"]["min_points"], {
            "sma20": 20, "sma50": 50, "sma100": 100, "sma200": 200, "rsi14": 15, "macd": 35,
            "atr14": 15, "hv20": 21, "momentum20": 21, "correlation": 60})
        self.assertEqual(cfg["ledger"], {"dir": "ledger", "min_resolved": 20, "cost_bps": 5})
        self.assertEqual(len(cfg["sectors"]["names"]), 10)
        self.assertEqual(cfg["sectors"]["names"][0], "Technologie")
        self.assertIn("Banques et services financiers", cfg["sectors"]["names"])
        self.assertEqual(cfg["portfolio"], {"max_age_days": 5})
        self.assertEqual(cfg["report"], {"part_break_min_space_mm": 70})

    def test_no_recommendation_wording(self):
        def strings(node):
            if isinstance(node, str):
                yield node
            elif isinstance(node, dict):
                for key, value in node.items():
                    yield key
                    yield from strings(value)
            elif isinstance(node, list):
                for value in node:
                    yield from strings(value)
        for text in strings(load_config()):
            self.assertIsNone(find_advice(text), text)

    def test_packaged_with_the_module(self):
        self.assertTrue((Path(config.__file__).parent / "default_config.toml").is_file())
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIn("*.toml", project["tool"]["setuptools"]["package-data"]["market_intelligence"])


class TestOverride(ConfigCase):
    def test_file_is_deep_merged(self):
        path = self.write('[time]\nalignment_tolerance_hours = 3\n'
                          '[instruments.core."Gold"]\nfreshness_hours = 24\n'
                          '[instruments.extended."Platinum"]\nlabel = "Platine (fictif)"\ndecimals = 2\n')
        cfg = load_config(path)
        self.assertEqual(cfg["time"], {"alignment_tolerance_hours": 3, "default_freshness_hours": 72})
        self.assertEqual(cfg["instruments"]["core"]["Gold"]["id"], "XAU")
        self.assertEqual(cfg["instruments"]["core"]["Gold"]["freshness_hours"], 24)
        self.assertIn("VIX", cfg["instruments"]["extended"])
        self.assertIn("Platinum", cfg["instruments"]["extended"])

    def test_arrays_are_replaced(self):
        cfg = load_config(self.write('[sectors]\nnames = ["Énergie"]\n'))
        self.assertEqual(cfg["sectors"]["names"], ["Énergie"])

    def test_default_is_not_modified_by_an_override(self):
        load_config(self.write('[time]\nalignment_tolerance_hours = 1\n'))
        self.assertEqual(load_config()["time"]["alignment_tolerance_hours"], 6)

    def test_environment_variable(self):
        os.environ[config.ENV_VAR] = str(self.write('[portfolio]\nmax_age_days = 2\n'))
        self.assertEqual(load_config()["portfolio"]["max_age_days"], 2)
        explicit = self.write('[portfolio]\nmax_age_days = 9\n', "explicit.toml")
        self.assertEqual(load_config(explicit)["portfolio"]["max_age_days"], 9)

    def test_empty_environment_variable_is_ignored(self):
        os.environ[config.ENV_VAR] = ""
        self.assertEqual(load_config()["portfolio"]["max_age_days"], 5)

    def test_missing_file(self):
        with self.assertRaisesRegex(ValueError, "Fichier de configuration introuvable"):
            load_config(Path(self.tmp.name) / "absent.toml")
        os.environ[config.ENV_VAR] = str(Path(self.tmp.name) / "absent.toml")
        with self.assertRaisesRegex(ValueError, "Fichier de configuration introuvable"):
            load_config()

    def test_invalid_toml(self):
        with self.assertRaisesRegex(ValueError, "Configuration invalide"):
            load_config(self.write("[time\nalignment_tolerance_hours = 3\n"))

    def test_invalid_encoding(self):
        path = Path(self.tmp.name) / "latin1.toml"
        path.write_bytes('[report]\nnote = "Énergie"\n'.encode("latin-1"))
        with self.assertRaisesRegex(ValueError, "Configuration invalide"):
            load_config(path)

    def test_invalid_origin_pattern(self):
        with self.assertRaisesRegex(ValueError, "motif d'origine"):
            load_config(self.write('[sources]\norigin_patterns = [["(", "Fictif"]]\n'))
        with self.assertRaisesRegex(ValueError, "motif d'origine"):
            load_config(self.write('[sources]\norigin_patterns = [["fictif"]]\n'))


class TestCache(ConfigCase):
    def test_get_config_is_cached(self):
        self.assertIs(get_config(), get_config())

    def test_reset_cache_reloads(self):
        first = get_config()
        os.environ[config.ENV_VAR] = str(self.write('[ledger]\nmin_resolved = 3\n'))
        self.assertEqual(get_config()["ledger"]["min_resolved"], 20)
        reset_cache()
        second = get_config()
        self.assertIsNot(first, second)
        self.assertEqual(second["ledger"]["min_resolved"], 3)


class TestInstrumentSpec(ConfigCase):
    def test_core_merges_fmt_and_config(self):
        cfg = load_config()
        self.assertEqual(instrument_spec("Gold", cfg), {
            "code": "Gold", "label": "Or", "decimals": 2, "unit": "$/oz", "change_unit": "%",
            "threshold": 0.30, "group": "Or", "asset_class": "matieres_premieres", "kind": "price",
            "id": "XAU", "freshness_hours": 72})
        self.assertEqual(instrument_spec("EUR/USD", cfg)["freshness_hours"], 30)
        self.assertEqual(instrument_spec("UST 2Y", cfg)["change_unit"], "pb")

    def test_extended(self):
        cfg = load_config()
        vix = instrument_spec("VIX", cfg)
        self.assertEqual((vix["label"], vix["change_unit"], vix["group"], vix["code"]), ("VIX", "pts", None, "VIX"))
        self.assertEqual(instrument_spec("Silver", cfg)["label"], "Argent")
        self.assertEqual(instrument_spec("US HY OAS", cfg)["threshold"], 5)

    def test_every_spec_has_the_guaranteed_keys(self):
        cfg = load_config()
        for code in list(MARKETS) + list(EXTENDED):
            self.assertEqual(set(instrument_spec(code, cfg)), SPEC_KEYS, code)

    def test_unknown(self):
        self.assertIsNone(instrument_spec("Bitcoin (fictif)", load_config()))

    def test_override_and_defaults(self):
        cfg = load_config(self.write('[instruments.core."Gold"]\nfreshness_hours = 24\nlabel = "Or (fictif)"\n'
                                     '[instruments.extended."Platinum"]\nlabel = "Platine (fictif)"\n'
                                     'decimals = 2\nunit = "$/oz"\nchange_unit = "%"\nthreshold = 0.3\n'))
        gold = instrument_spec("Gold", cfg)
        self.assertEqual((gold["freshness_hours"], gold["label"], gold["decimals"]), (24, "Or (fictif)", 2))
        platinum = instrument_spec("Platinum", cfg)
        self.assertEqual(set(platinum), SPEC_KEYS)
        self.assertEqual((platinum["freshness_hours"], platinum["group"], platinum["asset_class"]), (72, None, None))


class TestPointsUnit(unittest.TestCase):
    """VIX changes are in points: 2 decimals, like % changes."""

    def test_change_text_and_shown(self):
        self.assertEqual(change_text(0.524, "pts"), "+0,52" + NB + "pts")
        self.assertEqual(change_text(-1.5, "pts"), "−" + "1,50" + NB + "pts")
        self.assertEqual(shown(0.525, "pts"), 0.53)

    def test_morning_threshold(self):
        self.assertEqual(morning_threshold("pts"), 0.5)


if __name__ == "__main__":
    unittest.main()
