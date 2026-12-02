import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from market_intelligence import runstate
from market_intelligence.runstate import EditionLock, EditionLocked, open_run

T0 = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc)


def clock(at=T0):
    return lambda: at


class RunStateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "2026-12-03_0800"

    def stage(self, state, name, status="ok", files=()):
        state.start(name)
        for file in files:
            (state.folder / file).write_text("contenu de " + file, encoding="utf-8")
        state.end(name, status, artefacts=files)

    def test_interrupted_run_is_resumed_at_the_first_unfinished_stage(self):
        state, resumed = open_run(self.dir, "e", clock())
        self.assertFalse(resumed)
        self.stage(state, "collect", files=["bundle.json"])
        state.start("normalize")
        again, resumed = open_run(self.dir, "e", clock())
        self.assertTrue(resumed)
        self.assertEqual(again.folder, state.folder)
        self.assertTrue(again.done("collect"))
        self.assertFalse(again.done("normalize"))

    def test_changed_or_missing_artefact_is_not_done(self):
        state, _ = open_run(self.dir, "e", clock())
        self.stage(state, "collect", files=["bundle.json"])
        (state.folder / "bundle.json").write_text("autre", encoding="utf-8")
        self.assertFalse(state.done("collect"))
        (state.folder / "bundle.json").unlink()
        self.assertFalse(state.done("collect"))

    def test_failed_stage_is_not_done(self):
        state, _ = open_run(self.dir, "e", clock())
        self.stage(state, "record", status="failed")
        self.assertFalse(state.done("record"))

    def test_failed_run_is_followed_by_a_new_one_and_kept(self):
        state, _ = open_run(self.dir, "e", clock())
        state.finish("failed")
        new, resumed = open_run(self.dir, "e", clock())
        self.assertFalse(resumed)
        self.assertEqual([p.name for p in runstate.runs_of(self.dir)], ["run-01", "run-02"])
        self.assertEqual(new.folder.name, "run-02")

    def test_finished_run_is_returned_and_force_opens_another(self):
        state, _ = open_run(self.dir, "e", clock())
        state.finish("degraded")
        same, resumed = open_run(self.dir, "e", clock())
        self.assertTrue(resumed)
        self.assertEqual(same.outcome, "degraded")
        forced, resumed = open_run(self.dir, "e", clock(), force=True)
        self.assertFalse(resumed)
        self.assertEqual(forced.folder.name, "run-02")
        self.assertEqual(json.loads((state.folder / "state.json").read_text(encoding="utf-8"))["outcome"],
                         "degraded")

    def test_second_simultaneous_run_stops_and_the_lock_is_released(self):
        with EditionLock(self.dir, clock()):
            with self.assertRaises(EditionLocked):
                EditionLock(self.dir, clock(T0 + timedelta(minutes=44))).__enter__()
        with EditionLock(self.dir, clock()):
            pass
        self.assertFalse((self.dir / "edition.lock").exists())

    def test_stale_or_unreadable_lock_is_replaced_and_reported(self):
        self.dir.mkdir(parents=True)
        (self.dir / "edition.lock").write_text("illisible", encoding="utf-8")
        with EditionLock(self.dir, clock()) as lock:
            self.assertEqual(lock.stale, "illisible")
        with EditionLock(self.dir, clock()):
            with EditionLock(self.dir, clock(T0 + timedelta(minutes=46))) as later:
                self.assertIn("started_at", later.stale)

    def test_an_expired_run_never_removes_the_lock_of_its_successor(self):
        old = EditionLock(self.dir, clock()).__enter__()
        with EditionLock(self.dir, clock(T0 + timedelta(minutes=46))):
            old.__exit__(None, None, None)
            self.assertTrue((self.dir / "edition.lock").exists())


if __name__ == "__main__":
    unittest.main()
