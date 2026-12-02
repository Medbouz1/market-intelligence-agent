"""One local history per (instrument, data type, contract), beside the plain files. Fictitious data only."""
import copy
import tempfile
import unittest
from pathlib import Path

from market_intelligence import history, history_series as hs
from market_intelligence.config import load_config
from market_intelligence.normalize import edition_config

from tests.helpers import DEMO_V3

CFG = edition_config(load_config())


def row(day, close, data_type="close", unit="", contract=None, origin="series", **extra):
    return {"date": day, "close": close, "unit": unit or None, "data_type": data_type, "contract": contract,
            "source": "FICT", "origin": origin, "collected_at": "2030-01-10T08:01:00+01:00"} | extra


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "history"

    def files(self):
        return sorted(p.name for p in self.dir.iterdir()) if self.dir.is_dir() else []


class TestNames(unittest.TestCase):
    def test_one_name_per_series(self):
        self.assertEqual(hs.name("EUR/USD", "reference_rate"), "EUR/USD.reference_rate")
        self.assertEqual(hs.name("WTI", "future_last", "2030-03"), "WTI.future_last.2030-03")

    def test_only_known_types_and_months(self):
        for data_type, contract in (("cours", None), (None, None), ("close", "mars 2030")):
            with self.assertRaisesRegex(ValueError, "Série"):
                hs.name("WTI", data_type, contract)


class TestAppend(Folder):
    def test_the_plain_file_holds_the_first_daily_series(self):
        out = hs.append("S&P 500", [row("2030-01-07", 1000.0), row("2030-01-08", 1010.0)], self.dir)
        self.assertEqual(self.files(), ["S_P_500.csv"])
        self.assertEqual((out["added"], out["conflicts"]), (2, []))
        self.assertEqual(len(history.load("S&P 500", self.dir)), 2)

    def test_another_type_gets_its_own_file(self):
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "fixing")], self.dir)
        hs.append("EUR/USD", [row("2030-01-07", 1.16, "reference_rate")], self.dir)
        self.assertEqual(self.files(), ["EUR_USD.csv", "EUR_USD.reference_rate.csv"])
        self.assertEqual(history.load("EUR/USD", self.dir)[0]["close"], 1.15)
        self.assertEqual([r["close"] for r in hs.load("EUR/USD", "reference_rate", self.dir)], [1.16])

    def test_intraday_types_never_enter_the_plain_file(self):
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "spot")], self.dir)
        hs.append("WTI", [row("2030-01-07", 70.0, "future_last", "$/b", "2030-03")], self.dir)
        self.assertEqual(self.files(), ["EUR_USD.spot.csv", "WTI.future_last.2030-03.csv"])

    def test_one_file_per_contract(self):
        hs.append("WTI", [row("2030-01-07", 70.0, "future_last", "$/b", "2030-03"),
                          row("2030-01-07", 71.0, "future_last", "$/b", "2030-04")], self.dir)
        self.assertEqual(self.files(), ["WTI.future_last.2030-03.csv", "WTI.future_last.2030-04.csv"])
        self.assertEqual([r["close"] for r in hs.load("WTI", "future_last", self.dir, "2030-04")], [71.0])
        self.assertEqual(hs.load("WTI", "future_last", self.dir), [])

    def test_existing_files_are_not_broken(self):
        old = [row("2030-01-03", 1.10, "spot", origin="edition"), row("2030-01-04", 1.12, "reference_rate", origin="edition")]
        history.append_rows("EUR/USD", old, self.dir)
        before = history.file_for("EUR/USD", self.dir).read_bytes()
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "spot"), row("2030-01-07", 1.16, "fixing")], self.dir)
        self.assertEqual(history.file_for("EUR/USD", self.dir).read_bytes(), before)
        hs.append("EUR/USD", [row("2030-01-07", 1.17, "reference_rate")], self.dir)     # the series of its last row
        self.assertEqual([r["close"] for r in history.load("EUR/USD", self.dir)], [1.10, 1.12, 1.17])

    def test_typed_forces_the_own_file_and_it_is_kept_afterwards(self):
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "reference_rate")], self.dir, typed=True)
        hs.append("EUR/USD", [row("2030-01-08", 1.16, "reference_rate")], self.dir)
        self.assertEqual(self.files(), ["EUR_USD.reference_rate.csv"])

    def test_idempotent(self):
        rows = [row("2030-01-07", 70.0, "future_last", "$/b", "2030-03", high=71.0, low=69.0)]
        hs.append("WTI", rows, self.dir)
        out = hs.append("WTI", rows, self.dir)
        self.assertEqual((out["added"], out["skipped"], out["enriched"], out["conflicts"]), (0, 1, 0, []))

    def test_conflicts_keep_the_existing_value_in_one_line(self):
        days = ["2030-01-0" + str(d) for d in range(1, 8)]
        hs.append("S&P 500", [row(d, 1000.0) for d in days], self.dir)
        out = hs.append("S&P 500", [row(d, 1001.0) for d in days], self.dir)
        self.assertEqual(len(out["conflicts"]), 1)
        self.assertIn("7 valeurs", out["conflicts"][0])
        self.assertIn("2030-01-07", out["conflicts"][0])
        self.assertEqual({r["close"] for r in history.load("S&P 500", self.dir)}, {1000.0})

    def test_the_same_displayed_figure_is_the_same_close_and_completes_the_row(self):
        history.append_rows("S&P 500", [row("2030-01-07", 1000.63, origin="edition")], self.dir)
        out = hs.append("S&P 500", [row("2030-01-07", 1000.6299, high=1005.0, low=990.0)], self.dir, decimals=2)
        self.assertEqual((out["enriched"], out["conflicts"]), (1, []))
        stored = history.load("S&P 500", self.dir)[0]
        self.assertEqual((stored["close"], stored["high"], stored["low"], stored["origin"]), (1000.63, 1005.0, 990.0, "edition"))
        out = hs.append("S&P 500", [row("2030-01-07", 1000.64)], self.dir, decimals=2)
        self.assertEqual(len(out["conflicts"]), 1)

    def test_revised_high_low_volume_are_counted_in_one_line(self):
        hs.append("S&P 500", [row("2030-01-07", 1000.0, high=1005.0, low=990.0, volume=10)], self.dir)
        out = hs.append("S&P 500", [row("2030-01-07", 1000.0, high=1006.0, low=989.0, volume=12)], self.dir)
        self.assertEqual(len(out["conflicts"]), 1)
        self.assertIn("plus haut", out["conflicts"][0])
        self.assertEqual(history.load("S&P 500", self.dir)[0]["high"], 1005.0)

    def test_invalid_rows_write_nothing(self):
        for bad in ({"date": "7/1/2030"}, {"close": None}, {"origin": "web"}):
            with self.assertRaises(ValueError):
                hs.append("S&P 500", [row("2030-01-07", 1000.0) | bad], self.dir)
        self.assertEqual(self.files(), [])
        self.assertEqual(hs.append("S&P 500", [], self.dir)["added"], 0)


class TestLoad(Folder):
    def test_plain_rows_of_the_same_series_complete_the_typed_file(self):
        history.append_rows("EUR/USD", [row("2030-01-03", 1.10, "reference_rate", origin="edition"),
                                        row("2030-01-04", 1.11, "fixing", origin="edition")], self.dir)
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "reference_rate")], self.dir, typed=True)
        rows = hs.load("EUR/USD", "reference_rate", self.dir)
        self.assertEqual([(r["date"], r["close"], r["break"]) for r in rows],
                         [("2030-01-03", 1.10, None), ("2030-01-07", 1.15, None)])

    def test_the_typed_row_wins_the_same_date(self):
        history.append_rows("EUR/USD", [row("2030-01-07", 1.10, "reference_rate", origin="edition"),
                                        row("2030-01-08", 1.11, "fixing", origin="edition")], self.dir)
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "reference_rate")], self.dir, typed=True)
        self.assertEqual([r["close"] for r in hs.load("EUR/USD", "reference_rate", self.dir)], [1.15])

    def test_intraday_snapshots_of_old_editions_never_mix_with_daily_closes(self):
        history.append_rows("EUR/USD", [row("2030-01-03", 1.10, "spot", origin="edition")], self.dir)
        self.assertEqual([r["close"] for r in hs.load("EUR/USD", "spot", self.dir)], [1.10])    # nothing better yet
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "spot")], self.dir)
        self.assertEqual([r["close"] for r in hs.load("EUR/USD", "spot", self.dir)], [1.15])

    def test_an_index_in_session_reads_its_closes(self):
        hs.append("Kospi", [row("2030-01-07", 3000.0)], self.dir)
        self.assertEqual([r["close"] for r in hs.load("Kospi", "intraday", self.dir)], [3000.0])

    def test_unit_change_is_still_a_break(self):
        hs.append("US IG OAS", [row("2030-01-07", 0.95, unit="%"), row("2030-01-08", 95.0, unit="pb")], self.dir)
        self.assertEqual([r["break"] for r in hs.load("US IG OAS", "close", self.dir)], [None, "1"])

    def test_load_all_gives_each_series_once(self):
        history.append_rows("EUR/USD", [row("2030-01-03", 1.10, "spot", origin="edition"),
                                        row("2030-01-04", 1.11, "reference_rate", origin="edition")], self.dir)
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "spot")], self.dir)
        hs.append("EUR/USD", [row("2030-01-04", 1.12, "fixing")], self.dir)
        got = [(r["date"], r["data_type"], r["close"]) for r in hs.load_all("EUR/USD", self.dir)]
        self.assertEqual(got, [("2030-01-04", "fixing", 1.12), ("2030-01-04", "reference_rate", 1.11),
                               ("2030-01-07", "spot", 1.15)])
        self.assertEqual(hs.load_all("Gold", self.dir), [])

    def test_keys_ignore_the_files_of_other_instruments(self):
        hs.append("EUR", [row("2030-01-07", 1.0, "spot")], self.dir)
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "spot")], self.dir)
        (self.dir / "EUR.notes.csv").write_text("x", encoding="utf-8")
        self.assertEqual(hs.keys("EUR", self.dir), [("spot", None)])
        self.assertEqual(hs.keys("EUR/USD", self.dir), [("spot", None)])

    def test_latest_series(self):
        history.append_rows("WTI", [row("2030-01-02", 60.0, "settlement", "$/b", "2030-02", origin="edition")], self.dir)
        hs.append("WTI", [row("2030-01-08", 70.0, "future_last", "$/b", "2030-03")], self.dir)
        hs.append("WTI", [row("2030-01-08", 71.0, "future_last", "$/b", "2030-04"),
                          row("2030-01-07", 72.0, "future_last", "$/b", "2030-04")], self.dir)
        self.assertEqual([r["close"] for r in hs.latest("WTI", self.dir)], [72.0, 71.0])    # same last day: the longer one
        self.assertEqual(hs.latest("Gold", self.dir), [])


class TestEdition(Folder):
    def snapshot(self, version="0.4"):
        return {"schema_version": version, "markets": [
            {"instrument": "EUR/USD", "value": 1.16, "data_type": "spot", "contract": None},
            {"instrument": "WTI", "value": 70.0, "data_type": "future_last", "contract": {"month": "2030-03"}},
            {"instrument": "Gold", "value": None}],
            "markets_ext": [{"instrument": "Bund 30Y", "value": 3.1, "data_type": "bond_yield", "contract": None},
                            {"instrument": "Inconnu", "value": 1.0, "data_type": "close"}]}

    def fill(self):
        history.append_rows("EUR/USD", [row("2030-01-03", 1.10, "reference_rate", origin="edition")], self.dir)
        hs.append("EUR/USD", [row("2030-01-07", 1.15, "spot")], self.dir)
        hs.append("WTI", [row("2030-01-07", 70.0, "future_last", "$/b", "2030-03"),
                          row("2030-01-07", 71.0, "future_last", "$/b", "2030-04")], self.dir)
        hs.append("Gold", [row("2030-01-07", 2000.0, "future_last", "$/oz", "2030-02")], self.dir)
        hs.append("Bund 30Y", [row("2030-01-07", 3.0, "bond_yield", "%")], self.dir)

    def test_each_market_reads_the_series_it_shows(self):
        self.fill()
        rows = hs.load_edition(self.snapshot(), self.dir, CFG)
        self.assertEqual({code: [r["close"] for r in found] for code, found in rows.items()},
                         {"EUR/USD": [1.15], "WTI": [70.0], "Gold": [2000.0], "Bund 30Y": [3.0]})

    def test_before_04_the_plain_files_are_read_as_they_were(self):
        self.fill()
        self.assertEqual(hs.load_edition(self.snapshot("0.3"), self.dir, CFG),
                         {"EUR/USD": history.load("EUR/USD", self.dir), "Bund 30Y": history.load("Bund 30Y", self.dir)})

    def test_an_unchecked_snapshot_is_read_without_error(self):
        self.fill()
        snapshot = self.snapshot()
        snapshot["markets"][0].update(data_type="inconnu")
        snapshot["markets"][1].update(contract={"month": "mars"})
        self.assertEqual(set(hs.load_edition(snapshot, self.dir, CFG)), {"Gold", "Bund 30Y"})
        self.assertEqual(hs.load_edition({"schema_version": "0.4", "markets": None}, self.dir, CFG), {})

    def test_several_codes(self):
        self.fill()
        rows = hs.load_codes(["WTI", "Gold", "Silver"], self.dir)
        self.assertEqual({code: len(found) for code, found in rows.items()}, {"WTI": 2, "Gold": 1})

    def test_without_the_folder(self):
        self.assertIsNone(hs.load_edition(self.snapshot(), self.dir, CFG))


class TestAutomatedEditions(Folder):
    """What ``history.append_from_report`` records of an automated edition (stage 9)."""

    def report(self, pipeline="automated"):
        checked = {"asof_precision": "exact", "verification": {"status": "single_source"}, "source_id": "S"}
        return {"synthetic": False, "sources": [{"id": "S", "retrieved_at": "2030-01-10T08:01:00+01:00"}],
                "edition": {"production": {"pipeline": pipeline}},
                "markets": [{"instrument": "S&P 500", "value": 1000.0, "unit": "", "data_type": "close",
                             "asof": "2030-01-09T16:00:00-05:00"} | checked,
                            {"instrument": "EUR/USD", "value": 1.16, "unit": "", "data_type": "spot",
                             "asof": "2030-01-10T07:55:00+01:00"} | checked,
                            {"instrument": "WTI", "value": 70.0, "unit": "$/b", "data_type": "future_last",
                             "contract": {"month": "2030-03"}, "asof": "2030-01-10T07:55:00+01:00"} | checked],
                "markets_ext": []}

    def test_a_price_in_session_is_never_a_close(self):
        out = history.append_from_report(self.report(), self.dir)
        self.assertEqual((out["added"], self.files()), (1, ["S_P_500.csv"]))
        self.assertEqual(len(out["excluded"]), 1)
        self.assertIn("EUR/USD, WTI", out["excluded"][0])

    def test_a_daily_value_follows_its_series(self):
        hs.append("S&P 500", [row("2030-01-08", 990.0)], self.dir, typed=True)
        history.append_from_report(self.report(), self.dir)
        self.assertEqual(self.files(), ["S_P_500.close.csv"])

    def test_the_assistant_path_is_unchanged(self):
        out = history.append_from_report(self.report("assistant"), self.dir)
        self.assertEqual((out["added"], out["excluded"]), (3, []))
        self.assertEqual(self.files(), ["EUR_USD.csv", "S_P_500.csv", "WTI.csv"])
        demo = history.append_from_report(copy.deepcopy(DEMO_V3), self.dir / "demo", allow_synthetic=True)
        self.assertEqual(demo["added"], 10)


if __name__ == "__main__":
    unittest.main()
