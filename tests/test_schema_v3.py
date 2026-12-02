"""Schema 0.3 through the engine: routing, orchestration, report blocks, compatibility. Fictitious data."""
import copy
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from market_intelligence import config, schema_v3
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import SCHEMA_VERSIONS, V03_KEYS, build_report, parse_time, validate
from market_intelligence.markdown import render_markdown
from market_intelligence.schema_v3 import validate_v3

from tests.helpers import DEMO, DEMO_V3, DEMO_V3_FULL, market, source, strip_v02, to_v03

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


def scenario(key, probability):
    """One complete fictitious scenario (§2.6)."""
    return {"hypothesis": "EXEMPLE FICTIF : trajectoire " + key, "catalysts": ["EXEMPLE FICTIF : emploi"],
            "triggers": [{"indicator": "Emploi fictif", "condition": "> consensus"}],
            "horizon": "EXEMPLE FICTIF : jusqu'au comité du 20/11", "horizon_end": "2026-11-20",
            "assets": ["UST 2Y", "EUR/USD"], "impacts": "EXEMPLE FICTIF : taux courts en hausse",
            "confirmations": ["EXEMPLE FICTIF : dollar en hausse"], "invalidation": "EXEMPLE FICTIF : emploi faible",
            "probability": probability, "rationale": "EXEMPLE FICTIF : base de calcul décrite en détail",
            "source_ids": ["DEMO-PRESS"]}


def with_scenarios(snapshot, probabilities=(50, 30, 20)):
    """A copy of ``snapshot`` whose three risks carry the three scenarios."""
    new = copy.deepcopy(snapshot)
    for risk in new["risks"]:
        risk["scenarios"] = {key: scenario(key, p) for key, p in zip(("central", "favorable", "adverse"),
                                                                    probabilities)}
    return new


# A verified, fictitious statement observed the evening before the 8:00 cutoff, base EUR.
STATEMENT = {"status": "verified", "nav": 1000, "cash": 0, "asof": "2026-11-15T22:00:00+01:00",
             "base_currency": "EUR", "realtime": False,
             "positions": [{"ticker": "FICT-EQ1", "quantity": 10, "market_value": 1000, "currency": "EUR",
                            "sector": "Technologie", "asset_class": "Actions"}]}
RATE = {"pair": "EURUSD", "rate": 1.10, "source_id": "DEMO-OFF", "asof": "2026-11-13T16:00:00+01:00"}


class TestRouting(unittest.TestCase):
    def setUp(self):
        self.d = copy.deepcopy(DEMO_V3)

    def test_versions(self):
        self.assertEqual(SCHEMA_VERSIONS, ("0.1", "0.2", "0.3", "0.4", "0.5", "0.6"))
        self.assertEqual(V03_KEYS, ("markets_ext", "releases", "sectors", "opportunities", "cross_asset",
                                    "resolutions", "fx_rates"))
        d = copy.deepcopy(DEMO)
        d["schema_version"] = "0.9"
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

    def test_risk_scenarios_require_v03(self):
        # a scenarios block is validated only in 0.3: an earlier edition may not carry one unchecked
        for base in (DEMO, strip_v02(DEMO)):
            d = copy.deepcopy(base)
            d["risks"][1]["scenarios"] = with_scenarios(DEMO_V3)["risks"][1]["scenarios"]
            with self.assertRaisesRegex(ValueError, r'Blocs 0\.3 présents \(risks\[\]\.scenarios\) : '
                                                    r'schema_version "0\.3" obligatoire'):
                validate(d)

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

    def test_module_checks_are_wired(self):
        self.assertEqual([block for block, _check in schema_v3.MODULE_CHECKS],
                         ["releases", "cross_asset", "scenarios", "sectors", "opportunities", "resolutions",
                          "portfolio"])
        self.assertTrue(all(callable(check) for _block, check in schema_v3.MODULE_CHECKS))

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
    """markets_ext goes through crossasset.check_markets_ext once: its own rules, then those of markets."""

    def setUp(self):
        self.d = copy.deepcopy(DEMO_V3)

    def assertInvalid(self, pattern, *items):
        self.d["markets_ext"] = list(items)
        with self.assertRaisesRegex(ValueError, pattern):
            validate(self.d)

    def test_valid(self):
        self.d["markets_ext"] = [vix(), {"instrument": "DAX", "value": None, "status": "unavailable"}]
        self.assertEqual(validate(self.d), [])

    def test_observation_rules_apply(self):
        self.assertInvalid("^markets_ext VIX : source inconnue \\(NOPE\\)$", dict(vix(), source_id="NOPE"))
        self.assertInvalid("^markets_ext VIX : donnée non vérifiée présentée comme confirmée$",
                           dict(vix(), verification={"status": "confirmed", "checks": []}))
        self.assertInvalid("^markets_ext VIX : heure d'observation \\(asof\\) absente$", dict(vix(), asof=None))
        self.assertInvalid("^markets_ext VIX : cotation non numérique$", dict(vix(), value="15,5"))
        self.assertInvalid("^markets_ext VIX : variations \\(changes\\)", dict(vix(), changes=[{"value": 1}]))
        late = dict(vix(), asof="2026-11-16T08:30:00+01:00")
        self.assertInvalid("^markets_ext VIX : observation après cutoff$", late)
        self.assertInvalid("^markets_ext VIX : unité de variation invalide", dict(vix(), change_unit="%"))

    def test_missing_value_is_marked_unavailable(self):
        # crossasset rule absent from the former schema_v3 pass: no change, no silent gap
        self.assertInvalid("^markets_ext DAX : valeur absente : statut unavailable obligatoire$",
                           {"instrument": "DAX", "value": None})
        self.assertInvalid("^markets_ext DAX : variation sans valeur$",
                           {"instrument": "DAX", "value": None, "status": "unavailable", "change_value": 0.3})

    def test_malformed_entries(self):
        for block in ({"VIX": vix()}, {}, "", 0):
            self.d["markets_ext"] = block
            with self.assertRaisesRegex(ValueError, "^markets_ext : liste attendue$", msg=repr(block)):
                validate(self.d)
        self.assertInvalid("^markets_ext, entrée 2 : instrument absent$", vix(), {"value": 1.0})
        self.assertInvalid("^markets_ext, entrée 1 : instrument absent$", "VIX")

    def test_instruments(self):
        self.assertInvalid("^markets_ext : instrument inconnu de la configuration : Bitcoin fictif$",
                           {"instrument": "Bitcoin fictif", "value": 1, "source_id": "NOPE"})
        self.assertInvalid("^markets_ext : instrument inconnu de la configuration : Bitcoin fictif$",
                           {"instrument": "Bitcoin fictif", "value": None})
        self.assertInvalid("^markets_ext : instrument en double : VIX$", vix(), vix())
        self.assertInvalid("^markets_ext : S&P 500 figure déjà dans le tableau des marchés \\(markets\\)$",
                           {"instrument": "S&P 500", "value": 1.0, "source_id": "DEMO-OFF", "asof_precision": "exact"})

    def test_warnings_are_not_repeated(self):
        self.d["markets_ext"] = [dict(vix(), asof="2026-11-10T16:15:00-05:00")]
        warnings = validate(self.d)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertRegex(warnings[0], "^markets_ext VIX : donnée ancienne")

    def test_report_provenance_cannot_be_overwritten(self):
        self.d["markets_ext"] = [{"instrument": "S&P 500", "value": 1.0, "source_id": "DEMO-OFF"}]
        with self.assertRaisesRegex(ValueError, "S&P 500 figure déjà"):
            build_report(self.d)


class TestModuleWiring(unittest.TestCase):
    """Each 0.3 module check runs through engine.validate (schema_v3.MODULE_CHECKS)."""

    def setUp(self):
        self.d = copy.deepcopy(DEMO_V3)

    def assertInvalid(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            validate(self.d)

    def test_releases(self):
        self.d["releases"] = [{"id": "FICT-REL"}]
        self.assertInvalid("^Publication FICT-REL : champ indicator vide$")
        self.d["releases"] = "FICT-REL"
        self.assertInvalid("^Publications macro \\(releases\\) : liste attendue$")

    def test_cross_asset_readings(self):
        self.d["cross_asset"] = {"readings": [{"kind": "rumeur", "text": "EXEMPLE FICTIF"}]}
        self.assertInvalid("^Lecture cross-asset 1 : nature \\(kind\\) absente ou inconnue$")

    def test_scenarios(self):
        self.d = with_scenarios(DEMO_V3, probabilities=(50, 30, 19))
        self.assertInvalid("Risque « Inflation » : somme des probabilités égale à 99, 100 attendu")
        self.d = with_scenarios(DEMO_V3)
        self.assertEqual(validate(self.d), [])
        self.d["risks"][0]["scenarios"]["central"]["horizon_end"] = "2026-11-01"
        self.assertInvalid("Risque « Inflation », scénario central")

    def test_one_scenarios_block_makes_all_mandatory(self):
        self.d["risks"][0]["scenarios"] = with_scenarios(DEMO_V3)["risks"][0]["scenarios"]
        self.assertInvalid("^Risque « Intelligence artificielle » : bloc scenarios obligatoire")
        self.d = copy.deepcopy(DEMO_V3)
        self.d["risks"][2]["scenarios"] = None
        self.assertInvalid("^Risque « Inflation » : bloc scenarios obligatoire")

    def test_edition_without_any_scenarios_block_is_accepted(self):
        # transitional: a 0.3 edition written without scenarios keeps its 0.2 risks (see schema_v3._scenarios)
        self.assertTrue(all("scenarios" not in risk for risk in DEMO_V3["risks"]))
        self.assertEqual(validate(self.d), [])

    def test_sectors(self):
        self.d["sectors"] = "Énergie"
        self.assertInvalid("^Secteurs \\(sectors\\) : liste attendue$")

    def test_opportunities(self):
        self.d["opportunities"] = {"status": "peut-être"}
        self.assertInvalid("^Opportunités : statut invalide \\(none ou some\\)$")

    def test_resolutions(self):
        self.d["resolutions"] = [{"forecast_id": "pas-un-identifiant", "outcome": "central"}]
        self.assertInvalid("^Résolution 1 : identifiant d'anticipation invalide")

    def test_portfolio(self):
        self.d["portfolio"] = copy.deepcopy(STATEMENT)
        self.d["fx_rates"] = [RATE]
        self.assertEqual(validate(self.d), [])
        self.d["fx_rates"] = [dict(RATE, asof="2026-11-16T09:00:00+01:00")]
        self.assertInvalid("taux observé après le cutoff")

    def test_module_warnings_reach_the_report(self):
        self.d = with_scenarios(DEMO_V3)
        self.d["risks"][0]["scenarios"]["central"]["assets"] = []
        expected = ["Risque « Inflation », scénario central : actifs concernés non précisés"]
        self.assertEqual(validate(self.d), expected)
        self.assertEqual(build_report(self.d)["quality_warnings"], expected)


class TestAdviceGuard(unittest.TestCase):
    """0.3: no recommendation in any written text, with the path of the field."""

    PATHS = (("diagnostic", "text"), ("summary", 3, "text"), ("macro", 1, "text"), ("cross_signal",),
             ("risks", 0, "title"), ("risks", 1, "trigger"), ("risks", 2, "invalidation"),
             ("risks", 0, "upside"), ("risks", 1, "downside"), ("events", 2, "impact"),
             ("events", 0, "title"), ("agenda", 1, "title"))

    @staticmethod
    def put(snapshot, path, text):
        holder = snapshot
        for step in path[:-1]:
            holder = holder[step]
        holder[path[-1]] = text

    @staticmethod
    def dotted(path):
        return "".join("[" + str(s) + "]" if isinstance(s, int) else ("." if n else "") + s
                       for n, s in enumerate(path))

    def test_every_written_text_is_guarded(self):
        for path in self.PATHS:
            with self.subTest(path=path):
                d = copy.deepcopy(DEMO_V3)
                self.put(d, path, "EXEMPLE FICTIF : il faudrait acheter maintenant")
                with self.assertRaisesRegex(ValueError, "^Recommandation interdite dans "
                                            + re.escape(self.dotted(path)) + " : acheter$"):
                    validate(d)

    def test_accents_and_case_are_normalised(self):
        d = copy.deepcopy(DEMO_V3)
        d["cross_signal"] = "EXEMPLE FICTIF : Alléger le risque"
        with self.assertRaisesRegex(ValueError, "^Recommandation interdite dans cross_signal : alleger$"):
            validate(d)

    # Texts of the complete demo that the report prints and no other rule reads: the morning band, the
    # move of a stock to watch, the label and notes of a market (valued or not), the edition notes, labels.
    MORE_PATHS = (("morning", 0, "label"), ("morning", 1, "value_text"), ("morning", 2, "note"),
                  ("watchlist", 0, "name"), ("watchlist", 1, "move_text"), ("markets", 10, "status_label"),
                  ("markets", 11, "notes"), ("markets_ext", 10, "notes"), ("markets_ext", 11, "status_label"),
                  ("edition", "notes"), ("summary", 0, "theme"), ("macro", 0, "section"),
                  ("releases", 0, "indicator"), ("releases", 1, "zone"), ("releases", 2, "period"))

    def test_every_printed_text_of_the_complete_demo_is_guarded(self):
        for path in self.MORE_PATHS:
            with self.subTest(path=path):
                d = copy.deepcopy(DEMO_V3_FULL)
                holder = d
                for step in path[:-1]:
                    holder = holder[step]
                self.put(d, path, (holder.get(path[-1]) or "EXEMPLE FICTIF") + " : il faudrait acheter")
                with self.assertRaisesRegex(ValueError, "^Recommandation interdite dans "
                                            + re.escape(self.dotted(path)) + " : acheter$"):
                    validate(d)

    def test_market_wording_is_not_advice(self):
        d = copy.deepcopy(DEMO_V3)
        d["cross_signal"] = "EXEMPLE FICTIF : un sell-off des valeurs de croissance pourrait se prolonger"
        d["events"][0]["impact"] = "EXEMPLE FICTIF : programme de buyback"
        self.assertEqual(validate(d), [])

    def test_earlier_editions_keep_their_rules(self):
        # the extended guard is a 0.3 rule: 0.1 and 0.2 editions validate as before
        for base in (DEMO, strip_v02(DEMO)):
            d = copy.deepcopy(base)
            d["risks"][0]["title"] = "EXEMPLE FICTIF : acheter"
            validate(d)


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
        sector = {"name": "Énergie", "catalysts": ["EXEMPLE FICTIF : réunion des pays producteurs"], "risks": [],
                  "exposed": [], "nature": "indetermine", "source_ids": ["DEMO-PRESS"]}
        d["sectors"] = [sector]          # a valid sector: the block is validated since sectors is wired
        d["opportunities"] = {"status": "none", "statement": "EXEMPLE FICTIF : aucune configuration"}
        d["fx_rates"] = [{"pair": "EUR/USD", "value": 1.1, "source_id": "DEMO-OFF"}]
        r = build_report(d)
        self.assertEqual(r["markets_ext"][0]["instrument"], "VIX")
        self.assertEqual(r["sectors"], [sector])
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
