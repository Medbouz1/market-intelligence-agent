"""The learning block as of an edition's cutoff (roadmap phase 7): no forecast, resolution or price known later.

Fictitious data only, temporary folders.
"""
import contextlib
import copy
import io
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from market_intelligence import cli, config, history, learning
from market_intelligence.config import load_config, reset_cache
from market_intelligence.engine import parse_time

from tests.helpers import DEMO_V3
from tests.test_schema_v3 import with_scenarios

_ENV = mock.patch.dict(os.environ)


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def cfg(min_resolved=20):
    c = copy.deepcopy(load_config())
    c["ledger"].update(min_resolved=min_resolved, cost_bps=0)
    return c


def forecasts(day, probabilities=(55, 25, 20), horizon=None, created=None, risk=1, asof=True):
    """The three records of one group as ``learning.record`` writes them."""
    end = horizon or (date.fromisoformat(day) + timedelta(days=7)).isoformat()
    records = []
    for key, p in zip(learning.SCENARIO_KEYS, probabilities):
        record = {"forecast_id": learning.forecast_id(day, risk, key), "edition_date": day, "risk_index": risk,
                  "risk_title": "EXEMPLE FICTIF", "scenario": key, "probability": p, "horizon_end": end,
                  "created_at": created or day + "T08:27:00+01:00"}
        if asof:
            record["edition_asof"] = day + "T08:00:00+01:00"
        records.append(record)
    return records


def resolution(day, outcome="central", resolved="2026-11-20T18:00:00+01:00", recorded="2026-11-21", risk=1, **extra):
    fid = learning.forecast_id(day, risk, "central")
    return {"forecast_id": fid, "group": learning.group_of(fid), "outcome": outcome, "resolved_at": resolved,
            "evidence": "EXEMPLE FICTIF", "source_ids": ["FIC"], "recorded_edition": recorded} | extra


def hypothesis(day, horizon, created=None, instrument="Brent", level=80.0, index=1):
    return {"hypothesis_id": learning.hypothesis_id(day, index), "edition_date": day, "asset": "EXEMPLE FICTIF",
            "instrument": instrument, "expected_move": "hausse", "reference_level": level, "reference_asof": None,
            "reference_data_type": None, "reference_contract": None, "horizon_end": horizon,
            "created_at": created or day + "T08:27:00+01:00"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ledger, self.hist = self.root / "ledger", self.root / "history"
        self.ledger.mkdir()
        self.hist.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, records):
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        (self.ledger / name).write_text(text, encoding="utf-8")

    def prices(self, code, rows):
        """History file: (date, close, collected_at)."""
        lines = [",".join(history.COLUMNS)]
        for day, close, collected in rows:
            row = dict.fromkeys(history.COLUMNS, "") | {"date": day, "close": str(close), "origin": "edition",
                                                          "collected_at": collected or ""}
            lines.append(",".join(row[c] for c in history.COLUMNS))
        history.file_for(code, self.hist).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def block(self, asof, min_resolved=20):
        return learning.block(self.ledger, self.hist, cfg(min_resolved), asof)


class TestForecasts(Base):
    def test_only_earlier_editions_count(self):
        self.write("forecasts.jsonl", forecasts("2026-11-10") + forecasts("2026-11-12") + forecasts("2026-11-13"))
        self.assertEqual(self.block("2026-11-12T08:00:00+01:00")["score"]["n_groups"], 1)
        self.assertEqual(self.block("2026-11-13T08:00:00+01:00")["score"]["n_groups"], 2)
        self.assertEqual(learning.score(self.ledger, cfg())["n_groups"], 3)             # without asof: the whole ledger

    def test_forecast_recorded_after_the_cutoff(self):
        """Edition of the 10th produced late, on the 14th: the edition of the 12th could not know it."""
        self.write("forecasts.jsonl", forecasts("2026-11-10", created="2026-11-14T09:00:00+01:00"))
        self.assertEqual(self.block("2026-11-12T08:00:00+01:00")["score"]["n_groups"], 0)
        self.assertEqual(self.block("2026-11-17T08:00:00+01:00")["score"]["n_groups"], 1)

    def test_records_of_an_earlier_version(self):
        self.write("forecasts.jsonl", forecasts("2026-11-10", asof=False))
        self.assertEqual(self.block("2026-11-10T08:00:00+01:00")["score"]["n_groups"], 0)
        self.assertEqual(self.block("2026-11-11T08:00:00+01:00")["score"]["n_groups"], 1)

    def test_time_zones_are_compared_not_texts(self):
        records = [dict(r, edition_asof="2026-11-12T06:59:00+00:00") for r in forecasts("2026-11-12")]
        self.write("forecasts.jsonl", [dict(r, created_at="2026-11-12T07:30:00+01:00") for r in records])
        self.assertEqual(self.block("2026-11-12T08:00:00+01:00")["score"]["n_groups"], 1)        # 07:59 in Paris

    def test_the_due_groups_of_an_edition_carry_what_settles_them(self):
        records = [r | {"reference_levels": {"VIX": 15.2}} for r in forecasts("2026-11-10", horizon="2026-11-17")]
        records[1]["triggers"] = [{"indicator": "VIX, clôture", "condition": "sous 15,2"}]
        self.write("forecasts.jsonl", records)
        row = self.block("2026-11-20T08:00:00+01:00")["due"][0]
        self.assertEqual((row["issued_at"], row["reference_levels"]), ("2026-11-10T08:00:00+01:00", {"VIX": 15.2}))
        self.assertEqual([t["scenario"] for t in row["trajectories"]], list(learning.SCENARIO_KEYS))
        self.assertEqual(row["trajectories"][1], {"scenario": "favorable", "horizon_end": "2026-11-17", "invalidation": None,
                                                  "triggers": [{"indicator": "VIX, clôture", "condition": "sous 15,2"}]})

    def test_due_list(self):
        self.write("forecasts.jsonl", forecasts("2026-11-10", horizon="2026-11-17"))
        self.write("resolutions.jsonl", [resolution("2026-11-10", recorded="2026-11-21")])
        self.assertEqual([g["group"] for g in self.block("2026-11-20T08:00:00+01:00")["due"]], ["2026-11-10:r1"])
        self.assertEqual(self.block("2026-11-16T08:00:00+01:00")["due"], [])
        self.assertEqual(self.block("2026-11-23T08:00:00+01:00")["due"], [])                     # resolved by then

    def test_invalid_date(self):
        self.write("forecasts.jsonl", [dict(r, edition_asof="hier") for r in forecasts("2026-11-10")])
        with self.assertRaisesRegex(ValueError, "Registre : edition_asof invalide pour 2026-11-10:r1:central"):
            self.block("2026-11-20T08:00:00+01:00")


class TestResolutions(Base):
    def test_resolved_or_recorded_after_the_cutoff(self):
        self.write("forecasts.jsonl", forecasts("2026-11-10"))
        self.write("resolutions.jsonl", [resolution("2026-11-10", resolved="2026-11-20T18:00:00+01:00",
                                                    recorded="2026-11-23")])
        counts = {day: self.block("2026-11-" + day + "T08:00:00+01:00")["score"]["n_resolved"]
                  for day in ("20", "21", "23", "24")}
        # resolved on the 20th at 18:00, recorded by the edition of the 23rd: known from the 24th on
        self.assertEqual(counts, {"20": 0, "21": 0, "23": 0, "24": 1})

    def test_recording_time_when_known(self):
        self.write("forecasts.jsonl", forecasts("2026-11-10"))
        self.write("resolutions.jsonl", [resolution("2026-11-10", recorded="2026-11-21",
                                                    recorded_at="2026-11-25T09:00:00+01:00")])
        self.assertEqual(self.block("2026-11-24T08:00:00+01:00")["score"]["n_resolved"], 0)
        self.assertEqual(self.block("2026-11-26T08:00:00+01:00")["score"]["n_resolved"], 1)

    def test_recorded_lines_carry_their_recording_time(self):
        day = "2026-11-10"
        self.write("forecasts.jsonl", forecasts(day))
        report = {"edition": {"asof": "2026-11-21T08:00:00+01:00"}, "generated_at": "2026-11-21T08:27:00+01:00",
                  "synthetic": True, "sources": [{"id": "FIC"}],
                  "resolutions": [{"forecast_id": learning.forecast_id(day, 1, "central"), "outcome": "central",
                                   "resolved_at": "2026-11-20T18:00:00+01:00", "evidence": "EXEMPLE FICTIF",
                                   "source_ids": ["FIC"]}]}
        learning.record_resolutions(report, self.ledger, allow_synthetic=True)
        line = json.loads((self.ledger / "resolutions.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((line["recorded_edition"], line["recorded_at"]), ("2026-11-21", "2026-11-21T08:27:00+01:00"))
        self.assertEqual(self.block("2026-11-21T08:00:00+01:00")["score"]["n_resolved"], 0)      # its own edition
        self.assertEqual(self.block("2026-11-23T08:00:00+01:00")["score"]["n_resolved"], 1)


class TestPrices(Base):
    def setUp(self):
        super().setUp()
        self.write("hypotheses.jsonl", [hypothesis("2026-11-10", "2026-11-17")])

    def test_close_of_the_cutoff_day_is_not_known_yet(self):
        self.prices("Brent", [("2026-11-09", 80, None), ("2026-11-17", 84, None)])
        early = self.block("2026-11-17T08:00:00+01:00", min_resolved=1)["hypotheses"]
        self.assertEqual((early["n"], early["pending"]), (0, 1))
        later = self.block("2026-11-18T08:00:00+01:00", min_resolved=1)["hypotheses"]
        self.assertEqual((later["n"], later["pending"]), (1, 0))
        self.assertAlmostEqual(later["mean_return_pct"], 5.0)

    def test_close_collected_after_the_cutoff(self):
        self.prices("Brent", [("2026-11-09", 80, "2026-11-10T08:15:00+01:00"),
                              ("2026-11-17", 84, "2026-11-20T08:15:00+01:00")])
        self.assertEqual(self.block("2026-11-19T08:00:00+01:00", 1)["hypotheses"]["pending"], 1)
        self.assertEqual(self.block("2026-11-21T08:00:00+01:00", 1)["hypotheses"]["n"], 1)

    def test_invalid_collection_time(self):
        self.prices("Brent", [("2026-11-09", 80, None), ("2026-11-17", 84, "hier")])
        with self.assertRaisesRegex(ValueError, "Historique Brent : collected_at invalide"):
            self.block("2026-11-21T08:00:00+01:00")

    def test_hypothesis_of_the_edition_itself_or_recorded_later(self):
        self.prices("Brent", [("2026-11-17", 84, None)])
        self.assertEqual(self.block("2026-11-10T08:00:00+01:00")["hypotheses"]["not_due"], 0)
        self.assertEqual(self.block("2026-11-11T08:00:00+01:00")["hypotheses"]["not_due"], 1)
        self.write("hypotheses.jsonl", [hypothesis("2026-11-10", "2026-11-17", created="2026-11-30T09:00:00+01:00")])
        self.assertEqual(self.block("2026-11-20T08:00:00+01:00", 1)["hypotheses"]["n"], 0)

    def test_without_asof_nothing_changes(self):
        self.prices("Brent", [("2026-11-09", 80, None), ("2026-11-17", 84, "2026-12-30T08:15:00+01:00")])
        e = learning.evaluate_hypotheses(self.ledger, self.hist, cfg(1), "2026-11-17")
        self.assertEqual(e["n"], 1)


class TestThreshold(Base):
    """Below ``min_resolved`` resolutions, no score in the block carried by the report (JSON included)."""

    def fill(self, count):
        days = ["2026-10-%02d" % d for d in range(1, count + 1)]
        self.write("forecasts.jsonl", [r for day in days for r in forecasts(day)])
        self.write("resolutions.jsonl", [resolution(day, resolved="2026-10-30T18:00:00+01:00", recorded="2026-11-02")
                                         for day in days])

    def test_scores_removed_below_the_threshold(self):
        self.fill(19)
        s = self.block("2026-11-20T08:00:00+01:00")["score"]
        for key in ("brier", "log_loss", "hit_rate", "calibration"):
            self.assertNotIn(key, s)
        self.assertEqual((s["n_resolved"], s["sufficient"]), (19, False))
        self.assertIn("n = 19 < 20", s["message"])

    def test_threshold_counts_resolutions(self):
        """19 resolutions are 57 scenarios: still below 20. The twentieth resolution opens the scores."""
        self.fill(20)
        s = self.block("2026-11-20T08:00:00+01:00")["score"]
        self.assertTrue(s["sufficient"])
        self.assertIsNotNone(s["brier"])
        self.assertTrue(s["calibration"])

    def test_hypotheses(self):
        self.write("hypotheses.jsonl", [hypothesis("2026-11-10", "2026-11-17"),
                                        hypothesis("2026-11-10", "2026-11-17", instrument="UST 2Y", level=3.0, index=2)])
        self.prices("Brent", [("2026-11-17", 84, None)])
        self.prices("UST 2Y", [("2026-11-17", 3.1, None)])
        e = self.block("2026-11-20T08:00:00+01:00")["hypotheses"]
        for key in ("mean_return_pct", "hit_rate", "volatility_pct", "max_drawdown_pct", "returns"):
            self.assertNotIn(key, e)
        for key in ("mean_change_pb", "hit_rate", "items"):
            self.assertNotIn(key, e["rate_moves"])
        self.assertEqual((e["n"], e["rate_moves"]["n"]), (1, 1))
        self.assertIn("Échantillon insuffisant", e["message"])
        full = self.block("2026-11-20T08:00:00+01:00", min_resolved=1)["hypotheses"]
        self.assertAlmostEqual(full["mean_return_pct"], 5.0)
        self.assertAlmostEqual(full["rate_moves"]["mean_change_pb"], 10.0)
        self.assertEqual(len(full["returns"]), 1)


class TestRegeneration(Base):
    """An old edition regenerated later gives the same learning block."""

    def edition(self, day, resolutions=()):
        snapshot = with_scenarios(DEMO_V3)
        snapshot["synthetic"] = False
        text = json.dumps(snapshot)
        delta = (date.fromisoformat(day) - date(2026, 11, 16)).days
        for back in range(40, -40, -1):                  # shift every date, one pass, through placeholders
            old = date(2026, 11, 16) + timedelta(days=back)
            text = text.replace(old.isoformat(), "@%d@" % back)
        for back in range(40, -40, -1):
            text = text.replace("@%d@" % back, (date(2026, 11, 16) + timedelta(days=back + delta)).isoformat())
        snapshot = json.loads(text)
        snapshot["resolutions"] = list(resolutions)
        return snapshot

    def run_cli(self, snapshot, out, now):
        path = self.root / "snapshot.json"
        path.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        argv = ["--input", str(path), "--out", str(self.root / out), "--history-dir", str(self.hist),
                "--ledger-dir", str(self.ledger)]
        with mock.patch.object(cli, "_now", return_value=parse_time(now)), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(argv), 0)
        report = json.loads((self.root / out / "market_intelligence.json").read_text(encoding="utf-8"))
        return report["analytics"]["learning"]

    def test_same_block_at_first_and_later(self):
        first = self.edition("2026-11-16")
        self.run_cli(first, "a", "2026-11-16T08:27:00+01:00")
        second = self.edition("2026-11-17")
        before = self.run_cli(second, "b", "2026-11-17T08:27:00+01:00")
        self.assertEqual(before["score"]["n_groups"], 3)                 # the three risks of the first edition
        third = self.edition("2026-11-18", [{
            "forecast_id": "2026-11-16:r1:central", "outcome": "central", "resolved_at": "2026-11-17T18:00:00+01:00",
            "evidence": "EXEMPLE FICTIF : indice fictif publié", "source_ids": [first["sources"][0]["id"]]}])
        self.run_cli(third, "c", "2026-11-18T08:27:00+01:00")
        self.assertEqual(self.run_cli(second, "d", "2026-11-30T09:00:00+01:00"), before)
        after = self.run_cli(self.edition("2026-11-19"), "e", "2026-11-19T08:27:00+01:00")
        self.assertEqual((after["score"]["n_groups"], after["score"]["n_resolved"]), (9, 1))
        self.assertNotIn("brier", after["score"])


if __name__ == "__main__":
    unittest.main()
