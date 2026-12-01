"""Schema 0.3 through the engine: routing, orchestration, report blocks, compatibility. Fictitious data."""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from market_intelligence import config, schema_v3
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import SCHEMA_VERSIONS, V03_KEYS, build_report, parse_time, validate
from market_intelligence.markdown import render_markdown
from market_intelligence.schema_v3 import validate_v3

from tests.helpers import DEMO, DEMO_V3, market, source, strip_v02, to_v03

_ENV = mock.patch.dict(os.environ)


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def vix():
    return {"instrument": "VIX", "value": 15.5, "unit": "", "data_type": "close", "asof_precision": "convention",
            "asof": "2026-11-13T16:15:00-05:00", "change_value": 0.52, "change_unit": "pts",
            "change_origin": "published", "verification": {"status": "single_source", "checks": []},
            "extract": "EXEMPLE FICTIF : VIX 15,50", "source_id": "DEMO-AGG"}


class TestRouting(unittest.TestCase):
    def setUp(self):
        self.d = copy.deepcopy(DEMO_V3)

    def test_versions(self):
        self.assertEqual(SCHEMA_VERSIONS, ("0.1", "0.2", "0.3"))
        self.assertEqual(V03_KEYS, ("markets_ext", "releases", "sectors", "opportunities", "cross_asset",
                                    "resolutions", "fx_rates"))
        d = copy.deepcopy(DEMO)
        d["schema_version"] = "0.4"
        with self.assertRaisesRegex(ValueError, "schema_version inconnu"):
            validate(d)

    def test_v03_blocks_require_v03(self):
        for key in V03_KEYS:
            for base in (DEMO, strip_v02(DEMO)):
                d = copy.deepcopy(base)
                d[key] = []
                with self.assertRaisesRegex(ValueError, 'Blocs 0.3 présents : schema_version "0.3" obligatoire',
                                            msg=key):
                    validate(d)

    def test_v03_without_version_names_v03(self):
        del self.d["schema_version"]
        self.d["markets_ext"] = []
        with self.assertRaisesRegex(ValueError, '"0.3" obligatoire'):
            validate(self.d)

    def test_v02_rules_still_apply_in_v03(self):
        del self.d["diagnostic"]
        with self.assertRaisesRegex(ValueError, "Diagnostic"):
            validate(self.d)
        d = copy.deepcopy(DEMO_V3)
        market(d, "UST 2Y")["change_unit"] = "%"
        with self.assertRaisesRegex(ValueError, "Unité de variation invalide : UST 2Y"):
            validate(d)


class TestCompatibility(unittest.TestCase):
    def test_demo_v3_has_no_warning(self):
        self.assertEqual(validate(DEMO_V3), [])

    def test_older_editions_still_valid(self):
        self.assertEqual(validate(DEMO), [])
        validate(strip_v02(DEMO))
        self.assertEqual(build_report(DEMO)["schema_version"], "0.2")
        self.assertEqual(build_report(strip_v02(DEMO))["schema_version"], "0.1")

    def test_v03_fields_are_ignored_before_v03(self):
        d = to_v03(DEMO)
        d["schema_version"] = "0.2"
        self.assertEqual(validate(d), [])

    def test_estimate_source_kind_accepted_in_v02(self):
        d = copy.deepcopy(DEMO)
        source(d, "DEMO")["kind"] = "estimate"
        self.assertEqual(validate(d), [])

    def test_markdown_renders_v03(self):
        self.assertIn("S&P 500", render_markdown(build_report(DEMO_V3)))


class TestRules(unittest.TestCase):
    def setUp(self):
        self.d = copy.deepcopy(DEMO_V3)

    def assertInvalid(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            validate(self.d)

    def test_edition_collection(self):
        del self.d["edition"]["collection"]["ended_at"]
        self.assertInvalid("collection.started_at et collection.ended_at obligatoires")

    def test_collection_after_cutoff_warns(self):
        self.d["edition"]["collection"].update(started_at="2026-11-16T08:14:00+01:00",
                                               ended_at="2026-11-16T08:19:00+01:00")
        self.assertEqual(validate(self.d), ["recherche terminée après le cutoff "
                                            "(données arrêtées à 8h00, collecte jusqu'à 8h19)"])

    def test_collection_log(self):
        self.d["edition"]["collection"]["log"][0]["status"] = "réussi"
        self.assertInvalid("Journal de collecte")

    def test_source_fields(self):
        del source(self.d, "DEMO-CAL")["read_mode"]
        self.assertInvalid("Source DEMO-CAL : mode de lecture")
        self.d = copy.deepcopy(DEMO_V3)
        del source(self.d, "DEMO")["kind"]
        self.assertInvalid("Source DEMO : type")

    def test_market_fields(self):
        del market(self.d, "CAC 40")["data_type"]
        self.assertInvalid("CAC 40 : type de donnée")
        self.d = copy.deepcopy(DEMO_V3)
        market(self.d, "Brent")["contract"] = None
        self.assertInvalid("Brent : échéance du contrat")

    def test_unavailable_market_needs_no_provenance(self):
        self.assertIsNone(market(self.d, "WTI")["value"])
        self.assertNotIn("data_type", market(self.d, "WTI"))
        validate(self.d)

    def test_confirmed_without_evidence(self):
        market(self.d, "S&P 500")["verification"]["status"] = "confirmed"
        self.assertInvalid("S&P 500 : donnée non vérifiée présentée comme confirmée")
        self.d = copy.deepcopy(DEMO_V3)
        market(self.d, "EUR/USD")["verification"]["checks"][0]["agrees"] = False
        self.assertInvalid("EUR/USD : donnée non vérifiée présentée comme confirmée")

    def test_point_in_time(self):
        source(self.d, "DEMO-AGG")["published_at"] = "2026-11-16T08:05:00+01:00"
        source(self.d, "DEMO-AGG")["retrieved_at"] = "2026-11-16T08:10:00+01:00"
        self.assertInvalid("^source publiée après le cutoff : DEMO-AGG$")

    def test_point_in_time_agenda_only_warns(self):
        cal = source(self.d, "DEMO-CAL")
        cal.update(published_at="2026-11-16T08:05:00+01:00", published_precision="exact",
                   retrieved_at="2026-11-16T08:10:00+01:00")
        self.assertEqual(validate(self.d), ["source publiée après le cutoff, citée seulement par l'agenda : DEMO-CAL"])

    def test_freshness_warning_is_not_duplicated(self):
        market(self.d, "Gold")["asof"] = "2026-11-12T08:00:00+01:00"
        self.assertEqual(validate(self.d), ["Gold : donnée ancienne (96 h, seuil 72 h)"])
        old = copy.deepcopy(DEMO)
        market(old, "Gold")["asof"] = "2026-11-12T08:00:00+01:00"
        self.assertEqual(validate(old), ["Gold : cotation ancienne (96 h)"])

    def test_explicit_configuration(self):
        cfg = copy.deepcopy(load_config())
        cfg["instruments"]["core"]["S&P 500"]["freshness_hours"] = 1
        warnings = validate(self.d, cfg=cfg)
        self.assertEqual(warnings, ["S&P 500 : donnée ancienne (58 h, seuil 1 h)"])
        sources = {s["id"]: s for s in self.d["sources"]}
        cutoff = parse_time(self.d["edition"]["asof"])
        self.assertEqual(validate_v3(self.d, sources, cutoff, cfg), warnings)

    def test_default_configuration_follows_mi_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "override.toml"
            path.write_text('[instruments.core."S&P 500"]\nfreshness_hours = 2\n', encoding="utf-8")
            os.environ[config.ENV_VAR] = str(path)
            reset_cache()
            try:
                self.assertEqual(validate(self.d), ["S&P 500 : donnée ancienne (58 h, seuil 2 h)"])
            finally:
                os.environ.pop(config.ENV_VAR, None)
                reset_cache()
        self.assertEqual(validate(self.d), [])

    def test_future_module_hooks_are_empty(self):
        self.assertEqual(schema_v3.MODULE_CHECKS, [])

    def test_source_needs_origin_or_publisher(self):
        press = source(self.d, "DEMO-PRESS")
        press.pop("origin", None)
        press["title"] = "S&P 500 et taux : dépêche sans organisme (EXEMPLE FICTIF)"
        self.assertInvalid("Source DEMO-PRESS : origine \\(origin\\) ou titre au format « Organisme - titre »")

    def test_one_host_without_declared_origins_is_one_origin(self):
        # the demo sources share example.org: without declared origins, EUR/USD loses its second origin
        for sid in ("DEMO-AGG", "DEMO-PRESS"):
            source(self.d, sid).pop("origin", None)
        self.assertInvalid("EUR/USD : donnée non vérifiée présentée comme confirmée")

    def test_summary_cross_check_is_not_evidence(self):
        self.d["sources"].append({"id": "DEMO-SUM", "kind": "press", "title": "Bloomberg - Résumé (EXEMPLE FICTIF)",
                                  "url": "https://bloomberg.example/sum", "published_at": "2026-11-14T08:00:00+01:00",
                                  "retrieved_at": "2026-11-16T07:50:00+01:00", "read_mode": "summary"})
        market(self.d, "S&P 500")["verification"] = {"status": "confirmed", "discrepancy": None, "checks": [
            {"source_id": "DEMO-SUM", "value": 1000.5, "asof": "2026-11-13T16:00:00-05:00", "agrees": True}]}
        self.assertInvalid("S&P 500 : donnée non vérifiée présentée comme confirmée")
        market(self.d, "S&P 500")["verification"]["status"] = "single_source"
        market(self.d, "S&P 500")["changes"]["1w"]["source_id"] = "DEMO-SUM"
        self.assertInvalid("S&P 500 : variation 1w : source DEMO-SUM lue en résumé")

    def test_point_in_time_same_day_or_unknown_publication_warns(self):
        agg = source(self.d, "DEMO-AGG")
        agg.update(published_at="2026-11-16T00:00:00+01:00", published_precision="date")
        self.assertEqual(validate(self.d), ["source publiée le jour du cutoff, heure inconnue : DEMO-AGG"])
        del agg["published_at"]
        del agg["published_precision"]
        self.assertEqual(validate(self.d),
                         ["source sans date de publication, contrôle point-in-time impossible : DEMO-AGG"])

    def test_point_in_time_covers_fx_rates(self):
        self.d["sources"].append({"id": "LATE", "kind": "official", "title": "Banque fictive - Taux (EXEMPLE FICTIF)",
                                  "url": "https://late.example/fx", "published_at": "2026-11-16T14:15:00+01:00",
                                  "retrieved_at": "2026-11-16T14:20:00+01:00", "read_mode": "verbatim"})
        self.d["fx_rates"] = [{"pair": "EUR/USD", "value": 1.12, "source_id": "LATE"}]
        self.assertInvalid("^source publiée après le cutoff : LATE$")


class TestMarketsExt(unittest.TestCase):
    """markets_ext follows the provenance rules of markets until crossasset adds its own."""

    def setUp(self):
        self.d = copy.deepcopy(DEMO_V3)

    def assertInvalid(self, pattern, *items):
        self.d["markets_ext"] = list(items)
        with self.assertRaisesRegex(ValueError, pattern):
            validate(self.d)

    def test_valid(self):
        self.d["markets_ext"] = [vix(), {"instrument": "DAX", "value": None}]
        self.assertEqual(validate(self.d), [])

    def test_observation_rules_apply(self):
        self.assertInvalid("^VIX : source inconnue \\(NOPE\\)$", dict(vix(), source_id="NOPE"))
        self.assertInvalid("VIX : donnée non vérifiée présentée comme confirmée",
                           dict(vix(), verification={"status": "confirmed", "checks": []}))
        self.assertInvalid("VIX : heure d'observation \\(asof\\) absente", dict(vix(), asof=None))
        self.assertInvalid("VIX : cotation non numérique", dict(vix(), value="15,5"))
        self.assertInvalid("VIX : variations \\(changes\\)", dict(vix(), changes=[{"value": 1}]))
        late = dict(vix(), asof="2026-11-16T08:30:00+01:00")
        self.assertInvalid("VIX : observation après cutoff", late)

    def test_malformed_entries(self):
        self.d["markets_ext"] = {"VIX": vix()}
        with self.assertRaisesRegex(ValueError, "^Marchés étendus \\(markets_ext\\) : liste attendue$"):
            validate(self.d)
        self.assertInvalid("^Marchés étendus, entrée 2 : instrument absent$", vix(), {"value": 1.0})
        self.assertInvalid("^Marchés étendus, entrée 1 : instrument absent$", "VIX")

    def test_instruments(self):
        self.assertInvalid("^Bitcoin fictif : instrument inconnu de la configuration$",
                           {"instrument": "Bitcoin fictif", "value": 1, "source_id": "NOPE"})
        self.assertInvalid("^Bitcoin fictif : instrument inconnu de la configuration$",
                           {"instrument": "Bitcoin fictif", "value": None})
        self.assertInvalid("^Marchés étendus : instrument en double : VIX$", vix(), vix())
        self.assertInvalid("^Marchés étendus : S&P 500 figure déjà dans le tableau des marchés \\(markets\\)$",
                           {"instrument": "S&P 500", "value": 1.0, "source_id": "DEMO-OFF", "asof_precision": "exact"})

    def test_report_provenance_cannot_be_overwritten(self):
        self.d["markets_ext"] = [{"instrument": "S&P 500", "value": 1.0, "source_id": "DEMO-OFF"}]
        with self.assertRaisesRegex(ValueError, "S&P 500 figure déjà"):
            build_report(self.d)


class TestReport(unittest.TestCase):
    def test_v03_report_blocks_default_empty(self):
        for snapshot in (DEMO, strip_v02(DEMO), DEMO_V3):
            r = build_report(snapshot)
            self.assertEqual((r["markets_ext"], r["releases"], r["sectors"], r["resolutions"], r["fx_rates"]),
                             ([], [], [], [], []))
            self.assertEqual((r["opportunities"], r["cross_asset"]), ({}, {}))
        self.assertEqual(build_report(DEMO)["provenance"], {})

    def test_v03_blocks_are_carried(self):
        d = copy.deepcopy(DEMO_V3)
        d["markets_ext"] = [vix()]
        d["sectors"] = [{"name": "Énergie"}]
        d["opportunities"] = {"status": "none", "statement": "EXEMPLE FICTIF : aucune configuration"}
        d["fx_rates"] = [{"pair": "EUR/USD", "value": 1.1, "source_id": "DEMO-OFF"}]
        r = build_report(d)
        self.assertEqual(r["markets_ext"][0]["instrument"], "VIX")
        self.assertEqual(r["sectors"], [{"name": "Énergie"}])
        self.assertEqual(r["opportunities"]["status"], "none")
        self.assertEqual(r["fx_rates"][0]["pair"], "EUR/USD")
        self.assertEqual(r["provenance"]["VIX"]["data_class"], "agrégateur")

    def test_provenance(self):
        p = build_report(DEMO_V3)["provenance"]
        valued = [m["instrument"] for m in DEMO_V3["markets"] if m.get("value") is not None]
        self.assertEqual(list(p), valued)
        self.assertNotIn("WTI", p)
        self.assertEqual(p["UST 2Y"], {"confidence": {"level": "élevée", "reasons": ["source officielle, heure conventionnelle"]},
                                       "data_class": "officielle", "origins": ["Banque centrale fictive"]})
        self.assertEqual(p["EUR/USD"]["confidence"]["level"], "élevée")
        self.assertEqual(p["EUR/USD"]["origins"], ["Agrégateur fictif", "Agence fictive"])
        self.assertEqual(p["S&P 500"]["confidence"], {"level": "moyenne", "reasons": ["une seule origine : Agrégateur fictif"]})
        self.assertEqual(p["S&P 500"]["data_class"], "agrégateur")
        self.assertEqual(p["Gold"]["confidence"]["level"], "faible")
        self.assertIn("agrégateur seul, heure estimée", p["Gold"]["confidence"]["reasons"])

    def test_report_keeps_v02_contract(self):
        r = build_report(DEMO_V3)
        self.assertEqual(r["schema_version"], "0.3")
        self.assertFalse(r["orders_enabled"])
        self.assertTrue(r["research_only"])
        self.assertEqual(r["quality_warnings"], [])
        self.assertEqual(r["edition"]["collection"]["ended_at"], "2026-11-16T07:58:00+01:00")


if __name__ == "__main__":
    unittest.main()
