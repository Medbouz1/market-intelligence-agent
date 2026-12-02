import copy
import unittest

from market_intelligence.engine import MARKETS, build_report
from market_intelligence.view import build_view

from tests.helpers import DEMO, strip_v02

NB, M = " ", "−"
R = build_report(DEMO)
OLD = build_report(strip_v02(DEMO))


def tile(view, code):
    return next(t for t in view["tiles"] if t["code"] == code)


class TestView(unittest.TestCase):
    def test_header(self):
        v = build_view(R)
        self.assertEqual(v["version"], "0.2")
        self.assertTrue(v["synthetic"])
        self.assertEqual((v["date_iso"], v["time_hm"]), ("2026-11-16", "08:00"))
        self.assertEqual(v["title_date"], "Lundi 16 novembre 2026")
        self.assertEqual(v["edition_hour"], "8h00")

    def test_period_and_produced_text(self):
        v = build_view(R)
        self.assertEqual(v["period_text"], "Période couverte : depuis l'édition du vendredi 13 novembre (8h00)")
        self.assertEqual(v["produced_text"], "Recherche terminée à 8h20")
        old = copy.deepcopy(R)
        del old["edition"]["period_start"], old["edition"]["produced_at"]
        self.assertIsNone(build_view(old)["period_text"])
        self.assertIsNone(build_view(old)["produced_text"])

    def test_weather_states(self):
        w = {x["name"]: x for x in build_view(R)["weather"]}
        self.assertEqual(list(w), ["Actions US", "Actions Europe", "Taux US", "Taux allemands",
                                   "Euro/dollar", "Or", "Pétrole"])
        self.assertEqual(w["Taux US"]["direction"], 1)            # moyenne (+5, −1) = +2 pb
        self.assertEqual(w["Taux US"]["main"], "Hausse")
        self.assertEqual({x["detail"] for x in w.values()}, {""})   # chiffres : dans les tuiles juste dessous
        self.assertEqual(w["Actions Europe"]["main"], "Stable")
        self.assertEqual(w["Actions Europe"]["direction"], 0)
        self.assertEqual(w["Taux allemands"]["main"], "Baisse")
        self.assertEqual(w["Or"]["main"], "Indisponible")
        self.assertIsNone(w["Or"]["direction"])
        self.assertEqual(w["Pétrole"]["main"], "Baisse")          # WTI indisponible, Brent seul

    def test_weather_empty_for_v01(self):
        self.assertEqual(build_view(OLD)["weather"], [])

    def test_tiles_in_market_order(self):
        v = build_view(R)
        self.assertEqual([t["code"] for t in v["tiles"]], list(MARKETS))
        sp = tile(v, "S&P 500")
        self.assertEqual(sp["value_text"], "1" + NB + "000,00")
        self.assertEqual(sp["change_text"], "+0,65" + NB + "%")
        self.assertEqual(sp["abs_text"], "+6,46" + NB + "pts")
        self.assertEqual(sp["direction"], 1)
        self.assertEqual(sp["source"], {"id": "DEMO-AGG", "org": "Agrégateur fictif", "label": "Agrégateur fictif",
                                        "url": "https://example.org/quotes"})
        ust = tile(v, "UST 2Y")
        self.assertEqual((ust["label"], ust["value_text"], ust["unit"]), ("Treasury 2 ans", "3,00", "%"))
        self.assertEqual(tile(v, "EUR/USD")["abs_text"], M + "0,0064")
        self.assertEqual(tile(v, "CAC 40")["direction"], 0)
        self.assertIn("2" + NB + "010" + NB + "$", tile(v, "Gold")["notes"])

    def test_v01_tile_uses_free_text_change(self):
        sp = tile(build_view(OLD), "S&P 500")
        self.assertIsNone(sp["direction"])
        self.assertEqual(sp["change_text"], "+0,65" + NB + "%")
        self.assertEqual(sp["abs_text"], "")

    def test_unavailable_tile(self):
        wti = tile(build_view(R), "WTI")
        self.assertEqual((wti["value_text"], wti["status_text"]), ("Indisponible", "Non vérifié"))
        self.assertIsNone(wti["direction"])
        self.assertIsNone(wti["source"])

    def test_tile_status_label_and_derived(self):
        v = build_view(R)
        self.assertEqual(tile(v, "EUR/USD")["status_text"], "Fixing BCE 13/11")
        self.assertEqual(tile(v, "S&P 500")["status_text"], "Clôture 13/11")
        self.assertEqual(tile(v, "UST 2Y")["status_text"], "Référence 13/11")

    def test_morning(self):
        v = build_view(R)
        first = v["morning"][0]
        self.assertEqual(first["name"], "Nikkei 225")
        self.assertEqual(first["main"], "+1,50" + NB + "%")
        self.assertEqual(first["detail"], "38" + NB + "000 · Tokyo, en séance")
        self.assertEqual([m["direction"] for m in v["morning"]], [1, 0, -1])
        self.assertEqual(v["morning_links"], [{"id": "DEMO-AGG", "org": "Agrégateur fictif", "label": "Agrégateur fictif",
                                               "url": "https://example.org/quotes"}])
        r = copy.deepcopy(R)
        r["morning"][1]["change_value"] = None
        item = build_view(r)["morning"][1]
        self.assertEqual((item["main"], item["detail"], item["direction"]), ("2" + NB + "500", "Séoul, en séance", None))

    def test_key_event_today_and_next(self):
        ke = build_view(R)["key_event"]
        self.assertEqual(ke["heading"], "Le rendez-vous clé du jour")
        self.assertEqual(ke["when"], "aujourd'hui · heure à vérifier")
        self.assertEqual(ke["title"], "Inflation fictive de la zone euro (EXEMPLE)")
        self.assertEqual(ke["links"], [{"id": "DEMO-CAL", "org": "Calendrier fictif", "label": "Calendrier fictif",
                                        "url": "https://example.org/calendar"}])
        r = copy.deepcopy(R)
        r["key_event"]["event_index"] = 1
        ke = build_view(r)["key_event"]
        self.assertEqual(ke["heading"], "Le prochain rendez-vous clé")
        self.assertEqual(ke["when"], "mercredi 18 novembre · 14h30 (heure de Paris)")
        r["events"][1]["date"] = "2026-11-17"
        self.assertTrue(build_view(r)["key_event"]["when"].startswith("demain · "))
        self.assertIsNone(build_view(OLD)["key_event"])

    def test_watchlist(self):
        v = build_view(R)
        self.assertEqual([w["direction"] for w in v["watchlist"]], [1, -1, 0])
        self.assertEqual(v["watchlist"][0]["move"], "+4,2" + NB + "% vendredi")
        self.assertEqual([x["org"] for x in v["watch_links"]], ["Agence fictive", "Banque centrale fictive"])

    def test_summary_groups_by_theme(self):
        blocks = build_view(R)["summary"]
        self.assertEqual([b["kind"] for b in blocks], ["fact", "fact", "interpretation", "hypothesis"])
        self.assertEqual([b["theme"] for b in blocks], ["Actions", "Taux", None, None])
        self.assertIn("le S&P 500 et le Nasdaq 100 ont progressé", blocks[0]["text"])
        self.assertIn("le CAC 40 a fini quasi stable", blocks[0]["text"])
        self.assertEqual(blocks[3]["links"], [])

    def test_v01_summary_keeps_each_fact(self):
        old = copy.deepcopy(OLD)
        for item in old["summary"]:
            item.pop("theme", None)
        self.assertEqual(len(build_view(old)["summary"]), 5)

    def test_macro_sections_order(self):
        macro = build_view(R)["macro"]
        self.assertEqual([s["title"] for s in macro], ["États-Unis", "Zone euro", "Autres faits"])
        self.assertEqual([b["kind"] for b in macro[1]["blocks"]], ["fact", "hypothesis"])
        old = copy.deepcopy(R)
        for item in old["macro"]:
            item.pop("section", None)
        self.assertEqual([s["title"] for s in build_view(old)["macro"]], [None])

    def test_links_dedup_by_source_id(self):
        first = build_view(R)["summary"][0]
        self.assertEqual([x["org"] for x in first["links"]], ["Agrégateur fictif", "Agence fictive"])
        r = copy.deepcopy(R)
        next(s for s in r["sources"] if s["id"] == "DEMO-AGG")["title"] = ""
        self.assertEqual(build_view(r)["summary"][0]["links"][0]["org"], "DEMO-AGG")
        # audit R-03: two pages of one organisation are both kept, numbered, never merged
        r = copy.deepcopy(R)
        next(s for s in r["sources"] if s["id"] == "DEMO-PRESS")["title"] = "Agrégateur fictif - Autre page"
        links = build_view(r)["summary"][0]["links"]
        self.assertEqual([x["id"] for x in links], ["DEMO-AGG", "DEMO-PRESS"])
        self.assertEqual([x["label"] for x in links], ["Agrégateur fictif (1)", "Agrégateur fictif (2)"])
        self.assertEqual(len({x["url"] for x in links}), 2)

    def test_bars(self):
        v = build_view(R)
        self.assertEqual([b[0] for b in v["bars_pct"]],
                         ["Nasdaq 100", "S&P 500", "Euro Stoxx 50", "CAC 40", "Brent", "EUR/USD"])
        self.assertEqual([b[2] for b in v["bars_pct"]], [1, 1, 0, 0, -1, -1])
        self.assertEqual(v["bars_pb"], [("Treasury 2 ans", 5, 1), ("Treasury 10 ans", -1, 0),
                                        ("Bund 2 ans", -1, 0), ("Bund 10 ans", -3, -1)])
        self.assertEqual((build_view(OLD)["bars_pct"], build_view(OLD)["bars_pb"]), ([], []))

    def test_notes_risks_cross_signal(self):
        v = build_view(R)
        self.assertEqual([n[0] for n in v["notes"]], ["Or"])
        self.assertEqual(set(v["risks"][0]), {"title", "trigger", "downside", "upside", "invalidation"})
        self.assertTrue(v["cross_signal"].startswith("EXEMPLE"))
        self.assertIsNone(build_view(OLD)["risks"][0]["trigger"])
        self.assertIsNone(build_view(OLD)["cross_signal"])

    def test_timeline(self):
        tl = build_view(R)["timeline"]
        self.assertEqual(len(tl["days"]), 9)
        self.assertTrue(tl["days"][0]["today"])
        self.assertEqual(tl["days"][5]["label"], "sam. 21")
        self.assertTrue(tl["days"][5]["weekend"] and tl["days"][6]["weekend"])
        self.assertFalse(tl["days"][4]["weekend"])
        key = [i for i in tl["items"] if i["key"]]
        self.assertEqual(len(key), 1)
        self.assertEqual(key[0]["day"], 0)
        by_title = {i["title"]: i for i in tl["items"]}
        self.assertEqual(by_title["Ventes au détail fictives aux États-Unis (EXEMPLE)"]["sub"], "14h30")
        self.assertEqual(by_title["Production industrielle fictive (EXEMPLE)"]["sub"], "heure à vérifier")
        self.assertEqual(by_title["Production industrielle fictive (EXEMPLE)"]["day"], 1)
        self.assertEqual(tl["outside"], ["Indice fictif des directeurs d'achat (EXEMPLE) (01/12)"])

    def test_timeline_none_without_dates(self):
        r = copy.deepcopy(OLD)
        for e in r["events"]:
            e["asof"] = None
        self.assertIsNone(build_view(r)["timeline"])

    def test_events(self):
        events = build_view(R)["events"]
        self.assertEqual([(e["day"], e["month"]) for e in events], [("16", "NOV."), ("18", "NOV."), ("20", "NOV.")])
        self.assertEqual(events[1]["when"], "14h30 (heure de Paris)")
        self.assertTrue(events[1]["verified"])
        self.assertIsNone(events[0]["when"])

    def test_sources_groups(self):
        groups = build_view(R)["sources"]
        self.assertEqual([g["group"] for g in groups],
                         ["Sources officielles", "Presse et agences", "Agrégateurs, pour recoupement",
                          "Calendriers", "Autres sources"])
        self.assertEqual(groups[-1]["items"][0]["org"], "Démo")
        r = copy.deepcopy(R)
        r["sources"] = [s for s in r["sources"] if s.get("kind") != "calendar"]
        self.assertNotIn("Calendriers", [g["group"] for g in build_view(r)["sources"]])

    def test_text_is_not_escaped(self):
        press = build_view(R)["sources"][1]["items"][0]
        self.assertEqual(press["title"], "S&P 500 et taux : dépêche de démonstration")
        self.assertEqual(press["url"], "https://example.org/press?id=1&lang=fr")

    def test_portfolio_and_warnings(self):
        v = build_view(R)
        self.assertEqual(v["portfolio"]["status"], "inaccessible")
        self.assertEqual(v["warnings"], [])

    def test_times_converted_to_paris(self):
        r = copy.deepcopy(R)
        r["edition"]["asof"] = "2026-11-16T07:00:00Z"
        v = build_view(r)
        self.assertEqual((v["date_iso"], v["time_hm"]), ("2026-11-16", "08:00"))


class TestReviewFixes(unittest.TestCase):
    def test_direction_follows_displayed_value(self):
        r = copy.deepcopy(R)
        next(m for m in r["markets"] if m["instrument"] == "UST 10Y")["change_value"] = -1.6
        next(m for m in r["markets"] if m["instrument"] == "S&P 500")["change_value"] = 0.249
        v = build_view(r)
        self.assertEqual((tile(v, "UST 10Y")["change_text"], tile(v, "UST 10Y")["direction"]), (M + "2" + NB + "pb", -1))
        self.assertEqual((tile(v, "S&P 500")["change_text"], tile(v, "S&P 500")["direction"]), ("+0,25" + NB + "%", 1))
        r = copy.deepcopy(R)
        next(m for m in r["markets"] if m["instrument"] == "Bund 2Y")["change_value"] = -1.5
        next(m for m in r["markets"] if m["instrument"] == "Bund 10Y")["change_value"] = -2.4
        w = {x["name"]: x for x in build_view(r)["weather"]}
        self.assertEqual(w["Taux allemands"]["main"], "Baisse")

    def test_v01_quirks_still_render(self):
        old = copy.deepcopy(OLD)
        old["events"][0]["asof"] = "à confirmer"
        old["markets"].append({"instrument": "Stoxx 600", "value": 500, "unit": "points", "change": "+0,1 %",
                               "status": "close", "asof": "2026-11-13T17:35:00+01:00", "source_id": "DEMO-AGG"})
        v = build_view(old)
        self.assertEqual(len(v["tiles"]), 12)
        self.assertEqual(v["events"][0]["day"], "")


if __name__ == "__main__":
    unittest.main()
