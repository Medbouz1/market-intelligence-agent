import unittest

from test_ai_support import config

from market_intelligence.ai import categories as c
from market_intelligence.ai import grounding, prose
from market_intelligence.ai.router import ADVICE, GROUNDING, INVALID
from market_intelligence.schema_v2 import find_advice
from market_intelligence.yahoo.constituents import members

CFG = config()

ADVISED = (
    "Les investisseurs ont tout intérêt à réduire leur exposition aux actions.",
    "Réduire l'exposition aux valeurs technologiques pourrait limiter le risque avant la Fed.",
    "Réduire fortement ses positions avant la Fed.", "Éviter toute exposition au secteur.",
    "Mieux vaut rester à l'écart des valeurs bancaires.", "Il serait prudent de sortir des valeurs pétrolières.",
    "Sortir du titre avant les résultats.", "Les valeurs bancaires sont à éviter.", "Évitez les valeurs cycliques.",
    "Le moment paraît opportun pour entrer sur l'or.", "L'achat de Treasuries à 10 ans paraît opportun.",
    "Conserver l'or en portefeuille reste pertinent.", "Conserver les valeurs de croissance.",
    "Le titre mérite une place en portefeuille.", "Gardez de la trésorerie.",
    "Il vaut mieux attendre avant de revenir sur le secteur.", "On peut se repositionner sur le Bund.",
    "Profiter des points bas pour se placer sur les petites capitalisations.", "Se positionner avant la décision.",
    "Prendre position sur le dollar semble judicieux.", "Il convient de s'exposer aux valeurs défensives.",
    "Le repli offre un point d'achat intéressant.", "Une opportunité de vente sur le secteur.",
    "À surveiller de près pour un achat.", "Investors should avoid long duration.", "A buying opportunity in small caps.",
    "Our top pick is gold.", "Goldman upgraded the stock to outperform.", "JPMorgan downgraded the shares to neutral.",
    "Morgan Stanley passe le titre de neutre à surpondération.", "UBS relève son conseil à l'achat.",
    "Bank of America dégrade la valeur à sous-performance.", "Le courtier passe à l'achat sur la valeur.",
    "Le titre passe de vente à neutre.", "Renault relevé à neutre par Barclays.",
    "Goldman relève son opinion sur la valeur.", "Jefferies relève son objectif à 250 dollars.",
    "Goldman porte son objectif de 230 à 250 dollars.", "Barclays abaisse son objectif sur Renault à 35 euros.",
    "Objectif relevé à 250 $.", "Raises its target to $250.",
)
# Families of the guards in their descriptive forms, and wordings of real editions without their figures.
ORDINARY = (
    "Les valeurs de croissance évitent la baisse.", "La Fed réduit son bilan.", "Une sortie de récession se dessine.",
    "La position de la BCE reste inchangée.", "L'économie devrait éviter une récession.",
    "L'intervention vise à éviter une nouvelle chute des valeurs bancaires.", "Les fonds réduisent leur exposition aux actions.",
    "Les entreprises veulent réduire leurs coûts et leur dette.", "Le groupe va réduire le nombre de titres en circulation.",
    "La BCE va réduire son portefeuille d'obligations.", "La BCE prévoit de conserver les titres jusqu'à l'échéance.",
    "La Fed pourrait conserver une position attentiste.", "La BCE refuse de prendre position sur le change.",
    "Les capitaux sortent des valeurs technologiques.", "La Banque du Japon pourrait sortir de sa politique de taux négatifs.",
    "Les opérateurs se positionnent avant la Fed.", "Les investisseurs sont restés à l'écart.",
    "La Chine risque de s'exposer à des droits de douane.", "Le distributeur ferme cinquante points de vente.",
    "Le dollar pourrait profiter de la hausse des taux.", "La surperformance des petites valeurs se poursuit.",
    "Le yen garde son statut de valeur refuge.", "S&P abaisse la note de la France à A+.",
    "La politique monétaire passe de restrictive à neutre.", "La BCE relève à 2,50 % son taux directeur.",
    "La banque vise toujours son objectif d'inflation à 2 %.", "Le groupe relève son objectif annuel à 10 milliards de dollars.",
    "L'Opep relève son objectif de production à 2 millions de barils.", "Le moment choisi par la Fed surprend.",
    "Les achats nets de la banque centrale ralentissent.", "Les achats d'opportunité ont soutenu le marché.",
    "Ces actions visent à éviter une pénurie.", "Le secteur cherche à éviter une grève.",
    "La fin d'année est un moment propice aux arbitrages.", "Le groupe maintient son conseil de surveillance.",
    "La place de l'or dans les portefeuilles des banques centrales progresse.",
    "Le groupe confirme la valeur de la vente de sa filiale.", "La fin de l'anonymat des transactions inquiète le secteur.",
    "Selon le département du Travail, les offres d'emploi montent.", "Selon une enquête de la banque, l'activité ralentit.",
    "Selon un responsable de la banque centrale, Anne Martin, la pause se justifie.",
    "Plusieurs responsables de la BCE ont plaidé pour une pause.", "Les responsables de la Fed jugent l'inflation trop élevée.",
    "La principale source de l'inflation reste l'énergie.", "La société anonyme publie ses comptes.",
    "Fed officials said inflation remains too high.", "Officials told lawmakers the programme will continue.",
    "The main source of growth was exports, the bank said.", "Jerome Powell told reporters that rates are restrictive.",
    # real editions
    "Les acheteurs sont revenus mardi à Wall Street sur l'intelligence artificielle et les puces.",
    "Les valeurs d'intelligence artificielle mènent la hausse, mais presque autant de valeurs baissent que montent.",
    "Un élargissement de la hausse pourrait réduire la dépendance aux valeurs d'intelligence artificielle.",
    "Une surprise à la hausse pourrait relever les chances d'un mouvement plus fort ; une surprise à la baisse pourrait les réduire.",
    "Un emploi plus faible pourrait réduire la probabilité d'une hausse.", "Les valeurs de croissance pourraient en profiter.",
    "Des signaux mêlés pourraient laisser la hausse favorite, selon la lecture du média.",
    "Selon l'agence, la hausse tient aux attaques contre la navigation et aux signes d'une demande plus forte.",
    "L'agence attribue la remontée des rendements à la flambée du pétrole et à des données solides.",
    "Selon l'agence, les investisseurs anticipent une nouvelle hausse de taux de la Fed et de la BCE.",
    "Les contrats à terme sur actions baissent, davantage sur la technologie.", "Les valeurs exposées à l'énergie importée baissent.",
    "Une audition défavorable pourrait ouvrir une longue période d'examen du secteur.",
    "Le risque d'inflation pourrait continuer de peser sur les rendements.", "Cession du contrôle de sa filiale étrangère.",
    "Le rebond pourrait se poursuivre sans s'élargir au reste du marché.", "Les rendements courts pourraient se stabiliser.",
    "La lecture pourrait traduire une croissance plus solide, plutôt qu'un assouplissement des conditions financières.",
)
ANONYMOUS = (
    "The company is in talks, according to people with knowledge of the matter.", "people with direct knowledge of the plan",
    "A person familiar with the matter said so.", "According to two sources familiar with the plans, a hike is considered.",
    "Three sources told Reuters that the group will delay.", "Sources told Bloomberg the deal could be announced.",
    "according to sources", "The ECB is considering a pause, sources say.", "two sources said on Tuesday",
    "an official who asked not to be named", "An official declined to be named.", "a person briefed on the matter",
    "a source close to the talks said", "according to those familiar with the matter",
    "Un banquier proche du dossier évoque un report.", "The group is said to be exploring a sale.", "Market chatter points to a takeover.",
    "Selon une source proche du dossier, le groupe étudie une cession.", "Selon deux sources, l'Opep retarderait sa hausse.",
    "Selon une personne au fait du dossier, une offre serait prête.", "Selon trois responsables, l'accord tient.",
    "D'après une personne proche des discussions, l'accord serait imminent.", "Selon nos sources, la fusion est prête.",
    "Selon nos informations, la fusion serait annoncée jeudi.", "Selon plusieurs sources citées par Reuters, la hausse tarderait.",
    "Des personnes au courant des discussions évoquent un report.", "Le groupe serait en discussions, croit savoir Bloomberg.",
    "Un responsable sous couvert d'anonymat évoque un report.", "Selon des sources proches",
)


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

    def test_the_shared_guard_reads_actions_moments_ratings_and_targets(self):
        for text in ADVISED:
            self.assertIsNotNone(find_advice(text), text)

    def test_ordinary_market_sentences_pass(self):
        for text in ORDINARY:
            self.assertIsNone(prose.advice_word(text), text)
            self.assertFalse(prose.is_hearsay(text), text)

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

    def test_an_anonymous_source_is_hearsay_whatever_its_wording(self):
        for text in ANONYMOUS:
            self.assertTrue(prose.is_hearsay(text), text)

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
