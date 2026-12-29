"""Six-part presentation model (ARCHITECTURE_CIBLE §4) and its text edition, on fictitious data only."""
import copy
import os
import re
import unittest
from datetime import date, timedelta
from unittest import mock

from market_intelligence import config, view as view_module
from market_intelligence.config import instrument_spec, load_config, reset_cache
from market_intelligence.crossasset import COMOVEMENT_NOTE, REGIME_NOTE
from market_intelligence.engine import MARKETS, build_report
from market_intelligence.fmt import NB, hour_text, number, to_paris
from market_intelligence.markdown import render_markdown
from market_intelligence.portfolio_intel import REGISTERS
from market_intelligence.scenarios import NO_PROBABILITY_NOTE
from market_intelligence.sectors import OPPORTUNITY_LABEL
from market_intelligence.view import PART_TITLES, build_view

from tests.helpers import DEMO, DEMO_V3, DEMO_V3_FULL, strip_v02

M = "−"
_ENV = mock.patch.dict(os.environ)


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def full_report(**extra):
    """The complete 0.3 demo as the CLI leaves it: generation time and code version set."""
    report = build_report(copy.deepcopy(DEMO_V3_FULL))
    report.update({"generated_at": "2026-12-01T08:27:10+01:00", "code_version": "0.1.0"}, **extra)
    return report


FULL = full_report()
V = build_view(FULL)
V02 = build_view(build_report(DEMO))
V01 = build_view(build_report(strip_v02(DEMO)))


def tile(view, code):
    return next(t for row in view["tile_rows"] for t in row["tiles"] if t["code"] == code)


def ext(view, code):
    return next(r for group in view["markets_ext"] for r in group["rows"] if r["code"] == code)


def blocks(view):
    return [part["blocks"] for part in view["parts"]]


def business_rows(closes, unit, end):
    """History rows (shape of history.load) on the business days ending on ``end``."""
    days, day = [], end
    while len(days) < len(closes):
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return [{"date": d.isoformat(), "close": c, "high": None, "low": None, "volume": None, "unit": unit,
             "data_type": None, "contract": None, "source": None, "origin": "user_csv", "collected_at": None,
             "break": None} for d, c in zip(reversed(days), closes)]


class TestParts(unittest.TestCase):
    def test_six_parts_in_order(self):
        self.assertEqual(list(PART_TITLES), ["Tableau de bord", "Intelligence macroéconomique",
                                             "Analyse cross-asset", "Risques et scénarios",
                                             "Secteurs, valeurs et portefeuille", "Agenda, sources et limites"])
        for view in (V, V02, V01):
            self.assertEqual([(p["number"], p["title"]) for p in view["parts"]],
                             list(enumerate(PART_TITLES, 1)))

    def test_blocks_of_the_full_demo(self):
        self.assertEqual(blocks(V), [
            ["stamp", "diagnostic", "regime", "weather", "tile_rows", "morning", "key_event", "watchlist",
             "sectors_watch"],
            ["releases", "macro", "upcoming"],
            ["summary", "bars", "markets_ext", "coverage", "derived", "alignment", "comovements", "readings",
             "technicals"],
            ["scenarios", "cross_signal", "learning"],
            ["sectors", "opportunities", "registers", "portfolio"],
            ["timeline", "events", "provenance", "sources", "collection", "limits", "calendar", "warnings"]])

    def test_older_editions_omit_absent_blocks(self):
        self.assertEqual(blocks(V02), [
            ["stamp", "diagnostic", "weather", "tile_rows", "morning", "key_event", "watchlist"],
            ["macro"], ["summary", "bars"], ["scenarios", "cross_signal"], ["registers", "portfolio"],
            ["timeline", "events", "provenance", "sources", "limits", "calendar"]])
        self.assertEqual(blocks(V01), [
            ["stamp", "tile_rows"], ["macro"], ["summary"], ["scenarios"], ["registers", "portfolio"],
            ["timeline", "events", "provenance", "sources", "limits", "calendar"]])

    def test_every_block_names_present_data(self):
        for view in (V, V02, V01):
            for part in view["parts"]:
                for name in part["blocks"]:
                    data = (view["bars_pct"] or view["bars_pb"]) if name == "bars" else view[name]
                    self.assertTrue(data, name)

    def test_v03_blocks_are_none_before_0_3(self):
        for key in ("regime", "sectors_watch", "markets_ext", "coverage", "derived", "alignment",
                    "comovements", "technicals", "learning", "opportunities", "exposures", "collection"):
            self.assertFalse(V01[key], key)
            self.assertFalse(V02[key], key)

    def test_existing_keys_are_kept(self):
        for key in ("version", "synthetic", "date_iso", "time_hm", "title_date", "edition_hour", "period_text",
                    "produced_text", "diagnostic", "weather", "tiles", "morning", "morning_links", "key_event",
                    "watchlist", "watch_links", "summary", "macro", "bars_pct", "bars_pb", "notes", "risks",
                    "cross_signal", "timeline", "events", "sources", "portfolio", "warnings"):
            self.assertIn(key, V)
        self.assertEqual([t["code"] for t in V["tiles"]], list(MARKETS))


class TestStamp(unittest.TestCase):
    def test_collection_and_generation(self):
        self.assertEqual(V["stamp"]["text"], "Données arrêtées à 8h00 · collecte 8h14–8h25 · rapport généré à 8h27")
        self.assertIsNone(V["stamp"]["produced"])

    def test_without_generation_time(self):
        view = build_view(build_report(copy.deepcopy(DEMO_V3_FULL)))
        self.assertEqual(view["stamp"]["text"], "Données arrêtées à 8h00 · collecte 8h14–8h25")

    def test_without_collection(self):
        self.assertEqual(V02["stamp"], {"text": "Données arrêtées à 8h00", "produced": "Recherche terminée à 8h20"})
        old = build_report(strip_v02(DEMO))
        del old["edition"]["produced_at"]
        self.assertEqual(build_view(old)["stamp"], {"text": "Données arrêtées à 8h00", "produced": None})

    def test_research_end_is_the_collection_end(self):
        """Without a start, the research end shown is collection.ended_at, not produced_at (text and PDF)."""
        report = full_report()
        del report["edition"]["collection"]["started_at"]
        end = to_paris(report["edition"]["collection"]["ended_at"])
        self.assertNotEqual(end, to_paris(report["edition"]["produced_at"]))
        view = build_view(report)
        self.assertEqual(view["stamp"]["produced"], "Recherche terminée à " + hour_text(end))
        self.assertEqual(view["produced_text"], "Recherche terminée à " + hour_text(end))
        self.assertIn("Recherche terminée à " + hour_text(end), render_markdown(report))

    def test_research_end_falls_back_to_produced_at(self):
        report = full_report()
        del report["edition"]["collection"]
        produced = to_paris(report["edition"]["produced_at"])
        self.assertEqual(build_view(report)["stamp"]["produced"], "Recherche terminée à " + hour_text(produced))

    def test_another_day_is_dated(self):
        report = full_report(generated_at="2026-12-02T07:05:00+01:00")
        self.assertTrue(build_view(report)["stamp"]["text"].endswith("rapport généré à 02/12 7h05"))


class TestDashboard(unittest.TestCase):
    def test_regime_with_its_inputs_and_note(self):
        regime = V["regime"]
        self.assertEqual(regime["label"], "Appétit pour le risque")
        self.assertEqual(regime["note"], REGIME_NOTE)
        self.assertIn("non prédictive", regime["note"])
        self.assertEqual([(i["label"], i["direction"]) for i in regime["inputs"]], [
            ("S&P 500", 1), ("Nasdaq 100", 1), ("VIX", -1), ("Crédit HY US (écart)", -1), ("Or", -1),
            ("Treasury 10 ans", 1)])
        self.assertEqual(regime["inputs"][2]["word"], "en baisse")
        self.assertFalse(re.search(r"\d", " ".join(i["word"] for i in regime["inputs"])))

    def test_three_titled_rows_of_tiles(self):
        rows = V["tile_rows"]
        self.assertEqual([r["title"] for r in rows], ["Actions", "Taux", "Change et matières premières"])
        self.assertEqual([t["code"] for r in rows for t in r["tiles"]], list(MARKETS))
        self.assertEqual([t["code"] for t in rows[1]["tiles"]], ["UST 2Y", "UST 10Y", "Bund 2Y", "Bund 10Y"])
        self.assertEqual([t["code"] for t in rows[2]["tiles"]], ["EUR/USD", "Gold", "Brent", "WTI"])

    def test_tile_time_class_and_confidence(self):
        sp = tile(V, "S&P 500")
        self.assertEqual((sp["observed_text"], sp["precision_text"]), ("30/11 22h00", "heure conventionnelle"))
        self.assertEqual((sp["data_class"], sp["confidence"], sp["computed"]), ("agence", "élevée", False))
        self.assertEqual(sp["changes_text"], "1 sem. +1,80" + NB + "% · 1 mois +3,10" + NB + "%")
        gold = tile(V, "Gold")
        self.assertEqual((gold["observed_text"], gold["precision_text"]), ("01/12 7h30", "heure exacte"))
        self.assertEqual((gold["data_class"], gold["confidence"]), ("agrégateur", "faible"))
        self.assertEqual(gold["confidence_reasons"], ["sources contradictoires (écart documenté)"])
        self.assertTrue(tile(V, "Euro Stoxx 50")["computed"])
        self.assertEqual(tile(V, "Brent")["status_text"], "Règlement 30/11")

    def test_unavailable_tile_has_no_quality(self):
        wti = tile(V, "WTI")
        self.assertEqual(wti["value_text"], "Indisponible")
        self.assertEqual((wti["observed_text"], wti["confidence"], wti["data_class"]), (None, None, None))

    def test_older_tiles_keep_their_time(self):
        sp = tile(V02, "S&P 500")
        self.assertEqual((sp["observed_text"], sp["precision_text"]), ("13/11 22h00", None))
        self.assertEqual((sp["data_class"], sp["confidence"], sp["changes_text"]), (None, None, None))

    def test_sectors_to_watch_names_and_nature_only(self):
        self.assertEqual(V["sectors_watch"], [
            {"name": "Semi-conducteurs", "nature_label": "Structurel"},
            {"name": "Énergie", "nature_label": "Conjoncturel"},
            {"name": "Banques et services financiers", "nature_label": "Conjoncturel"},
            {"name": "Défense", "nature_label": "Indéterminé"}])


class TestMacro(unittest.TestCase):
    def test_published_releases(self):
        rows = V["releases"]
        self.assertEqual([r["id"] for r in rows], ["EZ-HICP-FLASH-2026-11", "US-PMI-MANUF-2026-11",
                                                   "DE-RETAIL-2026-10"])
        hicp = rows[0]
        self.assertEqual((hicp["label"], hicp["zone"], hicp["period_text"], hicp["unit_text"]),
                         ("Inflation (IPCH, estimation rapide)", "Zone euro", "novembre 2026", "en %"))
        self.assertEqual((hicp["actual"], hicp["consensus"], hicp["previous"]), ("2,3", "2,2 (2,1–2,3)", "2,1"))
        self.assertEqual((hicp["surprise"], hicp["delta"]),
                         ("+0,1" + NB + "pt (calculé)", "+0,2" + NB + "pt (calculé)"))
        self.assertEqual((hicp["reading"]["label"], hicp["reading"]["kind"]), ("Lecture attribuée", "interpretation"))
        pmi = rows[1]
        self.assertEqual(pmi["previous"], "48,2, révisé 48,4")
        self.assertEqual((pmi["surprise"], pmi["delta"]),
                         (M + "0,5" + NB + "pts (calculé)", "+0,6" + NB + "pts (calculé)"))
        self.assertEqual([x["id"] for x in hicp["links"]], ["OFF-STAT-EZ", "PRESS-BETA", "PRESS-JOURNAL", "RELAIS-1"])
        self.assertTrue(any(d.startswith("Réaction (11h00-11h30) : ") for d in hicp["details"]))

    def test_upcoming_releases_with_consensus(self):
        rows = V["upcoming"]
        self.assertEqual([r["id"] for r in rows], ["US-NFP-2026-11", "US-CPI-2026-11", "EZ-PMI-SERV-2026-11"])
        self.assertEqual(rows[0]["when_text"], "vendredi 4 décembre, 14h30")
        self.assertEqual(rows[0]["consensus_line"], "consensus : 160 (110–210) ; précédent : 150")
        self.assertEqual(rows[1]["consensus_line"], "consensus non disponible ; précédent : 2,8")

    def test_macro_groups_kept(self):
        self.assertEqual([g["title"] for g in V["macro"]], ["Zone euro", "États-Unis", "Allemagne"])


class TestCrossAsset(unittest.TestCase):
    def test_extended_markets_by_asset_class(self):
        groups = V["markets_ext"]
        self.assertEqual([g["title"] for g in groups],
                         ["Actions", "Taux", "Devises", "Matières premières", "Volatilité", "Crédit"])
        self.assertEqual([r["code"] for r in groups[0]["rows"]], ["DAX", "Nikkei 225", "Kospi"])
        dxy = ext(V, "DXY")
        self.assertEqual((dxy["label"], dxy["value_text"], dxy["change_text"], dxy["direction"]),
                         ("Dollar index (DXY)", "100,20", "+0,30" + NB + "%", 1))
        self.assertEqual((dxy["type_text"], dxy["observed_text"], dxy["confidence"]), ("Clôture", "30/11 23h00", "moyenne"))
        hy = ext(V, "US HY OAS")
        self.assertEqual((hy["value_text"], hy["change_text"]), ("320" + NB + "pb", M + "6" + NB + "pb"))
        self.assertEqual((hy["observed_text"], hy["precision_text"], hy["data_class"]), ("30/11", "date seule", "estimée"))
        self.assertEqual(ext(V, "Copper")["type_text"], "Dernier cours du contrat, échéance mars 2027 (Bourse à terme fictive)")
        ig = ext(V, "US IG OAS")
        self.assertEqual((ig["value_text"], ig["change_text"], ig["confidence"]), ("Indisponible", "", None))

    def test_coverage_line(self):
        cov = V["coverage"]
        self.assertEqual(cov["collected"], 10)
        self.assertEqual(cov["missing"], ["Dow Jones", "Russell 2000", "Hang Seng", "CSI 300", "Kospi", "Argent",
                                          "Gaz européen (TTF)", "Aluminium", "Blé (Chicago)",
                                          "MOVE (volatilité des Treasuries)", "Crédit IG US (écart)"])
        self.assertIn("non collectés : Dow Jones", cov["text"])

    def test_derived_spreads_say_computed(self):
        first = V["derived"][0]
        self.assertEqual((first["label"], first["value_text"]), ("Pente US 2-10 ans", "17" + NB + "pb"))
        self.assertEqual(first["text"], "calculé : Treasury 10 ans " + M + " Treasury 2 ans")
        self.assertEqual(first["gap_text"], "écart d'heures : 0" + NB + "h")
        us_de = next(d for d in V["derived"] if d["label"].startswith("Écart de taux 2 ans"))
        self.assertEqual(us_de["gap_text"], "écart d'heures : 5" + NB + "h")

    def test_alignment(self):
        a = V["alignment"]
        self.assertFalse(a["aligned"])
        self.assertIn("17,5" + NB + "h", a["text"])
        self.assertIn("EUR/USD", a["text"])
        self.assertIn("6" + NB + "h", a["note"])

    def test_comovements(self):
        first = V["comovements"][0]
        self.assertEqual(first["name"], "Révision monétaire restrictive")
        self.assertEqual(first["expected_text"], "Treasury 2 ans en hausse, EUR/USD en baisse, Or en baisse")
        self.assertEqual((first["match_text"], first["concomitance_text"]),
                         ("oui", "non (17,25" + NB + "h d'écart)"))
        self.assertEqual(first["statistics_text"], "historique insuffisant (n = 0)")
        self.assertEqual(first["note"], COMOVEMENT_NOTE)
        self.assertEqual(len(first["alternatives"]), 3)

    def test_readings(self):
        readings = V["readings"]
        self.assertEqual([r["label"] for r in readings], ["Corrélation observée", "Lecture attribuée", "Hypothèse"])
        self.assertEqual(len(readings[2]["alternatives"]), 2)
        self.assertEqual([x["id"] for x in readings[1]["links"]], ["RELAIS-2"])
        written = {"kind": "hypothesis", "text": "x", "alternatives": ["Flux de fin de mois.", "primes de terme"]}
        self.assertEqual(view_module._readings({"cross_asset": {"readings": [written]}}, {})[0]["alternatives"],
                         ["Flux de fin de mois", "primes de terme"], "the line adds its own full stop")

    def test_technicals_one_line_without_history(self):
        self.assertEqual(V["technicals"]["rows"], [])
        self.assertIn("historique insuffisant", V["technicals"]["message"])

    def test_technicals_table_with_history(self):
        closes = [round(3.0 + 0.01 * ((i * 7) % 5 - 2), 4) for i in range(60)]
        history = {"UST 2Y": business_rows(closes, "%", date(2026, 11, 30))}
        view = build_view(build_report(copy.deepcopy(DEMO_V3_FULL), history=history))
        row = view["technicals"]["rows"][0]
        self.assertIsNone(view["technicals"]["message"])
        self.assertEqual((row["code"], row["label"], row["n"]), ("UST 2Y", "Treasury 2 ans", 60))
        self.assertIn("MM20 : ", row["trend"])
        self.assertIsNotNone(row["rsi"])
        self.assertTrue(any("MM200" in m for m in row["missing"]))


class TestRisks(unittest.TestCase):
    def test_three_paths_with_probabilities(self):
        first = V["scenarios"][0]
        self.assertFalse(first["legacy"])
        self.assertEqual([s["label"] for s in first["scenarios"]],
                         ["Scénario central", "Scénario favorable", "Scénario défavorable"])
        self.assertEqual([s["probability_text"] for s in first["scenarios"]],
                         ["55" + NB + "%", "20" + NB + "%", "25" + NB + "%"])
        self.assertEqual(first["scenarios"][0]["horizon_text"],
                         "jusqu'à la réunion du 9 décembre (échéance 09/12/2026)")
        self.assertIsNone(first["note"])
        self.assertEqual([x["id"] for x in first["scenarios"][0]["links"]], ["PRESS-BETA"])

    def test_missing_probabilities_are_said(self):
        third = V["scenarios"][2]
        self.assertFalse(third["probabilities_given"])
        self.assertEqual(third["note"], NO_PROBABILITY_NOTE)
        self.assertEqual({s["probability_text"] for s in third["scenarios"]}, {None})

    def test_legacy_editions(self):
        self.assertTrue(all(r["legacy"] for r in V02["scenarios"]))
        self.assertEqual({r["note"] for r in V02["scenarios"]}, {None})
        no_block = build_view(build_report(copy.deepcopy(DEMO_V3)))["scenarios"][0]
        self.assertTrue(no_block["legacy"])
        self.assertEqual(no_block["note"], "Scénarios non renseignés pour ce risque : ni scénario central ni probabilités.")

    def test_ledger_not_provided(self):
        learning = V["learning"]
        self.assertFalse(learning["provided"])
        self.assertEqual(learning["message"], "Suivi des anticipations : registre non fourni pour cette génération.")
        self.assertEqual([r["outcome_text"] for r in learning["resolutions"]], ["scénario central", "non résolue"])

    def test_ledger_provided(self):
        ledger = {"due": [{"group": "2026-11-24:r1", "edition_date": "2026-11-24", "risk_index": 1,
                           "risk_title": "Risque fictif", "horizon_end": "2026-11-30", "forecast_ids": []}],
                  "score": {"sufficient": False, "n_resolved": 3,
                            "message": "Échantillon insuffisant (n = 3 < 20) : aucune conclusion sur la qualité "
                                       "des anticipations."},
                  "hypotheses": {"message": "Échantillon insuffisant (n = 0 < 20) : aucune conclusion."}}
        view = build_view(build_report(copy.deepcopy(DEMO_V3_FULL), ledger=ledger))
        learning = view["learning"]
        self.assertTrue(learning["provided"])
        self.assertEqual(learning["due"], ["2026-11-24:r1 « Risque fictif » : horizon échu le 30/11/2026"])
        self.assertIn("Échantillon insuffisant (n = 3 < 20)", learning["score_lines"][0])
        self.assertEqual(len(learning["score_lines"]), 1)


class TestSectorsAndPortfolio(unittest.TestCase):
    def test_sectors(self):
        semi = V["sectors"][0]
        self.assertEqual((semi["name"], semi["nature_label"]), ("Semi-conducteurs", "Structurel"))
        self.assertEqual(semi["exposed"], ["Société A (fictive)", "Société D (fictive)"])
        self.assertEqual([x["id"] for x in semi["relative_performance"]["links"]], ["PRESS-JOURNAL"])
        self.assertEqual([x["id"] for x in semi["links"]], ["PRESS-JOURNAL", "OFF-SOC-A"])

    def test_no_opportunity_is_explicit(self):
        opp = V["opportunities"]
        self.assertEqual((opp["status"], opp["items"], opp["label"]), ("none", [], OPPORTUNITY_LABEL))
        self.assertTrue(opp["statement"].startswith("EXEMPLE FICTIF : aucune configuration"))

    def test_four_registers(self):
        self.assertEqual([r["name"] for r in V["registers"]], list(REGISTERS))
        self.assertIn("IBKR non accessible", V["registers"][1]["text"])
        self.assertEqual(V["registers"][3]["text"],
                         "Ce rapport est une analyse de recherche, pas un conseil en investissement.")

    def test_verified_portfolio_exposures(self):
        data = copy.deepcopy(DEMO_V3)
        data["portfolio"] = {"status": "verified", "nav": 10000, "cash": 500, "asof": "2026-11-15T22:00:00+01:00",
                             "base_currency": "EUR", "realtime": False, "positions": [
                                 {"ticker": "FICT-EQ1", "quantity": 10, "market_value": 3000, "currency": "EUR",
                                  "sector": "Technologie", "asset_class": "Actions"},
                                 {"ticker": "FICT-EQ2", "quantity": 20, "market_value": 7150, "currency": "USD",
                                  "sector": "Énergie", "asset_class": "Actions"}]}
        data["fx_rates"] = [{"pair": "EURUSD", "rate": 1.10, "source_id": "DEMO-OFF",
                             "asof": "2026-11-13T16:00:00+01:00"}]
        view = build_view(build_report(data))
        exp = view["exposures"]
        self.assertEqual(exp["base"], "EUR")
        self.assertEqual(exp["by_currency"], [("USD", "65,00" + NB + "%"), ("EUR", "30,00" + NB + "%")])
        self.assertEqual(exp["top5"][0], ("FICT-EQ2", "65,00" + NB + "%"))
        self.assertIn("exposures", view["parts"][4]["blocks"])
        self.assertIn("calculées", view["registers"][1]["text"])


class TestAgendaSourcesLimits(unittest.TestCase):
    def test_provenance_rows_never_repeat_levels(self):
        rows = V["provenance"]
        self.assertEqual(len(rows), 24)
        sp = rows[0]
        self.assertEqual((sp["label"], sp["type_text"]), ("S&P 500", "Clôture"))
        self.assertEqual(sp["observed"], "30/11 22h00 · heure conventionnelle")
        self.assertEqual(sp["collected"], "01/12 8h20")
        self.assertEqual(sp["source"]["id"], "RELAIS-1")
        self.assertEqual(sp["origins"], "Agence Alpha (fictive), Agrégateur Gamma (fictif)")
        self.assertEqual(sp["verification"], "confirmée ; recoupements : Agrégateur Gamma (fictif) concordant")
        self.assertTrue(sp["confidence"].startswith("élevée — 2 origines indépendantes"))
        values = {m["instrument"]: m["value"] for m in DEMO_V3_FULL["markets"] + DEMO_V3_FULL["markets_ext"]}
        cfg = load_config()
        for row in rows:
            value = values[row["code"]]
            if value is None:
                continue
            level = number(value, instrument_spec(row["code"], cfg)["decimals"])
            texts = " ".join(str(x) for x in row.values() if isinstance(x, str))
            self.assertNotIn(level, texts, row["code"])

    def test_contradiction_shows_the_documented_gap(self):
        gold = next(r for r in V["provenance"] if r["code"] == "Gold")
        self.assertIn("contradictoire, écart documenté", gold["verification"])
        self.assertIn("valeur divergente : 2" + NB + "031,80", gold["verification"])
        brent = next(r for r in V["provenance"] if r["code"] == "Brent")
        self.assertEqual(brent["type_text"], "Règlement, échéance février 2027 (Bourse à terme fictive)")
        euro = next(r for r in V["provenance"] if r["code"] == "Euro Stoxx 50")
        self.assertTrue(euro["basis"].startswith("EXEMPLE FICTIF : variation calculée"))
        wti = next(r for r in V["provenance"] if r["code"] == "WTI")
        self.assertEqual(wti["observed"], "indisponible")

    def test_sources_by_class_listed_once(self):
        groups = V["sources"]
        self.assertEqual([g["group"] for g in groups], ["Sources officielles", "Presse et agences",
                                                        "Agrégateurs, pour recoupement", "Calendriers", "Estimations"])
        ids = [s["id"] for g in groups for s in g["items"]]
        self.assertEqual(sorted(ids), sorted(s["id"] for s in DEMO_V3_FULL["sources"]))
        relay = next(s for g in groups for s in g["items"] if s["id"] == "RELAIS-1")
        self.assertEqual((relay["org"], relay["origin"]), ("Relais Un (fictif)", "Agence Alpha (fictive)"))
        self.assertEqual(relay["published_text"], "publiée le 30/11 à 22h20")
        self.assertEqual(relay["retrieved_text"], "consultée le 01/12 à 8h20")
        self.assertEqual(relay["read_mode_text"], "texte intégral")
        items = {s["id"]: s for g in groups for s in g["items"]}
        self.assertEqual(items["CAL"]["published_text"], "date de publication inconnue")
        self.assertEqual(items["PRESS-JOURNAL"]["published_text"], "publiée le 30/11 (heure inconnue)")
        self.assertEqual(items["LETTRE-SUM"]["read_mode_text"], "résumé seulement")
        self.assertIsNone(items["AGG"]["origin"])

    def test_date_only_publication_is_shown(self):
        snap = copy.deepcopy(DEMO_V3_FULL)
        next(s for s in snap["sources"] if s["id"] == "PRESS-JOURNAL")["published_at"] = "2026-11-30"
        items = {s["id"]: s for g in build_view(build_report(snap))["sources"] for s in g["items"]}
        self.assertEqual(items["PRESS-JOURNAL"]["published_text"], "publiée le 30/11 (heure inconnue)")

    def test_links_dedup_by_source_id_not_by_organisation(self):
        snap = copy.deepcopy(DEMO_V3_FULL)
        snap["summary"][0]["source_ids"] = ["RELAIS-1", "AGG", "RELAIS-1"]
        next(s for s in snap["sources"] if s["id"] == "AGG")["title"] = "Relais Un (fictif) - Autre page (EXEMPLE FICTIF)"
        links = build_view(build_report(snap))["summary"][0]["links"]
        self.assertEqual([x["id"] for x in links], ["RELAIS-1", "AGG"])
        self.assertEqual([x["label"] for x in links], ["Relais Un (fictif) (1)", "Relais Un (fictif) (2)"])

    def test_collection_log(self):
        coll = V["collection"]
        self.assertEqual(coll["counts_text"], "consultée : 2 · échec : 1 · accès payant : 1 · introuvable : 1 · "
                                              "périmée : 1 · résumé seulement : 1")
        self.assertEqual(len(coll["failures"]), 5)
        self.assertEqual(coll["failures"][0]["status"], "accès payant")
        self.assertEqual(coll["pages_text"], "41 pages ouvertes sur 60 prévues")

    def test_long_collection_log_is_grouped_by_status_and_site(self):
        snap = copy.deepcopy(DEMO_V3_FULL)
        log = snap["edition"]["collection"]["log"]
        at = log[0]["at"]
        log += [{"url": "https://site-%d.example.org/page-%d" % (i % 3, i), "at": at, "status": "blocked",
                 "note": "HTTP 403"} for i in range(12)]
        coll = build_view(build_report(snap))["collection"]
        self.assertTrue(coll["grouped"])
        blocked = next(g for g in coll["failure_groups"] if g["count"] == 12)
        self.assertEqual(blocked["sites"], ["site-0.example.org", "site-1.example.org", "site-2.example.org"])
        self.assertFalse(V["collection"]["grouped"])            # short log: every failure listed

    def test_limits(self):
        limits = " | ".join(V["limits"])
        self.assertIn("Indisponibles : WTI, Crédit IG US (écart), Kospi", limits)
        self.assertIn("Non collectés (univers étendu) : Dow Jones", limits)
        self.assertIn("Or (sources contradictoires (écart documenté))", limits)
        self.assertIn("Lettre sectorielle fictive", limits)
        self.assertEqual(V02["limits"], ["Indisponibles : WTI."])

    def test_edition_calendar(self):
        cal = dict((x["label"], x["value"]) for x in V["calendar"])
        self.assertEqual(cal["Données arrêtées (cutoff)"], "mardi 1er décembre 2026 à 8h00")
        self.assertEqual(cal["Collecte"], "de 8h14 à 8h25 · 41 pages ouvertes sur 60 prévues")
        self.assertEqual((cal["Rédaction terminée"], cal["Rapport généré"]), ("8h26", "8h27"))
        self.assertEqual((cal["Version du code"], cal["Schéma du snapshot"]), ("0.1.0", "0.3"))
        old = dict((x["label"], x["value"]) for x in V01["calendar"])
        self.assertNotIn("Collecte", old)
        self.assertNotIn("Version du code", old)


class TestMarkdownV3(unittest.TestCase):
    MD = render_markdown(FULL)

    def test_first_line_uses_the_cutoff(self):
        lines = self.MD.splitlines()
        self.assertEqual(lines[0], "MARKET INTELLIGENCE — 2026-12-01 — 08:00 Europe/Paris")
        self.assertEqual(lines[2], "Mardi 1er décembre 2026 · heure de Paris")
        self.assertEqual(lines[3], "Données arrêtées à 8h00 · collecte 8h14–8h25 · rapport généré à 8h27")
        self.assertNotIn("édition de 8h00", self.MD)

    def test_six_parts_and_their_blocks_in_order(self):
        heads = ["## 1. Tableau de bord", "### Diagnostic du matin", "### Régime de marché", "### Météo des marchés",
                 "### Les 12 marchés suivis", "#### Actions", "#### Taux", "#### Change et matières premières",
                 "### Ce matin avant 8h00", "### Le prochain rendez-vous clé", "### Valeurs à suivre aujourd'hui",
                 "### Secteurs à surveiller",
                 "## 2. Intelligence macroéconomique", "### Statistiques publiées",
                 "### Analyse par zone et par thème", "#### Zone euro", "### Publications à venir",
                 "## 3. Analyse cross-asset", "### Mouvements du jour", "### Marchés étendus",
                 "### Écarts calculés", "### Simultanéité des observations", "### Co-mouvements",
                 "### Lectures cross-asset", "### Indicateurs techniques",
                 "## 4. Risques et scénarios", "### 4.1 Politique monétaire américaine", "### Suivi des anticipations",
                 "## 5. Secteurs, valeurs et portefeuille", "### Secteurs", "### Hypothèses de marché",
                 "### Registres", "### Portefeuille",
                 "## 6. Agenda, sources et limites", "### Agenda", "### Provenance des marchés",
                 "### Sources consultées", "### Journal de collecte", "### Limites des données",
                 "### Calendrier de l'édition", "### Contrôles automatiques"]
        positions = [self.MD.index("\n" + h + "\n") for h in heads]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(re.findall(r"^## .*$", self.MD, re.M),
                         ["## %d. %s" % (n, t) for n, t in enumerate(PART_TITLES, 1)])

    def test_no_empty_heading(self):
        for md in (self.MD, render_markdown(build_report(DEMO)), render_markdown(build_report(strip_v02(DEMO)))):
            lines = md.splitlines()
            for i, line in enumerate(lines):
                if not line.startswith("#"):
                    continue
                following = next((x for x in lines[i + 1:] if x.strip()), "")
                level = len(line) - len(line.lstrip("#"))
                if following.startswith("#"):       # only a deeper heading may follow directly
                    self.assertGreater(len(following) - len(following.lstrip("#")), level, line)
                self.assertTrue(following, line)
            self.assertNotIn("\n\n\n", md)

    def test_one_figure_one_place(self):
        cfg = load_config()
        for item in DEMO_V3_FULL["markets"] + DEMO_V3_FULL["markets_ext"]:
            if item["value"] is None:
                continue
            level = number(item["value"], instrument_spec(item["instrument"], cfg)["decimals"])
            found = re.findall(r"(?<![\d,])" + re.escape(level) + r"(?![\d,])", self.MD)
            self.assertEqual(len(found), 1, item["instrument"])
        part6 = self.MD[self.MD.index("\n## 6. "):]
        self.assertNotIn("+0,62", part6)

    def test_dashboard_rows(self):
        self.assertIn("| S&P 500 | 1" + NB + "100,50 | ▲ +0,62" + NB + "% (+6,78" + NB + "pts) · 1 sem. +1,80" + NB
                      + "% · 1 mois +3,10" + NB + "% | Clôture 30/11 | 30/11 22h00, heure conventionnelle | "
                      "agence · élevée | [Relais Un (fictif)](https://example.org/relais-un/actions-americaines) |",
                      self.MD)
        self.assertIn("| Euro Stoxx 50 | 1" + NB + "015,40 | ► +0,12" + NB + "% (calculé) |", self.MD)
        self.assertIn("**Appétit pour le risque**", self.MD)
        self.assertIn("_" + REGIME_NOTE + "_", self.MD)
        self.assertIn("- Semi-conducteurs (structurel)", self.MD)

    def test_macro_and_cross_asset_texts(self):
        self.assertIn("| Zone euro · Inflation (IPCH, estimation rapide) · novembre 2026 · en % | 2,3 | 2,2 (2,1–2,3) "
                      "| 2,1 | +0,1" + NB + "pt (calculé) | +0,2" + NB + "pt (calculé) |", self.MD)
        self.assertIn("consensus non disponible", self.MD)
        self.assertIn("historique insuffisant (n = 0)", self.MD)
        self.assertIn(COMOVEMENT_NOTE, self.MD)
        self.assertIn("non collectés : Dow Jones", self.MD)
        self.assertIn("CORRÉLATION OBSERVÉE — ", self.MD)
        self.assertIn("Indicateurs techniques : historique insuffisant", self.MD)

    def test_risks_learning_portfolio(self):
        self.assertIn("**Scénario central — probabilité 55" + NB + "%**", self.MD)
        self.assertIn(NO_PROBABILITY_NOTE, self.MD)
        self.assertIn("Suivi des anticipations : registre non fourni pour cette génération.", self.MD)
        self.assertIn("**Hypothèses de marché : aucune.**", self.MD)
        self.assertIn("_" + OPPORTUNITY_LABEL + "_", self.MD)
        self.assertIn("- **Recommandation : aucune** : Ce rapport est une analyse de recherche", self.MD)
        self.assertIn("Portefeuille IBKR non accessible pour cette édition", self.MD)

    def test_sources_collection_limits(self):
        self.assertIn("- **Relais Un (fictif)** — [Les actions américaines terminent en hausse, selon l'Agence Alpha "
                      "(EXEMPLE FICTIF)](https://example.org/relais-un/actions-americaines) · origine : Agence Alpha "
                      "(fictive) · publiée le 30/11 à 22h20 · consultée le 01/12 à 8h20 · texte intégral", self.MD)
        self.assertIn("consultée : 2 · échec : 1", self.MD)
        self.assertIn("- accès payant — https://example.org/journal-fictif/abonnes/marches", self.MD)
        self.assertIn("- Version du code : 0.1.0", self.MD)
        self.assertIn("- recherche terminée après le cutoff", self.MD)

    def test_legacy_markdown_keeps_two_paths(self):
        md = render_markdown(build_report(DEMO))
        self.assertIn("- ▼ Scénario défavorable : Nouvelle surprise haussière", md)
        self.assertIn("- ▲ Scénario de détente : Désinflation confirmée", md)
        self.assertNotIn("Scénario central", md)
        for absent in ("### Régime de marché", "### Marchés étendus", "### Statistiques publiées",
                       "### Suivi des anticipations", "### Journal de collecte", "### Hypothèses de marché"):
            self.assertNotIn(absent, md)


if __name__ == "__main__":
    unittest.main()
