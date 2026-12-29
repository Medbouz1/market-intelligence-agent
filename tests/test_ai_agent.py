"""Research by a model without browser: it chooses, the code opens and searches, it reads, the code checks."""
import json
import unittest
from datetime import datetime, timedelta, timezone

from test_ai_pages import Site
from test_ai_support import NOW, Clock, Model, TempCase, demo_snapshot, model_engine, needs_jsonschema, raw_store

from market_intelligence.ai import edition
from market_intelligence.collect.fetch import FetchError
from market_intelligence.engine import data_report, parse_time

A = "Société A raises its full-year revenue guidance after a strong third quarter, the company said."
OIL = "Crude futures settled 2.1% lower after higher exports from the Gulf, Agence Beta reported on Monday."
NOTHING = {"facts": [], "consensus": [], "movers": [], "resolutions": []}
MOVER = {"mover": "MV1", "reason": "relève sa prévision annuelle", "document": "D1", "extract": A[:70]}


def article(text):
    return "<article><h1>Title</h1><p>" + text + "</p><p>" + "Background of the story for the reader. " * 15 + "</p></article>"


def fact(text, extract, document="D1", **change):
    return {"text": text, "kind": "fact", "category": "statement", "attribution": "Agence Beta", "theme": "Énergie",
            "section": "Énergie", "zone": "Monde", "sector": "", "company": "", "figures": [],
            "evidence": [{"document": document, "extract": extract}]} | change


def lead(number, title, company=None):
    return {"id": "L" + str(number), "title": title, "publisher": "Agence Alpha", "published_at": "2026-11-30T20:00:00+01:00",
            "url": "https://alpha.example/" + str(number), "lang": "en", "company": company}


@needs_jsonschema
class AgentCase(TempCase):
    def setUp(self):
        super().setUp()
        self.snapshot, self.store, self.clock = demo_snapshot(), raw_store(self), Clock()
        self.titles = [lead(1, "Société A lifts full-year outlook", "Société A (fictive)"), lead(2, "Five stocks to buy now")]
        self.pages = {"https://alpha.example/1": article(A), "https://alpha.example/2": article("Buy them."),
                      "https://beta.example/oil": article(OIL)}
        self.asked = []

    def search(self, words):
        self.asked.append(list(words))
        at = parse_time(self.snapshot["edition"]["asof"])
        rows = [("Oil settles lower on Gulf exports", "https://beta.example/oil", 9), ("Oil in October", "https://beta.example/old", 900),
                ("Oil later today", "https://beta.example/late", -1), ("Société A lifts full-year outlook", "https://gamma.example/copy", 5)]
        return {"crude oil": [{"title": t, "provider": "Agence Beta", "url": u, "published_at": at - timedelta(hours=h), "tickers": []}
                              for t, u, h in rows], "gold": ValueError("panne")}

    def extract(self, plans, reads, **conf):
        self.model, self.site = Model({"plan_research": plans, "read_pages": reads}), Site(self.pages)
        self.cfg, self.ai = model_engine(self.model, self.dir, self.clock, "plan_research", "read_pages")
        self.cfg["ai"]["session"].update(conf)
        report = data_report(self.snapshot, self.cfg)
        return edition.extract(self.snapshot, {}, self.store, self.ai, self.cfg, report=report, search=self.search, get=self.site,
                               leads={"titles": self.titles, "closed_sites": []})


class AgentTest(AgentCase):
    def test_it_chooses_searches_reads_and_every_extract_is_proven_word_for_word(self):
        plans = [{"pages": ["L1", "L99"], "searches": ["crude oil", "gold"]}, {"pages": ["L3"], "searches": ["silver"]}]
        proven = fact("Le brut a terminé en baisse de 2,1 %, selon l'Agence Beta.", OIL[:60], "D2", figures=["2,1 %"])
        invented = fact("Le brut a perdu 2,1 % faute de demande.", "Crude futures settled 2.1% lower on weak demand", "D2", figures=["2,1 %"])
        result = self.extract(plans, [NOTHING | {"movers": [MOVER]}, NOTHING | {"facts": [proven, invented]}])
        self.assertEqual([f["text"] for f in result["facts"] if "mover" not in f], [proven["text"]])
        self.assertIn("extrait", self.ai.journal.events("rejection")[0]["detail"])
        self.assertEqual([url for url in self.site.asked if not url.endswith("robots.txt")],
                         ["https://alpha.example/1", "https://beta.example/oil"], "never an address of the model")
        self.assertEqual(self.asked, [["crude oil", "gold"]], "no search in the last turn")
        rows = [row for group in result["snapshot"]["quant"]["movers"] for side in ("up", "down") for row in group.get(side) or []]
        given = [row for row in rows if row.get("reason") == MOVER["reason"]]
        self.assertEqual(len(given), 1)
        source = next(s for s in result["snapshot"]["sources"] if s["id"] == given[0]["source_ids"][0])
        self.assertEqual((source["url"], source["kind"], source["read_mode"]), ("https://alpha.example/1", "press", "verbatim"))
        self.assertIn("Background of the story", self.store.text(source["document"]), "the article is archived, not the extract alone")

    def test_the_second_turn_knows_what_was_read_found_and_closed(self):
        self.pages["https://alpha.example/2"] = FetchError("réponse HTTP 403", "blocked", 403)
        self.extract([{"pages": ["L1", "L2"], "searches": ["crude oil"]}, {"pages": [], "searches": []}],
                     [NOTHING | {"facts": [fact("Société A relève sa prévision annuelle.", A[:70], company="Société A")]}])
        first, second = ([json.loads(text.partition("\n")[2].rpartition("\n")[0]) for text in call] for call in self.model.sent("plan_research"))
        self.assertEqual([p["ref"] for p in first[0]["pistes"]], ["L1", "L2"])
        self.assertEqual(first[1], {"tours_restants": 1, "pages_restantes": 40})
        self.assertEqual(first[0], second[0], "the dossier is the same: a provider can keep it in its cache")
        self.assertEqual({k: v for k, v in second[1].items() if k != "nouvelles_pistes"},
                         {"tours_restants": 0, "pages_restantes": 38, "pages_lues": ["L1"], "pages_fermees": ["L2"],
                          "faits_trouves": ["Société A relève sa prévision annuelle."]})
        self.assertEqual([(p["ref"], p["titre"]) for p in second[1]["nouvelles_pistes"]], [("L3", "Oil settles lower on Gulf exports")],
                         "neither the old title, nor the one after the cutoff, nor the copy of a known one")

    def test_each_call_carries_only_what_it_uses(self):
        """An address the model never writes, or the titles once the pages are open, would be paid for at every call."""
        self.extract([{"pages": ["L1"], "searches": ["crude oil"]}, {"pages": [], "searches": []}], [NOTHING])
        choosing, reading = self.model.sent("plan_research")[1], self.model.sent("read_pages")[0]
        self.assertNotIn("https://", choosing[0] + choosing[1])
        chosen, read = (json.loads(call[0].partition("\n")[2].rpartition("\n")[0]) for call in (choosing, reading))
        self.assertEqual(set(chosen) - set(read), {"pistes", "communiques_officiels"})
        self.assertTrue(read["priorites"] and read["valeurs_en_mouvement"])
        self.assertFalse({"mesures", "niveaux_reserves"} & set(chosen))

    def test_the_page_log_counts_every_page_within_the_budget(self):
        before = self.snapshot["edition"]["collection"]
        result = self.extract([{"pages": ["L2", "L1"], "searches": []}] * 2, [NOTHING], page_budget=1)
        after = result["snapshot"]["edition"]["collection"]
        self.assertEqual([entry["url"] for entry in after["log"][len(before["log"]):]], ["https://alpha.example/2"])
        self.assertEqual((after["pages_opened"], after["budget_pages"]), (before["pages_opened"] + 1, before["budget_pages"] + 1))
        self.assertEqual(len(self.model.sent("plan_research")), 1, "no page left: nothing more is asked")

    def test_an_unreadable_plan_leaves_the_order_of_the_code(self):
        self.extract([], [NOTHING])
        self.assertEqual([url for url in self.site.asked if not url.endswith("robots.txt")],
                         ["https://alpha.example/1", "https://alpha.example/2"])

    def test_what_the_model_left_without_answer_is_counted(self):
        plans = [{"pages": ["L1"], "searches": []}, {"pages": [], "searches": []}]
        self.assertEqual(self.extract(plans, [])["lost"], {"invalid_output": 1})
        self.assertEqual(self.extract(plans, [NOTHING])["lost"], {})

    def test_a_cost_that_the_service_does_not_tell_is_shown_at_its_estimate(self):
        self.extract([{"pages": [], "searches": []}], [])
        called = self.ai.router.call_ids[0]
        self.ai.journal.start(call_id="x", estimated_cost_usd=0.25)
        self.ai.journal.end(call_id="x", provider="fake", model="m", status="error", cost_usd=None)
        self.ai.router.call_ids.append("x")
        self.assertEqual((called != "x", self.ai.production()["calls"], self.ai.production()["cost_usd"]), (True, 2, 0.25))

    def test_an_official_release_can_be_opened_under_its_reference(self):
        self.pages["https://www.federalreserve.gov/x"] = article("The Board announced a review of its rules on capital.")
        source = next(s for s in self.snapshot["sources"] if s["kind"] == "official" and s["published_precision"] == "exact")
        self.snapshot["headlines"] = [{"title": "Review of capital rules", "publisher": "Federal Reserve", "lang": "en",
                                       "source_id": source["id"], "published_at": source["published_at"], "published_precision": "exact"}]
        bundle = {"headlines": [{"title": "Review of capital rules", "publisher": "Federal Reserve", "published_precision": "exact",
                                 "published_at": "2026-11-30T16:00:00+01:00", "url": "https://www.federalreserve.gov/x", "lang": "en"}]}
        found = fact("Le Board annonce une revue de ses règles de fonds propres.", "The Board announced a review of its rules on capital",
                     category="established", attribution="")
        self.model = Model({"plan_research": [{"pages": ["HL1"], "searches": []}], "read_pages": [NOTHING | {"facts": [found]}]})
        cfg, ai = model_engine(self.model, self.dir, self.clock, "plan_research", "read_pages")
        result = edition.extract(self.snapshot, bundle, self.store, ai, cfg, report=data_report(self.snapshot, cfg), get=Site(self.pages))
        self.assertEqual([(f["text"], f["category"]) for f in result["facts"]], [(found["text"], "established")])

    def test_an_official_text_is_shown_longer_than_an_article(self):
        self.pages = {lead["url"]: "<main><p>" + ("Revenue rose in every segment. " * 40 + "</p><p>") * 20 + "</p></main>" for lead in self.titles}
        self.titles[0]["kind"] = "official"
        self.extract([{"pages": ["L1", "L2"], "searches": []}] * 2, [NOTHING, NOTHING])
        official, press = (len(text) for call in self.model.sent("read_pages") for text in call[1:])
        self.assertGreater(official, 1.9 * press)

    def test_nothing_to_open_ends_the_research_without_reading(self):
        self.titles = []
        result = self.extract([{"pages": [], "searches": []}], [])
        self.assertEqual((result["facts"], self.model.sent("read_pages")), ([], []))


if __name__ == "__main__":
    unittest.main()
