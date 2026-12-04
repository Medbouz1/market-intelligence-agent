import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from market_intelligence import runstate
from market_intelligence.runstate import EditionLock, EditionLocked, open_run

SRC = Path(__file__).resolve().parents[1] / "src"

T0 = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc)


def clock(at=T0):
    return lambda: at


class StrictTests(unittest.TestCase):
    def test_nan_and_infinities_become_null_at_any_depth(self):
        nan, inf = float("nan"), float("inf")
        self.assertEqual(runstate.strict({"a": nan, "b": [1.5, -inf, {"c": (nan, "x")}], "d": None}),
                         {"a": None, "b": [1.5, None, {"c": [None, "x"]}], "d": None})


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

    def test_second_simultaneous_run_stops_until_the_first_ends(self):
        with EditionLock(self.dir):
            with self.assertRaises(EditionLocked):
                EditionLock(self.dir).__enter__()
        with EditionLock(self.dir):
            pass

    def test_a_killed_run_leaves_no_lock(self):
        code = ("import sys, time; from market_intelligence.runstate import EditionLock; "
                "lock = EditionLock(sys.argv[1]); lock.__enter__(); print('held', flush=True); time.sleep(60)")
        python = getattr(sys, "_base_executable", sys.executable)      # on Windows, a venv only starts this one
        child = subprocess.Popen([python, "-c", code, str(self.dir)], stdout=subprocess.PIPE, text=True,
                                 env=os.environ | {"PYTHONPATH": str(SRC)})
        try:
            self.assertEqual(child.stdout.readline().strip(), "held")
            with self.assertRaises(EditionLocked):
                EditionLock(self.dir).__enter__()
        finally:
            child.kill()
            child.wait()
            child.stdout.close()
        with EditionLock(self.dir):
            pass

    def test_the_next_run_has_a_new_number_whatever_was_removed(self):
        for name in ("run-02", "run-05"):
            (self.dir / name).mkdir(parents=True)
        state, _ = open_run(self.dir, "e", clock(), force=True)
        self.assertEqual(state.folder.name, "run-06")

    def test_an_unreadable_state_opens_a_new_run(self):
        (self.dir / "run-01").mkdir(parents=True)
        (self.dir / "run-01" / "state.json").write_text("", encoding="utf-8")
        state, resumed = open_run(self.dir, "e", clock())
        self.assertEqual((state.folder.name, resumed), ("run-02", False))


if __name__ == "__main__":
    unittest.main()
