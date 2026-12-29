import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

from test_ai_support import PARIS, Clock, TempCase

from market_intelligence.ai.budget import Budget
from market_intelligence.ai.journal import CallJournal

CONF = {"day_usd": 2.5, "month_usd": 40.0, "critical_reserve": 0.4, "month_alert": 0.9,
        "expected_edition_usd": 0.82, "edition_alert_ratio": 1.2}


class JournalCase(TempCase):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.journal = CallJournal(self.dir / "ai_calls", clock=self.clock, bundle_id="2026-12-01_0800_9f2c1a7b")

    def start(self, call_id, estimate=0.1, **kw):
        self.journal.start(call_id=call_id, task="write_summary", task_version="1", provider="anthropic",
                           model="m", input_sha256="ab" * 32, estimated_cost_usd=estimate, **kw)

    def end(self, call_id, cost, status="ok", raw='{"a": 1}', **kw):
        self.journal.end(call_id=call_id, task="write_summary", task_version="1", provider="anthropic", model="m",
                         input_sha256="ab" * 32, status=status, cost_usd=cost, raw=raw, latency_ms=12, error=None,
                         usage={"input_tokens": 1, "output_tokens": 2, "cache_read_tokens": 0, "cache_write_tokens": 0},
                         **kw)

    def call(self, call_id, cost, estimate=0.1, **kw):
        self.start(call_id, estimate)
        self.end(call_id, cost, **kw)


class CallJournalTest(JournalCase):
    def test_records_are_appended_never_rewritten(self):
        self.call("c1", 0.01)
        path = self.dir / "ai_calls" / "calls-2026-12.jsonl"
        first = path.read_text(encoding="utf-8")
        self.call("c2", 0.02)
        self.assertTrue(path.read_text(encoding="utf-8").startswith(first))
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["type"], r["call_id"]) for r in rows],
                         [("start", "c1"), ("call", "c1"), ("start", "c2"), ("call", "c2")])
        self.assertEqual(rows[1]["bundle_id"], "2026-12-01_0800_9f2c1a7b")
        self.assertEqual(rows[1]["at"], "2026-12-01T08:05:00+01:00")

    def test_the_raw_response_is_archived_beside_the_journal_by_its_hash(self):
        self.call("c1", 0.01, raw='{"réponse": 1}')
        row = self.journal.calls()[0]
        self.assertNotIn("raw", row)
        self.assertEqual(self.journal.raw(row["raw_sha256"]), '{"réponse": 1}')
        self.assertTrue((self.dir / "ai_calls" / "raw" / row["raw_sha256"][:2]).is_dir())

    def test_a_call_without_answer_has_no_raw_hash(self):
        self.call("c1", None, status="error", raw="")
        self.assertIsNone(self.journal.calls()[0]["raw_sha256"])

    def test_secrets_are_scrubbed_from_every_record(self):
        journal = CallJournal(self.dir / "j", clock=self.clock, secrets=["sk-test-123456"])
        journal.event("note", detail="clé sk-test-123456 refusée")
        journal.end(call_id="c", task="t", task_version="1", provider="p", model="m", input_sha256="0" * 64,
                    status="error", cost_usd=0.0, raw="écho sk-test-123456", latency_ms=1,
                    error="401 sk-test-123456", usage={})
        everything = "".join(p.read_text(encoding="utf-8") for p in (self.dir / "j").rglob("*") if p.is_file())
        self.assertNotIn("sk-test-123456", everything)

    def test_long_texts_are_cut_so_no_document_enters_the_journal(self):
        self.journal.event("rejection", detail="x" * 5_000)
        self.assertLessEqual(len(self.journal.events("rejection")[0]["detail"]), 400)

    def test_a_previous_answer_of_the_same_bundle_is_found_again(self):
        self.call("c1", 0.01)
        key = dict(task="write_summary", task_version="1", provider="anthropic", model="m", input_sha256="ab" * 32)
        self.assertEqual(self.journal.find_answer(**key)["call_id"], "c1")
        self.assertIsNone(self.journal.find_answer(**(key | {"model": "autre"})))
        other = CallJournal(self.dir / "ai_calls", clock=self.clock, bundle_id="autre")
        self.assertIsNone(other.find_answer(**key))
        self.assertIsNone(CallJournal(self.dir / "ai_calls", clock=self.clock).find_answer(**key))

    def test_a_torn_last_line_is_ignored_and_the_next_record_starts_on_its_own_line(self):
        self.call("c1", 0.01)
        path = self.dir / "ai_calls" / "calls-2026-12.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write('{"type": "call", "call_')
        self.call("c2", 0.02)
        self.assertEqual([r["call_id"] for r in self.journal.calls()], ["c1", "c2"])

    def test_a_strange_separator_or_a_power_cut_does_not_stop_the_work(self):
        self.journal.event("note", text="avant\u2028après\x85fin")
        with (self.dir / "ai_calls" / "calls-2026-12.jsonl").open("ab") as handle:
            handle.write(b"\0" * 40)                                     # what an empty battery leaves of a line
        self.journal.event("note", text="suite")
        self.assertEqual([r["text"] for r in self.journal.events("note")], ["avant\u2028après\x85fin", "suite"])

    def test_a_study_and_an_edition_that_write_at_once_lose_nothing(self):
        together = Barrier(6)

        def write(_n):
            journal = CallJournal(self.dir / "ai_calls", clock=self.clock)
            together.wait()
            for _ in range(15):
                journal.event("note", text="x" * 300)
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(write, range(6)))
        self.assertEqual(len(self.journal.events("note")), 90)

    def test_a_damaged_journal_is_an_error_not_a_zero(self):
        self.call("c1", 0.01)
        path = self.dir / "ai_calls" / "calls-2026-12.jsonl"
        path.write_text("n'importe quoi}\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Journal des appels IA"):
            self.journal.calls()


class BudgetTest(JournalCase):
    def setUp(self):
        super().setUp()
        self.budget = Budget(CONF, self.journal, clock=self.clock)

    def test_an_estimate_above_the_remaining_day_budget_blocks_the_call(self):
        self.call("c1", 2.45)
        self.assertIsNone(self.budget.refusal(0.05, critical=True))
        self.assertIn("journalier", self.budget.refusal(0.06, critical=True))

    def test_the_reserve_is_kept_for_critical_tasks(self):
        self.call("c1", 1.45)
        self.assertIsNone(self.budget.refusal(0.05, critical=False))
        self.assertIn("réserve", self.budget.refusal(0.10, critical=False))
        self.assertIsNone(self.budget.refusal(0.10, critical=True))

    def test_the_month_cap_blocks_critical_tasks_too(self):
        for n in range(1, 17):
            self.clock.now = datetime(2026, 12, n, 8, 5, tzinfo=PARIS)
            self.call("c" + str(n), 2.5)
        self.clock.now = datetime(2026, 12, 20, 8, 5, tzinfo=PARIS)
        self.assertIn("mensuel", self.budget.refusal(0.01, critical=True))
        self.clock.now = datetime(2027, 1, 1, 8, 5, tzinfo=PARIS)
        self.assertIsNone(self.budget.refusal(0.01, critical=True))

    def test_the_day_is_the_paris_calendar_day(self):
        self.call("c1", 2.5)
        self.clock.now = datetime(2026, 12, 2, 0, 30, tzinfo=PARIS)
        self.assertIsNone(self.budget.refusal(0.5, critical=True))

    def test_a_call_started_but_never_ended_counts_its_estimate(self):
        self.start("c1", estimate=2.4)
        self.assertIn("journalier", self.budget.refusal(0.2, critical=True))

    def test_an_unknown_cost_counts_the_estimate(self):
        self.call("c1", None, estimate=2.4, status="error")
        self.assertIn("journalier", self.budget.refusal(0.2, critical=True))

    def test_an_unknown_estimate_is_refused_and_a_free_call_passes_with_an_empty_budget(self):
        self.call("c1", 2.5)
        self.assertIn("prix inconnu", self.budget.refusal(None, critical=True))
        self.assertIsNone(self.budget.refusal(0.0, critical=False))

    def test_month_alert_once_per_month(self):
        for n in range(1, 16):
            self.clock.now = datetime(2026, 12, n, 8, 5, tzinfo=PARIS)
            self.call("c" + str(n), 2.45)
        alerts = self.budget.new_alerts()
        self.assertTrue(any("90 %" in a for a in alerts), alerts)
        self.assertEqual(self.budget.new_alerts(), [])

    def test_pro_rata_alert_after_the_editions_of_the_month(self):
        for n in range(1, 11):
            self.clock.now = datetime(2026, 12, n, 8, 5, tzinfo=PARIS)
            CallJournal(self.dir / "ai_calls", clock=self.clock, bundle_id="b" + str(n)).event("edition")
            self.call("c" + str(n), 0.5)
        self.assertEqual(self.budget.new_alerts(), [])                       # 5 $ under 11 editions x 0.82 x 1.2
        self.call("c11", 6.0)
        self.assertTrue(any("prévision" in a for a in self.budget.new_alerts()))

    def test_an_invalid_budget_is_refused(self):
        for bad in ({"day_usd": -1}, {"critical_reserve": 1.5}, {"month_usd": "40"}):
            with self.assertRaisesRegex(ValueError, "budget"):
                Budget(CONF | bad, self.journal, clock=self.clock)


if __name__ == "__main__":
    unittest.main()
