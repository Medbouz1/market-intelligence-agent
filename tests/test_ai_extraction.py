"""Archived documents offered to an API provider, and the control of facts, events and releases extracted from them."""
import hashlib
import unittest
from datetime import date, datetime

from test_ai_support import PARIS, MemoryStore, config

from market_intelligence.ai import documents as docs
from market_intelligence.ai import extraction as x
from market_intelligence.ai.facts import Proof

CFG = config()
CUTOFF = datetime(2026, 12, 1, 8, 0, tzinfo=PARIS)
MARK = {"call_id": "c1", "task": "t", "task_version": "1"}
PAGE = """<html><head><title>Décision</title><style>p{}</style></head><body><nav>Accueil</nav>
<h1>Monetary policy decision</h1><p>The Governing Council raised its key rate by&nbsp;25 basis points, to 2.50%.</p>
<script>alert("ignore")</script><p>The next meeting is on 9 December 2026 at 14:15 CET.</p></body></html>"""
ENTRY = ("<item><title>Euro area annual inflation up to 2.3%</title><description><![CDATA[Flash estimate: euro area annual "
         "inflation is expected to be 2.3% in November 2026, up from 2.1% in October.]]></description></item>")


def build():
    """(bundle, store) with one feed, one linked page, one late entry, one old entry, one undated entry."""
    store = MemoryStore()
    feed = "<rss><channel>" + ENTRY + "<item><title>Decision</title></item><item><title>Late</title></item></channel></rss>"
    feed_sha = store.put(feed.encode("utf-8"), {"content_type": "application/rss+xml"}, "xml")
    page_sha = store.put(PAGE.encode("utf-8"), {"content_type": "text/html"}, "html")
    common = {"retrieved_at": "2026-12-01T08:01:00+01:00", "kind": "official"}
    documents = [
        {"sha256": feed_sha, "url": "https://office.example/rss", "source_id": "OFFICE-RSS", "title": "Office fictif - Flux",
         "publisher": "Office fictif", "origin": "Office fictif", "content_type": "application/rss+xml",
         "published_at": None, "published_precision": "unknown"} | common,
        {"sha256": page_sha, "url": "https://office.example/decision", "source_id": "OFFICE-PAGE", "title": "Monetary policy decision",
         "publisher": "Office fictif", "origin": "Office fictif", "content_type": "text/html; charset=utf-8",
         "published_at": None, "published_precision": "unknown"} | common]

    def headline(title, at, url="https://office.example/x", **kw):
        return {"title": title, "publisher": "Office fictif", "published_at": at, "published_precision": "exact", "url": url,
                "lang": "en", "document": feed_sha, "extract": "<item><title>" + title + "</title></item>", "collector": "rss"} | kw
    headlines = [
        headline("Euro area annual inflation up to 2.3%", "2026-11-30T11:00:00+01:00", extract=ENTRY),
        headline("Decision", "2026-11-30T14:15:00+01:00", url="https://office.example/decision"),
        headline("Late", "2026-12-01T08:00:30+01:00"),
        headline("Late", "2026-12-01T09:00:00+01:00", after_cutoff=True),
        headline("Decision", "2026-11-20T10:00:00+01:00"),
        headline("Absent", "2026-11-30T10:00:00+01:00"),
    ]
    return {"documents": documents, "headlines": headlines}, store


class DocumentTest(unittest.TestCase):
    def setUp(self):
        self.bundle, self.store = build()
        self.documents, self.notes = docs.select_documents(self.bundle, self.store, CUTOFF, CFG)

    def test_the_linked_page_else_the_feed_entry_the_latest_first(self):
        self.assertEqual([d.title for d in self.documents], ["Decision", "Euro area annual inflation up to 2.3%"])
        self.assertIn("raised its key rate by 25 basis points", self.documents[0].part_text)
        self.assertIn("inflation is expected to be 2.3%", self.documents[1].part_text)

    def test_the_plain_text_holds_no_markup_script_nor_navigation(self):
        text = self.documents[0].part_text
        for absent in ("<p>", "alert", "Accueil", "p{}"):
            self.assertNotIn(absent, text)
        self.assertEqual(docs.plain_text("&lt;p&gt;Un &amp;amp; deux&lt;/p&gt;"), "Un & deux")
        self.assertEqual(docs.plain_text("Texte   simple\n\n fin"), "Texte simple\nfin")

    def test_nothing_published_after_the_cutoff_or_too_old_is_offered(self):
        self.assertEqual([n for n in self.notes if "après l'arrêt" in n], ["Late : document publié après l'arrêt des données"])
        self.assertEqual(len(self.documents), 2)

    def test_the_sources_carry_their_document_and_publication(self):
        page, entry = (d.proof.source for d in self.documents)
        self.assertEqual(page["published_at"], "2026-11-30T14:15:00+01:00")
        self.assertTrue(page["id"].endswith("-" + page["document"][:8]))
        self.assertTrue(entry["id"].endswith("-" + entry["document"][:8]))
        self.assertEqual((entry["url"], entry["kind"]), ("https://office.example/rss", "official"))

    def test_an_extract_absent_from_the_archived_feed_is_not_offered(self):
        self.assertNotIn("Absent", [d.title for d in self.documents])

    def test_long_documents_are_cut_and_batches_are_bounded(self):
        cfg = config({"ai": {"extraction": {"max_document_chars": 60, "batch_documents": 1}}})
        documents, _ = docs.select_documents(self.bundle, self.store, CUTOFF, cfg)
        self.assertTrue(documents[0].cut)
        self.assertLessEqual(len(documents[0].part_text), 60)
        self.assertIn("2.50%", documents[0].proof.text, "the proof keeps the whole text")
        self.assertEqual([len(group) for group in docs.batches(documents, cfg)], [1, 1])
        self.assertEqual([len(group) for group in docs.batches(documents, CFG)], [2])

    def test_at_most_the_configured_number_of_documents(self):
        cfg = config({"ai": {"extraction": {"max_documents": 1}}})
        documents, notes = docs.select_documents(self.bundle, self.store, CUTOFF, cfg)
        self.assertEqual(len(documents), 1)
        self.assertIn("1 documents au-delà", notes[-1])


def proof(text=None, **kw):
    source = {"id": "S-" + hashlib.sha256(b"x").hexdigest()[:8], "kind": "official", "title": "Office fictif - Titre",
              "url": "https://office.example/d", "origin": "Office fictif", "published_at": "2026-11-30T11:00:00+01:00",
              "published_precision": "exact", "retrieved_at": "2026-12-01T08:01:00+01:00", "read_mode": "verbatim"} | kw
    return {"D1": Proof("D1", source, text if text is not None else docs.plain_text(PAGE))}


class EventTest(unittest.TestCase):
    EVENT = {"title": "Réunion de politique monétaire", "date": "2026-12-09", "time": "14:15", "zone_time": "Europe/Paris",
             "impact": "taux courts européens", "zone": "Zone euro", "importance": "high", "document": "D1",
             "extract": "The next meeting is on 9 December 2026 at 14:15 CET."}

    def read(self, **kw):
        return x.read_events({"events": [self.EVENT | kw]}, proof(), date(2026, 12, 1), CFG, MARK, 45)

    def test_a_written_hour_and_zone_are_verified(self):
        event = self.read().value[0]
        self.assertEqual((event["asof"], event["verified"]), ("2026-12-09T14:15:00+01:00", True))
        self.assertEqual(event["extraction"], MARK)

    def test_an_hour_without_its_zone_or_its_extract_is_not_verified(self):
        for change in ({"zone_time": ""}, {"time": ""}, {"time": "15:30"}, {"zone_time": "America/New_York"}):
            event = self.read(**change).value[0]
            self.assertEqual((event["asof"], event["verified"]), (None, False), change)

    def test_the_new_york_hour_is_given_in_paris_time(self):
        text = "Employment Situation: 4 December 2026 at 08:30 ET."
        item = self.EVENT | {"date": "2026-12-04", "time": "08:30", "zone_time": "America/New_York", "extract": text}
        event = x.read_events({"events": [item]}, proof(text), date(2026, 12, 1), CFG, MARK, 45).value[0]
        self.assertEqual(event["asof"], "2026-12-04T14:30:00+01:00")

    def test_a_date_absent_from_the_extract_past_or_too_far_is_refused(self):
        for change, word in (({"date": "2026-12-10"}, "introuvable"), ({"date": "pas une date"}, "introuvable"),
                             ({"extract": "The next meeting is on 10 December 2026"}, "mot pour mot")):
            verdict = self.read(**change)
            self.assertEqual((verdict.ok, verdict.value), (False, []))
            self.assertIn(word, verdict.rejections[0]["detail"])
        late = x.read_events({"events": [self.EVENT]}, proof(), date(2026, 12, 10), CFG, MARK, 45)
        self.assertIn("hors de la période", late.rejections[0]["detail"])

    def test_advice_and_figures_in_the_impact_are_refused(self):
        self.assertEqual(self.read(impact="acheter avant la réunion").rejections[0]["reason"], "advice_rejected")
        self.assertIn("chiffre dans l'impact", self.read(impact="hausse de 25 pb").rejections[0]["detail"])


class ReleaseTest(unittest.TestCase):
    TEXT = ("Euro area annual inflation was 2.3% in November 2026. It was 2.1% in October 2026, revised from 2.0%. "
            "Industrial output fell by 0.4% in October 2026.")
    RELEASE = {"indicator": "Inflation (IPCH)", "zone": "Zone euro", "period": "2026-11", "unit": "%", "actual": 2.3,
               "has_previous": True, "previous": 2.1, "has_revision": False, "revised_previous": 0, "importance": "high",
               "document": "D1", "extract": "Euro area annual inflation was 2.3% in November 2026.",
               "previous_extract": "It was 2.1% in October 2026, revised from 2.0%."}

    def read(self, known=(), proofs=None, **kw):
        return x.read_releases({"releases": [self.RELEASE | kw]}, proofs or proof(self.TEXT), list(known), {}, CUTOFF, CFG, MARK)

    def test_a_proven_release_passes_the_existing_rules(self):
        release = self.read().value[0]
        self.assertEqual((release["id"], release["actual"], release["previous"], release["decimals"]),
                         ("ZONE-EURO-INFLATION-IPCH-2026-11", 2.3, 2.1, 1))
        self.assertEqual((release["consensus"], release["status"], release["released_at"]),
                         (None, "published", "2026-11-30T11:00:00+01:00"))

    def test_values_signs_units_and_periods_are_checked(self):
        for change, word in (({"actual": 2.4}, "absente de l'extrait"), ({"actual": -2.3}, "sans signe"),
                             ({"previous": 1.9}, "absente de l'extrait"), ({"period": "2026-09"}, "mois de la période"),
                             ({"period": "2025-11"}, "année de la période"), ({"document": "D9"}, "inconnu"),
                             ({"has_revision": True, "revised_previous": 1.8}, "absente de l'extrait"),
                             ({"extract": "Euro area annual inflation was 2.4% in November"}, "mot pour mot")):
            verdict = self.read(**change)
            self.assertEqual(verdict.value, [], change)
            self.assertIn(word, verdict.rejections[0]["detail"], change)

    def test_a_decrease_gives_a_negative_value(self):
        release = self.read(indicator="Production industrielle", period="2026-10", actual=-0.4, has_previous=False, previous=0,
                            extract="Industrial output fell by 0.4% in October 2026.", previous_extract="").value[0]
        self.assertEqual((release["actual"], release["previous"]), (-0.4, None))

    def test_the_document_is_official_with_its_hour(self):
        self.assertIn("non officiel", self.read(proofs=proof(self.TEXT, kind="press")).rejections[0]["detail"])
        dated = proof(self.TEXT, published_at="2026-11-30", published_precision="date")
        self.assertIn("heure de publication inconnue", self.read(proofs=dated).rejections[0]["detail"])

    def test_a_statistic_of_the_code_always_wins(self):
        known = [{"id": "autre", "indicator": "inflation (ipch)", "zone": "Zone euro", "period": "2026-11"}]
        verdict = self.read(known=known)
        self.assertEqual((verdict.value, verdict.rejections), ([], ()))

    def test_written_decimals_are_kept(self):
        for value, extract, expected in ((2.0, "was 2.0% in", 1), (2.0, "was 2% in", 0), (49.25, "stood at 49.25 in", 2),
                                         (1250.0, "rose to 1,250 in", 0)):
            self.assertEqual(x._written_decimals(value, extract), expected, extract)


class VerdictTest(unittest.TestCase):
    def test_a_batch_is_refused_only_when_nothing_survives(self):
        rejection = {"element": "fait 1", "reason": "grounding_rejected", "detail": "x"}
        self.assertTrue(x.verdict([], [], 0).ok)
        self.assertTrue(x.verdict([{"a": 1}], [rejection], 2).ok)
        verdict = x.verdict([], [rejection], 1)
        self.assertEqual((verdict.ok, verdict.reason, verdict.problems), (False, "grounding_rejected", ("fait 1 : x",)))


if __name__ == "__main__":
    unittest.main()
