import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "new_research_workspace.py"
SPEC = importlib.util.spec_from_file_location("new_research_workspace", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ResearchWorkspaceTests(unittest.TestCase):
    def test_snapshot_has_all_required_market_slots(self):
        snapshot = MODULE.build_snapshot("2026-11-30")
        self.assertEqual(len(snapshot["markets"]), 12)
        self.assertTrue(all(row["status"] == "unavailable" for row in snapshot["markets"]))
        self.assertTrue(all(row["value"] is None for row in snapshot["markets"]))

    def test_draft_snapshot_is_blocked_as_synthetic(self):
        snapshot = MODULE.build_snapshot("2026-11-30")
        self.assertTrue(snapshot["synthetic"])

    def test_snapshot_never_fabricates_portfolio_access(self):
        snapshot = MODULE.build_snapshot("2026-11-30")
        self.assertEqual(snapshot["portfolio"]["status"], "inaccessible")
        self.assertIsNone(snapshot["portfolio"]["nav"])
        self.assertEqual(snapshot["portfolio"]["positions"], [])

    def test_cutoff_uses_paris_timezone(self):
        snapshot = MODULE.build_snapshot("2026-11-30")
        self.assertEqual(snapshot["edition"]["timezone"], "Europe/Paris")
        self.assertIn("+01:00", snapshot["edition"]["asof"])

    def test_snapshot_is_v02_template(self):
        s = MODULE.build_snapshot("2026-11-30")
        self.assertEqual(s["schema_version"], "0.2")
        self.assertEqual({m["change_unit"] for m in s["markets"] if m["instrument"].startswith(("UST", "Bund"))},
                         {"pb"})
        self.assertEqual({m["change_unit"] for m in s["markets"]
                          if not m["instrument"].startswith(("UST", "Bund"))}, {"%"})
        self.assertTrue(all(m["change_value"] is None and m["change_abs"] is None and m["status_label"] is None
                            for m in s["markets"]))
        self.assertEqual(s["key_event"], {"event_index": 0, "why": "", "watch": ""})
        self.assertEqual(s["diagnostic"], {"text": "", "source_ids": []})
        self.assertEqual((s["morning"], s["watchlist"], s["agenda"]), ([], [], []))
        self.assertIsNone(s["cross_signal"])
        self.assertTrue(all("date" in e and e["date"] is None for e in s["events"]))
        self.assertTrue(all(r["trigger"] == "" and r["invalidation"] == "" for r in s["risks"]))

    def test_log_mentions_page_one(self):
        log = MODULE.build_log("2026-11-30")
        self.assertIn("## Page 1", log)
        self.assertIn("pas de recommandation", log)
        self.assertIn("hors des 12 instruments", log)

    def test_research_log_is_only_a_blank_evidence_ledger(self):
        log = MODULE.build_log("2026-11-30")
        self.assertIn("Sources effectivement consultées", log)
        self.assertIn("Ne pas se connecter à IBKR", log)


if __name__ == "__main__":
    unittest.main()
