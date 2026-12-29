"""The whole edition with a session, through ``run``: orders, waiting, answers, one repair, final check, files. The
collection and the normalisation are replaced by the fictitious data; everything after them is the real code."""
import hashlib
import json
import unittest
from datetime import date, time, timedelta
from pathlib import Path
from unittest import mock

from test_ai_session import BUNDLE, SESSION
from test_ai_support import BUNDLE_ID, Clock, TempCase, config, demo_snapshot, load, model_config, needs_jsonschema, only, refused

from market_intelligence import interface, learning, run
from market_intelligence.engine import build_report, validate
from market_intelligence.markdown import render_markdown
from market_intelligence.view import PUBLISHED

DAY = date(2026, 12, 1)
COLLECTED = {"bundle_version": "1", "bundle_id": BUNDLE_ID, "run": {}, "observations": [{"instrument": "UST 10Y"}],
             "edition": {"date": "2026-12-01", "asof": "2026-12-01T08:00:00+01:00", "timezone": "Europe/Paris"}} | {
    key: [] for key in ("collectors", "documents", "log", "checks", "calendar", "statistics", "series")} | BUNDLE


FROZEN = "Source figée : Gilt 10 ans, dernière observation le 17/11/2026."


def frozen_gilt(snapshot):
    snapshot["edition"].setdefault("collection", {}).setdefault("log", []).append(
        {"url": "https://example.org/boe", "at": "2026-12-01T07:50:00+01:00", "status": "stale", "collector": "boe_gilts",
         "note": "Gilt 10Y : donnée périmée (stale) : dernière observation le 17/11/2026, plus de 4 jours ouvrés avant l'édition"})
    return snapshot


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
                 "seed_history": mock.Mock(return_value={"unreadable": ["LQD (illisible)"]}), "normalize": mock.Mock(return_value=frozen_gilt(demo_snapshot())),
                 "quant": mock.Mock(**{"build.return_value": None})}
        # Fictitious data never enter the history; the ledger of the test takes the resolutions only.
        with mock.patch.multiple(run, **stubs), mock.patch.object(run.cli, "_record", side_effect=self.record):
            outcome, lines, _edition = run.run_edition(DAY, time(8, 0), self.cfg, self.folders, {}, now=self.clock,
                                                       extra=(), **kw)
        self.clock.advance(minutes=2)
        return outcome, "\n".join(lines)

    def record(self, report, folders):
        return [str(learning.record_resolutions(report, folders[1], allow_synthetic=True)) + " résolution(s)"]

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

    def finish(self, resolutions=()):
        """Outcome once every order is answered, with one refused block on the way; the tasks in order."""
        bad, good, tasks = load("edition_answer.json"), load("edition_answer.json"), []
        bad["risks"][1]["adverse"]["triggers"][0]["condition"] = "baril au-dessus de 95 dollars"
        for output in (load("research_answer.json") | {"resolutions": list(resolutions)}, bad, {"risks": good["risks"]}):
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

    def check_interface(self):
        """What another application reads: complete, hashed, with no word that could be taken for an account or an order."""
        path = self.folders.reports / interface.FILE
        text = path.read_text(encoding="utf-8")
        found = json.loads(text)
        self.assertEqual((found["interface"], found["research_only"]), (interface.VERSION, True))
        self.assertEqual(found["latest"]["date"], "2026-12-01")
        self.assertEqual(found["latest"]["outcome"], "degraded")
        self.assertTrue(found["latest"]["diagnostic"]["text"])
        self.assertEqual([len(r["scenarios"]) for r in found["latest"]["risks"]], [3, 3, 3])
        self.assertEqual(found["latest"]["alerts"], [FROZEN])
        release = found["latest"]["releases"][0]                  # the published figures of the PDF table
        self.assertEqual(set(release), {"date", "hour", "label", "zone", "period_text", "unit_text", "importance",
                                        "actual", "consensus", "previous", "surprise", "surprise_direction", "delta",
                                        "sources"})
        self.assertTrue(release["actual"] and release["sources"])
        self.assertRegex(release["date"] + " " + release["hour"], r"^\d{4}-\d{2}-\d{2} \d{1,2}h\d{2}$")
        for name in ("portfolio", "orders", "account", "opportunities"):
            self.assertNotIn('"' + name, text)
        for entry in found["editions"][0]["files"].values():
            data = (self.folders.reports / entry["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
        report = json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))
        urls = {s["id"]: s["url"] for s in report["sources"]}                # each figure with its own sources only
        published = [r for r in report["analytics"]["releases"] if r["status_label"] == PUBLISHED]
        own = [{urls[i] for i in r["source_ids"] if i in urls} for r in published]
        self.assertEqual([{s["url"] for s in r["sources"]} for r in found["latest"]["releases"]], own)
        for row in published:                       # no reading: the PDF names the sources once, under the table
            row.update(why=None, higher_means=None, priced_in=None, reaction=None, interpretation=None)
        self.assertEqual([{s["url"] for s in r["sources"]} for r in interface.latest(report, self.cfg)["releases"]], own)
        idea = {"ticker": "FICB", "name": None, "sector": None, "change_1d": -6.0, "fall": -12.4, "volume_ratio": 0.8,
                "reference": 88.0, "before": 100.5, "invalid": 79.2, "reason": "x", "source_ids": published[0]["source_ids"]}
        group = {"universe": "États-Unis", "date": "2026-11-30", "currency": "$", "crossed": 3, "new": [idea], "open": [], "closed": None,
                 "record": {"since": 2016, "until": 2026, "cases": 3351, "gain": 1.3, "won_pct": 52, "worst": -17},
                 "rule": {"fall_sessions": 5, "fall_pct": 10, "min_names": 3, "horizon": 20, "invalid_pct": 10, "top": 5}}
        report["quant"]["ideas"] = [group]
        given = interface.latest(report, self.cfg)["ideas"][0]
        self.assertEqual((given["universe"], given["new"][0]["ticker"], given["new"][0]["fall"]), ("États-Unis", "FICB", "−12,4\xa0%"))
        self.assertEqual(given["new"][0]["values"], {k: idea[k] for k in ("fall", "volume_ratio", "reference", "before", "invalid")})
        self.assertTrue(given["new"][0]["sources"] and given["lines"][0].startswith("Bilan, en écart avec la moyenne des valeurs. "))
        report["edition"]["date"] = "2026-11-02"                               # an older edition made again
        interface.publish(report, self.folders.reports, self.clock(), self.cfg)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["latest"]["date"], "2026-12-01")

    def test_the_files_are_delivered_and_a_second_run_does_nothing(self):
        (_, said), _ = self.finish()
        self.assertIn("AVERTISSEMENT : " + FROZEN, said)
        text = (self.folders.reports / "2026-12-01" / (run.REPORT + ".md")).read_text(encoding="utf-8")
        self.assertIn("Société A (fictive)", text)
        for word in ("{{", "niveaux_reserves", "MK1", "acheter"):
            self.assertNotIn(word, text)
        self.check_interface()
        (self.folders.reports / "2026-12-01" / (run.REPORT + ".md")).unlink()
        self.assertIn("rien à refaire", self.run_edition()[1])
        self.assertTrue((self.folders.reports / "2026-12-01" / (run.REPORT + ".md")).is_file())      # delivered again

    def test_the_research_settles_the_due_forecasts_and_the_next_edition_shows_it(self):
        """Two due forecasts of a fictitious ledger: one settled by a document, the other left pending."""
        day = {"edition_date": "2026-11-24", "edition_asof": "2026-11-24T08:00:00+01:00", "created_at": "2026-11-24T08:30:00+01:00"}
        records = [day | {"forecast_id": learning.forecast_id("2026-11-24", risk, key), "risk_index": risk, "scenario": key,
                          "risk_title": "EXEMPLE FICTIF : risque " + str(risk), "probability": p, "horizon_end": "2026-11-30",
                          "triggers": [{"indicator": "Inflation", "condition": "risque jugé orienté à la hausse"}],
                          "invalidation": None, "reference_levels": {}}
                   for risk in (1, 2) for key, p in zip(learning.SCENARIO_KEYS, (50, 30, 20))]
        self.folders.ledger.mkdir(parents=True)
        (self.folders.ledger / learning.FORECASTS).write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        resolved = {"forecast": "AN1", "outcome": "adverse", "refs": [],
                    "justification": "La Banque centrale fictive juge le risque d'inflation orienté à la hausse.",
                    "evidence": [{"document": "D3", "extract": "The Fictitious Central Bank judged that risks to inflation "
                                                               "remained tilted to the upside."}]}
        (outcome, text), _keys = self.finish([resolved, resolved | {"forecast": "AN2", "evidence": []}])
        self.assertEqual(outcome, "degraded", text)
        snapshot = json.loads((self.run_dir / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual([(r["forecast_id"], r["outcome"]) for r in snapshot["resolutions"]], [("2026-11-24:r1:central", "adverse")])
        published = (self.folders.reports / "2026-12-01" / (run.REPORT + ".md")).read_text(encoding="utf-8")
        self.assertIn("Résolutions établies dans cette édition", published)
        self.assertIn("Anticipations échues à résoudre : 1.", published, "the one settled here is no longer to settle")
        self.assertNotIn("2026-11-24:r1 «", published)
        path = self.folders.ledger / learning.RESOLUTIONS
        lines = path.read_bytes()
        self.assertEqual(lines.count(b"\n"), 1)
        # a second run of the same edition adds nothing
        self.assertIn("rien à refaire", self.run_edition()[1])
        report = json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(self.record(report, (None, self.folders.ledger)), ["0 résolution(s)"])
        self.assertEqual(path.read_bytes(), lines)
        # the follow-up of the next edition
        block = learning.block(self.folders.ledger, self.folders.history, self.cfg, "2026-12-02T08:00:00+01:00")
        self.assertEqual([g["group"] for g in block["due"]], ["2026-11-24:r2"])
        self.assertEqual(block["score"]["n_resolved"], 1)
        text = render_markdown(build_report(snapshot, self.cfg, ledger=block), self.cfg)
        follow_up = text[text.index("### Suivi des anticipations"):]
        self.assertIn("Anticipations échues à résoudre : 1.", follow_up)
        self.assertIn("2026-11-24:r2 « EXEMPLE FICTIF : risque 2 »", follow_up)
        self.assertNotIn("2026-11-24:r1 «", follow_up)

    def test_the_leads_are_gathered_once_and_the_same_order_comes_back_after_the_answer(self):
        searched = []

        def search(names, lang="en-US"):
            searched.extend(names)
            at = self.clock() - timedelta(hours=len(searched))        # another search would not give the same titles
            return {name: [{"title": name + " publie un avis", "provider": "Agence", "url": "https://example.org/a", "tickers": [],
                            "published_at": at}] for name in names}
        with mock.patch.object(run, "title_search", return_value=search):
            self.run_edition()
            self.assertIn("Société A (fictive) publie un avis", json.dumps(self.order(), ensure_ascii=False))
            self.answer(load("research_answer.json"))
            self.assertEqual(self.run_edition()[0], "waiting")
        self.assertEqual(self.order()["task"], "write_edition")
        self.assertEqual(searched, ["Société A (fictive)", "Société B (fictive)"])

    def test_the_sites_that_refused_every_page_of_the_last_editions_are_set_aside(self):
        for day in ("2026-11-26", "2026-11-27", "2026-11-30"):
            log = [{"url": "https://closed.example/" + day, "status": "blocked"}]
            path = self.folders.runs / (day + "_0800") / "run-01" / "snapshot.extracted.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"edition": {"collection": {"log": log}}}), encoding="utf-8")
        self.run_edition()
        self.assertIn("closed.example", json.dumps(self.order()))

    def test_without_waiting_the_edition_comes_out_without_its_texts(self):
        self.assertEqual(self.run_edition()[0], "waiting")
        outcome, text = self.run_edition(wait=False)
        self.assertEqual(outcome, "degraded", text)
        missing = json.loads((self.run_dir / "snapshot.json").read_text(encoding="utf-8"))["edition"]["production"]["missing"]
        self.assertEqual({m["reason"] for m in missing if m["block"] in ("summary", "risks", "diagnostic")},
                         {"provider_unavailable"})
        shown = (self.run_dir / "report" / (run.REPORT + ".md")).read_text(encoding="utf-8")
        self.assertIn("extraction : partielle (recherche incomplète : 1 demande à l'IA sans réponse (IA indisponible)", shown)

    def run_backup_without_credit(self):
        """The same run by the connected model, called in place of the session, whose key is refused."""
        session, self.cfg = self.cfg, model_config("plan_research", "read_pages", "write_edition")
        self.cfg["ai"]["backup"] = True
        with only(refused()):
            outcome, text = self.run_edition()
        self.cfg = session
        self.assertEqual(outcome, "waiting", text)
        self.assertRegex(text, "l'IA de secours n'a rien rendu : (coupé pour cette exécution : )?401 clé refusée. Consigne")

    def test_a_backup_that_gives_nothing_leaves_the_edition_to_the_session(self):
        title = {"id": "L1", "title": "Les taux montent", "publisher": "Presse", "published_at": "2026-12-01T07:00:00+01:00",
                 "url": "https://press.example/taux", "lang": "fr", "company": ""}
        with mock.patch.object(run.leads, "gather", return_value=[title]), \
                mock.patch.object(run.ai_edition, "official_leads", return_value=[]):         # something to read: the model is asked
            self.assertEqual(self.run_edition()[0], "waiting")
            self.run_backup_without_credit()
        self.assertEqual(json.loads((self.run_dir / "state.json").read_text(encoding="utf-8"))["stages"]["extract"]["status"], "waiting")
        self.assertFalse((self.folders.reports / "newsletter.json").exists())
        (outcome, text), keys = self.finish()                                 # the session comes back to the same orders
        self.assertEqual((outcome, len(keys)), ("degraded", 3), text)

    def test_a_backup_run_without_ai_still_ends(self):
        self.cfg["ai"]["backup"] = True
        self.assertEqual(self.run_edition(use_ai=False)[0], "degraded")

    def test_the_texts_of_the_session_survive_a_backup_that_gives_nothing(self):
        bad = load("edition_answer.json")
        bad["risks"][1]["adverse"]["triggers"][0]["condition"] = "baril au-dessus de 95 dollars"
        for output in (load("research_answer.json"), bad):
            self.run_edition()
            self.answer(output)
        self.assertEqual(self.run_edition()[0], "waiting")                    # one block is asked again
        self.run_backup_without_credit()
        self.assertEqual(self.run_edition(wait=False)[0], "degraded")
        snapshot = json.loads((self.run_dir / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual([bool(snapshot.get(block)) for block in ("summary", "diagnostic", "risks")], [True, True, False])

    def test_a_crash_of_the_research_or_of_the_writing_gives_a_degraded_edition(self):
        for stage in ("extract", "write"):
            real = getattr(run.ai_edition, stage)

            def broken(*args, real=real, **kw):
                if args[3] is None:                                   # without AI: the real one
                    return real(*args, **kw)
                raise OverflowError("date value out of range")
            with mock.patch.object(run.ai_edition, stage, broken):
                outcome, text = self.run_edition(wait=False, force=True)
            self.assertEqual(outcome, "degraded", text)
            state = json.loads((sorted(self.run_dir.parent.glob("run-*"))[-1] / "state.json").read_text(encoding="utf-8"))
            self.assertIn("date value out of range", state["stages"][stage]["note"])
            report = json.loads((sorted(self.run_dir.parent.glob("run-*"))[-1] / "report.json").read_text(encoding="utf-8"))
            missing = {m["block"]: m["reason"] for m in report["edition"]["production"]["missing"]}
            self.assertEqual(missing["summary"], "invalid_output" if stage == "write" else "provider_unavailable")

    def test_the_cause_of_refused_texts_is_in_the_report(self):
        real, calls = run.build_report, []

        def refusing(snapshot, *args, **kw):
            calls.append(1)
            if len(calls) == 1:
                raise ValueError("Recommandation interdite : essai")
            return real(snapshot, *args, **kw)
        with mock.patch.object(run, "build_report", refusing):
            outcome, text = self.run_edition(wait=False)
        self.assertEqual(outcome, "degraded", text)
        stages = json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))["edition"]["production"]["stages"]
        self.assertIn("Recommandation interdite", {s["name"]: s["note"] for s in stages}["final_check"])

    def test_a_delivery_problem_leaves_a_finished_edition(self):
        self.folders = run.folders_from(self.cfg, self.dir, {"MI_DELIVER_DIR": str(self.dir / "absent" / "fichier")})
        (self.dir / "absent").write_text("un fichier, pas un dossier", encoding="utf-8")
        outcome, text = self.run_edition(wait=False)
        self.assertEqual(outcome, "degraded")
        self.assertIn("livraison", text)
        self.assertTrue((self.folders.reports / "2026-12-01" / (run.REPORT + ".md")).is_file())

    def test_a_file_open_elsewhere_is_delivered_beside(self):
        edition = run.Edition(DAY, time(8, 0), self.cfg, self.folders, {}, now=self.clock, extra=())
        source, target = self.dir / "new.pdf", self.dir / "a.pdf"
        source.write_bytes(b"new")
        target.write_bytes(b"old")
        with mock.patch.object(Path, "rename", side_effect=PermissionError(32, "utilisé par un autre processus")):
            edition._replace(source, target)
        self.assertEqual((target.read_bytes(), (self.dir / "a.v1.pdf").read_bytes()), (b"old", b"new"))

    def test_unreadable_files_of_the_past_are_set_aside(self):
        old = self.folders.runs / "2026-11-30_0800" / "run-01"
        old.mkdir(parents=True)
        (old / "bundle.json").write_text('{"bundle_version": ', encoding="utf-8")
        self.folders.history.mkdir(parents=True)
        (self.folders.history / "UST_10Y.csv").write_text("date;close\n2026-11-30;4,1\n", encoding="utf-8")
        self.folders.ledger.mkdir(parents=True)
        (self.folders.ledger / "forecasts.jsonl").write_text('{"id": "a', encoding="utf-8")
        outcome, text = self.run_edition(wait=False)
        self.assertEqual(outcome, "degraded", text)
        for word in ("bundle", "UST_10Y", "registre", "LQD"):
            self.assertIn(word, text.lower() if word == "registre" else text)

    def test_the_period_starts_at_the_last_edition_that_came_out(self):
        for day, outcome in (("2026-11-27", "complete"), ("2026-11-30", "failed")):
            folder = self.folders.runs / (day + "_0800") / "run-01"
            folder.mkdir(parents=True)
            (folder / "bundle.json").write_text(json.dumps(COLLECTED | {"edition": COLLECTED["edition"] | {
                "date": day, "asof": day + "T08:00:00+01:00"}}), encoding="utf-8")
            (folder / "state.json").write_text(json.dumps({"outcome": outcome, "stages": {}}), encoding="utf-8")
        edition = run.Edition(DAY, time(8, 0), self.cfg, self.folders, {}, now=self.clock, extra=())
        self.assertEqual(edition.period_start(), "2026-11-27T08:00:00+01:00")
        self.assertEqual(len(edition.earlier_bundles()), 2)

    def test_mistakes_of_the_operator_give_one_line(self):
        for args in (["--config", str(self.dir / "absente.toml")], ["--config", str(self.broken())]):
            with mock.patch.object(run.cli, "_say") as say:
                self.assertEqual(run.main(args + ["--root", str(self.dir), "--date", "2026-12-01"]), 2)
            self.assertIn("ERREUR", say.call_args.args[0][0])

    def broken(self):
        path = self.dir / "cassee.toml"
        path.write_text("[ai\n", encoding="utf-8")
        return path

    def test_an_order_waits_as_long_as_it_has_no_answer(self):
        self.assertEqual([self.run_edition()[0] for _ in range(2)], ["waiting"] * 2)
        self.assertEqual(len(list((self.run_dir / "ai" / "orders").glob("*.json"))), 1)


class WatchdogTest(TempCase):
    def test_the_outside_watchdog_hears_of_the_edition_of_the_day_once_it_is_out(self):
        env, today = {"MI_PING_URL": "https://watch.example/x"}, run.datetime.now(run.PARIS).date().isoformat()
        for outcome, day, told in (("complete", today, True), ("degraded", today, True), ("failed", today, False), ("complete", "2026-12-01", False)):
            with mock.patch.object(run, "run_edition", return_value=(outcome, [], None)), mock.patch.object(run.cli, "_say") as said, \
                    mock.patch.object(run.connect, "environment", return_value=env), \
                    mock.patch.object(run.alerts, "ping", return_value="surveillance non prévenue") as ping:
                run.main(["--root", str(self.dir), "--date", day, "--cutoff", "00:00"])
            self.assertEqual(ping.call_args_list, [mock.call("https://watch.example/x")] if told else [])
            self.assertEqual("AVERTISSEMENT : surveillance non prévenue" in said.call_args.args[0], told)


if __name__ == "__main__":
    unittest.main()
