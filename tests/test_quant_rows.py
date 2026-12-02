"""Compact technicals and earnings rows of the quant block. Every figure is fictitious."""
import copy
import json
import unittest

from market_intelligence.config import instrument_spec
from market_intelligence.normalize_base import edition_config
from market_intelligence.quant.earnings import earnings
from market_intelligence.quant.inputs import Missing
from market_intelligence.quant.technical_rows import technicals
from market_intelligence.technicals import technical_summary

from tests.test_quant_fakes import CFG, LAST, World, bars, document, rate, ramp, sha, stored, weekdays


def row_of(world, code="S&P 500"):
    return {row["instrument"]: row for row in technicals(world.inputs())[0]}[code]


def ohlc(closes, **fields):
    world = World()
    world.ohlcv("^GSPC", bars(closes, span=2.0), **({"instrument": "S&P 500"} | fields))
    return world


class TestTechnicals(unittest.TestCase):
    def test_a_rising_series_by_hand(self):
        row = row_of(ohlc(ramp(220)))                          # 100, 101, … 319
        self.assertEqual((row["last"], row["n"], row["last_date"]), (319.0, 220, LAST))
        self.assertEqual(row["sma"], {"20": 309.5, "50": 294.5, "200": 219.5})
        self.assertEqual(row["price_vs_sma"], dict.fromkeys(("20", "50", "200"), "au-dessus"))
        self.assertEqual(row["rsi14"], 100.0)
        self.assertEqual(row["atr14"], 4.0)                    # max(high - low = 4, 3, 1) every day
        self.assertEqual((row["support"], row["resistance"]), (299.0, 318.0))
        self.assertAlmostEqual(row["momentum20"], 100 * (319 / 299 - 1))
        self.assertAlmostEqual(row["macd"]["hist"], 0.0, places=6)          # a line: MACD equals its signal
        self.assertEqual((row["change_unit"], row["missing"], row["note"]), ("%", [], None))
        json.dumps(row)

    def test_the_figures_are_those_of_technicals(self):
        closes = [100 + (i * 37 % 11) - (i * 13 % 7) for i in range(230)]
        row = row_of(ohlc(closes))
        rows = [dict(b, unit="") for b in bars(closes, span=2.0)]
        expected = technical_summary(rows, "price", CFG, until=LAST)
        for key in ("n", "last", "last_date", "rsi14", "macd", "atr14", "hv20", "momentum20", "support", "resistance",
                    "change_unit", "missing"):
            self.assertEqual(row[key], expected[key], key)
        self.assertEqual(row["sma"]["50"], expected["sma"][50])
        self.assertEqual(row["price_vs_sma"]["200"], expected["price_vs_sma"][200])

    def test_labels_time_and_sources(self):
        row = row_of(ohlc(ramp(30)))
        self.assertEqual((row["label"], row["asof"], row["date"], len(row["source_ids"])),
                         ("S&P 500", "2030-01-09T16:00:00-05:00", LAST, 1))

    def test_short_history_says_what_is_missing(self):
        row = row_of(ohlc(ramp(60)))
        self.assertEqual((row["price_vs_sma"]["50"], row["price_vs_sma"]["200"], row["sma"]["200"]),
                         ("au-dessus", None, None))
        self.assertEqual(row["missing"], ["MM200 : historique insuffisant (n = 60, 200 requis)"])

    def test_the_hundred_day_average_is_not_in_the_compact_row(self):
        row = row_of(ohlc(ramp(60)))
        self.assertNotIn("100", row["sma"])
        self.assertFalse([text for text in row["missing"] if text.startswith("MM100")])

    def test_rates_from_the_history(self):
        world = World().market(rate("UST 10Y", 4.5))
        world.history = {"UST 10Y": stored({d: 4.0 + i / 100 for i, d in enumerate(weekdays(60)[:-1])})}
        row = row_of(world, "UST 10Y")
        self.assertEqual((row["change_unit"], row["atr14"], row["n"]), ("pb", None, 60))
        self.assertIn("ATR : plus haut/plus bas non disponibles", row["missing"])
        self.assertEqual(row["source_ids"], ["OFF-1"])

    def test_nothing_after_the_cutoff(self):
        world = World()
        world.ohlcv("^GSPC", bars(ramp(40), end="2030-01-11"), instrument="S&P 500")
        self.assertEqual(row_of(world)["last_date"], LAST)

    def test_a_long_gap_restarts_the_indicators(self):
        world = World()
        days = weekdays(40, "2029-11-23") + weekdays(25)
        world.ohlcv("^GSPC", bars(ramp(65), dates=days), instrument="S&P 500")
        row = row_of(world)
        self.assertIsNone(row["sma"]["50"])
        self.assertIn("Écart de", row["note"])
        self.assertIn("23/11/2029", row["note"])

    def test_configured_order_and_absences(self):
        world = ohlc(ramp(30))
        world.ohlcv("EURUSD=X", bars(ramp(30)), instrument="EUR/USD", data_type="spot")
        rows, note = technicals(world.inputs())
        self.assertEqual([r["instrument"] for r in rows], ["S&P 500", "EUR/USD"])
        self.assertIn("Nasdaq 100", note)

    def test_nothing(self):
        with self.assertRaisesRegex(Missing, "aucun"):
            technicals(World().inputs())

    def test_configured_instruments_exist(self):
        for code in CFG["quant"]["technicals"]["instruments"]:
            self.assertIn(instrument_spec(code, edition_config(CFG))["kind"], ("price", "rate"), code)


# --- earnings ---------------------------------------------------------------------------------

def event(ticker, day, **fields):
    return {"kind": "earnings", "ticker": ticker, "name": ticker + " (fictif)", "date": day, "timing": "AMC",
            "eps_estimate": 1.25, "marketcap_usd": 100e9, "title": "Résultats " + ticker, "zone": "États-Unis",
            "publisher": "Agrégateur fictif", "importance": "low", "time_verified": False, "document": sha("cal"),
            "url": "https://example.org/cal", "extract": ticker, "collector": "yahoo"} | fields


def agenda(*events, cfg=CFG):
    world = World(cfg=cfg)
    world.documents.append(document(sha("cal"), "YF-CAL"))
    world.calendar = list(events)
    return world


class TestEarnings(unittest.TestCase):
    def test_passed_through(self):
        rows, note = earnings(agenda(event("AAA", "2030-01-10")).inputs())
        self.assertEqual(rows, [{"ticker": "AAA", "name": "AAA (fictif)", "date": "2030-01-10",
                                 "timing": "après clôture", "eps_estimate": 1.25, "marketcap_usd": 100e9,
                                 "source_ids": ["YF-CAL-" + sha("cal")[:8]], "note": None}])
        self.assertIsNone(note)

    def test_other_calendar_entries_are_not_earnings(self):
        other = {"title": "Décision de la Fed (fictif)", "date": "2030-01-10", "document": sha("cal")}
        rows, _note = earnings(agenda(other, event("AAA", "2030-01-10")).inputs())
        self.assertEqual([r["ticker"] for r in rows], ["AAA"])

    def test_a_list_of_its_own_is_read_too(self):
        world = agenda()
        world.extra = {"earnings": [event("AAA", "2030-01-10")]}
        self.assertEqual(earnings(world.inputs())[0][0]["ticker"], "AAA")

    def test_other_field_names(self):
        raw = {"symbol": "BBB", "company": "Société B", "start": "2030-01-11T12:00:00-05:00", "marketcap": 5e10,
               "timing": "BMO", "title": "Résultats BBB", "document": sha("cal")}
        row = earnings(agenda(raw).inputs())[0][0]
        self.assertEqual((row["ticker"], row["name"], row["date"], row["marketcap_usd"], row["timing"],
                          row["eps_estimate"]), ("BBB", "Société B", "2030-01-11", 5e10, "avant ouverture", None))

    def test_from_the_day_of_the_edition_within_the_window(self):
        days = ("2030-01-09", "2030-01-10", "2030-01-20", "2030-01-21", "hier")
        rows, _note = earnings(agenda(*[event("T" + str(i), d) for i, d in enumerate(days)]).inputs())
        self.assertEqual([r["ticker"] for r in rows], ["T1", "T2"])

    def test_by_day_then_size_the_largest_kept(self):
        cfg = copy.deepcopy(CFG)
        cfg["quant"]["earnings"]["max_items"] = 2
        world = agenda(event("SMALL", "2030-01-10", marketcap_usd=1e9), event("BIG", "2030-01-11", marketcap_usd=9e11),
                       event("MID", "2030-01-10", marketcap_usd=5e11), event("UNKNOWN", "2030-01-10", marketcap_usd=None),
                       cfg=cfg)
        rows, note = earnings(world.inputs())
        self.assertEqual([r["ticker"] for r in rows], ["MID", "BIG"])
        self.assertIn("2 autres sociétés", note)

    def test_one_company_once(self):
        rows, _note = earnings(agenda(event("AAA", "2030-01-10"), event("AAA", "2030-01-10")).inputs())
        self.assertEqual(len(rows), 1)

    def test_values_that_are_not_numbers_are_null(self):
        row = earnings(agenda(event("AAA", "2030-01-10", eps_estimate=float("nan"), marketcap_usd="n/a",
                                    timing="TNS")).inputs())[0][0]
        self.assertEqual((row["eps_estimate"], row["marketcap_usd"], row["timing"]), (None, None, None))

    def test_an_entry_marked_after_the_cutoff_or_without_document_is_left_out(self):
        world = agenda(event("AAA", "2030-01-10", after_cutoff=True), event("BBB", "2030-01-10", document="0" * 64),
                       event("CCC", "2030-01-10"))
        self.assertEqual([r["ticker"] for r in earnings(world.inputs())[0]], ["CCC"])

    def test_nothing(self):
        with self.assertRaisesRegex(Missing, "aucune publication de résultats"):
            earnings(agenda().inputs())


if __name__ == "__main__":
    unittest.main()
