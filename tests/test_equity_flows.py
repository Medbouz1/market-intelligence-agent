"""The income statement as a flow diagram: every kind of company balances, a loss has its own layout, segments are checked."""
import unittest

from market_intelligence.equity import flows, sections
from market_intelligence.equity.charts import FlowChart
from market_intelligence.equity.pdf import W, Pages
from market_intelligence.fonts import register_fonts
from test_equity_support import company, years

STANDARD = {"end": "2029-12-31", "revenue": 1000.0, "gross_profit": 400.0, "operating_income": 250.0, "rnd": 60.0, "sga": 70.0,
            "pretax": 270.0, "tax": 50.0, "net_income": 200.0}
BANK = {"end": "2029-12-31", "revenue": 1000.0, "net_interest_income": 600.0, "sga": 300.0, "occupancy": 100.0,
        "professional": 50.0, "other_noninterest": 80.0, "pretax": 400.0, "tax": 100.0, "net_income": 290.0}
INSURER = {"end": "2029-12-31", "revenue": 1000.0, "claims": 600.0, "total_expenses": 900.0, "pretax": 110.0, "tax": 30.0,
           "net_income": 95.0}
LOSS = {"end": "2029-12-31", "revenue": 1000.0, "gross_profit": 100.0, "operating_income": -400.0, "rnd": 300.0, "sga": 200.0,
        "pretax": -380.0, "tax": -10.0, "net_income": -370.0}
KINDS = {"standard": STANDARD, "reit": STANDARD, "bank": BANK, "insurer": INSURER, "financial": BANK, "loss": LOSS}


def diagram(name, before=None):
    return flows.build(KINDS[name], before, "standard" if name == "loss" else name)


def values(flow):
    return {node["id"]: node["value"] for node in flow["nodes"]}


class DiagramTests(unittest.TestCase):
    def test_what_enters_a_node_leaves_it_whatever_the_kind(self):
        for name in KINDS:
            flow = diagram(name)
            for ident, value in values(flow).items():
                for side in (0, 1):
                    through = sum(link[2] for link in flow["links"] if link[side] == ident)
                    if through:
                        self.assertAlmostEqual(through, value, delta=0.002 * 1000, msg=name + " " + ident)
            self.assertTrue(all(link[2] > 0 for link in flow["links"]), name)

    def test_a_company(self):
        found = values(diagram("standard"))
        self.assertEqual((found["cost"], found["opex"], found["rest_of_opex"]), (600.0, 150.0, 20.0))
        self.assertEqual((found["financial"], found["tax"], found["rest"]), (20.0, 50.0, 20.0))    # 20 earned beside operations

    def test_a_property_company_has_its_own_words(self):
        labels = {node["id"]: node["label"] for node in diagram("reit")["nodes"]}
        self.assertEqual((labels["revenue"], labels["cost"]), ("Revenus", "Charges des immeubles"))

    def test_a_bank(self):
        found = values(diagram("bank"))
        self.assertEqual((found["interest"], found["fees"]), (600.0, 400.0))
        self.assertEqual((found["opex"], found["places"], found["risk"]), (530.0, 150.0, 70.0))
        self.assertNotIn("gross", found)

    def test_an_insurer(self):
        found = values(diagram("insurer"))
        self.assertEqual((found["claims"], found["expenses"], found["other"], found["rest"]), (600.0, 300.0, 10.0, 15.0))

    def test_a_loss_shows_what_came_in_and_what_was_spent(self):
        flow = diagram("loss")
        found = values(flow)
        self.assertEqual(flow["layout"], "two_sides")
        self.assertEqual((found["net"], found["total"]), (370.0, 1400.0))
        self.assertEqual({n["label"] for n in flow["nodes"] if n["column"] == 0},
                         {"Chiffre d'affaires", "Autres produits (solde)", "Crédit d'impôt", "Perte nette"})

    def test_changes_over_one_year_never_compare_a_gain_with_a_cost(self):
        before = STANDARD | {"end": "2028-12-31", "revenue": 800.0, "pretax": 240.0}     # 10 paid beside operations, then 20 earned
        growth = {node["id"]: node["growth"] for node in diagram("standard", before)["nodes"]}
        self.assertAlmostEqual(growth["revenue"], 0.25)
        self.assertAlmostEqual(growth["cost"], 0.5)
        self.assertIsNone(growth["financial"])

    def test_parts_that_exceed_their_cost_are_not_drawn(self):
        flow = flows.build(STANDARD | {"sga": 120.0}, None, "standard")
        self.assertNotIn("sga", values(flow))

    def test_the_period_is_the_last_quarter_else_the_last_year(self):
        own = company(annual=years([100.0, 110.0]))
        self.assertEqual(flows.statement(own, "standard")["basis"], "year")
        ends = ("2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
        own = company(annual=years([100.0, 110.0], first=2024), quarterly=[STANDARD | {"end": end} for end in ends])
        flow = flows.statement(own, "standard")
        self.assertEqual((flow["basis"], flow["end"], flow["before"]), ("quarter", "2026-09-30", "2025-09-30"))

    def test_without_a_revenue_the_report_says_why(self):
        own = company(annual=[{"end": "2029-12-31", "net_income": -5.0}])
        self.assertIsNone(flows.statement(own, "standard"))
        self.assertIn("non dessiné", sections._flow({"income_flow": None})[0][1])
        self.assertEqual(sections._flow({}), [])                               # report of an earlier version

    def test_every_layout_is_drawn_without_overlap_in_a_column(self):
        pages = Pages({}, register_fonts())
        for name in KINDS:
            flow = diagram(name) | {"currency": "USD", "basis": "year", "end": "2029-12-31", "segments": None}
            spec = sections._flow({"income_flow": flow, "checks": []})[0][1][0]
            chart = pages.chart(spec, W)
            self.assertIsInstance(chart, FlowChart)
            place, _scale = chart._place()
            for rows in chart.columns.values():
                for upper, lower in zip(rows, rows[1:]):
                    self.assertGreater(place[upper["id"]][1] - place[upper["id"]][2], place[lower["id"]][1], name)
            lowest = min(top - height for _, top, height in place.values())
            self.assertGreaterEqual(lowest, -1e-6, name)


class ShareTests(unittest.TestCase):
    def amounts(self, name):
        flow = diagram(name) | {"currency": "USD", "basis": "year", "end": "2029-12-31", "segments": None}
        spec = sections._flow({"income_flow": flow, "checks": []})[0][1][0]
        return spec["unit"], {node["id"]: node["amount"].replace("\xa0", " ") for node in spec["nodes"]}

    def test_every_amount_has_its_share_of_the_revenue(self):
        unit, found = self.amounts("standard")
        self.assertIn("part du poste « Chiffre d'affaires »", unit)
        self.assertTrue(found["gross"].endswith(" · 40 %") and found["tax"].endswith(" · 5,0 %"), found)
        self.assertNotIn("%", found["revenue"])

    def test_after_a_loss_the_share_is_that_of_what_was_spent(self):
        unit, found = self.amounts("loss")
        self.assertIn("part du poste « Total dépensé »", unit)
        self.assertTrue(found["net"].endswith(" · 26 %") and found["revenue"].endswith(" · 71 %"), found)


class SegmentTests(unittest.TestCase):
    def split(self, *texts):
        flow = diagram("standard") | {"segments": None}
        for node in flow["nodes"]:
            node["value"] *= 1e6
        return flows.with_segments(flow, [{"text": text} for text in texts])

    def test_the_text_of_a_segment(self):
        self.assertEqual(flows.segment("Produits : 1,07 Md$ ; un an avant : 384 M$"), ("Produits", 1.07e9, 384e6))
        self.assertEqual(flows.segment("Services : 1 068 M€."), ("Services", 1.068e9, None))
        self.assertIsNone(flows.segment("Les produits progressent fortement."))

    def test_published_segments_split_the_revenue_and_the_rest_is_named(self):
        flow = self.split("Produits : 700 M$ ; un an avant : 500 M$", "Services : 250 M$")
        left = [(n["label"], n["value"], n["growth"]) for n in flow["nodes"] if n["column"] < 0]
        self.assertEqual([row[:2] for row in left], [("Produits", 700e6), ("Services", 250e6), ("Autres (solde)", 50e6)])
        self.assertAlmostEqual(left[0][2], 0.4)
        self.assertEqual(flow["segments"], "published")
        self.assertAlmostEqual(sum(link[2] for link in flow["links"] if link[1] == "revenue"), 1000e6)

    def test_segments_of_another_period_are_refused(self):
        flow = self.split("Produits : 70 M$", "Services : 25 M$")
        self.assertEqual(flow["segments"], "refused")
        self.assertFalse([n for n in flow["nodes"] if n["column"] < 0])

    def test_one_segment_or_none_changes_nothing(self):
        self.assertIsNone(self.split("Produits : 1 000 M$")["segments"])
        self.assertIsNone(flows.with_segments(None, [{"text": "Produits : 1 000 M$"}]))


if __name__ == "__main__":
    unittest.main()
