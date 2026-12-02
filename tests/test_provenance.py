"""Provenance rules of schema 0.3. Every figure, title and URL here is fictitious."""
import copy
import os
import unittest
from unittest import mock

from market_intelligence import config, provenance as pv
from market_intelligence.config import instrument_spec, load_config
from market_intelligence.engine import parse_time

CUTOFF = parse_time("2026-11-16T08:00:00+01:00")
CFG = None


def setUpModule():
    global CFG
    with mock.patch.dict(os.environ):
        os.environ.pop(config.ENV_VAR, None)
        CFG = load_config()


def src(sid, kind, title, **extra):
    """A fictitious source on its own host (sources sharing a host may share an origin)."""
    item = {"id": sid, "kind": kind, "title": title, "url": "https://" + sid.lower() + ".example.org/page",
            "published_at": "2026-11-13T21:00:00+01:00", "published_precision": "exact",
            "retrieved_at": "2026-11-16T07:40:00+01:00", "read_mode": "verbatim"}
    item.update(extra)
    return item


SOURCES = {s["id"]: s for s in (
    src("OFF", "official", "Banque centrale fictive - Courbe des taux (EXEMPLE FICTIF)"),
    src("RTR-YAHOO", "press", "Reuters via Yahoo Finance - Oil falls (EXEMPLE FICTIF)"),
    src("RTR-BR", "press", "Business Recorder - Oil prices fall, Reuters reports (EXEMPLE FICTIF)"),
    src("BBG", "press", "Bloomberg - Oil slides (EXEMPLE FICTIF)"),
    src("AGG", "aggregator", "Agrégateur fictif - Cotations"),
    src("AGG2", "aggregator", "Autre agrégateur fictif - Cotations"),
    src("CAL", "calendar", "Calendrier fictif - Agenda"),
    src("EST", "estimate", "Estimation fictive - Modèle"),
    src("SUM", "press", "Agence fictive - Résumé", read_mode="summary"),
)}


def brent(**changes):
    item = {"instrument": "Brent", "value": 80.0, "unit": "$/b", "data_type": "settlement",
            "contract": {"month": "2027-01", "exchange": "ICE"},
            "asof": "2026-11-13T19:30:00+00:00", "asof_precision": "convention",
            "change_value": -0.44, "change_unit": "%", "change_origin": "published",
            "verification": {"status": "single_source", "checks": [], "discrepancy": None},
            "extract": "EXAMPLE ONLY: Brent futures settled at $80.00 a barrel", "source_id": "RTR-YAHOO"}
    item.update(changes)
    return item


def check(sid, value, agrees=True):
    return {"source_id": sid, "value": value, "asof": "2026-11-13T19:30:00+00:00", "agrees": agrees}


def verification(status, *checks, discrepancy=None):
    return {"status": status, "checks": list(checks), "discrepancy": discrepancy}


class TestOrigins(unittest.TestCase):
    def test_explicit_origin_wins(self):
        self.assertEqual(pv.origin_of(src("X", "press", "Site fictif - Dépêche", origin="Agence fictive"), CFG),
                         "Agence fictive")

    def test_explicit_origin_goes_through_the_patterns(self):
        for declared, origin in (("Thomson Reuters", "Reuters"), ("Agence France-Presse", "AFP"),
                                 ("  Agence fictive ", "Agence fictive")):
            item = src("X", "press", "Yahoo Finance - Oil (EXEMPLE FICTIF)", origin=declared)
            self.assertEqual(pv.origin_of(item, CFG), origin, declared)
        a = src("A", "press", "Reuters - Oil settles (EXEMPLE FICTIF)")
        b = src("B", "press", "Yahoo Finance - Oil (EXEMPLE FICTIF)", origin="Thomson Reuters")
        self.assertEqual(pv.independent_origins(["A", "B"], {"A": a, "B": b}, CFG), ["Reuters"])

    def test_organisation_is_searched_before_the_headline(self):
        a = src("A", "press", "Bloomberg - Brent rises as Reuters survey shows output cut (EXEMPLE FICTIF)")
        b = src("B", "press", "Bloomberg - Oil settles (EXEMPLE FICTIF)")
        self.assertEqual(pv.origin_of(a, CFG), "Bloomberg")
        self.assertEqual(pv.independent_origins(["A", "B"], {"A": a, "B": b}, CFG), ["Bloomberg"])

    def test_leftmost_pattern_wins(self):
        self.assertEqual(pv.origin_of({"id": "X", "title": "Site fictif - AFP and Reuters report (EXEMPLE FICTIF)"},
                                      CFG), "AFP")
        self.assertEqual(pv.origin_of({"id": "X", "title": "Bloomberg via Reuters - Note (EXEMPLE FICTIF)"}, CFG),
                         "Bloomberg")

    def test_title_origin(self):
        self.assertEqual(pv.title_origin(SOURCES["RTR-BR"], CFG), "Reuters")
        self.assertEqual(pv.title_origin(SOURCES["AGG"], CFG), None)
        self.assertEqual(pv.title_origin({"id": "X"}, CFG), None)

    def test_origin_from_title_patterns(self):
        cases = {
            "Reuters via Yahoo Finance - Oil falls": "Reuters",
            "Business Recorder - Oil prices fall (Reuters)": "Reuters",
            "Bloomberg - Oil slides": "Bloomberg",
            "Le Figaro - Selon l'Agence France-Presse": "AFP",
            "Le Monde - Dépêche AFP": "AFP",
            "MarketWatch - Stocks close higher": "Dow Jones",
            "Barron's - via WSJ": "Dow Jones",
            "Associated Press - Markets": "Associated Press",
            "Xinhua - Economy": "Xinhua",
        }
        for title, origin in cases.items():
            self.assertEqual(pv.origin_of({"id": "X", "title": title + " (EXEMPLE FICTIF)"}, CFG), origin, title)

    def test_word_boundaries(self):
        self.assertEqual(pv.origin_of({"id": "X", "title": "Safpx - Note fictive"}, CFG), "Safpx")

    def test_dow_jones_index_and_lookalike_sites_are_not_the_agency(self):
        """« Dow Jones Industrial Average » is an index, « StockMarketWatch » another site."""
        cases = {
            "Site fictif - Dow Jones Industrial Average closes higher": "Site fictif",
            "Site fictif - The Dow Jones index falls": "Site fictif",
            "StockMarketWatch - Futures slip": "StockMarketWatch",
            "Site fictif - Dow Jones Newswires reports": "Dow Jones",
            "Site fictif - Dow Jones & Company statement": "Dow Jones",
            "Site fictif - The Wall Street Journal reports": "Dow Jones",
            "MarketWatch - Stocks close higher": "Dow Jones",
        }
        for title, origin in cases.items():
            self.assertEqual(pv.origin_of({"id": "X", "title": title + " (EXEMPLE FICTIF)"}, CFG), origin, title)

    def test_fallback_to_organisation_then_host_then_id(self):
        self.assertEqual(pv.origin_of(SOURCES["AGG"], CFG), "Agrégateur fictif")
        url = "https://www.journal-fictif.example/article"
        # no « Organisme - titre » separator: the headline is not a publisher, the URL host is
        self.assertEqual(pv.origin_of({"id": "X", "title": "Oil settles lower on supply worries", "url": url}, CFG),
                         "journal-fictif.example")
        self.assertEqual(pv.organisation({"id": "X", "title": "Brent ends week down", "url": url}),
                         "journal-fictif.example")
        self.assertEqual(pv.origin_of({"id": "SANS-TITRE", "url": url}, CFG), "journal-fictif.example")
        self.assertEqual(pv.origin_of({"id": "SANS-TITRE"}, CFG), "SANS-TITRE")

    def test_same_host_without_titles_is_one_origin(self):
        url = "https://www.journal-fictif.example/"
        same = {"A": {"id": "A", "title": "Oil settles lower on supply worries", "url": url + "a"},
                "B": {"id": "B", "title": "Brent ends week down", "url": url + "b"},
                "C": {"id": "C", "url": url + "c"}, "D": {"id": "D", "url": url + "d"}}
        self.assertEqual(pv.independent_origins(["A", "B"], same, CFG), ["journal-fictif.example"])
        self.assertEqual(pv.independent_origins(["C", "D"], same, CFG), ["journal-fictif.example"])

    def test_title_then_publisher_on_one_host_is_one_origin(self):
        """« Titre - Éditeur » puts the headline first: the shared host still links the two articles."""
        same = {"A": src("A", "press", "Oil settles lower - Recorder fictif", url="https://www.recorder.example/a"),
                "B": src("B", "press", "Brent ends week down - Recorder fictif", url="https://recorder.example/b")}
        self.assertEqual(len(pv.independent_origins(["A", "B"], same, CFG)), 1)
        elsewhere = dict(same, B=src("B", "press", "Brent ends week down - Autre fictif",
                                     url="https://autre.example/b"))
        self.assertEqual(len(pv.independent_origins(["A", "B"], elsewhere, CFG)), 2)

    def test_same_host_keeps_established_origins_apart(self):
        host = "https://portail.example/"
        portal = {"RTR": src("RTR", "press", "Reuters via Portail fictif - Oil", url=host + "1"),
                  "BBG": src("BBG", "press", "Bloomberg via Portail fictif - Oil", url=host + "2"),
                  "OWN": src("OWN", "press", "Portail fictif - Oil", url=host + "3")}
        self.assertEqual(pv.independent_origins(["RTR", "BBG"], portal, CFG), ["Reuters", "Bloomberg"])
        self.assertEqual(pv.independent_origins(["RTR", "OWN"], portal, CFG), ["Reuters"])
        # grouping does not depend on the order: the unattributed article links both agencies
        for order in (["RTR", "BBG", "OWN"], ["OWN", "RTR", "BBG"], ["RTR", "OWN", "BBG"]):
            self.assertEqual(len(pv.independent_origins(order, portal, CFG)), 1, order)

    def test_patterns_come_from_configuration(self):
        cfg = copy.deepcopy(CFG)
        cfg["sources"]["origin_patterns"] = [["^agr[ée]gateur fictif$", "Agrégateur maison"]]
        self.assertEqual(pv.origin_of(SOURCES["AGG"], cfg), "Agrégateur maison")   # anchored: matches the organisation
        self.assertEqual(pv.origin_of(SOURCES["RTR-YAHOO"], cfg), "Reuters via Yahoo Finance")

    def test_independence(self):
        self.assertEqual(pv.independent_origins(["RTR-YAHOO", "RTR-BR"], SOURCES, CFG), ["Reuters"])
        self.assertEqual(pv.independent_origins(["RTR-YAHOO", "BBG"], SOURCES, CFG), ["Reuters", "Bloomberg"])
        self.assertEqual(pv.independent_origins(["BBG", "ABSENT", "RTR-BR", "RTR-YAHOO", "OFF"], SOURCES, CFG),
                         ["Bloomberg", "Reuters", "Banque centrale fictive"])
        same = dict(SOURCES, LOW=src("LOW", "press", "Site fictif - texte", origin="reuters"))
        self.assertEqual(pv.independent_origins(["RTR-BR", "LOW"], same, CFG), ["Reuters"])
        self.assertEqual(pv.independent_origins([], SOURCES, CFG), [])


class TestAgrees(unittest.TestCase):
    def test_levels_relative(self):
        self.assertTrue(pv.agrees(80.0, 80.05, "$/b", CFG))
        self.assertFalse(pv.agrees(80.0, 80.1, "$/b", CFG))
        self.assertTrue(pv.agrees(1000, 1001, "", CFG))
        self.assertFalse(pv.agrees(1000, 1001.5, "", CFG))

    def test_yield_and_spread_levels_in_basis_points(self):
        # a yield level in % is compared in basis points: 5 pb is about a day of moves on a 10-year
        self.assertTrue(pv.agrees(4.10, 4.11, "%", CFG))
        self.assertFalse(pv.agrees(4.10, 4.15, "%", CFG))
        self.assertFalse(pv.agrees(4.10, 4.115, "%", CFG))
        self.assertTrue(pv.agrees(85, 86, "pb", CFG))
        self.assertFalse(pv.agrees(85, 86.5, "pb", CFG))

    def test_changes(self):
        self.assertTrue(pv.change_agrees(-0.44, -0.49, "%", CFG))
        self.assertFalse(pv.change_agrees(-0.44, -0.50, "%", CFG))
        self.assertTrue(pv.change_agrees(-3, -4, "pb", CFG))
        self.assertFalse(pv.change_agrees(-3, -4.5, "pb", CFG))
        with self.assertRaisesRegex(ValueError, "tolérance.*pts"):
            pv.change_agrees(0.5, 0.52, "pts", CFG)

    def test_configured_tolerance(self):
        cfg = copy.deepcopy(CFG)
        cfg["verification"]["level_relative_tolerance"] = 0.01
        self.assertTrue(pv.agrees(80.0, 80.7, "$/b", cfg))
        cfg["verification"]["level_tolerance_pb"] = 5
        self.assertTrue(pv.agrees(4.10, 4.15, "%", cfg))


class TestEdition(unittest.TestCase):
    def edition(self, **collection):
        coll = {"started_at": "2026-11-16T07:30:00+01:00", "ended_at": "2026-11-16T07:58:00+01:00"}
        coll.update(collection)
        return {"asof": "2026-11-16T08:00:00+01:00", "produced_at": "2026-11-16T08:20:00+01:00",
                "collection": coll}

    def test_valid(self):
        self.assertEqual(pv.check_edition(self.edition(), CUTOFF), [])

    def test_collection_required(self):
        e = self.edition()
        del e["collection"]
        with self.assertRaisesRegex(ValueError, "collection.started_at et collection.ended_at obligatoires"):
            pv.check_edition(e, CUTOFF)
        for key in ("started_at", "ended_at"):
            e = self.edition()
            del e["collection"][key]
            with self.assertRaisesRegex(ValueError, "obligatoires en 0.3"):
                pv.check_edition(e, CUTOFF)

    def test_order(self):
        with self.assertRaisesRegex(ValueError, "started_at > ended_at"):
            pv.check_edition(self.edition(started_at="2026-11-16T08:00:00+01:00"), CUTOFF)
        with self.assertRaisesRegex(ValueError, "ended_at > produced_at"):
            pv.check_edition(self.edition(ended_at="2026-11-16T08:30:00+01:00"), CUTOFF)
        e = self.edition(ended_at="2026-11-16T08:30:00+01:00")
        del e["produced_at"]
        self.assertEqual(len(pv.check_edition(e, CUTOFF)), 1)

    def test_invalid_time(self):
        with self.assertRaisesRegex(ValueError, "Fuseau horaire absent"):
            pv.check_edition(self.edition(ended_at="2026-11-16T07:58:00"), CUTOFF)

    def test_research_after_cutoff_warns(self):
        e = self.edition(started_at="2026-11-16T08:14:00+01:00", ended_at="2026-11-16T08:25:00+01:00")
        e["produced_at"] = "2026-11-16T08:27:00+01:00"
        warnings = pv.check_edition(e, CUTOFF)
        self.assertEqual(warnings, ["recherche terminée après le cutoff "
                                    "(données arrêtées à 8h00, collecte jusqu'à 8h25)"])

    def test_page_budget(self):
        self.assertEqual(pv.check_edition(self.edition(pages_opened=41, budget_pages=60), CUTOFF), [])
        self.assertEqual(pv.check_edition(self.edition(pages_opened=70, budget_pages=60), CUTOFF),
                         ["budget de recherche dépassé (70 pages ouvertes, 60 prévues)"])
        with self.assertRaisesRegex(ValueError, "pages_opened"):
            pv.check_edition(self.edition(pages_opened="beaucoup"), CUTOFF)
        with self.assertRaisesRegex(ValueError, "budget_pages"):
            pv.check_edition(self.edition(budget_pages=-1), CUTOFF)


class TestSources(unittest.TestCase):
    def data(self, **changes):
        item = src("S1", "press", "Agence fictive - Dépêche")
        item.update(changes)
        return {"sources": [item]}

    def test_valid(self):
        self.assertEqual(pv.check_sources({"sources": list(SOURCES.values())}, CUTOFF, CFG), [])

    def test_required_fields(self):
        for key, message in (("kind", "type \\(kind\\)"), ("retrieved_at", "retrieved_at"),
                             ("read_mode", "read_mode")):
            data = self.data()
            del data["sources"][0][key]
            with self.assertRaisesRegex(ValueError, "Source S1 : .*" + message, msg=key):
                pv.check_sources(data, CUTOFF, CFG)

    def test_enumerations(self):
        for key, value in (("kind", "blog"), ("read_mode", "dictée"), ("published_precision", "environ")):
            with self.assertRaisesRegex(ValueError, "Source S1", msg=key):
                pv.check_sources(self.data(**{key: value}), CUTOFF, CFG)
        self.assertEqual(pv.check_sources(self.data(kind="estimate"), CUTOFF, CFG), [])

    def test_retrieved_before_published(self):
        with self.assertRaisesRegex(ValueError, "Source S1 : consultée avant sa publication"):
            pv.check_sources(self.data(published_at="2026-11-16T07:45:00+01:00"), CUTOFF, CFG)

    def test_publication_precision(self):
        with self.assertRaisesRegex(ValueError, "published_at obligatoire"):
            pv.check_sources(self.data(published_at=None), CUTOFF, CFG)
        data = self.data(published_precision="unknown")
        del data["sources"][0]["published_at"]
        self.assertEqual(pv.check_sources(data, CUTOFF, CFG), [])
        data = self.data(published_precision=None)
        del data["sources"][0]["published_at"]
        self.assertEqual(pv.check_sources(data, CUTOFF, CFG), [])
        # a date-only publication is compared by day
        self.assertEqual(pv.check_sources(self.data(published_at="2026-11-16T00:00:00+01:00",
                                                    published_precision="date"), CUTOFF, CFG), [])
        with self.assertRaisesRegex(ValueError, "consultée avant sa publication"):
            pv.check_sources(self.data(published_at="2026-11-17T00:00:00+01:00",
                                       published_precision="date"), CUTOFF, CFG)

    def test_date_only_publication(self):
        """« AAAA-MM-JJ » alone is a valid date publication, compared by Paris calendar day."""
        for day in ("2026-11-13", "2026-11-16"):
            self.assertEqual(pv.check_sources(self.data(published_at=day, published_precision="date"),
                                              CUTOFF, CFG), [], day)
        with self.assertRaisesRegex(ValueError, "Source S1 : consultée avant sa publication"):
            pv.check_sources(self.data(published_at="2026-11-17", published_precision="date"), CUTOFF, CFG)
        # a time given with the date precision is read as its Paris day (16/11 23h30 UTC = 17/11 in Paris)
        with self.assertRaisesRegex(ValueError, "Source S1 : consultée avant sa publication"):
            pv.check_sources(self.data(published_at="2026-11-16T23:30:00+00:00", published_precision="date"),
                             CUTOFF, CFG)
        # an exact publication still needs a time and a time zone; an impossible date is refused
        with self.assertRaisesRegex(ValueError, "Fuseau horaire absent"):
            pv.check_sources(self.data(published_at="2026-11-13"), CUTOFF, CFG)
        with self.assertRaisesRegex(ValueError, "invalide"):
            pv.check_sources(self.data(published_at="2026-13-01", published_precision="date"), CUTOFF, CFG)

    def test_origin_must_be_text(self):
        with self.assertRaisesRegex(ValueError, "Source S1 : origine"):
            pv.check_sources(self.data(origin=" "), CUTOFF, CFG)

    def test_origin_or_publisher_in_title_required(self):
        message = "Source S1 : origine \\(origin\\) ou titre au format « Organisme - titre » obligatoire"
        for title in ("Oil settles lower on supply worries (EXEMPLE FICTIF)", None, "", " - Oil"):
            with self.assertRaisesRegex(ValueError, message, msg=repr(title)):
                pv.check_sources(self.data(title=title), CUTOFF, CFG)
        data = self.data(title="Oil settles lower (EXEMPLE FICTIF)", origin="Journal fictif")
        self.assertEqual(pv.check_sources(data, CUTOFF, CFG), [])
        del data["sources"][0]["title"]
        self.assertEqual(pv.check_sources(data, CUTOFF, CFG), [])

    def test_declared_origin_contradicted_by_title(self):
        with self.assertRaisesRegex(ValueError, "Source S1 : origine déclarée \\(Yahoo Finance\\) "
                                                "différente de l'agence nommée par le titre \\(Reuters\\)"):
            pv.check_sources(self.data(title="Reuters via Yahoo Finance - Oil (EXEMPLE FICTIF)",
                                       origin="Yahoo Finance"), CUTOFF, CFG)
        for title, origin in (("Yahoo Finance - Oil (EXEMPLE FICTIF)", "Thomson Reuters"),
                              ("Agence France-Presse - Dépêche (EXEMPLE FICTIF)", "AFP"),
                              ("Bloomberg - Brent rises as Reuters survey shows (EXEMPLE FICTIF)", "Bloomberg")):
            self.assertEqual(pv.check_sources(self.data(title=title, origin=origin), CUTOFF, CFG), [], title)


class TestCollectionLog(unittest.TestCase):
    def edition(self, *entries):
        return {"collection": {"started_at": "2026-11-16T07:30:00+01:00", "ended_at": "2026-11-16T07:58:00+01:00",
                               "log": list(entries)}}

    def entry(self, **changes):
        item = {"url": "https://example.org/page", "at": "2026-11-16T07:45:00+01:00", "status": "ok"}
        item.update(changes)
        return item

    def test_valid(self):
        statuses = ("ok", "failed", "paywall", "not_found", "stale", "summary_only", "blocked")
        self.assertEqual(pv.check_collection_log(self.edition(*(self.entry(status=s) for s in statuses))), [])
        self.assertEqual(pv.check_collection_log({"collection": {}}), [])
        self.assertEqual(pv.check_collection_log({}), [])

    def test_invalid_entries(self):
        for changes, message in (({"url": "http://example.org/page"}, "HTTPS"), ({"url": "nulle part"}, "HTTPS"),
                                 ({"at": "07:45"}, "heure"), ({"at": None}, "heure"),
                                 ({"status": "réussi"}, "statut"),
                                 ({"note": "EXEMPLE : il faut vendre"}, "recommandation")):
            with self.assertRaisesRegex(ValueError, "Journal de collecte.*" + message, msg=str(changes)):
                pv.check_collection_log(self.edition(self.entry(), self.entry(**changes)))

    def test_log_must_be_a_list(self):
        with self.assertRaisesRegex(ValueError, "Journal de collecte"):
            pv.check_collection_log({"collection": {"log": {"url": "https://example.org"}}})


class TestObservation(unittest.TestCase):
    def setUp(self):
        self.spec = instrument_spec("Brent", CFG)

    def run_check(self, item, spec=None, sources=SOURCES):
        return pv.check_observation(item, spec or self.spec, sources, CUTOFF, CFG, "Brent")

    def assertBlocked(self, item, pattern, spec=None, sources=SOURCES):
        with self.assertRaisesRegex(ValueError, pattern):
            self.run_check(item, spec, sources)

    def test_valid(self):
        self.assertEqual(self.run_check(brent()), [])
        self.assertEqual(self.run_check(brent(value=None)), [])

    def test_required_fields(self):
        self.assertBlocked(brent(data_type=None), "^Brent : type de donnée \\(data_type\\)")
        self.assertBlocked(brent(data_type="last"), "data_type")
        self.assertBlocked(brent(asof_precision=None), "asof_precision")
        self.assertBlocked(brent(asof_precision="approx"), "asof_precision")
        self.assertBlocked(brent(verification=None), "verification.status")
        self.assertBlocked(brent(verification={"status": "ok"}), "verification.status")

    def test_unknown_instrument(self):
        with self.assertRaisesRegex(ValueError, "Brent : instrument inconnu"):
            pv.check_observation(brent(), None, SOURCES, CUTOFF, CFG, "Brent")

    def test_contract_month(self):
        self.assertBlocked(brent(contract=None), "contract.month")
        self.assertBlocked(brent(contract={"month": "2027-13"}), "contract.month")
        self.assertBlocked(brent(data_type="future_last", contract={}), "contract.month")
        self.assertEqual(self.run_check(brent(data_type="close", contract=None)), [])

    def test_primary_source(self):
        self.assertBlocked(brent(source_id="ABSENT"), "Brent : source inconnue")
        self.assertBlocked(brent(source_id="SUM"), "relire le texte brut")

    def test_value_must_be_numeric(self):
        self.assertBlocked(brent(value="80"), "non numérique")

    def test_confirmed_needs_evidence(self):
        message = "Brent : donnée non vérifiée présentée comme confirmée"
        self.assertBlocked(brent(verification=verification("confirmed")), message)
        # Reuters via Yahoo and Reuters via Business Recorder: one origin
        self.assertBlocked(brent(verification=verification("confirmed", check("RTR-BR", 80.02))), message)
        self.assertBlocked(brent(verification=verification("confirmed", check("BBG", 80.02, agrees=False))), message)
        self.assertBlocked(brent(verification=verification("confirmed", check("BBG", 81.0))), message)
        self.assertBlocked(brent(verification=verification("confirmed", check("BBG", None))), message)
        # Reuters + Bloomberg: two independent origins
        self.assertEqual(self.run_check(brent(verification=verification("confirmed", check("BBG", 80.02)))), [])
        # an official primary source is enough
        self.assertEqual(self.run_check(brent(source_id="OFF", verification=verification("confirmed"))), [])

    def test_summary_or_estimate_checks_prove_nothing(self):
        message = "Brent : donnée non vérifiée présentée comme confirmée"
        self.assertBlocked(brent(verification=verification("confirmed", check("SUM", 80.0))), message)
        self.assertBlocked(brent(verification=verification("confirmed", check("EST", 80.0))), message)
        self.assertBlocked(brent(source_id="AGG", verification=verification("confirmed", check("SUM", 80.0))),
                           message)

    def test_one_publisher_citing_an_agency_is_not_two_origins(self):
        sources = dict(SOURCES,
                       A=src("A", "press", "Bloomberg - Brent rises as Reuters survey shows output cut (EXEMPLE FICTIF)"),
                       B=src("B", "press", "Bloomberg - Oil settles (EXEMPLE FICTIF)"))
        self.assertBlocked(brent(source_id="A", verification=verification("confirmed", check("B", 80.01))),
                           "présentée comme confirmée", sources=sources)

    def test_yield_levels_are_compared_in_basis_points(self):
        spec = instrument_spec("UST 10Y", CFG)
        item = brent(instrument="UST 10Y", value=4.10, data_type="bond_yield", contract=None,
                     change_value=-1, change_unit="pb", extract="EXEMPLE FICTIF : 10 ans à 4,10 %",
                     verification=verification("confirmed", check("BBG", 4.15)))
        with self.assertRaisesRegex(ValueError, "UST 10Y : donnée non vérifiée présentée comme confirmée"):
            pv.check_observation(item, spec, SOURCES, CUTOFF, CFG, "UST 10Y")
        item["verification"] = verification("confirmed", check("BBG", 4.11))
        self.assertEqual(pv.check_observation(item, spec, SOURCES, CUTOFF, CFG, "UST 10Y"), [])

    def test_checks_are_validated(self):
        self.assertBlocked(brent(verification=verification("single_source", check("ABSENT", 80.0))),
                           "Brent : recoupement avec source inconnue \\(ABSENT\\)")
        self.assertBlocked(brent(verification=verification("single_source", check("BBG", 80.0, agrees="oui"))),
                           "agrees")
        self.assertBlocked(brent(verification=verification("single_source", check("BBG", "80,0"))), "valeur")
        late = check("BBG", 80.0)
        late["asof"] = "2026-11-16T09:00:00+01:00"
        self.assertBlocked(brent(verification=verification("single_source", late)), "après le cutoff")
        self.assertBlocked(brent(verification={"status": "single_source", "checks": {}}), "checks")

    def test_check_warnings(self):
        warnings = self.run_check(brent(verification=verification("single_source", check("BBG", 81.0))))
        self.assertEqual(warnings, ["Brent : recoupement BBG déclaré concordant mais hors tolérance (81,00 contre 80,00)"])
        warnings = self.run_check(brent(verification=verification("single_source", check("BBG", None))))
        self.assertEqual(warnings, ["Brent : recoupement BBG sans valeur, non retenu comme preuve"])
        self.assertEqual(self.run_check(brent(verification=verification("single_source", check("BBG", 81.0, False)))), [])
        self.assertEqual(self.run_check(brent(verification=verification("single_source", check("SUM", 80.0)))),
                         ["Brent : recoupement SUM lu en résumé, non retenu comme preuve"])
        self.assertEqual(self.run_check(brent(verification=verification("single_source", check("EST", 80.0)))),
                         ["Brent : recoupement EST de type estimation, non retenu comme preuve"])
        self.assertEqual(self.run_check(brent(verification=verification("single_source", check("SUM", 80.0, False)))),
                         [])

    def test_contradicted_needs_discrepancy(self):
        self.assertBlocked(brent(verification=verification("contradicted", check("BBG", 81.0, False))),
                           "Brent : .*discrepancy")
        self.assertBlocked(brent(verification=verification("contradicted", discrepancy=" ")), "discrepancy")
        documented = verification("contradicted", check("BBG", 81.0, False),
                                  discrepancy="EXEMPLE FICTIF : 81,00 $ chez l'autre agence, heure différente")
        self.assertEqual(self.run_check(brent(verification=documented)), [])
        as_dict = verification("contradicted", discrepancy={"value": 81.0, "source_id": "BBG"})
        self.assertEqual(self.run_check(brent(verification=as_dict)), [])
        unknown = verification("contradicted", discrepancy={"value": 81.0, "source_id": "ABSENT"})
        self.assertBlocked(brent(verification=unknown), "écart.*source inconnue")

    def test_change_origin(self):
        self.assertBlocked(brent(change_origin=None), "Brent : origine de la variation \\(change_origin\\)")
        self.assertBlocked(brent(change_origin="deviné"), "change_origin")
        self.assertBlocked(brent(change_value=0.0, change_origin=None), "change_origin")
        self.assertEqual(self.run_check(brent(change_value=None, change_origin=None)), [])
        self.assertBlocked(brent(change_unit="pb"), "unité de variation")

    def test_computed_change_needs_basis(self):
        self.assertEqual(self.run_check(brent(change_origin="computed")),
                         ["Brent : variation calculée sans base de comparaison (comparison_basis)"])
        self.assertEqual(self.run_check(brent(change_origin="computed",
                                              comparison_basis="EXEMPLE FICTIF : settlement précédent")), [])

    def test_extract(self):
        self.assertEqual(self.run_check(brent(extract=None)), ["Brent : extrait de la source absent (extract)"])
        self.assertEqual(self.run_check(brent(extract="EXEMPLE FICTIF : le pétrole recule")),
                         ["Brent : valeur introuvable dans l'extrait"])
        self.assertEqual(self.run_check(brent(extract="EXEMPLE FICTIF : 79,99 $ le baril")),
                         ["Brent : valeur introuvable dans l'extrait"])
        for text in ("Brent à 80,00 $", "Brent at $80.0", "Brent 80 $", "baril : 80"):
            self.assertEqual(self.run_check(brent(extract="EXEMPLE FICTIF : " + text)), [], text)

    def test_extract_number_formats(self):
        spec = instrument_spec("S&P 500", CFG)
        index = brent(instrument="S&P 500", value=6849.09, data_type="close", contract=None,
                      change_value=0.65)
        for text in ("6 849,09", "6 849,09", "6 849,09", "6,849.09", "6849.09", "6.849,09"):
            index["extract"] = "EXAMPLE ONLY: index at " + text
            self.assertEqual(pv.check_observation(index, spec, SOURCES, CUTOFF, CFG, "S&P 500"), [], text)
        index["extract"] = "EXAMPLE ONLY: index at 6,849"
        self.assertEqual(len(pv.check_observation(index, spec, SOURCES, CUTOFF, CFG, "S&P 500")), 1)
        rate = brent(instrument="UST 10Y", value=-0.25, data_type="bond_yield", contract=None,
                     change_value=-1, change_unit="pb", extract="EXEMPLE FICTIF : rendement −0,25 %")
        self.assertEqual(pv.check_observation(rate, instrument_spec("UST 10Y", CFG), SOURCES, CUTOFF, CFG,
                                              "UST 10Y"), [])

    def test_freshness_uses_instrument_threshold(self):
        old = brent(asof="2026-11-12T08:00:00+01:00")
        self.assertEqual(self.run_check(old), ["Brent : donnée ancienne (96 h, seuil 72 h)"])
        fx = brent(instrument="EUR/USD", value=1.1, data_type="reference_rate", contract=None,
                   change_value=-0.58, extract="EXEMPLE FICTIF : 1,1000",
                   asof="2026-11-14T16:00:00+01:00")
        spec = instrument_spec("EUR/USD", CFG)
        self.assertEqual(pv.check_observation(fx, spec, SOURCES, CUTOFF, CFG, "EUR/USD"),
                         ["EUR/USD : donnée ancienne (40 h, seuil 30 h)"])
        fx["asof"] = "2026-11-15T16:00:00+01:00"
        self.assertEqual(pv.check_observation(fx, spec, SOURCES, CUTOFF, CFG, "EUR/USD"), [])

    def test_observation_times(self):
        self.assertBlocked(brent(asof=None), "Brent : heure d'observation \\(asof\\) absente")
        self.assertBlocked(brent(asof="2026-11-16T08:30:00+01:00"), "Brent : observation après cutoff")
        self.assertBlocked(brent(collected_at="2026-11-13T19:00:00+00:00"),
                           "Brent : collecte antérieure à l'observation")
        self.assertEqual(self.run_check(brent(collected_at="2026-11-16T07:41:00+01:00")), [])
        early = dict(SOURCES)
        early["RTR-YAHOO"] = dict(SOURCES["RTR-YAHOO"], published_at="2026-11-13T19:00:00+00:00",
                                  retrieved_at="2026-11-13T19:10:00+00:00")
        self.assertBlocked(brent(), "collecte antérieure à l'observation", sources=early)

    def test_changes_over_one_week_and_one_month(self):
        good = {"1w": {"value": -2.1, "unit": "%", "origin": "published", "source_id": "BBG"},
                "1m": {"value": -18.9, "unit": "%", "origin": "computed"}}
        self.assertEqual(self.run_check(brent(changes=good)), [])
        for horizon, changes, message in (
                ("1w", {"value": "-2,1"}, "variation 1w non numérique"),
                ("1w", {"unit": "pb"}, "unité de la variation 1w"),
                ("1m", {"origin": None}, "origine de la variation 1m"),
                ("1w", {"source_id": "ABSENT"}, "variation 1w : source inconnue")):
            bad = copy.deepcopy(good)
            bad[horizon].update(changes)
            self.assertBlocked(brent(changes=bad), "Brent : " + message)
        self.assertBlocked(brent(changes={"1y": good["1w"]}), "horizon de variation inconnu : 1y")
        self.assertBlocked(brent(changes=[good["1w"]]), "changes")

    def test_change_from_a_summary_is_refused(self):
        summary = {"1w": {"value": -2.1, "unit": "%", "origin": "published", "source_id": "SUM"}}
        self.assertBlocked(brent(changes=summary),
                           "^Brent : variation 1w : source SUM lue en résumé : relire le texte brut$")

    def test_written_texts_have_no_advice(self):
        self.assertBlocked(brent(notes="EXEMPLE : il faut acheter"), "Brent : recommandation interdite \\(notes\\)")
        self.assertBlocked(brent(change_origin="computed", comparison_basis="EXEMPLE : vendre au settlement"),
                           "comparison_basis")
        noted = check("BBG", 80.02)
        noted["note"] = "EXEMPLE : renforcer"
        self.assertBlocked(brent(verification=verification("single_source", noted)), "checks")
        self.assertEqual(self.run_check(brent(extract="EXAMPLE ONLY: sell-off, Brent at $80.00")), [])


class TestPointInTime(unittest.TestCase):
    def setUp(self):
        self.sources = copy.deepcopy(SOURCES)
        self.sources["LATE"] = src("LATE", "press", "Agence fictive - Dépêche tardive",
                                   published_at="2026-11-16T08:30:00+01:00",
                                   retrieved_at="2026-11-16T08:35:00+01:00")

    def data(self, **blocks):
        base = {"markets": [brent()], "summary": [], "macro": []}
        base.update(blocks)
        return base

    def assertBlocked(self, data):
        with self.assertRaisesRegex(ValueError, "^source publiée après le cutoff : LATE$"):
            pv.check_point_in_time(data, self.sources, CUTOFF)

    def test_nothing_late(self):
        del self.sources["LATE"]
        self.assertEqual(pv.check_point_in_time(self.data(), self.sources, CUTOFF), [])

    def test_blocking_citations(self):
        self.assertBlocked(self.data(markets=[brent(source_id="LATE")]))
        self.assertBlocked(self.data(markets=[brent(verification=verification("single_source", check("LATE", 80.0)))]))
        self.assertBlocked(self.data(markets=[brent(changes={"1w": {"value": 1.0, "unit": "%",
                                                                    "origin": "published", "source_id": "LATE"}})]))
        self.assertBlocked(self.data(markets_ext=[brent(instrument="Silver", source_id="LATE")]))
        self.assertBlocked(self.data(summary=[{"kind": "fact", "text": "x", "source_ids": ["LATE"]}]))
        self.assertBlocked(self.data(macro=[{"kind": "fact", "text": "x", "source_ids": ["LATE"]}]))
        self.assertBlocked(self.data(diagnostic={"text": "x", "source_ids": ["LATE"]}))
        self.assertBlocked(self.data(morning=[{"label": "Nikkei 225", "source_ids": ["LATE"]}]))
        self.assertBlocked(self.data(watchlist=[{"name": "Société fictive", "source_ids": ["LATE"]}]))
        self.assertBlocked(self.data(releases=[{"status": "published", "source_id": "LATE"}]))

    def test_blocking_citations_of_the_other_blocks(self):
        published = {"status": "published", "source_id": "OFF"}
        for block, value in (
                ("fx_rates", [{"pair": "EUR/USD", "value": 1.12, "source_id": "LATE"}]),
                ("releases", [dict(published, consensus={"value": 4.2, "source_id": "LATE"})]),
                ("releases", [dict(published, priced_in={"text": "x", "source_ids": ["LATE"]})]),
                ("releases", [dict(published, reaction={"text": "x", "source_ids": ["LATE"]})]),
                ("releases", [dict(published, interpretation={"kind": "interpretation", "text": "x",
                                                              "source_ids": ["LATE"]})]),
                ("risks", [{"title": "x", "scenarios": {"central": {"source_ids": ["LATE"]}}}]),
                ("cross_signal", {"text": "x", "source_ids": ["LATE"]}),
                ("cross_asset", {"readings": [{"kind": "attributed", "text": "x", "source_ids": ["LATE"]}]}),
                ("sectors", [{"name": "Énergie", "source_ids": ["LATE"]}]),
                ("opportunities", {"status": "some", "items": [{"asset": "x", "source_ids": ["LATE"]}]}),
                ("resolutions", [{"id": "x", "source_ids": ["LATE"]}]),
                ("bloc_futur", [{"source_id": "LATE"}])):
            with self.assertRaisesRegex(ValueError, "^source publiée après le cutoff : LATE$", msg=block):
                pv.check_point_in_time(self.data(**{block: value}), self.sources, CUTOFF)

    def test_calendar_citations_warn(self):
        for data in (self.data(events=[{"title": "x", "source_ids": ["LATE"]}]),
                     self.data(agenda=[{"title": "x", "source_ids": ["LATE"]}]),
                     self.data(key_event={"event_index": 0, "source_ids": ["LATE"]}),
                     self.data(releases=[{"status": "upcoming", "source_id": "LATE"}]),
                     self.data(releases=[{"status": "upcoming", "source_id": "OFF",
                                          "consensus": {"value": 4.2, "source_id": "LATE"}}])):
            self.assertEqual(pv.check_point_in_time(data, self.sources, CUTOFF),
                             ["source publiée après le cutoff, citée seulement par l'agenda : LATE"])

    def test_uncited_late_source_warns(self):
        self.assertEqual(pv.check_point_in_time(self.data(), self.sources, CUTOFF),
                         ["source publiée après le cutoff, non citée : LATE"])

    def test_publication_precision(self):
        cited = self.data(markets=[brent(source_id="LATE")])
        self.sources["LATE"].update(published_at="2026-11-13T00:00:00+01:00", published_precision="date")
        self.assertEqual(pv.check_point_in_time(cited, self.sources, CUTOFF), [])
        self.sources["LATE"].update(published_at="2026-11-17T00:00:00+01:00")
        self.assertBlocked(cited)

    def test_date_only_publication(self):
        """« AAAA-MM-JJ » alone: before, on or after the cutoff day (Europe/Paris)."""
        cited = self.data(markets=[brent(source_id="LATE")])
        self.sources["LATE"].update(published_at="2026-11-13", published_precision="date",
                                    retrieved_at="2026-11-16T07:40:00+01:00")
        self.assertEqual(pv.check_point_in_time(cited, self.sources, CUTOFF), [])
        self.sources["LATE"].update(published_at="2026-11-16")
        self.assertEqual(pv.check_point_in_time(cited, self.sources, CUTOFF),
                         ["source publiée le jour du cutoff, heure inconnue : LATE"])
        self.sources["LATE"].update(published_at="2026-11-17")
        self.assertBlocked(cited)
        # 15/11 23h30 UTC is 16/11 00h30 in Paris: the cutoff day
        self.sources["LATE"].update(published_at="2026-11-15T23:30:00+00:00")
        self.assertEqual(pv.check_point_in_time(cited, self.sources, CUTOFF),
                         ["source publiée le jour du cutoff, heure inconnue : LATE"])

    def test_same_day_date_only_publication_warns(self):
        """Published on the cutoff day, hour unknown: it may have appeared after 8:00."""
        self.sources["LATE"].update(published_at="2026-11-16T00:00:00+01:00", published_precision="date")
        self.assertEqual(pv.check_point_in_time(self.data(markets=[brent(source_id="LATE")]), self.sources, CUTOFF),
                         ["source publiée le jour du cutoff, heure inconnue : LATE"])
        self.assertEqual(pv.check_point_in_time(self.data(agenda=[{"title": "x", "source_ids": ["LATE"]}]),
                                                self.sources, CUTOFF), [])

    def test_unknown_publication_warns(self):
        message = ["source sans date de publication, contrôle point-in-time impossible : LATE"]
        self.sources["LATE"].update(published_precision="unknown")
        self.assertEqual(pv.check_point_in_time(self.data(markets=[brent(source_id="LATE")]), self.sources, CUTOFF),
                         message)
        self.assertEqual(pv.check_point_in_time(self.data(fx_rates=[{"pair": "EUR/USD", "source_id": "LATE"}]),
                                                self.sources, CUTOFF), message)
        self.assertEqual(pv.check_point_in_time(self.data(agenda=[{"title": "x", "source_ids": ["LATE"]}]),
                                                self.sources, CUTOFF), [])
        self.assertEqual(pv.check_point_in_time(self.data(), self.sources, CUTOFF), [])
        del self.sources["LATE"]["published_at"]
        self.sources["LATE"]["published_precision"] = None
        self.assertEqual(pv.check_point_in_time(self.data(markets=[brent(source_id="LATE")]), self.sources, CUTOFF),
                         message)


class TestConfidence(unittest.TestCase):
    def level(self, item, sources=SOURCES):
        return pv.confidence(item, sources, CFG)

    def test_official_at_exact_or_conventional_time_is_high(self):
        self.assertEqual(self.level(brent(source_id="OFF")),
                         {"level": "élevée", "reasons": ["source officielle, heure conventionnelle"]})
        self.assertEqual(self.level(brent(source_id="OFF", asof_precision="exact"))["reasons"],
                         ["source officielle, heure exacte"])

    def test_two_independent_origins_are_high(self):
        item = brent(verification=verification("confirmed", check("BBG", 80.02)))
        self.assertEqual(self.level(item), {"level": "élevée",
                                            "reasons": ["2 origines indépendantes concordantes : Reuters, Bloomberg"]})

    def test_same_origin_is_medium(self):
        item = brent(verification=verification("single_source", check("RTR-BR", 80.02)))
        self.assertEqual(self.level(item), {"level": "moyenne", "reasons": ["une seule origine : Reuters"]})

    def test_official_by_date_only_is_medium(self):
        self.assertEqual(self.level(brent(source_id="OFF", asof_precision="date")),
                         {"level": "moyenne", "reasons": ["une seule origine : Banque centrale fictive",
                                                          "heure d'observation connue à la date seulement"]})

    def test_low(self):
        cases = (
            (brent(verification=verification("unverified")), "donnée non vérifiée"),
            (brent(verification=verification("estimated")), "donnée estimée"),
            (brent(data_type="estimate"), "donnée estimée"),
            (brent(source_id="EST"), "donnée estimée"),
            (brent(source_id="OFF", verification=verification("contradicted", discrepancy="x")),
             "sources contradictoires (écart documenté)"),
            (brent(source_id="SUM"), "source lue en résumé"),
            (brent(source_id="AGG", asof_precision="estimated"), "agrégateur seul, heure estimée"),
            (brent(source_id="ABSENT"), "source inconnue"),
        )
        for item, reason in cases:
            result = self.level(item)
            self.assertEqual(result["level"], "faible", reason)
            self.assertIn(reason, result["reasons"])

    def test_aggregator_cross_checked_is_not_alone(self):
        item = brent(source_id="AGG", asof_precision="estimated",
                     verification=verification("single_source", check("AGG2", 80.01)))
        self.assertEqual(self.level(item)["level"], "élevée")
        alone = brent(source_id="AGG", asof_precision="convention")
        self.assertEqual(self.level(alone), {"level": "moyenne", "reasons": ["une seule origine : Agrégateur fictif"]})

    def test_out_of_tolerance_check_does_not_count(self):
        item = brent(verification=verification("single_source", check("BBG", 82.0)))
        self.assertEqual(self.level(item)["level"], "moyenne")

    def test_summary_or_estimate_check_does_not_count(self):
        for sid in ("SUM", "EST"):
            item = brent(verification=verification("single_source", check(sid, 80.0)))
            self.assertEqual(self.level(item), {"level": "moyenne", "reasons": ["une seule origine : Reuters"]}, sid)
            self.assertEqual(pv.evidence_origins(item, SOURCES, CFG), ["Reuters"], sid)

    def test_deterministic(self):
        item = brent(verification=verification("confirmed", check("BBG", 80.02), check("RTR-BR", 80.0)))
        self.assertEqual(self.level(item), self.level(copy.deepcopy(item)))

    def test_describe(self):
        item = brent(verification=verification("confirmed", check("BBG", 80.02), check("AGG", 83.0)))
        self.assertEqual(pv.describe(item, SOURCES, CFG), {
            "confidence": self.level(item), "data_class": "agence", "origins": ["Reuters", "Bloomberg"]})
        self.assertEqual(pv.evidence_origins(item, SOURCES, CFG), ["Reuters", "Bloomberg"])


class TestDataClass(unittest.TestCase):
    def test_by_kind(self):
        expected = {"OFF": "officielle", "RTR-YAHOO": "agence", "AGG": "agrégateur", "CAL": "agence",
                    "EST": "estimée", "ABSENT": "non vérifiée"}
        for sid, label in expected.items():
            self.assertEqual(pv.data_class(brent(source_id=sid), SOURCES), label, sid)

    def test_by_status_and_type(self):
        self.assertEqual(pv.data_class(brent(source_id="OFF", verification=verification("unverified")), SOURCES),
                         "non vérifiée")
        self.assertEqual(pv.data_class(brent(source_id="OFF", verification=verification("estimated")), SOURCES),
                         "estimée")
        self.assertEqual(pv.data_class(brent(source_id="OFF", data_type="estimate"), SOURCES), "estimée")


class TestTimeAlignment(unittest.TestCase):
    def item(self, code, asof, value=1.0):
        return {"instrument": code, "value": value, "asof": asof}

    def test_spread_in_utc(self):
        items = [self.item("S&P 500", "2026-11-13T16:00:00-05:00"),       # 21:00 UTC
                 self.item("CAC 40", "2026-11-13T17:35:00+01:00"),        # 16:35 UTC
                 self.item("Brent", "2026-11-13T19:30:00+00:00"),
                 self.item("WTI", None),
                 self.item("Gold", "2026-11-13T23:00:00+00:00", value=None)]
        self.assertEqual(pv.time_alignment(items), {"spread_hours": 4.42, "earliest": "CAC 40",
                                                    "latest": "S&P 500", "count": 3})

    def test_empty_and_single(self):
        self.assertEqual(pv.time_alignment([]), {"spread_hours": None, "earliest": None, "latest": None, "count": 0})
        self.assertEqual(pv.time_alignment([self.item("Brent", "2026-11-13T19:30:00+00:00")]),
                         {"spread_hours": 0.0, "earliest": "Brent", "latest": "Brent", "count": 1})

    def test_invalid_time(self):
        with self.assertRaisesRegex(ValueError, "Fuseau horaire absent"):
            pv.time_alignment([self.item("Brent", "2026-11-13T19:30:00")])


class TestConstants(unittest.TestCase):
    def test_enumerations(self):
        self.assertEqual(pv.SOURCE_KINDS, {"official", "press", "aggregator", "calendar", "estimate"})
        self.assertEqual(pv.DATA_TYPES, {"close", "settlement", "fixing", "reference_rate", "yield_curve",
                                         "bond_yield", "spot", "future_last", "intraday", "estimate"})
        self.assertEqual(pv.TIME_PRECISIONS, {"exact", "convention", "date", "estimated"})
        self.assertEqual(pv.VERIFICATION, {"confirmed", "single_source", "contradicted", "unverified", "estimated"})
        self.assertEqual(pv.READ_MODES, {"verbatim", "browser", "summary"})
        self.assertEqual(pv.CHANGE_ORIGINS, {"published", "computed"})


class ExtractOfMachineFilesTests(unittest.TestCase):
    """Rows of official files: comma-separated values, long binary decimals."""

    def test_value_in_a_comma_separated_row(self):
        row = "2026/12/1,1.655,1.81,1.923,2.139,2.724"
        self.assertTrue(pv.value_in_extract(1.81, row))
        self.assertTrue(pv.value_in_extract(2.724, row))
        self.assertFalse(pv.value_in_extract(1.82, row))
        self.assertFalse(pv.value_in_extract(655.0, row))

    def test_value_in_a_long_binary_decimal(self):
        self.assertTrue(pv.value_in_extract(5.169, "30 Nov 26;10.0;5.1689999999999996"))
        self.assertFalse(pv.value_in_extract(5.168, "30 Nov 26;10.0;5.1689999999999996"))

    def test_french_and_english_spellings_still_read(self):
        self.assertTrue(pv.value_in_extract(1100.5, "clôture à 1 100,50 points"))
        self.assertTrue(pv.value_in_extract(1100.5, "closed at 1,100.50"))


if __name__ == "__main__":
    unittest.main()
