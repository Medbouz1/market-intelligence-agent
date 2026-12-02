"""Command line: reports, generated_at, history and ledger recording. Fictitious data, temporary folders only."""
import contextlib
import copy
import importlib
import io
import json
import os
import tempfile
import tomllib
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import market_intelligence
from market_intelligence import cli, config, history, history_series
from market_intelligence.config import reset_cache
from market_intelligence.engine import parse_time
from market_intelligence.fmt import PARIS

from tests.helpers import DEMO, DEMO_V3, DEMO_V4, DEMO_V5, failed_edition, to_v04
from tests.test_schema_v3 import with_scenarios

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = ("market_intelligence.json", "market_intelligence.md", "market_intelligence.pdf")
_ENV = mock.patch.dict(os.environ)

OPPORTUNITIES = {"status": "some", "items": [{
    "asset": "Brent (contrat fictif janvier 2027)", "instrument": "Brent",
    "thesis": "EXEMPLE FICTIF : un repli des stocks pourrait soutenir le baril",
    "expected_move": "hausse", "reference_level": 80,
    "conditions": "EXEMPLE FICTIF : stocks hebdomadaires en baisse deux semaines de suite",
    "risks": "EXEMPLE FICTIF : hausse de la production des pays producteurs",
    "invalidation": "EXEMPLE FICTIF : clôture sous 75 $ avant l'horizon",
    "horizon_end": "2026-11-30", "source_ids": ["DEMO-PRESS"]}]}


def setUpModule():
    _ENV.start()
    os.environ.pop(config.ENV_VAR, None)
    reset_cache()


def tearDownModule():
    _ENV.stop()
    reset_cache()


def real_edition():
    """The fictitious 0.3 demo flagged as real (synthetic false), with scenarios and a market hypothesis."""
    d = with_scenarios(DEMO_V3)
    d["synthetic"] = False
    d["opportunities"] = copy.deepcopy(OPPORTUNITIES)
    return d


def contents(folder):
    """{relative path: bytes} of every file under ``folder``; None when the folder does not exist."""
    folder = Path(folder)
    if not folder.exists():
        return None
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def lines(path):
    return [line for line in Path(path).read_text(encoding="utf-8").split("\n") if line.strip()]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.out, self.hist, self.ledger = self.root / "reports", self.root / "history", self.root / "ledger"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, snapshot, *options, folders=True):
        """(exit code, standard output) of the CLI on ``snapshot``, history and ledger in the temporary folder."""
        path = self.root / "snapshot.json"
        path.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        argv = ["--input", str(path), "--out", str(self.out)]
        if folders:
            argv += ["--history-dir", str(self.hist), "--ledger-dir", str(self.ledger)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(argv + list(options))
        return code, out.getvalue()

    def run_failing(self, snapshot, *options):
        """(exit status, standard error) of a refused run."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as cm:
            self.run_cli(snapshot, *options)
        return cm.exception.code, err.getvalue()

    def report(self):
        return json.loads((self.out / "market_intelligence.json").read_text(encoding="utf-8"))

    def assertOutputs(self):
        for name in OUTPUTS:
            self.assertTrue((self.out / name).is_file(), name)

    def assertNothingRecorded(self):
        self.assertIsNone(contents(self.hist))
        self.assertIsNone(contents(self.ledger))


class TestSyntheticEdition(Base):
    def test_refused_without_the_flag(self):
        status, err = self.run_failing(copy.deepcopy(DEMO_V3))
        self.assertEqual(status, 2)
        self.assertIn("DONNÉES FICTIVES", err)
        self.assertFalse(self.out.exists())

    def test_reports_written_history_and_ledger_never(self):
        for snapshot in (DEMO_V3, DEMO):
            with self.subTest(version=snapshot["schema_version"]):
                code, text = self.run_cli(copy.deepcopy(snapshot), "--allow-synthetic")
                self.assertEqual(code, 0)
                self.assertOutputs()
                self.assertNothingRecorded()
                self.assertIn("Édition fictive", text)

    def test_existing_folders_stay_untouched(self):
        self.hist.mkdir()
        self.ledger.mkdir()
        snapshot = with_scenarios(DEMO_V3)          # forecasts would be recorded for a real edition
        self.assertEqual(self.run_cli(snapshot, "--allow-synthetic")[0], 0)
        self.assertEqual((contents(self.hist), contents(self.ledger)), ({}, {}))


class TestGeneratedAt(Base):
    def test_set_by_the_cli(self):
        for snapshot in (DEMO_V3, DEMO):
            with self.subTest(version=snapshot["schema_version"]):
                before = datetime.now(PARIS).replace(microsecond=0)
                self.run_cli(copy.deepcopy(snapshot), "--allow-synthetic")
                report = self.report()
                generated = parse_time(report["generated_at"])
                self.assertTrue(before <= generated <= datetime.now(PARIS), report["generated_at"])
                self.assertEqual(generated.utcoffset(), generated.astimezone(PARIS).utcoffset())
                self.assertEqual(report["code_version"], market_intelligence.__version__)

    def test_never_taken_from_the_snapshot(self):
        snapshot = copy.deepcopy(DEMO_V3)
        snapshot.update(generated_at="2000-01-01T08:00:00+01:00", code_version="9.9.9")
        self.run_cli(snapshot, "--allow-synthetic")
        report = self.report()
        self.assertNotEqual(report["generated_at"], "2000-01-01T08:00:00+01:00")
        self.assertEqual(report["code_version"], market_intelligence.__version__)


class TestRealEdition(Base):
    def test_records_history_and_ledger(self):
        code, text = self.run_cli(real_edition())
        self.assertEqual(code, 0)
        self.assertOutputs()
        ust = history.load("UST 2Y", self.hist)
        self.assertEqual([(r["date"], r["close"], r["origin"]) for r in ust], [("2026-11-13", 3.0, "edition")])
        self.assertTrue(history.file_for("S&P 500", self.hist).is_file())
        self.assertEqual(history.load("Gold", self.hist), [])          # estimated observation time: excluded
        self.assertEqual(len(lines(self.ledger / "forecasts.jsonl")), 9)
        self.assertEqual(len(lines(self.ledger / "hypotheses.jsonl")), 1)
        self.assertIn("9 anticipation(s) ajoutée(s)", text)
        self.assertIn("1 hypothèse(s) de marché ajoutée(s)", text)
        self.assertIn("Gold : non enregistré dans l'historique", text)
        forecast = json.loads(lines(self.ledger / "forecasts.jsonl")[0])
        self.assertEqual(forecast["created_at"], self.report()["generated_at"])

    def test_idempotent_on_two_runs(self):
        first_code, first = self.run_cli(real_edition())
        recorded = (contents(self.hist), contents(self.ledger))
        first_learning = self.report()["analytics"]["learning"]
        second_code, second = self.run_cli(real_edition())
        self.assertEqual((first_code, second_code), (0, 0))
        self.assertEqual((contents(self.hist), contents(self.ledger)), recorded)
        self.assertIn("0 anticipation(s) ajoutée(s) (9 déjà enregistrée(s))", second)
        self.assertIn("0 ligne(s) ajoutée(s)", second)
        self.assertNotEqual(first, second)
        # the ledger folder exists from the second run on: the evaluation block reaches the report
        self.assertIsNone(first_learning)
        self.assertEqual(sorted(self.report()["analytics"]["learning"]), ["due", "hypotheses", "score"])
        self.assertEqual(self.report()["analytics"]["learning"]["due"], [])

    def test_local_history_feeds_the_report(self):
        csv_path = self.root / "ust2y.csv"
        days = [d for d in (datetime(2026, 10, 1 + i).date() for i in range(31)) if d.weekday() < 5]
        csv_path.write_text("date,close\n" + "".join(d.isoformat() + "," + str(3 + 0.01 * (i % 3)) + "\n"
                                                     for i, d in enumerate(days)), encoding="utf-8")
        history.import_csv("UST 2Y", csv_path, self.hist, unit="%")
        self.run_cli(real_edition())
        technicals = self.report()["analytics"]["technicals"]
        self.assertEqual((technicals["UST 2Y"]["n"], technicals["UST 2Y"]["last_date"]), (len(days), "2026-10-30"))

    def test_a_04_edition_reads_the_series_it_shows(self):
        snapshot = real_edition()
        snapshot["schema_version"] = "0.4"
        row = {"unit": "", "data_type": "spot", "contract": "", "source": "X", "origin": "series",
               "collected_at": "2026-11-13T18:00:00+01:00"}
        history.append_rows("EUR/USD", [row | {"date": "2026-11-10", "close": 1.09, "data_type": "fixing"}], self.hist)
        history.append_rows(history_series.name("EUR/USD", "spot"),
                            [row | {"date": "2026-11-12", "close": 1.101}, row | {"date": "2026-11-13", "close": 1.102}], self.hist)
        self.run_cli(snapshot, "--no-record")
        technicals = self.report()["analytics"]["technicals"]
        self.assertEqual((technicals["EUR/USD"]["n"], technicals["EUR/USD"]["last_date"]), (2, "2026-11-13"))

    def test_no_record(self):
        code, text = self.run_cli(real_edition(), "--no-record")
        self.assertEqual(code, 0)
        self.assertOutputs()
        self.assertNothingRecorded()
        self.assertIn("--no-record", text)

    def test_earlier_schema_is_not_recorded(self):
        snapshot = copy.deepcopy(DEMO)
        snapshot["synthetic"] = False
        code, text = self.run_cli(snapshot)
        self.assertEqual(code, 0)
        self.assertNothingRecorded()
        self.assertIsNone(self.report()["analytics"])
        self.assertIn("schéma 0.2", text)

    def test_invalid_edition_writes_nothing(self):
        snapshot = real_edition()
        snapshot["releases"] = [{"id": "FICT-REL"}]
        status, err = self.run_failing(snapshot)
        self.assertEqual(status, 1)
        self.assertIn("ERREUR : Publication FICT-REL : champ indicator vide", err)
        self.assertFalse(self.out.exists())
        self.assertNothingRecorded()

    def test_config_option(self):
        override = self.root / "override.toml"
        override.write_text('[history]\ndir = "' + self.hist.as_posix() + '"\n\n[ledger]\ndir = "'
                            + self.ledger.as_posix() + '"\n\n[instruments.core."S&P 500"]\nfreshness_hours = 1\n',
                            encoding="utf-8")
        code, text = self.run_cli(real_edition(), "--config", str(override), folders=False)
        self.assertEqual(code, 0)
        self.assertTrue(history.file_for("UST 2Y", self.hist).is_file())
        self.assertEqual(len(lines(self.ledger / "forecasts.jsonl")), 9)
        self.assertIn("S&P 500 : donnée ancienne (58 h, seuil 1 h)", self.report()["quality_warnings"])
        self.assertIn("AVERTISSEMENTS", text)


    def test_config_option_reaches_the_renderers(self):
        """``--config`` governs the text and PDF editions too, not only the analysis."""
        override = self.root / "override.toml"
        override.write_text("[report]\npart_break_min_space_mm = 200\n", encoding="utf-8")
        with mock.patch.object(cli, "render_pdf", wraps=cli.render_pdf) as pdf, \
                mock.patch.object(cli, "render_markdown", wraps=cli.render_markdown) as text:
            code, _ = self.run_cli(real_edition(), "--config", str(override), "--no-record")
        self.assertEqual(code, 0)
        for call in (pdf.call_args, text.call_args):
            self.assertEqual(call.kwargs["cfg"]["report"]["part_break_min_space_mm"], 200)


class TestLaterSchemas(Base):
    """0.4 and 0.5 editions are read and recorded like 0.3 ones; a failed edition is never recorded."""

    def real(self, demo):
        snapshot = copy.deepcopy(demo)
        snapshot["synthetic"] = False
        return snapshot

    def test_degraded_edition_feeds_the_history_and_no_forecast(self):
        code, text = self.run_cli(self.real(DEMO_V4))
        self.assertEqual(code, 0)
        self.assertOutputs()
        self.assertEqual([r["close"] for r in history.load("UST 2Y", self.hist)], [3.12])
        self.assertEqual([r["close"] for r in history.load("UST 30Y", self.hist)], [3.52])
        self.assertFalse(history.file_for("S&P 500", self.hist).exists())
        self.assertIn("0 anticipation(s) ajoutée(s)", text)
        self.assertIn("ÉDITION DÉGRADÉE", (self.out / "market_intelligence.md").read_text(encoding="utf-8"))

    def test_complete_edition_records_its_forecasts(self):
        code, text = self.run_cli(self.real(DEMO_V5))
        self.assertEqual(code, 0)
        self.assertEqual(len(lines(self.ledger / "forecasts.jsonl")), 9)
        self.assertIn("9 anticipation(s) ajoutée(s)", text)

    def test_assistant_edition_at_04(self):
        self.assertEqual(self.run_cli(to_v04(real_edition()))[0], 0)
        self.assertEqual(len(lines(self.ledger / "forecasts.jsonl")), 9)
        self.assertEqual(len(lines(self.ledger / "hypotheses.jsonl")), 1)

    def test_failed_edition_is_rendered_and_never_recorded(self):
        code, text = self.run_cli(self.real(failed_edition()))
        self.assertEqual(code, 0)
        self.assertOutputs()
        self.assertNothingRecorded()
        self.assertIn("Édition en échec : historique et registre non alimentés.", text)
        self.assertIsNone(self.report()["analytics"])

    def test_synthetic_editions_are_never_recorded(self):
        for demo in (DEMO_V4, DEMO_V5, failed_edition()):
            self.assertEqual(self.run_cli(copy.deepcopy(demo), "--allow-synthetic")[0], 0)
            self.assertNothingRecorded()

    def test_learning_block_is_read_as_of_the_cutoff(self):
        self.ledger.mkdir()
        with mock.patch.object(cli.learning, "block", return_value={"due": []}) as block:
            self.run_cli(self.real(DEMO_V4), "--no-record")
        self.assertEqual(block.call_args.args[3], DEMO_V4["edition"]["asof"])


class TestEntryPoints(unittest.TestCase):
    def test_scripts(self):
        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        scripts = pyproject["project"]["scripts"]
        self.assertEqual(scripts, {"market-intelligence": "market_intelligence.cli:main",
                                   "market-intelligence-history": "market_intelligence.history:main",
                                   "market-intelligence-equity": "market_intelligence.equity.run:main",
                                   "market-intelligence-eval": "market_intelligence.learning:main",
                                   "market-intelligence-collect": "market_intelligence.collect.run:main",
                                   "market-intelligence-run": "market_intelligence.run:main"})
        for target in scripts.values():
            module, name = target.split(":")
            self.assertTrue(callable(getattr(importlib.import_module(module), name)), target)


if __name__ == "__main__":
    unittest.main()
