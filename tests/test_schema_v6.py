"""Schema 0.6: the ``quant`` block, the 0.4+ instruments, the regime substitutes. Fictitious data only."""
import copy
import json
import os
import unittest
from unittest import mock

from market_intelligence import config, crossasset, schema_v6
from market_intelligence.config import deep_merge, load_config, reset_cache
from market_intelligence.engine import at_least, build_report, data_report, validate
from market_intelligence.normalize_base import edition_config
from market_intelligence.schema_v2 import find_advice

from tests.helpers import DEMO, DEMO_V3, DEMO_V3_FULL, DEMO_V4, DEMO_V5, to_v04

_ENV = mock.patch.dict(os.environ)
CFG = None
HYG = {"instruments": {"extended_v4": {"HYG": {
    "label": "HYG (ETF crédit HY US)", "decimals": 2, "unit": "$", "change_unit": "%", "threshold": 0.15,
    "asset_class": "credit", "kind": "price", "id": "HYG", "freshness_hours": 72}}}}


def setUpModule():
    global CFG
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()
    CFG = load_config()


def tearDownModule():
    _ENV.stop()
    reset_cache()


SID = DEMO_V5["sources"][0]["id"]
QUANT = {
    "horizons": [{"instrument": "S&P 500", "label": "S&P 500", "group": "actions", "asof": "2026-11-30T16:00:00-05:00",
                  "unit": "%", "1d": 0.62, "5d": 1.4, "mtd": 3.1, "ytd": 11.2, "1y": None, "dist_high_52w": -0.4,
                  "dist_low_52w": 22.0, "streak": 3, "refs": {"5d": "2026-11-23", "ytd": "2025-12-31"},
                  "reason": "historique insuffisant pour 1 an", "source_ids": [SID]}],
    "sparklines": {"S&P 500": [100.0 + n for n in range(60)]},
    "curves": {"points": [{"country": "US", "tenor": "2Y", "value": 3.06, "prev_1d": 3.0, "prev_1m": None,
                           "asof": "2026-11-30"}],
               "slopes": [{"code": "US 2s10s", "label": "Pente US 2-10 ans", "value": 17, "unit": "pb",
                           "date": "2026-11-30", "changes": {"1d": {"value": -3, "reference_date": "2026-11-27"}}}],
               "spreads": [], "source_ids": [SID], "note": None},
    "rotation": [{"universe": "US", "benchmark": "SPY", "label": "Secteurs S&P 500 (ETF)", "asof": "2026-11-30",
                  "rows": [{"code": "XLK", "label": "Technologie", "1d": 1.2, "5d": 2.0, "1m": 4.0, "3m": None, "ytd": 18.0,
                            "rel_1d": 0.6, "rel_1m": 1.0, "rel_3m": None, "rank_1m": 1, "quadrant": "leader"}],
                  "source_ids": [SID], "note": None}],
    "styles": [{"label": "Équipondéré / pondéré", "codes": ["RSP", "SPY"], "rel_1d": -0.9, "rel_5d": 0.2, "rel_1m": -1.1}],
    "breadth": [{"index": "S&P 500", "asof": "2026-11-30", "members": 500, "covered": 498, "advancers": 310,
                 "decliners": 180, "unchanged": 8, "above_ma50_pct": 61.2, "above_ma200_pct": 66.0, "new_high_52w": 24,
                 "new_low_52w": 6, "equal_weight_1d": 0.2, "median_1d": 0.15}],
    "movers": [{"universe": "S&P 500", "asof": "2026-11-30", "up": [
        {"ticker": "FICA", "name": "Société A (fictive)", "sector": "Technologie", "change_1d": 9.4, "volume_ratio": 2.1}],
        "down": [{"ticker": "FICB", "name": "Société B (fictive)", "sector": None, "change_1d": -6.0,
                  "volume_ratio": None}]}],
    "ideas": [{"universe": "États-Unis", "asof": "2026-11-30", "date": "2026-11-30", "currency": "$", "crossed": 4,
               "rule": {"fall_sessions": 5, "fall_pct": 10, "min_names": 3, "horizon": 20, "invalid_pct": 10, "top": 5},
               "record": {"since": 2016, "until": 2026, "cases": 3351, "gain": 1.3, "won_pct": 52, "worst": -17},
               "new": [{"ticker": "FICB", "name": "Société B (fictive)", "sector": None, "change_1d": -6.0, "fall": -12.4,
                        "volume_ratio": 0.8, "reference": 88.0, "before": 100.5, "invalid": 79.2}],
               "open": [{"date": "2026-11-24", "sessions": 3, "rows": [
                   {"ticker": "FICD", "name": None, "change": 2.0, "relative": 1.4}]}],
               "closed": {"since": "2026-01-05", "n": 40, "mean": 1.1, "won_pct": 52.5, "worst": -21.0},
               "source_ids": [SID]}],
    "volatility": {"vix": 15.2, "vix_prev": 15.9, "vix3m": 17.0, "term_ratio": 0.89, "vix_pctile_1y": 34.0,
                   "realised": [{"instrument": "S&P 500", "vol20": 9.8, "vol60": None}]},
    "correlations": {"window": 60, "pairs": [{"a": "S&P 500", "b": "Gold", "value": -0.21, "n": 58, "value_prev": 0.1}]},
    "technicals": [{"instrument": "S&P 500", "n": 250, "rsi14": 61.0}],
    "earnings": [{"ticker": "FICC", "name": "Société C (fictive)", "date": "2026-12-02", "timing": "après clôture",
                  "eps_estimate": 1.25, "marketcap_usd": 120000000000}],
}


def edition(**quant):
    """The complete 0.5 demo at 0.6 with a quant block; ``quant`` replaces sub-blocks."""
    snapshot = copy.deepcopy(DEMO_V5)
    snapshot["schema_version"] = "0.6"
    snapshot["quant"] = copy.deepcopy(QUANT) | quant
    return snapshot


class Base(unittest.TestCase):
    def assertBlocked(self, message, snapshot, **options):
        with self.assertRaisesRegex(ValueError, message):
            validate(snapshot, CFG, **options)


class TestVersion(Base):
    def test_superset_of_05(self):
        self.assertTrue(at_least("0.6", "0.5"))
        snapshot = copy.deepcopy(DEMO_V5)
        snapshot["schema_version"] = "0.6"
        self.assertEqual(validate(snapshot, CFG), [])
        snapshot = copy.deepcopy(DEMO_V4)
        snapshot["schema_version"] = "0.6"
        self.assertEqual(validate(snapshot, CFG), [])

    def test_quant_needs_06(self):
        for demo in (DEMO_V4, DEMO_V5):
            snapshot = copy.deepcopy(demo)
            snapshot["quant"] = {}
            self.assertBlocked('Blocs 0.6 présents \\(quant\\) : schema_version "0.6" obligatoire', snapshot)

    def test_older_snapshots_ignore_it(self):
        for demo in (DEMO, DEMO_V3):
            snapshot = copy.deepcopy(demo)
            snapshot["quant"] = "autre"
            self.assertEqual(validate(snapshot, CFG), validate(copy.deepcopy(demo), CFG))

    def test_reports_carry_it(self):
        self.assertEqual(build_report(edition(), CFG)["quant"], QUANT)
        self.assertEqual(data_report(edition(), CFG)["quant"], QUANT)
        self.assertNotIn("quant", build_report(copy.deepcopy(DEMO_V5), CFG))
        snapshot = copy.deepcopy(DEMO_V5)
        snapshot["schema_version"] = "0.6"
        self.assertEqual(build_report(snapshot, CFG)["quant"], {})


class TestQuant(Base):
    def test_valid(self):
        self.assertEqual(validate(edition(), CFG), [])
        self.assertEqual(validate(edition(), CFG, stage="data"), [])

    def test_every_sub_block_is_optional(self):
        for name in QUANT:
            snapshot = edition()
            del snapshot["quant"][name]
            self.assertEqual(validate(snapshot, CFG), [], name)
            snapshot["quant"][name] = None
            self.assertEqual(validate(snapshot, CFG), [], name)

    def test_wrapped_lists(self):
        """A list may come with its sources and its note: {"rows": [...], "source_ids": [...], "note": ...}."""
        snapshot = edition(horizons={"rows": QUANT["horizons"], "source_ids": [SID], "note": "EXEMPLE FICTIF"})
        self.assertEqual(validate(snapshot, CFG), [])
        self.assertEqual(schema_v6.rows(snapshot["quant"], "horizons"), QUANT["horizons"])
        self.assertEqual(schema_v6.note(snapshot["quant"], "horizons"), "EXEMPLE FICTIF")
        self.assertEqual(schema_v6.rows(QUANT, "breadth"), QUANT["breadth"])
        self.assertEqual(schema_v6.rows({}, "breadth"), [])

    def test_meta_gives_the_notes_and_the_sources(self):
        """The engine writes them beside the sub-blocks: {"meta": {<sub-block>: {"source_ids", "note"}}}."""
        quant = {"breadth": QUANT["breadth"], "volatility": dict(QUANT["volatility"], note="EXEMPLE FICTIF : la sienne"),
                 "meta": {"breadth": {"source_ids": [SID], "note": "EXEMPLE FICTIF : trois valeurs sans cours"},
                          "volatility": {"source_ids": [], "note": "EXEMPLE FICTIF : celle de meta"},
                          "movers": {"source_ids": [], "note": "EXEMPLE FICTIF : série absente"}}}
        snapshot = edition()
        snapshot["quant"] = quant
        self.assertEqual(validate(snapshot, CFG), [])
        self.assertEqual(schema_v6.note(quant, "breadth"), "EXEMPLE FICTIF : trois valeurs sans cours")
        self.assertEqual(schema_v6.note(quant, "volatility"), "EXEMPLE FICTIF : la sienne")
        self.assertEqual(schema_v6.note(quant, "movers"), "EXEMPLE FICTIF : série absente")
        self.assertIsNone(schema_v6.note(quant, "styles"))
        self.assertEqual(schema_v6.source_ids(quant, "breadth"), [SID])
        self.assertEqual(schema_v6.source_ids({"curves": {"source_ids": [SID]}}, "curves"), [SID])
        self.assertEqual(schema_v6.source_ids({"rotation": QUANT["rotation"]}, "rotation"), [SID])
        self.assertEqual(schema_v6.source_ids({}, "curves"), [])

    def test_meta_is_checked(self):
        self.assertBlocked("quant.meta", edition(meta=[]))
        self.assertBlocked("quant.meta.breadth", edition(meta={"breadth": "texte"}))
        self.assertBlocked("quant.meta.breadth.*note", edition(meta={"breadth": {"source_ids": [], "note": 3}}))
        self.assertBlocked("quant.meta.*source inconnue", edition(meta={"breadth": {"source_ids": ["NOPE"], "note": None}}))
        self.assertBlocked("Recommandation interdite", edition(meta={"breadth": {"source_ids": [], "note": "il faut acheter"}}))

    def test_a_reason_needs_its_source(self):
        movers = copy.deepcopy(QUANT["movers"])
        movers[0]["up"][0]["reason"] = "EXEMPLE FICTIF : prévisions relevées"
        self.assertBlocked("quant.movers.*raison sans source", edition(movers=movers))
        movers[0]["up"][0]["source_ids"] = [SID]
        self.assertEqual(validate(edition(movers=movers), CFG), [])
        ideas = copy.deepcopy(QUANT["ideas"])
        ideas[0]["new"][0]["reason"] = "EXEMPLE FICTIF : prévisions abaissées"
        self.assertBlocked("quant.ideas.*raison sans source", edition(ideas=ideas))

    def test_structure(self):
        cases = (("horizons", "texte"), ("horizons", [{"label": "x"}]), ("horizons", [dict(QUANT["horizons"][0], unit="€")]),
                 ("horizons", [dict(QUANT["horizons"][0], **{"1d": "0,6"})]),
                 ("horizons", [dict(QUANT["horizons"][0], **{"5d": float("nan")})]),
                 ("sparklines", [1, 2]), ("sparklines", {"S&P 500": [1, None]}), ("sparklines", {"S&P 500": "1;2"}),
                 ("curves", []), ("curves", {"points": [{"country": "US", "tenor": "deux ans", "value": 3.0}]}),
                 ("curves", {"points": [{"country": "US", "tenor": "2Y", "value": None}]}),
                 ("curves", {"slopes": [{"label": "", "value": 3}]}),
                 ("rotation", [dict(QUANT["rotation"][0], universe="JP")]),
                 ("rotation", [dict(QUANT["rotation"][0], rows=[{"code": "XLK", "label": "x", "quadrant": "best"}])]),
                 ("rotation", [dict(QUANT["rotation"][0], rows=[{"code": "XLK", "label": "x", "rank_1m": 1.5}])]),
                 ("styles", [{"label": "x", "codes": "RSP"}]),
                 ("breadth", [dict(QUANT["breadth"][0], advancers=-1)]),
                 ("breadth", [dict(QUANT["breadth"][0], covered=501)]),
                 ("breadth", [dict(QUANT["breadth"][0], advancers=400)]),
                 ("breadth", [dict(QUANT["breadth"][0], above_ma50_pct=140)]),
                 ("movers", [dict(QUANT["movers"][0], up=[{"ticker": "FICA", "change_1d": None}])]),
                 ("movers", [dict(QUANT["movers"][0], up={"ticker": "FICA"})]),
                 ("ideas", [dict(QUANT["ideas"][0], universe="")]), ("ideas", [dict(QUANT["ideas"][0], new=None)]),
                 ("ideas", [dict(QUANT["ideas"][0], new=[dict(QUANT["ideas"][0]["new"][0], invalid=None)])]),
                 ("ideas", [dict(QUANT["ideas"][0], open=[{"date": "2026-11-24", "sessions": 3, "rows": [{"ticker": "FICD"}]}])]),
                 ("ideas", [dict(QUANT["ideas"][0], closed={"n": "40"})]), ("ideas", [dict(QUANT["ideas"][0], record=None)]),
                 ("volatility", {"vix": "15"}), ("volatility", {"realised": [{"instrument": ""}]}),
                 ("correlations", {"window": 0, "pairs": []}),
                 ("correlations", {"window": 60, "pairs": [{"a": "x", "b": "y", "value": 1.2, "n": 60}]}),
                 ("technicals", [{"rsi14": 3}]), ("technicals", [{"instrument": "S&P 500", "rsi14": "61"}]),
                 ("earnings", [{"ticker": "FICC", "date": "02/12/2026"}]),
                 ("earnings", [{"ticker": "FICC", "date": "2026-12-02", "eps_estimate": "1.2"}]))
        for name, value in cases:
            with self.subTest(block=name, value=str(value)[:60]):
                self.assertBlocked("quant." + name, edition(**{name: value}))
        snapshot = edition()
        snapshot["quant"] = []
        self.assertBlocked("quant : objet attendu", snapshot)

    def test_unknown_sources(self):
        self.assertBlocked("quant.rotation.*source inconnue.*NOPE",
                           edition(rotation=[dict(QUANT["rotation"][0], source_ids=["NOPE"])]))
        self.assertBlocked("quant.curves.*source inconnue", edition(curves=dict(QUANT["curves"], source_ids=["NOPE"])))
        self.assertBlocked("quant.curves.*source_ids", edition(curves=dict(QUANT["curves"], source_ids="NOPE")))

    def test_sources_published_after_the_cutoff(self):
        snapshot = edition()
        snapshot["sources"][0].update(published_at="2026-12-01T08:00:30+01:00", retrieved_at="2026-12-01T08:04:00+01:00")
        self.assertBlocked("source publiée après le cutoff", snapshot)

    def test_nothing_dated_after_the_cutoff(self):
        late = (("horizons", [dict(QUANT["horizons"][0], asof="2026-12-01T08:00:01+01:00")]),
                ("horizons", [dict(QUANT["horizons"][0], refs={"5d": "2026-12-02"})]),
                ("curves", {"points": [dict(QUANT["curves"]["points"][0], asof="2026-12-02")]}),
                ("curves", {"slopes": [dict(QUANT["curves"]["slopes"][0], date="2026-12-02")]}),
                ("rotation", [dict(QUANT["rotation"][0], asof="2026-12-02")]),
                ("breadth", [dict(QUANT["breadth"][0], asof="2026-12-01T17:30:00+01:00")]),
                ("movers", [dict(QUANT["movers"][0], asof="2027-01-04")]),
                ("ideas", [dict(QUANT["ideas"][0], open=[dict(QUANT["ideas"][0]["open"][0], date="2027-01-04")])]),
                ("technicals", [dict(QUANT["technicals"][0], last_date="2026-12-03")]))
        for name, value in late:
            with self.subTest(block=name):
                self.assertBlocked("quant." + name + ".*après le cutoff", edition(**{name: value}))
        self.assertBlocked("quant.horizons.*date", edition(horizons=[dict(QUANT["horizons"][0], asof="hier")]))
        # a session of the cutoff day may be over before 8:00 (Tokyo): the day alone is accepted
        self.assertEqual(validate(edition(horizons=[dict(QUANT["horizons"][0], asof="2026-12-01")]), CFG), [])

    def test_last_session_of_a_horizon_row(self):
        row = QUANT["horizons"][0] | {"session": {"date": "2026-11-30", "close": 1, "change": -0.2, "reference_date": "2026-11-27"}}
        self.assertEqual(validate(edition(horizons=[row]), CFG), [])
        for session in ("texte", {"change": "0,2"}, {"change": 1, "date": "2026-12-02"}):
            self.assertBlocked("quant.horizons", edition(horizons=[row | {"session": session}]))

    def test_earnings_are_upcoming(self):
        self.assertBlocked("quant.earnings.*antérieure", edition(earnings=[dict(QUANT["earnings"][0], date="2026-11-30")]))

    def test_advice_guard_on_free_texts_only(self):
        self.assertBlocked("Recommandation interdite", edition(volatility=dict(QUANT["volatility"], note="il faut acheter")))
        movers = copy.deepcopy(QUANT["movers"])
        movers[0]["up"][0].update(name="Best Buy (fictive)", reason="EXEMPLE FICTIF : résultats trimestriels", source_ids=[SID])
        self.assertEqual(validate(edition(movers=movers), CFG), [])
        movers[0]["up"][0]["reason"] = "EXEMPLE FICTIF : conseil d'acheter"
        self.assertBlocked("Recommandation interdite", edition(movers=movers))
        movers[0]["up"][0]["reason"] = 3
        self.assertBlocked("quant.movers", edition(movers=movers))

    def test_company_names_are_not_advice(self):
        self.assertIsNone(find_advice("Best Buy publie ses résultats"))
        for text in ("best buy of the day", "Buy the dip", "Best Buy : acheter"):
            self.assertIsNotNone(find_advice(text), text)


class TestSourceIdsInProse(Base):
    """Never an internal source id in prose: flagged here, replaced by the organisation when rendered."""

    def test_flagged(self):
        snapshot = edition()
        sid = snapshot["sources"][9]["id"]
        snapshot["summary"][0]["text"] += " (" + sid + ")"
        warnings = validate(snapshot, CFG)
        self.assertEqual(warnings, ["summary[0].text : identifiant interne de source dans le texte (" + sid + ")"])
        snapshot["summary"][0]["text"] = "EXEMPLE FICTIF : hausse (RELAIS-1)"         # the id without its fingerprint
        self.assertEqual(validate(snapshot, CFG),
                         ["summary[0].text : identifiant interne de source dans le texte (RELAIS-1)"])

    def test_not_before_06(self):
        snapshot = copy.deepcopy(DEMO_V5)
        snapshot["summary"][0]["text"] += " (" + snapshot["sources"][9]["id"] + ")"
        self.assertEqual(validate(snapshot, CFG), [])

    def test_words_that_look_like_ids_are_left_alone(self):
        snapshot = json.loads(json.dumps(edition()).replace(DEMO_V5["sources"][9]["id"], "CAL"))
        snapshot["summary"][0]["text"] = "EXEMPLE FICTIF : calendrier chargé, local et vocal"
        self.assertEqual([w for w in validate(snapshot, CFG) if "identifiant interne" in w], [])


class TestInstrumentsOf04(Base):
    """``[instruments.extended_v4]`` joins the extended universe from 0.4 on, in the engine."""

    def with_gilt(self, snapshot):
        base = copy.deepcopy(next(m for m in snapshot["markets_ext"] if m["instrument"] == "UST 30Y"))
        base.update(instrument="Gilt 10Y", id="GB10Y")
        snapshot["markets_ext"].append(base)
        return snapshot

    def test_accepted_from_04_on(self):
        for demo in (DEMO_V4, DEMO_V5):
            snapshot = self.with_gilt(copy.deepcopy(demo))
            self.assertEqual(validate(snapshot, CFG), [])
            report = build_report(snapshot, CFG)
            self.assertIn("Gilt 10Y", report["provenance"])
            self.assertIn("Gilt 10Y", report["analytics"]["coverage"]["collected"])
            self.assertEqual(validate(snapshot), [])                              # default configuration
        self.assertBlocked("instrument inconnu", self.with_gilt(copy.deepcopy(DEMO_V3_FULL)))

    def test_coverage_of_03_unchanged(self):
        old = build_report(copy.deepcopy(DEMO_V3_FULL), CFG)["analytics"]["coverage"]["missing"]
        new = build_report(to_v04(DEMO_V3_FULL), CFG)["analytics"]["coverage"]["missing"]
        self.assertNotIn("Gilt 10 ans", old)
        self.assertIn("Gilt 10 ans", new)


class TestSubstitutes(Base):
    """A declared substitute stands in for an expected instrument not collected, and the report says so."""

    def book(self, change=0.4):
        markets = crossasset.all_markets(copy.deepcopy(DEMO_V5))
        del markets["US HY OAS"]
        markets["HYG"] = {"instrument": "HYG", "value": 80.0, "change_value": change, "change_unit": "%",
                          "asof": "2026-11-30T16:00:00-05:00"}
        return markets

    def cfg(self, **regime):
        return edition_config(deep_merge(deep_merge(CFG, HYG), {"regime": regime}))

    def test_default_substitute(self):
        reg = crossasset.regime(self.book(), self.cfg(), strict=True)
        self.assertEqual(reg["label"], "Appétit pour le risque")
        self.assertEqual(reg["inputs"]["US HY OAS"], -1)             # HYG up: spreads down
        self.assertEqual(reg["substituted"], [{"code": "US HY OAS", "by": "HYG",
                                               "label": "Écart de crédit HY (via HYG)"}])
        reg = crossasset.regime(self.book(-0.6), self.cfg(), strict=True)
        self.assertEqual((reg["label"], reg["inputs"]["US HY OAS"]), ("Mixte", 1))

    def test_undetermined_without_it(self):
        markets = self.book()
        del markets["HYG"]
        reg = crossasset.regime(markets, self.cfg(), strict=True)
        self.assertEqual((reg["label"], reg["rule"]), ("Indéterminé", "instrument non collecté : Crédit HY US (écart)"))
        self.assertEqual(reg["substituted"], [])
        self.assertEqual(crossasset.regime(self.book(None), self.cfg(), strict=True)["label"], "Indéterminé")

    def test_never_replaces_a_collected_instrument(self):
        markets = self.book() | {"US HY OAS": crossasset.all_markets(copy.deepcopy(DEMO_V5))["US HY OAS"]}
        self.assertEqual(crossasset.regime(markets, self.cfg(), strict=True)["substituted"], [])

    def test_unconfigured_substitute_is_ignored(self):
        reg = crossasset.regime(self.book(), CFG, strict=True)       # HYG is not an instrument of this configuration
        self.assertEqual(reg["label"], "Indéterminé")

    def test_configured_substitutes(self):
        cfg = self.cfg(substitutes={"VIX": {"code": "HYG", "sign": -1, "label": "VIX (approximation fictive)"}})
        markets = crossasset.all_markets(copy.deepcopy(DEMO_V5)) | {"HYG": self.book()["HYG"]}
        del markets["VIX"]
        reg = crossasset.regime(markets, cfg, strict=True)
        self.assertEqual([s["label"] for s in reg["substituted"]], ["VIX (approximation fictive)"])
        with self.assertRaisesRegex(ValueError, "Configuration invalide : substitut"):
            crossasset.regime(markets, self.cfg(substitutes={"VIX": {"code": "HYG", "sign": 2}}), strict=True)

    def test_comovements(self):
        cfg = self.cfg()
        cfg["comovements"] = [{"name": "Crédit", "expected": {"US HY OAS": -1, "S&P 500": 1}, "alternatives": ["autre"]}]
        move = crossasset.comovements(self.book(), cfg, strict=True)[0]
        self.assertEqual((move["match"], move["observed"]["US HY OAS"]), ("oui", -1))
        self.assertEqual(move["substituted"][0]["by"], "HYG")

    def test_older_editions_never_substitute(self):
        reg = crossasset.regime(self.book(), self.cfg())
        self.assertNotIn("substituted", reg)
        self.assertIsNone(reg["inputs"]["US HY OAS"])


if __name__ == "__main__":
    unittest.main()
