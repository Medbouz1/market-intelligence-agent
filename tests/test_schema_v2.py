import copy
import unittest

from market_intelligence.engine import build_report, validate
from market_intelligence.schema_v2 import find_advice

from tests.helpers import DEMO, strip_v02


def market(snapshot, code):
    return next(m for m in snapshot["markets"] if m["instrument"] == code)


class TestSchemaV2(unittest.TestCase):
    def setUp(self):
        self.d = copy.deepcopy(DEMO)

    def assertInvalid(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            validate(self.d)

    def test_demo_is_valid_v02(self):
        validate(DEMO)
        self.assertEqual(build_report(DEMO)["schema_version"], "0.2")

    def test_v01_snapshot_still_valid(self):
        old = strip_v02(DEMO)
        validate(old)
        report = build_report(old)
        self.assertEqual(report["schema_version"], "0.1")
        self.assertIsNone(report["diagnostic"])
        self.assertIsNone(report["key_event"])
        self.assertIsNone(report["cross_signal"])
        self.assertEqual(report["morning"], [])
        self.assertEqual(report["watchlist"], [])
        self.assertEqual(report["agenda"], [])

    def test_unknown_schema_version(self):
        self.d["schema_version"] = "0.9"
        self.assertInvalid("schema_version inconnu")

    def test_diagnostic_required(self):
        del self.d["diagnostic"]
        self.assertInvalid("Diagnostic")

    def test_diagnostic_sources_must_appear_in_sections(self):
        self.d["diagnostic"]["source_ids"] = ["DEMO-CAL"]
        self.assertInvalid("Diagnostic")

    def test_diagnostic_text_required(self):
        self.d["diagnostic"]["text"] = " "
        self.assertInvalid("Diagnostic")

    def test_key_event_index_out_of_range(self):
        self.d["key_event"]["event_index"] = 3
        self.assertInvalid("Rendez-vous clé")

    def test_key_event_required(self):
        del self.d["key_event"]
        self.assertInvalid("Rendez-vous clé")

    def test_key_event_why_required(self):
        self.d["key_event"]["why"] = ""
        self.assertInvalid("Rendez-vous clé")

    def test_change_value_key_required(self):
        del market(self.d, "CAC 40")["change_value"]
        self.assertInvalid("Variation")

    def test_unavailable_market_has_no_change(self):
        market(self.d, "WTI")["change_value"] = 0.5
        self.assertInvalid("Variation")

    def test_rate_change_unit_must_be_pb(self):
        market(self.d, "UST 2Y")["change_unit"] = "%"
        self.assertInvalid("Unité de variation invalide : UST 2Y")

    def test_null_change_needs_basis(self):
        market(self.d, "Gold")["comparison_basis"] = None
        self.assertInvalid("Variation absente sans explication : Gold")

    def test_change_value_must_be_numeric(self):
        market(self.d, "S&P 500")["change_value"] = True
        self.assertInvalid("Unité de variation invalide : S&P 500")

    def test_change_abs_must_be_valid(self):
        market(self.d, "Brent")["change_abs_unit"] = "EUR"
        self.assertInvalid("Variation absolue invalide : Brent")
        self.d = copy.deepcopy(DEMO)
        market(self.d, "Brent")["change_abs"] = "-0,35"
        self.assertInvalid("Variation absolue invalide : Brent")

    def test_morning_rejects_tracked_instruments(self):
        for label in ("Or (spot)", "Brent", "EUR/USD", "Treasury 10 ans", "S&P 500",
                      "Gold futures", "Bund 10 ans", "OR (SPOT)", "Euro/Dollar", "Nasdaq"):
            d = copy.deepcopy(DEMO)
            d["morning"][0]["label"] = label
            with self.assertRaisesRegex(ValueError, "instrument du tableau interdit", msg=label):
                validate(d)

    def test_morning_accepts_other_markets(self):
        for label in ("Oracle", "Future S&P 500", "Orange", "Hang Seng", "BTP italien 10 ans"):
            d = copy.deepcopy(DEMO)
            d["morning"][0]["label"] = label
            validate(d)

    def test_morning_after_cutoff(self):
        self.d["morning"][0]["asof"] = "2026-11-16T08:30:00+01:00"
        self.assertInvalid("Bande du matin")

    def test_morning_needs_known_source(self):
        self.d["morning"][0]["source_ids"] = ["ABSENT"]
        self.assertInvalid("Bande du matin")

    def test_morning_unit(self):
        self.d["morning"][0]["change_unit"] = "pts"
        self.assertInvalid("Bande du matin")

    def test_morning_max_six(self):
        self.d["morning"] = [copy.deepcopy(DEMO["morning"][1]) for _ in range(7)]
        self.assertInvalid("Bande du matin : 6 éléments maximum")

    def test_watchlist_limits(self):
        self.d["watchlist"] = [copy.deepcopy(DEMO["watchlist"][0]) for _ in range(7)]
        self.assertInvalid("Valeurs à suivre")
        for bad in (2, True, None):
            self.d = copy.deepcopy(DEMO)
            self.d["watchlist"][0]["direction"] = bad
            self.assertInvalid("Valeurs à suivre")
        self.d = copy.deepcopy(DEMO)
        self.d["watchlist"][1]["source_ids"] = []
        self.assertInvalid("Valeurs à suivre")

    def test_advice_words_rejected(self):
        for t in ("Achetez sur repli", "positions à l'achat", "Il faut vendre", "renforcer la ligne",
                  "Buy the dip", "SELL", "Nous recommandons", "on achète", "à la vente",
                  "positions à l’achat", "Alléger l'exposition"):
            self.assertIsNotNone(find_advice(t), t)

    def test_common_words_accepted(self):
        for t in ("pouvoir d'achat", "indice des directeurs d'achat", "rachat d'actions", "sell-off",
                  "sell off", "ventes au détail", "la renforcerait", "allégerait la pression", "vente"):
            self.assertIsNone(find_advice(t), t)

    def test_advice_in_watchlist_rejected(self):
        self.d["watchlist"][0]["reason"] = "Signal à l'achat"
        self.assertInvalid("Recommandation interdite dans watchlist")

    def test_advice_in_key_event_rejected(self):
        self.d["key_event"]["watch"] = "Vendre si le chiffre surprend"
        self.assertInvalid("Recommandation interdite dans key_event")

    def test_event_date_required(self):
        self.d["events"][0]["date"] = "16/11/2026"
        self.assertInvalid("Date d'événement invalide")
        self.d = copy.deepcopy(DEMO)
        del self.d["events"][2]["date"]
        self.assertInvalid("Date d'événement invalide")

    def test_past_event_warns(self):
        self.d["events"][0]["date"] = "2026-11-13"
        warnings = validate(self.d)
        self.assertTrue(any("antérieur" in w for w in warnings), warnings)

    def test_risk_needs_trigger_and_invalidation(self):
        self.d["risks"][0]["trigger"] = ""
        self.assertInvalid("Risque incomplet")
        self.d = copy.deepcopy(DEMO)
        del self.d["risks"][2]["invalidation"]
        self.assertInvalid("Risque incomplet")

    def test_agenda_rules(self):
        self.d["agenda"] = [copy.deepcopy(DEMO["agenda"][0]) for _ in range(6)]
        self.assertInvalid("Agenda")
        self.d = copy.deepcopy(DEMO)
        self.d["agenda"][1]["when"] = ""
        self.assertInvalid("Agenda")
        self.d = copy.deepcopy(DEMO)
        self.d["agenda"][0]["date"] = "2026-13-01"
        self.assertInvalid("Agenda")
        self.d = copy.deepcopy(DEMO)
        self.d["agenda"][0]["source_ids"] = ["ABSENT"]
        self.assertInvalid("Agenda")

    def test_unknown_source_kind(self):
        next(s for s in self.d["sources"] if s["id"] == "DEMO")["kind"] = "blog"
        self.assertInvalid("Type de source inconnu : DEMO")

    def test_unusual_change_warns(self):
        market(self.d, "S&P 500")["change_value"] = 65
        warnings = validate(self.d)
        self.assertTrue(any("S&P 500 : variation inhabituelle" in w for w in warnings), warnings)
        self.d = copy.deepcopy(DEMO)
        market(self.d, "UST 10Y")["change_value"] = 80
        self.assertTrue(any("UST 10Y : variation inhabituelle" in w for w in validate(self.d)))

    def test_long_page1_texts_warn(self):
        self.d["diagnostic"]["text"] = "Texte. " * 100
        self.d["key_event"]["why"] = "x" * 300
        self.d["key_event"]["watch"] = "y" * 150
        warnings = validate(self.d)
        self.assertIn("page 1 : diagnostic long", warnings)
        self.assertIn("page 1 : rendez-vous clé long", warnings)

    def test_demo_has_no_warnings(self):
        self.assertEqual(validate(DEMO), [])

    def test_build_report_carries_v02_blocks(self):
        r = build_report(DEMO)
        self.assertEqual(r["key_event"]["event_index"], 0)
        self.assertEqual(len(r["morning"]), 3)
        self.assertEqual(len(r["watchlist"]), 3)
        self.assertEqual(len(r["agenda"]), 2)
        self.assertTrue(r["diagnostic"]["text"])
        self.assertTrue(r["cross_signal"])
        self.assertEqual(r["edition"]["period_start"], "2026-11-13T08:00:00+01:00")



class TestRepeatedFigures(unittest.TestCase):
    """A figure has one place: the 12 markets' levels and daily changes live only in the table."""

    def setUp(self):
        self.d = copy.deepcopy(DEMO)
        self.d["summary"][0]["text"] = "Le S&P 500 et le Nasdaq 100 ont progressé, menés par la technologie."

    def repeats(self):
        return [w for w in validate(self.d) if "déjà dans le tableau" in w]

    def test_rule_respected_gives_no_warning(self):
        self.assertEqual(self.repeats(), [])

    def test_level_in_summary(self):
        self.d["summary"][1]["text"] = "Le CAC 40 a fini à 1 010,00 points."
        self.assertEqual(self.repeats(), ["Synthèse « Actions » : chiffres déjà dans le tableau (CAC 40)"])

    def test_change_in_diagnostic_any_spelling(self):
        for text in ("Le S&P 500 a gagné +0,65 % vendredi.", "Le S&P 500 a gagné 0,65 %.",
                     "S&P 500 : +0.65%.", "Le S&P 500 (" + "\u2212" + "0,58 % pour l'euro)."):
            self.d["diagnostic"]["text"] = text
            self.assertEqual(len(self.repeats()), 1, text)
            self.assertTrue(self.repeats()[0].startswith("Diagnostic : chiffres déjà dans le tableau ("), text)

    def test_level_spellings(self):
        for level in ("1010,00", "1 010,00", "1" + "\u00a0" + "010,00", "1" + "\u202f" + "010,00", "1010.00"):
            self.d["macro"][0]["text"] = "Le CAC 40 vaut " + level + " points."
            self.assertEqual(self.repeats(), ["Analyse « États-Unis » : chiffres déjà dans le tableau (CAC 40)"],
                             level)

    def test_several_markets_one_warning_per_block(self):
        self.d["summary"][2]["text"] = "Le 2 ans à 3,00 %, le 10 ans à 3,20 %, l'euro à 1,1000 dollar."
        self.assertEqual(self.repeats(), ["Synthèse « Taux » : chiffres déjà dans le tableau "
                                          "(Treasury 2 ans, Treasury 10 ans, EUR/USD)"])

    def test_key_event_and_notes(self):
        self.d["key_event"]["why"] = "Le Brent est à 80,00 $."
        market(self.d, "Gold")["notes"] = "Recoupé avec une agence (2 000,00 $)."
        self.assertEqual(self.repeats(), ["Rendez-vous clé : chiffres déjà dans le tableau (Brent)",
                                          "À savoir « Or » : chiffres déjà dans le tableau (Or)"])

    def test_other_numbers_are_not_repeats(self):
        self.d["summary"][1]["text"] = ("Sur le mois, le CAC 40 gagne 2,27 % et le S&P 500 recule de 3,1 % ; "
                                        "le Dow Jones est à 21 010,00 points, +10,65 %, +0,651 %, 0,00 %, +0,58 %, " + "−" + "0,65 %.")
        self.d["summary"][4]["text"] = "Si le 2 ans dépassait 3,10 %, la pression monterait."
        self.assertEqual(self.repeats(), [])

    def test_unavailable_market_and_v01_are_ignored(self):
        self.d["summary"][1]["text"] = "Le WTI n'a pas de valeur ce matin."
        self.assertEqual(self.repeats(), [])
        old = strip_v02(DEMO)
        old["summary"][0]["text"] = "Le S&P 500 a gagné 0,65 %."
        self.assertEqual([w for w in validate(old) if "déjà dans le tableau" in w], [])


class TestReviewFixes(unittest.TestCase):
    def test_v02_blocks_require_schema_version(self):
        d = copy.deepcopy(DEMO)
        del d["schema_version"]
        with self.assertRaisesRegex(ValueError, 'schema_version "0.2" obligatoire'):
            validate(d)

    def test_tiny_change_warns(self):
        d = copy.deepcopy(DEMO)
        market(d, "UST 10Y")["change_value"] = 0.05
        self.assertTrue(any("UST 10Y : variation minuscule" in w for w in validate(d)))
        d = copy.deepcopy(DEMO)
        market(d, "EUR/USD")["change_value"] = -0.0063
        self.assertTrue(any("EUR/USD : variation minuscule" in w for w in validate(d)))

    def test_morning_unusual_and_tiny_warn(self):
        d = copy.deepcopy(DEMO)
        d["morning"][0]["change_value"] = 150
        d["morning"][1]["change_value"] = 0.004
        warnings = validate(d)
        self.assertTrue(any("Nikkei 225 : variation inhabituelle" in w for w in warnings), warnings)
        self.assertTrue(any("Kospi : variation minuscule" in w for w in warnings), warnings)

    def test_morning_item_needs_value_or_change(self):
        d = copy.deepcopy(DEMO)
        d["morning"][0]["value_text"] = ""
        d["morning"][0]["change_value"] = None
        with self.assertRaisesRegex(ValueError, "Bande du matin : ni valeur ni variation"):
            validate(d)

    def test_advice_imperatives_rejected(self):
        for t in ("Renforcez la ligne", "Allégez avant les résultats", "Achetons", "vendons", "renforçons"):
            self.assertIsNotNone(find_advice(t), t)
        for t in ("programme de buy-back", "analystes sell-side", "côté buy side"):
            self.assertIsNone(find_advice(t), t)

    def test_morning_exclusion_anywhere_in_label(self):
        for label in ("Pétrole Brent", "Prix de l'or", "Indice CAC 40", "Brent ICE", "Future Brent",
                      "Taux Bund 10 ans"):
            d = copy.deepcopy(DEMO)
            d["morning"][0]["label"] = label
            with self.assertRaisesRegex(ValueError, "instrument du tableau interdit", msg=label):
                validate(d)
        for label in ("S&P/ASX 200", "Future Nasdaq 100", "Contrat à terme CAC 40", "Euro Stoxx Banks",
                      "Future S&P 500"):
            d = copy.deepcopy(DEMO)
            d["morning"][0]["label"] = label
            validate(d)

    def test_event_date_must_match_verified_hour(self):
        d = copy.deepcopy(DEMO)
        d["events"][1]["date"] = "2026-11-19"
        self.assertTrue(any("date différente de l'heure vérifiée" in w for w in validate(d)))

    def test_contradictory_signs_warn(self):
        d = copy.deepcopy(DEMO)
        d["watchlist"][0]["move_text"] = "-4,2 % vendredi"
        self.assertTrue(any("Société A (fictive) : sens contraire" in w for w in validate(d)))
        d = copy.deepcopy(DEMO)
        market(d, "S&P 500")["change_abs"] = -6.46
        self.assertTrue(any("S&P 500 : signes contraires" in w for w in validate(d)))
        self.assertEqual(validate(DEMO), [])


if __name__ == "__main__":
    unittest.main()
