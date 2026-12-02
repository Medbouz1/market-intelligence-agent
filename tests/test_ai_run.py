"""The whole edition with a session, through ``run``: orders, waiting, answers, one repair, final check, files. The
collection and the normalisation are replaced by the fictitious data; everything after them is the real code."""
import json
import unittest
from datetime import date, time
from pathlib import Path
from unittest import mock

from test_ai_session import BUNDLE, SESSION
from test_ai_support import BUNDLE_ID, Clock, TempCase, config, demo_snapshot, load, needs_jsonschema

from market_intelligence import run
from market_intelligence.engine import validate

DAY = date(2026, 12, 1)
COLLECTED = {"bundle_version": "1", "bundle_id": BUNDLE_ID, "run": {}, "observations": [{"instrument": "UST 10Y"}],
             "edition": {"date": "2026-12-01", "asof": "2026-12-01T08:00:00+01:00", "timezone": "Europe/Paris"}} | {
    key: [] for key in ("collectors", "documents", "log", "checks", "calendar", "statistics", "series")} | BUNDLE


@needs_jsonschema
class SessionRunTest(TempCase):
    def setUp(self):
        super().setUp()
        self.cfg, self.clock = config(SESSION), Clock()
        self.clock.advance(minutes=20)
        self.folders = run.folders_from(self.cfg, self.dir, {})
        self.run_dir = self.folders.runs / "2026-12-01_0800" / "run-01"

    def run_edition(self, **kw):
        stubs = {"collect": mock.Mock(return_value=COLLECTED), "validate_bundle": mock.Mock(return_value=[]),
                 "seed_history": mock.Mock(), "normalize": mock.Mock(return_value=demo_snapshot()),
                 "quant": mock.Mock(**{"build.return_value": None})}
        # Fictitious data never enter the history nor the ledger: the last stage records nothing.
        with mock.patch.multiple(run, **stubs), mock.patch.object(run.cli, "_record", return_value=[]):
            outcome, lines, _edition = run.run_edition(DAY, time(8, 0), self.cfg, self.folders, {}, now=self.clock,
                                                       extra=(), **kw)
        self.clock.advance(minutes=2)
        return outcome, "\n".join(lines)

    def order(self):
        """The one order that waits, as the index names it."""
        index = (self.run_dir / "ai" / "orders" / "INDEX.md").read_text(encoding="utf-8")
        waiting = [path for path in (self.run_dir / "ai" / "orders").glob("*.json") if path.name in index]
        self.assertEqual(len(waiting), 1)
        return json.loads(waiting[0].read_text(encoding="utf-8"))

    def answer(self, output):
        order = self.order()
        path = Path(order["answer_path"])
        self.assertEqual(path.parent, (self.run_dir / "ai" / "answers").resolve())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"key": order["key"], "input_sha256": order["input_sha256"], "model": "claude-opus-5-5",
                                    "completed_at": "2026-12-01T08:25:00+01:00", "output": output}, ensure_ascii=False),
                        encoding="utf-8")
        return order

    def finish(self):
        """Outcome once every order is answered, with one refused block on the way; the tasks in order."""
        bad, good, tasks = load("edition_answer.json"), load("edition_answer.json"), []
        bad["risks"][1]["adverse"]["triggers"][0]["condition"] = "baril au-dessus de 95 dollars"
        for output in (load("research_answer.json"), bad, {"risks": good["risks"]}):
            outcome, text = self.run_edition()
            self.assertEqual(outcome, "waiting")
            self.assertIn("INDEX.md", text)
            tasks.append(self.answer(output)["key"])
        return self.run_edition(), tasks

    def test_the_session_flow_gives_an_edition_that_the_final_check_accepts(self):
        (outcome, text), keys = self.finish()
        self.assertEqual(outcome, "degraded", text)
        self.assertEqual([key.partition("-")[0] for key in keys], ["research_press", "write_edition", "write_edition"])
        self.assertTrue(keys[2].endswith(".repair1"))
        snapshot = json.loads((self.run_dir / "snapshot.json").read_text(encoding="utf-8"))
        self.assertIsInstance(validate(snapshot, self.cfg), list)
        production = snapshot["edition"]["production"]
        self.assertEqual(production["ai"], {"mode": "session", "calls": 3, "models": ["claude-opus-5-5"], "cost_usd": 0})
        self.assertEqual([(m["block"], m["reason"]) for m in production["missing"]],
                         [("markets", "source_unavailable"), ("morning", "input_missing")])
        self.assertEqual({s["name"]: s["status"] for s in production["stages"]}["write"], "partial")
        for block in ("summary", "macro", "diagnostic", "key_event", "cross_asset", "cross_signal", "risks", "sectors",
                      "opportunities", "watchlist"):
            self.assertTrue(snapshot[block], block)

    def test_the_files_are_delivered_and_a_second_run_does_nothing(self):
        self.finish()
        text = (self.folders.reports / "2026-12-01" / (run.REPORT + ".md")).read_text(encoding="utf-8")
        self.assertIn("Société A (fictive)", text)
        for word in ("{{", "niveaux_reserves", "MK1", "acheter"):
            self.assertNotIn(word, text)
        self.assertIn("rien à refaire", self.run_edition()[1])

    def test_without_waiting_the_edition_comes_out_without_its_texts(self):
        self.assertEqual(self.run_edition()[0], "waiting")
        outcome, text = self.run_edition(wait=False)
        self.assertEqual(outcome, "degraded", text)
        missing = json.loads((self.run_dir / "snapshot.json").read_text(encoding="utf-8"))["edition"]["production"]["missing"]
        self.assertEqual({m["reason"] for m in missing if m["block"] in ("summary", "risks", "diagnostic")},
                         {"provider_unavailable"})

    def test_an_order_waits_as_long_as_it_has_no_answer(self):
        self.assertEqual([self.run_edition()[0] for _ in range(2)], ["waiting"] * 2)
        self.assertEqual(len(list((self.run_dir / "ai" / "orders").glob("*.json"))), 1)


if __name__ == "__main__":
    unittest.main()
