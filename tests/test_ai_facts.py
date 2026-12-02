"""Facts proposed by a model and research answers: what is proven, what is refused, and why."""
import unittest
from datetime import datetime

from test_ai_support import PARIS, clone, config, demo_snapshot, load, raw_store

from market_intelligence.ai import research
from market_intelligence.ai.dossier import build_dossier
from market_intelligence.ai.facts import Proof, check_fact, check_facts, claim_sentences, source_error
from market_intelligence.engine import data_report, parse_time

CFG = config({"ai": {"session": {"official_hosts": ["banque.example"], "forbidden_hosts": ["stoxx.com"], "page_budget": 40}}})
MARK = {"call_id": "c1", "task": "extract_facts", "task_version": "1"}
CUTOFF = datetime(2026, 12, 1, 8, 0, tzinfo=PARIS)
NOW = datetime(2026, 12, 1, 8, 30, tzinfo=PARIS)
TEXT = ("The Governing Council raised its key rate by 25 basis points, to 2.50%. It expects inflation to reach 2.0% in 2027. "
        "« La croissance ralentit », a déclaré la présidente Anne Martin.")


def source(**kw):
    return {"id": "BC-12345678", "kind": "official", "title": "Banque fictive - Décision", "url": "https://banque.example/d",
            "origin": "Banque fictive", "published_at": "2026-11-30T14:15:00+01:00", "published_precision": "exact",
            "retrieved_at": "2026-12-01T08:02:00+01:00", "read_mode": "verbatim"} | kw


PROOFS = {"D1": Proof("D1", source(), TEXT),
          "D2": Proof("D2", source(id="PR-1", kind="press", origin="Agence Alpha", title="Agence Alpha - Taux",
                                   url="https://alpha.example/a"), TEXT)}


def fact(**kw):
    return {"text": "La Banque fictive relève son taux directeur de 25 points de base, à 2,50 %.", "kind": "fact",
            "category": "established", "attribution": "", "theme": "Taux", "section": "Zone euro", "zone": "Zone euro",
            "sector": "", "company": "", "figures": ["25 points de base", "2,50 %"],
            "evidence": [{"document": "D1", "extract": "The Governing Council raised its key rate by 25 basis points, to 2.50%."}]} | kw


def check(**kw):
    return check_fact(fact(**kw), PROOFS, {}, CFG, extraction=MARK)


class FactTest(unittest.TestCase):
    def refused(self, word, reason="grounding_rejected", **kw):
        kept, rejection = check(**kw)
        self.assertIsNone(kept, kw)
        self.assertEqual(rejection["reason"], reason)
        self.assertIn(word, rejection["detail"])

    def test_a_proven_official_fact_is_established(self):
        kept, rejection = check()
        self.assertIsNone(rejection)
        self.assertEqual((kept["category"], kept["source_ids"], kept["attribution"]), ("established", ["BC-12345678"], ""))
        self.assertEqual(kept["extraction"], MARK)

    def test_an_altered_extract_or_figure_is_refused(self):
        self.refused("introuvable", evidence=[{"document": "D1", "extract": "The Governing Council raised its key rate by 50 basis points"}])
        self.refused("extrait", text="La Banque fictive relève son taux directeur de 50 points de base.")
        self.refused("inconnu", evidence=[{"document": "D9", "extract": "The Governing Council raised its key rate"}])

    def test_a_unit_changed_is_refused(self):
        self.refused("unité", text="La Banque fictive relève son taux directeur de 25 %.", figures=[])

    def test_a_forecast_is_an_expectation_even_proposed_as_established(self):
        kept, _ = check(text="L'inflation atteindrait 2,0 % en 2027.", figures=[], category="established",
                        evidence=[{"document": "D1", "extract": "It expects inflation to reach 2.0% in 2027."}])
        self.assertEqual((kept["category"], kept["attribution"]), ("expectation", "Banque fictive"))

    def test_the_forecast_elsewhere_in_the_extract_does_not_downgrade_the_decision(self):
        extract = "The Governing Council raised its key rate by 25 basis points, to 2.50%. It expects inflation to reach 2.0% in 2027."
        kept, _ = check(evidence=[{"document": "D1", "extract": extract}])
        self.assertEqual(kept["category"], "established")
        self.assertEqual(claim_sentences(fact()["text"], extract, CFG), [extract.split(" It ")[0]])

    def test_a_named_author_must_be_in_the_document(self):
        quote = {"document": "D1", "extract": "« La croissance ralentit », a déclaré la présidente Anne Martin."}
        kept, _ = check(text="Anne Martin déclare que la croissance ralentit.", figures=[], category="statement",
                        attribution="Anne Martin", evidence=[quote])
        self.assertEqual((kept["category"], kept["attribution"]), ("statement", "Anne Martin"))
        kept, _ = check(text="Paul Durand déclare que la croissance ralentit.", figures=[], category="statement",
                        attribution="Paul Durand", evidence=[quote])
        self.assertEqual(kept["attribution"], "Banque fictive", "an author absent from the document is never kept")

    def test_a_single_press_origin_is_attributed_not_established(self):
        kept, _ = check(evidence=[{"document": "D2", "extract": fact()["evidence"][0]["extract"]}])
        self.assertEqual((kept["category"], kept["attribution"]), ("statement", "Agence Alpha"))

    def test_two_independent_origins_establish_a_fact_the_same_agency_twice_does_not(self):
        proofs = PROOFS | {"D3": Proof("D3", source(id="PR-2", kind="press", origin="Agence Bêta", title="Agence Bêta - Taux",
                                                    url="https://beta.example/b"), TEXT),
                           "D4": Proof("D4", source(id="PR-3", kind="press", origin="Agence Alpha", title="Agence Alpha - Relais",
                                                    url="https://relais.example/c"), TEXT)}
        extract = fact()["evidence"][0]["extract"]
        for second, category in (("D3", "established"), ("D4", "statement")):
            evidence = [{"document": d, "extract": extract} for d in ("D2", second)]
            kept, _ = check_fact(fact(evidence=evidence), proofs, {}, CFG, extraction=MARK)
            self.assertEqual(kept["category"], category)

    def test_an_unknown_category_is_refused(self):
        self.refused("catégorie inconnue", category="certain")

    def test_an_interpretation_is_never_established(self):
        kept, _ = check(kind="interpretation")
        self.assertEqual((kept["kind"], kept["category"]), ("interpretation", "statement"))

    def test_rumours_advice_and_markup_are_refused(self):
        self.refused("", reason="rumour", category="rumour")
        self.refused("", reason="rumour", text="Selon des sources proches, le taux passe à 2,50 %.", figures=[])
        self.refused("conseil", reason="advice_rejected", text="Il faut acheter la dette à 2,50 %.")
        self.refused("balisage", reason="invalid_output", text="Voir https://x.example : taux à 2,50 %.")

    def test_a_document_read_through_a_summary_proves_nothing(self):
        proofs = {"D1": Proof("D1", source(read_mode="summary"))}
        for change in ({}, {"text": "La Banque fictive relève son taux directeur.", "figures": []}):
            kept, rejection = check_fact(fact(attribution="Banque fictive", **change), proofs, {}, CFG, extraction=MARK)
            self.assertIsNone(kept)
            self.assertIn("résumé", rejection["detail"])

    def test_a_sector_out_of_the_configuration_is_left_out(self):
        self.assertEqual(check(sector="Astrologie")[0]["sector"], "")
        self.assertEqual(check(sector="Énergie")[0]["sector"], "Énergie")

    def test_the_same_fact_is_kept_once(self):
        kept, rejections = check_facts([fact(), fact(), fact(text="Autre chose à 99 %.")], PROOFS, {}, CFG, extraction=MARK)
        self.assertEqual((len(kept), len(rejections)), (1, 1))


class SourceTest(unittest.TestCase):
    def test_point_in_time(self):
        self.assertIsNone(source_error(source(), CUTOFF, CFG))
        self.assertIn("après l'arrêt", source_error(source(published_at="2026-12-01T08:00:01+01:00"), CUTOFF, CFG))
        self.assertIn("après l'arrêt", source_error(source(published_at="2026-12-02", published_precision="date",
                                                           retrieved_at="2026-12-02T09:00:00+01:00"), CUTOFF, CFG))
        self.assertIn("sans date", source_error(source(published_at=None, published_precision="unknown"), CUTOFF, CFG))
        day = dict(published_precision="date", retrieved_at="2026-12-01T09:00:00+01:00")
        self.assertIsNone(source_error(source(published_at="2026-11-30", **day), CUTOFF, CFG))
        self.assertIn("jour de l'arrêt", source_error(source(published_at="2026-12-01", **day), CUTOFF, CFG))
        self.assertIn("avant sa publication", source_error(source(retrieved_at="2026-11-30T10:00:00+01:00"), CUTOFF, CFG))
        self.assertIn("agence", source_error(source(origin="Reuters", title="Bloomberg - Titre"), CUTOFF, CFG))


class ResearchTest(unittest.TestCase):
    def setUp(self):
        self.snapshot = demo_snapshot()
        self.dossier = build_dossier(self.snapshot, data_report(self.snapshot, CFG), [], CFG)
        self.answer = load("research_answer.json")

    def read(self):
        return research.read_answer(self.answer, dossier=self.dossier, sources={}, cutoff=CUTOFF, now=NOW, cfg=CFG,
                                    extraction=MARK)

    def details(self):
        return {r["element"]: r["detail"] for r in self.read().rejections}

    def document(self, doc_id):
        return next(d for d in self.answer["documents"] if d["id"] == doc_id)

    def test_forbidden_sites_are_refused_with_their_facts(self):
        self.document("D1")["url"] = "https://www.stoxx.com/index"
        details = self.details()
        self.assertIn("site interdit", details["document D1"])
        self.assertIn("inconnu ou refusé (D1)", details["fait 3"])

    def test_a_forbidden_site_opened_stays_in_the_log_and_is_flagged(self):
        self.answer["log"].append({"url": "https://stoxx.com/x", "at": "2026-12-01T08:21:00+01:00", "status": "ok", "note": ""})
        found = self.read()
        self.assertEqual(found.log[-1]["url"], "https://stoxx.com/x")
        self.assertIn("site interdit ouvert", [r["detail"] for r in found.rejections])

    def test_documents_after_the_cutoff_or_read_in_the_future_are_refused(self):
        self.document("D1")["published_at"] = "2026-12-01T08:10:00+01:00"
        self.document("D2")["retrieved_at"] = "2026-12-01T09:30:00+01:00"
        details = self.details()
        self.assertIn("après l'arrêt", details["document D1"])
        self.assertIn("futur", details["document D2"])

    def test_documents_that_share_an_id_are_all_refused(self):
        self.answer["documents"].append(self.document("D1") | {"url": "https://autre.example/b"})
        found = self.read()
        self.assertNotIn("D1", found.documents)
        self.assertEqual([r["detail"] for r in found.rejections if r["element"] == "document D1"],
                         ["identifiant en double"] * 2)

    def test_an_official_kind_is_only_trusted_on_a_configured_host(self):
        self.document("D3")["url"] = "https://blog.example/compte-rendu"
        fact_ = [f for f in self.read().facts if "Banque centrale fictive juge" in f["text"]][0]
        self.assertEqual(fact_["category"], "statement")
        self.answer["facts"][1]["category"] = "established"
        fact_ = [f for f in self.read().facts if "Banque centrale fictive juge" in f["text"]][0]
        self.assertEqual(fact_["category"], "statement")

    def test_two_relays_of_the_same_agency_are_one_origin(self):
        self.document("D5")["origin"] = "Agence Alpha (fictive)"
        self.document("D5")["title"] = "Relais - November in review"
        self.assertEqual(self.read().facts[0]["category"], "statement")

    def test_the_consensus_is_dated_before_the_release_and_proven(self):
        item = self.answer["consensus"][0]
        self.assertEqual(self.read().consensus[0]["release"], "US-CPI-2026-11")
        for change, word in (({"value": 2.75, "low": 2.5}, "absente de l'extrait"), ({"low": 2.8}, "fourchette"),
                             ({"release": "RL1"}, "déjà connu"), ({"release": "RL99"}, "inconnue"),
                             ({"asof": "2026-12-01T09:00:00+01:00"}, "après la publication"), ({"document": "D9"}, "inconnu")):
            self.answer["consensus"] = [item | change]
            found = self.read()
            self.assertEqual(found.consensus, [], change)
            self.assertIn(word, " ".join(r["detail"] for r in found.rejections), change)

    def test_a_consensus_known_by_its_day_takes_the_hour_of_its_document_or_stays_a_day(self):
        self.answer["consensus"][0]["asof"] = "2026-11-27"
        self.assertEqual(self.read().consensus[0]["asof"], "2026-11-27T12:00:00+01:00")
        self.answer["consensus"][0]["asof"] = "2026-11-26"
        self.assertEqual(self.read().consensus[0]["asof"], "2026-11-26")

    def test_advice_in_a_log_note_is_taken_out(self):
        self.answer["log"][0]["note"] = "le site conseille d'acheter"
        self.assertEqual(self.read().log[0]["note"], "note retirée (formulation de conseil)")

    def test_the_page_budget_is_checked(self):
        self.answer["log"] *= 8
        self.assertIn("budget de pages dépassé (48 pour 40)", [r["detail"] for r in self.read().rejections])

    def test_the_archive_gives_stable_ids(self):
        first, second = raw_store(self), raw_store(self)
        one, two = research.archive(self.read(), first, CFG), research.archive(self.read(), second, CFG)
        self.assertEqual([s["id"] for s in one.sources], [s["id"] for s in two.sources])
        self.assertEqual([first.get(s["document"]) for s in one.sources], [second.get(s["document"]) for s in two.sources])
        for source_ in one.sources:
            self.assertRegex(source_["id"], r"^[A-Z0-9-]+-[0-9a-f]{8}$")

    def test_only_what_is_used_is_archived(self):
        self.answer["documents"].append(clone(self.document("D1")) | {"id": "D9", "url": "https://alpha.example/autre"})
        store = raw_store(self)
        research.archive(self.read(), store, CFG)
        self.assertEqual(len(list(store.root.glob("*/*.txt"))), 5)

    def test_a_host_list_covers_its_subdomains_only(self):
        self.assertTrue(research.host_in("https://live.euronext.com/x", ["euronext.com"]))
        self.assertFalse(research.host_in("https://noteuronext.com/x", ["euronext.com"]))
        self.assertTrue(parse_time("2026-12-01T08:00:00+01:00"))


class PackagedHostsTest(unittest.TestCase):
    def test_the_forbidden_sites_of_the_rules_are_packaged(self):
        hosts = config()["ai"]["session"]["forbidden_hosts"]
        for url in ("https://www.stoxx.com/", "https://www.nasdaq.com/", "https://live.euronext.com/", "https://www.cmegroup.com/",
                    "https://finance.yahoo.com/", "https://www.investing.com/"):
            self.assertTrue(research.host_in(url, hosts), url)

    def test_official_hosts_hold_no_press_site(self):
        hosts = config()["ai"]["session"]["official_hosts"]
        for url in ("https://www.reuters.com/x", "https://www.cnbc.com/x", "https://example.org/x"):
            self.assertFalse(research.host_in(url, hosts), url)
        self.assertTrue(research.host_in("https://www.ecb.europa.eu/press", hosts))


if __name__ == "__main__":
    unittest.main()
