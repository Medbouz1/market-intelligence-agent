import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "new_research_workspace.py"
SPEC = importlib.util.spec_from_file_location("new_research_workspace", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

MARKET_V03_FIELDS = ("data_type", "contract", "asof_precision", "collected_at", "change_origin",
                     "changes", "verification", "extract")
SCENARIO_FIELDS = ("hypothesis", "catalysts", "triggers", "horizon", "horizon_end", "assets", "impacts",
                   "confirmations", "invalidation", "probability", "rationale", "source_ids")
LOG_COLUMNS = ("URL", "Origine", "Type", "Publié à", "Précision", "Consulté à", "Mode de lecture",
               "Extrait", "Statut de collecte")


def run(*argv):
    """(exit code, stdout, stderr) of the script's main()."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = MODULE.main(list(argv))
    return code, out.getvalue(), err.getvalue()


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

    # Replaces test_snapshot_is_v02_template: the template is now 0.3; the 0.2 fields it checked
    # are still checked here, unchanged.
    def test_snapshot_is_v03_template_keeping_the_v02_fields(self):
        s = MODULE.build_snapshot("2026-11-30")
        self.assertEqual(s["schema_version"], "0.3")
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

    def test_edition_has_an_empty_collection_window(self):
        e = MODULE.build_snapshot("2026-11-30")["edition"]
        self.assertIsNone(e["produced_at"])
        self.assertEqual(e["collection"], {"started_at": None, "ended_at": None, "pages_opened": None,
                                           "budget_pages": 60, "log": []})
        self.assertEqual(MODULE.build_snapshot("2026-11-30", budget_pages=40)["edition"]["collection"]["budget_pages"],
                         40)

    def test_markets_carry_every_v03_field_empty(self):
        for m in MODULE.build_snapshot("2026-11-30")["markets"]:
            with self.subTest(market=m["instrument"]):
                for key in MARKET_V03_FIELDS:
                    self.assertIn(key, m)
                self.assertEqual(m["changes"], {"1w": None, "1m": None})
                self.assertEqual(m["verification"], {"status": None, "checks": [], "discrepancy": None})
                self.assertTrue(all(m[k] is None for k in MARKET_V03_FIELDS if k not in ("changes", "verification")))

    def test_v03_blocks_are_present_and_empty(self):
        s = MODULE.build_snapshot("2026-11-30")
        for key in ("markets_ext", "releases", "sectors", "resolutions", "fx_rates"):
            with self.subTest(key=key):
                self.assertEqual(s[key], [])
        self.assertEqual(s["cross_asset"], {"readings": []})
        self.assertEqual(s["opportunities"], {"status": None, "statement": "", "items": []})

    def test_risks_carry_three_empty_scenarios(self):
        for risk in MODULE.build_snapshot("2026-11-30")["risks"]:
            self.assertEqual(list(risk["scenarios"]), ["central", "favorable", "adverse"])
            for key, sc in risk["scenarios"].items():
                with self.subTest(scenario=key):
                    self.assertEqual(tuple(sc), SCENARIO_FIELDS)
                    self.assertIsNone(sc["probability"])
                    self.assertIsNone(sc["horizon_end"])
                    self.assertEqual(sc["triggers"], [{"indicator": "", "condition": ""}])

    def test_snapshot_is_plain_json(self):
        snapshot = MODULE.build_snapshot("2026-11-30")
        self.assertEqual(json.loads(json.dumps(snapshot)), snapshot)

    def test_log_mentions_page_one(self):
        log = MODULE.build_log("2026-11-30")
        self.assertIn("## Page 1", log)
        self.assertIn("pas de recommandation", log)
        self.assertIn("hors des 12 instruments", log)

    def test_research_log_is_only_a_blank_evidence_ledger(self):
        log = MODULE.build_log("2026-11-30")
        self.assertIn("Sources effectivement consultées", log)
        self.assertIn("Ne pas se connecter à IBKR", log)

    def test_source_table_columns_follow_the_schema(self):
        log = MODULE.build_log("2026-11-30")
        header = next(line for line in log.splitlines() if line.startswith("| ID |"))
        cells = [c.strip() for c in header.strip("|").split("|")]
        for column in LOG_COLUMNS:
            with self.subTest(column=column):
                self.assertTrue(any(c.startswith(column) for c in cells), cells)
        for word in ("official", "verbatim", "summary", "exact", "paywall", "summary_only"):
            self.assertIn(word, log)

    def test_log_has_a_section_for_due_forecasts(self):
        log = MODULE.build_log("2026-11-30")
        self.assertIn("## Résolution des anticipations échues", log)
        self.assertIn("forecast_id", log)
        self.assertIn("unresolved", log)

    def test_log_lists_the_extended_universe(self):
        log = MODULE.build_log("2026-11-30")
        for code in ("DXY", "UST 30Y", "VIX", "US HY OAS"):
            self.assertIn(code, log)


class WorkspaceFilesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name)
        self.folder = self.out / "2026-11-30"

    def tearDown(self):
        self._tmp.cleanup()

    def test_creates_snapshot_and_log(self):
        code, out, _err = run("--date", "2026-11-30", "--out", str(self.out))
        self.assertEqual(code, 0)
        snapshot = json.loads((self.folder / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(snapshot, MODULE.build_snapshot("2026-11-30"))
        self.assertEqual((self.folder / "research_log.md").read_text(encoding="utf-8"),
                         MODULE.build_log("2026-11-30"))
        self.assertIn("synthetic", out)

    def test_refuses_to_overwrite_an_existing_snapshot(self):
        self.folder.mkdir(parents=True)
        (self.folder / "snapshot.json").write_text("déjà rempli", encoding="utf-8")
        code, _out, err = run("--date", "2026-11-30", "--out", str(self.out))
        self.assertNotEqual(code, 0)
        self.assertEqual((self.folder / "snapshot.json").read_text(encoding="utf-8"), "déjà rempli")
        self.assertFalse((self.folder / "research_log.md").exists())     # nothing written at all
        self.assertIn("snapshot.json", err)
        self.assertIn("--force", err)

    def test_refuses_to_overwrite_an_existing_log(self):
        self.folder.mkdir(parents=True)
        (self.folder / "research_log.md").write_text("notes de recherche", encoding="utf-8")
        code, _out, err = run("--date", "2026-11-30", "--out", str(self.out))
        self.assertNotEqual(code, 0)
        self.assertEqual((self.folder / "research_log.md").read_text(encoding="utf-8"), "notes de recherche")
        self.assertFalse((self.folder / "snapshot.json").exists())
        self.assertIn("research_log.md", err)

    def test_force_overwrites_explicitly_after_a_dated_copy(self):
        self.folder.mkdir(parents=True)
        (self.folder / "snapshot.json").write_text("ancien", encoding="utf-8")
        code, out, _err = run("--date", "2026-11-30", "--out", str(self.out), "--force")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads((self.folder / "snapshot.json").read_text(encoding="utf-8"))["schema_version"],
                         "0.3")
        copies = sorted(self.folder.glob("snapshot.json.*.bak"))
        self.assertEqual([p.read_text(encoding="utf-8") for p in copies], ["ancien"])
        self.assertIn(copies[0].name, out)
        self.assertEqual(list(self.folder.glob("research_log.md.*.bak")), [])   # nothing to keep

    def test_force_twice_keeps_every_copy(self):
        moment = MODULE.datetime(2026, 11, 30, 8, 15, tzinfo=MODULE.PARIS)
        MODULE.create_workspace("2026-11-30", self.out)
        MODULE.create_workspace("2026-11-30", self.out, force=True, now=moment)
        MODULE.create_workspace("2026-11-30", self.out, force=True, now=moment)
        self.assertEqual(len(list(self.folder.glob("snapshot.json.*.bak"))), 2)
        self.assertEqual(len(list(self.folder.glob("research_log.md.*.bak"))), 2)

    def test_create_workspace_raises_without_force(self):
        MODULE.create_workspace("2026-11-30", self.out)
        with self.assertRaises(FileExistsError):
            MODULE.create_workspace("2026-11-30", self.out)

    def test_invalid_date_is_rejected(self):
        with self.assertRaises(SystemExit):
            run("--date", "2026-13-01", "--out", str(self.out))
        self.assertFalse(self.out.joinpath("2026-13-01").exists())


if __name__ == "__main__":
    unittest.main()
