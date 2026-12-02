"""Inputs of the quant engine: point in time, series, history, citations. Every figure is fictitious."""
import copy
import unittest
from datetime import date, datetime

from market_intelligence.engine import parse_time
from market_intelligence.provenance import check_point_in_time, check_sources
from market_intelligence.quant.inputs import (
    Missing, business_age, by_reason, exact_change, french_dates, last_session, listed, months_before, open_inputs,
)

from tests.test_quant_fakes import (
    ASOF, CFG, LAST, NEW_YORK, PARIS_CLOSE, TOKYO, World, bars, document, item, official, ramp, rate, sha, stored,
    weekdays,
)

PRICE = {"unit": "", "change_unit": "%"}
RATE = {"unit": "%", "change_unit": "pb"}


class TestExactChange(unittest.TestCase):
    def test_prices_in_percent_not_rounded(self):
        self.assertEqual(exact_change(80.0, 81.0, PRICE), 1.25)
        self.assertAlmostEqual(exact_change(3.0, 4.0, PRICE), 33.333333333333336)

    def test_rates_in_basis_points_without_binary_noise(self):
        self.assertEqual(exact_change(4.74, 4.79, RATE), 5.0)
        self.assertEqual(exact_change(1.2345, 1.2349, RATE), 0.04)

    def test_spreads_already_in_basis_points_and_volatility_in_points(self):
        self.assertEqual(exact_change(300, 310.4, {"unit": "pb", "change_unit": "pb"}), 10.4)
        self.assertEqual(exact_change(15.5, 16.02, {"unit": "", "change_unit": "pts"}), 0.52)

    def test_no_return_on_a_null_or_negative_price(self):
        self.assertIsNone(exact_change(0.0, 5.0, PRICE))
        self.assertIsNone(exact_change(-37.63, 10.0, PRICE))

    def test_never_minus_zero(self):
        self.assertEqual(str(exact_change(4.0, 4.0, RATE)), "0.0")
        self.assertEqual(str(exact_change(5.0, 5.0, PRICE)), "0.0")


class TestLastSession(unittest.TestCase):
    CUTOFF = parse_time(ASOF)

    def test_new_york_closed_the_day_before(self):
        self.assertEqual(last_session(NEW_YORK, self.CUTOFF), "2030-01-09")

    def test_tokyo_is_closed_at_eight_in_paris_hong_kong_is_not(self):
        self.assertEqual(last_session(TOKYO, self.CUTOFF), "2030-01-10")
        self.assertEqual(last_session({"tz": "Asia/Hong_Kong", "close_time": "16:00"}, self.CUTOFF), "2030-01-09")

    def test_a_close_exactly_at_the_cutoff_counts(self):
        self.assertEqual(last_session({"tz": "Europe/Paris", "close_time": "08:00"}, self.CUTOFF), "2030-01-10")
        self.assertEqual(last_session({"tz": "Europe/Paris", "close_time": "08:01"}, self.CUTOFF), "2030-01-09")

    def test_without_a_usable_close_time_the_paris_eve(self):
        for clock in ({}, {"tz": "Lune/Mer", "close_time": "16:00"}, {"tz": "Europe/Paris", "close_time": "midi"},
                      {"tz": None, "close_time": None}):
            self.assertEqual(last_session(clock, self.CUTOFF), "2030-01-09", clock)

    def test_summer_time_is_handled_by_the_zone(self):
        cutoff = parse_time("2030-07-11T08:00:00+02:00")          # 15:00 in Tokyo: not closed yet
        self.assertEqual(last_session(TOKYO, cutoff), "2030-07-10")


class TestCalendar(unittest.TestCase):
    def test_months_before_is_clamped_to_the_end_of_the_month(self):
        self.assertEqual(months_before(date(2030, 5, 31), 3), date(2030, 2, 28))
        self.assertEqual(months_before(date(2030, 3, 31), 3), date(2029, 12, 31))
        self.assertEqual(months_before(date(2030, 1, 15), 1), date(2029, 12, 15))
        self.assertEqual(months_before(date(2028, 2, 29), 12), date(2027, 2, 28))

    def test_business_age_counts_weekdays(self):
        self.assertEqual(business_age("2030-01-09", date(2030, 1, 10)), 1)
        self.assertEqual(business_age("2030-01-04", date(2030, 1, 7)), 1)          # Friday to Monday
        self.assertEqual(business_age("2030-01-10", date(2030, 1, 10)), 0)


class TestOpen(unittest.TestCase):
    def test_bundle_and_snapshot_of_two_editions_are_refused(self):
        world = World()
        snapshot = world.snapshot()
        snapshot["edition"]["asof"] = "2030-01-11T08:00:00+01:00"
        with self.assertRaisesRegex(ValueError, "éditions différentes"):
            open_inputs(world.bundle(), snapshot, CFG, **world.options())

    def test_the_configuration_needs_its_quant_section(self):
        world = World(cfg={key: value for key, value in CFG.items() if key != "quant"})
        with self.assertRaisesRegex(ValueError, "quant"):
            world.inputs()

    def test_a_bundle_without_series_is_accepted(self):
        world = World()
        bundle = world.bundle()
        del bundle["series"]
        inputs = open_inputs(bundle, world.snapshot(), CFG, **world.options())
        with self.assertRaisesRegex(Missing, "série absente de la collecte"):
            inputs.track("XLK")


class TestSeries(unittest.TestCase):
    def rows(self, rows, **fields):
        world = World()
        entry = world.ohlcv("^AAA", rows, **fields)
        return world.inputs().ohlcv(entry)

    def refused(self, rows, message, **fields):
        with self.assertRaisesRegex(Missing, message):
            self.rows(rows, **fields)

    def test_rows_after_the_cutoff_are_never_used_whatever_the_loader_returns(self):
        rows = bars([1.0, 2.0, 3.0, 4.0, 5.0], end="2030-01-11")
        self.assertEqual([r["date"] for r in self.rows(rows)], ["2030-01-07", "2030-01-08", "2030-01-09"])
        self.assertEqual(self.rows(rows, **TOKYO)[-1]["date"], "2030-01-10")

    def test_the_loader_receives_the_cutoff(self):
        world = World()
        entry = world.ohlcv("^AAA", bars([1.0, 2.0]))
        world.inputs().ohlcv(entry)
        self.assertEqual(world.until, [parse_time(ASOF)])

    def test_the_document_is_read_once(self):
        world = World()
        entry = world.ohlcv("^AAA", bars([1.0, 2.0]))
        inputs = world.inputs()
        inputs.ohlcv(entry)
        inputs.ohlcv(entry)
        self.assertEqual(len(world.until), 1)

    def test_unsorted_rows_and_date_objects(self):
        rows = bars([1.0, 2.0])
        rows = [dict(rows[1], date=date.fromisoformat(rows[1]["date"])), rows[0]]
        self.assertEqual([(r["date"], r["close"]) for r in self.rows(rows)], [("2030-01-08", 1.0), ("2030-01-09", 2.0)])

    def test_rows_without_a_close_are_dropped(self):
        rows = bars([1.0, 2.0, 3.0])
        rows[0]["close"], rows[1]["close"] = None, float("nan")
        self.assertEqual([r["close"] for r in self.rows(rows)], [3.0])

    def test_one_date_twice(self):
        rows = bars([1.0, 2.0])
        self.assertEqual(len(self.rows(rows + [dict(rows[1])])), 2)
        self.refused(rows + [dict(rows[1], close=9.0)], "09/01/2030 : deux clôtures")

    def test_high_and_low_that_contradict_the_close_are_set_aside(self):
        rows = bars([10.0, 10.0, 10.0], span=1.0)
        rows[0]["high"], rows[1]["low"], rows[2]["high"] = 9.5, 10.5, None
        self.assertEqual([(r["high"], r["low"]) for r in self.rows(rows)], [(None, None)] * 3)

    def test_empty_or_unreadable_series(self):
        self.refused([], "aucune séance connue")
        self.refused(bars([1.0], end="2030-01-11"), "aucune séance connue")
        self.refused(RuntimeError("fichier tronqué"), "illisible.*fichier tronqué")
        self.refused([{"date": "hier", "close": 1.0}], "illisible")

    def test_unknown_or_late_document(self):
        world = World()
        entry = world.ohlcv("^AAA", bars([1.0]))
        world.documents.clear()
        with self.assertRaisesRegex(Missing, "document absent du bundle"):
            world.inputs().ohlcv(entry)
        self.refused(bars([1.0]), "publié après l'heure d'arrêt",
                     doc={"published_at": "2030-01-10T08:00:30+01:00", "published_precision": "exact"})

    def test_a_future_without_contract_month_is_refused(self):
        self.refused(bars([1.0]), "échéance", data_type="future_last")
        self.assertEqual(len(self.rows(bars([1.0]), data_type="future_last", contract={"month": "2030-03"})), 1)

    def test_errors_never_carry_advice(self):
        self.refused(RuntimeError("buy now"), "détail retiré")


class TestPanel(unittest.TestCase):
    def test_points_known_at_the_cutoff_without_missing_values(self):
        world = World()
        days = weekdays(5, "2030-01-11")
        entry = world.panel("Indice fictif", "close", {
            "AAA": list(zip(days, [1.0, None, 3.0, 4.0, 5.0])), "BBB": [(days[2], float("nan"))], "CCC": [],
            "DDD": [(date.fromisoformat(days[1]), 7.0), (days[0], 6.0)]})
        panel = world.inputs().panel(entry)
        self.assertEqual(panel["AAA"], (["2030-01-07", "2030-01-09"], [1.0, 3.0]))
        self.assertEqual((panel["BBB"], panel["CCC"]), (([], []), ([], [])))
        self.assertEqual(panel["DDD"], (["2030-01-07", "2030-01-08"], [6.0, 7.0]))

    def test_one_date_twice_empties_the_line(self):
        world = World()
        entry = world.panel("Indice fictif", "close", {"AAA": [(LAST, 1.0), (LAST, 2.0)], "BBB": [(LAST, 1.0)]})
        self.assertEqual(world.inputs().panel(entry), {"AAA": ([], []), "BBB": ([LAST], [1.0])})

    def test_unreadable_panel(self):
        world = World()
        entry = world.panel("Indice fictif", "close", ValueError("colonne absente"))
        with self.assertRaisesRegex(Missing, "colonne absente"):
            world.inputs().panel(entry)


class TestSeriesTrack(unittest.TestCase):
    def test_by_instrument_and_by_ticker(self):
        world = World()
        world.ohlcv("^GSPC", bars([100.0, 101.0]), instrument="S&P 500")
        world.ohlcv("XLK", bars([50.0, 51.0]), role="sector_us")
        inputs = world.inputs()
        track = inputs.track("S&P 500")
        self.assertEqual((track.code, track.label, track.closes, track.dates),
                         ("S&P 500", "S&P 500", [100.0, 101.0], ["2030-01-08", "2030-01-09"]))
        self.assertEqual((track.spec["kind"], track.spec["change_unit"]), ("price", "%"))
        self.assertEqual(track.asof, "2030-01-09T16:00:00-05:00")
        self.assertEqual(inputs.track("^GSPC").closes, [100.0, 101.0])
        self.assertEqual((inputs.track("XLK").label, inputs.track("XLK").closes), ("XLK (fictif)", [50.0, 51.0]))

    def test_the_label_is_the_configured_one(self):
        world = World()
        world.ohlcv("GCG30.CMX", bars([2000.0]), instrument="Gold", data_type="future_last",
                    contract={"month": "2030-02"})
        self.assertEqual(world.inputs().track("Gold").label, "Or")

    def test_absent_series(self):
        with self.assertRaisesRegex(Missing, "série absente de la collecte"):
            World().inputs().track("XLK")

    def test_a_stale_series_is_refused_with_its_last_date(self):
        world = World()
        world.ohlcv("XLK", bars([1.0, 2.0], end="2030-01-07"))
        world.ohlcv("XLF", bars([1.0, 2.0], end="2030-01-04"))
        self.assertEqual(world.inputs().track("XLK").dates[-1], "2030-01-07")       # 8, 9 and 10: three business days
        with self.assertRaisesRegex(Missing, "04/01/2030"):
            world.inputs().track("XLF")

    def test_the_staleness_of_the_instrument_applies(self):
        world = World(cfg=copy.deepcopy(CFG))
        world.cfg["instruments"]["staleness"]["instrument"]["Kospi"] = 9
        world.ohlcv("^KS11", bars([1.0, 2.0], end="2030-01-01"), instrument="Kospi")
        self.assertEqual(world.inputs().track("Kospi").dates[-1], "2030-01-01")

    def test_the_series_of_the_contract_shown_comes_first(self):
        world = World()
        world.ohlcv("CLG30", bars([70.0]), instrument="WTI", data_type="future_last", contract={"month": "2030-02"})
        world.ohlcv("CLH30", bars([71.0]), instrument="WTI", data_type="future_last", contract={"month": "2030-03"})
        world.market(item("WTI", 71.2, "2030-01-10T07:50:00+01:00", "future_last", contract={"month": "2030-03"}))
        track = world.inputs().track("WTI")
        self.assertEqual((track.closes, track.contract), ([71.0], "2030-03"))

    def test_a_jump_of_an_etf_restarts_its_series(self):
        world = World()
        world.ohlcv("XLK", bars([200.0, 202.0, 101.0, 102.0]), role="sector_us")        # 2-for-1 not adjusted
        track = world.inputs().track("XLK")
        self.assertEqual(track.closes, [101.0, 102.0])
        self.assertIn("08/01/2030", track.note)

    def test_an_index_is_never_cut_by_a_jump(self):
        world = World()
        world.ohlcv("NGH30", bars([2.0, 4.0]), instrument="Natural gas", data_type="future_last",
                    contract={"month": "2030-03"})
        self.assertEqual(world.inputs().track("Natural gas").closes, [2.0, 4.0])


class TestHistoryTrack(unittest.TestCase):
    """Rates: local history and earlier observations of the bundle, closed by the observation of the snapshot."""

    def world(self, history=None):
        world = World().market(rate("UST 10Y", 4.12))
        world.history = {"UST 10Y": stored(history or {"2030-01-07": 4.05, "2030-01-08": 4.06})}
        return world

    def test_history_closed_by_the_observation(self):
        track = self.world().inputs().track("UST 10Y")
        self.assertEqual((track.dates, track.closes), (["2030-01-07", "2030-01-08", "2030-01-09"], [4.05, 4.06, 4.12]))
        self.assertEqual((track.spec["kind"], track.source_ids, track.asof),
                         ("rate", ("OFF-1",), "2030-01-09T15:30:00-05:00"))

    def test_rows_from_the_observation_day_on_are_ignored(self):
        world = self.world({"2030-01-08": 4.06, "2030-01-09": 9.0, "2030-01-10": 9.0})
        self.assertEqual(world.inputs().track("UST 10Y").closes, [4.06, 4.12])

    def test_another_type_unit_or_contract_never_serves(self):
        world = self.world()
        world.history["UST 10Y"] += (stored({"2030-01-04": 4.0}, "bond_yield") + stored({"2030-01-03": 400.0}, unit="pb")
                                     + stored({"2030-01-02": 4.0}, contract="2030-03"))
        self.assertEqual(world.inputs().track("UST 10Y").dates[0], "2030-01-07")

    def test_the_bundle_completes_the_history_and_wins_a_tie(self):
        world = self.world()
        world.documents.append(document(sha("ust"), "UST", kind="official"))
        world.observations = [official("UST 10Y", v, d, sha("ust"))
                              for d, v in (("2030-01-04", 4.01), ("2030-01-08", 4.07), ("2030-01-09", 4.12))]
        self.assertEqual(world.inputs().track("UST 10Y").closes, [4.01, 4.05, 4.07, 4.12])

    def test_late_estimated_or_contradicted_observations_never_serve(self):
        for extra in ({"after_cutoff": True}, {"asof_precision": "estimated"}, {"unit": "pb"},
                      {"data_type": "bond_yield"}, {"published_at": "2030-01-11", "published_precision": "date"}):
            world = self.world()
            world.documents.append(document(sha("ust"), "UST", kind="official"))
            world.observations = [official("UST 10Y", 4.01, "2030-01-04", sha("ust")) | extra]
            self.assertEqual(world.inputs().track("UST 10Y").dates[0], "2030-01-07", extra)
        world = self.world()
        world.documents += [document(sha("a"), "A", kind="official"), document(sha("b"), "B", kind="official")]
        world.observations = [official("UST 10Y", v, "2030-01-04", sha(d)) for v, d in ((4.01, "a"), (4.30, "b"))]
        self.assertEqual(world.inputs().track("UST 10Y").dates[0], "2030-01-07")

    def test_the_newest_vintage_of_a_source_wins(self):
        world = self.world()
        world.documents.append(document(sha("ust"), "UST", kind="official"))
        world.observations = [official("UST 10Y", v, "2030-01-04", sha("ust"), vintage=vintage)
                              for v, vintage in ((4.02, "2030-01-08"), (4.01, "2030-01-04"))]
        self.assertEqual(world.inputs().track("UST 10Y").closes[0], 4.02)

    def test_a_spot_observation_is_not_a_close(self):
        world = World().market(item("EUR/USD", 1.2, "2030-01-10T07:55:00+01:00", "spot"))
        world.history = {"EUR/USD": stored({"2030-01-08": 1.10, "2030-01-09": 1.11}, "spot", "")}
        self.assertEqual(world.inputs().track("EUR/USD").closes, [1.10, 1.11])

    def test_without_observation_the_rows_known_before_the_cutoff_day(self):
        world = World()
        world.history = {"UST 10Y": stored({"2030-01-08": 4.06, "2030-01-09": 4.07, "2030-01-10": 9.0})}
        track = world.inputs().track("UST 10Y")
        self.assertEqual((track.closes, track.source_ids, track.asof), ([4.06, 4.07], (), "2030-01-09"))

    def test_an_unusable_series_falls_back_on_the_history(self):
        world = self.world()
        world.ohlcv("^TNX", RuntimeError("panne"), instrument="UST 10Y")
        self.assertEqual(world.inputs().track("UST 10Y").closes[-1], 4.12)

    def test_no_history_gives_the_reason_of_the_snapshot(self):
        with self.assertRaisesRegex(Missing, "non collecté"):
            World().inputs().track("UST 2Y")

    def test_the_history_is_not_modified(self):
        world = self.world()
        frozen = copy.deepcopy(world.history)
        world.inputs().track("UST 10Y")
        self.assertEqual(world.history, frozen)


class TestCitations(unittest.TestCase):
    def test_a_series_document_becomes_a_source_once(self):
        world = World()
        entry = world.ohlcv("XLK", bars([1.0, 2.0]))
        inputs = world.inputs()
        sid = inputs.cite(entry, "2030-01-08")
        self.assertEqual(sid, "YF-" + entry["document"][:8])
        self.assertEqual(inputs.cite(entry, "2030-01-09"), sid)
        self.assertEqual([s["id"] for s in inputs.new_sources()], [sid])
        self.assertEqual(inputs.new_sources()[0]["document"], entry["document"])

    def test_an_undated_document_is_dated_by_the_last_session_used(self):
        world = World()
        entry = world.ohlcv("XLK", bars([1.0, 2.0]))
        inputs = world.inputs()
        inputs.cite(entry, "2030-01-09")
        inputs.cite(entry, "2030-01-08")
        source = inputs.new_sources()[0]
        self.assertEqual((source["published_at"], source["published_precision"]), ("2030-01-09", "date"))

    def test_the_date_is_the_paris_day_of_the_close(self):
        world = World()
        entry = world.ohlcv("^AAA", bars([1.0]), tz="America/Los_Angeles", close_time="16:00")       # 1:00 in Paris
        inputs = world.inputs()
        inputs.cite(entry, "2030-01-08")
        self.assertEqual(inputs.new_sources()[0]["published_at"], "2030-01-09")

    def test_a_dated_document_keeps_its_publication(self):
        world = World()
        entry = world.ohlcv("XLK", bars([1.0]), doc={"published_at": "2030-01-09T23:10:00+01:00",
                                                     "published_precision": "exact"})
        inputs = world.inputs()
        inputs.cite(entry, "2030-01-09")
        source = inputs.new_sources()[0]
        self.assertEqual((source["published_at"], source["published_precision"]),
                         ("2030-01-09T23:10:00+01:00", "exact"))

    def test_a_calendar_is_never_dated_by_its_events(self):
        world = World()
        world.documents.append(document(sha("cal"), "YF-CAL"))
        inputs = world.inputs()
        inputs.cite({"document": sha("cal"), "date": "2030-01-15"})
        source = inputs.new_sources()[0]
        self.assertEqual((source["published_at"], source["published_precision"]), (None, "unknown"))

    def test_a_source_already_in_the_snapshot_is_not_added(self):
        world = World()
        entry = world.ohlcv("XLK", bars([1.0]))
        sid = "YF-" + entry["document"][:8]
        world.sources = [{"id": sid, "document": entry["document"], "url": "https://example.org/x"}]
        inputs = world.inputs()
        self.assertEqual(inputs.cite(entry, LAST), sid)
        self.assertEqual(inputs.new_sources(), [])

    def test_two_documents_with_one_identifier_are_refused(self):
        world = World()
        entry = world.ohlcv("XLK", bars([1.0]))
        world.sources = [{"id": "YF-" + entry["document"][:8], "document": "0" * 64, "url": "https://example.org/x"}]
        with self.assertRaisesRegex(Missing, "identifiant de source"):
            world.inputs().cite(entry, LAST)

    def test_the_new_sources_pass_the_provenance_rules(self):
        world = World()
        entries = [world.ohlcv("XLK", bars([1.0, 2.0])), world.ohlcv("^N225", bars([1.0], end="2030-01-10"), **TOKYO)]
        inputs = world.inputs()
        ids = [inputs.cite(entry, inputs.ohlcv(entry)[-1]["date"]) for entry in entries]
        sources = inputs.new_sources()
        self.assertEqual(check_sources({"sources": sources}, parse_time(ASOF), CFG), [])
        warnings = check_point_in_time({"quant": {"source_ids": ids}}, {s["id"]: s for s in sources}, parse_time(ASOF))
        self.assertEqual(warnings, ["source publiée le jour du cutoff, heure inconnue : " + ids[1]])


class TestTexts(unittest.TestCase):
    def test_absences_are_grouped_by_reason(self):
        self.assertIsNone(by_reason({}))
        self.assertEqual(by_reason({"A": "absente", "B": "ancienne", "C": "absente"}), "A, C : absente ; B : ancienne")

    def test_long_lists_are_shortened(self):
        self.assertEqual(listed(["A", "B"]), "A, B")
        self.assertEqual(listed(list("ABCDEFG")), "A, B, C, D, E, F et 1 autre")
        self.assertEqual(listed(list("ABCDEFGH")), "A, B, C, D, E, F et 2 autres")

    def test_dates_are_written_in_french(self):
        self.assertEqual(french_dates("écart de 9 j entre le 2030-01-02 et le 2030-01-11"),
                         "écart de 9 j entre le 02/01/2030 et le 11/01/2030")


if __name__ == "__main__":
    unittest.main()
