"""Leads of the press: which titles the research receives, for which company, and which sites are set aside."""
import json
import unittest
from datetime import datetime, timedelta

from test_ai_support import PARIS, config, demo_snapshot

from market_intelligence.ai import leads
from market_intelligence.ai.researchview import MAX_MOVERS, research_view

ASOF = datetime(2026, 12, 1, 8, 0, tzinfo=PARIS)                       # a Tuesday


def title(text, hours=5, **change):
    return {"kind": "lead", "title": text, "publisher": "Agence Alpha", "lang": "en",
            "published_at": (ASOF - timedelta(hours=hours)).isoformat(), "url": "https://example.org/" + text.replace(" ", "-")} | change


def found(text, hours=5, tickers=(), **change):
    at = ASOF - timedelta(hours=hours)
    return {"title": text, "provider": "Agence Beta", "url": "https://example.com/" + text.replace(" ", "-"), "published_at": at,
            "updated_at": at, "tickers": list(tickers)} | change


def snapshot(*rows):
    return {"quant": {"movers": [{"universe": "CAC 40", "up": [], "down": [
        {"ticker": ticker, "name": name, "change_1d": change} for ticker, name, change in rows]}]}}


class CompanyTest(unittest.TestCase):
    def test_a_study_reads_the_titles_of_a_quarter_the_results_included(self):
        asked, results = [], found("Stellantis earnings beat forecasts", hours=60 * 24)

        def search(words, lang="en-US"):
            asked.extend(words)
            return {"Stellantis N.V.": [found("Stellantis slides"), found("Carmakers in 2026", tickers=["STLA"]), found("Oil slips"),
                                        found("Stellantis in summer", hours=150 * 24)],
                    "Stellantis earnings": [results, found("Stellantis slides")]}
        out = leads.of_company("Stellantis N.V.", "STLA", ASOF, search)
        self.assertEqual(asked, ["Stellantis N.V.", "Stellantis earnings", "Stellantis results", "Stellantis CEO"])
        self.assertEqual([(lead["id"], lead["title"]) for lead in out],
                         [("L1", "Stellantis slides"), ("L2", "Carmakers in 2026"), ("L3", "Stellantis earnings beat forecasts")])
        self.assertEqual(leads.of_company("Stellantis N.V.", "STLA", ASOF, None), [])

    def test_a_european_company_is_also_searched_in_the_language_of_its_exchange(self):
        def search(words, lang="en-US"):
            asked.append((lang, words))
            return {word: [found("Alpha " + lang)] for word in words}
        for ticker, lang in (("AAA.PA", "fr-FR"), ("AAA.DE", "de-DE"), ("AAA.CO", "en-GB")):
            asked = []
            out = leads.gather(snapshot((ticker, "Alpha", -3.0), ("BBB", "Alpha Beta", -2.0)), {}, ASOF, search)
            self.assertEqual(asked, [("en-US", ["Alpha", "Alpha Beta"]), (lang, ["Alpha"])])
            self.assertEqual([(lead["title"], lead["lang"]) for lead in out], [("Alpha en-US", "en"), ("Alpha " + lang, lang[:2])])
        asked = []
        leads.of_company("Alpha SA", "AAA.PA", ASOF, search)
        self.assertEqual(asked[1:], [("fr-FR", ["Alpha"])], "the press never writes the legal form")


class GatherTest(unittest.TestCase):
    def gather(self, rows=(), headlines=(), answers=None, asof=ASOF):
        self.asked = []

        def search(names, lang="en-US"):
            self.asked += names if lang == "en-US" else []
            return {name: (answers or {}).get(name, []) for name in names}
        return leads.gather(snapshot(*rows), {"headlines": list(headlines)}, asof, search)

    def test_each_company_that_moved_is_searched_by_name_the_largest_moves_first(self):
        rows = [("AAA.PA", "Alpha", -1.0), ("BBB.PA", "Beta Group", -4.0), ("BBB.PA", "Beta Group", -4.0)]
        out = self.gather(rows, answers={"Beta Group": [found("Beta Group slides on export curb")]})
        self.assertEqual(self.asked, ["Beta Group", "Alpha"])
        self.assertEqual([(lead["id"], lead["company"], lead["publisher"]) for lead in out], [("L1", "Beta Group", "Agence Beta")])
        self.assertEqual(out[0]["published_at"], (ASOF - timedelta(hours=5)).isoformat())

    def test_the_trading_ideas_are_searched_before_the_other_moves(self):
        asked, base = [], snapshot(("AAA", "Alpha", -9.0))
        base["quant"]["ideas"] = [{"new": [{"ticker": "CCC", "name": "Gamma", "change_1d": 0.4}]}]
        leads.gather(base, {}, ASOF, lambda names, lang="en-US": asked.extend(names) or {})
        self.assertEqual(asked, ["Gamma", "Alpha"])

    def test_a_title_names_the_company_or_carries_its_ticker_the_first_ones_before_the_others(self):
        answers = {"Dollar Tree": [found("Dollar slips before the Fed"), found("Why the chain fell", 1, tickers=["DLTR"]),
                                   found("Dollar Tree cuts its outlook", 9)]}
        out = self.gather([("DLTR", "Dollar Tree", -5.0)], answers=answers)
        self.assertEqual([lead["title"] for lead in out], ["Dollar Tree cuts its outlook", "Why the chain fell"])

    def test_a_company_is_known_by_its_short_name(self):
        out = self.gather([("HSY", "Hershey Company (The)", 3.0)], answers={"Hershey Company (The)": [found("Hershey rises on cocoa")]})
        self.assertEqual(len(out), 1)

    def test_a_short_name_keeps_what_tells_two_companies_apart(self):
        for name, short in (("Bank of America Corporation", "Bank of America"), ("Stellantis N.V.", "Stellantis"),
                            ("Schneider Electric S.E.", "Schneider Electric"), ("The Coca-Cola Company", "Coca-Cola"),
                            ("L'Oréal S.A.", "L'Oréal"), ("NVIDIA Corporation", "NVIDIA"), ("Eli Lilly and Company", "Eli Lilly")):
            self.assertEqual(leads.short_name(name), short)
        out = self.gather([("BAC", "Bank of America", 2.0)], answers={"Bank of America": [found("Bank of Japan lifts rates")]})
        self.assertEqual(out, [])

    def test_old_future_and_undated_titles_are_left_out(self):
        answers = {"Alpha": [found("Alpha old", hours=80), found("Alpha later", hours=-1), found("Alpha undated", published_at=None),
                             found("Alpha plain", url="http://example.com/a")]}
        self.assertEqual(self.gather([("AAA", "Alpha", 3.0)], answers=answers), [])
        monday = datetime(2026, 12, 7, 8, 0, tzinfo=PARIS)
        friday = {"Alpha": [found("Alpha Friday", published_at=monday - timedelta(hours=80))]}
        self.assertEqual(len(self.gather([("AAA", "Alpha", 3.0)], answers=friday, asof=monday)), 1, "the weekend counts")

    def test_the_press_titles_of_the_collection_follow_newest_first_without_repeats(self):
        lines = [title("Oil falls", 9), title("Rates rise", 2), title("Oil falls", 3, url="https://example.net/again"),
                 title("Communiqué officiel", 1, kind="official"), title("Later", 1, after_cutoff=True)]
        out = self.gather(headlines=lines)
        self.assertEqual([(lead["title"], lead["company"]) for lead in out], [("Rates rise", None), ("Oil falls", None)])

    def test_one_publisher_never_fills_the_list(self):
        out = self.gather(headlines=[title("Titre " + str(n), 1 + n / 60) for n in range(30)])
        self.assertEqual(len(out), leads.PER_PUBLISHER)

    def test_a_failed_search_costs_only_its_company(self):
        out = self.gather([("AAA", "Alpha", 3.0), ("BBB", "Beta", 2.0)],
                          answers={"Alpha": RuntimeError("limite"), "Beta": [found("Beta rises")]})
        self.assertEqual([lead["company"] for lead in out], ["Beta"])

    def test_without_search_the_collection_is_enough(self):
        self.assertEqual(len(leads.gather(snapshot(("AAA", "Alpha", 3.0)), {"headlines": [title("Oil falls")]}, ASOF, None)), 1)


class ClosedSitesTest(unittest.TestCase):
    def test_a_site_that_refused_every_page_is_set_aside_and_one_success_reopens_it(self):
        def entries(host, *statuses):
            return [{"url": "https://" + host + "/a", "status": status} for status in statuses]
        log = (entries("www.closed.example", "blocked", "failed", "paywall") + entries("two.example", "blocked", "blocked")
               + entries("open.example", "blocked", "blocked", "blocked", "ok") + entries("gone.example", *["not_found"] * 5))
        self.assertEqual(leads.closed_sites(log), ["closed.example"])


class ResearchViewTest(unittest.TestCase):
    def view(self, given):
        base = demo_snapshot()
        rows = [{"ticker": "T" + str(n), "name": "Société " + str(n), "sector": None, "change_1d": -float(n), "volume_ratio": None}
                for n in range(1, 31)]
        base["quant"]["movers"] = [{"universe": "Indice " + str(n), "up": [], "down": rows[n:n + 10], "date": "2026-11-30",
                                    "source_ids": []} for n in (0, 10, 20)]
        dossier, text = research_view(base, {}, None, config(), given)
        return dossier, json.loads(text)

    def test_the_order_gives_the_titles_and_questions_the_companies_that_have_one_first(self):
        lead = {"id": "L1", "title": "Pourquoi elle chute", "publisher": "Agence", "published_at": "2026-12-01T06:00:00+01:00",
                "url": "https://example.org/a", "lang": "fr", "company": "Société 30"}
        _dossier, view = self.view({"titles": [lead], "closed_sites": ["closed.example"]})
        self.assertEqual(view["pistes"], [{"ref": "L1", "titre": "Pourquoi elle chute", "editeur": "Agence", "langue": "fr",
                                           "publie": "2026-12-01T06:00:00+01:00", "url": "https://example.org/a", "societe": "Société 30"}])
        self.assertEqual(view["sites_fermes"], ["closed.example"])
        asked = [question for question in view["priorites"] if question.startswith("Quelle raison publiée")]
        self.assertEqual(len(asked), MAX_MOVERS)
        self.assertIn("Société 30", asked[0])
        self.assertIn("pistes : L1", asked[0])

    def test_the_trading_ideas_are_asked_first(self):
        base = demo_snapshot()
        base["quant"]["ideas"] = [{"universe": "Europe", "date": "2026-11-30", "source_ids": [], "rule": {"fall_sessions": 5},
                                   "new": [{"ticker": "CCC", "name": "Société C (fictive)", "change_1d": -1.0, "fall": -11.0}]}]
        _dossier, text = research_view(base, {}, None, config(), None)
        asked = [question for question in json.loads(text)["priorites"] if question.startswith("Quelle raison publiée")]
        self.assertIn("Société C (fictive)", asked[0])
        self.assertIn("en 5 séances", asked[0])

    def test_without_leads_nothing_is_added(self):
        _dossier, view = self.view(None)
        self.assertNotIn("pistes", view)
        self.assertNotIn("sites_fermes", view)


if __name__ == "__main__":
    unittest.main()
