"""Adapters on archived answers, through the real SDKs when they are installed (mock transport, no network)."""
import json
import os
import unittest

from test_ai_support import HAS_ANTHROPIC, HAS_OPENAI, TempCase, config, needs_jsonschema

from market_intelligence.ai import providers
from market_intelligence.ai.journal import CallJournal
from market_intelligence.ai.providers.replay import ReplayProvider
from market_intelligence.ai.types import (AITask, AuthError, ContextPart, InvalidRequest, ProviderUnavailable,
                                          RateLimited, Refused, input_fingerprint)

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["items"],
          "properties": {"items": {"type": "array", "minItems": 2, "items": {"type": "string", "maxLength": 20}}}}
GOOD = '{"items": ["un", "deux"]}'
CLAUDE = {"adapter": "anthropic", "enabled": True, "api_key_env": "ANTHROPIC_API_KEY", "data_classes": ["public"],
          "base_url": "https://api.anthropic.com",
          "models": {"claude-sonnet-5-5": {"structured_output": True, "max_context_tokens": 1_000_000,
                                           "max_output_tokens": 128_000, "prices": {"input": 2.0, "output": 10.0}}}}
LOCAL = {"adapter": "openai_compat", "enabled": True, "base_url": "http://127.0.0.1:8000/v1",
         "data_classes": ["public", "private"], "max_tokens_param": "max_tokens",
         "capabilities": {"structured_output": False, "max_context_tokens": 32_768, "max_output_tokens": 8_192,
                          "free": True}}


def task(**kw):
    base = dict(name="write_summary", version="1", system="consigne stable", instruction="rédige",
                context=(ContextPart("DOSSIER", "dossier", "public", True), ContextPart("D2", "autre")),
                output_schema=SCHEMA, max_output_tokens=1_000, effort="medium", data_class="public")
    return AITask(**(base | kw))


class UsabilityTest(unittest.TestCase):
    def test_a_missing_key_gives_a_clear_french_reason(self):
        for env in ({}, {"ANTHROPIC_API_KEY": "  "}):
            provider, reason = providers.create("anthropic", CLAUDE, env)
            self.assertIsNone(provider)
            if HAS_ANTHROPIC:
                self.assertIn("clé d'API absente", reason)
                self.assertIn("ANTHROPIC_API_KEY", reason)

    @unittest.skipIf(HAS_ANTHROPIC, "SDK anthropic présent")
    def test_a_missing_sdk_gives_a_clear_french_reason(self):
        self.assertIn("bibliothèque anthropic absente", providers.create("anthropic", CLAUDE, {"ANTHROPIC_API_KEY": "k"})[1])

    def test_a_disabled_provider_is_not_created(self):
        self.assertIn("désactivé", providers.create("anthropic", CLAUDE | {"enabled": False}, {"ANTHROPIC_API_KEY": "k"})[1])

    def test_unknown_adapters_and_capabilities_are_refused(self):
        with self.assertRaisesRegex(ValueError, "adaptateur inconnu"):
            providers.create("x", {"adapter": "magie", "enabled": True}, {})
        with self.assertRaisesRegex(ValueError, "max_context_tokens"):
            providers.capabilities_of("x", {"data_classes": ["public"]}, "m")
        with self.assertRaisesRegex(ValueError, "data_classes"):
            providers.capabilities_of("x", CLAUDE | {"data_classes": ["secret"]}, "claude-sonnet-5-5")

    def test_the_packaged_claude_models_declare_their_verified_prices(self):
        table = config()["ai"]["providers"]["anthropic"]
        haiku = providers.capabilities_of("anthropic", table, "claude-haiku-5-5").prices_usd_per_mtok
        self.assertEqual((haiku.input, haiku.output, haiku.cache_read, haiku.cache_write), (0.10, 0.50, 0.01, 0.125))
        self.assertEqual((haiku.long_threshold, haiku.long.input, haiku.long.output), (100_000, 0.50, 2.50))
        sonnet = providers.capabilities_of("anthropic", table, "claude-sonnet-5-5").prices_usd_per_mtok
        self.assertEqual((sonnet.input, sonnet.output, sonnet.cache_read, sonnet.cache_write), (2.0, 10.0, 0.10, 2.5))
        opus = providers.capabilities_of("anthropic", table, "claude-opus-5-5").prices_usd_per_mtok
        self.assertEqual((opus.input, opus.output, opus.cache_read, opus.cache_write), (4.0, 20.0, 0.20, 5.0))


@needs_jsonschema
class ReplayTest(TempCase):
    def replay(self, entries, **table):
        path = self.dir / "replay.json"
        path.write_text(json.dumps({"responses": entries}), encoding="utf-8")
        return ReplayProvider("replay", {"path": str(path)} | table)

    def test_answers_are_found_by_task_version_and_input(self):
        entry = {"task": "write_summary", "version": "1", "input": input_fingerprint(task()), "output": json.loads(GOOD)}
        provider = self.replay([entry])
        self.assertEqual(provider.run(task(), "m", timeout_s=1).output, json.loads(GOOD))
        with self.assertRaisesRegex(ProviderUnavailable, "aucune réponse archivée"):
            provider.run(task(instruction="autre"), "m", timeout_s=1)

    def test_any_input_must_be_asked_for(self):
        entry = {"task": "write_summary", "version": "1", "input": "*", "raw": GOOD}
        with self.assertRaises(ProviderUnavailable):
            self.replay([entry]).run(task(), "m", timeout_s=1)
        self.assertEqual(self.replay([entry], any_input=True).run(task(), "m", timeout_s=1).status, "ok")

    def test_a_journal_is_replayed(self):
        journal = CallJournal(self.dir / "calls", clock=lambda: __import__("test_ai_support").NOW)
        journal.end(call_id="c", task="write_summary", task_version="1", provider="anthropic", model="m", raw=GOOD,
                    input_sha256=input_fingerprint(task()), status="ok", cost_usd=0.1, latency_ms=1, error=None,
                    usage={"input_tokens": 7, "output_tokens": 1, "cache_read_tokens": 0, "cache_write_tokens": 0})
        result = ReplayProvider("replay", {"path": str(self.dir / "calls")}).run(task(), "m", timeout_s=1)
        self.assertEqual((result.output, result.usage.input_tokens), (json.loads(GOOD), 7))

    def test_an_archived_invalid_answer_stays_invalid(self):
        entry = {"task": "write_summary", "version": "1", "input": "*", "raw": "{}"}
        self.assertEqual(self.replay([entry], any_input=True).run(task(), "m", timeout_s=1).status, "invalid_output")

    def test_a_missing_archive_is_a_configuration_error(self):
        with self.assertRaisesRegex(ValueError, "rejeu"):
            ReplayProvider("replay", {"path": str(self.dir / "absent")})


def sse(*events):
    return "".join("event: " + e["type"] + "\ndata: " + json.dumps(e) + "\n\n" for e in events).encode("utf-8")


def claude_stream(text, stop_reason="end_turn", stop_details=None):
    return sse(
        {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [],
            "stop_reason": None, "stop_sequence": None, "stop_details": None,
            "usage": {"input_tokens": 120, "output_tokens": 1, "cache_read_input_tokens": 900,
                      "cache_creation_input_tokens": 30}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None,
                                            "stop_details": stop_details}, "usage": {"output_tokens": 45}},
        {"type": "message_stop"})


@needs_jsonschema
@unittest.skipUnless(HAS_ANTHROPIC, "SDK anthropic absent")
class AnthropicTest(unittest.TestCase):
    def provider(self, respond):
        import anthropic
        import httpx2
        from market_intelligence.ai.providers.anthropic_sdk import AnthropicProvider
        self.requests = []

        def handler(request):
            self.requests.append(request)
            answer = respond(httpx2)
            if isinstance(answer, Exception):
                raise answer
            return answer

        def factory(key, base_url, timeout_s):
            return anthropic.Anthropic(api_key=key, base_url=base_url, timeout=timeout_s, max_retries=0,
                                       http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
        return AnthropicProvider("anthropic", CLAUDE, "sk-ant-test", client_factory=factory)

    def answer(self, body, status=200, headers=None):
        kind = "text/event-stream" if status == 200 else "application/json"
        content = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        return lambda httpx2: httpx2.Response(status, content=content, headers={"content-type": kind} | (headers or {}))

    def run_with(self, respond):
        return self.provider(respond).run(task(), "claude-sonnet-5-5", timeout_s=30)

    def error(self, status, kind, headers=None, details=None):
        body = {"type": "error", "error": {"type": kind, "message": "m"} | ({"details": details} if details else {})}
        return self.answer(body, status, headers)

    def test_the_request_follows_the_documented_shape(self):
        self.run_with(self.answer(claude_stream(GOOD)))
        request = self.requests[0]
        body = json.loads(request.content)
        self.assertEqual(str(request.url), "https://api.anthropic.com/v1/messages")
        self.assertTrue(any("sk-ant-test" in value for value in request.headers.values()))
        self.assertEqual((body["model"], body["max_tokens"], body["stream"]), ("claude-sonnet-5-5", 1_000, True))
        self.assertEqual(body["thinking"], {"type": "adaptive"})
        self.assertEqual(body["output_config"]["effort"], "medium")
        self.assertEqual(body["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(body["system"][0]["cache_control"], {"type": "ephemeral"})
        content = body["messages"][0]["content"]
        self.assertEqual([block.get("cache_control") for block in content], [{"type": "ephemeral"}, None, None])
        self.assertEqual(content[-1]["text"], "rédige")
        for name in ("temperature", "top_p", "top_k", "tools", "tool_choice", "fallbacks"):
            self.assertNotIn(name, body)

    def test_the_schema_sent_has_no_unsupported_keyword(self):
        self.run_with(self.answer(claude_stream(GOOD)))
        schema = json.loads(self.requests[0].content)["output_config"]["format"]["schema"]
        items = schema["properties"]["items"]
        self.assertNotIn("minItems", items)
        self.assertNotIn("maxLength", items["items"])
        self.assertIs(schema["additionalProperties"], False)

    def test_the_answer_is_read_by_block_type_with_its_usage(self):
        result = self.run_with(self.answer(claude_stream(GOOD)))
        self.assertEqual((result.status, result.output), ("ok", {"items": ["un", "deux"]}))
        self.assertEqual((result.usage.input_tokens, result.usage.output_tokens, result.usage.cache_read_tokens,
                          result.usage.cache_write_tokens), (120, 45, 900, 30))
        self.assertEqual(result.stop_reason, "end_turn")

    def test_the_full_schema_is_checked_locally(self):
        result = self.run_with(self.answer(claude_stream('{"items": ["seul"]}')))
        self.assertEqual((result.status, result.output), ("invalid_output", None))

    def test_a_truncated_answer_is_an_invalid_output(self):
        for reason in ("max_tokens", "model_context_window_exceeded"):
            result = self.run_with(self.answer(claude_stream('{"items": ["un"', reason)))
            self.assertEqual(result.status, "invalid_output")
            self.assertIn("coupée", result.error)

    def test_a_refusal_raises_refused_with_its_category_and_usage(self):
        details = {"type": "refusal", "category": "cyber", "explanation": "x"}
        with self.assertRaisesRegex(Refused, "cyber") as caught:
            self.run_with(self.answer(claude_stream("", "refusal", details)))
        self.assertEqual(caught.exception.usage.output_tokens, 45)

    def test_statuses_become_typed_errors(self):
        for status, kind, expected in ((401, "authentication_error", AuthError), (403, "permission_error", AuthError),
                                       (402, "billing_error", AuthError), (400, "invalid_request_error", InvalidRequest),
                                       (404, "not_found_error", InvalidRequest), (413, "request_too_large", InvalidRequest),
                                       (429, "rate_limit_error", RateLimited), (500, "api_error", ProviderUnavailable),
                                       (529, "overloaded_error", ProviderUnavailable)):
            with self.assertRaises(expected, msg=str(status)):
                self.run_with(self.error(status, kind))
            self.assertEqual(len(self.requests), 1, "the SDK must not retry by itself")

    def test_retry_after_is_read(self):
        with self.assertRaises(RateLimited) as caught:
            self.run_with(self.error(429, "rate_limit_error", {"retry-after": "12"}))
        self.assertEqual(caught.exception.retry_after, 12.0)

    def test_a_spend_cap_cuts_the_provider(self):
        with self.assertRaises(AuthError):
            self.run_with(self.error(429, "rate_limit_error", details={"error_code": "enforced_spend_limit_reached"}))

    def test_an_error_inside_the_stream_may_have_been_billed(self):
        body = claude_stream(GOOD).split(b"event: message_delta")[0] + sse(
            {"type": "error", "error": {"type": "overloaded_error", "message": "m"}})
        with self.assertRaises(ProviderUnavailable) as caught:
            self.run_with(self.answer(body))
        self.assertTrue(caught.exception.billed_unknown)

    def test_a_connection_that_never_opened_is_not_billed_and_a_timeout_may_be(self):
        with self.assertRaises(ProviderUnavailable) as caught:
            self.run_with(lambda httpx2: httpx2.ConnectError("x"))
        self.assertFalse(caught.exception.billed_unknown)
        with self.assertRaises(ProviderUnavailable) as caught:
            self.run_with(lambda httpx2: httpx2.ReadTimeout("x"))
        self.assertTrue(caught.exception.billed_unknown)

    def test_every_task_schema_is_accepted_by_the_sdk_transformation(self):
        import anthropic
        from market_intelligence.ai.taskdefs import TASKS, load_task
        for name in TASKS:
            text = json.dumps(anthropic.transform_schema(load_task(name).schema))
            self.assertLessEqual(text.count('"anyOf"'), 16, name)


@needs_jsonschema
@unittest.skipUnless(HAS_OPENAI, "SDK openai absent")
class OpenAICompatTest(unittest.TestCase):
    def run_with(self, answer, table=None, key=None, status=200, headers=None, the_task=None, refuses=None):
        import httpx2
        import openai
        from market_intelligence.ai.providers.openai_compat import NO_KEY, OpenAICompatProvider
        self.requests = []

        def handler(request):
            self.requests.append(request)
            if refuses and refuses in request.content.decode():
                return httpx2.Response(422, json={"error": {"message": "schema too deep"}})
            return httpx2.Response(status, json=answer, headers=headers or {})

        def factory(key_, base_url, timeout_s):
            return openai.OpenAI(api_key=key_ or NO_KEY, base_url=base_url, timeout=timeout_s, max_retries=0,
                                 http_client=openai.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
        provider = OpenAICompatProvider("local", table or LOCAL, key, client_factory=factory)
        return provider.run(the_task or task(), "qwen", timeout_s=30)

    @staticmethod
    def completion(text, finish="stop", **message):
        return {"id": "c", "object": "chat.completion", "created": 1, "model": "qwen", "choices": [
            {"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": text} | message}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
                      "prompt_tokens_details": {"cached_tokens": 40}}}

    def test_without_native_schema_the_schema_is_in_the_prompt(self):
        result = self.run_with(self.completion(GOOD))
        body = json.loads(self.requests[0].content)
        self.assertEqual(result.output, {"items": ["un", "deux"]})
        self.assertIn('"minItems": 2', body["messages"][0]["content"])
        self.assertNotIn("response_format", body)
        self.assertEqual(body["max_tokens"], 1_000)
        self.assertNotIn("reasoning_effort", body)
        self.assertEqual((result.usage.input_tokens, result.usage.cache_read_tokens), (60, 40))

    def test_declared_capabilities_change_the_request(self):
        table = LOCAL | {"max_tokens_param": "max_completion_tokens",
                         "capabilities": LOCAL["capabilities"] | {"structured_output": True, "effort": True}}
        self.run_with(self.completion(GOOD), table=table, key="sk-test")
        body = json.loads(self.requests[0].content)
        self.assertIs(body["response_format"]["json_schema"]["strict"], True)
        self.assertNotIn("minItems", json.dumps(body["response_format"]))
        self.assertEqual((body["reasoning_effort"], body["max_completion_tokens"]), ("medium", 1_000))
        self.assertEqual(self.requests[0].headers["authorization"], "Bearer sk-test")
        self.run_with(self.completion(GOOD), table=LOCAL | {"capabilities": LOCAL["capabilities"] | {"json_mode": True}})
        self.assertEqual(json.loads(self.requests[0].content)["response_format"], {"type": "json_object"})

    def test_a_refused_schema_is_sent_again_in_the_prompt(self):
        caps = LOCAL["capabilities"] | {"structured_output": True}
        result = self.run_with(self.completion(GOOD), table=LOCAL | {"capabilities": caps | {"json_mode": True}}, refuses="json_schema")
        self.assertEqual(result.output, {"items": ["un", "deux"]})
        body = json.loads(self.requests[1].content)
        self.assertEqual((len(self.requests), body["response_format"]), (2, {"type": "json_object"}))
        self.assertIn('"minItems": 2', body["messages"][0]["content"])
        with self.assertRaises(InvalidRequest):                          # no JSON mode declared: nothing else to try
            self.run_with(self.completion(GOOD), table=LOCAL | {"capabilities": caps}, refuses="json_schema")

    def test_truncation_refusal_and_statuses(self):
        self.assertIn("coupée", self.run_with(self.completion('{"items"', "length")).error)
        with self.assertRaises(Refused):
            self.run_with(self.completion(None, refusal="non"))
        with self.assertRaises(Refused):
            self.run_with(self.completion("", "content_filter"))
        for status, expected in ((401, AuthError), (429, RateLimited), (503, ProviderUnavailable), (400, InvalidRequest)):
            with self.assertRaises(expected):
                self.run_with({"error": {"message": "m"}}, status=status)
        with self.assertRaises(AuthError):
            self.run_with({"error": {"message": "m", "code": "insufficient_quota"}}, status=429)

    def test_a_text_sent_in_parts_is_joined_without_the_thoughts(self):
        parts = [{"type": "thinking", "thinking": [{"type": "text", "text": "voyons {"}]}, {"type": "text", "text": GOOD[:9]},
                 {"type": "text", "text": GOOD[9:]}]
        self.assertEqual(self.run_with(self.completion(parts)).output, {"items": ["un", "deux"]})

    def test_tokens_not_reported_are_not_free(self):
        def usage(**counts):
            return self.run_with(self.completion(GOOD) | {"usage": counts}).usage
        self.assertIsNone(usage(prompt_tokens=0, completion_tokens=0, total_tokens=0))
        self.assertIsNone(usage(prompt_tokens=None, completion_tokens=None, total_tokens=None))
        self.assertEqual(usage(prompt_tokens=100, completion_tokens=20, total_tokens=620).output_tokens, 520)     # thoughts

    def test_a_local_profile_needs_no_key_and_accepts_private_data(self):
        provider, reason = providers.create("local", LOCAL, {})
        self.assertIsNone(reason)
        caps = provider.capabilities("qwen")
        self.assertTrue(caps.free)
        self.assertIn("private", caps.data_classes)


@unittest.skipUnless(HAS_ANTHROPIC and os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("MI_AI_LIVE_TEST") == "1",
                     "test réel : ANTHROPIC_API_KEY et MI_AI_LIVE_TEST=1 nécessaires (appel payant)")
class LiveClaudeTest(unittest.TestCase):
    """One real, paid call of a fraction of a cent, only when explicitly asked for."""

    def test_one_small_extraction(self):
        from market_intelligence.ai.taskdefs import document_part, load_task
        table = config()["ai"]["providers"]["anthropic"] | {"enabled": True}
        provider, reason = providers.create("anthropic", table, os.environ)
        self.assertIsNone(reason)
        definition = load_task("extract_facts")
        text = "Fictitious Statistics Office. Industrial output rose by 0.4% in October 2026, the office said."
        part = document_part("D1", text, title="Industrial output", publisher="Fictitious Statistics Office",
                             published="2026-12-01")
        result = provider.run(definition.build([part]), "claude-haiku-5-5", timeout_s=120)
        self.assertEqual(result.status, "ok", result.error)
        self.assertGreater(result.usage.output_tokens, 0)


if __name__ == "__main__":
    unittest.main()
