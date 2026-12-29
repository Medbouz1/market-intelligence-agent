"""Choice of the AI: one command connects any API model, after one real answer; without a choice, Claude's session."""
import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

from test_ai_support import NOW, Model, TempCase, config, needs_jsonschema

from market_intelligence import run
from market_intelligence.ai import connect, providers
from market_intelligence.ai.engine import build_engine
from market_intelligence.ai.journal import CallJournal
from market_intelligence.ai.outputs import read_output
from market_intelligence.ai.taskdefs import load_task
from market_intelligence.ai.types import AIResult, AuthError, InvalidRequest, ProviderUnavailable, Usage
from market_intelligence.equity import run as equity

KEY = {"GEMINI_API_KEY": "cle-secrete-123"}
CATALOGUE = {"gemini/gemini-x": {
    "max_input_tokens": 1_000_000, "max_output_tokens": 65_536, "input_cost_per_token": 1.5e-06,
    "output_cost_per_token": 7.5e-06, "cache_read_input_token_cost": 7.5e-08, "cache_creation_input_token_cost": None,
    "input_cost_per_token_above_200k_tokens": 3e-06, "output_cost_per_token_above_200k_tokens": 1.1e-05},
    "claude-x": {"max_input_tokens": 1_000_000, "max_output_tokens": 128_000, "input_cost_per_token": 2e-06,
                 "output_cost_per_token": 1e-05}}
ROUTER = {"data": [{"id": "maker/model:free", "context_length": 200_000, "top_provider": {"max_completion_tokens": None},
                    "pricing": {"prompt": "0", "completion": "0"}},
                   {"id": "maker/auto", "context_length": 200_000, "pricing": {"prompt": "-1", "completion": "-1"}}]}


class Server:
    """A fictitious service: ``accepts`` says which declared capabilities it takes; what it is asked is kept."""

    def __init__(self, accepts=lambda caps: True, obeys=lambda caps: True, error=None, refusal=InvalidRequest("400 : unsupported field")):
        self.accepts, self.obeys, self.error, self.refusal, self.asked = accepts, obeys, error, refusal, []

    def create(self, name, table, env, **kw):
        reason = providers.unusable_reason(name, table, env)
        return (None, reason) if reason else (SimpleNamespace(run=lambda task, model, *, timeout_s: self.run(
            name, table, task, model)), None)

    def run(self, name, table, task, model):
        caps = providers.capabilities_of(name, table, model)
        self.asked.append((caps.structured_output, caps.json_mode, caps.effort))
        if self.error:
            raise self.error
        if not self.accepts(caps):
            raise self.refusal
        keys = task.output_schema["properties"] if self.obeys(caps) else ("reponse",)
        reading = read_output(json.dumps({key: "Paris est une ville." for key in keys}), task)
        return AIResult("", name, model, task.name, task.version, reading.status, reading.output, Usage(10, 10), None, 5,
                        reading.error)


@needs_jsonschema
class ConnectTest(TempCase):
    def connect(self, *argv, server=None, env=KEY):
        """(exit code, what is shown, the saved choice)."""
        said, self.server = [], server or Server()

        def get(url, **kw):
            return SimpleNamespace(body=json.dumps(ROUTER if "openrouter.ai" in url else CATALOGUE).encode())
        with mock.patch.object(connect.adapters, "create", self.server.create), mock.patch.dict(providers._SDK, clear=True):
            code = connect.main([*argv, "--root", str(self.dir)], env=env, get=get, say=said.extend, now=lambda: NOW)
        path = self.dir / "control" / "ai.json"
        return code, "\n".join(said), json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def test_a_model_of_the_catalogue_is_connected_after_one_answer(self):
        code, said, saved = self.connect("gemini:gemini-x")
        self.assertEqual((code, saved["provider"], saved["model"], len(self.server.asked)), (0, "gemini", "gemini-x", 1))
        caps = providers.capabilities_of("gemini", saved["table"], "gemini-x")
        self.assertEqual((caps.max_context_tokens, caps.max_output_tokens), (1_000_000, 65_536))
        prices = caps.prices_usd_per_mtok
        self.assertEqual((prices.input, prices.output, prices.cache_read, prices.long_threshold, prices.long.output),
                         (1.5, 7.5, 0.075, 200_000, 11.0))
        self.assertTrue(caps.structured_output and caps.effort)
        self.assertTrue(caps.json_mode)                           # what is left when the server refuses one of our schemas
        self.assertIn("1,50 $", said)
        self.assertNotIn("cle-secrete-123", said + json.dumps(saved))

    def test_a_connected_model_is_the_backup_of_the_session_unless_it_is_asked_to_do_everything(self):
        _, said, saved = self.connect("gemini:gemini-x")
        self.assertFalse(saved["main"])
        self.assertIn("BRANCHÉ EN SECOURS : gemini:gemini-x", said)
        self.assertIn("--principal", said)
        self.assertIn("IA actuelle : la session Claude de l'abonnement, avec gemini:gemini-x en secours", self.connect()[1])
        _, said, saved = self.connect("gemini:gemini-x", "--principal")
        self.assertTrue(saved["main"])
        self.assertNotIn("SECOURS", said)
        self.assertIn("IA actuelle : gemini:gemini-x", self.connect()[1])

    def test_what_the_server_refuses_is_left_out(self):
        _, _, saved = self.connect("gemini:gemini-x", server=Server(accepts=lambda caps: not caps.effort))
        self.assertEqual((saved["table"]["capabilities"]["structured_output"], saved["table"]["capabilities"]["effort"]),
                         (True, False))
        _, _, saved = self.connect("gemini:gemini-x", server=Server(accepts=lambda caps: not caps.structured_output))
        self.assertEqual((saved["table"]["capabilities"]["structured_output"], saved["table"]["capabilities"]["json_mode"]),
                         (False, True))

    def test_a_server_that_breaks_on_a_schema_is_asked_more_simply(self):
        breaks = Server(accepts=lambda caps: not caps.structured_output, refusal=ProviderUnavailable("500 InternalServerError"))
        code, _, saved = self.connect("gemini:gemini-x", server=breaks)
        self.assertEqual((code, saved["table"]["capabilities"]["structured_output"]), (0, False))
        for error in (ProviderUnavailable("connexion impossible : APITimeoutError"), AttributeError("'str' object has no attribute 'usage'")):
            code, said, _ = self.connect("gemini:gemini-x", server=Server(error=error))
            self.assertEqual((code, len(self.server.asked)), (1, 1), said)

    def test_a_server_that_ignores_the_schema_receives_it_in_the_prompt(self):
        _, _, saved = self.connect("gemini:gemini-x", server=Server(obeys=lambda caps: not caps.structured_output))
        self.assertFalse(saved["table"]["capabilities"]["structured_output"])

    def test_without_its_key_nothing_is_asked_nor_saved(self):
        code, said, saved = self.connect("gemini:gemini-x", env={})
        self.assertEqual((code, saved, self.server.asked), (1, None, []))
        self.assertIn("GEMINI_API_KEY", said)

    def test_the_key_of_anthropic_is_not_the_one_that_claude_code_spends(self):
        code, said, _ = self.connect("anthropic:claude-x", env={"ANTHROPIC_API_KEY": "k" * 9})
        self.assertEqual((code, self.server.asked), (1, []))
        self.assertIn("MIA_ANTHROPIC_API_KEY", said)

    def test_a_refused_key_or_model_keeps_the_former_choice(self):
        self.connect("gemini:gemini-x")
        for error, words in ((AuthError("401 invalid"), "clé refusée"), (InvalidRequest("404 : no such model"), "404")):
            code, said, saved = self.connect("anthropic:claude-x", server=Server(error=error), env={"MIA_ANTHROPIC_API_KEY": "k" * 9})
            self.assertEqual((code, saved["provider"], len(self.server.asked)), (1, "gemini", 1))
            self.assertIn(words, said)

    def test_a_model_unknown_to_the_catalogue_needs_its_limits_and_its_price(self):
        code, said, saved = self.connect("gemini:tout-neuf")
        self.assertEqual((code, saved), (1, None))
        for option in ("--contexte", "--sortie", "--prix"):
            self.assertIn(option, said)
        code, _, saved = self.connect("gemini:tout-neuf", "--contexte", "200000", "--sortie", "32000", "--prix", "1", "4")
        self.assertEqual((code, saved["table"]["capabilities"]["prices"]), (0, {"input": 1.0, "output": 4.0}))

    def test_any_compatible_service_is_connected_by_its_address(self):
        self.assertEqual(self.connect("maison:m1")[0], 1)
        given = ("--adresse", "https://ia.example/v1", "--cle", "MAISON_KEY", "--contexte", "128000", "--sortie", "32000",
                 "--prix", "0", "0")
        code, _, saved = self.connect("maison:m1", *given, env={"MAISON_KEY": "abcdefgh"})
        self.assertEqual((code, saved["table"]["base_url"], saved["table"]["api_key_env"], saved["table"]["adapter"]),
                         (0, "https://ia.example/v1", "MAISON_KEY", "openai_compat"))

    def test_openrouter_has_its_own_catalogue_and_its_free_models(self):
        code, _, saved = self.connect("openrouter:maker/model:free", env={"OPENROUTER_API_KEY": "abcdefgh"})
        self.assertEqual((code, saved["model"]), (0, "maker/model:free"))
        self.assertEqual(saved["table"]["capabilities"]["max_output_tokens"], 200_000)

    def test_what_the_day_already_cost_is_said(self):
        self.assertNotIn("Déjà dépensé", self.connect("gemini:gemini-x", "--prix", "1", "4")[1])
        journal = CallJournal(self.dir / "ai_calls", clock=lambda: NOW)
        journal.start(call_id="c1", estimated_cost_usd=1.5)
        said = self.connect("gemini:gemini-x", "--prix", "1", "4")[1]
        self.assertIn("Déjà dépensé aujourd'hui : 1,50 $", said)
        self.assertNotIn("ATTENTION", said)
        journal.start(call_id="c2", estimated_cost_usd=0.8)
        said = self.connect("gemini:gemini-x", "--prix", "1", "4")[1]
        self.assertIn("ATTENTION : 2,30 $ déjà dépensés aujourd'hui", said)
        self.assertNotIn("ATTENTION", self.connect("gemini:gemini-x", "--prix", "1", "4", "--plafond", "6")[1])

    def test_the_caps_are_shown_and_a_price_above_one_of_them_is_said(self):
        _, said, saved = self.connect("gemini:gemini-x", "--prix", "1", "4")
        self.assertIn("2,50 $ par jour et 40,00 $ par mois", said)
        self.assertNotIn("--plafond", said)
        self.assertEqual((saved["budget"]["day_usd"], saved["budget"]["month_usd"]), (2.5, 40.0))
        said = self.connect("gemini:gemini-x", "--prix", "2", "10")[1]        # the edition fits, not a study the same day
        self.assertIn("étude le même jour", said)
        self.assertIn("--plafond 5", said)
        self.assertNotIn("--plafond", self.connect("gemini:gemini-x", "--prix", "2", "10", "--plafond", "5")[1])
        for price in (("15", "75"), ("3.5", "17")):               # above the cap of the day, then of the month alone
            self.assertIn("--plafond", self.connect("gemini:gemini-x", "--prix", *price)[1])
        _, said, saved = self.connect("gemini:gemini-x", "--prix", "15", "75", "--plafond", "33")
        self.assertNotIn("--plafond", said)
        self.assertEqual((saved["budget"]["day_usd"], saved["budget"]["month_usd"]), (33.0, 693.0))

    def test_an_amount_that_would_pass_every_cap_is_refused(self):
        for given in (("--plafond", "-5"), ("--plafond", "0"), ("--plafond", "nan"), ("--plafond", "inf"), ("--prix", "-1", "4"),
                      ("--prix", "nan", "nan"), ("--contexte", "-5"), ("--sortie", "0")):
            code, said, saved = self.connect("gemini:gemini-x", *given)
            self.assertEqual((code, saved, self.server.asked), (1, None, []), given)
            self.assertIn(given[0] + " attend", said)

    def test_a_price_that_varies_is_asked(self):
        code, said, _ = self.connect("openrouter:maker/auto", env={"OPENROUTER_API_KEY": "abcdefgh"})
        self.assertEqual((code, self.server.asked), (1, []))
        self.assertIn("--prix", said)

    def test_the_options_win_over_what_is_known_of_the_model(self):
        self.connect("anthropic:claude-opus-5-5", "--prix", "1", "2", "--sortie", "30000", env={"MIA_ANTHROPIC_API_KEY": "k" * 9})
        table = connect.with_choice(config(), self.dir, backup=True)["ai"]["providers"]["anthropic"]
        caps = providers.capabilities_of("anthropic", table, "claude-opus-5-5")
        self.assertEqual((caps.prices_usd_per_mtok.input, caps.max_output_tokens), (1.0, 30_000))

    def test_a_free_service_is_free_at_its_usual_address_only(self):
        self.assertIn("gratuit", self.connect("ollama:qwen")[1])
        code, said, _ = self.connect("ollama:qwen", "--adresse", "https://ia.example/v1")
        self.assertEqual(code, 1)
        self.assertIn("--prix", said)
        _, said, _ = self.connect("ollama:qwen", "--adresse", "https://ia.example/v1", "--prix", "2", "10")
        self.assertIn("2,00 $", said)
        table = connect.with_choice(config(), self.dir, backup=True)["ai"]["providers"]["ollama"]
        self.assertFalse(providers.capabilities_of("ollama", table, "qwen").free)
        self.assertNotIn("gratuit", self.connect("gemini:gemini-x", "--prix", "5", "0")[1])

    def test_a_small_model_is_told_that_parts_will_be_missing(self):
        for options in (("--sortie", "8000"), ("--contexte", "64000")):
            self.assertIn("trop petit", self.connect("gemini:gemini-x", *options)[1])
        self.assertNotIn("trop petit", self.connect("gemini:gemini-x", "--sortie", "16384")[1])     # written block by block

    def test_session_goes_back_to_claude(self):
        self.connect("gemini:gemini-x")
        code, said, saved = self.connect("session")
        self.assertEqual((code, saved), (0, None))
        self.assertIn("Claude", said)

    def test_without_argument_the_choice_and_the_known_services_are_shown(self):
        self.connect("gemini:gemini-x")
        code, said, _ = self.connect()
        self.assertEqual(code, 0)
        self.assertIn("gemini:gemini-x", said)
        self.assertIn("MISTRAL_API_KEY : absente", said)
        self.assertNotIn("cle-secrete-123", said)


class ChoiceTest(TempCase):
    def save(self, main=True):
        table = config()["ai"]["providers"]["gemini"] | {"capabilities": {
            "structured_output": True, "json_mode": False, "effort": True, "max_context_tokens": 1_000_000,
            "max_output_tokens": 65_536, "prices": {"input": 1.0, "output": 2.0}}}
        (self.dir / "control").mkdir()
        (self.dir / "control" / "ai.json").write_text(json.dumps({
            "provider": "gemini", "model": "gemini-x", "main": main, "table": table, "budget": {"day_usd": 4.0}}), encoding="utf-8")

    def choose(self):
        self.save()
        return connect.with_choice(config({"ai": {"enabled": False, "providers": {"session": {"enabled": True}}}}), self.dir)

    def test_without_a_choice_nothing_changes(self):
        cfg = config()
        self.assertIs(connect.with_choice(cfg, self.dir), cfg)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_a_backup_leaves_the_session_in_place_until_it_is_called(self):
        self.save(main=False)
        cfg = config()
        self.assertIs(connect.with_choice(cfg, self.dir), cfg)
        called = connect.with_choice(cfg, self.dir, backup=True)["ai"]
        self.assertEqual((called["routes"]["write_edition"]["candidates"], called["backup"]), (["gemini:gemini-x"], True))

    def test_a_damaged_choice_never_stops_the_session(self):
        self.save()
        path, cfg = self.dir / "control" / "ai.json", config()
        for text in ("{", "[]", json.dumps({"provider": "gemini", "model": "gemini-x", "table": {}, "budget": {}})):
            path.write_text(text, encoding="utf-8")
            self.assertIs(connect.with_choice(cfg, self.dir, backup=True), cfg)
            self.assertEqual((connect.state(self.dir, True)["provider"], connect.state(self.dir, True)["backup"]), ("session", None))
            self.assertIn("control/ai.json est illisible", " ".join(connect._shown(cfg, self.dir, {})))

    def test_the_chosen_model_answers_every_task_and_nobody_waits_for_a_session(self):
        cfg = self.choose()["ai"]
        self.assertEqual((cfg["enabled"], cfg["backup"]), (True, False))
        self.assertEqual([name for name, table in cfg["providers"].items() if table.get("enabled")], ["gemini"])
        self.assertEqual({tuple(route["candidates"]) for route in cfg["routes"].values()}, {("gemini:gemini-x",)})
        self.assertEqual((cfg["budget"]["day_usd"], cfg["budget"]["month_usd"]), (4.0, 40.0))
        self.assertEqual((cfg["timeout_s"], cfg["max_retries"]), (600, 1))

    def test_the_statistics_still_wait_for_an_evaluation(self):
        self.assertFalse(self.choose()["ai"]["routes"]["extract_releases"]["allow_unevaluated"])

    @needs_jsonschema
    def test_the_engine_finds_the_agent_and_the_writing_available(self):
        cfg = self.choose()
        with mock.patch("market_intelligence.ai.engine.adapters.create", side_effect=lambda name, table, *a, **kw: (
                SimpleNamespace(capabilities=lambda model: providers.capabilities_of(name, table, model)), None)
                if table.get("enabled") else (None, "éteint")):
            engine = build_engine(cfg, KEY, journal_dir=self.dir / "ai_calls", now=NOW)
        self.assertEqual([engine.available(task) for task in ("research_press", "plan_research", "read_pages", "write_edition")],
                         [False, True, True, True])

    @needs_jsonschema
    def test_the_cause_of_a_silence_is_kept_without_the_key(self):
        cfg, model = self.choose(), Model({})
        model.run = mock.Mock(side_effect=InvalidRequest("400 : cle-secrete-123 inconnue"))
        with mock.patch("market_intelligence.ai.engine.adapters.create",
                        side_effect=lambda name, table, *a, **kw: (model, None) if table.get("enabled") else (None, "éteint")):
            engine = build_engine(cfg, KEY, journal_dir=self.dir / "ai_calls", now=NOW)
        engine.run(load_task("plan_research").build(()))
        self.assertFalse(engine.answered)
        self.assertRegex(engine.trouble, "^400 : .+ inconnue$")
        self.assertNotIn("cle-secrete-123", engine.trouble)

    def test_the_newsletter_and_the_studies_use_the_chosen_model(self):
        self.save()
        self.commands_reach_the_model()

    def test_the_newsletter_and_the_studies_call_the_backup_on_request(self):
        self.save(main=False)
        self.commands_reach_the_model("--backup")

    def commands_reach_the_model(self, *option):
        seen = []

        def edition(day, cutoff, cfg, folders, env, **kw):
            seen.append((cfg, env))
            return "complete", [], None

        def study(ticker, asof, cfg, folders, **kw):
            seen.append((cfg, kw["env"]))
            return SimpleNamespace(run=lambda force: "complete", lines=[])
        with mock.patch.object(run, "run_edition", edition), mock.patch.object(equity, "Study", study), \
                mock.patch.object(connect, "_account_variables", return_value={"GEMINI_API_KEY": "nouvelle"}), \
                mock.patch("market_intelligence.cli._say"):
            codes = [run.main(["--root", str(self.dir), "--date", "2026-12-01", *option]),
                     equity.main(["--root", str(self.dir), "--ticker", "X", *option])]
        self.assertEqual(codes, [0, 0])
        self.assertEqual([(cfg["ai"]["routes"]["write_edition"]["candidates"], env["GEMINI_API_KEY"]) for cfg, env in seen],
                         [(["gemini:gemini-x"], "nouvelle")] * 2)


class EnvironmentTest(unittest.TestCase):
    def test_a_key_saved_or_replaced_in_the_windows_account_is_found_without_a_restart(self):
        account = {"MISTRAL_API_KEY": "nouvelle", "XAI_API_KEY": "remplaçante", "MI_RUNS_DIR": "compte"}
        with mock.patch.object(connect, "_account_variables", return_value=account), \
                mock.patch.dict(connect.os.environ, {"XAI_API_KEY": "révoquée", "MI_RUNS_DIR": "essai"}, clear=True):
            env = connect.environment()
        self.assertEqual([env[name] for name in account], ["nouvelle", "remplaçante", "essai"])


if __name__ == "__main__":
    unittest.main()
