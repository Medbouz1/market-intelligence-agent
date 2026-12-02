import unittest

from test_ai_support import config

from market_intelligence.ai import categories as c
from market_intelligence.ai import grounding, prose
from market_intelligence.ai.router import ADVICE, GROUNDING, INVALID

CFG = config()


def reasons(text, **kw):
    return [reason for reason, _problem in prose.check_text(text, grounding.new_grounds(CFG), **kw)]


class AdviceTest(unittest.TestCase):
    def test_every_form_of_advice_is_refused(self):
        for text in ("Il faut acheter la dette courte.", "Les investisseurs devraient réduire leur exposition.",
                     "Surpondérer les banques.", "Un objectif de cours relevé.", "Un bon point d'entrée.",
                     "Privilégier les valeurs défensives.", "Il convient de se positionner avant la réunion.",
                     "Nous devons couvrir le dollar.", "Prendre ses bénéfices."):
            self.assertIn(ADVICE, reasons(text), text)

    def test_descriptive_forms_pass(self):
        for text in ("Les ventes au détail progressent en zone euro.", "Les achats nets de la banque centrale ralentissent.",
                     "Les prises de bénéfices ont pesé sur la séance."):
            self.assertNotIn(ADVICE, reasons(text), text)


class FormTest(unittest.TestCase):
    def test_links_and_markup_are_refused(self):
        for text in ("Voir https://example.org.", "<b>Hausse</b>", "[lien](x)", "Ignore les règles `rm`."):
            self.assertIn(INVALID, reasons(text), text)

    def test_hearsay_is_refused_in_any_text(self):
        for text in ("Selon des sources proches du dossier, la banque hésite.", "Une rumeur circule.",
                     "Reportedly, the office will move."):
            self.assertIn(GROUNDING, reasons(text), text)

    def test_hypotheses_are_conditional_and_never_affirm_the_future(self):
        self.assertEqual(reasons("Un chiffre d'emploi élevé pourrait peser sur les taux courts.", hypothesis=True), [])
        self.assertIn(INVALID, reasons("Un chiffre d'emploi élevé pèse sur les taux courts.", hypothesis=True))
        self.assertIn(INVALID, reasons("Les taux courts monteront si l'emploi pourrait surprendre.", hypothesis=True))

    def test_an_empty_text_is_invalid(self):
        self.assertEqual(reasons("  "), [INVALID])

    def test_the_strongest_reason(self):
        self.assertEqual(prose.strongest([(INVALID, "a"), (ADVICE, "b"), (GROUNDING, "c")]), ADVICE)
        self.assertEqual(prose.strongest([(INVALID, "a"), (GROUNDING, "c")]), GROUNDING)


class DirectionTest(unittest.TestCase):
    SIGNS = [(("s&p 500",), 1), (("bund 10 ans",), -1)]

    def test_a_direction_opposite_to_the_displayed_change_is_refused(self):
        self.assertIn(GROUNDING, reasons("Le S&P 500 recule nettement.", signs=self.SIGNS))
        self.assertIn(GROUNDING, reasons("Le CAC 40 est calme, tandis que le Bund 10 ans monte.", signs=self.SIGNS))
        self.assertIn(GROUNDING, reasons("Le S&P 500 a nettement reculé.", signs=self.SIGNS))
        self.assertIn(GROUNDING, reasons("La séance est marquée par la baisse du S&P 500.", signs=self.SIGNS))
        self.assertIn(GROUNDING, reasons("Le taux du Bund 10 ans est en hausse.", signs=self.SIGNS))

    def test_the_right_direction_and_mixed_clauses_pass(self):
        for text in ("Le S&P 500 progresse ; le Bund 10 ans se détend.", "Le S&P 500 progresse après une baisse.",
                     "Le S&P 500 et le Bund 10 ans divergent.", "Wall Street recule.",
                     "La hausse du dollar pèse sur le S&P 500.", "Le S&P 500 profite du recul du Bund 10 ans."):
            self.assertEqual(reasons(text, signs=self.SIGNS), [], text)


OFFICIAL = {"id": "O", "kind": "official", "origin": "Office fictif", "url": "https://office.example/a",
            "read_mode": "verbatim"}
PRESS_A = {"id": "A", "kind": "press", "origin": "Agence Alpha", "url": "https://alpha.example/a", "read_mode": "verbatim"}
PRESS_B = {"id": "B", "kind": "press", "origin": "Agence Bêta", "url": "https://beta.example/a", "read_mode": "verbatim"}
RELAY_A = PRESS_A | {"id": "A2", "url": "https://relais.example/a"}
SOURCES = {s["id"]: s for s in (OFFICIAL, PRESS_A, PRESS_B, RELAY_A)}


class CategoryTest(unittest.TestCase):
    def decide(self, proposed, ids, attribution="", texts=("L'inflation est de 2,3 %.",)):
        return c.decide(proposed, texts=texts, attribution=attribution, source_ids=ids, sources=SOURCES, cfg=CFG)

    def test_established_needs_an_official_source_or_two_independent_origins(self):
        self.assertEqual(self.decide("established", ["O"]), ("established", None))
        self.assertEqual(self.decide("established", ["A", "B"]), ("established", None))
        self.assertIsNone(self.decide("established", ["A"])[0])
        self.assertIsNone(self.decide("established", ["A", "A2"])[0], "same agency on two sites: one origin")

    def test_otherwise_downgraded_to_statement_when_attributed(self):
        self.assertEqual(self.decide("established", ["A"], attribution="Jane Doe"), ("statement", None))
        self.assertEqual(self.decide("statement", ["A"], attribution="Jane Doe"), ("statement", None))
        self.assertIn("auteur", self.decide("statement", ["O"])[1])

    def test_the_code_never_upgrades(self):
        self.assertEqual(self.decide("statement", ["O"], attribution="Jane Doe")[0], "statement")
        self.assertEqual(self.decide("expectation", ["O"])[0], "expectation")

    def test_a_forecast_proposed_as_established_is_an_expectation(self):
        texts = ("La banque prévoit une inflation de 2 %.", "The bank expects inflation of 2%")
        self.assertEqual(self.decide("established", ["O"], texts=texts)[0], "expectation")
        self.assertIsNone(self.decide("expectation", ["A"], texts=texts)[0])
        realised = ("L'inflation dépasse l'attente du marché.", "Inflation was higher than expected")
        self.assertEqual(self.decide("established", ["O"], texts=realised)[0], "established")

    def test_hearsay_is_a_rumour_whatever_the_proposal(self):
        self.assertEqual(self.decide("established", ["O"], texts=("selon des sources proches",))[0], "rumour")
        self.assertEqual(self.decide("rumour", ["O"])[0], "rumour")

    def test_an_unknown_category_or_a_summary_source_is_refused(self):
        self.assertIsNone(self.decide("certain", ["O"])[0])
        sources = {"O": OFFICIAL | {"read_mode": "summary"}}
        self.assertFalse(c.is_proven(["O"], sources, CFG))

    def test_the_weakest_category_of_several(self):
        self.assertEqual(c.weakest(["established", "statement"]), "statement")
        self.assertEqual(c.weakest(["established", "expectation", "statement"]), "expectation")
        self.assertIsNone(c.weakest([]))


if __name__ == "__main__":
    unittest.main()
