"""End-to-end session flow with fictitious answers: orders, answers, refusal, repairs, a block finally missing."""
import json
import unittest
from unittest import mock

from test_ai_support import (BUNDLE_ID, IDS, Clock, TempCase, clone, config, demo_snapshot, finished, load,
                             needs_jsonschema, raw_store)

from market_intelligence.ai import blocks_sectors, check_answer
from market_intelligence.ai.edition import _prune_sources, extract, write
from market_intelligence.ai.engine import build_engine, provider_status
from market_intelligence.ai.providers.session import order_key
from market_intelligence.ai.taskdefs import load_task
from market_intelligence.engine import at_least, data_report

SESSION = {"ai": {"providers": {"session": {"enabled": True}},
                  "session": {"official_hosts": ["banque.example"], "forbidden_hosts": ["stoxx.com", "nasdaq.com"],
                              "page_budget": 40, "resume_command": "market-intelligence-run --date 2026-12-01"}}}
BUNDLE = {"headlines": [{"title": "Fictitious central bank publishes the account of its November meeting",
                         "url": "https://banque.example/compte-rendu", "published_at": "2026-11-30T13:30:00+01:00"}]}


class SessionCase(TempCase):
    def setUp(self):
        super().setUp()
        self.cfg, self.clock = config(SESSION), Clock()
        self.clock.advance(minutes=20)
        self.run_dir, self.store = self.dir / "run" / "ai", raw_store(self)
        self.snapshot = demo_snapshot()
        self.report = data_report(self.snapshot, self.cfg)

    def engine(self, **kw):
        return build_engine(self.cfg, {}, journal_dir=self.dir / "ai_calls", bundle_id=BUNDLE_ID, now=self.clock,
                            exchange_dir=self.run_dir, **kw)

    def extract(self, **kw):
        return extract(self.snapshot, BUNDLE, self.store, self.engine(**kw), self.cfg, report=self.report)

    def order(self, key):
        return json.loads((self.run_dir / "orders" / (key + ".json")).read_text(encoding="utf-8"))

    def answer(self, name, output, **wrapper):
        order = self.order(name)
        body = {"key": order["key"], "input_sha256": order["input_sha256"], "model": "claude-opus-5-5",
                "completed_at": "2026-12-01T08:21:00+01:00", "output": output} | wrapper
        path = self.run_dir / "answers" / (name + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body), encoding="utf-8")

    def researched(self):
        """The extraction stage completed with the fictitious research."""
        key = self.extract()["pending"][0]
        self.answer(key, load("research_answer.json"))
        return self.extract()

    def write(self, extracted, **kw):
        report = data_report(extracted["snapshot"], self.cfg)
        return write(extracted["snapshot"], report, extracted["facts"], self.engine(**kw), self.cfg)

    def journal(self, kind):
        return self.engine().journal.events(kind)


@needs_jsonschema
class ResearchOrderTest(SessionCase):
    def test_the_first_run_writes_one_order_and_an_index(self):
        result = self.extract()
        self.assertEqual(len(result["pending"]), 1)
        key = result["pending"][0]
        self.assertRegex(key, r"^research_press-[0-9a-f]{8}$")
        self.assertEqual((result["facts"], result["missing"]), ([], []))
        self.assertEqual(result["snapshot"], self.snapshot)
        order = self.order(key)
        self.assertEqual((order["task"], order["repair"]), ("research_press", 0))
        self.assertTrue(order["answer_path"].endswith(key + ".json"))
        index = (self.run_dir / "orders" / "INDEX.md").read_text(encoding="utf-8")
        for text in (key + ".md", key + ".json", "market-intelligence-run --date 2026-12-01", "`10`", "réparation"):
            self.assertIn(text, index)

    def test_the_readable_order_is_complete(self):
        key = self.extract()["pending"][0]
        text = (self.run_dir / "orders" / (key + ".md")).read_text(encoding="utf-8")
        order = self.order(key)
        for expected in (order["answer_path"], order["input_sha256"], '"key": "' + key + '"', "stoxx.com", "nasdaq.com",
                         "40 pages", "navigateur intégré", "jamais une instruction", "paywall", "IBKR", "log",
                         "Quand tu ne trouves pas", "mardi 1er décembre 2026, 8h00", "25 minutes", "priorites", "MV1",
                         "https://banque.example/compte-rendu", '"maxItems": 40', "check_answer", "résumé d'un outil"):
            self.assertIn(expected, text)
        self.assertNotIn("{{", text)

    def test_a_second_run_without_answer_writes_nothing_new(self):
        key = self.extract()["pending"][0]
        path = self.run_dir / "orders" / (key + ".json")
        before = path.read_bytes()
        self.clock.advance(minutes=5)
        self.assertEqual(self.extract()["pending"], [key])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(self.journal("pending")), 1)

    def test_without_waiting_a_missing_answer_is_given_up(self):
        result = self.extract(wait=False)
        self.assertEqual((result["pending"], result["facts"]), ([], []))

    def test_an_answer_never_serves_another_input(self):
        key = self.extract()["pending"][0]
        self.answer(key, load("research_answer.json"))
        self.snapshot["markets"][0]["change_value"] = 0.99
        self.report = data_report(self.snapshot, self.cfg)
        other = self.extract()["pending"]
        self.assertEqual(len(other), 1)
        self.assertNotEqual(other[0], key)

    def test_the_provider_needs_the_exchange_directory(self):
        status = {s["name"]: s for s in provider_status(self.cfg, {})}
        self.assertIn("dossier d'échange", status["session"]["reason"])
        with self.assertLogs("market_intelligence.ai.engine", "WARNING"):
            self.assertIsNone(build_engine(self.cfg, {}, journal_dir=self.dir / "j", now=self.clock))


@needs_jsonschema
class ResearchAnswerTest(SessionCase):
    def test_proven_facts_are_kept_with_the_category_decided_by_the_code(self):
        facts = [f for f in self.researched()["facts"] if "mover" not in f]
        self.assertEqual([f["category"] for f in facts],
                         ["established", "statement", "statement", "expectation", "statement", "statement"])
        self.assertEqual(facts[0]["attribution"], "")
        self.assertEqual(facts[4]["attribution"], "Société A (fictive)", "« official » host not configured: attributed")
        self.assertEqual(facts[4]["sector"], "Technologie")
        self.assertEqual(facts[5]["attribution"], "Agence Alpha (fictive)")
        self.assertEqual(facts[0]["extraction"]["task"], "research_press")
        self.assertEqual(len(facts[0]["source_ids"]), 2)

    def test_rumours_and_unproven_figures_stay_in_the_journal(self):
        self.researched()
        rejections = {(r["element"], r["reason"]) for r in self.journal("rejection")}
        self.assertIn(("fait 7", "rumour"), rejections)
        self.assertIn(("fait 8", "grounding_rejected"), rejections)
        self.assertIn(("raison 2", "advice_rejected"), rejections)
        texts = json.dumps(self.extract(), ensure_ascii=False)
        self.assertNotIn("sources proches", texts)
        self.assertNotIn("4,2 %", texts)

    def test_a_malformed_document_or_log_entry_is_refused_alone(self):
        facts = len(self.researched()["facts"])
        self.snapshot["edition"]["period_start"] = "2026-11-30T07:00:00+01:00"          # another input, another order
        key, answer = self.extract()["pending"][0], load("research_answer.json")
        documents = [{"url": "https://"}, {"url": "https://[www.site.example]/a"}, {"title": "Titre \ud800 illisible"},
                     {"published_at": "0001-01-01T00:00:00+14:00"}, {"published_at": "9999-12-31T23:30:00+00:00"}]
        entries = [{"url": "https://"}, {"url": "https://[recherche] taux"}, {"note": "\udfff"},
                   {"at": "0001-01-01T00:00:00+14:00"}, {"at": "9999-12-31T23:30:00+00:00"}]
        answer["documents"] += [answer["documents"][0] | bad | {"id": "D9%d" % n} for n, bad in enumerate(documents)]
        kept = len(answer["log"])
        answer["log"] += [answer["log"][0] | bad for bad in entries]
        self.answer(key, answer)
        self.answer(self.extract()["pending"][0], answer)          # many refusals: one repair, then what is proven
        result = self.extract()
        self.assertEqual((result["pending"], len(result["facts"])), ([], facts))
        details = {r["element"]: r["detail"] for r in self.journal("rejection")}
        for n, word in enumerate(("adresse", "adresse", "illisible", "hors limites", "hors limites")):
            self.assertIn(word, details["document D9%d" % n])
        for n, word in enumerate(("adresse", "adresse", "illisible", "heure invalide", "heure invalide"), kept + 1):
            self.assertIn(word, details["journal, entrée %d" % n])
        data_report(result["snapshot"], self.cfg)

    def test_extracts_are_archived_in_the_raw_store(self):
        result = self.researched()
        added = [s for s in result["snapshot"]["sources"] if s not in self.snapshot["sources"]]
        self.assertEqual(len(added), 5)
        for source in added:
            self.assertTrue(source["id"].endswith("-" + source["document"][:8]))
            meta = self.store.meta(source["document"])
            self.assertEqual((meta["capture"], meta["collector"]), ("session_extract", "session"))
            self.assertIn(source["url"], self.store.text(source["document"]))
        kinds = {s["origin"]: s["kind"] for s in added}
        self.assertEqual((kinds["Fictitious Central Bank"], kinds["Société A (fictive)"]), ("official", "press"))
        extract_text = self.store.text(next(s for s in added if s["kind"] == "official")["document"])
        self.assertIn("The Fictitious Central Bank judged that risks to inflation remained tilted to the upside.", extract_text)

    def test_the_consensus_and_the_log_enter_the_snapshot(self):
        result = self.researched()
        release = next(r for r in result["snapshot"]["releases"] if r["id"] == "US-CPI-2026-11")
        self.assertEqual((release["consensus"]["value"], release["consensus"]["range"]), (2.7, [2.5, 2.9]))
        self.assertEqual(release["consensus"]["asof"], "2026-11-27T12:00:00+01:00")
        collection = result["snapshot"]["edition"]["collection"]
        self.assertEqual(len(collection["log"]), len(self.snapshot["edition"]["collection"]["log"]) + 6)
        self.assertEqual(collection["pages_opened"], self.snapshot["edition"]["collection"]["pages_opened"] + 6)
        self.assertEqual(collection["budget_pages"], self.snapshot["edition"]["collection"]["budget_pages"] + 40)
        self.assertTrue(at_least(result["snapshot"]["schema_version"], "0.5"))

    def test_the_reasons_of_the_movers_enter_the_computed_block_with_their_source(self):
        snapshot = self.researched()["snapshot"]
        rows = [row for group in snapshot["quant"]["movers"] for side in ("up", "down") for row in group.get(side) or []]
        known = {row["ticker"]: row for row in rows if row.get("reason")}
        ids = {source["id"] for source in snapshot["sources"]}
        self.assertTrue(known)
        for row in known.values():
            self.assertTrue(set(row["source_ids"]) <= ids and row["source_ids"], row)
        self.assertNotIn("vendre", " ".join(row["reason"] for row in known.values()))

    def test_the_cause_of_a_trading_idea_is_that_of_the_stock(self):
        rows = [row for group in self.snapshot["quant"]["movers"] for side in ("up", "down") for row in group.get(side) or []]
        self.snapshot["quant"]["ideas"] = [{"universe": "Univers", "rule": {"fall_sessions": 5}, "new": [
            {"ticker": row["ticker"], "name": row["name"], "change_1d": -1.0, "fall": -11.0} for row in rows]}]
        quant = self.researched()["snapshot"]["quant"]
        given = {row["ticker"]: (row["reason"], row["source_ids"]) for group in quant["movers"] for side in ("up", "down")
                 for row in group.get(side) or [] if row.get("reason")}
        self.assertEqual({row["ticker"]: (row["reason"], row["source_ids"]) for row in quant["ideas"][0]["new"] if row.get("reason")},
                         given)

    def test_reading_the_same_answer_again_adds_nothing_to_the_journal(self):
        first = self.researched()
        calls = len(self.engine().journal.calls())
        rejections = len(self.journal("rejection"))
        second = self.extract()
        self.assertEqual(first, second)
        self.assertEqual((len(self.engine().journal.calls()), len(self.journal("rejection"))), (calls, rejections))

    def test_production_tells_the_session_calls(self):
        ai = self.researched()["snapshot"]["edition"]["production"]["ai"]
        self.assertEqual(ai, {"mode": "session", "calls": 1, "models": ["claude-opus-5-5"], "cost_usd": 0})

    def test_a_poor_answer_is_repaired_then_what_is_proven_is_kept(self):
        key = self.extract()["pending"][0]
        poor = load("research_answer.json")
        for fact in poor["facts"][:4]:
            fact["evidence"] = [{"document": "D1", "extract": "Nothing about this at all."}]
        self.answer(key, poor)
        pending = self.extract()["pending"]
        self.assertEqual(pending, [key + ".repair1"])
        repair = (self.run_dir / "orders" / (key + ".repair1.md")).read_text(encoding="utf-8")
        self.assertIn("RÉPARATION 1", repair)
        self.assertIn("fait 1 : chiffre absent de l'extrait (3,1 %)", repair)
        self.answer(key + ".repair1", load("research_answer.json"))
        result = self.extract()
        self.assertEqual(result["pending"], [])
        self.assertEqual(len([f for f in result["facts"] if "mover" not in f]), 6)

    def test_an_unreadable_answer_is_repaired_twice_at_most(self):
        key = self.extract()["pending"][0]
        path = self.run_dir / "answers" / (key + ".json")
        path.parent.mkdir(parents=True)
        path.write_text("{pas du json", encoding="utf-8")
        self.assertEqual(self.extract()["pending"], [key + ".repair1"])
        self.assertIn("illisible", self.order(key + ".repair1")["instruction"])
        self.answer(key + ".repair1", load("research_answer.json"), key="autre")
        self.assertEqual(self.extract()["pending"], [key + ".repair2"])
        self.assertIn("key ou input_sha256", self.order(key + ".repair2")["instruction"])
        self.answer(key + ".repair2", {"documents": []})
        result = self.extract()
        self.assertEqual((result["pending"], result["facts"]), ([], []))
        self.assertEqual([c["status"] for c in self.engine().journal.calls()], ["invalid_output"] * 3)

    def test_the_wrapper_must_declare_the_model(self):
        key = self.extract()["pending"][0]
        self.answer(key, load("research_answer.json"), model=" ")
        self.assertEqual(self.extract()["pending"], [key + ".repair1"])


@needs_jsonschema
class WritingTest(SessionCase):
    def setUp(self):
        super().setUp()
        self.extracted = self.researched()
        self.key = self.write(self.extracted)["pending"][0]

    def wrote(self, output, key=None):
        self.answer(key or self.key, output)
        return self.write(self.extracted)

    def test_one_order_holds_every_block(self):
        order = self.order(self.key)
        self.assertEqual(order["task"], "write_edition")
        self.assertEqual(list(order["output_schema"]["properties"]), list(load_task("write_edition").blocks))
        text = (self.run_dir / "orders" / (self.key + ".md")).read_text(encoding="utf-8")
        for expected in ("niveaux_reserves", "Société A (fictive) relève ses prévisions", "horizons_autorises",
                         "sans ouvrir aucune page", "Bloc `risks`", "Aucun conseil", "Un chiffre, une seule place"):
            self.assertIn(expected, text)

    def test_a_good_answer_gives_a_report_that_the_existing_validators_accept(self):
        result = self.wrote(load("edition_answer.json"))
        self.assertEqual(result["pending"], [])
        self.assertEqual(result["missing"], [{"block": "morning", "reason": "input_missing"}], self.journal("rejection"))
        _snapshot, report = finished(result, self.cfg)
        self.assertTrue(at_least(report["schema_version"], "0.5"))
        self.assertEqual(report["edition"]["production"]["mode"], "degraded")
        self.assertEqual(len(report["risks"]), 3)
        self.assertEqual(len(report["analytics"]["scenarios"]), 3)

    def test_references_become_sources_and_never_appear_in_the_prose(self):
        snapshot = self.wrote(load("edition_answer.json"))["snapshot"]
        first = snapshot["summary"][0]
        self.assertIn(IDS["RELAIS-1"], first["source_ids"])
        self.assertEqual(first["category"], "established")
        prose = json.dumps({b: snapshot[b] for b in ("summary", "macro", "diagnostic", "risks", "sectors")}, ensure_ascii=False)
        for code in ("MK1", "F1", "QT1"):
            self.assertNotIn('"' + code, prose)
        self.assertEqual(snapshot["macro"][1]["category"], "statement")
        self.assertEqual(snapshot["macro"][1]["attributed_to"], "Fictitious Central Bank")
        self.assertEqual(snapshot["macro"][2]["category"], "expectation")
        self.assertNotIn("category", snapshot["summary"][3])

    def test_hypotheses_print_their_alternatives(self):
        snapshot = self.wrote(load("edition_answer.json"))["snapshot"]
        self.assertTrue(snapshot["summary"][3]["text"].endswith(
            "Autre lecture possible : des flux de fin de mois auraient joué aussi."))
        self.assertIn("Autre lecture possible", snapshot["cross_signal"])

    def test_the_code_writes_the_stocks_to_watch(self):
        stock = self.wrote(load("edition_answer.json"))["snapshot"]["watchlist"][0]
        self.assertEqual((stock["name"], stock["direction"], stock["reason"]),
                         ("Société A (fictive)", 1, "Prévisions annuelles relevées"))
        self.assertIn("séance du lundi 30 novembre", stock["move_text"])

    def test_probabilities_are_kept_only_on_a_cited_base(self):
        snapshot = self.wrote(load("edition_answer.json"))["snapshot"]
        values = [[risk["scenarios"][k]["probability"] for k in ("central", "favorable", "adverse")] for risk in snapshot["risks"]]
        self.assertEqual(values, [[70, 20, 10], [None] * 3, [None] * 3])

    def test_the_key_event_carries_the_sources_of_what_its_text_quotes(self):
        answer = load("edition_answer.json")
        answer["key_event"]["refs"] = ["F4"]
        snapshot = self.wrote(answer)["snapshot"]
        origins = {s["id"]: s["origin"] for s in snapshot["sources"]}
        self.assertIn("Agence Bêta (fictive)", {origins[ref] for ref in snapshot["key_event"]["source_ids"]})

    def test_sources_cited_by_nothing_in_the_end_are_left_out(self):
        answer = load("edition_answer.json")
        answer["sectors"], answer["watchlist"] = [], []
        result = self.wrote(answer)
        added = {s["origin"] for s in result["snapshot"]["sources"] if s not in self.snapshot["sources"]}
        self.assertIn("Société A (fictive)", added)             # its reason is printed in the table of the movers
        snapshot = {"sources": [{"id": "A"}, {"id": "B"}, {"id": "C"}, {"id": "D"}], "edition": {},
                    "summary": [{"source_ids": ["A"]}], "quant": {"movers": [{"up": [{"ticker": "T", "source_ids": ["C"]}]}]}}
        _prune_sources(snapshot, [{"source_ids": ["A", "B", "C"]}])
        self.assertEqual([s["id"] for s in snapshot["sources"]], ["A", "C", "D"])

    def test_a_refused_block_is_repaired_twice_then_missing(self):
        bad = load("edition_answer.json")
        bad["summary"].append({"kind": "fact", "theme": "Actions", "text": "Il faut acheter les valeurs technologiques.",
                               "alternatives": [], "refs": ["MK1"]})
        bad["risks"][1]["adverse"]["triggers"][0]["condition"] = "baril au-dessus de 95 dollars"
        bad["cross_asset"]["readings"][0]["text"] = "Les taux courts montent en raison de l'inflation."
        first = self.wrote(bad)
        self.assertEqual(first["pending"], [self.key + ".repair1"])
        order = self.order(self.key + ".repair1")
        self.assertEqual(list(order["output_schema"]["properties"]), ["summary", "cross_asset", "risks"])
        for problem in ("risks, risque 2 : scénario défavorable : chiffre absent du dossier (95)",
                        "summary, synthèse 5 : formulation de conseil (acheter)", "cross_asset, lecture 1 : causalité affirmée"):
            self.assertIn(problem, order["instruction"])
        good = load("edition_answer.json")
        self.answer(self.key + ".repair1", {"summary": good["summary"], "cross_asset": good["cross_asset"],
                                            "risks": bad["risks"]})
        second = self.write(self.extracted)
        self.assertEqual(second["pending"], [self.key + ".repair2"])
        self.assertEqual(list(self.order(self.key + ".repair2")["output_schema"]["properties"]), ["risks"])
        worse = clone(bad["risks"])
        worse[1]["adverse"]["triggers"][0]["condition"] = "point d'entrée atteint"
        self.answer(self.key + ".repair2", {"risks": worse})
        final = self.write(self.extracted)
        self.assertEqual(final["pending"], [])
        self.assertNotIn("risks", final["snapshot"])
        self.assertEqual(final["missing"], [{"block": "risks", "reason": "advice_rejected"},
                                            {"block": "morning", "reason": "input_missing"}])
        self.assertEqual(len(final["snapshot"]["summary"]), 4)
        self.assertEqual(len(final["snapshot"]["cross_asset"]["readings"]), 3)
        self.assertEqual(final["snapshot"]["edition"]["production"]["ai"]["calls"], 4)
        index = (self.run_dir / "orders" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("Aucun ordre en attente", index)

    def test_an_element_still_refused_after_its_repair_is_listed_with_its_block(self):
        bad = load("edition_answer.json")
        bad["summary"][1]["text"] = "Les taux courts ont monté de 37 pb des deux côtés de l'Atlantique."
        self.wrote(bad)
        self.answer(self.key + ".repair1", {"summary": bad["summary"]})
        final = self.write(self.extracted)
        self.assertEqual(final["pending"], [])
        self.assertIn({"block": "summary", "reason": "grounding_rejected", "items": ["synthèse 2"]}, final["missing"])
        self.assertEqual(len(final["snapshot"]["summary"]), 3)

    def test_a_block_out_of_schema_does_not_cost_the_others(self):
        bad = load("edition_answer.json")
        bad["risks"] = bad["risks"][:2]
        del bad["watchlist"]
        pending = self.wrote(bad)["pending"]
        self.assertEqual(pending, [self.key + ".repair1"])
        order = self.order(pending[0])
        self.assertEqual(list(order["output_schema"]["properties"]), ["risks", "watchlist"])
        self.assertIn("3 au moins", order["instruction"])
        self.assertIn("bloc absent de la réponse", order["instruction"])

    def test_a_repair_that_does_worse_is_ignored(self):
        bad = load("edition_answer.json")
        bad["sectors"].append({"name": "Astrologie", "catalysts": ["x"], "risks": [], "exposed": [],
                               "nature": "indetermine", "nature_rationale": "", "refs": ["F6"]})
        self.wrote(bad)
        self.answer(self.key + ".repair1", {"sectors": [bad["sectors"][2]]})
        final = self.write(self.extracted)
        self.assertEqual([s["name"] for s in final["snapshot"]["sectors"]], ["Technologie", "Énergie"])
        self.assertIn({"block": "sectors", "reason": "invalid_output", "items": ["secteur 3"]}, final["missing"])

    def test_a_block_that_only_the_final_check_refuses_is_left_out_alone(self):
        with mock.patch("market_intelligence.ai.blocks_sectors._name", return_value="Sell & Fils"):
            result = self.wrote(load("edition_answer.json"))
        self.assertNotIn("watchlist", result["snapshot"])
        self.assertIn({"block": "watchlist", "reason": "advice_rejected"}, result["missing"])
        self.assertIn("watchlist[0].name", self.journal("final_check")[0]["detail"])
        self.assertEqual(finished(result, self.cfg)[1]["edition"]["production"]["mode"], "degraded")
        self.assertEqual(len(result["snapshot"]["risks"]), 3)

    def test_a_refusal_that_no_block_explains_is_only_journaled(self):
        report = data_report(self.extracted["snapshot"], self.cfg)
        self.extracted["snapshot"]["portfolio"] = {"status": "?"}
        self.answer(self.key, load("edition_answer.json"))
        result = write(self.extracted["snapshot"], report, self.extracted["facts"], self.engine(), self.cfg)
        self.assertEqual(len(result["snapshot"]["risks"]), 3)
        self.assertEqual([e["block"] for e in self.journal("final_check")], [None])

    def test_a_company_whose_name_reads_like_advice_is_shown_by_its_code(self):
        self.assertEqual(blocks_sectors._name({"ticker": "SLL", "name": "Sell & Fils"}), "SLL")
        self.assertEqual(blocks_sectors._name({"ticker": "BBY", "name": "Best Buy"}), "Best Buy")

    def test_without_waiting_the_blocks_are_missing(self):
        final = self.write(self.extracted, wait=False)
        self.assertEqual(final["pending"], [])
        self.assertEqual({m["reason"] for m in final["missing"] if m["block"] != "morning"}, {"provider_unavailable"})
        self.assertIn({"block": "risks", "reason": "provider_unavailable"}, final["missing"])

    def test_blocks_already_written_are_kept(self):
        self.extracted["snapshot"]["cross_signal"] = "Déjà écrit."
        result = self.write(self.extracted)
        order = self.order(result["pending"][0])
        self.assertNotIn("cross_signal", order["output_schema"]["properties"])


@needs_jsonschema
class CheckAnswerTest(SessionCase):
    def path(self, key):
        return self.run_dir / "answers" / (key + ".json")

    def test_a_right_answer_has_no_problem(self):
        key = self.extract()["pending"][0]
        answer = load("research_answer.json")
        answer["facts"] = answer["facts"][:6]
        answer["movers"] = answer["movers"][:1]
        self.answer(key, answer)
        self.assertEqual(check_answer.check(self.path(key)), [])

    def test_the_problems_of_form_are_listed(self):
        key = self.extract()["pending"][0]
        self.assertEqual(check_answer.check(self.path(key)), ["réponse introuvable : " + key + ".json"])
        self.assertEqual(check_answer.check(self.path("autre")), ["ordre introuvable : autre.json"])
        answer = load("research_answer.json")
        self.answer(key, answer, input_sha256="0")
        self.assertIn("input_sha256", check_answer.check(self.path(key))[0])
        self.answer(key, {"documents": []})
        self.assertIn("champ obligatoire absent : facts", check_answer.check(self.path(key))[0])
        self.answer(key, answer)
        problems = " | ".join(check_answer.check(self.path(key)))
        self.assertIn("facts[7].text : rumeur", problems)
        self.assertIn("movers[2].reason : formulation de conseil (vendre)", problems)

    def test_blocks_are_checked_one_by_one(self):
        key = self.write(self.researched())["pending"][0]
        answer = load("edition_answer.json")
        answer["risks"] = answer["risks"][:1]
        answer["macro"][0]["text"] = "Voir RL1."
        self.answer(key, answer)
        problems = " | ".join(check_answer.check(self.path(key)))
        self.assertIn("risks : sortie hors schéma", problems)
        self.assertIn("macro[1].text : référence interne", problems)


@needs_jsonschema
class OrderKeyTest(unittest.TestCase):
    def test_repairs_keep_the_key_of_their_first_order(self):
        from dataclasses import replace
        from market_intelligence.ai.router import repair_task
        task = load_task("write_edition").build(())
        key = order_key(task)
        first = repair_task(task, "{}", ["x"], 1)
        self.assertEqual(order_key(first), key + ".repair1")
        self.assertEqual(order_key(replace(first, repair=2)), key + ".repair2")


if __name__ == "__main__":
    unittest.main()
