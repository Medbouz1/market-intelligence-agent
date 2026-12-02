"""Risk scenarios of schema 0.3: three paths, optional probabilities, view and most likely path. Fictitious data."""
import copy
import os
import unittest
from unittest import mock

from market_intelligence import config, schema_v3
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import parse_time, validate
from market_intelligence.fmt import NB
from market_intelligence.scenarios import (
    KEYS, LABELS, LEGACY_NOTE, NO_PROBABILITY_NOTE, check_scenarios, most_likely, scenario_view,
)

from tests.helpers import DEMO, DEMO_V3

V2, V3 = DEMO["schema_version"], DEMO_V3["schema_version"]
_ENV = mock.patch.dict(os.environ)


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def scenario(key, probability=None):
    """One complete fictitious scenario; the rationale is given only with a probability."""
    return {
        "hypothesis": "EXEMPLE FICTIF : hypothèse du " + LABELS[key].lower(),
        "catalysts": ["EXEMPLE FICTIF : publication de l'emploi"],
        "triggers": [{"indicator": "Emploi US (NFP)", "condition": "> consensus"}],
        "horizon": "EXEMPLE FICTIF : jusqu'au comité du 20/11",
        "horizon_end": "2026-11-20",
        "assets": ["UST 2Y", "EUR/USD"],
        "impacts": "EXEMPLE FICTIF : taux courts en hausse",
        "confirmations": ["EXEMPLE FICTIF : dollar en hausse le même jour"],
        "invalidation": "EXEMPLE FICTIF : emploi nettement sous le consensus",
        "probability": probability,
        "rationale": "EXEMPLE FICTIF : base de calcul décrite en détail" if probability is not None else None,
        "source_ids": ["DEMO-PRESS"],
    }


PROBABILITIES = {"central": 50, "favorable": 30, "adverse": 20}


def with_scenarios(snapshot, probabilities=PROBABILITIES):
    """A copy of ``snapshot`` whose three risks carry the three scenarios."""
    new = copy.deepcopy(snapshot)
    for risk in new["risks"]:
        risk["scenarios"] = {key: scenario(key, (probabilities or {}).get(key)) for key in KEYS}
    return new


class Base(unittest.TestCase):
    def setUp(self):
        self.d = with_scenarios(DEMO_V3)
        self.cfg = load_config()

    def sc(self, key="central", risk=0):
        return self.d["risks"][risk]["scenarios"][key]

    def check(self):
        sources = {s["id"]: s for s in self.d["sources"]}
        return check_scenarios(self.d, sources, parse_time(self.d["edition"]["asof"]), self.cfg)

    def assertInvalid(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            self.check()


class TestConstants(unittest.TestCase):
    def test_keys_and_labels(self):
        self.assertEqual(KEYS, ("central", "favorable", "adverse"))
        self.assertEqual(LABELS, {"central": "Scénario central", "favorable": "Scénario favorable",
                                  "adverse": "Scénario défavorable"})
        self.assertEqual(NO_PROBABILITY_NOTE, "Probabilités non estimées : base insuffisante pour les chiffrer.")


class TestBlock(Base):
    def test_valid_scenarios_give_no_warning(self):
        self.assertEqual(self.check(), [])

    def test_valid_without_probabilities(self):
        self.d = with_scenarios(DEMO_V3, probabilities=None)
        self.assertEqual(self.check(), [])

    def test_block_required(self):
        del self.d["risks"][1]["scenarios"]
        self.assertInvalid("Risque « Intelligence artificielle » : bloc scenarios obligatoire")

    def test_block_must_be_an_object(self):
        for bad in (None, [], "central"):
            self.d["risks"][0]["scenarios"] = bad
            self.assertInvalid("Risque « Inflation » : bloc scenarios obligatoire")

    def test_each_scenario_required(self):
        for key in KEYS:
            self.d = with_scenarios(DEMO_V3)
            del self.d["risks"][0]["scenarios"][key]
            self.assertInvalid("Risque « Inflation » : " + LABELS[key].lower() + " manquant")

    def test_unknown_scenario_key(self):
        self.d["risks"][0]["scenarios"]["défavorable"] = scenario("adverse")
        self.assertInvalid("Risque « Inflation » : scénario inconnu : défavorable")

    def test_scenario_must_be_an_object(self):
        self.d["risks"][0]["scenarios"]["adverse"] = "EXEMPLE FICTIF"
        self.assertInvalid("Risque « Inflation », scénario défavorable : objet attendu")

    def test_risk_without_title_is_numbered(self):
        self.d["risks"][2]["title"] = ""
        del self.d["risks"][2]["scenarios"]
        self.assertInvalid("Risque 3 : bloc scenarios obligatoire")

    def test_risk_must_be_an_object(self):
        self.d["risks"][1] = "EXEMPLE FICTIF"
        self.assertInvalid("Risque 2 : objet attendu")


class TestScenarioFields(Base):
    def test_hypothesis_required(self):
        for bad in ("", "   ", None, 3):
            self.sc()["hypothesis"] = bad
            self.assertInvalid("Risque « Inflation », scénario central : hypothèse vide \\(hypothesis\\)")

    def test_triggers_required(self):
        for bad in (None, [], "Emploi US > consensus", {"indicator": "x", "condition": "y"}):
            self.sc("favorable")["triggers"] = bad
            self.assertInvalid("scénario favorable : au moins un déclencheur mesurable obligatoire \\(triggers\\)")

    def test_trigger_needs_indicator_and_condition(self):
        for bad in ({"indicator": "", "condition": "> 4 %"}, {"indicator": "Inflation"},
                    {"condition": "> 4 %"}, {"indicator": "Inflation", "condition": " "}, "Inflation > 4 %"):
            self.sc()["triggers"] = [{"indicator": "Emploi US (NFP)", "condition": "> consensus"}, bad]
            self.assertInvalid("scénario central : déclencheur 2 incomplet \\(indicator et condition obligatoires\\)")

    def test_invalidation_required(self):
        for bad in ("", None):
            self.sc("adverse")["invalidation"] = bad
            self.assertInvalid("scénario défavorable : invalidation vide \\(invalidation\\)")

    def test_horizon_required(self):
        self.sc()["horizon"] = " "
        self.assertInvalid("scénario central : horizon vide \\(horizon\\)")

    def test_horizon_end_iso_date(self):
        for bad in ("20/11/2026", "2026-11-2", "2026-13-01", "2026-02-30", "2026-11-20T00:00:00+01:00",
                    None, 20261120):
            self.sc()["horizon_end"] = bad
            self.assertInvalid("scénario central : date de fin d'horizon invalide, AAAA-MM-JJ attendu \\(horizon_end\\)")

    def test_horizon_end_not_before_edition(self):
        self.sc()["horizon_end"] = "2026-11-15"
        self.assertInvalid("scénario central : fin d'horizon 2026-11-15 antérieure à l'édition du 2026-11-16")

    def test_horizon_end_on_edition_day_allowed(self):
        self.sc()["horizon_end"] = "2026-11-16"
        self.assertEqual(self.check(), [])

    def test_assets_empty_or_absent_warns(self):
        self.sc()["assets"] = []
        del self.sc("adverse", risk=2)["assets"]
        self.assertEqual(self.check(), [
            "Risque « Inflation », scénario central : actifs concernés non précisés",
            "Risque « Énergie », scénario défavorable : actifs concernés non précisés",
        ])

    def test_assets_list_of_texts(self):
        for bad in ("UST 2Y", ["UST 2Y", ""], [1], {"UST 2Y": 1}):
            self.sc()["assets"] = bad
            self.assertInvalid("scénario central : assets doit être une liste de textes non vides")

    def test_catalysts_and_confirmations_lists_of_texts(self):
        for field in ("catalysts", "confirmations"):
            for bad in ("EXEMPLE FICTIF", [""], [None], [2]):
                self.d = with_scenarios(DEMO_V3)
                self.sc("favorable")[field] = bad
                self.assertInvalid("scénario favorable : " + field + " doit être une liste de textes non vides")

    def test_catalysts_and_confirmations_optional(self):
        for key in KEYS:
            del self.sc(key)["catalysts"]
            self.sc(key)["confirmations"] = []
        self.assertEqual(self.check(), [])

    def test_impacts_and_rationale_are_texts(self):
        for field in ("impacts", "rationale"):
            self.d = with_scenarios(DEMO_V3)
            self.sc()[field] = ["EXEMPLE FICTIF"]
            self.assertInvalid("scénario central : " + field + " doit être un texte")

    def test_impacts_optional(self):
        del self.sc()["impacts"]
        self.assertEqual(self.check(), [])

    def test_source_ids_known(self):
        self.sc()["source_ids"] = ["DEMO-PRESS", "NOPE", {"id": "x"}]
        self.assertInvalid("scénario central : source inconnue \\(NOPE, \\{'id': 'x'\\}\\)")

    def test_source_ids_must_be_a_list(self):
        self.sc()["source_ids"] = "DEMO-PRESS"
        self.assertInvalid("scénario central : source_ids doit être une liste")

    def test_source_ids_optional(self):
        del self.sc()["source_ids"]
        self.sc("adverse")["source_ids"] = []
        self.assertEqual(self.check(), [])


class TestProbabilities(Base):
    def set_probabilities(self, central, favorable, adverse, risk=0):
        for key, value in zip(KEYS, (central, favorable, adverse)):
            self.sc(key, risk)["probability"] = value

    def test_all_or_none(self):
        self.set_probabilities(60, 40, None)
        self.assertInvalid("Risque « Inflation » : probabilités toutes renseignées ou toutes absentes "
                           "\\(manquantes : adverse\\)")

    def test_integers_from_0_to_100(self):
        for bad in (50.0, 49.5, "50", True, -1, 101):
            self.set_probabilities(bad, 30, 20)
            self.assertInvalid("scénario central : probabilité entière de 0 à 100 attendue")

    def test_sum_exactly_100(self):
        self.set_probabilities(50, 30, 15, risk=1)
        self.assertInvalid("Risque « Intelligence artificielle » : somme des probabilités égale à 95, 100 attendu")
        self.set_probabilities(50, 30, 25, risk=1)
        self.assertInvalid("somme des probabilités égale à 105, 100 attendu")

    def test_zero_and_hundred_allowed(self):
        self.set_probabilities(100, 0, 0)
        self.assertEqual(self.check(), [])

    def test_rationale_required_with_probability(self):
        for bad in (None, "", "x" * 19, "   " + "x" * 18 + "   "):
            self.sc("adverse")["rationale"] = bad
            self.assertInvalid("scénario défavorable : justification de la probabilité absente ou trop courte "
                               "\\(20 caractères minimum, rationale\\)")

    def test_rationale_of_20_characters_is_enough(self):
        self.sc("adverse")["rationale"] = "x" * 20
        self.assertEqual(self.check(), [])

    def test_rationale_without_probability_allowed(self):
        self.d = with_scenarios(DEMO_V3, probabilities=None)
        self.sc()["rationale"] = "EXEMPLE FICTIF : pas de base chiffrée"
        self.assertEqual(self.check(), [])


class TestNoAdvice(Base):
    PATHS = (
        ("hypothesis",), ("impacts",), ("invalidation",), ("rationale",), ("horizon",),
        ("catalysts", 0), ("confirmations", 0), ("assets", 1),
        ("triggers", 0, "indicator"), ("triggers", 0, "condition"),
    )

    def test_every_scenario_text_is_guarded(self):
        for path in self.PATHS:
            self.d = with_scenarios(DEMO_V3)
            target, *rest = path
            holder, last = self.sc("favorable", risk=2), target
            for step in rest:
                holder, last = holder[last], step
            holder[last] = "EXEMPLE FICTIF : il faut acheter"
            dotted = "risks\\[2\\]\\.scenarios\\.favorable\\." + target + "".join(
                "\\[" + str(s) + "\\]" if isinstance(s, int) else "\\." + s for s in rest)
            self.assertInvalid("Recommandation interdite dans " + dotted + " : acheter")

    def test_risk_texts_are_guarded(self):
        for field in ("title", "trigger", "invalidation", "upside", "downside"):
            self.d = with_scenarios(DEMO_V3)
            self.d["risks"][1][field] = "EXEMPLE FICTIF : alléger les positions"
            self.assertInvalid("Recommandation interdite dans risks\\[1\\]\\." + field + " : alleger")

    def test_rationale_guarded_without_probability(self):
        self.d = with_scenarios(DEMO_V3, probabilities=None)
        self.sc()["rationale"] = "EXEMPLE FICTIF : nous recommandons la prudence"
        self.assertInvalid("Recommandation interdite dans risks\\[0\\]\\.scenarios\\.central\\.rationale")


class TestEngineIntegration(Base):
    def test_scenarios_pass_the_other_v03_rules(self):
        self.assertEqual(validate(self.d, self.cfg), [])

    def test_registered_check_runs_through_the_engine(self):
        with mock.patch.object(schema_v3, "MODULE_CHECKS", [("scenarios", check_scenarios)]):
            self.assertEqual(validate(self.d, self.cfg), [])
            self.sc()["assets"] = []
            self.assertEqual(validate(self.d, self.cfg),
                             ["Risque « Inflation », scénario central : actifs concernés non précisés"])
            self.sc()["probability"] = 49
            with self.assertRaisesRegex(ValueError, "somme des probabilités égale à 99"):
                validate(self.d, self.cfg)

    def test_check_does_not_modify_the_snapshot(self):
        before = copy.deepcopy(self.d)
        self.check()
        self.assertEqual(self.d, before)


class TestScenarioView(unittest.TestCase):
    def setUp(self):
        self.d = with_scenarios(DEMO_V3)
        self.risk = self.d["risks"][0]

    def test_fields_and_order(self):
        view = scenario_view(self.risk, V3)
        self.assertEqual(view["title"], "Inflation")
        self.assertEqual(view["trigger"], DEMO["risks"][0]["trigger"])
        self.assertEqual(view["invalidation"], DEMO["risks"][0]["invalidation"])
        self.assertIs(view["probabilities_given"], True)
        self.assertIsNone(view["note"])
        self.assertIs(view["legacy"], False)
        self.assertEqual([s["key"] for s in view["scenarios"]], list(KEYS))
        self.assertEqual([s["label"] for s in view["scenarios"]], [LABELS[k] for k in KEYS])
        central = view["scenarios"][0]
        self.assertEqual(set(central), {"key", "label", "hypothesis", "catalysts", "triggers", "horizon",
                                        "horizon_end", "assets", "impacts", "confirmations", "invalidation",
                                        "probability", "rationale", "source_ids"})
        self.assertEqual(central["hypothesis"], "EXEMPLE FICTIF : hypothèse du scénario central")
        self.assertEqual(central["triggers"], ["Emploi US (NFP) : > consensus"])
        self.assertEqual(central["catalysts"], ["EXEMPLE FICTIF : publication de l'emploi"])
        self.assertEqual(central["horizon_end"], "2026-11-20")
        self.assertEqual(central["assets"], ["UST 2Y", "EUR/USD"])
        self.assertEqual(central["probability"], 50)
        self.assertEqual(central["rationale"], "EXEMPLE FICTIF : base de calcul décrite en détail")
        self.assertEqual(central["source_ids"], ["DEMO-PRESS"])

    def test_without_probabilities(self):
        risk = with_scenarios(DEMO_V3, probabilities=None)["risks"][0]
        view = scenario_view(risk, V3)
        self.assertIs(view["probabilities_given"], False)
        self.assertEqual(view["note"], NO_PROBABILITY_NOTE)
        self.assertEqual([s["probability"] for s in view["scenarios"]], [None, None, None])
        self.assertEqual([s["rationale"] for s in view["scenarios"]], [None, None, None])

    def test_typography_applied(self):
        self.risk["scenarios"]["adverse"]["impacts"] = "EXEMPLE FICTIF : recul de -2 % et 1 000 points"
        self.risk["scenarios"]["adverse"]["triggers"] = [{"indicator": "Inflation", "condition": "> 4 %"}]
        adverse = scenario_view(self.risk, V3)["scenarios"][2]
        self.assertEqual(adverse["impacts"], "EXEMPLE FICTIF : recul de −2" + NB + "% et 1" + NB + "000 points")
        self.assertEqual(adverse["triggers"], ["Inflation : > 4" + NB + "%"])

    def test_absent_texts_are_none_or_empty(self):
        sc = self.risk["scenarios"]["favorable"]
        for field in ("impacts", "catalysts", "confirmations", "source_ids"):
            del sc[field]
        sc["assets"] = []
        favorable = scenario_view(self.risk, V3)["scenarios"][1]
        self.assertIsNone(favorable["impacts"])
        for field in ("catalysts", "confirmations", "assets", "source_ids"):
            self.assertEqual(favorable[field], [], field)

    def test_incomplete_trigger_is_not_shown(self):
        self.risk["scenarios"]["central"]["triggers"].append({"indicator": "Inflation"})
        self.assertEqual(scenario_view(self.risk, V3)["scenarios"][0]["triggers"], ["Emploi US (NFP) : > consensus"])

    def test_view_does_not_modify_the_risk(self):
        before = copy.deepcopy(self.risk)
        view = scenario_view(self.risk, V3)
        view["scenarios"][0]["assets"].append("EXEMPLE")
        view["scenarios"][0]["source_ids"].append("EXEMPLE")
        self.assertEqual(self.risk, before)

    def test_legacy_risk_v02(self):
        risk = DEMO["risks"][0]
        view = scenario_view(risk, V2)
        self.assertIs(view["legacy"], True)
        self.assertIs(view["probabilities_given"], False)
        self.assertEqual(view["note"], LEGACY_NOTE)
        self.assertEqual(view["title"], "Inflation")
        self.assertEqual(view["trigger"], risk["trigger"])
        self.assertEqual([s["key"] for s in view["scenarios"]], ["favorable", "adverse"])
        favorable, adverse = view["scenarios"]
        self.assertEqual(favorable["label"], "Scénario favorable")
        self.assertEqual(favorable["hypothesis"], risk["upside"])
        self.assertEqual(adverse["label"], "Scénario défavorable")
        self.assertEqual(adverse["hypothesis"], risk["downside"])
        for entry in view["scenarios"]:
            self.assertEqual(entry["triggers"], [])
            self.assertIsNone(entry["probability"])
            self.assertIsNone(entry["horizon_end"])
            self.assertIsNone(entry["invalidation"])

    def test_legacy_risk_v01_without_trigger(self):
        risk = {"title": "Énergie", "upside": "Approvisionnement stable", "downside": "Choc d'offre"}
        view = scenario_view(risk, "0.1")
        self.assertIsNone(view["trigger"])
        self.assertIsNone(view["invalidation"])
        self.assertEqual([s["hypothesis"] for s in view["scenarios"]], ["Approvisionnement stable", "Choc d'offre"])

    def test_legacy_side_missing_is_not_invented(self):
        view = scenario_view({"title": "Énergie", "downside": "Choc d'offre"}, "0.1")
        self.assertEqual([s["key"] for s in view["scenarios"]], ["adverse"])
        self.assertEqual(scenario_view({"title": "Énergie"}, "0.1")["scenarios"], [])


def unvalidated_block():
    """A scenarios block that no 0.3 rule has checked: advice, probabilities without rationale. Fictitious."""
    return {
        "central": {"hypothesis": "EXEMPLE FICTIF : il faut acheter", "probability": 70},
        "favorable": {"hypothesis": "EXEMPLE FICTIF : hypothèse favorable", "probability": 20},
        "adverse": {"hypothesis": "EXEMPLE FICTIF : hypothèse défavorable", "probability": 10},
    }


class TestVersionGate(unittest.TestCase):
    """A scenarios block is read only in a 0.3 edition: before 0.3 nothing ever validates it."""

    def setUp(self):
        self.risk = copy.deepcopy(DEMO["risks"][0])
        self.risk["scenarios"] = unvalidated_block()

    def test_block_of_an_earlier_edition_is_ignored(self):
        for version in ("0.1", V2, None, "0.4"):
            with self.subTest(version=version):
                view = scenario_view(self.risk, version)
                self.assertIs(view["legacy"], True)
                self.assertIs(view["probabilities_given"], False)
                self.assertEqual(view["note"], LEGACY_NOTE)
                self.assertEqual([s["key"] for s in view["scenarios"]], ["favorable", "adverse"])
                self.assertEqual([s["hypothesis"] for s in view["scenarios"]],
                                 [self.risk["upside"], self.risk["downside"]])
                self.assertEqual([s["probability"] for s in view["scenarios"]], [None, None])
                self.assertNotIn("acheter", repr(view))

    def test_most_likely_ignores_an_earlier_block(self):
        for version in ("0.1", V2, None):
            self.assertIsNone(most_likely(self.risk, version), version)

    def test_block_of_a_03_edition_is_read(self):
        risk = with_scenarios(DEMO_V3)["risks"][0]
        self.assertIs(scenario_view(risk, V3)["legacy"], False)
        self.assertEqual(most_likely(risk, V3), "central")

    def test_version_is_required(self):
        risk = with_scenarios(DEMO_V3)["risks"][0]
        with self.assertRaises(TypeError):
            scenario_view(risk)
        with self.assertRaises(TypeError):
            most_likely(risk)


class TestUnjustifiedProbabilities(unittest.TestCase):
    """Even in 0.3, the view shows only probabilities meeting §2.6: integers, sum 100, each justified."""

    def read(self, change):
        risk = with_scenarios(DEMO_V3)["risks"][0]
        change(risk["scenarios"])
        return scenario_view(risk, V3), most_likely(risk, V3)

    def assertHidden(self, view, top):
        self.assertIs(view["probabilities_given"], False)
        self.assertEqual(view["note"], NO_PROBABILITY_NOTE)
        self.assertEqual([s["probability"] for s in view["scenarios"]], [None, None, None])
        self.assertIsNone(top)

    def test_missing_or_short_rationale_hides_them(self):
        for bad in (None, "", "x" * 19, "   " + "x" * 18 + "   "):
            with self.subTest(rationale=bad):
                self.assertHidden(*self.read(lambda block: block["adverse"].update(rationale=bad)))

    def test_rationale_of_20_characters_shows_them(self):
        view, top = self.read(lambda block: block["adverse"].update(rationale="x" * 20))
        self.assertIs(view["probabilities_given"], True)
        self.assertEqual([s["probability"] for s in view["scenarios"]], [50, 30, 20])
        self.assertEqual(top, "central")

    def test_invalid_set_hides_them(self):
        for central in (45, 50.0, None):
            with self.subTest(central=central):
                self.assertHidden(*self.read(lambda block: block["central"].update(probability=central)))

    def test_unvalidated_block_in_03(self):
        risk = with_scenarios(DEMO_V3)["risks"][0]
        risk["scenarios"] = unvalidated_block()
        self.assertHidden(scenario_view(risk, V3), most_likely(risk, V3))


class TestMostLikely(unittest.TestCase):
    def top(self, probabilities):
        return most_likely(with_scenarios(DEMO_V3, probabilities)["risks"][0], V3)

    def test_highest_probability(self):
        self.assertEqual(self.top({"central": 50, "favorable": 30, "adverse": 20}), "central")
        self.assertEqual(self.top({"central": 30, "favorable": 25, "adverse": 45}), "adverse")
        self.assertEqual(self.top({"central": 40, "favorable": 30, "adverse": 30}), "central")

    def test_tie_at_the_top(self):
        self.assertIsNone(self.top({"central": 40, "favorable": 40, "adverse": 20}))

    def test_not_quantified(self):
        self.assertIsNone(self.top(None))
        self.assertIsNone(self.top({"central": 60, "favorable": 40}))
        self.assertIsNone(most_likely(DEMO["risks"][0], V2))

    def test_invalid_probabilities_are_not_read(self):
        self.assertIsNone(self.top({"central": 50, "favorable": 30, "adverse": 15}))
        self.assertIsNone(self.top({"central": 50.0, "favorable": 30, "adverse": 20}))


if __name__ == "__main__":
    unittest.main()
