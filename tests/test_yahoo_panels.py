"""Members of the indices: lists, Wikipedia tables, panels of closes and volumes. All data is fictitious."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from market_intelligence import series
from market_intelligence.yahoo import constituents, panels, wikipedia
from market_intelligence.yahoo.client import Bar, YahooError
from market_intelligence.yahoo.documents import Archive
from test_yahoo_fakes import ASOF, CFG, LAST, NOW, FakeClient, MemoryStore, cfg, daily, quote, ramp, weekdays

LISTING = """# index;Fictif 4
# source;Wikipedia, « Page fictive »
# licence;CC BY-SA 4.0
# consulte;2029-12-15
ticker;name;sector
AAA;Alpha Fictive;Energy
BB-B;Bêta Fictive (Class B);Utilities
CCC;Gamma Fictive;Inconnu
DDD;Delta Fictive;Energy
"""


def folder(test, text=LISTING, name="liste.csv"):
    handle = tempfile.TemporaryDirectory()
    test.addCleanup(handle.cleanup)
    Path(handle.name, name).write_text(text, encoding="utf-8")
    return handle.name


def panel_cfg(directory, **options):
    out = cfg()
    out["yahoo"]["panels"] = out["yahoo"]["panels"] | {
        "dir": directory,
        "indices": {"Fictif 4": {"ticker": "^FIC", "file": "liste.csv", "session": "us", "currency": "USD"}}} | options
    return out


class TestLists(unittest.TestCase):
    def test_a_list_gives_its_members_source_and_date(self):
        found = constituents.load("liste.csv", folder(self))
        self.assertEqual((found.index, found.retrieved, len(found.members)), ("Fictif 4", date(2029, 12, 15), 4))
        self.assertIn("Wikipedia", found.source)
        self.assertEqual(found.members[1], constituents.Member("BB-B", "Bêta Fictive (Class B)", "Utilities"))

    def test_broken_lists_are_refused(self):
        for text, word in ((LISTING.replace("# consulte;2029-12-15\n", ""), "consulte"),
                           (LISTING + "AAA;Autre;Energy\n", "double"), ("# consulte;2029-12-15\n", "vide"),
                           (LISTING + "EEE;Sans secteur\n", "champs")):
            with self.assertRaisesRegex(ValueError, word):
                constituents.load("liste.csv", folder(self, text))
        with self.assertRaisesRegex(ValueError, "introuvable"):
            constituents.load("absente.csv", folder(self))

    def test_members_for_the_quantitative_engine(self):
        found = constituents.members(panel_cfg(folder(self)))
        self.assertEqual(found["Fictif 4"]["AAA"], {"name": "Alpha Fictive", "sector": "Énergie"})
        self.assertEqual(found["Fictif 4"]["CCC"]["sector"], "Inconnu")

    def test_packaged_lists(self):
        """The four lists of the package: count, tickers usable on Yahoo, date, source and licence."""
        bounds = {"S&P 500": (495, 510), "Nasdaq 100": (98, 104), "CAC 40": (40, 40), "Euro Stoxx 50": (50, 50)}
        for index, conf in CFG["yahoo"]["panels"]["indices"].items():
            found = constituents.load(conf["file"])
            low, high = bounds[index]
            self.assertEqual(found.index, index)
            self.assertTrue(low <= len(found.members) <= high, index)
            self.assertTrue(all(wikipedia.PAGES[index].ticker.fullmatch(m.ticker) for m in found.members), index)
            self.assertTrue(all(m.name and m.sector for m in found.members), index)
            self.assertIn("CC BY-SA 4.0", found.licence)
            self.assertIn("Wikipedia", found.source)
        sectors = {m.sector for conf in CFG["yahoo"]["panels"]["indices"].values()
                   for m in constituents.load(conf["file"]).members}
        self.assertFalse(sectors - set(CFG["yahoo"]["sector_labels"]))


PAGE = """<div><table class="infobox"><tr><th>Autre</th></tr></table>
<table class="wikitable" id="constituents"><tbody><tr><th>Symbol</th><th>Security</th>
<th>GICS<br/>Sector</th></tr>
<tr><td><a href="x">AAA</a></td><td>Alpha&nbsp;Fictive<sup>[1]</sup></td><td>Energy</td></tr>
<tr><td>BB.B</td><td>Beta &amp; Cie<style>.x{}</style></td><td>Utilities
</td></tr></tbody></table>
<table class="nav"><tr><td>ZZZ</td><td>hors</td><td>liste</td></tr></table></div>"""
RULES = wikipedia.Page("Page fictive", "Symbol", "Security", "GICS Sector", (2, 3), wikipedia.US_TICKER, "liste.csv")


class TestWikipedia(unittest.TestCase):
    def test_the_table_of_the_members_is_read(self):
        self.assertEqual(wikipedia.members(PAGE, RULES), [("AAA", "Alpha Fictive", "Energy"),
                                                          ("BB-B", "Beta & Cie", "Utilities")])

    def test_implausible_tables_are_refused(self):
        cases = {"nombre": PAGE.replace("BB.B", "AAA").replace("AAA", "AAA"), "colonne": PAGE.replace("Symbol", "Code"),
                 "table": PAGE.replace("constituents", "autre"), "symbole": PAGE.replace("BB.B", "bb b")}
        for word, text in cases.items():
            page = RULES if word != "nombre" else wikipedia.Page("x", "Symbol", "Security", "GICS Sector", (5, 9),
                                                                 wikipedia.US_TICKER, "liste.csv")
            with self.subTest(word), self.assertRaisesRegex(ValueError, word):
                wikipedia.members(text, page)
        with self.assertRaisesRegex(ValueError, "double"):
            wikipedia.members(PAGE.replace("BB.B", "AAA"), RULES)

    def test_the_request_goes_to_the_wikipedia_api_only(self):
        seen = []

        def get(url, user_agent):
            seen.append((url, user_agent))
            return json.dumps({"parse": {"title": "Page fictive", "revid": 42, "text": PAGE}}).encode("utf-8")
        title, revision, rows = wikipedia.read(RULES, get=get, user_agent="essai")
        self.assertEqual((title, revision, len(rows)), ("Page fictive", 42, 2))
        self.assertTrue(seen[0][0].startswith("https://en.wikipedia.org/w/api.php?"))
        self.assertIn("page=Page+fictive", seen[0][0])
        self.assertEqual(seen[0][1], "essai")

    def test_an_error_of_the_api_is_reported(self):
        with self.assertRaisesRegex(ValueError, "Page fictive"):
            wikipedia.read(RULES, get=lambda url, user_agent: b'{"error": {"info": "absente"}}', user_agent="x")

    def test_the_list_written_is_the_list_read(self):
        text = wikipedia.listing("Fictif 4", RULES, "Page fictive", 42, [("AAA", "Alpha", "Energy")], date(2030, 1, 10))
        found = constituents.load("liste.csv", folder(self, text))
        self.assertEqual((found.index, found.retrieved, found.members[0].name), ("Fictif 4", date(2030, 1, 10), "Alpha"))
        self.assertIn("oldid=42", text)
        self.assertIn("CC BY-SA 4.0", text)
        self.assertIn("modifications", text)

    def test_command_line_keeps_the_old_list_on_failure(self):
        target = folder(self)

        def broken(url, user_agent):
            raise OSError("réseau coupé")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = wikipedia.main(["--out", target], get=broken)
        self.assertEqual(code, 1)
        self.assertIn("réseau coupé", err.getvalue())
        self.assertEqual(Path(target, "liste.csv").read_text(encoding="utf-8"), LISTING)


class TestPanels(unittest.TestCase):
    def quotes(self, **replaced):
        out = {}
        for n, ticker in enumerate(("AAA", "BB-B", "CCC", "DDD")):
            name = {"AAA": "Alpha Fictive Inc.", "BB-B": "BETA FICTIVE", "CCC": "Gamma Fictive", "DDD": "Delta Fictive"}
            bars = daily(ramp(30, 50 + 10 * n, 0.5), volume=1000 + n)
            out[(ticker, "1d")] = quote(ticker, bars, name[ticker])
        out.update({(ticker, "1d"): value for ticker, value in replaced.items()})
        return out

    def run_panels(self, quotes, **options):
        store, client = MemoryStore(), FakeClient(quotes)
        configuration = panel_cfg(folder(self), **options)
        out = panels.collect(configuration, client, Archive(store, "YAHOO", "yahoo", "x"), ASOF, lambda: NOW)
        return out, store, client

    def entry(self, out, name):
        return next(e for e in out.series if e["field"] == name)

    def test_closes_and_volumes_of_the_members(self):
        out, store, _client = self.run_panels(self.quotes())
        closes = series.load_panel(self.entry(out, "close"), store)
        self.assertEqual(list(closes), ["AAA", "BB-B", "CCC", "DDD"])
        self.assertEqual(closes["AAA"][-1], (LAST, 64.5))
        volumes = series.load_panel(self.entry(out, "volume"), store)
        self.assertEqual(volumes["DDD"][-1], ("2030-01-08", 1003.0))       # the repeated volume of the last day is left out

    def test_entry_of_the_bundle(self):
        out, _store, _client = self.run_panels(self.quotes())
        entry = self.entry(out, "close")
        expected = {"instrument": None, "ticker": "^FIC", "role": "panel", "kind": "panel", "field": "close",
                    "unit": "", "currency": "USD", "data_type": "close", "tz": "America/New_York",
                    "close_time": "16:00", "contract": None, "sector": None, "index": "Fictif 4", "collector": "yahoo"}
        self.assertEqual({k: entry[k] for k in expected}, expected)
        self.assertEqual(entry["coverage"], {"date": LAST, "members": 4, "covered": 4, "pct": 100.0, "partial": False,
                                             "missing": [], "list_date": "2029-12-15", "list_note": None})
        self.assertEqual(out.errors, [])

    def test_the_document_names_the_list_and_the_coverage(self):
        out, store, _client = self.run_panels(self.quotes())
        text = store.text(self.entry(out, "close")["document"])
        for line in ("# document;panel", "# indice;Fictif 4", "# champ;close", "# membres;4", "# couverts;4",
                     "# liste;Wikipedia, « Page fictive », consultée le 15/12/2029, CC BY-SA 4.0"):
            self.assertIn(line + "\n", text)

    def test_nothing_after_the_cutoff(self):
        days = weekdays(29) + [date(2030, 1, 10)]
        late = quote("AAA", daily(ramp(30, 50), days=days), "Alpha Fictive")
        out, store, _client = self.run_panels(self.quotes(AAA=late))
        closes = series.load_panel(self.entry(out, "close"), store)
        self.assertNotIn("2030-01-10", [day for day, _value in closes["AAA"]])

    def test_too_few_members_make_the_breadth_partial(self):
        out, _store, _client = self.run_panels(self.quotes(CCC=YahooError("introuvable", "not_found")))
        coverage = self.entry(out, "close")["coverage"]
        self.assertEqual((coverage["covered"], coverage["pct"], coverage["partial"], coverage["missing"]),
                         (3, 75.0, True, ["CCC"]))
        self.assertIn("Fictif 4 : largeur partielle (3 membres sur 4, 75,0 %)", out.errors[0])
        self.assertIn("CCC (introuvable)", out.errors[0])

    def test_a_member_without_the_last_session_is_not_covered(self):
        old = quote("DDD", daily(ramp(30, 50), end="2030-01-08"), "Delta Fictive")
        out, _store, _client = self.run_panels(self.quotes(DDD=old), min_coverage_pct=50)
        self.assertEqual(self.entry(out, "close")["coverage"]["missing"], ["DDD"])
        self.assertEqual(out.errors, [])
        self.assertTrue(any("DDD" in note for note in out.notes))

    def test_a_member_in_another_currency_is_left_out(self):
        other = quote("AAA", daily(ramp(30, 50)), "Alpha Fictive", "EUR")
        out, store, _client = self.run_panels(self.quotes(AAA=other), min_coverage_pct=50)
        self.assertNotIn("AAA", series.load_panel(self.entry(out, "close"), store))
        self.assertTrue(any("devise" in note for note in out.notes))

    def test_an_unexpected_name_is_kept_and_noted(self):
        other = quote("AAA", daily(ramp(30, 50)), "Société Différente")
        out, store, _client = self.run_panels(self.quotes(AAA=other))
        self.assertIn("AAA", series.load_panel(self.entry(out, "close"), store))
        self.assertTrue(any("noms à vérifier" in note and "AAA" in note for note in out.notes))

    def test_huge_moves_of_the_session_are_noted(self):
        jump = quote("AAA", daily(ramp(29, 50, 0) + [100.0]), "Alpha Fictive")
        out, _store, _client = self.run_panels(self.quotes(AAA=jump))
        self.assertTrue(any("AAA (+100,00 %)" in note for note in out.notes))

    def test_an_old_list_is_noted(self):
        out, _store, _client = self.run_panels(self.quotes(), max_list_age_days=10)
        self.assertTrue(any("15/12/2029" in note for note in out.notes))

    def test_a_list_read_after_the_cutoff_is_kept_and_said(self):
        late = "liste des membres lue le 11/01/2030, après l'heure d'arrêt"
        for day, note in (("2030-01-10", None), ("2030-01-11", late)):
            configuration = panel_cfg(folder(self, LISTING.replace("2029-12-15", day)))
            archive = Archive(MemoryStore(), "YAHOO", "yahoo", "x")
            out = panels.collect(configuration, FakeClient(self.quotes()), archive, ASOF, lambda: NOW)
            self.assertEqual([e["coverage"]["list_note"] for e in out.series], [note, note])
            self.assertEqual(out.notes, ["Fictif 4 : " + late] if note else [])

    def test_history_is_cut_to_the_configured_depth(self):
        out, store, _client = self.run_panels(self.quotes(), history_days=15)
        closes = series.load_panel(self.entry(out, "close"), store)
        self.assertGreaterEqual(closes["AAA"][0][0], "2029-12-26")

    def test_each_member_is_read_once(self):
        configuration = panel_cfg(folder(self))
        configuration["yahoo"]["panels"]["indices"]["Fictif bis"] = dict(
            configuration["yahoo"]["panels"]["indices"]["Fictif 4"], ticker="^FI2")
        store, client = MemoryStore(), FakeClient(self.quotes())
        out = panels.collect(configuration, client, Archive(store, "YAHOO", "yahoo", "x"), ASOF, lambda: NOW)
        self.assertEqual(len(client.asked), 4)
        self.assertEqual({e["index"] for e in out.series}, {"Fictif 4", "Fictif bis"})

    def test_no_member_at_all_is_an_error_not_a_crash(self):
        out, _store, _client = self.run_panels({})
        self.assertEqual(out.series, [])
        self.assertIn("Fictif 4", out.errors[0])

    def test_an_unreadable_list_is_an_error_not_a_crash(self):
        configuration = panel_cfg(folder(self, name="autre.csv"))
        out = panels.collect(configuration, FakeClient({}), Archive(MemoryStore(), "YAHOO", "yahoo", "x"), ASOF,
                             lambda: NOW)
        self.assertIn("introuvable", out.errors[0])

    def test_open_session_and_holes_do_not_count(self):
        bars = list(daily(ramp(30, 50)))
        bars[5] = Bar(bars[5].start, None, None, None, None, None, None)
        out, store, _client = self.run_panels(self.quotes(AAA=quote("AAA", bars, "Alpha Fictive")))
        closes = series.load_panel(self.entry(out, "close"), store)
        self.assertEqual(len(closes["AAA"]), 29)


class TestNames(unittest.TestCase):
    def test_names_of_one_company(self):
        for a, b in (("Hermès", "HERMES INTL"), ("AT&T", "AT&T Inc."), ("Meta Platforms (Class A)", "Meta Platforms, Inc."),
                     ("Anheuser-Busch InBev", "AB INBEV")):
            self.assertTrue(panels.same_company(a, (b, None)), a)
        for a, b in (("Alpha", "Beta Inc."), ("The Company", "Other Company")):
            self.assertFalse(panels.same_company(a, (b, None)), a)


if __name__ == "__main__":
    unittest.main()
