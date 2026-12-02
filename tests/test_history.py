"""Local price history: CSV files per instrument, fictitious data in temporary folders only."""
import contextlib
import copy
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from market_intelligence import history
from market_intelligence.history import (
    COLUMNS, append_from_report, directory_from, file_for, import_csv, load, main, since_break, until,
)
from market_intelligence.schema_v2 import find_advice
from market_intelligence.technicals import technical_summary

from tests.helpers import DEMO_V3


CFG = {"history": {"min_points": {
    "sma20": 20, "sma50": 50, "sma100": 100, "sma200": 200, "rsi14": 15, "macd": 35,
    "atr14": 15, "hv20": 21, "momentum20": 21, "correlation": 60}}}
CHECKED = {"asof_precision": "convention", "verification": {"status": "single_source"}}


def result_of(added=0, skipped=0, enriched=0, conflicts=(), breaks=(), excluded=()):
    """Expected result of append_from_report."""
    return {"added": added, "skipped": skipped, "enriched": enriched, "conflicts": list(conflicts),
            "breaks": list(breaks), "excluded": list(excluded)}


def daily_csv(rows, header="date,close"):
    """CSV text: the header, then one line per tuple of fictitious values."""
    return header + "\n" + "".join(",".join(str(v) for v in row) + "\n" for row in rows)


def edition(instrument, value, day, unit, **fields):
    """Fictitious report with one checked observation (markets_ext) of ``instrument``."""
    item = dict({"instrument": instrument, "value": value, "unit": unit, "data_type": "close",
                 "asof": day + "T21:00:00+00:00", "source_id": "FICT-A"}, **CHECKED)
    item.update(fields)
    return {"synthetic": False, "sources": [{"id": "FICT-A"}], "markets": [], "markets_ext": [item]}


def fictitious_report(**changes):
    """Minimal report with fictitious markets (only the keys history reads)."""
    report = {
        "synthetic": False,
        "sources": [
            {"id": "FICT-A", "url": "https://example.org/a", "retrieved_at": "2030-01-02T08:10:00+01:00"},
            {"id": "FICT-B", "url": "https://example.org/b"},
        ],
        "markets": [
            {"instrument": "Brent", "value": 80.5, "unit": "$/b", "data_type": "settlement",
             "contract": {"month": "2030-03", "exchange": "ICE"}, "asof": "2030-01-01T19:30:00+00:00",
             "collected_at": "2030-01-02T08:05:00+01:00", "source_id": "FICT-A", **CHECKED},
            {"instrument": "S&P 500", "value": 1000, "unit": "points", "data_type": "close",
             "asof": "2030-01-01T23:30:00-05:00", "source_id": "FICT-A", "asof_precision": "exact",
             "verification": {"status": "confirmed"}},
            {"instrument": "WTI", "value": None, "unit": "$/b", "asof": None, "source_id": None},
        ],
        "markets_ext": [
            {"instrument": "EUR/JPY FICTIF", "value": 150.25, "unit": "", "data_type": "spot",
             "asof": "2030-01-02T07:00:00+01:00", "source_id": "FICT-B", **CHECKED},
        ],
    }
    report.update(changes)
    return report


def write_csv(folder, name, text):
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    return path


class TestPaths(unittest.TestCase):
    def test_columns(self):
        self.assertEqual(COLUMNS, ["date", "close", "high", "low", "volume", "unit", "data_type",
                                   "contract", "source", "origin", "collected_at", "break"])

    def test_directory_from_config_and_override(self):
        cfg = {"history": {"dir": "hist_fictif"}}
        self.assertEqual(directory_from(cfg), Path.cwd() / "hist_fictif")
        self.assertEqual(directory_from(cfg, "autre"), Path.cwd() / "autre")
        absolute = Path(tempfile.gettempdir()) / "hist_abs"
        self.assertEqual(directory_from(cfg, absolute), absolute)

    def test_safe_file_name(self):
        folder = Path("d")
        self.assertEqual(file_for("EUR/USD", folder), folder / "EUR_USD.csv")
        self.assertEqual(file_for("S&P 500", folder), folder / "S_P_500.csv")
        self.assertEqual(file_for("US IG OAS", folder), folder / "US_IG_OAS.csv")
        self.assertEqual(file_for("a\\b:c", folder), folder / "a_b_c.csv")
        self.assertEqual(file_for("CON", folder), folder / "_CON.csv")
        for bad in ("", "  ", "..", "."):
            with self.assertRaisesRegex(ValueError, "Code d'instrument"):
                file_for(bad, folder)


class TestAppendFromReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "history"

    def tearDown(self):
        self.tmp.cleanup()

    def test_appends_valued_markets_and_ext(self):
        result = append_from_report(fictitious_report(), self.dir)
        self.assertEqual(result, result_of(added=3))
        self.assertEqual(load("WTI", self.dir), [])
        brent = load("Brent", self.dir)
        self.assertEqual(len(brent), 1)
        row = brent[0]
        self.assertEqual(row["date"], "2030-01-01")
        self.assertEqual(row["close"], 80.5)
        self.assertEqual(row["contract"], "2030-03")
        self.assertEqual(row["data_type"], "settlement")
        self.assertEqual(row["unit"], "$/b")
        self.assertEqual(row["source"], "FICT-A")
        self.assertEqual(row["origin"], "edition")
        self.assertEqual(row["collected_at"], "2030-01-02T08:05:00+01:00")
        self.assertIsNone(row["high"])
        self.assertIsNone(row["break"])
        self.assertEqual(load("EUR/JPY FICTIF", self.dir)[0]["close"], 150.25)

    def test_date_keeps_original_timezone(self):
        append_from_report(fictitious_report(), self.dir)
        self.assertEqual(load("S&P 500", self.dir)[0]["date"], "2030-01-01")

    def test_collected_at_falls_back_on_source(self):
        append_from_report(fictitious_report(), self.dir)
        self.assertEqual(load("S&P 500", self.dir)[0]["collected_at"], "2030-01-02T08:10:00+01:00")
        self.assertIsNone(load("EUR/JPY FICTIF", self.dir)[0]["collected_at"])

    def test_idempotent(self):
        append_from_report(fictitious_report(), self.dir)
        before = file_for("Brent", self.dir).read_bytes()
        result = append_from_report(fictitious_report(), self.dir)
        self.assertEqual(result, result_of(skipped=3))
        self.assertEqual(file_for("Brent", self.dir).read_bytes(), before)

    def test_conflict_keeps_existing(self):
        append_from_report(fictitious_report(), self.dir)
        report = fictitious_report()
        report["markets"][0]["value"] = 81.0
        result = append_from_report(report, self.dir)
        self.assertEqual(result["added"], 0)
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertIn("Brent", result["conflicts"][0])
        self.assertIn("2030-01-01", result["conflicts"][0])
        self.assertEqual(load("Brent", self.dir)[0]["close"], 80.5)

    def test_contract_change_is_a_break(self):
        append_from_report(fictitious_report(), self.dir)
        report = fictitious_report()
        report["markets"][0].update(value=79.0, asof="2030-01-02T19:30:00+00:00",
                                    contract={"month": "2030-04", "exchange": "ICE"})
        result = append_from_report(report, self.dir)
        self.assertEqual(result["breaks"], ["Brent"])
        rows = load("Brent", self.dir)
        self.assertEqual([r["break"] for r in rows], [None, "1"])

    def test_data_type_change_is_a_break(self):
        append_from_report(fictitious_report(), self.dir)
        report = fictitious_report()
        report["markets"][1].update(value=1001, asof="2030-01-02T23:30:00-05:00", data_type="intraday")
        self.assertEqual(append_from_report(report, self.dir)["breaks"], ["S&P 500"])

    def test_empty_previous_contract_is_not_a_break(self):
        csv_path = write_csv(self.tmp.name, "brent.csv", "date,close\n2029-12-31,80.0\n")
        import_csv("Brent", csv_path, self.dir)
        result = append_from_report(fictitious_report(), self.dir)
        self.assertEqual(result["breaks"], [])
        self.assertEqual([r["break"] for r in load("Brent", self.dir)], [None, None])

    def test_backfill_moves_the_break(self):
        report = fictitious_report()
        report["markets"][0]["asof"] = "2030-01-03T19:30:00+00:00"
        report["markets"][0]["contract"] = {"month": "2030-04", "exchange": "ICE"}
        append_from_report(fictitious_report(), self.dir)
        append_from_report(report, self.dir)
        middle = fictitious_report()
        middle["markets"][0].update(value=80.0, asof="2030-01-02T19:30:00+00:00",
                                    contract={"month": "2030-04", "exchange": "ICE"})
        self.assertEqual(append_from_report(middle, self.dir)["breaks"], ["Brent"])
        self.assertEqual([r["break"] for r in load("Brent", self.dir)], [None, "1", None])

    def test_synthetic_report_refused(self):
        with self.assertRaisesRegex(ValueError, "fictives"):
            append_from_report(fictitious_report(synthetic=True), self.dir)
        self.assertFalse(self.dir.exists())

    def test_demo_snapshot_shape(self):
        result = append_from_report(copy.deepcopy(DEMO_V3), self.dir, allow_synthetic=True)
        self.assertEqual(result["added"], 10)
        self.assertEqual(result["excluded"], ["Gold : non enregistré dans l'historique : "
                                              "heure d'observation estimée (asof_precision estimated)"])
        self.assertEqual(load("Gold", self.dir), [])
        self.assertEqual(load("Brent", self.dir)[0]["contract"], "2027-01")

    def test_invalid_timestamp(self):
        report = fictitious_report()
        report["markets"][0]["asof"] = "2030-01-01T19:30:00"
        with self.assertRaisesRegex(ValueError, "Fuseau"):
            append_from_report(report, self.dir)

    def test_non_numeric_value(self):
        report = fictitious_report()
        report["markets"][0]["value"] = "80,5"
        with self.assertRaisesRegex(ValueError, "Brent"):
            append_from_report(report, self.dir)

    def test_unchecked_values_are_excluded(self):
        cases = [({"data_type": "estimate"}, "valeur estimée (data_type estimate)"),
                 ({"asof_precision": "estimated"}, "heure d'observation estimée (asof_precision estimated)"),
                 ({"verification": {"status": "contradicted", "discrepancy": "écart fictif"}},
                  "valeur contredite (verification.status contradicted)"),
                 ({"verification": {"status": "unverified"}}, "valeur non vérifiée (verification.status unverified)"),
                 ({"verification": {"status": "estimated"}}, "valeur estimée (verification.status estimated)"),
                 ({"verification": None}, "statut de vérification absent")]
        for i, (fields, reason) in enumerate(cases):
            with self.subTest(reason=reason):
                folder = self.dir / str(i)
                result = append_from_report(edition("Gold", 2000.0, "2030-01-30", "$/oz", **fields), folder)
                self.assertEqual(result, result_of(excluded=["Gold : non enregistré dans l'historique : " + reason]))
                self.assertEqual(load("Gold", folder), [])
                self.assertIsNone(find_advice(result["excluded"][0]))

    def test_contradicted_estimate_is_excluded_with_every_reason(self):
        report = edition("Gold", 2000.0, "2030-01-30", "$/oz", data_type="estimate", asof_precision="estimated",
                         verification={"status": "contradicted"})
        report["markets"] = fictitious_report()["markets"]
        result = append_from_report(report, self.dir)
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["excluded"], [
            "Gold : non enregistré dans l'historique : valeur estimée (data_type estimate) ; heure d'observation "
            "estimée (asof_precision estimated) ; valeur contredite (verification.status contradicted)"])
        self.assertFalse(file_for("Gold", self.dir).exists())

    def test_confirmed_and_single_source_are_stored(self):
        for status in ("confirmed", "single_source"):
            report = edition("Gold", 2000.0, "2030-01-30", "$/oz", verification={"status": status})
            self.assertEqual(append_from_report(report, self.dir / status)["added"], 1)

    def test_unit_change_is_a_break(self):
        append_from_report(edition("US IG OAS", 0.95, "2030-01-01", "%"), self.dir)
        result = append_from_report(edition("US IG OAS", 95.0, "2030-01-02", "pb"), self.dir)
        self.assertEqual(result["breaks"], ["US IG OAS"])
        self.assertEqual([r["break"] for r in load("US IG OAS", self.dir)], [None, "1"])

    def test_same_close_completes_empty_fields(self):
        import_csv("Brent", write_csv(self.tmp.name, "b.csv", "date,close\n2030-01-01,80.5\n"), self.dir)
        result = append_from_report(fictitious_report(), self.dir)
        self.assertEqual((result["added"], result["skipped"], result["enriched"]), (2, 0, 1))
        row = load("Brent", self.dir)[0]
        self.assertEqual((row["contract"], row["data_type"], row["unit"]), ("2030-03", "settlement", "$/b"))
        self.assertEqual((row["source"], row["origin"]), ("b.csv", "user_csv"))      # provenance of the close kept
        roll = fictitious_report()
        roll["markets"][0].update(value=79.0, asof="2030-01-02T19:30:00+00:00",
                                  contract={"month": "2030-04", "exchange": "ICE"})
        self.assertEqual(append_from_report(roll, self.dir)["breaks"], ["Brent"])

    def test_same_close_never_overwrites(self):
        append_from_report(fictitious_report(), self.dir)
        report = fictitious_report()
        report["markets"][0]["contract"] = {"month": "2030-04", "exchange": "ICE"}
        result = append_from_report(report, self.dir)
        self.assertEqual((result["skipped"], result["enriched"]), (3, 0))
        self.assertEqual(result["conflicts"], ["Brent 2030-01-01 : champ contract existant « 2030-03 » conservé, "
                                               "nouvelle valeur « 2030-04 » ignorée (source FICT-A)"])
        self.assertEqual(load("Brent", self.dir)[0]["contract"], "2030-03")

    def test_spread_csv_without_unit_then_edition_in_pb(self):
        # finding: 29 closes in % without unit, then 95 pb: no silent mix of % and pb
        rows = [("2030-01-%02d" % (i + 1), "%.3f" % (0.901 + 0.001 * i)) for i in range(29)]
        import_csv("US IG OAS", write_csv(self.tmp.name, "oas.csv", daily_csv(rows)), self.dir)
        self.assertEqual(append_from_report(edition("US IG OAS", 95.0, "2030-01-30", "pb"), self.dir)["breaks"], [])
        summary = technical_summary(since_break(load("US IG OAS", self.dir)), "spread", CFG)
        self.assertIsNone(summary["momentum20"])
        self.assertIsNone(summary["hv20"])
        self.assertIn("Unité : 29 ligne(s) sans unité dans une série en pb : conversion en points de base "
                      "non vérifiable, indicateurs non calculés", summary["missing"])

    def test_spread_csv_in_percent_then_edition_in_pb_is_a_break(self):
        rows = [("2030-01-%02d" % (i + 1), "%.3f" % (0.901 + 0.001 * i)) for i in range(29)]
        import_csv("US IG OAS", write_csv(self.tmp.name, "oas.csv", daily_csv(rows)), self.dir, unit="%")
        result = append_from_report(edition("US IG OAS", 95.0, "2030-01-30", "pb"), self.dir)
        self.assertEqual(result["breaks"], ["US IG OAS"])
        segment = since_break(load("US IG OAS", self.dir))
        self.assertEqual([(r["date"], r["unit"]) for r in segment], [("2030-01-30", "pb")])
        self.assertIsNone(technical_summary(segment, "spread", CFG)["momentum20"])

    def test_atomic_write(self):
        append_from_report(fictitious_report(), self.dir)
        before = file_for("Brent", self.dir).read_bytes()
        report = fictitious_report()
        report["markets"][0]["asof"] = "2030-01-05T19:30:00+00:00"
        with mock.patch.object(history.os, "replace", side_effect=OSError("disque plein (fictif)")):
            with self.assertRaises(OSError):
                append_from_report(report, self.dir)
        self.assertEqual(file_for("Brent", self.dir).read_bytes(), before)
        self.assertEqual(sorted(p.suffix for p in self.dir.iterdir()), [".csv", ".csv", ".csv"])


class TestImportCsv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "history"

    def tearDown(self):
        self.tmp.cleanup()

    def csv(self, text, name="fictif.csv"):
        return write_csv(self.tmp.name, name, text)

    def test_full_columns(self):
        path = self.csv("date,close,high,low,volume\n2030-01-02,101.5,102,100.5,1200\n"
                        "2030-01-01,100,101,99,1000\n")
        self.assertEqual(import_csv("FICTIF", path, self.dir),
                         {"added": 2, "skipped": 0, "enriched": 0, "conflicts": []})
        rows = load("FICTIF", self.dir)
        self.assertEqual([r["date"] for r in rows], ["2030-01-01", "2030-01-02"])
        self.assertEqual((rows[1]["close"], rows[1]["high"], rows[1]["low"], rows[1]["volume"]),
                         (101.5, 102.0, 100.5, 1200.0))
        self.assertEqual(rows[0]["origin"], "user_csv")
        self.assertEqual(rows[0]["source"], "fictif.csv")

    def test_minimal_columns_bom_and_case(self):
        path = self.tmp.name + "/bom.csv"
        Path(path).write_text("﻿ Date , Close \n2030-01-01,-0.25\n", encoding="utf-8")
        import_csv("Taux fictif", path, self.dir, origin="official")
        row = load("Taux fictif", self.dir)[0]
        self.assertEqual((row["close"], row["high"], row["origin"]), (-0.25, None, "official"))

    def assertRejected(self, text, pattern):
        path = self.csv(text)
        with self.assertRaisesRegex(ValueError, pattern):
            import_csv("FICTIF", path, self.dir)
        self.assertEqual(load("FICTIF", self.dir), [])

    def test_header_errors(self):
        self.assertRejected("date,high\n2030-01-01,1\n", "close")
        self.assertRejected("date,close,adj_close\n2030-01-01,1,1\n", "adj_close")
        self.assertRejected("", "vide")
        self.assertRejected("date,close\n", "vide")

    def test_line_errors(self):
        self.assertRejected("date,close\n2030-01-01,1\n01/02/2030,2\n", "ligne 3.*date")
        self.assertRejected("date,close\n2030-02-30,1\n", "ligne 2.*date")
        self.assertRejected("date,close\n2030-01-01,1,5\n", "ligne 2")
        self.assertRejected("date,close\n2030-01-01,\"1,5\"\n", "ligne 2.*close")
        self.assertRejected("date,close\n2030-01-01,\n", "ligne 2.*close")
        self.assertRejected("date,close\n2030-01-01,nan\n", "ligne 2.*close")
        self.assertRejected("date,close,high,low\n2030-01-01,1,0.5,0.9\n", "ligne 2.*plus haut")
        self.assertRejected("date,close,volume\n2030-01-01,1,-5\n", "ligne 2.*volume")
        self.assertRejected("date,close\n2030-01-01,1\n2030-01-01,1\n", "ligne 3.*double")

    def test_merge_with_existing(self):
        import_csv("FICTIF", self.csv("date,close\n2030-01-01,100\n2030-01-02,101\n"), self.dir)
        result = import_csv("FICTIF", self.csv("date,close\n2030-01-01,100\n2030-01-02,105\n"
                                               "2030-01-03,102\n", "suite.csv"), self.dir)
        self.assertEqual((result["added"], result["skipped"], len(result["conflicts"])), (1, 1, 1))
        self.assertIn("2030-01-02", result["conflicts"][0])
        self.assertEqual([r["close"] for r in load("FICTIF", self.dir)], [100.0, 101.0, 102.0])

    def test_unit_parameter(self):
        import_csv("Taux fictif", self.csv("date,close\n2030-01-01,3.1\n"), self.dir, unit="%")
        self.assertEqual(load("Taux fictif", self.dir)[0]["unit"], "%")

    def test_unit_must_match_the_history(self):
        import_csv("FICTIF", self.csv("date,close\n2030-01-01,95\n"), self.dir, unit="pb")
        before = file_for("FICTIF", self.dir).read_bytes()
        with self.assertRaisesRegex(ValueError, r"unité % différente de celle de l'historique \(pb\)"):
            import_csv("FICTIF", self.csv("date,close\n2030-01-02,0.96\n", "pct.csv"), self.dir, unit="%")
        self.assertEqual(file_for("FICTIF", self.dir).read_bytes(), before)
        import_csv("FICTIF", self.csv("date,close\n2030-01-02,96\n", "pb.csv"), self.dir, unit="pb")
        self.assertEqual(len(load("FICTIF", self.dir)), 2)

    def test_reimported_ohlc_completes_an_edition_row(self):
        # finding: 30 OHLC lines, an edition (no high/low), then the same CSV with the edition day
        lines = [("2030-01-%02d" % d, 100 + d, 101 + d, 99 + d) for d in range(1, 31)]
        import_csv("Brent", self.csv(daily_csv(lines, "date,close,high,low")), self.dir)
        report = edition("Brent", 131.0, "2030-01-31", "$/b", data_type="settlement",
                         contract={"month": "2030-03", "exchange": "ICE"})
        self.assertEqual(append_from_report(report, self.dir)["added"], 1)
        before = technical_summary(since_break(load("Brent", self.dir)), "price", CFG)
        self.assertIsNone(before["atr14"])
        result = import_csv("Brent", self.csv(daily_csv(lines + [("2030-01-31", 131, 132, 130)],
                                                        "date,close,high,low"), "again.csv"), self.dir)
        self.assertEqual(result, {"added": 0, "skipped": 30, "enriched": 1, "conflicts": []})
        last = load("Brent", self.dir)[-1]
        self.assertEqual((last["high"], last["low"], last["origin"], last["contract"]),
                         (132.0, 130.0, "edition", "2030-03"))
        after = technical_summary(since_break(load("Brent", self.dir)), "price", CFG)
        self.assertIsNotNone(after["atr14"])
        self.assertNotIn("ATR : plus haut/plus bas non disponibles", after["missing"])

    def test_reimport_never_overwrites_high(self):
        import_csv("FICTIF", self.csv("date,close,high,low\n2030-01-01,100,102,99\n"), self.dir)
        result = import_csv("FICTIF", self.csv("date,close,high,low,volume\n2030-01-01,100,103,99,50\n",
                                               "suite.csv"), self.dir)
        self.assertEqual((result["skipped"], result["enriched"]), (0, 1))
        self.assertEqual(result["conflicts"], ["FICTIF 2030-01-01 : champ high existant « 102 » conservé, "
                                               "nouvelle valeur « 103 » ignorée (source suite.csv)"])
        row = load("FICTIF", self.dir)[0]
        self.assertEqual((row["high"], row["volume"]), (102.0, 50.0))

    def test_invalid_origin_and_missing_file(self):
        path = self.csv("date,close\n2030-01-01,1\n")
        with self.assertRaisesRegex(ValueError, "Origine"):
            import_csv("FICTIF", path, self.dir, origin="internet")
        with self.assertRaisesRegex(ValueError, "introuvable"):
            import_csv("FICTIF", Path(self.tmp.name) / "absent.csv", self.dir)


class TestLoadAndBreaks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, lines):
        file_for("FICTIF", self.dir).write_text(",".join(COLUMNS) + "\n" + "".join(lines), encoding="utf-8")

    def test_load_sorts_and_converts(self):
        self.write(["2030-01-02,2,,,,,,,,user_csv,,\n", "2030-01-01,1.5,2,1,10,%,close,,S,edition,,\n"])
        rows = load("FICTIF", self.dir)
        self.assertEqual([r["date"] for r in rows], ["2030-01-01", "2030-01-02"])
        self.assertEqual(rows[0]["close"], 1.5)
        self.assertEqual(rows[0]["volume"], 10.0)
        self.assertEqual(rows[0]["data_type"], "close")
        self.assertIsNone(rows[1]["unit"])
        self.assertIsNone(rows[1]["high"])

    def test_load_recomputes_breaks(self):
        # stored flags are not trusted: a break follows from a contract or data type change only
        self.write(["2030-01-01,1,,,,,close,,S,edition,,1\n", "2030-01-02,2,,,,,settlement,2030-03,S,edition,,\n"])
        self.assertEqual([r["break"] for r in load("FICTIF", self.dir)], [None, "1"])

    def test_load_accepts_missing_optional_columns(self):
        file_for("FICTIF", self.dir).write_text("date,close,contract\n2030-01-02,2,2030-04\n2030-01-01,1,2030-03\n",
                                                encoding="utf-8")
        rows = load("FICTIF", self.dir)
        self.assertEqual([(r["close"], r["high"], r["break"]) for r in rows], [(1.0, None, None), (2.0, None, "1")])
        self.assertEqual(set(rows[0]), set(COLUMNS))

    def test_load_rejects_corrupt_file(self):
        self.write(["2030-01-01,abc,,,,,,,,user_csv,,\n"])
        with self.assertRaisesRegex(ValueError, "ligne 2"):
            load("FICTIF", self.dir)
        file_for("FICTIF", self.dir).write_text("jour,close\n2030-01-01,1\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "colonnes date et close"):
            load("FICTIF", self.dir)
        file_for("FICTIF", self.dir).write_bytes("date,close,source\n2030-01-01,1,Société\n".encode("cp1252"))
        with self.assertRaisesRegex(ValueError, "encodage UTF-8"):
            load("FICTIF", self.dir)

    def test_load_unit_change_is_a_break(self):
        self.write(["2030-01-01,0.95,,,,%,close,,S,edition,,\n", "2030-01-02,95,,,,,,,S,user_csv,,\n",
                    "2030-01-03,96,,,,pb,close,,S,edition,,\n"])
        self.assertEqual([r["break"] for r in load("FICTIF", self.dir)], [None, None, "1"])

    def test_until(self):
        rows = [{"date": "2030-01-0" + str(d), "break": None} for d in range(1, 8)]
        self.assertEqual(until(rows, "2030-01-03"), rows[:3])
        self.assertEqual(until(rows, "2029-12-31"), [])
        for bad in ("03/01/2030", "2030-01-32", ""):
            with self.assertRaisesRegex(ValueError, "Date de coupure invalide"):
                until(rows, bad)

    def test_until_before_since_break(self):
        # a roll after the cutoff must not hide the closes known at the cutoff
        self.write(["2030-01-0%d,%d,,,,$/b,settlement,%s,S,edition,,\n" % (d, 80 + d, "2030-03" if d < 5 else "2030-04")
                    for d in range(1, 10)])
        rows = load("FICTIF", self.dir)
        segment = since_break(until(rows, "2030-01-03"))
        self.assertEqual([r["date"] for r in segment], ["2030-01-01", "2030-01-02", "2030-01-03"])
        summary = technical_summary(segment, "price", CFG, until="2030-01-03")
        self.assertEqual(summary["last_date"], "2030-01-03")
        with self.assertRaisesRegex(ValueError, "postérieure à la date de coupure"):
            technical_summary(since_break(rows), "price", CFG, until="2030-01-03")

    def test_since_break(self):
        rows = [{"date": str(i), "break": "1" if i in (2, 5) else None} for i in range(8)]
        self.assertEqual(since_break(rows), rows[5:])
        plain = [{"date": "a", "break": None}, {"date": "b", "break": None}]
        self.assertEqual(since_break(plain), plain)
        self.assertEqual(since_break([]), [])


class TestCommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = str(Path(self.tmp.name) / "history")
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop("MI_CONFIG", None)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_import_then_show(self):
        lines = ["date,close"] + ["2030-01-%02d,%s" % (d, 100 + d) for d in range(1, 13)]
        path = write_csv(self.tmp.name, "fictif.csv", "\n".join(lines) + "\n")
        code, out, _ = self.run_main(["import", "--instrument", "S&P 500", "--csv", str(path), "--dir", self.dir])
        self.assertEqual(code, 0)
        self.assertIn("12", out)
        code, out, _ = self.run_main(["show", "--instrument", "S&P 500", "--dir", self.dir])
        self.assertEqual(code, 0)
        self.assertIn("12 lignes", out)
        self.assertIn("2030-01-01", out)
        self.assertIn("2030-01-12", out)
        self.assertIn("Ruptures : aucune", out)
        self.assertIn("MM200 : historique insuffisant (n = 12, 200 requis)", out)
        self.assertIsNone(find_advice(out))

    def test_show_rate_uses_configured_kind(self):
        lines = ["date,close"] + ["2030-01-%02d,%s" % (d, 3 + d / 100) for d in range(1, 31)]
        path = write_csv(self.tmp.name, "taux.csv", "\n".join(lines) + "\n")
        self.run_main(["import", "--instrument", "UST 10Y", "--csv", str(path), "--dir", self.dir])
        code, out, _ = self.run_main(["show", "--instrument", "UST 10Y", "--dir", self.dir])
        self.assertEqual(code, 0)
        self.assertIn("pb", out)
        self.assertIsNone(find_advice(out))

    def test_show_reports_breaks(self):
        append_from_report(fictitious_report(), self.dir)
        report = fictitious_report()
        report["markets"][0].update(value=79.0, asof="2030-01-02T19:30:00+00:00",
                                    contract={"month": "2030-04", "exchange": "ICE"})
        append_from_report(report, self.dir)
        code, out, _ = self.run_main(["show", "--instrument", "Brent", "--dir", self.dir])
        self.assertEqual(code, 0)
        self.assertIn("Ruptures : 1 (2030-01-02) ; indicateurs calculés depuis le 2030-01-02 (n = 1)", out)
        self.assertIn("MM20 : historique insuffisant (n = 1, 20 requis)", out)

    def test_show_kind_note_and_option(self):
        path = write_csv(self.tmp.name, "fictif.csv", "date,close\n2030-01-01,1.5\n")
        self.run_main(["import", "--instrument", "FICTIF", "--csv", str(path), "--dir", self.dir])
        _, out, _ = self.run_main(["show", "--instrument", "FICTIF", "--dir", self.dir])
        self.assertIn("nature non configurée", out)
        _, out, _ = self.run_main(["show", "--instrument", "FICTIF", "--dir", self.dir, "--kind", "rate"])
        self.assertIn("Nature : taux (variations en pb)", out)
        self.assertNotIn("nature non configurée", out)

    def test_import_uses_the_configured_unit(self):
        path = write_csv(self.tmp.name, "taux.csv", "date,close\n2030-01-01,3.1\n")
        code, out, _ = self.run_main(["import", "--instrument", "UST 10Y", "--csv", str(path), "--dir", self.dir])
        self.assertEqual(code, 0)
        self.assertIn("Unité : % (configuration de l'instrument", out)
        self.assertEqual(load("UST 10Y", self.dir)[0]["unit"], "%")

    def test_import_unit_follows_the_history_then_the_option(self):
        append_from_report(edition("US IG OAS", 95.0, "2030-01-01", "pb"), self.dir)
        path = write_csv(self.tmp.name, "oas.csv", "date,close\n2030-01-02,0.96\n")
        code, _, err = self.run_main(["import", "--instrument", "US IG OAS", "--csv", str(path),
                                      "--dir", self.dir, "--unit", "%"])
        self.assertEqual(code, 1)
        self.assertIn("unité % différente de celle de l'historique (pb)", err)
        code, out, _ = self.run_main(["import", "--instrument", "US IG OAS", "--csv", str(path), "--dir", self.dir])
        self.assertEqual(code, 0)
        self.assertIn("Unité : pb (reprise de l'historique", out)

    def test_show_until(self):
        lines = ["date,close"] + ["2030-01-%02d,%s" % (d, 100 + d) for d in range(1, 13)]
        path = write_csv(self.tmp.name, "fictif.csv", "\n".join(lines) + "\n")
        self.run_main(["import", "--instrument", "S&P 500", "--csv", str(path), "--dir", self.dir])
        code, out, _ = self.run_main(["show", "--instrument", "S&P 500", "--dir", self.dir, "--until", "2030-01-05"])
        self.assertEqual(code, 0)
        self.assertIn("5 lignes, du 2030-01-01 au 2030-01-05", out)
        self.assertIn("Dernière valeur : 105,00 au 2030-01-05", out)
        self.assertNotIn("2030-01-12", out)
        code, _, err = self.run_main(["show", "--instrument", "S&P 500", "--dir", self.dir, "--until", "2029-12-31"])
        self.assertEqual(code, 1)
        self.assertIn("Aucun historique", err)
        code, _, err = self.run_main(["show", "--instrument", "S&P 500", "--dir", self.dir, "--until", "05/01/2030"])
        self.assertEqual(code, 1)
        self.assertIn("Date de coupure invalide", err)

    def test_show_prints_notes(self):
        lines = ["date,close"] + ["2030-01-%02d,%s" % (d, 100 + d) for d in range(1, 6)]
        lines += ["2030-02-%02d,%s" % (d, 100 + d) for d in range(1, 4)]
        path = write_csv(self.tmp.name, "fictif.csv", "\n".join(lines) + "\n")
        self.run_main(["import", "--instrument", "S&P 500", "--csv", str(path), "--dir", self.dir])
        _, out, _ = self.run_main(["show", "--instrument", "S&P 500", "--dir", self.dir])
        self.assertIn("Note : Écart de 27 j entre le 2030-01-05 et le 2030-02-01", out)
        self.assertIsNone(find_advice(out))

    def test_show_unknown_history(self):
        code, _, err = self.run_main(["show", "--instrument", "Inconnu", "--dir", self.dir])
        self.assertEqual(code, 1)
        self.assertIn("Aucun historique", err)

    def test_import_error_message(self):
        path = write_csv(self.tmp.name, "faux.csv", "date,close\n2030-01-01,abc\n")
        code, _, err = self.run_main(["import", "--instrument", "FICTIF", "--csv", str(path), "--dir", self.dir])
        self.assertEqual(code, 1)
        self.assertIn("Erreur", err)
        self.assertIn("ligne 2", err)


if __name__ == "__main__":
    unittest.main()
