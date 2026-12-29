"""Centre de contrôle : réglages, interrupteur de la newsletter, tâches et service local (contrat mi-control-1)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, time, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from market_intelligence import control, service
from market_intelligence import run as newsletter
from market_intelligence.config import load_config
from market_intelligence.equity import catalogue
from market_intelligence.fmt import PARIS
from market_intelligence.yahoo.client import Bar, Quote, YahooError

FRIDAY = datetime(2030, 1, 11, 19, 0, tzinfo=PARIS)
MONDAY = datetime(2030, 1, 14, 8, 0, tzinfo=PARIS)
CONF = load_config()["control"]
QUOTES = ({"symbol": "EADSY", "quoteType": "EQUITY", "exchange": "PNK", "exchDisp": "OTC Markets"},
          {"symbol": "AIRB", "quoteType": "ETF", "exchDisp": "NYSEArca", "shortname": "Air ETF"},
          {"symbol": "AIR.PA", "quoteType": "EQUITY", "exchange": "PAR", "exchDisp": "Paris", "longname": "Airbus SE",
           "sectorDisp": "Industrials"},
          {"symbol": "AIR", "quoteType": "EQUITY", "exchange": "NYQ", "exchDisp": "NYSE", "shortname": "AAR Corp."})
RATED = [{"ticker": "AIR.PA", "rating": "HOLD", "price_date": "2030-01-02", "confidence": "moyenne", "price": 150.0,
          "fair_central": 160.0}]


def daily(bars, traded, read):
    """What Yahoo gives of a Paris share: {day: close}, its last trade and the moment of reading."""
    return Quote("AIR.PA", tuple(Bar(datetime.combine(day, time(0), PARIS), close, close, close, close)
                                 for day, close in bars.items()),
                 timezone="Europe/Paris", market_time=traded, retrieved_at=read)


class Base(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()


class SettingsTests(Base):
    def test_settings_change_only_when_every_value_is_valid(self):
        self.assertEqual(control.settings(self.root), control.SETTINGS)
        for bad in ({"era_per_day": 11}, {"era_per_day": True}, {"newsletter": {"enabled": "non"}}, {"other": 1},
                    {"newsletter": {"resume_on": "demain"}}, {"newsletter": {"resume_on": "20300121"}},
                    {"newsletter": {"resume_on": "2030-W04-1"}}, {"newsletter": {"hour": "07:00"}}, ["era_per_day"]):
            with self.assertRaises(ValueError):
                control.update(self.root, bad, FRIDAY)
        self.assertEqual(control.settings(self.root), control.SETTINGS)
        control.update(self.root, {"newsletter": {"enabled": False, "resume_on": "2030-01-21"}, "era_per_day": 1},
                       FRIDAY)
        self.assertEqual(control.settings(self.root)["era_per_day"], 1)
        self.assertEqual(control.newsletter_on(self.root, MONDAY.date()),
                         (False, "newsletter automatique désactivée, reprise le 2030-01-21"))
        self.assertEqual(control.newsletter_on(self.root, datetime(2030, 1, 21).date()), (True, None))
        self.assertEqual(control.next_edition(self.root, FRIDAY, time(7, 50)), datetime(2030, 1, 21, 7, 50, tzinfo=PARIS))
        self.assertEqual((self.root / "control" / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_the_scheduled_newsletter_does_nothing_when_switched_off(self):
        control.update(self.root, {"newsletter": {"enabled": False}}, FRIDAY)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = newsletter.main(["--auto", "--root", str(self.root)])
        self.assertEqual(code, 4)
        self.assertIn("ÉDITION NON LANCÉE : newsletter automatique désactivée.", out.getvalue())
        self.assertFalse((self.root / "runs").exists())


class JobTests(Base):
    def test_a_job_needs_a_confirmation_a_valid_request_and_room_in_the_day(self):
        for body in ({"ticker": "NVDA"}, {"ticker": "NV DA", "confirmed": True},
                     {"ticker": "NVDA", "peers": ["A"] * 6, "confirmed": True}):
            with self.assertRaises(ValueError):
                control.request(self.root, "era", body, FRIDAY)
        with self.assertRaises(ValueError):
            control.request(self.root, "ask", {"question": "ok", "confirmed": True}, FRIDAY)
        first = control.request(self.root, "era", {"ticker": " nvda ", "peers": ["amd"], "confirmed": True}, FRIDAY)
        self.assertEqual((first["ticker"], first["peers"], first["state"]), ("NVDA", ["AMD"], "requested"))
        with self.assertRaisesRegex(ValueError, "déjà demandée"):
            control.request(self.root, "era", {"ticker": "NVDA", "confirmed": True}, FRIDAY)
        control.update(self.root, {"era_per_day": 1}, FRIDAY)
        with self.assertRaises(control.Capped):
            control.request(self.root, "era", {"ticker": "MC.PA", "confirmed": True}, FRIDAY)
        self.assertEqual(control.cancel(self.root, first["id"], FRIDAY)["state"], "cancelled")
        with self.assertRaises(ValueError):
            control.cancel(self.root, first["id"], FRIDAY)
        self.assertEqual(control.request(self.root, "era", {"ticker": "MC.PA", "confirmed": True}, FRIDAY)["ticker"],
                         "MC.PA")                                     # a cancelled job used nothing
        with self.assertRaises(LookupError):
            control.job(self.root, "../token")

    def test_one_job_at_a_time_never_in_the_window_of_the_newsletter(self):
        self.assertEqual([control.in_window(m) for m in (MONDAY, MONDAY.replace(hour=8, minute=45),
                                                         MONDAY.replace(day=12))], [True, False, False])
        task = control.request(self.root, "era", {"ticker": "NVDA", "confirmed": True}, FRIDAY)
        self.assertIsNone(control.next_job(self.root, MONDAY))
        self.assertIn("fenêtre", control.waits(self.root, MONDAY))
        self.assertEqual(control.next_job(self.root, MONDAY.replace(hour=9))["id"], task["id"])
        control.save(self.root, task | {"state": "running"})
        control.request(self.root, "ask", {"question": "Quel régime ?", "confirmed": True}, FRIDAY)
        self.assertIsNone(control.next_job(self.root, MONDAY.replace(hour=9)))
        stop = threading.Event()
        stop.set()
        control.work(self.root, CONF, lambda: FRIDAY, stop)
        self.assertEqual(control.job(self.root, task["id"])["state"], "failed")

    def connect(self, main, **table):
        (control.folder(self.root) / "ai.json").write_text(json.dumps({"provider": "gemini", "model": "m", "main": main, "budget": {}, "table": {
            "adapter": "replay", "enabled": True} | table}), encoding="utf-8")

    def carry(self, task, codes, which=lambda name: "claude"):
        calls = []

        def run(command, root, out, stdin=None, timeout=None):
            calls.append((command, stdin))
            if "-p" in command and task["kind"] == "ask":
                Path(out).write_text("Réponse : régime neutre (reports/newsletter.json, 2030-01-11).", encoding="utf-8")
            return codes.pop(0)
        return control.carry_out(self.root, task, CONF, lambda: FRIDAY, run, which), calls

    def test_a_study_waiting_for_its_texts_gets_one_claude_session(self):
        task = control.request(self.root, "era", {"ticker": "NVDA", "confirmed": True}, FRIDAY)
        done, calls = self.carry(task, [10, 0, 0])
        self.assertEqual((done["state"], done["exit_code"], done["note"]), ("done", 0, "étude terminée"))
        session, prompt = calls[1]
        self.assertTrue({"--restricted", "--strict-mcp-config", "dontAsk"} <= set(session))
        rules = [part for part in session if part.startswith("Bash(")]
        self.assertEqual([r.split(" -B ")[-1] for r in rules], ["-m market_intelligence.equity.run *)",
                                                                "-m market_intelligence.read *)",
                                                                "-m market_intelligence.ai.check_answer *)", "Bash(date *)"])
        self.assertIn(" -B -m market_intelligence.read <adresse https>", prompt)
        self.assertIn("étude Equity Research de NVDA", prompt)
        self.assertIn("-m market_intelligence.equity.run --ticker NVDA --config deploy/cloud.toml", prompt)
        self.assertNotIn("--no-wait", calls[2][0])

    def test_a_study_redone_the_same_day_forces_a_new_run_once(self):
        task = control.request(self.root, "era", {"ticker": "LLY", "force": True, "confirmed": True}, FRIDAY)
        done, calls = self.carry(task, [10, 0, 0])
        self.assertEqual(["--force" in command for command, _ in calls], [True, False, False])
        self.assertNotIn("--force", calls[1][1])                       # the session resumes the new run

    def test_the_local_settings_of_this_computer_reach_the_commands(self):
        (control.folder(self.root) / "local.json").write_text(json.dumps(
            {"env": {"MI_EQUITY_DELIVER_DIR": "G:/Drive/ERA", "PATH": "ignored"}}), encoding="utf-8")
        out = self.root / "out.txt"
        code = control.step([sys.executable, "-c", "import os; print(os.environ['MI_EQUITY_DELIVER_DIR'], "
                             "os.environ['PATH'] != 'ignored')"], self.root, out)
        self.assertEqual((code, out.read_text(encoding="utf-8").strip()), (0, "G:/Drive/ERA True"))

    def test_claude_is_never_given_a_key_that_it_would_spend_instead_of_the_subscription(self):
        shown = "import os; print(os.environ.get('ANTHROPIC_API_KEY'), os.environ.get('ANTHROPIC_AUTH_TOKEN'))"
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "ANTHROPIC_AUTH_TOKEN": "t"}):
            control.step([sys.executable, "-c", shown], self.root, self.root / "model.txt")
            control.step([sys.executable, "-c", shown, "-p"], self.root, self.root / "claude.txt")
        self.assertEqual([(self.root / name).read_text(encoding="utf-8").strip() for name in ("model.txt", "claude.txt")],
                         ["k t", "None None"])

    def test_local_settings_typed_wrong_are_named(self):
        (control.folder(self.root) / "local.json").write_text('{"env": {"MI_DELIVER_DIR": "G:\\Drive"}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "control/local.json illisible"):
            control.step([sys.executable, "-c", "pass"], self.root, self.root / "out.txt")

    def test_a_failed_session_still_ends_the_study_and_says_so(self):
        task = control.request(self.root, "era", {"ticker": "NVDA", "confirmed": True}, FRIDAY)
        done, calls = self.carry(task, [10, 1, 10, 0])
        self.assertEqual(done["state"], "done")
        self.assertEqual(done["note"], "étude terminée; la session Claude a échoué (code 1); textes manquants")
        self.assertIn("--no-wait", calls[3][0])
        other = control.request(self.root, "era", {"ticker": "AMD", "confirmed": True}, FRIDAY)
        failed, _ = self.carry(other, [10], which=lambda name: None)
        self.assertEqual(failed["state"], "failed")
        self.assertIn("Claude Code introuvable", failed["note"])

    def test_the_backup_model_writes_the_study_that_the_session_left(self):
        self.connect(main=False)
        task = control.request(self.root, "era", {"ticker": "NVDA", "confirmed": True}, FRIDAY)
        done, calls = self.carry(task, [10, 1, 10, 0])
        self.assertEqual((done["state"], done["note"]),
                         ("done", "étude terminée; la session Claude a échoué (code 1); textes demandés à l'IA de secours"))
        self.assertEqual([command[-1] for command, _ in calls[2:]], ["deploy/cloud.toml", "--backup"])
        done, calls = self.carry(task, [10, 10, 0], which=lambda name: None)                 # no Claude on this computer
        self.assertEqual((done["state"], calls[-1][0][-1]), ("done", "--backup"))
        self.assertIn("Claude Code introuvable", done["note"])
        done, calls = self.carry(task, [10, 0, 0])                                           # the session answered
        self.assertEqual((done["note"], len(calls)), ("étude terminée", 3))
        done, calls = self.carry(task, [10, 1, 10, 10, 0])                                   # the backup gave nothing either
        self.assertEqual((calls[-1][0][-1], done["note"].split("; ")[-1]), ("--no-wait", "textes manquants"))
        self.connect(main=False, api_key_env="CLE_ABSENTE")
        done, calls = self.carry(task, [10, 0, 10, 0])
        self.assertEqual(calls[-1][0][-1], "--no-wait")
        self.assertIn("IA de secours inutilisable : ", done["note"])
        self.assertIn("CLE_ABSENTE", done["note"])

    def test_the_edition_keeps_what_the_session_answered_before_the_backup_goes_on(self):
        for codes, last in (([10, 0], "--backup"), ([0], "--auto"), ([3], "--auto")):          # waiting, nothing left to write, locked
            calls, left = [], list(codes)

            def run(command, root, out, stdin=None, timeout=None):
                calls.append(command[3:])
                self.assertEqual(timeout, 3600)                                    # a command that hangs would silence every alert
                return left.pop(0)
            self.assertEqual(control.edition(self.root, CONF, FRIDAY.date(), run), (codes[-1], last == "--backup"))
            self.assertEqual((calls[0], calls[-1][-1], left), (["market_intelligence.run", "--config", "deploy/cloud.toml", "--date",
                                                               "2030-01-11", "--cutoff", "07:50", "--auto"], last, []))

    def test_a_question_is_answered_from_the_files_only(self):
        task = control.request(self.root, "ask", {"question": "Quel régime ?", "confirmed": True}, FRIDAY)
        done, calls = self.carry(task, [0])
        self.assertEqual((done["state"], done["answer"][:8]), ("done", "Réponse "))
        command, prompt = calls[0]
        self.assertEqual(command[command.index("--tools") + 1:], ["Read,Glob,Grep", "--allowedTools", "Read", "Glob", "Grep"])
        self.assertTrue(prompt.rstrip().endswith("Quel régime ?"))

    def test_a_question_goes_to_the_connected_model_without_claude(self):
        self.connect(main=True)
        done, calls = self.ask(lambda name: None, ("Régime neutre.", 0))
        self.assertEqual((done["state"], done["answer"], calls[0][1]), ("done", "Régime neutre.", "Quel régime ?"))
        self.assertEqual(calls[0][0][-2:], ["-m", "market_intelligence.ai.ask"])

    def ask(self, which, *answers):
        """(finished job, calls) of a question; each program adds its text to the file of the answer, as ``step`` does."""
        task, calls, left = control.request(self.root, "ask", {"question": "Quel régime ?", "confirmed": True}, FRIDAY), [], list(answers)

        def run(command, root, out, stdin=None, timeout=None):
            calls.append((command, stdin))
            text, code = left.pop(0)
            with open(out, "a", encoding="utf-8") as handle:
                handle.write(text)
            return code
        return control.carry_out(self.root, task, CONF, lambda: FRIDAY, run, which), calls

    def test_a_question_that_the_session_does_not_answer_goes_to_the_backup(self):
        self.connect(main=False)
        done, calls = self.ask(lambda name: "claude", ("Limite atteinte.", 1), ("Régime neutre.", 0))
        self.assertEqual((done["state"], done["answer"], done["note"]), ("done", "Régime neutre.", "réponse écrite par l'IA de secours"))
        self.assertEqual((calls[0][0][0], calls[1][0][-2:], calls[1][1]), ("claude", ["market_intelligence.ai.ask", "--backup"], "Quel régime ?"))
        done, calls = self.ask(lambda name: None, ("Régime neutre.", 0))                     # no Claude on this computer
        self.assertEqual((done["state"], len(calls)), ("done", 1))
        done, calls = self.ask(lambda name: "claude", ("Régime neutre.", 0))
        self.assertEqual((done["note"], len(calls)), ("réponse écrite", 1))
        done, _ = self.ask(lambda name: "claude", ("Limite atteinte.", 1), ("Question sans réponse : clé refusée", 1))
        self.assertEqual((done["state"], done["answer"]), ("failed", None))
        self.assertIn("clé refusée", done["note"])
        control.folder(self.root).joinpath("ai.json").unlink()                               # the session alone, as before
        done, _ = self.ask(lambda name: "claude", ("Limite atteinte.", 2))
        self.assertEqual((done["state"], done["exit_code"]), ("failed", 2))
        done, _ = self.ask(lambda name: None)
        self.assertEqual((done["state"], done["exit_code"], done["note"][:32]), ("failed", None, "échec : Claude Code introuvable "))
        self.connect(main=False, api_key_env="CLE_ABSENTE")
        done, calls = self.ask(lambda name: "claude", ("Limite atteinte.", 1))
        self.assertEqual((done["state"], len(calls)), ("failed", 1))
        self.assertIn("Limite atteinte.", done["note"])
        self.assertIn("CLE_ABSENTE", done["note"])


class CatalogueTests(unittest.TestCase):
    def test_suggestions_are_shares_the_exact_ticker_first_with_their_last_rating(self):
        found = catalogue.suggest("Air", RATED, search=lambda text: QUOTES, lookup=lambda text: ())
        self.assertEqual([s["symbol"] for s in found], ["AIR", "AIR.PA"])
        self.assertEqual(found[1]["last_rating"], {"rating": "HOLD", "date": "2030-01-02"})
        self.assertEqual((found[1]["name"], found[1]["exchange"]), ("Airbus SE", "Paris"))
        self.assertEqual(catalogue.suggest("  ", RATED, search=lambda text: QUOTES), [])

    def test_the_lookup_completes_a_search_crowded_by_funds_and_an_isin_is_checked(self):
        funds = ({"symbol": "VTI", "quoteType": "ETF"}, {"symbol": "STM=F", "quoteType": "FUTURE"})
        shares = ({"symbol": "TTE", "quoteType": "EQUITY", "exchange": "NYQ", "exchDisp": "NYSE",
                   "shortname": "TotalEnergies SE"}, {"symbol": "VTI", "quoteType": "EQUITY"})
        asked = []
        found = catalogue.suggest("total", [], search=lambda text: funds,
                                  lookup=lambda text: asked.append(text) or shares)
        self.assertEqual([(s["symbol"], s["exchange"]) for s in found], [("TTE", "NYSE"), ("VTI", "")])
        self.assertTrue(catalogue.valid_isin("FR0000120271") and catalogue.valid_isin("US88160R1014"))
        self.assertFalse(catalogue.valid_isin("US88160R1015"))
        catalogue.suggest("fr0000120271", [], search=lambda text: asked.append(text) or (), lookup=lambda text: ())
        self.assertEqual(asked, ["total", "FR0000120271"])
        with self.assertRaisesRegex(ValueError, "ISIN invalide"):
            catalogue.suggest("US88160R1015", [], search=lambda text: (), lookup=lambda text: ())

    def test_funds_join_the_shares_on_request_and_a_ticker_counts_without_its_exchange(self):
        found = catalogue.suggest("air", RATED, search=lambda text: QUOTES, lookup=lambda text: (),
                                  kinds=("EQUITY", "ETF"))
        self.assertEqual([(s["symbol"], s["type"]) for s in found],
                         [("AIR", "EQUITY"), ("AIR.PA", "EQUITY"), ("AIRB", "ETF")])
        rows = catalogue._rows(SimpleNamespace(empty=False, iterrows=lambda: [
            ("CW8.PA", {"quoteType": "etf", "exchange": "PAR", "shortName": "Amundi MSCI World"}),
            ("MC.PA", {"quoteType": "equity", "exchange": "PAR", "shortName": float("nan")})]))
        self.assertEqual([(r["symbol"], r["quoteType"], r["exchDisp"]) for r in rows],
                         [("CW8.PA", "ETF", "Paris"), ("MC.PA", "EQUITY", "Paris")])

    def test_the_preview_gives_the_figures_of_the_day_and_null_for_the_others(self):
        seen = catalogue.preview("AIR.PA", [], info=lambda symbol: {
            "quoteType": "EQUITY", "regularMarketPreviousClose": 207.25, "dayHigh": 210.1, "dayLow": 206.95,
            "volume": 177863, "fiftyTwoWeekHigh": 221.3, "trailingPE": "Infinity"})
        self.assertEqual({key: seen[key] for key in catalogue.FIGURES},
                         {"previous_close": 207.25, "day_high": 210.1, "day_low": 206.95, "volume": 177863,
                          "year_high": 221.3, "year_low": None, "pe": None})

    def test_a_history_keeps_the_last_finished_session_of_each_day_week_and_month(self):
        bars = {date(2029, 12, 28): 0.0123456789, date(2029, 12, 31): 101.0, date(2030, 1, 2): 0.0,
                date(2030, 1, 4): 1234567.8, date(2030, 1, 7): None, date(2030, 1, 10): 104.0, date(2030, 1, 11): 105.0}
        noon = datetime(2030, 1, 11, 12, 0, tzinfo=PARIS)
        read = lambda symbol: daily(bars, noon - timedelta(minutes=15), noon)
        day = lambda y, m, d: (date(y, m, d) - date(1970, 1, 1)).days
        found = catalogue.history("AIR.PA", load_config(), daily=read)
        self.assertEqual((found["symbol"], found["source"]), ("AIR.PA", "Yahoo"))
        self.assertEqual(found["quotidien"], {
            "d": [day(2029, 12, 28), day(2029, 12, 31), day(2030, 1, 4), day(2030, 1, 10)],
            "c": [0.0123457, 101.0, 1234570.0, 104.0]})                              # the session of the 11th is open
        self.assertEqual(found["hebdo"], {"d": [day(2029, 12, 28), day(2030, 1, 4), day(2030, 1, 10)],
                                          "c": [0.0123457, 1234570.0, 104.0]})
        self.assertEqual(found["mensuel"], {"d": [day(2029, 12, 31), day(2030, 1, 10)], "c": [101.0, 104.0]})
        evening = datetime(2030, 1, 11, 18, 0, tzinfo=PARIS)
        closed = catalogue.history("AIR.PA", load_config(),
                                   daily=lambda symbol: daily(bars, evening - timedelta(minutes=25), evening))
        self.assertEqual(closed["quotidien"]["c"][-1], 105.0)

    def test_a_long_history_stays_within_the_size_agreed_with_alpha_lab(self):
        first = date(1900, 1, 1)
        bars = {first + timedelta(days=n): 1.0 + n for n in range((date(2030, 1, 11) - first).days)}
        found = catalogue.history("KO", load_config(), daily=lambda symbol: daily(bars, None, FRIDAY))
        self.assertEqual([len(found[key]["d"]) for key in ("quotidien", "hebdo", "mensuel")], [320, 270, 1300])
        for key in ("quotidien", "hebdo", "mensuel"):
            days = found[key]["d"]
            self.assertTrue(all(a < b for a, b in zip(days, days[1:])))
            self.assertEqual(days[-1], (date(2030, 1, 10) - date(1970, 1, 1)).days)

    def test_a_history_tells_an_unknown_symbol_from_a_failure_of_yahoo(self):
        def read(symbol):
            raise YahooError("aucune ligne", "not_found")
        with self.assertRaises(LookupError):
            catalogue.history("NOPE", load_config(), daily=read, info=lambda symbol: {})
        with self.assertRaises(YahooError):
            catalogue.history("AIR.PA", load_config(), daily=read, info=lambda symbol: {"quoteType": "EQUITY"})

    def test_the_preview_says_which_figures_yahoo_lacks(self):
        info = {"quoteType": "EQUITY", "longName": "Airbus SE", "currency": "EUR", "regularMarketPrice": 151.2,
                "sector": "Industrials", "totalRevenue": 1, "ebitda": 1, "sharesOutstanding": 1, "beta": 1.1}
        seen = catalogue.preview("AIR.PA", RATED, info=lambda symbol: info | {
            "regularMarketTime": 1894379700, "exchangeTimezoneName": "Europe/Paris"})
        self.assertEqual((seen["coverage"], seen["missing"], seen["ratings"][0]["rating"]),
                         ("partial", ["freeCashflow"], "HOLD"))
        self.assertEqual((seen["source"], seen["price_time"]), ("Yahoo", "2030-01-11T17:35:00+01:00"))
        unknown = catalogue.preview("AIR.PA", [], info=lambda symbol: info | {"regularMarketTime": 1894379700,
                                                                           "exchangeTimezoneName": "Mars/Base"})
        self.assertEqual(unknown["price_time"], "2030-01-11T16:35:00+00:00")
        self.assertIsNone(catalogue.preview("AIR.PA", [], info=lambda symbol: info)["price_time"])
        with self.assertRaises(LookupError):
            catalogue.preview("NOPE", RATED, info=lambda symbol: {})


class ServiceTests(Base):
    def setUp(self):
        super().setUp()
        self.api = service.Api(self.root, load_config(), now=lambda: FRIDAY, search=lambda text: QUOTES,
                               lookup=lambda text: (), info=lambda symbol: {}, which=lambda name: None)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), service.handler(self.api, control.token(self.root)))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.key = (self.root / "control" / "token").read_text(encoding="utf-8")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def call(self, method, path, body=None, key=None):
        data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.server.server_port, path), data=data,
                                     method=method, headers={"Authorization": "Bearer " + (key or self.key)})
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_the_service_answers_strict_json_without_nan(self):
        nan = float("nan")
        self.api.search = lambda text: ({"symbol": "MCP.XD", "quoteType": "EQUITY", "exchange": "DXE",
                                         "sectorDisp": nan, "shortname": nan},)
        req = urllib.request.Request("http://127.0.0.1:%d/v1/instruments?q=lvmh" % self.server.server_port,
                                     headers={"Authorization": "Bearer " + self.key})
        with urllib.request.urlopen(req) as res:
            found = json.loads(res.read(), parse_constant=lambda text: self.fail("pas du JSON strict : " + text))
        self.assertEqual(found["results"], [{"symbol": "MCP.XD", "name": "MCP.XD", "type": "EQUITY", "exchange": "DXE",
                                             "sector": None, "last_rating": None}])

    def test_alpha_lab_commands_mi_through_the_local_service(self):
        self.assertEqual(self.call("GET", "/v1/status", key="faux")[0], 401)
        code, status = self.call("GET", "/v1/status")
        self.assertEqual((code, status["interface"], status["claude_code"], status["newsletter"]["next_edition"]),
                         (200, "mi-control-1", False, "2030-01-14T07:50+01:00"))
        self.assertEqual(status["alerts"], ["Aucune newsletter du 11/01/2030 à " + FRIDAY.strftime("%Hh%M").lstrip("0")
                                            + ". Vérifier que l'application Claude est ouverte."])
        session = {"provider": "session", "model": "claude", "usable": False, "reason": "Claude Code introuvable", "backup": None}
        self.assertEqual(status["ai"], session)
        for main in (True, False):
            (control.folder(self.root) / "ai.json").write_text(json.dumps({"provider": "gemini", "model": "m", "main": main, "budget": {}, "table": {
                "adapter": "replay", "enabled": True, "api_key_env": "CLE_ABSENTE"}}), encoding="utf-8")
            ai = self.call("GET", "/v1/status")[1]["ai"]
            model = ai if main else ai["backup"]
            self.assertEqual((model["provider"], model["model"], model["usable"]), ("gemini", "m", False))
            self.assertIn("CLE_ABSENTE", model["reason"])
        self.assertEqual(ai | {"backup": None}, session)
        (control.folder(self.root) / "ai.json").unlink()
        self.assertEqual([s["symbol"] for s in self.call("GET", "/v1/instruments?q=air")[1]["results"]],
                         ["AIR", "AIR.PA"])
        self.assertEqual(self.call("GET", "/v1/instruments/NOPE")[0], 404)
        self.api.lookup_all = lambda text: ({"symbol": "CW8.PA", "quoteType": "ETF", "exchange": "PAR"},)
        self.assertEqual([s["symbol"] for s in self.call("GET", "/v1/instruments?q=air&etf=1")[1]["results"]],
                         ["AIR", "AIR.PA", "AIRB", "CW8.PA"])
        self.api.daily = lambda symbol: daily({date(2030, 1, 10): 104.0}, None, FRIDAY)
        code, curve = self.call("GET", "/v1/instruments/air.pa/history")
        self.assertEqual((code, curve["symbol"], curve["mensuel"]["c"]), (200, "AIR.PA", [104.0]))
        self.assertEqual(self.call("GET", "/v1/instruments?q=US88160R1015")[0], 400)
        self.assertEqual(self.call("PUT", "/v1/settings", {"era_per_day": 99})[0], 400)
        code, saved = self.call("PUT", "/v1/settings", {"newsletter": {"enabled": False}})
        self.assertEqual((code, saved["newsletter"]["enabled"]), (200, False))
        self.assertEqual(self.call("POST", "/v1/era", {"ticker": "NVDA"})[0], 400)
        code, task = self.call("POST", "/v1/era", {"ticker": "NVDA", "confirmed": True})
        self.assertEqual((code, task["state"], task["waits"]), (202, "requested", None))
        self.assertEqual(self.call("GET", "/v1/jobs/" + task["id"])[1]["ticker"], "NVDA")
        self.assertEqual(self.call("GET", "/v1/jobs")[1]["jobs"][0]["id"], task["id"])
        self.assertEqual(self.call("GET", "/v1/status")[1]["today"], {"era": 1, "ask": 0})
        self.assertEqual(self.call("POST", "/v1/jobs/" + task["id"] + "/cancel")[0], 200)
        self.assertEqual(self.call("GET", "/v1/status")[1]["today"], {"era": 0, "ask": 0})  # as the cap counts
        self.assertEqual(self.call("GET", "/v1/newsletter")[0], 404)
        self.assertEqual(self.call("POST", "/v1/era", b"{")[0], 400)
        self.assertEqual(self.call("GET", "/v1/orders")[0], 404)


if __name__ == "__main__":
    unittest.main()
