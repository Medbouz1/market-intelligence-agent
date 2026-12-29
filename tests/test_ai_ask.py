"""A question answered by an API model: the code opens the files, the model answers from them alone."""
import json
import unittest
from unittest import mock

from test_ai_support import NOW, Clock, Model, TempCase, needs_jsonschema, only

from market_intelligence.ai import ask, connect

STUDIES = [{"ticker": "AIR.PA", "name": "Airbus SE", "date": "2026-11-20", "rating": "HOLD", "price": {"value": 201.5},
            "fair": {"low": 180, "high": 220}, "summary": [{"text": "long"}], "files": {"md": {"path": "AIR.PA/2026-11-20/air.md"}}},
           {"ticker": "KO", "name": "Coca-Cola Company (The)", "date": "2026-11-21", "rating": "BUY", "price": {"value": 70},
            "fair": {}, "summary": [], "files": {"md": {"path": "KO/2026-11-21/ko.md"}}}]


class AskCase(TempCase):
    def setUp(self):
        super().setUp()
        files = {"equity/AIR.PA/2026-11-20/air.md": "Étude Airbus", "equity/KO/2026-11-21/ko.md": "Étude Coca-Cola",
                 "equity/studies.json": json.dumps({"studies": STUDIES}), "ledger/equity_ratings.jsonl": '{"ticker": "KO"}\n'}
        for day in ("2026-12-01", "2026-11-30", "2026-11-17"):
            files["reports/" + day + "/mi.md"] = "Newsletter du " + day
        files["reports/newsletter.json"] = json.dumps({"editions": [
            {"date": day, "files": {"md": {"path": day + "/mi.md"}}} for day in ("2026-12-01", "2026-11-30", "2026-11-17")]})
        for name, text in files.items():
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_text(text, encoding="utf-8")

    def given(self, question):
        return dict(ask.documents(self.dir, question))


class DocumentsTest(AskCase):
    def test_the_last_newsletter_the_list_of_studies_and_the_ratings_are_always_given(self):
        found = self.given("Quel régime de marché ?")
        self.assertEqual(list(found), ["reports/2026-12-01/mi.md", "equity/studies.json", "ledger/equity_ratings.jsonl"])
        self.assertIn("AIR.PA", found["equity/studies.json"])
        self.assertNotIn("long", found["equity/studies.json"])

    def test_a_study_is_given_when_the_question_names_its_company(self):
        for question in ("Que vaut AIR.PA ?", "et airbus ?", "Résume l'étude Airbus."):
            self.assertEqual(self.given(question).get("equity/AIR.PA/2026-11-20/air.md"), "Étude Airbus", question)
        self.assertIn("equity/KO/2026-11-21/ko.md", self.given("Coca-Cola est-elle chère ?"))
        self.assertNotIn("equity/KO/2026-11-21/ko.md", self.given("Pourquoi le KOSPI baisse ?"))

    def test_an_edition_is_given_when_the_question_names_its_day(self):
        for question in ("Que disait la newsletter du 17/11 ?", "le 17 novembre ?", "édition 2026-11-17"):
            self.assertEqual(self.given(question).get("reports/2026-11-17/mi.md"), "Newsletter du 2026-11-17", question)

    def test_nothing_published_yet_leaves_the_model_without_document(self):
        self.assertEqual(ask.documents(self.dir / "vide", "Quel régime ?"), [])


@needs_jsonschema
class AskTest(AskCase):
    def answer(self, model, *option, question="Quel régime ?"):
        said = []
        connect_file = self.dir / "control" / "ai.json"
        connect_file.parent.mkdir(exist_ok=True)
        connect_file.write_text(json.dumps({"provider": "fake", "model": "m", "main": not option, "budget": {}, "table": {"adapter": "replay"}}),
                                encoding="utf-8")
        with only(model), mock.patch.dict(connect.os.environ):
            code = ask.main(["--root", str(self.dir), *option], question=question, say=said.extend, now=Clock(NOW))
        return code, said

    def test_the_answer_of_the_chosen_model_is_shown(self):
        for option in ((), ("--backup",)):
            model = Model({"ask": [{"answer": "Régime neutre (reports/2026-12-01/mi.md)."}]})
            self.assertEqual(self.answer(model, *option), (0, ["Régime neutre (reports/2026-12-01/mi.md)."]))
        task = model.seen[0]
        self.assertIn("Aucun conseil personnalisé", task.system)
        self.assertIn("Quel régime ?", task.instruction)
        self.assertNotIn("{question}", task.system + task.instruction)
        self.assertTrue(any("Newsletter du 2026-12-01" in part.text for part in task.context))

    def test_a_model_without_a_usable_answer_ends_in_failure(self):
        code, said = self.answer(Model({}))
        self.assertEqual(code, 1)
        self.assertIn("sans réponse", said[0])


if __name__ == "__main__":
    unittest.main()
