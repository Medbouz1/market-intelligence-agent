import unittest

from test_ai_support import config

from market_intelligence.ai import categories as c
from market_intelligence.ai import grounding, prose
from market_intelligence.ai.router import ADVICE, GROUNDING, INVALID
from market_intelligence.yahoo.constituents import members

CFG = config()


def reasons(text, **kw):
    return [reason for reason, _problem in prose.check_text(text, grounding.new_grounds(CFG), **kw)]


class AdviceTest(unittest.TestCase):
    def test_no_member_of_the_followed_indices_reads_like_advice(self):
        names = {member["name"] for index in members(CFG).values() for member in index.values()}
        self.assertIn("Best Buy", names)
        self.assertEqual([name for name in sorted(names) if prose.advice_word(name)], [])

    def test_the_name_of_a_listed_company_is_not_advice(self):
        self.assertIsNone(prose.advice_word("Best Buy relève ses prévisions annuelles."))
        for text in ("Best Buy : buy", "A best buy for investors.", "BEST BUY", "Acheter Best Buy."):
            self.assertIsNotNone(prose.advice_word(text), text)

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


class CategoryTest(unittest.TestCase):
    """What the wording allows; the evidence is judged by ``schema_v4.decide_category`` (test_ai_facts)."""

    def test_the_wording_only_lowers_the_proposal(self):
        plain = ("L'inflation est de 2,3 %.",)
        for proposed in ("established", "statement", "expectation", "rumour"):
            self.assertEqual(c.proposal(proposed, "fact", plain), proposed)
        self.assertEqual(c.proposal("established", "interpretation", plain), "statement")

    def test_a_forecast_proposed_as_established_is_an_expectation(self):
        texts = ("La banque prévoit une inflation de 2 %.", "The bank expects inflation of 2%")
        self.assertEqual(c.proposal("established", "fact", texts), "expectation")
        realised = ("L'inflation dépasse l'attente du marché.", "Inflation was higher than expected")
        self.assertEqual(c.proposal("established", "fact", realised), "established")

    def test_hearsay_is_a_rumour_whatever_the_proposal(self):
        for proposed in ("established", "statement", "expectation"):
            self.assertEqual(c.proposal(proposed, "fact", ("selon des sources proches",)), "rumour")

    def test_the_weakest_category_of_several(self):
        self.assertEqual(c.weakest(["established", "statement"]), "statement")
        self.assertEqual(c.weakest(["established", "expectation", "statement"]), "expectation")
        self.assertIsNone(c.weakest([]))


if __name__ == "__main__":
    unittest.main()
