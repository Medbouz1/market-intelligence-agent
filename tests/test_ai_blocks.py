"""Dossier and block builders: what each block accepts and refuses, element by element."""
import json
import unittest
from decimal import Decimal

from test_ai_support import clone, config, demo_snapshot, load, named

from market_intelligence.ai import blocks, blocks_sectors
from market_intelligence.ai.blocks_base import internal_codes, make_context, with_alternatives
from market_intelligence.ai.dossier import build_dossier
from market_intelligence.engine import data_report
from market_intelligence.fmt import NB

CFG = config()


def facts():
    """Grounded facts, in the order of the fictitious research."""
    def fact(text, category, *ids, kind="fact", attribution="", extract="", **kw):
        return {"id": "x", "text": text, "kind": kind, "category": category, "attribution": attribution, "theme": "t",
                "section": "s", "zone": "z", "sector": "", "company": "", "source_ids": list(ids),
                "evidence": [{"source_id": ids[0], "extract": extract or text}], "extraction": {}} | kw
    return named([
        fact("Le S&P 500 a gagné 3,1 % en novembre.", "established", "RELAIS-1", "PRESS-BETA"),
        fact("La Banque centrale fictive juge que le risque d'inflation reste orienté à la hausse.", "statement", "OFF-BC",
             attribution="Fictitious Central Bank"),
        fact("Selon l'Agence Alpha, la hausse des taux courts reflète une inflation européenne plus forte que prévu.",
             "statement", "RELAIS-2", kind="interpretation", attribution="Agence Alpha"),
        fact("Selon l'Agence Bêta, les contrats à terme donnent une probabilité de 70 % au maintien des taux le 9 décembre, "
             "20 % à une baisse et 10 % à une hausse.", "expectation", "PRESS-BETA", attribution="Agence Bêta"),
        fact("Société A (fictive) relève ses prévisions annuelles de chiffre d'affaires.", "statement", "OFF-SOC-A",
             attribution="Société A (fictive)", sector="Technologie", company="Société A (fictive)"),
        fact("L'Organisation fictive des producteurs a confirmé une réunion le 7 décembre.", "statement", "RELAIS-2",
             attribution="Agence Alpha (fictive)", sector="Énergie"),
        {"mover": "AAA", "reason": "Prévisions annuelles relevées", "source_ids": ["OFF-SOC-A"],
         "evidence": [{"source_id": "OFF-SOC-A", "extract": "Société A raises its guidance."}], "extraction": {}},
    ])


class BlockCase(unittest.TestCase):
    def setUp(self):
        self.snapshot = demo_snapshot()
        self.dossier = build_dossier(self.snapshot, data_report(self.snapshot, CFG), facts(), CFG)
        self.ctx = make_context(self.snapshot, self.dossier, CFG)
        self.raw = load("edition_answer.json")

    def draft(self, *wanted):
        return blocks.evaluate(self.raw, {}, self.ctx, wanted or blocks.ORDER)

    def detail(self, block, *wanted):
        return " | ".join(r["element"] + " : " + r["detail"] for r in self.draft(*(wanted or (block,))).of(block))

    def refused(self, block, word, *wanted, reason=None):
        draft = self.draft(*(wanted or (block,)))
        details = " | ".join(r["element"] + " : " + r["detail"] for r in draft.of(block))
        self.assertIn(word, details)
        if reason:
            self.assertIn(reason, {r["reason"] for r in draft.of(block)})


class DossierTest(BlockCase):
    def test_levels_are_reserved_and_moves_are_in_words(self):
        view = self.dossier.view()
        first = view["marches"][0]
        self.assertEqual((first["instrument"], first["mouvement"]), ("S&P 500", "hausse"))
        self.assertNotIn("100,50", json.dumps(view["marches"], ensure_ascii=False))
        self.assertEqual(view["niveaux_reserves"]["MK1"], {"niveau": "1 100,50", "variation": "+0,62 %"})
        self.assertNotIn("niveaux_reserves", self.dossier.view(levels=False))

    def test_a_text_may_only_quote_the_entries_it_cites(self):
        self.assertIn(Decimal("3.1"), self.dossier.grounds(["F1"]).numbers)
        self.assertNotIn(Decimal("3.1"), self.dossier.grounds(["F2"]).numbers)
        self.assertNotIn(Decimal("3.06"), self.dossier.grounds(["MK4"]).numbers)
        self.assertIn(Decimal("3.06"), self.dossier.grounds(["MK4"], levels=True).numbers)

    def test_what_is_not_collected_is_named(self):
        self.assertIn("CAC 40", self.dossier.header["non_collecte"])
        self.assertNotIn("CAC 40", {e.data["label"] for e in self.dossier.of("market")})

    def test_the_dossier_is_deterministic(self):
        again = build_dossier(self.snapshot, data_report(self.snapshot, CFG), facts(), CFG)
        self.assertEqual(self.dossier.text(), again.text())

    def test_the_quant_block_gives_measures_and_movers(self):
        kinds = {entry.view["mesure"] for entry in self.dossier.of("quant")}
        self.assertEqual(kinds, {"rotation sectorielle", "largeur du marché", "volatilité implicite",
                                 "corrélation des variations quotidiennes"})
        self.assertEqual([e.view.get("raison") for e in self.dossier.of("mover")], ["Prévisions annuelles relevées", None])

    def test_a_trading_idea_is_a_stock_to_explain_unless_it_is_already_there(self):
        report = data_report(self.snapshot, CFG)
        self.snapshot["quant"]["ideas"] = [{"universe": "États-Unis", "date": "2026-11-30", "source_ids": ["AGG"], "rule": {"fall_sessions": 5}, "new": [
            {"ticker": "BBB", "name": "Société B (fictive)", "sector": "Énergie", "change_1d": -5.2, "fall": -13.0},
            {"ticker": "CCC", "name": "Société C (fictive)", "sector": None, "change_1d": 0.4, "fall": -10.6}]}]
        dossier = build_dossier(self.snapshot, report, facts(), CFG)
        entries = dossier.of("mover")
        self.assertEqual([entry.data["row"]["ticker"] for entry in entries], ["AAA", "BBB", "CCC"])
        self.assertEqual((entries[2].view["trading_idea"], entries[2].view["mouvement"]), ("États-Unis", "baisse"))
        self.assertEqual(entries[2].levels["variation"], "−10,60 % en 5 séances (séance du lundi 30 novembre)".replace(" %", NB + "%"))
        self.assertEqual([entry.view.get("trading_idea") for entry in entries[:2]], [None, "États-Unis"])
        watched = blocks_sectors._watch({"mover": entries[2].ref, "reason": "Baisse partagée", "refs": []},
                                        make_context(self.snapshot, dossier, CFG))
        self.assertEqual((watched["move_text"], watched["direction"]), (entries[2].levels["variation"], -1))

    def test_horizons_keep_the_unit_of_their_row(self):
        from market_intelligence.ai.dossier import _horizon_texts
        for unit, text in (("%", "+1,5 %"), ("pts", "+1,5 pts"), ("pb", "+2 pb")):
            self.assertEqual(_horizon_texts({"unit": unit, "5d": 1.5, "mtd": None}), {"sur_5_seances": text})
        self.assertEqual(_horizon_texts({"unit": "?", "5d": 1.5}), {})
        self.snapshot["quant"]["horizons"].append({"instrument": "VIX", "unit": "pts", "5d": -2.4})
        dossier = build_dossier(self.snapshot, data_report(self.snapshot, CFG), [], CFG)
        vix = next(e for e in dossier.of("ext") if e.data["code"] == "VIX")
        self.assertEqual(vix.view["sur_5_seances"], "−2,4 pts")

    def test_a_dossier_without_quant_nor_report_still_works(self):
        snapshot = demo_snapshot()
        snapshot.pop("quant")
        dossier = build_dossier(snapshot, None, [], CFG)
        self.assertFalse(dossier.is_empty())
        self.assertEqual(dossier.of("quant"), [])

    def test_an_empty_dossier_says_so(self):
        snapshot = demo_snapshot()
        for item in snapshot["markets"] + snapshot["markets_ext"]:
            item["value"] = None
        snapshot["releases"] = []
        self.assertTrue(build_dossier(snapshot, None, [], CFG).is_empty())

    def test_the_events_of_the_block_are_priority_even_when_it_is_short(self):
        self.assertEqual([e.data["index"] for e in self.dossier.of("event")][:4], [0, 1, 2, None])
        snapshot = demo_snapshot()
        snapshot["events"] = snapshot["events"][:2]
        self.assertEqual([e.data["index"] for e in build_dossier(snapshot, None, [], CFG).of("event")][:3], [0, 1, None])


class ClaimTest(BlockCase):
    def test_the_reference_answer_is_entirely_accepted(self):
        draft = self.draft()
        self.assertEqual((draft.refused, draft.rejections, draft.notes), ({}, [], []))

    def test_a_figure_must_come_from_a_cited_entry(self):
        self.raw["summary"][0]["refs"] = ["MK2", "F2"]
        self.refused("summary", "synthèse 1 : chiffre absent du dossier (3,1 %)", reason="grounding_rejected")

    def test_levels_daily_changes_and_release_values_are_not_prose(self):
        for text, word in (("Le S&P 500 finit à 1 100,50 points.", "1100,50"), ("Le S&P 500 gagne 0,62 %.", "0,62"),
                           ("Les taux courts gagnent 6 pb.", "6 pb"), ("L'inflation atteint 2,3 %.", "2,3")):
            self.raw["summary"][0].update(text=text, refs=["MK1", "MK4", "RL1"])
            self.refused("summary", "chiffre absent du dossier (" + word)

    def test_an_unknown_reference_refuses_the_element(self):
        self.raw["summary"][0]["refs"] = ["MK1", "F99"]
        self.refused("summary", "référence inconnue (F99)", reason="invalid_output")

    def test_references_and_source_ids_never_appear_in_the_prose(self):
        self.raw["summary"][0]["text"] = "Wall Street monte (MK1)."
        self.refused("summary", "référence interne dans le texte (MK1)")
        self.raw["summary"][0]["text"] = "Wall Street monte, selon OFF-INDEX."
        self.refused("summary", "identifiant interne dans le texte (OFF-INDEX)")

    def test_a_statement_is_written_with_its_author(self):
        self.raw["macro"][1]["text"] = "Le risque d'inflation reste orienté à la hausse."
        self.refused("macro", "propos rapporté sans son auteur")

    def test_a_forecast_is_written_as_a_forecast(self):
        self.raw["macro"][2]["text"] = "Selon l'Agence Bêta, les taux sont maintenus le 9 décembre à 70 %."
        self.refused("macro", "prévision présentée comme un fait")

    def test_an_author_is_one_of_the_cited_entries(self):
        self.raw["summary"][2]["text"] = "Selon Reuters, la hausse des taux courts reflète une inflation plus forte que prévu."
        self.refused("summary", "auteur absent des entrées citées (Reuters)")

    def test_institutions_have_their_usual_french_names(self):
        draft = clone(self.raw)
        self.dossier.entries["F2"].extracts = ("The European Central Bank judged that risks remained tilted to the upside.",)
        draft["macro"][1]["text"] = "Selon la BCE, le risque d'inflation reste orienté à la hausse."
        self.raw = draft
        self.assertNotIn("auteur absent", self.detail("macro"))

    def test_an_interpretation_rests_on_an_attributed_fact(self):
        self.raw["summary"][2]["refs"] = ["MK4"]
        self.refused("summary", "lecture sans fait attribué")

    def test_a_hypothesis_is_conditional_with_an_alternative(self):
        self.raw["summary"][3]["alternatives"] = []
        self.refused("summary", "sans explication de rechange")
        self.raw["summary"][3].update(alternatives=["flux de fin de mois"], text="Un emploi élevé prolonge la hausse des taux.")
        self.refused("summary", "non formulée au conditionnel")

    def test_the_direction_of_a_market_is_that_of_the_dossier(self):
        self.raw["summary"][0].update(text="Le S&P 500 recule lundi.", refs=["MK1"])
        self.refused("summary", "sens contraire")

    def test_one_figure_one_place(self):
        self.raw["macro"][3].update(text="Sur le mois, l'indice a gagné 3,1 %.", refs=["F1", "RL2"])
        self.refused("macro", "chiffre déjà cité (synthèse 1)", "summary", "macro")

    def test_a_fact_is_presented_once(self):
        self.raw["macro"][3].update(text="L'Organisation des producteurs, selon l'Agence Alpha, se réunit bientôt.", refs=["F6"])
        self.refused("macro", "fait déjà présenté", "summary", "macro")

    def test_advice_is_refused_whatever_the_block(self):
        self.raw["macro"][0]["text"] = "Privilégier les banques européennes."
        self.refused("macro", "formulation de conseil", reason="advice_rejected")

    def test_a_block_needs_enough_elements(self):
        for item in self.raw["summary"][1:]:
            item["refs"] = ["F99"]
        draft = self.draft("summary")
        self.assertEqual(draft.refused, {"summary": "invalid_output"})

    def test_figures_of_the_quant_measures_may_be_quoted_once_with_their_reference(self):
        self.raw["summary"][0].update(text="La hausse est large : 57,4 % des valeurs dépassent leur moyenne de 50 jours.", refs=["QT3"])
        self.assertEqual(self.detail("summary"), "")


class OtherBlocksTest(BlockCase):
    def test_the_diagnostic_cites_what_the_sections_cite(self):
        self.raw["diagnostic"]["refs"] = ["MX3"]
        self.refused("diagnostic", "aucune référence reprise", "summary", "macro", "diagnostic")

    def test_the_diagnostic_holds_no_hypothesis_and_waits_for_the_sections(self):
        self.raw["diagnostic"]["text"] = "Les taux courts pourraient encore monter après l'inflation de la zone euro."
        self.refused("diagnostic", "hypothèse ou futur", "summary", "macro", "diagnostic")
        draft = blocks.evaluate({"diagnostic": self.raw["diagnostic"]}, {}, self.ctx, ("summary", "diagnostic"))
        self.assertIn("diagnostic", draft.waiting)

    def test_the_key_event_is_one_of_the_three(self):
        self.raw["key_event"]["event"] = "EV5"
        self.refused("key_event", "non prioritaire")
        self.raw["key_event"].update(event="EV1", watch="Les taux courts montent.")
        self.refused("key_event", "conditionnel")
        self.raw["key_event"].update(event="")
        self.assertEqual(self.draft("key_event").refused, {"key_event": "input_missing"})

    def test_readings_follow_the_existing_rules(self):
        readings = self.raw["cross_asset"]["readings"]
        readings[0]["text"] = "Les taux courts montent sous l'effet de l'inflation."
        readings[1]["refs"] = []
        readings[2]["alternatives"] = []
        details = self.detail("cross_asset")
        for word in ("causalité affirmée", "lecture sans fait attribué", "sans explication de rechange"):
            self.assertIn(word, details)
        self.assertEqual(self.draft("cross_asset").refused["cross_asset"], "grounding_rejected")

    def test_a_computed_correlation_names_a_known_comovement_without_figure(self):
        self.raw["cross_asset"]["readings"][0]["comovement"] = "Invention"
        self.refused("cross_asset", "co-mouvement inconnu")
        self.raw["cross_asset"]["readings"][0].update(comovement="Reflation", text="La corrélation est de 0,62.", refs=["QT5"])
        self.refused("cross_asset", "chiffre dans une corrélation calculée")

    def test_no_reading_at_all_is_not_an_error(self):
        self.raw["cross_asset"]["readings"] = []
        draft = self.draft("cross_asset")
        self.assertEqual((draft.refused, draft.rejections), ({"cross_asset": "input_missing"}, []))

    def test_sectors_are_configured_sourced_and_short(self):
        sectors = self.raw["sectors"]
        sectors.append(clone(sectors[0]) | {"name": "Astrologie"})
        sectors.append(clone(sectors[0]))
        sectors.append(clone(sectors[0]) | {"name": "Santé", "exposed": ["Société Z"]})
        sectors.append(clone(sectors[0]) | {"name": "Industrie", "catalysts": [], "risks": []})
        details = self.detail("sectors")
        for word in ("hors de la configuration", "secteur en double", "société absente des entrées citées (Société Z)",
                     "au moins un catalyseur ou un risque"):
            self.assertIn(word, details)
        self.assertEqual([s["name"] for s in self.draft("sectors").accepted["sectors"]], ["Technologie", "Énergie"])

    def test_the_code_writes_the_reference_level_of_a_market_hypothesis(self):
        self.raw["opportunities"] = {"status": "some", "statement": "", "items": [{
            "asset": "Pente américaine", "instrument": "MK4", "thesis": "Les taux courts pourraient refluer après l'emploi.",
            "expected_move": "baisse", "conditions": "Emploi inférieur au consensus.", "risks": "Inflation plus forte que prévu.",
            "invalidation": "Clôture au-dessus du niveau de l'édition.", "horizon_end": "2026-12-09", "refs": ["RL4"]}]}
        item = self.draft("opportunities").accepted["opportunities"]["items"][0]
        self.assertEqual((item["instrument"], item["reference_level"]), ("UST 2Y", 3.06))
        for change, word in (({"thesis": "Surpondérer les taux courts serait utile."}, "conseil"),
                             ({"horizon_end": "2030-01-01"}, "horizon_end"), ({"instrument": "F1"}, "MK ou MX")):
            broken = clone(self.raw["opportunities"])
            broken["items"][0] |= change
            draft = blocks.evaluate({"opportunities": broken}, {}, self.ctx, ("opportunities",))
            self.assertIn(word, draft.rejections[0]["detail"], change)
            self.assertIn("opportunities", draft.refused)

    def test_stocks_to_watch_have_a_sourced_reason_and_the_codes_figures(self):
        self.raw["watchlist"] = [{"mover": "MV2", "reason": "Avertissement", "refs": []}, {"mover": "F1", "reason": "xxxx", "refs": []},
                                 {"mover": "MV1", "reason": "Conseil : acheter", "refs": ["F5"]}]
        details = self.detail("watchlist")
        for word in ("raison sans source", "référence MV attendue", "formulation de conseil"):
            self.assertIn(word, details)
        self.assertEqual(self.draft("watchlist").refused, {"watchlist": "advice_rejected"})


class RiskTest(BlockCase):
    def test_three_risks_or_none(self):
        self.raw["risks"][2]["title"] = "Vendre la dette"
        draft = self.draft("risks")
        self.assertEqual(draft.refused, {"risks": "advice_rejected"})
        self.assertNotIn("risks", draft.accepted)

    def test_a_threshold_is_a_figure_of_the_dossier(self):
        self.raw["risks"][0]["adverse"]["triggers"][0]["condition"] = "clôture au-dessus de 3,25 %"
        self.refused("risks", "risque 1 : scénario défavorable : chiffre absent du dossier (3,25 %)")
        self.raw["risks"][0]["adverse"]["refs"] = ["F4"]
        self.raw["risks"][0]["adverse"]["triggers"][0]["condition"] = "clôture au-dessus de 3,06 %"
        self.refused("risks", "chiffre absent du dossier (3,06 %)")

    def test_scenarios_are_conditional_and_dated_among_the_allowed_horizons(self):
        self.raw["risks"][0]["central"]["hypothesis"] = "La banque centrale maintient ses taux."
        self.raw["risks"][1]["central"]["horizon_end"] = "2026-12-24"
        self.raw["risks"][2]["central"]["impacts"] = "Les taux courts monteront."
        details = self.detail("risks")
        for word in ("scénario central : hypothèse non formulée", "horizon_end hors de horizons_autorises (2026-12-24)",
                     "futur affirmatif dans les effets"):
            self.assertIn(word, details)

    def test_probabilities_without_a_base_are_dropped_not_the_risk(self):
        for key, value in (("central", 60), ("favorable", 25), ("adverse", 15)):
            self.raw["risks"][0][key]["probability"] = value
        draft = self.draft("risks")
        self.assertEqual(draft.refused, {})
        self.assertIn("probabilités sans base", draft.notes[0]["detail"])
        self.assertIsNone(draft.accepted["risks"][0]["scenarios"]["central"]["probability"])

    def test_assets_take_the_codes_of_the_edition_and_unknown_ones_are_left_out(self):
        self.raw["risks"][0]["central"]["assets"] = ["Treasury 2 ans", "Or", "Licornes", "Énergie"]
        risk = self.draft("risks").accepted["risks"][0]
        self.assertEqual(risk["scenarios"]["central"]["assets"], ["UST 2Y", "Gold", "Énergie"])

    def test_the_direction_of_the_day_does_not_bind_a_scenario(self):
        self.raw["risks"][0]["favorable"]["catalysts"] = ["Baisse du Treasury 2 ans"]
        self.assertEqual(self.detail("risks"), "")


class HelperTest(unittest.TestCase):
    def test_alternatives_are_printed_after_the_hypothesis(self):
        self.assertEqual(with_alternatives("Une hausse pourrait suivre", ["a.", " b "]),
                         "Une hausse pourrait suivre. Autres lectures possibles : a ; b.")
        self.assertEqual(with_alternatives("Fin.", [" "]), "Fin.")

    def test_unmistakable_codes_only(self):
        self.assertEqual(internal_codes(["UST-YIELD-3e7a91c4", "CNBC-3e7a91c4"]),
                         ("CNBC-3e7a91c4", "UST-YIELD", "UST-YIELD-3e7a91c4"))


if __name__ == "__main__":
    unittest.main()
