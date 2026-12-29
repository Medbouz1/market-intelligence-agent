"""Display model of the computed ``quant`` block (0.6). Fictitious data only."""
import copy
import unittest

from market_intelligence import view_quant as vq
from market_intelligence.config import load_config
from market_intelligence.engine import MARKETS, build_report, config_for
from market_intelligence.fmt import NB
from market_intelligence.schema_v2 import find_advice
from market_intelligence.view import build_view

from tests.helpers import DEMO_V6

CFG = config_for("0.6", load_config())
REPORT = build_report(copy.deepcopy(DEMO_V6))
VIEW = build_view(copy.deepcopy(REPORT))
QUANT = REPORT["quant"]


def table(report=None, tiles=None):
    return vq.markets_table(REPORT if report is None else report, VIEW["tiles"] if tiles is None else tiles, CFG)


def rows_of(block):
    return {r["code"]: r for g in block["groups"] for r in g["rows"]}


class TestFigures(unittest.TestCase):
    def test_signs_are_always_written(self):
        self.assertEqual(vq.signed(0.624), "+0,62" + NB + "%")
        self.assertEqual(vq.signed(-3.4, "bp"), "−3" + NB + "pb")
        self.assertEqual(vq.signed(0, "pts"), "0,00" + NB + "pts")
        self.assertIsNone(vq.signed(None))

    def test_heat_is_decided_on_the_displayed_figure(self):
        self.assertEqual(vq.cell(0.2496, "%", "1d"), {"text": "+0,25" + NB + "%", "heat": 1})
        self.assertEqual(vq.cell(0.2444, "%", "1d")["heat"], 0)
        self.assertEqual(vq.cell(0.245, "%", "1d"), {"text": "+0,25" + NB + "%",
                                                     "heat": 1})        # half-up, as displayed
        self.assertEqual(vq.cell(-12, "pb", "5d")["heat"], -2)
        self.assertEqual(vq.cell(None, "%", "1d"), {"text": None, "heat": 0})

    def test_steps_grow_with_the_horizon(self):
        for unit, steps in vq.HEAT.items():
            self.assertEqual(set(steps), {"1d", "5d", "1m", "mtd", "3m", "ytd", "dist_high_52w", "rel"}, unit)
            for values in steps.values():
                self.assertEqual(list(values), sorted(values))


class TestMarketsTable(unittest.TestCase):
    def test_core_markets_show_their_horizons_not_their_level(self):
        rows = rows_of(table())
        for code in MARKETS:
            self.assertIsNone(rows[code]["level"], code)
            self.assertIn(rows[code]["cells"]["1d"]["text"], ("▲", "▼", "="), code)
            self.assertTrue(rows[code]["cells"]["5d"]["text"][0] in "+−0", code)
        tile = next(t for t in VIEW["tiles"] if t["code"] == "CAC 40")
        self.assertEqual(rows["CAC 40"]["cells"]["1d"]["text"], vq.ARROWS[tile["direction"]])

    def test_extended_markets_show_level_session_and_change(self):
        row = rows_of(table())["DAX"]
        self.assertEqual((row["level"], row["observed"], row["cells"]["1d"]["text"]),
                         ("2" + NB + "050,30", "02/12", "+0,34" + NB + "%"))

    def test_groups_in_order_with_titles(self):
        self.assertEqual([g["title"] for g in table()["groups"]],
                         ["Actions", "Taux", "Devises", "Matières premières", "Volatilité", "Crédit"])

    def test_markets_of_the_morning_band_are_not_repeated(self):
        codes = set(rows_of(table()))
        self.assertTrue(codes.isdisjoint({"ES=F", "NQ=F", "RTY=F", "BTC-USD"}))
        report = copy.deepcopy(REPORT)
        report["morning"] = []
        rows = rows_of(table(report))
        self.assertIn("ES=F", rows)
        self.assertIn("Cryptoactifs", [g["title"] for g in table(report)["groups"]])

    def test_reasons_and_notes(self):
        block = table()
        self.assertEqual(block["reasons"], ["LQD (ETF crédit IG US) : historique d'un an incomplet"])
        self.assertEqual(block["block_note"], "1 instrument sans aucun horizon : CSI 300.")
        self.assertIsNone(rows_of(block)["LQD"]["cells"]["ytd"]["text"])

    def test_volatility_index_in_points(self):
        self.assertTrue(rows_of(table())["VIX"]["cells"]["ytd"]["text"].endswith("pts"))

    def test_sessions_of_the_tiles_only(self):
        row = {"unit": "%", "session": {"date": "2026-12-02", "change": 1.0}}
        quant = {"horizons": [row | {"instrument": "Brent"}, row | {"instrument": "HYG"}]}
        self.assertEqual(vq.sessions(quant, CFG), {"Brent": "Séance du 02/12 : ▲ +1,00" + NB + "%"})

    def test_nothing_to_show(self):
        report = copy.deepcopy(REPORT)
        report["quant"], report["markets_ext"] = {}, []
        self.assertIsNone(table(report))

    def test_contract_month(self):
        self.assertEqual(rows_of(table())["Brent"]["contract"], "févr. 27")
        self.assertIsNone(vq.contract_text({"contract": {"month": "février"}}))


class TestCurves(unittest.TestCase):
    def test_two_countries_only_in_maturity_order(self):
        quant = {"curves": {"points": [{"country": c, "tenor": t, "value": v, "prev_1m": p, "asof": "2026-12-02"}
                                       for c, t, v, p in (
            ("US", "10Y", 4.0, 3.9), ("US", "3M", 3.5, None), ("US", "2Y", 3.6, 3.8), ("JP", "2Y", 1.0, 0.9),
            ("JP", "10Y", 1.5, 1.4))]}}
        panels = vq.curves(quant)["panels"]
        self.assertEqual([p["title"] for p in panels], ["États-Unis"])
        self.assertEqual([t for _y, t, _v in panels[0]["latest"]],
                         ["3" + NB + "mois", "2" + NB + "ans", "10" + NB + "ans"])
        self.assertEqual([v for _y, _t, v in panels[0]["before"]], [3.8, 3.9])
        self.assertEqual(panels[0]["changes"], [("2" + NB + "ans", "−20" + NB + "pb"),
                                                ("10" + NB + "ans", "+10" + NB + "pb")])

    def test_one_month_before_needs_two_points(self):
        points = [{"country": "DE", "tenor": t, "value": 2.0, "prev_1m": p} for t, p in (("2Y", 1.9), ("10Y", None))]
        self.assertEqual(vq.curves({"curves": {"points": points}})["panels"][0]["before"], [])

    def test_slopes_spreads_and_what_is_missing(self):
        block = vq.curves(QUANT)
        labels = {r["label"]: r for r in block["rows"]}
        self.assertEqual(labels["Pente US 2-10 ans"]["value"], "17" + NB + "pb")
        self.assertEqual(labels["Pente US 2-10 ans"]["cells"][0]["text"], "−3" + NB + "pb")
        self.assertNotIn("Écart 10 ans Royaume-Uni - Allemagne", labels)
        self.assertTrue(block["missing"].startswith("Non calculés : Écart 10 ans Royaume-Uni - Allemagne (dates différentes"))
        block = vq.curves({"curves": dict(QUANT["curves"], note="points absents : Gilt 2 ans")})
        self.assertTrue(block["missing"].endswith("). Points absents : Gilt 2 ans."))

    def test_nothing(self):
        self.assertIsNone(vq.curves({}))
        self.assertIsNone(vq.curves({"curves": {"points": [], "slopes": []}}))


class TestRotationStylesBreadth(unittest.TestCase):
    def test_rotation_in_rank_order_with_the_word_of_the_quadrant(self):
        us, eu = vq.rotation(QUANT)
        self.assertEqual((len(us["rows"]), len(eu["rows"])), (11, 19))
        ranks = {r["code"]: r["rank_1m"] for r in QUANT["rotation"][0]["rows"]}
        self.assertEqual([ranks[r["code"]] for r in us["rows"]], list(range(1, 12)))
        for row in us["rows"] + eu["rows"]:
            self.assertIn(row["quadrant"], ("En tête", "S'améliore", "Faiblit", "En retard"))
            self.assertEqual(len(row["cells"]), len(vq.ROTATION_COLUMNS))
        self.assertEqual(us["asof"], "02/12")

    def test_reference_index(self):
        us = vq.rotation(QUANT)[0]
        self.assertEqual(us["benchmark"], "Indice large américain (SPY)")
        self.assertEqual(us["index"]["cells"][0]["text"], "+0,62" + NB + "%")
        self.assertIsNone(us["index"]["cells"][-1]["text"])                  # nothing relative to itself
        bare = {"rotation": [dict(QUANT["rotation"][0], benchmark_row=None)]}
        self.assertEqual((vq.rotation(bare)[0]["benchmark"], vq.rotation(bare)[0]["index"]), ("SPY", None))

    def test_no_row_no_table(self):
        self.assertEqual(vq.rotation({"rotation": [dict(QUANT["rotation"][0], rows=[])]}), [])

    def test_styles(self):
        row = vq.styles(QUANT)[0]
        self.assertEqual((row["codes"], [c["text"] for c in row["cells"]]),
                         ("RSP / SPY", ["−0,81" + NB + "%", "+0,3" + NB + "%", "−1,6" + NB + "%"]))

    def test_breadth(self):
        row = vq.breadth(QUANT)[0]
        self.assertEqual((row["counts"], row["ma50"], row["extremes"], row["coverage"]),
                         ("221 / 268", "54" + NB + "%", "18 / 11", "498 / 500"))
        self.assertAlmostEqual(sum(row["shares"]), 1)
        empty = vq.breadth({"breadth": [{"index": "X"}]})[0]
        self.assertEqual((empty["shares"], empty["counts"], empty["ma50"], empty["coverage"]),
                         (None, None, None, None))

    def test_one_sector_per_company_and_the_note_on_reasons(self):
        groups = vq.movers(QUANT, lambda ids: list(ids or []))
        sector = {g["universe"]: g["up"][0]["sector"] for g in groups if g["up"][0]["name"].startswith("Société A")}
        self.assertEqual(sector, {"S&P 500": "Technologie", "Nasdaq 100": "Technologie"})       # « Communication » there
        self.assertIn("Raison citée", vq.movers_note(groups))
        self.assertNotIn("Raison", vq.movers_note([{"up": [{"reason": None}], "down": []}]))

    def test_movers(self):
        group = copy.deepcopy(QUANT["movers"][0])
        group["up"] = group["up"] * 3
        block = vq.movers({"movers": [group]}, lambda ids: list(ids or []))[0]
        self.assertEqual((len(block["up"]), len(block["down"])), (vq.MAX_MOVERS, 5))
        first = block["up"][0]
        self.assertEqual((first["change"]["text"], first["volume"]), ("+11,20" + NB + "%", "×" + NB + "2,9"))
        self.assertTrue(first["reason"] and first["links"])
        self.assertEqual(vq.movers({"movers": [{"universe": "X", "up": [], "down": []}]}, list), [])


class TestIdeas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.us, cls.eu = vq.ideas(QUANT, lambda ids: list(ids or []))

    def test_the_levels_of_a_new_idea_with_its_cause_and_its_coming_results(self):
        first, second, third = self.us["new"]
        self.assertEqual((first["name"], first["fall"]["text"], first["volume"]), ("Société M (fictive)", "−12,4" + NB + "%", "×" + NB + "0,7"))
        self.assertEqual((first["reference"], first["before"], first["invalid"]), tuple(x + NB + "$" for x in ("84,20", "96,12", "75,78")))
        self.assertEqual((first["reason"], first["links"]), ("carnet de commandes en recul", ["PRESSE-07-00a86e3a"]))
        self.assertEqual((first["results"], second["results"]), (None, "03/12"))
        self.assertEqual((third["reason"], third["volume"], third["sector"]), (None, None, None))

    def test_titles_say_how_many_stocks_crossed_the_line(self):
        self.assertEqual(self.us["title"], "États-Unis · séance du 02/12 · 7 valeurs franchissent le seuil")
        self.assertEqual(self.eu["title"], "Europe · séance du 02/12 · aucune nouvelle idée (1 valeur franchit le seuil, il en faut 3)")
        nothing = copy.deepcopy(QUANT["ideas"][1]) | {"crossed": 0}
        self.assertEqual(vq.ideas({"ideas": [nothing]}, list)[0]["title"], "Europe · séance du 02/12 · aucune nouvelle idée")

    def test_open_ideas_by_day_against_the_mean_of_the_members(self):
        self.assertEqual(self.us["lines"][0], "**En cours.** 27/11, depuis 2 séances : Société P (fictive) +2,4" + NB + "%, Société Q (fictive) −1,1"
                         + NB + "% (écart moyen avec les autres valeurs : −0,1 point) ; 16/11, depuis 11 séances : Société R (fictive) +6,0"
                         + NB + "% (invalidée) (écart : +4,1 points).")

    def test_an_idea_of_the_eve_is_not_measured_yet(self):
        group = copy.deepcopy(QUANT["ideas"][0])
        group["open"] = [dict(group["open"][0], sessions=0)]
        self.assertEqual(vq.ideas({"ideas": [group]}, lambda ids: [])[0]["lines"][0],
                         "**En cours.** 27/11, suivi à partir de la dernière clôture : Société P (fictive), Société Q (fictive).")

    def test_an_idea_that_cannot_be_measured_is_still_shown(self):
        group = copy.deepcopy(QUANT["ideas"][0])
        group["open"] = [group["open"][0]]
        group["open"][0]["rows"][1] |= {"change": None, "relative": None}
        self.assertIn("Société Q (fictive) (non mesurée, cours suspect) (écart moyen avec les autres valeurs : ",
                      vq.ideas({"ideas": [group]}, lambda ids: [])[0]["lines"][0])
        group["open"][0]["rows"] = group["open"][0]["rows"][1:]
        self.assertTrue(vq.ideas({"ideas": [group]}, lambda ids: [])[0]["lines"][0].endswith("(non mesurée, cours suspect)."))

    def test_only_the_last_days_are_named(self):
        group = copy.deepcopy(QUANT["ideas"][0])
        group["open"] = [dict(group["open"][0], date="2026-11-" + str(day)) for day in range(27, 17, -1)]
        line = vq.ideas({"ideas": [group]}, lambda ids: [])[0]["lines"][0]
        self.assertEqual(line.count("depuis 2 séances"), vq.MAX_IDEA_DAYS)
        self.assertTrue(line.endswith(" ; et 7 jours plus anciens (écart : −0,1 point)."), line)
        group["open"][-1]["rows"] = [dict(row, invalidated=True) for row in group["open"][-1]["rows"]]
        line = vq.ideas({"ideas": [group]}, lambda ids: [])[0]["lines"][0]
        self.assertTrue(line.endswith(" ; et 7 jours plus anciens (écart : −0,1 point), 2 idées invalidées."), line)

    def test_the_record_of_the_year_and_of_the_rule(self):
        self.assertEqual(self.us["lines"][1], "**Bilan, en écart avec la moyenne des valeurs.** Depuis le 05/01/2026, sur les membres "
                         "actuels, 412 idées à terme : +1,1 point en moyenne, 50" + NB + "% au-dessus, la pire à −38 points. Sur dix ans "
                         "(2016-2026, 3" + NB + "351 cas) : +1,3 point, 52" + NB + "% au-dessus, un cas sur vingt à −17 points ou moins.")
        self.assertEqual(self.eu["lines"], ["**Bilan, en écart avec la moyenne des valeurs.** Sur dix ans (2016-2026, 421 cas) : +1,8 point, 56"
                                            + NB + "% au-dessus, un cas sur vingt à −12 points ou moins."])
        group = copy.deepcopy(QUANT["ideas"][0])
        group["closed"]["unmeasured"] = 2
        self.assertIn("la pire à −38 points, 2 non mesurées (cours suspect). Sur", vq.ideas({"ideas": [group]}, lambda ids: [])[0]["lines"][1])

    def test_the_rule_is_written_with_its_settings(self):
        note = vq.ideas_note(QUANT)
        for text in ("10" + NB + "% ou plus en 5 séances", "3 valeurs au moins", "sur 20 séances", "ni conseil ni ordre"):
            self.assertIn(text, note)
        self.assertIsNone(find_advice(note))

    def test_without_the_block(self):
        self.assertEqual((vq.ideas({}, list), vq.ideas_note({})), ([], None))


class TestVolatilityCorrelationsTechnicals(unittest.TestCase):
    def test_volatility(self):
        block = vq.volatility(QUANT, CFG, vix_in_table=True)
        self.assertEqual(block["lines"][0],
                         "VIX / VIX 3 mois : 0,89, structure normale (échéances courtes moins chères).")
        self.assertEqual(block["note"], "DAX : série absente de la collecte.")
        self.assertFalse(any(line.startswith("VIX : 15") for line in block["lines"]))
        self.assertTrue(vq.volatility(QUANT, CFG, vix_in_table=False)["lines"][0].startswith("VIX : 15,20 (veille : 15,84)"))
        self.assertIsNone(vq.volatility({"volatility": {}}, CFG, True))

    def test_realised_volatility_keeps_its_unit(self):
        block = {"volatility": {"realised": [{"instrument": "UST 10Y", "vol20": 88.2, "vol60": None, "unit": "pb"}]}}
        self.assertEqual(vq.volatility(block, CFG, True)["realised"],
                         [{"label": "Treasury 10 ans", "vol20": "88,2" + NB + "pb", "vol60": None}])

    def test_correlations(self):
        block = vq.correlations(QUANT, CFG)
        self.assertEqual(block["labels"][:2], ["S&P 500", "Nasdaq 100"])
        self.assertEqual(block["matrix"][1][0], 0.93)
        self.assertIsNone(block["matrix"][0][1])                             # lower triangle only
        self.assertEqual((block["window"], block["n"]), (60, 59))
        self.assertIsNone(vq.correlations({"correlations": {"window": 60, "pairs": []}}, CFG))
        self.assertEqual(vq.correlation_text(-0.214), "−0,21")

    def test_changes_of_the_correlations(self):
        pairs = [{"a": "S&P 500", "b": code, "value": v, "value_prev": p, "n": 60}
                 for code, v, p in (("Gold", 0.5, 0.1), ("Brent", 0.1, 0.05), ("VIX", -0.8, -0.2),
                                    ("WTI", 0.3, None))]
        text = vq.correlations({"correlations": {"window": 60, "pairs": pairs}}, CFG)["changes"]
        self.assertEqual(text, "Plus forts changements depuis la fenêtre précédente : S&P 500 / VIX : −0,20 → −0,80 ; S&P 500 / Or : +0,10 → +0,50.")

    def test_technicals_with_enough_history_only(self):
        block = vq.technicals(REPORT, CFG)
        self.assertEqual(len(block["rows"]), 15)
        self.assertEqual(block["short"],
                         "Historique insuffisant (nombre de séances) : Gilt 10 ans (6), JGB 10 ans (6), Hang Seng (11), "
                                         "Kospi (11), Cuivre (14), Gaz naturel (Henry Hub) (14).")
        self.assertIn(block["rows"][0]["trend"][0], (1, -1))

    def test_technicals_without_dates_nor_counts(self):
        """The rows of the engine need neither ``n`` nor ``last_date`` to be shown."""
        report = {"analytics": {}, "quant": {"technicals": [
            {"instrument": "S&P 500", "rsi14": 51.0, "price_vs_sma": {"20": "au-dessus", "50": "au-dessous",
                                                                      "200": "au niveau"},
             "macd": {"hist": -0.2}, "hv20": 12.0, "momentum20": 1.2, "support": 90.0, "resistance": 110.0,
             "change_unit": "%"},
            {"instrument": "X9", "label": "Série X9 (fictive)", "rsi14": None}]}}
        block = vq.technicals(report, CFG)
        self.assertEqual((block["rows"][0]["trend"], block["rows"][0]["macd"], block["rows"][0]["band"]),
                         ([1, -1, 0], -1, "90,00 – 110,00"))
        self.assertEqual(block["short"], "Historique insuffisant (nombre de séances) : Série X9 (fictive).")

    def test_technicals_of_the_engine_without_quant(self):
        report = copy.deepcopy(REPORT)
        report["quant"], report["analytics"]["technicals"] = {}, {"Gold": {"n": 4, "rsi14": None}}
        self.assertEqual(vq.technicals(report, CFG)["short"], "Historique insuffisant (nombre de séances) : Or (4).")


class TestEarningsAndNotes(unittest.TestCase):
    def test_earnings_by_day_largest_first(self):
        days = vq.earnings(QUANT)
        self.assertEqual([d["day"] for d in days], ["jeu. 3", "ven. 4", "lun. 7", "mar. 8", "mer. 9", "jeu. 10"])
        self.assertEqual(days[0]["names"][:2], ["Société A (fictive) (avant ouverture)",
                                                "Société B (fictive) (après clôture)"])
        self.assertEqual(days[0]["more"], 0)
        many = {"earnings": [{"ticker": "T" + str(n), "date": "2026-12-03", "marketcap_usd": n} for n in range(9)]}
        self.assertEqual((vq.earnings(many)[0]["names"][0], vq.earnings(many)[0]["more"]), ("T8", 3))

    def test_absent_blocks_are_said_once_with_their_reason(self):
        quant = {"styles": QUANT["styles"], "meta": {"breadth": {"source_ids": [],
                                                                 "note": "panel absent de la collecte"},
                                                     "movers": {"source_ids": [], "note": "panel absent."},
                                                     "styles": {"source_ids": [], "note": "x"}}}
        self.assertEqual(vq.absent_line(quant),
                         "Calculs absents : largeur (panel absent de la collecte) ; plus fortes variations (panel absent).")
        self.assertIsNone(vq.absent_line(QUANT))
        self.assertIsNone(vq.absent_line(None))

    def test_notes_are_sentences(self):
        self.assertEqual(vq.sentence("points absents : Gilt 2 ans"), "Points absents : Gilt 2 ans.")
        self.assertIsNone(vq.sentence("  "))
        self.assertIsNone(vq.sentence(None))

    def test_sources_of_the_calculations(self):
        found = vq.computed_from(QUANT)
        etf = next(sid for sid in found if sid.startswith("FIC-COT-ETF"))
        self.assertEqual(found[etf], ["horizons", "rotation", "styles"])
        self.assertEqual(vq.computed_from(None), {})


if __name__ == "__main__":
    unittest.main()
