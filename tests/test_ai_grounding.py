import unittest

from test_ai_support import config

from market_intelligence.ai import grounding as g

CFG = config()
DOSSIER = {"edition": "2026-12-01", "asof": "2026-12-01T08:00:00+01:00",
           "faits": ["L'inflation de la zone euro est de 2,3 % en novembre, après 2,1 %.",
                     "La Banque fictive a relevé son taux de 25 points de base.",
                     "Le déficit atteint 1 250,5 milliards de dollars.", "Le G20 se réunit le 9 décembre."],
           "niveau": "4,12 %", "variation": "+12 pb", "evenement": "2026-12-04T14:30:00+01:00", "nombre": 41}


def grounds():
    out = g.new_grounds(CFG)
    g.add_value(out, DOSSIER)
    return out


class ExtractTest(unittest.TestCase):
    DOC = "Communiqué.\nLe taux directeur   est relevé de 0,25 point, à 2,50 %.\nFin."

    def test_only_white_space_may_differ(self):
        self.assertIsNone(g.extract_error("Le taux directeur est relevé de 0,25 point, à 2,50 %.", self.DOC))
        for wrong in ("Le taux directeur est abaissé de 0,25 point", "le taux directeur est relevé de 0,25 point",
                      "Le taux directeur est relevé de 0.25 point", "Le taux directeur… à 2,50 %."):
            self.assertIn("introuvable", g.extract_error(wrong, self.DOC))

    def test_an_empty_or_tiny_extract_proves_nothing(self):
        for extract in ("", None, "2,50 %", "   "):
            self.assertIn("trop court", g.extract_error(extract, self.DOC))
        self.assertIn("trop long", g.extract_error("x" * 2_000, "x" * 3_000))


class FiguresTest(unittest.TestCase):
    def ok(self, text):
        self.assertEqual(g.text_problems(text, grounds()), [], text)

    def refused(self, text, word="dossier"):
        problems = g.text_problems(text, grounds())
        self.assertTrue(problems and word in problems[0], (text, problems))

    def test_figures_of_the_dossier_pass_in_any_spelling(self):
        for text in ("L'inflation ressort à 2,3 %, après 2,1 %.", "Entre 2,1 et 2,3 %.", "Le 10 ans est à 4,12 %.",
                     "Un relèvement de 25 points de base.", "Un relèvement de 25 pb.", "Le déficit atteint 1250,5 milliards.",
                     "Le déficit atteint 1 250,5 milliards.", "Une hausse de 12 pb."):
            self.ok(text)

    def test_absent_or_altered_figures_are_refused(self):
        for text in ("L'inflation ressort à 2,4 %.", "Le 10 ans est à 4,1 %.", "Le 10 ans est à 4,120001 %.",
                     "Une hausse de 13 pb.", "Plus de 300 points.", "Le déficit atteint 1 251 milliards.", "Environ 3 %."):
            self.refused(text)

    def test_the_unit_must_be_the_dossiers(self):
        self.refused("Une hausse de 25 %.", "unité")
        self.refused("L'inflation ressort à 2,3 pb.", "unité")
        self.refused("Le déficit atteint 1 250,5 millions.", "unité")

    def test_figures_written_in_words_before_a_unit_are_checked(self):
        self.ok("Un relèvement de vingt-cinq points de base.")
        self.refused("Un relèvement de cinquante points de base.", "lettres")
        self.refused("Une hausse de trois pour cent.", "lettres")
        self.ok("Trois risques dominent et deux banques centrales se réunissent.")

    def test_dates_hours_and_years_must_be_in_the_dossier(self):
        self.ok("L'emploi est publié vendredi 4 décembre à 14h30, en 2026.")
        self.ok("Réunion le 9 décembre 2026 ; arrêté à 8h00.")
        self.refused("Réunion le 10 décembre.", "date")
        self.refused("Publication à 16h00.", "heure")
        self.refused("Au plus haut depuis 2007.", "année")
        self.refused("Publication le 12/11.", "date")

    def test_a_day_number_is_not_a_licence_for_a_figure(self):
        self.refused("Une hausse de 4 %.")
        self.refused("Le taux gagne 14 pb.")

    def test_names_maturities_and_labels_are_the_enumerated_exceptions(self):
        self.ok("Le S&P 500, le Nasdaq 100, le CAC 40 et l'Euro Stoxx 50 progressent.")
        self.ok("Le Treasury 2 ans et le Bund 10 ans montent ; la pente 2-10 ans s'aplatit.")
        self.ok("Le taux à 2 ans monte, le 10 ans aussi ; le G20 se réunit.")
        self.ok("L'indice Russell 2000 et le Nikkei 225 reculent.")

    def test_a_quarter_is_a_label_in_every_spelling(self):
        self.ok("Hausse au T3, soit le 3e trimestre ; le 1er trimestre fiscal et le 2e semestre suivent.")
        self.ok("Les coûts montent aux 2e et 3e trimestres ; le FQ2 est attendu en mars.")
        self.refused("La société est au 3e rang.", "terme")
        self.refused("Hausse au 5e trimestre.", "terme")

    def test_a_fiscal_year_in_two_digits_gives_its_year(self):
        out = grounds()
        g.add_text(out, "More than 80% of FY27 volume is contracted, and about half of FY 2028.")
        self.assertEqual(g.text_problems("80 % des volumes de l'exercice 2027, la moitié de 2028.", out), [])
        self.assertTrue(g.text_problems("80 % des volumes de l'exercice 2029.", out))

    def proved(self, text, extract):
        out = g.new_grounds(CFG)
        g.add_text(out, extract)
        return g.text_problems(text, out)

    def test_an_amount_glued_to_its_unit_is_a_figure(self):
        for text, extract in (("Un relèvement de 25 pb, à 4,25 %.", "raised the rate by 25bps to 4.25%"),
                              ("Un investissement de 24 milliards de dollars.", "capex is about $24B"),
                              ("63,61 milliards, contre 62,16 milliards attendus.", "Revenue $63.61B vs $62.16B est"),
                              ("Un achat de 3,5 milliards d'euros.", "a €3.5bn deal"),
                              ("Un rachat de 500 millions de dollars.", "a $500M buyback"),
                              ("Un relèvement de 25pb.", "a rise of 25 basis points"),
                              ("Environ €34.9b dans l'énergie.", "generates about €34.9b in Energy Management"),
                              ("3M recule.", "3M shares fell")):
            self.assertEqual(self.proved(text, extract), [], text)
        self.assertTrue(self.proved("Un investissement de 24 millions de dollars.", "capex is about $24B"))
        self.assertTrue(self.proved("Un investissement de 25 milliards de dollars.", "capex is about $24B"))

    def test_an_english_trillion_is_a_thousand_french_milliards(self):
        self.assertEqual(self.proved("Près de 1 800 milliards de dollars.", "may rise to $1.8 trillion"), [])
        self.assertEqual(self.proved("Près de 10 000 milliards d'euros.", "hold around €10T in deposits"), [])
        self.assertTrue(self.proved("Près de 1,8 milliard de dollars.", "may rise to $1.8 trillion"))

    def test_two_days_joined_before_one_month_are_two_dates(self):
        for text, extract in (("Réunion des 8 et 9 décembre.", "the Federal Reserve's Dec. 8-9 meeting"),
                              ("Sondage mené du 7 au 9 décembre 2026.", "economists polled December 7-9, 2026"),
                              ("Sondage mené du 7 au 9 décembre.", "polled by Reuters from Dec. 7 to 9"),
                              ("Résultats attendus le 30 mars 2027.", "Next earnings: tentatively Mar 30, 2027.")):
            self.assertEqual(self.proved(text, extract), [], text)
        self.assertTrue(self.proved("Réunion des 8 et 10 décembre.", "the Federal Reserve's Dec. 8-9 meeting"))
        self.assertTrue(self.proved("Une hausse de 9 %.", "the Federal Reserve's Dec. 8-9 meeting"))

    def test_a_duration_is_not_a_maturity(self):
        self.refused("Au plus bas depuis 10 ans.")
        self.refused("Le taux à 7 ans monte.")

    def test_glued_digits_are_words_of_the_dossier_or_refused(self):
        self.refused("La société A380 recule.", "terme")
        out = grounds()
        g.add_text(out, "commandes d'A380")
        self.assertEqual(g.text_problems("Les commandes d'A380 montent.", out), [])

    def test_source_references_never_open_a_figure(self):
        self.refused("F41 : hausse de 42 points.")

    def test_a_negative_sign_does_not_matter_but_the_digits_do(self):
        self.ok("Une variation de −12 pb.")

    def test_bare_numbers_take_any_unit(self):
        self.ok("41 pages ouvertes.")

    def test_any_figure_can_be_listed(self):
        self.assertEqual(g.figures_in("Le S&P 500 gagne 0,62 % le 4 décembre.", CFG), ["0,62"])
        self.assertEqual(g.figures_in("Le CAC 40 recule.", CFG), [])


class WordNumberTest(unittest.TestCase):
    def test_french_number_words(self):
        for words, value in (("vingt-cinq", 25), ("soixante-quinze", 75), ("quatre-vingt-dix", 90), ("deux cents", 200),
                             ("cinquante et un", 51), ("quatre-vingts", 80)):
            self.assertEqual(g._word_value(words), value, words)


class SignAndDateTest(unittest.TestCase):
    def test_negative_values_need_a_sign_or_a_decrease(self):
        self.assertIsNone(g.sign_error(-0.4, "Output fell by 0.4% in October."))
        self.assertIsNone(g.sign_error(-0.4, "Output: −0.4 %"))
        self.assertIn("négative", g.sign_error(-0.4, "Output rose by 0.4%."))
        self.assertIn("contraire", g.sign_error(0.4, "Output: -0.4 %"))
        self.assertIsNone(g.sign_error(0.4, "Output rose by 0.4% after -0.6% in September."))

    def test_dates_are_read_in_three_languages(self):
        for text in ("le 4 décembre 2026", "4 December 2026", "December 4, 2026", "am 4. Dezember 2026", "2026-12-04",
                     "04/12/2026"):
            self.assertIn((12, 4), g.days_in(text), text)
        self.assertEqual(g.hours_in("at 14:30 CET, 8h00"), {(14, 30), (8, 0)})
        self.assertTrue(g.mentions_month("im November", 11))
        self.assertFalse(g.mentions_month("in October", 11))

    def test_abbreviated_months_are_dates(self):
        for text in ("the Dec. 4 meeting", "Dec 4, 2026", "4 Dec. 2026", "on 4 Dec", "le 4 déc.", "Dec. 4th"):
            self.assertIn((12, 4), g.days_in(text), text)
        for text, day in (("since Sept. 9", (9, 9)), ("Jan. 15", (1, 15)), ("le 3 févr.", (2, 3)), ("12 juil.", (7, 12))):
            self.assertEqual(g.days_in(text), {day}, text)
        self.assertTrue(g.mentions_month("on Nov. 19", 11))

    def test_a_weekday_or_a_number_word_is_not_a_month(self):
        self.assertEqual(g.days_in("mar. 8"), set())                 # mardi
        self.assertEqual(g.days_in("march stalls at 5"), set())
        self.assertFalse(g.mentions_month("les sept banques", 9))

    def test_a_french_text_may_quote_the_date_of_an_english_extract(self):
        known = g.new_grounds(CFG)
        g.add_text(known, "The highest level since Nov. 19, ahead of the Dec. 9 meeting.")
        self.assertEqual(g.text_problems("Au plus haut depuis le 19 novembre, avant la réunion du 9 décembre.", known), [])
        self.assertNotEqual(g.text_problems("Au plus haut depuis le 18 novembre.", known), [])


if __name__ == "__main__":
    unittest.main()
