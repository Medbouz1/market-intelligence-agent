"""Sectors of interest and market hypotheses (ARCHITECTURE_CIBLE §2.7). All data are fictitious."""
import copy
import unittest

from market_intelligence.config import load_config
from market_intelligence.engine import parse_time
from market_intelligence.fmt import MINUS, NB
from market_intelligence.schema_v2 import find_advice
from market_intelligence.sectors import (
    MOVES, NATURES, NO_RECOMMENDATION, OPPORTUNITY_LABEL,
    check_opportunities, check_sectors, opportunities_view, sectors_view,
)

from tests.helpers import DEMO_V3

CUTOFF = parse_time(DEMO_V3["edition"]["asof"])          # 2026-11-16T08:00:00+01:00
SOURCES = {item["id"]: item for item in DEMO_V3["sources"]}

SECTORS = [
    {"name": "Énergie",
     "catalysts": ["EXEMPLE FICTIF : réunion des pays producteurs le 4 décembre"],
     "risks": ["EXEMPLE FICTIF : demande hivernale plus faible que prévu"],
     "relative_performance": {"text": "EXEMPLE FICTIF : -1,5 % de moins que l'indice large sur un mois",
                              "source_ids": ["DEMO-PRESS"]},
     "flows": {"text": "EXEMPLE FICTIF : volumes au-dessus de la moyenne de 20 séances",
               "source_ids": ["DEMO-AGG"]},
     "exposed": ["Société fictive A", "Société fictive B"],
     "nature": "conjoncturel",
     "nature_rationale": "EXEMPLE FICTIF : mouvement lié au prix du baril du mois",
     "source_ids": ["DEMO-PRESS", "DEMO-OFF"]},
    {"name": "Semi-conducteurs",
     "catalysts": ["EXEMPLE FICTIF : résultats trimestriels d'une société fictive"],
     "risks": [],
     "exposed": [],
     "nature": "indetermine",
     "source_ids": ["DEMO-PRESS"]},
]

OPP_ITEM = {
    "asset": "Brent (contrat fictif février 2027)", "instrument": "Brent",
    "thesis": "EXEMPLE FICTIF : un repli des stocks pourrait soutenir le baril",
    "expected_move": "hausse", "reference_level": 80.0,
    "conditions": "EXEMPLE FICTIF : stocks hebdomadaires en baisse deux semaines de suite",
    "risks": "EXEMPLE FICTIF : hausse de la production des pays producteurs",
    "invalidation": "EXEMPLE FICTIF : clôture sous 75 $ avant l'horizon",
    "horizon_end": "2026-11-30", "source_ids": ["DEMO-PRESS"],
}
OPP_SOME = {"status": "some", "items": [OPP_ITEM]}
OPP_NONE = {"status": "none",
            "statement": "EXEMPLE FICTIF : aucune configuration ne réunit aujourd'hui des conditions "
                         "et une invalidation mesurables."}

# Trade-idea wordings that the shared guard (schema_v2.find_advice) lets through.
TRADE_ADVICE = {
    "EXEMPLE FICTIF : surpondérer le secteur": "surponderer",
    "EXEMPLE FICTIF : sous-pondérer l'énergie": "sous-ponderer",
    "EXEMPLE FICTIF : position longue sur le baril": "position longue",
    "EXEMPLE FICTIF : objectif de cours : 90 $": "objectif de cours",
    "EXEMPLE FICTIF : bon point d'entrée sur le baril": "point d'entree",
    "EXEMPLE FICTIF : prendre des bénéfices": "prendre des benefices",
    "EXEMPLE FICTIF : accumuler sur repli": "accumuler",
    "EXEMPLE FICTIF : shorter le baril": "shorter",
    "EXEMPLE FICTIF : go long": "go long",
    "Achat": "achat",
    "Vente du secteur": "vente",
    "EXEMPLE FICTIF : stop sous 75 $": "stop",
    "EXEMPLE FICTIF : signal d'achat": "signal d'achat",
    "EXEMPLE FICTIF : opinion : vente": "opinion : vente",
    "EXEMPLE FICTIF : jouer la hausse du baril": "jouer la hausse",
}
# Descriptive wordings close to the forms above, which must still pass.
DESCRIPTIVE = [
    "EXEMPLE FICTIF : achats nets des investisseurs étrangers sur le secteur",
    "EXEMPLE FICTIF : positions longues nettes des fonds au plus haut",
    "EXEMPLE FICTIF : la position longue nette des gérants progresse",
    "EXEMPLE FICTIF : prises de bénéfices après la hausse",
    "EXEMPLE FICTIF : les stocks pourraient continuer de s'accumuler",
    "Ventes au détail meilleures que prévu (EXEMPLE FICTIF)",
    "EXEMPLE FICTIF : les gérants surpondèrent déjà le secteur",
    "EXEMPLE FICTIF : effet stop-and-go sur les chaînes d'approvisionnement",
    "EXEMPLE FICTIF : le rebond pourrait être long à venir",
]


def snapshot(sectors=None, opportunities=None):
    data = copy.deepcopy(DEMO_V3)
    if sectors is not None:
        data["sectors"] = copy.deepcopy(sectors)
    if opportunities is not None:
        data["opportunities"] = copy.deepcopy(opportunities)
    return data


def extended(code, value):
    """A minimal markets_ext observation (fictitious value)."""
    return {"instrument": code, "value": value, "source_id": "DEMO-AGG", "notes": "EXEMPLE FICTIF"}


class TestConstants(unittest.TestCase):
    def test_values(self):
        self.assertEqual(NATURES, {"structurel", "conjoncturel", "indetermine"})
        self.assertEqual(MOVES, {"hausse", "baisse"})
        self.assertEqual(OPPORTUNITY_LABEL, "Hypothèse de marché, pas une recommandation.")
        self.assertEqual(NO_RECOMMENDATION, "Recommandation : aucune. Ce rapport est une analyse de recherche, "
                                            "pas un conseil en investissement.")


class TestCheckSectors(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.d = snapshot(SECTORS)

    def sector(self, n=0):
        return self.d["sectors"][n]

    def assertInvalid(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            check_sectors(self.d, SOURCES, self.cfg)

    def test_absent_or_empty_block(self):
        self.assertEqual(check_sectors(snapshot(), SOURCES, self.cfg), [])
        for empty in (None, []):
            data = snapshot()
            data["sectors"] = empty
            self.assertEqual(check_sectors(data, SOURCES, self.cfg), [])

    def test_valid_sectors_have_no_warning(self):
        self.assertEqual(check_sectors(self.d, SOURCES, self.cfg), [])

    def test_default_config_when_cfg_is_none(self):
        self.assertEqual(check_sectors(self.d, SOURCES, None), [])

    def test_block_must_be_a_list(self):
        self.d["sectors"] = {"name": "Énergie"}
        self.assertInvalid("Secteurs \\(sectors\\) : liste attendue")

    def test_entry_must_be_an_object(self):
        self.d["sectors"][1] = "Semi-conducteurs"
        self.assertInvalid("Secteurs, entrée 2 : objet attendu")

    def test_name_required(self):
        for name in (None, "", "  ", 3):
            self.sector()["name"] = name
            self.assertInvalid("Secteurs, entrée 1 : nom absent")

    def test_name_outside_configuration_is_a_warning(self):
        self.sector()["name"] = "Secteur fictif"
        warnings = check_sectors(self.d, SOURCES, self.cfg)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Secteur fictif", warnings[0])
        self.assertIn("configuration", warnings[0])

    def test_configured_names_come_from_cfg(self):
        cfg = dict(self.cfg, sectors={"names": ["Énergie"]})
        warnings = check_sectors(self.d, SOURCES, cfg)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Semi-conducteurs", warnings[0])

    def test_duplicate_name(self):
        self.sector(1)["name"] = "énergie "
        self.assertInvalid("secteur en double : énergie")

    def test_catalysts_and_risks_are_lists_of_texts(self):
        for field in ("catalysts", "risks"):
            for bad in ("un seul texte", ["ok", ""], ["ok", None], {"a": "b"}):
                self.d = snapshot(SECTORS)
                self.sector()[field] = bad
                with self.subTest(field=field, value=bad):
                    self.assertInvalid("Secteur Énergie : " + field + " : liste de textes non vides attendue")

    def test_at_least_one_catalyst_or_risk(self):
        self.sector()["catalysts"] = []
        self.sector()["risks"] = []
        self.assertInvalid("Secteur Énergie : au moins un catalyseur ou un risque")
        del self.sector()["catalysts"]
        del self.sector()["risks"]
        self.assertInvalid("Secteur Énergie : au moins un catalyseur ou un risque")

    def test_only_risks_is_enough(self):
        self.sector()["catalysts"] = []
        self.assertEqual(check_sectors(self.d, SOURCES, self.cfg), [])

    def test_optional_sourced_texts(self):
        for field in ("relative_performance", "flows"):
            data = snapshot(SECTORS)
            del data["sectors"][0][field]
            self.assertEqual(check_sectors(data, SOURCES, self.cfg), [], field)
            data["sectors"][0][field] = None
            self.assertEqual(check_sectors(data, SOURCES, self.cfg), [], field)

    def test_sourced_text_needs_text(self):
        for field in ("relative_performance", "flows"):
            for bad in ({"text": " ", "source_ids": ["DEMO-PRESS"]}, "texte sans source"):
                self.d = snapshot(SECTORS)
                self.sector()[field] = bad
                with self.subTest(field=field, value=bad):
                    self.assertInvalid("Secteur Énergie : " + field + " : texte absent")

    def test_sourced_text_needs_known_sources(self):
        for field in ("relative_performance", "flows"):
            for ids in ([], None, ["ABSENT"], "DEMO-PRESS"):
                self.d = snapshot(SECTORS)
                self.sector()[field]["source_ids"] = ids
                with self.subTest(field=field, ids=ids):
                    self.assertInvalid("Secteur Énergie : " + field + " : source absente ou inconnue")

    def test_exposed_is_a_list_of_names(self):
        for bad in ("Société fictive A", ["Société fictive A", ""], [None]):
            self.sector()["exposed"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Secteur Énergie : exposed : liste de textes non vides attendue")
        del self.sector()["exposed"]
        self.assertEqual(check_sectors(self.d, SOURCES, self.cfg), [])

    def test_nature_must_be_known(self):
        for bad in (None, "cyclique", "Structurel"):
            self.sector()["nature"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Secteur Énergie : nature invalide")

    def test_nature_needs_rationale_unless_undetermined(self):
        for nature in ("structurel", "conjoncturel"):
            for rationale in (None, "", "   "):
                self.sector()["nature"] = nature
                self.sector()["nature_rationale"] = rationale
                with self.subTest(nature=nature, rationale=rationale):
                    self.assertInvalid("Secteur Énergie : justification de la nature absente")
        self.sector()["nature"] = "indetermine"
        self.assertEqual(check_sectors(self.d, SOURCES, self.cfg), [])

    def test_unknown_source(self):
        self.sector()["source_ids"] = ["DEMO-PRESS", "ABSENT"]
        self.assertInvalid("Secteur Énergie : source inconnue \\(ABSENT\\)")

    def test_source_ids_must_be_a_list(self):
        self.sector()["source_ids"] = "DEMO-PRESS"
        self.assertInvalid("Secteur Énergie : source_ids : liste attendue")

    def test_sector_without_source_is_a_warning(self):
        for ids in ([], None):
            self.d = snapshot(SECTORS)
            self.sector(1)["source_ids"] = ids
            warnings = check_sectors(self.d, SOURCES, self.cfg)
            self.assertEqual(warnings, ["Secteur Semi-conducteurs : aucune source citée (source_ids)"])

    def test_no_recommendation_in_any_text(self):
        cases = {
            "name": ("name", None, "Acheter l'énergie"),
            "catalysts[0]": ("catalysts", 0, "EXEMPLE FICTIF : acheter avant la réunion"),
            "risks[0]": ("risks", 0, "EXEMPLE FICTIF : il faudrait vendre"),
            "relative_performance.text": ("relative_performance", "text", "EXEMPLE FICTIF : à l'achat"),
            "flows.text": ("flows", "text", "EXEMPLE FICTIF : nous recommandons le secteur"),
            "exposed[1]": ("exposed", 1, "Vendez la société fictive B"),
            "nature_rationale": ("nature_rationale", None, "EXEMPLE FICTIF : alléger la position"),
        }
        for path, (field, key, text) in cases.items():
            self.d = snapshot(SECTORS)
            if key is None:
                self.sector()[field] = text
            else:
                self.sector()[field][key] = text
            with self.subTest(path=path):
                self.assertInvalid("Recommandation interdite dans sectors\\[0\\]\\." + path.replace("[", "\\[")
                                   .replace("]", "\\]") + " : ")

    def test_trade_idea_wording_in_sector_texts(self):
        cases = (("catalysts", 0, "EXEMPLE FICTIF : surpondérer le secteur", "surponderer"),
                 ("nature_rationale", None, "EXEMPLE FICTIF : sous-pondérer l'énergie", "sous-ponderer"),
                 ("risks", 0, "Vente du secteur", "vente"))
        for field, key, text, word in cases:
            self.d = snapshot(SECTORS)
            if key is None:
                self.sector()[field] = text
            else:
                self.sector()[field][key] = text
            with self.subTest(field=field):
                self.assertInvalid("Recommandation interdite dans sectors\\[0\\]\\." + field + ".* : " + word)

    def test_descriptive_wording_in_sector_texts_passes(self):
        self.sector()["risks"] = list(DESCRIPTIVE)
        self.sector()["flows"]["text"] = DESCRIPTIVE[0]
        self.assertEqual(check_sectors(self.d, SOURCES, self.cfg), [])


class TestCheckOpportunities(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.d = snapshot(opportunities=OPP_SOME)

    def item(self, n=0):
        return self.d["opportunities"]["items"][n]

    def check(self, data=None, cutoff=CUTOFF):
        return check_opportunities(self.d if data is None else data, SOURCES, cutoff, self.cfg)

    def assertInvalid(self, pattern, data=None):
        with self.assertRaisesRegex(ValueError, pattern):
            self.check(data)

    def test_absent_block(self):
        self.assertEqual(self.check(snapshot()), [])
        data = snapshot()
        data["opportunities"] = None
        self.assertEqual(self.check(data), [])
        data["opportunities"] = {}
        self.assertEqual(self.check(data), [])

    def test_valid_some_and_none(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check(snapshot(opportunities=OPP_NONE)), [])

    def test_none_with_empty_items_is_valid(self):
        data = snapshot(opportunities=dict(OPP_NONE, items=[]))
        self.assertEqual(self.check(data), [])

    def test_block_must_be_an_object(self):
        self.d["opportunities"] = [OPP_ITEM]
        self.assertInvalid("Opportunités \\(opportunities\\) : objet attendu")

    def test_status(self):
        for bad in (None, "aucune", "SOME"):
            self.d["opportunities"]["status"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Opportunités : statut invalide \\(none ou some\\)")

    def test_none_needs_statement_and_no_items(self):
        data = snapshot(opportunities=dict(OPP_NONE, statement="  "))
        self.assertInvalid("Opportunités : statut none sans constat \\(statement\\)", data)
        data = snapshot(opportunities=dict(OPP_NONE, items=[OPP_ITEM]))
        self.assertInvalid("Opportunités : statut none avec des éléments \\(items\\)", data)

    def test_some_needs_items(self):
        for bad in ([], None):
            self.d["opportunities"]["items"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Opportunités : statut some sans élément \\(items\\)")
        self.d["opportunities"]["items"] = OPP_ITEM
        self.assertInvalid("Opportunités : items : liste attendue")

    def test_item_must_be_an_object(self):
        self.d["opportunities"]["items"].append("Or")
        self.assertInvalid("Opportunité 2 : objet attendu")

    def test_asset_required(self):
        self.item()["asset"] = " "
        self.assertInvalid("Opportunité 1 : actif absent \\(asset\\)")

    def test_required_texts(self):
        for field in ("thesis", "conditions", "risks", "invalidation"):
            for bad in (None, "", ["liste"]):
                self.d = snapshot(opportunities=OPP_SOME)
                self.item()[field] = bad
                with self.subTest(field=field, value=bad):
                    self.assertInvalid("Opportunité 1 \\(Brent \\(contrat fictif février 2027\\)\\) : champ "
                                       + field + " vide")

    def test_expected_move(self):
        for bad in (None, "neutre", "Hausse", 1):
            self.item()["expected_move"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Opportunité 1 .* : mouvement attendu invalide \\(hausse ou baisse\\)")
        self.item()["expected_move"] = "baisse"
        self.assertEqual(self.check(), [])

    def test_reference_level_numeric_or_null(self):
        for bad in ("80,00", True, [80], float("nan"), float("inf")):
            self.item()["reference_level"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Opportunité 1 .* : niveau de référence non numérique \\(reference_level\\)")
        self.item()["reference_level"] = 80
        self.assertEqual(self.check(), [])

    def test_instrument_without_reference_level_is_a_warning(self):
        self.item()["reference_level"] = None
        warnings = self.check()
        self.assertEqual(len(warnings), 1)
        self.assertIn("Brent", warnings[0])
        self.assertIn("niveau de référence", warnings[0])
        del self.item()["reference_level"]
        self.assertEqual(len(self.check()), 1)

    def test_no_instrument_no_reference_level_is_silent(self):
        del self.item()["instrument"]
        self.item()["reference_level"] = None
        self.assertEqual(self.check(), [])

    def test_instrument_must_be_a_text(self):
        for bad in ("", 3):
            self.item()["instrument"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Opportunité 1 .* : instrument invalide")

    def test_instrument_unknown_to_configuration_is_a_warning(self):
        self.item()["instrument"] = "Instrument fictif"
        warnings = self.check()
        self.assertEqual(len(warnings), 2)
        self.assertIn("Instrument fictif", warnings[0])
        self.assertIn("configuration", warnings[0])
        self.assertIn("niveau de référence non sourcé", warnings[1])

    def test_extended_instrument_is_known(self):
        self.item()["instrument"] = "VIX"
        self.item()["reference_level"] = 15.0
        self.d["markets_ext"] = [extended("VIX", 15.0)]
        self.assertEqual(self.check(), [])

    # --- provenance of the reference level -------------------------------------------------

    def test_reference_level_far_from_the_observed_value_is_a_warning(self):
        self.item()["reference_level"] = 1.0                 # DEMO_V3 observes Brent at 80
        warnings = self.check()
        self.assertEqual(len(warnings), 1)
        for part in ("Opportunité 1", "niveau de référence 1,0", "valeur observée de Brent dans markets (80)",
                     "tolérance [verification]"):
            self.assertIn(part, warnings[0])

    def test_reference_level_uses_the_relative_level_tolerance(self):
        self.item()["reference_level"] = 80.05               # 0,06 % from 80: within 0,1 %
        self.assertEqual(self.check(), [])
        self.item()["reference_level"] = 80.1                # 0,12 %: beyond
        self.assertEqual(len(self.check()), 1)

    def test_yield_reference_level_uses_the_basis_point_tolerance(self):
        self.item()["instrument"] = "UST 2Y"                 # observed at 3,0 %
        self.item()["reference_level"] = 3.01
        self.assertEqual(self.check(), [])
        self.item()["reference_level"] = 3.05
        warnings = self.check()
        self.assertEqual(len(warnings), 1)
        self.assertIn("valeur observée de UST 2Y dans markets", warnings[0])

    def test_tolerance_comes_from_cfg(self):
        self.item()["reference_level"] = 80.1
        cfg = dict(self.cfg, verification=dict(self.cfg["verification"], level_relative_tolerance=0.01))
        self.assertEqual(check_opportunities(self.d, SOURCES, CUTOFF, cfg), [])

    def test_reference_level_checked_against_markets_ext(self):
        self.item()["instrument"] = "VIX"
        self.d["markets_ext"] = [extended("VIX", 15.0)]
        self.item()["reference_level"] = 30
        warnings = self.check()
        self.assertEqual(len(warnings), 1)
        self.assertIn("valeur observée de VIX dans markets_ext (15,0)", warnings[0])

    def test_reference_level_without_observation_is_unsourced(self):
        self.item()["instrument"] = "WTI"                    # no value in DEMO_V3
        self.item()["reference_level"] = 70.0
        warnings = self.check()
        self.assertEqual(len(warnings), 1)
        self.assertIn("niveau de référence non sourcé", warnings[0])
        self.assertIn("WTI sans valeur observée dans markets ou markets_ext", warnings[0])

    def test_reference_level_without_instrument_is_unsourced(self):
        del self.item()["instrument"]
        warnings = self.check()
        self.assertEqual(len(warnings), 1)
        self.assertIn("niveau de référence non sourcé", warnings[0])
        self.assertIn("aucun instrument", warnings[0])

    def test_malformed_market_entries_are_ignored(self):
        self.d["markets_ext"] = ["VIX", {"instrument": "VIX", "value": "15"}, extended("VIX", None)]
        self.item()["instrument"] = "VIX"
        self.item()["reference_level"] = 15.0
        self.assertIn("non sourcé", self.check()[0])

    def test_horizon_end_is_an_iso_date(self):
        for bad in (None, "30/11/2026", "2026-11-31", "2026-11-30T08:00:00+01:00", 20261130):
            self.item()["horizon_end"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Opportunité 1 .* : horizon_end invalide \\(date AAAA-MM-JJ attendue\\)")

    def test_horizon_end_not_before_edition(self):
        self.item()["horizon_end"] = "2026-11-15"
        self.assertInvalid("Opportunité 1 .* : horizon_end antérieur à l'édition \\(2026-11-16\\)")
        self.item()["horizon_end"] = "2026-11-16"
        self.assertEqual(self.check(), [])

    def test_edition_day_is_the_paris_day_of_the_cutoff(self):
        self.item()["horizon_end"] = "2026-11-16"
        late_utc = parse_time("2026-11-15T23:30:00+00:00")    # 00:30 on the 16th in Paris
        self.assertEqual(self.check(cutoff=late_utc), [])

    def test_sources_required_and_known(self):
        for bad in ([], None, ["ABSENT"], "DEMO-PRESS"):
            self.item()["source_ids"] = bad
            with self.subTest(value=bad):
                self.assertInvalid("Opportunité 1 .* : source absente ou inconnue")

    def test_no_recommendation_in_item_texts(self):
        for field in ("asset", "instrument", "thesis", "conditions", "risks", "invalidation"):
            self.d = snapshot(opportunities=OPP_SOME)
            self.item()[field] = "EXEMPLE FICTIF : acheter le baril"
            with self.subTest(field=field):
                self.assertInvalid("Recommandation interdite dans opportunities\\.items\\[0\\]\\." + field
                                   + " : acheter")

    def test_trade_idea_wording_in_item_texts(self):
        for text, word in TRADE_ADVICE.items():
            for field in ("thesis", "invalidation"):
                self.d = snapshot(opportunities=OPP_SOME)
                self.item()[field] = text
                with self.subTest(text=text, field=field):
                    self.assertInvalid("Recommandation interdite dans opportunities\\.items\\[0\\]\\." + field
                                       + " : " + word)

    def test_trade_idea_wording_in_statement(self):
        data = snapshot(opportunities=dict(OPP_NONE, statement="EXEMPLE FICTIF : aucun point d'entrée"))
        self.assertInvalid("Recommandation interdite dans opportunities\\.statement : point d'entree", data)

    def test_descriptive_wording_in_item_texts_passes(self):
        for text in DESCRIPTIVE:
            self.item()["conditions"] = text
            with self.subTest(text=text):
                self.assertEqual(self.check(), [])

    def test_no_recommendation_in_statement(self):
        data = snapshot(opportunities=dict(OPP_NONE, statement="EXEMPLE FICTIF : rien à vendre aujourd'hui"))
        self.assertInvalid("Recommandation interdite dans opportunities\\.statement : vendre", data)
        self.d["opportunities"]["statement"] = "EXEMPLE FICTIF : nous recommandons le baril"
        self.assertInvalid("Recommandation interdite dans opportunities\\.statement : recommandons")

    def test_label_itself_would_not_pass_the_guard(self):
        # The fixed label is printed by the code, never written in the snapshot.
        self.assertIsNotNone(find_advice(OPPORTUNITY_LABEL))


class TestSectorsView(unittest.TestCase):
    def test_absent(self):
        self.assertEqual(sectors_view(snapshot()), [])
        data = snapshot()
        data["sectors"] = None
        self.assertEqual(sectors_view(data), [])

    def test_sector(self):
        view = sectors_view(snapshot(SECTORS))
        self.assertEqual([s["name"] for s in view], ["Énergie", "Semi-conducteurs"])
        energy, chips = view
        self.assertEqual(energy["nature"], "conjoncturel")
        self.assertEqual(energy["nature_label"], "Conjoncturel")
        self.assertEqual(chips["nature_label"], "Indéterminé")
        self.assertIsNone(chips["nature_rationale"])
        self.assertEqual(energy["catalysts"], ["EXEMPLE FICTIF : réunion des pays producteurs le 4 décembre"])
        self.assertEqual(chips["risks"], [])
        self.assertEqual(energy["exposed"], ["Société fictive A", "Société fictive B"])
        self.assertEqual(energy["links"], [
            {"org": "Agence fictive", "url": "https://example.org/press?id=1&lang=fr"},
            {"org": "Banque centrale fictive", "url": "https://example.org/official"},
        ])
        self.assertEqual(energy["flows"]["links"], [{"org": "Agrégateur fictif", "url": "https://example.org/quotes"}])
        self.assertIsNone(chips["relative_performance"])
        self.assertIsNone(chips["flows"])

    def test_typography(self):
        perf = sectors_view(snapshot(SECTORS))[0]["relative_performance"]["text"]
        self.assertIn(MINUS + "1,5" + NB + "%", perf)

    def test_links_are_unique_per_page_not_per_organisation(self):
        data = snapshot(SECTORS)
        twin = dict(data["sources"][1], id="DEMO-PRESS-2", url="https://example.org/press?id=2")
        data["sources"].append(twin)
        data["sectors"][0]["source_ids"] = ["DEMO-PRESS", "DEMO-PRESS-2", "DEMO-PRESS", "ABSENT"]
        links = sectors_view(data)[0]["links"]
        self.assertEqual([link["url"] for link in links],
                         ["https://example.org/press?id=1&lang=fr", "https://example.org/press?id=2"])


class TestOpportunitiesView(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()

    def test_absent(self):
        for block in (None, {}):
            data = snapshot()
            data["opportunities"] = block
            self.assertEqual(opportunities_view(data, self.cfg),
                             {"status": None, "statement": None, "items": [], "label": OPPORTUNITY_LABEL})
        self.assertEqual(opportunities_view(snapshot(), self.cfg)["items"], [])

    def test_none(self):
        view = opportunities_view(snapshot(opportunities=OPP_NONE), self.cfg)
        self.assertEqual(view["status"], "none")
        self.assertTrue(view["statement"].startswith("EXEMPLE FICTIF : aucune configuration"))
        self.assertEqual(view["items"], [])
        self.assertEqual(view["label"], OPPORTUNITY_LABEL)

    def test_some(self):
        view = opportunities_view(snapshot(opportunities=OPP_SOME), self.cfg)
        self.assertEqual(view["status"], "some")
        self.assertIsNone(view["statement"])
        self.assertEqual(view["label"], OPPORTUNITY_LABEL)
        item = view["items"][0]
        self.assertEqual(item["asset"], "Brent (contrat fictif février 2027)")
        self.assertEqual(item["instrument"], "Brent")
        self.assertEqual(item["expected_move"], "hausse")
        self.assertEqual(item["move_label"], "Hausse")
        self.assertEqual(item["reference_level"], 80.0)
        self.assertEqual(item["reference_text"], "80,00" + NB + "$/b")
        self.assertEqual(item["horizon_end"], "2026-11-30")
        self.assertEqual(item["horizon_text"], "30/11/2026")
        self.assertEqual(item["links"], [{"org": "Agence fictive", "url": "https://example.org/press?id=1&lang=fr"}])
        for field in ("thesis", "conditions", "risks", "invalidation"):
            self.assertTrue(item[field].startswith("EXEMPLE FICTIF"), field)

    def test_reference_text_without_known_instrument(self):
        item = dict(OPP_ITEM, instrument=None, reference_level=1234.5, expected_move="baisse")
        view = opportunities_view(snapshot(opportunities={"status": "some", "items": [item]}), self.cfg)
        self.assertEqual(view["items"][0]["reference_text"], "1" + NB + "234,5")
        self.assertEqual(view["items"][0]["move_label"], "Baisse")
        item["reference_level"] = None
        view = opportunities_view(snapshot(opportunities={"status": "some", "items": [item]}), self.cfg)
        self.assertIsNone(view["items"][0]["reference_text"])

    def test_default_config(self):
        view = opportunities_view(snapshot(opportunities=OPP_SOME))
        self.assertEqual(view["items"][0]["reference_text"], "80,00" + NB + "$/b")


if __name__ == "__main__":
    unittest.main()
