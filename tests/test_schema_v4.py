"""Schema 0.4 and 0.5: production block, degraded mode, headlines, documents, categories. Fictitious data only."""
import copy
import json
import os
import unittest
from unittest import mock

from market_intelligence import config
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import at_least, parse_time, validate
from market_intelligence.provenance import check_edition
from market_intelligence.schema_v4 import (
    BLOCKS, REASONS, WRITTEN_BLOCKS, decide_category, finalize_mode, mark_missing, settle_categories,
)

from tests.helpers import (
    DEMO, DEMO_V3, DEMO_V3_FULL, DEMO_V4, DEMO_V5, failed_edition, market, production, source, strip_v02, to_v04,
)

_ENV = mock.patch.dict(os.environ)
CFG = None


def setUpModule():
    global CFG
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()
    CFG = load_config()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def degraded():
    return copy.deepcopy(DEMO_V4)


def complete():
    return copy.deepcopy(DEMO_V5)


def unlist(snapshot, block):
    """Remove every ``missing`` entry of a block."""
    prod = production(snapshot)
    prod["missing"] = [e for e in prod["missing"] if e["block"] != block]


class Base(unittest.TestCase):
    def assertBlocked(self, message, snapshot, **options):
        with self.assertRaisesRegex(ValueError, message):
            validate(snapshot, CFG, **options)


class TestVersions(Base):
    def test_order(self):
        self.assertTrue(at_least("0.3", "0.3") and at_least("0.4", "0.3") and at_least("0.5", "0.4"))
        self.assertFalse(at_least("0.2", "0.3") or at_least("0.3", "0.4") or at_least(None, "0.1")
                         or at_least("9.9", "0.1"))

    def test_04_and_05_are_supersets_of_03(self):
        for version in ("0.4", "0.5"):
            for base in (DEMO_V3, DEMO_V3_FULL):
                snapshot = copy.deepcopy(base)
                snapshot["schema_version"] = version
                self.assertEqual(validate(snapshot, CFG), validate(copy.deepcopy(base), CFG), version)

    def test_03_rules_apply_to_04(self):
        snapshot = to_v04(DEMO_V3_FULL)
        snapshot["sources"][0]["read_mode"] = None
        self.assertBlocked("read_mode", snapshot)
        snapshot = to_v04(DEMO_V3_FULL)
        del snapshot["diagnostic"]
        self.assertBlocked("Diagnostic absent", snapshot)

    def test_03_blocks_still_need_03(self):
        snapshot = copy.deepcopy(DEMO)
        snapshot["releases"] = []
        self.assertBlocked('schema_version "0.3" obligatoire', snapshot)

    def test_unknown_version(self):
        snapshot = to_v04(DEMO_V3)
        snapshot["schema_version"] = "0.7"
        self.assertBlocked("schema_version inconnu", snapshot)

    def test_older_snapshots_ignore_the_new_blocks(self):
        for base in (strip_v02(DEMO), DEMO, DEMO_V3):
            snapshot = copy.deepcopy(base)
            expected = validate(copy.deepcopy(base), CFG)
            snapshot["edition"]["production"] = {"mode": "autre"}
            self.assertEqual(validate(snapshot, CFG), expected)

    def test_05_additions_need_05(self):
        changes = (lambda d: production(d).update(ai={"calls": 1, "cost_usd": 0.1, "models": ["m"]}),
                   lambda d: d["headlines"][0].update(category="established"),
                   lambda d: d["events"][0].update(extraction={"call_id": "a", "task": "b", "task_version": "1"}))
        for change in changes:
            snapshot = degraded()
            change(snapshot)
            self.assertBlocked('schema_version "0.5" obligatoire', snapshot)


class TestDemos(Base):
    def test_degraded_demo(self):
        self.assertEqual((DEMO_V4["schema_version"], DEMO_V4["synthetic"], production(DEMO_V4)["mode"]),
                         ("0.4", True, "degraded"))
        self.assertEqual(validate(degraded(), CFG), [])

    def test_complete_demo(self):
        self.assertEqual((DEMO_V5["schema_version"], DEMO_V5["synthetic"], production(DEMO_V5)["mode"]),
                         ("0.5", True, "complete"))
        self.assertEqual(validate(complete(), CFG), [])

    def test_validation_does_not_change_the_snapshot(self):
        for demo in (DEMO_V4, DEMO_V5):
            for stage in ("full", "data"):
                snapshot = copy.deepcopy(demo)
                validate(snapshot, CFG, stage=stage)
                self.assertEqual(snapshot, demo)

    def test_fictitious(self):
        for demo in (DEMO_V4, DEMO_V5):
            raw = json.dumps(demo, ensure_ascii=False)
            self.assertTrue(all(s["url"].startswith("https://example.org/") for s in demo["sources"]))
            self.assertNotRegex(raw, r"[A-Za-z]:\\\\|/Users/|/home/")
            self.assertNotRegex(raw, r"[\w.+-]+@[\w-]+\.[\w.]+")
            for block in ("summary", "macro", "headlines", "events"):
                for item in demo.get(block) or []:
                    self.assertRegex(item.get("text") or item["title"], "EXEMPLE FICTIF|EXAMPLE ONLY|NUR BEISPIEL")


class TestProduction(Base):
    def test_fields(self):
        for key, value in (("pipeline", "robot"), ("pipeline", None), ("mode", "partial"), ("mode", None),
                           ("bundle_id", "bundle-1"), ("bundle_id", None), ("stages", None), ("stages", []),
                           ("missing", None)):
            snapshot = degraded()
            production(snapshot)[key] = value
            self.assertBlocked(key, snapshot)
        snapshot = degraded()
        snapshot["edition"]["production"] = ["degraded"]
        self.assertBlocked("production : objet attendu", snapshot)

    def test_stages(self):
        cases = ({"name": "publish"}, {"status": "maybe"}, {"started_at": "hier"},
                 {"started_at": "2026-12-03T09:00:00+01:00"}, {"note": 3}, {"name": "normalize"})
        for change in cases:
            snapshot = degraded()
            production(snapshot)["stages"][0].update(change)
            self.assertBlocked("production.stages", snapshot)

    def test_missing_entries(self):
        cases = ({"block": "unknown", "reason": "ai_disabled"}, {"block": "risks", "reason": "fatigue"},
                 {"block": "markets", "items": [], "reason": "not_licensed"},
                 {"block": "markets", "items": "Gold", "reason": "not_licensed"},
                 {"block": "markets", "items": ["Bitcoin"], "reason": "source_unavailable"}, "risks")
        for entry in cases:
            snapshot = degraded()
            production(snapshot)["missing"].append(entry)
            self.assertBlocked("production.missing", snapshot)
        snapshot = degraded()
        production(snapshot)["missing"].append({"block": "risks", "reason": "ai_disabled"})
        self.assertBlocked("en double", snapshot)

    def test_valued_instrument_listed_missing(self):
        snapshot = degraded()
        production(snapshot)["missing"][0]["items"].append("UST 2Y")
        self.assertBlocked("UST 2Y.*valeur présente", snapshot)

    def test_every_uncollected_instrument_is_listed(self):
        snapshot = degraded()
        production(snapshot)["missing"][0]["items"].remove("Gold")
        self.assertBlocked("Gold.*production.missing", snapshot)

    def test_mode_agrees_with_the_content(self):
        snapshot = degraded()
        production(snapshot)["mode"] = "complete"
        self.assertBlocked("mode complete", snapshot)
        snapshot = complete()
        production(snapshot)["mode"] = "degraded"
        self.assertBlocked("mode degraded", snapshot)

    def test_no_market_value_is_a_failure(self):
        snapshot = degraded()
        for item in snapshot["markets"]:
            if item["value"] is not None:
                item.update(value=None, status="unavailable", change_value=None, source_id=None, asof=None)
                production(snapshot)["missing"][0]["items"].append(item["instrument"])
        snapshot["markets_ext"] = []
        self.assertBlocked("aucune valeur de marché", snapshot)

    def test_assistant_pipeline_is_optional(self):
        snapshot = to_v04(DEMO_V3_FULL)
        snapshot["edition"]["production"] = {"pipeline": "assistant", "mode": "complete", "missing": []}
        self.assertEqual(len(validate(snapshot, CFG)), 1)       # « recherche terminée après le cutoff », as in 0.3

    def test_failed_edition(self):
        self.assertEqual(validate(failed_edition(), CFG), [])
        snapshot = failed_edition()
        production(snapshot)["stages"][-1]["status"] = "ok"
        snapshot["markets"] = copy.deepcopy(DEMO_V4["markets"])
        self.assertBlocked("mode failed", snapshot)
        snapshot = failed_edition()
        snapshot["edition"]["asof"] = "demain"
        self.assertBlocked("Horodatage", snapshot)

    def test_ai_block(self):
        for change, message in (({"calls": -1}, "calls"), ({"calls": True}, "calls"), ({"cost_usd": "0.8"}, "cost_usd"),
                                ({"cost_usd": -0.1}, "cost_usd"), ({"models": "un"}, "models"),
                                ({"models": [""]}, "models"), ({"budget_day_usd": 0}, "budget_day_usd")):
            snapshot = complete()
            production(snapshot)["ai"].update(change)
            self.assertBlocked(message, snapshot)
        snapshot = complete()
        del production(snapshot)["ai"]
        self.assertEqual(validate(snapshot, CFG), [])

    def test_ai_of_a_session(self):
        """Cloud mode: the AI layer is a subscription session, without API cost (BRIEF2)."""
        snapshot = complete()
        production(snapshot)["ai"] = {"mode": "session", "calls": 2, "models": ["modele-fictif"], "cost_usd": 0}
        self.assertEqual(validate(snapshot, CFG), [])
        production(snapshot)["ai"]["mode"] = 3
        self.assertBlocked("ai : mode", snapshot)


class TestDegradedRule(Base):
    def test_missing_written_block_without_entry_is_blocking(self):
        for block in WRITTEN_BLOCKS:
            snapshot = degraded()
            snapshot.pop(block, None)
            unlist(snapshot, block)
            self.assertBlocked("Bloc absent sans entrée dans edition.production.missing : " + block, snapshot)

    def test_absent_keys_and_empty_blocks_are_the_same(self):
        snapshot = degraded()
        snapshot.update(summary=[], macro=[], risks=[], watchlist=[], cross_asset={"readings": []}, cross_signal="")
        self.assertEqual(validate(snapshot, CFG), [])

    def test_complete_automated_edition_lists_nothing(self):
        snapshot = complete()
        snapshot["morning"] = []
        self.assertBlocked("Bloc absent sans entrée.*morning", snapshot)

    def test_block_listed_absent_but_present(self):
        for block, value in (("diagnostic", {"text": "EXEMPLE FICTIF", "source_ids": ["x"]}),
                             ("cross_signal", "EXEMPLE FICTIF")):
            snapshot = degraded()
            snapshot[block] = value
            self.assertBlocked("listé absent mais présent : " + block, snapshot)

    def test_partial_events_need_an_entry(self):
        snapshot = degraded()
        snapshot["events"].pop()
        self.assertBlocked("Trois risques et trois événements", snapshot)
        production(snapshot)["missing"].append({"block": "events", "reason": "input_missing"})
        self.assertEqual(validate(snapshot, CFG), [])
        snapshot["events"] = []
        self.assertEqual(validate(snapshot, CFG), [])

    def test_blocks_present_keep_their_rules(self):
        snapshot = degraded()
        snapshot["summary"] = [{"kind": "fact", "text": "EXEMPLE FICTIF : fait sans source"}]
        unlist(snapshot, "summary")
        self.assertBlocked("sans source", snapshot)
        snapshot = degraded()
        snapshot["key_event"] = {"event_index": 2, "why": "EXEMPLE FICTIF", "watch": "EXEMPLE FICTIF"}
        unlist(snapshot, "key_event")
        self.assertEqual(validate(snapshot, CFG), [])
        snapshot["events"].pop()
        production(snapshot)["missing"].append({"block": "events", "reason": "input_missing"})
        self.assertBlocked("event_index", snapshot)

    def test_data_blocks_keep_their_rules(self):
        snapshot = degraded()
        market(snapshot, "UST 2Y")["asof"] = "2026-12-03T08:00:01+01:00"
        self.assertBlocked("après cutoff", snapshot)
        snapshot = degraded()
        market(snapshot, "UST 2Y")["verification"] = None
        self.assertBlocked("verification", snapshot)
        snapshot = degraded()
        snapshot["releases"][0]["actual"] = None
        self.assertBlocked("actual", snapshot)


class TestDataStage(Base):
    def test_ignores_the_written_blocks(self):
        snapshot = degraded()
        production(snapshot).update(mode=None, missing=production(snapshot)["missing"][:1])
        self.assertEqual(validate(snapshot, CFG, stage="data"), [])
        snapshot = complete()
        snapshot["risks"] = [{"title": "EXEMPLE FICTIF incomplet"}]
        snapshot["diagnostic"] = {}
        snapshot["key_event"] = None
        self.assertEqual(validate(snapshot, CFG, stage="data"), [])

    def test_accepts_a_03_snapshot(self):
        snapshot = copy.deepcopy(DEMO_V3_FULL)
        del snapshot["diagnostic"], snapshot["risks"], snapshot["events"]
        self.assertEqual(len(validate(snapshot, CFG, stage="data")), 1)

    def test_refused_before_03(self):
        self.assertBlocked("schéma 0.3 minimum", copy.deepcopy(DEMO), stage="data")

    def test_unknown_stage(self):
        self.assertBlocked("Étape de validation inconnue", degraded(), stage="writing")

    def test_data_rules_stay(self):
        late = {"published_at": "2026-12-03T08:30:00+01:00", "retrieved_at": "2026-12-03T08:31:00+01:00"}
        cases = ((lambda d: market(d, "UST 2Y").update(asof="2026-12-03T08:00:01+01:00"), "après cutoff"),
                 (lambda d: d["sources"][0].update(late), "source publiée après le cutoff"),
                 (lambda d: d["releases"][0].update(released_at="2026-12-03T11:00:00+01:00"), "postérieure au cutoff"),
                 (lambda d: d["markets"].pop(), "Instruments non renseignés"),
                 (lambda d: d["edition"].pop("collection"), "collection"),
                 (lambda d: market(d, "Gold").update(notes="EXEMPLE FICTIF : acheter"), "Recommandation interdite"),
                 (lambda d: d.pop("markets"), "Champ manquant : markets"))
        for change, message in cases:
            snapshot = degraded()
            change(snapshot)
            self.assertBlocked(message, snapshot, stage="data")


class TestDocumentsAndCollectors(Base):
    def test_document(self):
        for value in ("abc", "Z" * 64, 12):
            snapshot = degraded()
            snapshot["sources"][0]["document"] = value
            self.assertBlocked("document", snapshot)
        snapshot = degraded()
        del snapshot["sources"][0]["document"]
        self.assertBlocked("document", snapshot)

    def test_source_id_never_carries_another_document(self):
        snapshot = degraded()
        snapshot["sources"][0]["document"] = "0" * 64
        self.assertBlocked("empreinte d'un autre document", snapshot)

    def test_source_id_without_a_fingerprint(self):
        """A document quoted by a session (no « -<8 hex> » in its id) only needs its own fingerprint."""
        snapshot = json.loads(json.dumps(degraded()).replace(DEMO_V4["sources"][0]["id"], "SESSION-PRESS-1"))
        self.assertEqual(validate(snapshot, CFG), [])

    def test_collector(self):
        snapshot = degraded()
        del market(snapshot, "UST 2Y")["collector"]
        self.assertBlocked("UST 2Y.*collecteur", snapshot)
        snapshot = degraded()
        market(snapshot, "UST 30Y")["collector"] = " "
        self.assertBlocked("UST 30Y.*collecteur", snapshot)

    def test_optional_for_the_assistant(self):
        snapshot = to_v04(DEMO_V3_FULL)
        self.assertEqual(len(validate(snapshot, CFG)), 1)
        snapshot["sources"][0]["document"] = "xyz"
        self.assertBlocked("document", snapshot)


class TestHeadlines(Base):
    def test_fields(self):
        cases = ({"title": ""}, {"publisher": None}, {"published_at": "hier"}, {"published_precision": "vague"},
                 {"source_id": "NOPE"}, {"lang": "français"})
        for change in cases:
            snapshot = degraded()
            snapshot["headlines"][0].update(change)
            self.assertBlocked("Communiqué 1", snapshot)
        snapshot = degraded()
        snapshot["headlines"] = {"a": 1}
        self.assertBlocked("headlines", snapshot)

    def test_point_in_time_on_the_headline_itself(self):
        snapshot = degraded()
        snapshot["headlines"][0]["published_at"] = "2026-12-03T08:00:01+01:00"
        self.assertBlocked("publié après le cutoff", snapshot)
        snapshot = degraded()
        snapshot["headlines"][4]["published_at"] = "2026-12-04"
        self.assertBlocked("publié après le cutoff", snapshot)
        snapshot["headlines"][4]["published_at"] = "2026-12-03"
        self.assertEqual(validate(snapshot, CFG), ["1 communiqué(s) publié(s) le jour du cutoff, heure inconnue"])

    def test_feed_updated_after_the_cutoff_is_not_blocking(self):
        """A feed document keeps changing; its items carry their own publication time."""
        snapshot = degraded()
        feed = source(snapshot, snapshot["headlines"][0]["source_id"])
        feed.update(published_at="2026-12-03T08:02:00+01:00", published_precision="exact")
        self.assertEqual(validate(snapshot, CFG),
                         ["source publiée après le cutoff, citée seulement par des communiqués datés : " + feed["id"]])

    def test_undated_headline_rests_on_its_source(self):
        snapshot = degraded()
        item = snapshot["headlines"][0]
        item.update(published_at=None, published_precision="unknown")
        self.assertEqual(validate(snapshot, CFG), ["source sans date de publication, contrôle point-in-time impossible : "
                                                   + item["source_id"]])

    def test_official_titles_are_quotations(self):
        """A title is quoted as published: the advice guard reads the texts of the edition, not quotations."""
        snapshot = degraded()
        snapshot["headlines"][0]["title"] = "EXAMPLE ONLY: the Treasury of Nowhere will buy back bonds and sell bills"
        self.assertEqual(validate(snapshot, CFG), [])


class TestCheckEdition(Base):
    CUTOFF = parse_time("2026-12-03T08:00:00+01:00")

    def test_no_late_research_warning_when_automated(self):
        edition = copy.deepcopy(DEMO_V4["edition"])
        self.assertEqual(check_edition(edition, self.CUTOFF), [])
        edition["production"]["pipeline"] = "assistant"
        self.assertIn("recherche terminée après le cutoff", check_edition(edition, self.CUTOFF)[0])
        del edition["production"]
        self.assertIn("recherche terminée après le cutoff", check_edition(edition, self.CUTOFF)[0])

    def test_point_in_time_stays(self):
        snapshot = degraded()
        source(snapshot, market(snapshot, "UST 2Y")["source_id"])["published_at"] = "2026-12-03T08:00:10+01:00"
        self.assertBlocked("source publiée après le cutoff", snapshot)


class TestMarking(Base):
    def test_constants(self):
        self.assertEqual(REASONS, frozenset({"not_licensed", "source_unavailable", "ai_disabled", "budget_exceeded",
                                             "provider_unavailable", "invalid_output", "grounding_rejected",
                                             "advice_rejected", "input_missing"}))
        self.assertIsInstance(WRITTEN_BLOCKS, tuple)
        for block in ("diagnostic", "summary", "macro", "risks", "events", "key_event", "morning", "watchlist"):
            self.assertIn(block, WRITTEN_BLOCKS)
        self.assertTrue(set(WRITTEN_BLOCKS) < set(BLOCKS))

    def test_mark_missing(self):
        snapshot = {"edition": {}}
        mark_missing(snapshot, "risks", "ai_disabled")
        mark_missing(snapshot, "markets", "not_licensed", ["Gold"])
        mark_missing(snapshot, "markets", "not_licensed", ["Gold", "WTI"])
        mark_missing(snapshot, "markets", "source_unavailable", ["Bund 2Y"])
        mark_missing(snapshot, "risks", "ai_disabled")
        self.assertEqual(snapshot["edition"]["production"]["missing"], [
            {"block": "risks", "reason": "ai_disabled"},
            {"block": "markets", "items": ["Gold", "WTI"], "reason": "not_licensed"},
            {"block": "markets", "items": ["Bund 2Y"], "reason": "source_unavailable"}])

    def test_whole_block_wins_over_items(self):
        snapshot = {"edition": {}}
        mark_missing(snapshot, "events", "input_missing", ["troisième événement"])
        mark_missing(snapshot, "events", "input_missing")
        mark_missing(snapshot, "events", "input_missing", ["deuxième événement"])
        self.assertEqual(snapshot["edition"]["production"]["missing"], [{"block": "events", "reason": "input_missing"}])

    def test_refusals(self):
        with self.assertRaisesRegex(ValueError, "bloc inconnu"):
            mark_missing({"edition": {}}, "facts", "ai_disabled")
        with self.assertRaisesRegex(ValueError, "cause inconnue"):
            mark_missing({"edition": {}}, "risks", "fatigue")

    def test_finalize_mode(self):
        snapshot = degraded()
        production(snapshot).pop("mode")
        self.assertEqual((finalize_mode(snapshot), production(snapshot)["mode"]), ("degraded", "degraded"))
        snapshot = complete()
        self.assertEqual(finalize_mode(snapshot), "complete")
        production(snapshot)["stages"][3]["status"] = "failed"
        self.assertEqual(finalize_mode(snapshot), "failed")
        snapshot = complete()
        snapshot["markets"] = [dict(m, value=None) for m in snapshot["markets"]]
        snapshot["markets_ext"] = []
        self.assertEqual(finalize_mode(snapshot), "failed")
        self.assertEqual(finalize_mode({"edition": {}}), "failed")

    def test_a_failed_writing_stage_only_degrades(self):
        snapshot = degraded()
        next(s for s in production(snapshot)["stages"] if s["name"] == "write")["status"] = "failed"
        self.assertEqual(finalize_mode(snapshot), "degraded")


SOURCES = {
    "OFF": {"id": "OFF", "kind": "official", "title": "Office fictif - x", "url": "https://example.org/o",
            "origin": "Office fictif", "read_mode": "verbatim"},
    "P1": {"id": "P1", "kind": "press", "title": "Agence A (fictive) - x", "url": "https://example.org/a",
           "origin": "Agence A (fictive)", "read_mode": "verbatim"},
    "P2": {"id": "P2", "kind": "press", "title": "Agence B (fictive) - x", "url": "https://example.org/b",
           "origin": "Agence B (fictive)", "read_mode": "verbatim"},
    "P1BIS": {"id": "P1BIS", "kind": "press", "title": "Relais (fictif) - x", "url": "https://example.org/c",
              "origin": "Agence A (fictive)", "read_mode": "verbatim"},
    "SUM": {"id": "SUM", "kind": "official", "title": "Lettre (fictive) - x", "url": "https://example.org/d",
            "origin": "Lettre (fictive)", "read_mode": "summary"},
}


class TestCategories(Base):
    def decide(self, category, ids, **item):
        out = decide_category({"category": category, "source_ids": list(ids), "kind": "fact"} | item, SOURCES, CFG)
        return out["category"], out["action"]

    def test_established_needs_an_official_source_or_two_origins(self):
        self.assertEqual(self.decide("established", ["OFF"]), ("established", "kept"))
        self.assertEqual(self.decide("established", ["P1", "P2"]), ("established", "kept"))
        self.assertEqual(self.decide("established", ["P1", "P1BIS"]), (None, "rejected"))
        self.assertEqual(self.decide("established", ["SUM"]), (None, "rejected"))       # read in summary: no evidence
        self.assertEqual(self.decide("established", []), (None, "rejected"))

    def test_downgraded_to_statement_when_attributed(self):
        self.assertEqual(self.decide("established", ["P1"], attributed_to="Gouverneur fictif"),
                         ("statement", "downgraded"))
        self.assertEqual(self.decide("established", ["P1"], kind="interpretation"), ("statement", "downgraded"))
        self.assertEqual(self.decide("established", ["P1"], publisher="Banque fictive"), ("statement", "downgraded"))
        self.assertEqual(self.decide("established", [], attributed_to="Gouverneur fictif"), (None, "rejected"))

    def test_statement(self):
        self.assertEqual(self.decide("statement", ["P1"], attributed_to="Gouverneur fictif"), ("statement", "kept"))
        self.assertEqual(self.decide("statement", ["OFF"]), ("statement", "kept"))
        self.assertEqual(self.decide("statement", ["P1"]), (None, "rejected"))

    def test_expectation(self):
        self.assertEqual(self.decide("expectation", ["P1"]), ("expectation", "kept"))
        self.assertEqual(self.decide("expectation", []), (None, "rejected"))

    def test_rumour_goes_to_the_journal(self):
        self.assertEqual(self.decide("rumour", ["OFF"]), ("rumour", "journal"))

    def test_hypothesis_keeps_its_kind(self):
        self.assertEqual(self.decide("expectation", [], kind="hypothesis"), ("expectation", "kept"))
        self.assertEqual(self.decide("established", ["OFF"], kind="hypothesis"), (None, "dropped"))
        self.assertEqual(self.decide("rumour", [], kind="hypothesis"), (None, "dropped"))

    def test_without_category_or_unknown(self):
        self.assertEqual(self.decide(None, ["OFF"]), (None, "none"))
        self.assertEqual(self.decide("certain", ["OFF"]), (None, "rejected"))

    def test_single_source_and_verification_shape(self):
        item = {"category": "established", "source_id": "P1", "value": 2.0, "unit": "%", "instrument": "UST 2Y",
                "verification": {"checks": [{"source_id": "P2", "value": 2.0, "agrees": True}]}}
        self.assertEqual(decide_category(item, SOURCES, CFG)["category"], "established")
        self.assertTrue(decide_category({"category": "statement", "source_ids": ["P1"], "kind": "fact"}, SOURCES,
                                        CFG)["note"])

    def test_validation_checks_the_decision(self):
        for block, index, category in (("summary", 3, "established"), ("summary", 0, "certain")):
            snapshot = complete()
            snapshot[block][index]["category"] = category
            self.assertBlocked(block + ", élément " + str(index + 1) + " : catégorie", snapshot)
        snapshot = complete()
        hypothesis = next(i for i in snapshot["summary"] if i["kind"] == "hypothesis")
        hypothesis["category"] = "established"
        self.assertBlocked("catégorie", snapshot)

    def test_rumour_is_flagged_and_never_rendered(self):
        snapshot = complete()
        snapshot["macro"][1]["category"] = "rumour"
        self.assertEqual(validate(snapshot, CFG), ["macro, élément 2 : information « à confirmer », non rendue"])

    def test_extraction(self):
        for value in ("appel", {}, {"call_id": "a", "task": "b"}, {"call_id": "", "task": "b", "task_version": "1"}):
            snapshot = complete()
            snapshot["summary"][0]["extraction"] = value
            self.assertBlocked("extraction", snapshot)

    def test_settle_categories(self):
        snapshot = complete()
        snapshot["summary"][3].update(category="established", attributed_to="Agence Bêta (fictive)")
        snapshot["macro"][1]["category"] = "rumour"
        snapshot["headlines"][1]["category"] = "certain"
        before = [len(snapshot[b]) for b in ("summary", "macro", "headlines")]
        notes = settle_categories(snapshot, CFG)
        self.assertEqual([(x["block"], x["action"], x["category"]) for x in notes],
                         [("summary", "downgraded", "statement"), ("macro", "journal", "rumour"),
                          ("headlines", "rejected", None)])
        self.assertEqual([len(snapshot[b]) for b in ("summary", "macro", "headlines")],
                         [before[0], before[1] - 1, before[2] - 1])
        self.assertTrue(all(x["item"] and x["note"] for x in notes))
        self.assertEqual(validate(snapshot, CFG), [])


if __name__ == "__main__":
    unittest.main()
