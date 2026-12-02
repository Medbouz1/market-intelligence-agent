"""Display model of the final edition (0.6): short blocks, clean texts, compact annexes. Fictitious data only."""
import copy
import unittest

from market_intelligence import view_final as vf
from market_intelligence.config import load_config
from market_intelligence.engine import build_report, config_for
from market_intelligence.fmt import NB
from market_intelligence.view import build_view

from tests.helpers import DEMO_V5, DEMO_V6, data_only

CFG = config_for("0.6", load_config())


def finished(snapshot, day=None):
    """The report as the CLI leaves it."""
    report = build_report(copy.deepcopy(snapshot))
    report.update(generated_at=(day or snapshot["edition"]["date"]) + "T08:16:10+01:00", code_version="0.1.0")
    return report


REPORT = finished(DEMO_V6)
VIEW = build_view(copy.deepcopy(REPORT))
BARE = build_view(finished(data_only()))


def part(view, number):
    return next(p["blocks"] for p in view["parts"] if p["number"] == number)


class TestTexts(unittest.TestCase):
    def test_quotations_the_fonts_cannot_draw_are_dropped(self):
        cases = (
            ("Le Nikkei gagne 1,2 % (« 日経平均は続伸 »), selon Nikkei.", "Le Nikkei gagne 1,2 %, selon Nikkei."),
            ("Le Nikkei gagne 1,2 % « 日経平均は続伸 ».", "Le Nikkei gagne 1,2 %."),
            ("Hausse de 1,2 % (citation en langue originale).", "Hausse de 1,2 %."),
            ("Selon l'agence : « 日経 » ; hausse de 1,2 %.", "Selon l'agence ; hausse de 1,2 %."),
            ("« 日経平均 »", ""),
            ("Rien à changer : « stable » (1,2 %).", "Rien à changer : « stable » (1,2 %)."))
        for text, expected in cases:
            self.assertEqual(vf.drop_foreign(text), expected, text)

    def test_clamp_cuts_at_a_word(self):
        self.assertEqual(vf.clamp("une phrase assez longue pour être coupée", 20), "une phrase assez…")
        self.assertEqual(vf.clamp("courte", 20), "courte")
        self.assertIsNone(vf.clamp(None, 20))

    def test_source_ids_become_organisations(self):
        report = copy.deepcopy(REPORT)
        sid = next(s["id"] for s in report["sources"] if s["id"].startswith("FIC-PMI"))
        report["macro"][0]["text"] = "EXEMPLE FICTIF : hausse, selon " + sid + "."
        report["risks"][0]["trigger"] = "EXEMPLE FICTIF : publication de FIC-PMI."
        clean = vf.clean(report)
        self.assertEqual(clean["macro"][0]["text"],
                         "EXEMPLE FICTIF : hausse, selon Institut fictif des directeurs d'achat.")
        self.assertEqual(clean["risks"][0]["trigger"],
                         "EXEMPLE FICTIF : publication de Institut fictif des directeurs d'achat.")
        self.assertIn(sid, report["macro"][0]["text"])                       # the report itself is left as it is

    def test_a_claim_left_empty_is_dropped(self):
        report = copy.deepcopy(REPORT)
        report["summary"][0]["text"] = "「日経平均は続伸」"
        report["headlines"][0]["title"] = "日銀の発表"
        clean = vf.clean(report)
        self.assertEqual(len(clean["summary"]), len(report["summary"]) - 1)
        self.assertEqual(len(clean["headlines"]), len(report["headlines"]) - 1)

    def test_short_months(self):
        self.assertEqual(vf._short_months("novembre 2026"), "nov. 2026")
        self.assertEqual(vf._short_note("décembre 2026, différé de 10 min"), "déc. 26, différé 10 min")

    def test_plural(self):
        self.assertEqual(vf._plural("1 hypothèse(s), chacune"), "1 hypothèse, chacune")
        self.assertEqual(vf._plural("3 hypothèse(s)"), "3 hypothèses")


class TestLayout(unittest.TestCase):
    def test_only_from_06_on(self):
        self.assertEqual(VIEW["layout"], "final")
        self.assertEqual(build_view(finished(DEMO_V5))["layout"], "standard")

    def test_blocks_in_order(self):
        self.assertEqual([p["blocks"] for p in VIEW["parts"]], [
            ["stamp", "diagnostic", "regime", "weather", "tile_rows", "morning", "key_event", "watchlist",
             "sectors_watch"],
            ["releases", "headlines", "macro", "upcoming"],
            ["summary", "curves", "markets_table", "rotation", "styles", "breadth", "movers", "technicals",
             "volatility",
             "correlations", "comovements", "readings"],
            ["scenarios", "cross_signal"],
            ["sectors", "opportunities", "registers"],
            ["agenda_rows", "earnings", "provenance_families", "sources", "collection", "limits", "production",
             "warning_groups"]])

    def test_stamp_of_another_day(self):
        view = build_view(finished(DEMO_V6, day="2026-12-04"))
        self.assertIn("rapport généré le 04/12 à 8h16", view["stamp"]["text"])
        self.assertNotIn("à 04/12", view["stamp"]["text"])
        self.assertIn("rapport généré à 8h16", VIEW["stamp"]["text"])


class TestDashboard(unittest.TestCase):
    def test_tiles_carry_their_sparkline_and_contract(self):
        tiles = {t["code"]: t for t in VIEW["tiles"]}
        self.assertEqual(len(tiles["S&P 500"]["spark"]), 60)
        self.assertEqual(tiles["Brent"]["label"], "Brent · févr. 27")
        self.assertTrue(all(t["changes_text"] is None for t in tiles.values()))
        self.assertIsNone(VIEW["tile_note"])

    def test_an_absent_market_has_no_sparkline(self):
        report = copy.deepcopy(REPORT)
        item = next(m for m in report["markets"] if m["instrument"] == "WTI")
        item.update(value=None, status="unavailable", change_value=None, asof=None, source_id=None,
                    notes="non collecté")
        tiles = {t["code"]: t for t in build_view(report)["tiles"]}
        self.assertIsNone(tiles["WTI"]["spark"])

    def test_morning_sources_once_and_short_details(self):
        self.assertEqual([x["label"] for x in VIEW["morning_links"]], ["Fournisseur de cotations fictif"])
        self.assertEqual(VIEW["morning"][0]["detail"], "1" + NB + "103,25 · déc. 26, différé 10 min")

    def test_substitute_is_said(self):
        self.assertIn("HYG", VIEW["regime"]["substitutes"])
        self.assertIn("non collecté", VIEW["regime"]["substitutes"])


class TestMacro(unittest.TestCase):
    def test_long_units_are_not_repeated(self):
        rows = {r["label"]: r for r in VIEW["releases"]}
        pmi = rows["Indice manufacturier des directeurs d'achat"]
        self.assertEqual((pmi["surprise"], pmi["delta"], pmi["unit_text"]),
                         ("−0,5", "+0,6", "en indice (50 = seuil)"))
        self.assertTrue(rows["Inflation (IPCH, estimation rapide)"]["surprise"].endswith("pt"))
        self.assertNotIn("calculé", str([(r["surprise"], r["delta"]) for r in VIEW["releases"]]))

    def test_one_short_note_per_release(self):
        self.assertEqual(len({n["label"] for n in VIEW["release_notes"]}), len(VIEW["release_notes"]))
        for n in VIEW["release_notes"]:
            self.assertLessEqual(len((n["reading"] or "") + (n["text"] or "")), 480)

    def test_upcoming_by_date_with_one_source(self):
        self.assertEqual([r["short_when"][:10].strip() for r in VIEW["upcoming"]],
                         ["jeu. 3/12", "ven. 4/12", "lun. 7/12", "jeu. 10/12"])
        self.assertTrue(all(len(r["links"]) <= 1 for r in VIEW["upcoming"]))
        self.assertIsNone(VIEW["upcoming"][2]["consensus"])

    def test_unknown_period_is_not_printed(self):
        report = copy.deepcopy(REPORT)
        next(r for r in report["analytics"]["releases"])["period"] = "non précisée"
        self.assertNotIn("non précisée", str(build_view(report)["releases"]))

    def test_sources_of_bare_releases_are_kept(self):
        self.assertIn("Office statistique fictif de la zone euro", [x["label"] for x in BARE["release_links"]])


class TestRisksAndSectors(unittest.TestCase):
    def test_at_most_six_short_fields(self):
        for risk in VIEW["scenarios"]:
            self.assertEqual(len(risk["scenarios"]), 3)
            for s in risk["scenarios"]:
                self.assertLessEqual(len(s["fields"]), 6)
                for (head, text) in s["fields"]:
                    self.assertLessEqual(len(text), dict(zip(vf.SCENARIO_HEADS, vf.SCENARIO_LIMITS))[head] + 1)

    def test_a_probability_comes_with_its_justification(self):
        for s in VIEW["scenarios"][0]["scenarios"]:
            self.assertIn("Justification", dict(s["fields"]))
        self.assertNotIn("Justification", dict(VIEW["scenarios"][1]["scenarios"][0]["fields"]))

    def test_at_most_six_sectors_of_five_lines(self):
        report = copy.deepcopy(REPORT)
        for key in ("sectors",):
            report[key] = report[key] + [dict(copy.deepcopy(report[key][0]), name="Secteur %d" % n) for n in range(3)]
            extra = report["analytics"]["sectors"]
            report["analytics"]["sectors"] = extra + [dict(copy.deepcopy(extra[0]), name="Secteur %d" % n)
                                                      for n in range(3)]
        view = build_view(report)
        self.assertEqual(len(view["sectors"]), 6)
        self.assertEqual(view["sectors_more"], ["Secteur 0", "Secteur 1", "Secteur 2"])
        self.assertTrue(all(len(s["lines"]) <= 5 for s in view["sectors"]))

    def test_market_hypotheses_name_instruments_by_their_label(self):
        self.assertEqual(VIEW["opportunities"]["items"][0]["reference"],
                         "niveau de Treasury 2 ans publié dans ce rapport.")

    def test_statistics_with_labels_and_signs(self):
        view = {"comovements": [{"statistics_text": "corrélation des variations quotidiennes sur n = 260 : r(UST 2Y / EUR/USD) = −0,38 ; "
                                                    "r(S&P 500 / Gold) = 0,20 ; r(UST 10Y / Gold) = 0,00"},
                                {"statistics_text": "historique insuffisant (n = 0)"}]}
        vf._statistics(view, CFG)
        self.assertEqual(view["comovements"][0]["statistics_text"],
                         "corrélation des variations (n = 260) : Treasury 2 ans / EUR/USD −0,38 ; S&P 500 / Or +0,20 ; Treasury 10 ans / Or 0,00")
        self.assertEqual(view["comovements"][1]["statistics_text"], "historique insuffisant (n = 0)")


class TestAnnexes(unittest.TestCase):
    def test_agenda_in_date_order_with_the_key_event(self):
        rows = VIEW["agenda_rows"]
        self.assertEqual([r["date"] for r in rows], sorted(r["date"] for r in rows))
        self.assertEqual([r["title"] for r in rows if r["key"]], ["Emploi américain de novembre (EXEMPLE FICTIF)"])
        self.assertIsNone(next(r for r in rows if r["title"].startswith("Discours"))["hour"])

    def test_agenda_hours_in_one_format(self):
        report = copy.deepcopy(REPORT)
        report["agenda"] = [dict(report["agenda"][0], date="2026-12-03", when=when, time_verified=True, title=when)
                            for when in ("16:00", "9:30", "8h15")]
        hours = [r["hour"] for r in build_view(report)["agenda_rows"] if r["date"] == "2026-12-03" and r["hour"]]
        self.assertEqual([h for h in hours if h in ("8h15", "9h30", "16h00")], ["8h15", "9h30", "16h00"])
        self.assertNotIn("16:00", hours)

    def test_one_line_per_source_family(self):
        rows = VIEW["provenance_families"]
        names = [r["source"]["label"] for r in rows]
        self.assertEqual(len(names), len(set(names)))
        quotes = next(r for r in rows if r["source"]["label"] == "Fournisseur de cotations fictif")
        self.assertIn("S&P 500, Nasdaq 100", quotes["instruments"])
        self.assertEqual((quotes["verification"], quotes["confidence"]), ("source unique (27)", "moyenne (27)"))
        self.assertTrue(quotes["computed"].startswith("Calculs : horizons, "))
        self.assertIn("rotation, styles, largeur", quotes["computed"])

    def test_a_family_that_only_feeds_calculations(self):
        report = copy.deepcopy(REPORT)
        new = dict(copy.deepcopy(report["sources"][0]), id="FIC-AUTRE-1", title="Autre fournisseur fictif - Panel",
                   origin="Autre fournisseur fictif")
        report["sources"].append(new)
        report["quant"]["meta"]["breadth"]["source_ids"] = ["FIC-AUTRE-1"]
        row = next(r for r in build_view(report)["provenance_families"]
                   if r["source"]["label"] == "Autre fournisseur fictif")
        self.assertEqual((row["instruments"], row["computed"], row["observed"]), ("", "Calculs : largeur.", None))

    def test_sources_grouped_with_ranges(self):
        report = copy.deepcopy(REPORT)
        base = next(s for s in report["sources"] if s["id"].startswith("FIC-COT-IDX"))
        report["sources"] += [dict(copy.deepcopy(base), id="FIC-COT-SERIE-%02d" % n) for n in range(20)]
        groups = {g["group"]: g["orgs"] for g in build_view(report)["source_groups"]}
        org = groups["Agrégateurs, pour recoupement"][0]
        self.assertEqual((org["count"], len(org["pages"])), (26, 2))
        self.assertEqual(org["pages"][1]["n"] - org["pages"][0]["n"], 25)     # one organisation, consecutive numbers

    def test_warnings_by_type_with_counts(self):
        groups = {g["text"]: g for g in VIEW["warning_groups"]}
        self.assertEqual(groups["Consensus non daté"]["count"], 3)
        self.assertIn("Taux de chômage (Zone euro)", groups["Consensus non daté"]["subjects"])
        text = "Source sans date de publication, contrôle point-in-time impossible"
        self.assertEqual(groups[text]["subjects"], ["Réserve fédérale fictive"])
        self.assertEqual(VIEW["warning_groups"], sorted(VIEW["warning_groups"], key=lambda g: -g["count"]))

    def test_kinds_of_sources_in_french(self):
        report = copy.deepcopy(REPORT)
        sid = next(s["id"] for s in report["sources"] if s["id"].startswith("FIC-PMI"))
        report["quality_warnings"] = ["Publication US-PMI-2026-11 : valeur réalisée non officielle (source " + sid
                                      + ", type aggregator)"]
        self.assertIn("type agrégateur", vf.warning_groups(report, CFG)[0]["text"])

    def test_instruments_not_collected_with_their_cause(self):
        line = next(line for line in VIEW["limits"] if line.startswith("Non collectés"))
        self.assertEqual(line, "Non collectés : CSI 300 (aucune observation dans la collecte) ; Crédit IG US (écart), "
                               "Crédit HY US (écart) (donnée sous licence, licence non prise).")
        self.assertEqual(sum(line.startswith(("Non collectés", "Indisponibles")) for line in VIEW["limits"]), 1)

    def test_critical_sources_by_name_or_counted(self):
        sources = {s["id"]: s for s in REPORT["sources"]}
        sid = next(s for s in sources if s.startswith("FIC-PMI"))
        for items, expected in (("FIC-ENERGIE", "(1)"), (sid, "(Institut fictif des directeurs d'achat)"),
                                ("Eurostat", "(Eurostat)"),
                                ("Eurostat, bank_of_england, FIC-X", "(Eurostat et 2 autres)")):
            self.assertEqual(vf._critical_sources("Source critique indisponible : sources critiques (" + items + ").",
                                                  sources),
                             "Source critique indisponible : sources critiques " + expected + ".")

    def test_absent_ledger_and_calculations_are_limits(self):
        self.assertIn("Suivi des anticipations : registre non fourni pour cette génération.", VIEW["limits"])
        report = copy.deepcopy(REPORT)
        report["quant"]["breadth"] = None
        report["quant"]["meta"]["breadth"] = {"source_ids": [], "note": "panel absent"}
        self.assertIn("Calculs absents : largeur (panel absent).", build_view(report)["limits"])

    def test_failed_sites_are_capped(self):
        report = copy.deepcopy(REPORT)
        report["edition"]["collection"]["log"] += [
            {"url": "https://site%02d.example.org/x" % n, "at": "2026-12-03T08:01:00+01:00", "status": "failed"}
            for n in range(20)]
        group = next(g for g in build_view(report)["collection"]["failure_groups"] if g["status"] == "échec")
        self.assertEqual((group["count"], len(group["sites"])), (21, vf.MAX_SITES))
        self.assertTrue(group["sites"][-1].endswith(" et 13 autres"), group["sites"][-1])

    def test_collection_on_one_line(self):
        self.assertEqual(VIEW["collection"]["line"], "38 pages ouvertes sur 120 prévues · consultée : 32")
        self.assertNotIn("pages ouvertes", VIEW["calendar_line"])


class TestDataOnly(unittest.TestCase):
    """No AI text: data and calculations, deliberate and short."""

    def test_parts_without_content_are_named_not_shown(self):
        self.assertEqual([p["number"] for p in BARE["parts"] if p["blocks"]], [1, 2, 3, 6])
        self.assertTrue(BARE["degraded"]["line"].endswith("Parties 4 et 5 non publiées."))
        self.assertIn("registers", part(BARE, 6))
        self.assertEqual(part(BARE, 6).index("registers") + 1, part(BARE, 6).index("limits"))

    def test_calculated_blocks_are_all_there(self):
        self.assertEqual(part(BARE, 3), ["curves", "markets_table", "rotation", "styles", "breadth", "movers",
                                         "technicals",
                                         "volatility", "correlations", "comovements"])

    def test_complete_edition_keeps_part_5(self):
        self.assertIn("registers", part(VIEW, 5))
        self.assertIsNone(VIEW["degraded"])


if __name__ == "__main__":
    unittest.main()
