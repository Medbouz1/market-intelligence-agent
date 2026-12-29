import unittest
from dataclasses import replace

from test_ai_support import Clock, TempCase, needs_jsonschema

from market_intelligence.ai import router as r
from market_intelligence.ai.budget import Budget
from market_intelligence.ai.costs import parse_prices
from market_intelligence.ai.journal import CallJournal, spent
from market_intelligence.ai.outputs import portable_schema, read_output
from market_intelligence.ai.quality import QualityStore, save_result
from market_intelligence.ai.types import (AIResult, AITask, AuthError, Capabilities, ContextPart, InvalidRequest,
                                          ProviderUnavailable, RateLimited, Refused, Usage)

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["items"],
          "properties": {"items": {"type": "array", "minItems": 1, "items": {"type": "string", "maxLength": 20}}}}
BUDGET = {"day_usd": 2.5, "month_usd": 40.0, "critical_reserve": 0.4, "month_alert": 0.9,
          "expected_edition_usd": 0.82, "edition_alert_ratio": 1.2}
CONF = {"timeout_s": 60, "max_retries": 2, "retry_base_s": 2.0, "max_retry_wait_s": 60, "breaker_failures": 3,
        "breaker_minutes": 30, "chars_per_token": 2.5, "repair": True}
PRICES = {"input": 2.0, "output": 10.0}


def task(**kw):
    base = dict(name="write_summary", version="1", system="consigne", instruction="rédige",
                context=(ContextPart("DOSSIER", "dossier"),), output_schema=SCHEMA, max_output_tokens=1_000,
                effort="medium", data_class="public")
    return AITask(**(base | kw))


class Scripted:
    """Provider that plays a list of answers: raw texts or exceptions."""

    def __init__(self, name, script, *, prices=PRICES, data_classes=("public",), free=False, context=1_000_000):
        self.name, self.script, self.seen = name, list(script), []
        self._caps = Capabilities(True, context, 128_000, False, False, False, parse_prices(prices),
                                  frozenset(data_classes), free=free)

    def capabilities(self, model):
        return self._caps

    def run(self, task, model, *, timeout_s):
        self.seen.append(task)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        reading = read_output(step, task)
        return AIResult("", self.name, model, task.name, task.version, reading.status, reading.output,
                        Usage(1_000, 100), None, 5, reading.error, raw=step, block_errors=reading.block_errors)


GOOD = '{"items": ["un"]}'


@needs_jsonschema
class RouterCase(TempCase):
    def router(self, *providers, conf=None, route=None, budget=None, quality=None, bundle=None, unusable=None):
        self.clock = getattr(self, "clock", None) or Clock()
        self.journal = CallJournal(self.dir / "calls", clock=self.clock, bundle_id=bundle)
        route = route or r.Route(tuple((p.name, "m") for p in providers), allow_unevaluated=True)
        ids = iter("id" + str(n) for n in range(1, 99))
        return r.Router({p.name: p for p in providers}, {"write_summary": route}, conf=CONF | (conf or {}),
                        budget=Budget(BUDGET | (budget or {}), self.journal, clock=self.clock), journal=self.journal,
                        quality=quality or QualityStore(None), clock=self.clock, sleep=self.clock.sleep,
                        unusable=unusable, new_id=lambda: next(ids))

    def statuses(self):
        return [call["status"] for call in self.journal.calls()]


class RetryTest(RouterCase):
    def test_an_answer_that_breaks_the_adapter_is_a_failure_of_the_provider_counted_in_full(self):
        broken = AttributeError("'str' object has no attribute 'usage'")
        outcome = self.router(Scripted("a", [broken] * 3)).run(task())
        self.assertEqual((outcome.result, outcome.reason, self.statuses()), (None, "provider_unavailable", ["error"] * 3))
        self.assertIn("réponse illisible", self.journal.calls()[0]["error"])
        self.assertGreater(spent(self.journal.records()), 0)

    def test_a_valid_answer_is_kept_with_its_call_id_and_cost(self):
        outcome = self.router(Scripted("a", [GOOD])).run(task())
        self.assertEqual(outcome.result.output, {"items": ["un"]})
        self.assertEqual(outcome.result.call_id, "id1")
        self.assertAlmostEqual(outcome.result.cost_usd, (1_000 * 2 + 100 * 10) / 1e6)
        self.assertEqual(self.statuses(), ["ok"])

    def test_rate_limit_waits_once_then_next_candidate(self):
        a = Scripted("a", [RateLimited("429", retry_after=7), RateLimited("429", retry_after=7)])
        b = Scripted("b", [GOOD])
        outcome = self.router(a, b).run(task())
        self.assertEqual(outcome.result.provider, "b")
        self.assertEqual(self.clock.slept, [7])
        self.assertEqual(len(a.seen), 2)

    def test_a_too_long_retry_after_goes_straight_to_the_next_candidate(self):
        a, b = Scripted("a", [RateLimited("429", retry_after=3_600)]), Scripted("b", [GOOD])
        self.assertEqual(self.router(a, b).run(task()).result.provider, "b")
        self.assertEqual(self.clock.slept, [])

    def test_an_unavailable_provider_is_retried_twice_with_exponential_wait(self):
        a = Scripted("a", [ProviderUnavailable("529"), ProviderUnavailable("529"), GOOD])
        outcome = self.router(a).run(task())
        self.assertEqual(outcome.result.status, "ok")
        self.assertEqual(self.clock.slept, [2.0, 4.0])

    def test_the_breaker_opens_after_three_failures_for_thirty_minutes(self):
        a = Scripted("a", [ProviderUnavailable("503")] * 3 + [GOOD])
        b = Scripted("b", [GOOD, GOOD, GOOD])
        router = self.router(a, b)
        self.assertEqual(router.run(task()).result.provider, "b")
        second = router.run(task(instruction="autre"))
        self.assertEqual(second.result.provider, "b")
        self.assertEqual(len(a.seen), 3)
        self.assertIn("disjoncteur", second.tried[0][1])
        self.clock.advance(minutes=31)
        self.assertEqual(router.run(task(instruction="plus tard")).result.provider, "a")

    def test_a_success_resets_the_failures(self):
        a = Scripted("a", [ProviderUnavailable("503"), ProviderUnavailable("503"), GOOD, ProviderUnavailable("503"), GOOD])
        router = self.router(a)
        router.run(task())
        self.assertIsNotNone(router.run(task(instruction="autre")).result)

    def test_an_authentication_error_cuts_the_provider_for_the_run_and_alerts(self):
        a, b = Scripted("a", [AuthError("clé refusée")]), Scripted("b", [GOOD, GOOD])
        router = self.router(a, b)
        router.run(task())
        router.run(task(instruction="autre"))
        self.assertEqual(len(a.seen), 1)
        self.assertTrue(any("a coupé" in text for text in router.alerts))

    def test_an_invalid_request_is_not_retried(self):
        a, b = Scripted("a", [InvalidRequest("400")]), Scripted("b", [GOOD])
        self.assertEqual(self.router(a, b).run(task()).result.provider, "b")
        self.assertEqual(len(a.seen), 1)

    def test_a_refusal_is_never_retried_nor_repaired(self):
        a = Scripted("a", [Refused("refus", usage=Usage(100, 10))])
        b = Scripted("b", [GOOD])
        self.assertEqual(self.router(a, b).run(task()).result.provider, "b")
        self.assertEqual(len(a.seen), 1)
        refused = self.journal.calls()[0]
        self.assertEqual(refused["status"], "refused")
        self.assertAlmostEqual(refused["cost_usd"], (100 * 2 + 10 * 10) / 1e6)

    def test_a_timeout_that_may_be_billed_keeps_its_estimate(self):
        a = Scripted("a", [ProviderUnavailable("délai", billed_unknown=True)] * 3)
        router = self.router(a)
        self.assertEqual(router.run(task()).reason, r.UNAVAILABLE)
        self.assertGreater(router.budget.spent_day(), 0)


class RepairTest(RouterCase):
    def test_an_invalid_output_is_repaired_once(self):
        a = Scripted("a", ["pas du json", GOOD])
        outcome = self.router(a).run(task())
        self.assertEqual(outcome.result.output, {"items": ["un"]})
        self.assertIn("illisible", a.seen[1].instruction)
        self.assertIn("pas du json", a.seen[1].instruction)
        self.assertEqual(a.seen[1].system, a.seen[0].system)
        self.assertEqual(self.statuses(), ["invalid_output", "ok"])

    def test_after_the_repair_the_next_candidate_then_the_cause(self):
        a, b = Scripted("a", ["x", "x"]), Scripted("b", ['{"items": []}', "{}"])
        outcome = self.router(a, b).run(task())
        self.assertIsNone(outcome.result)
        self.assertEqual(outcome.reason, r.INVALID)
        self.assertEqual((len(a.seen), len(b.seen)), (2, 2))

    def test_a_content_refusal_is_repaired_with_its_problems_and_logged(self):
        a = Scripted("a", [GOOD, '{"items": ["deux"]}'])
        def check(output, result):
            if output["items"] == ["deux"]:
                return r.Verdict(True, output)
            return r.Verdict(False, None, r.GROUNDING, ("élément 1 : chiffre non prouvé",),
                             ({"element": "élément 1", "reason": r.GROUNDING, "detail": "42"},))
        outcome = self.router(a).run(task(), r.Check(check))
        self.assertEqual(outcome.verdict.value, {"items": ["deux"]})
        self.assertIn("chiffre non prouvé", a.seen[1].instruction)
        rejection = self.journal.events("rejection")[0]
        self.assertEqual((rejection["call_id"], rejection["reason"]), ("id1", r.GROUNDING))

    def test_content_causes_outrank_the_others(self):
        a = Scripted("a", [GOOD, GOOD])
        b = Scripted("b", [ProviderUnavailable("503")] * 3)
        verdict = r.Verdict(False, None, r.ADVICE, ("conseil",))
        outcome = self.router(a, b).run(task(), r.Check(lambda output, result: verdict))
        self.assertEqual(outcome.reason, r.ADVICE)


class SetAsideTest(RouterCase):
    def test_private_data_never_leave_to_a_provider_that_does_not_declare_them(self):
        a, b = Scripted("a", [GOOD]), Scripted("b", [GOOD], data_classes=("public", "private"), free=True)
        outcome = self.router(a, b).run(task(data_class="private"))
        self.assertEqual(outcome.result.provider, "b")
        self.assertEqual(a.seen, [])
        self.assertIn("private", outcome.tried[0][1])
        part = ContextPart("P", "relevé", "private")
        a, b = Scripted("a", [GOOD]), Scripted("b", [GOOD], data_classes=("public", "private"), free=True)
        self.router(a, b).run(task(context=(part,)))
        self.assertEqual(a.seen, [])

    def test_a_too_small_context_sets_the_candidate_aside(self):
        a, b = Scripted("a", [GOOD], context=1_500), Scripted("b", [GOOD])
        self.assertEqual(self.router(a, b).run(task()).result.provider, "b")

    def test_never_evaluated_needs_allow_unevaluated(self):
        a = Scripted("a", [GOOD])
        outcome = self.router(a, route=r.Route((("a", "m"),), allow_unevaluated=False)).run(task())
        self.assertEqual((outcome.reason, a.seen), (r.UNAVAILABLE, []))
        self.assertIn("jamais évalué", outcome.tried[0][1])

    def test_the_measured_quality_is_compared_with_the_threshold(self):
        result = {"date": "2026-11-30", "task": "write_summary", "task_version": "1", "provider": "a", "model": "m"}
        save_result(result | {"quality": 0.8}, self.dir / "eval")
        save_result(result | {"quality": 0.95, "date": "2026-12-01"}, self.dir / "eval")
        route = r.Route((("a", "m"),), min_quality=0.9)
        self.assertIsNotNone(self.router(Scripted("a", [GOOD]), route=route,
                                         quality=QualityStore(self.dir / "eval")).run(task()).result)
        save_result(result | {"quality": 0.85, "date": "2026-12-02"}, self.dir / "eval")
        outcome = self.router(Scripted("a", [GOOD]), route=route, quality=QualityStore(self.dir / "eval")).run(task())
        self.assertIn("0.85", outcome.tried[0][1])

    def test_a_quality_measured_on_another_version_does_not_count(self):
        save_result({"date": "2026-12-01", "task": "write_summary", "task_version": "0", "provider": "a", "model": "m",
                     "quality": 1.0}, self.dir / "eval")
        outcome = self.router(Scripted("a", [GOOD]), route=r.Route((("a", "m"),), min_quality=0.9),
                              quality=QualityStore(self.dir / "eval")).run(task())
        self.assertIsNone(outcome.result)

    def test_the_budget_blocks_before_the_call(self):
        a = Scripted("a", [GOOD])
        outcome = self.router(a, budget={"day_usd": 0.001}).run(task())
        self.assertEqual((outcome.reason, a.seen), (r.BUDGET, []))
        self.assertEqual(self.journal.events("set_aside")[0]["reason"], r.BUDGET)

    def test_a_free_candidate_serves_when_the_budget_is_spent(self):
        a, b = Scripted("a", [GOOD]), Scripted("b", [GOOD], prices=None, free=True)
        self.assertEqual(self.router(a, b, budget={"day_usd": 0.0}).run(task()).result.provider, "b")

    def test_an_unknown_price_is_never_called(self):
        a = Scripted("a", [GOOD], prices=None)
        self.assertEqual((self.router(a).run(task()).reason, a.seen), (r.BUDGET, []))

    def test_an_unusable_provider_gives_its_reason(self):
        outcome = self.router(Scripted("b", [GOOD]), route=r.Route((("a", "m"), ("b", "m")), allow_unevaluated=True),
                              unusable={"a": "clé d'API absente"}).run(task())
        self.assertEqual(outcome.tried, (("a:m", "clé d'API absente"),))

    def test_a_task_without_route_is_unavailable(self):
        self.assertEqual(self.router(Scripted("a", [GOOD])).run(task(name="write_risks")).reason, r.UNAVAILABLE)

    def test_repairs_and_retries_are_budgeted_too(self):
        a = Scripted("a", ["x", GOOD])
        one_call = 0.0125                             # the estimate of one call, not of two
        outcome = self.router(a, budget={"day_usd": one_call, "critical_reserve": 0.0}).run(task())
        self.assertEqual((outcome.reason, len(a.seen)), (r.BUDGET, 1))


class ReuseTest(RouterCase):
    def test_a_resumed_bundle_reuses_the_archived_answer(self):
        self.router(Scripted("a", [GOOD]), bundle="b1").run(task())
        again = Scripted("a", [])
        outcome = self.router(again, bundle="b1").run(task())
        self.assertEqual((outcome.result.call_id, outcome.result.cost_usd, again.seen), ("id1", 0.0, []))

    def test_another_bundle_calls_again(self):
        self.router(Scripted("a", [GOOD]), bundle="b1").run(task())
        again = Scripted("a", [GOOD])
        self.router(again, bundle="b2").run(task())
        self.assertEqual(len(again.seen), 1)


def read(raw, schema=SCHEMA, **kw):
    return read_output(raw, task(output_schema=schema, **kw))


@needs_jsonschema
class OutputTest(unittest.TestCase):
    def test_fences_and_surrounding_text_are_set_aside(self):
        for raw in ("```json\n" + GOOD + "\n```", "Voici :\n" + GOOD + "\nFin", "<think>Un {objet} ?</think>\n" + GOOD):
            self.assertEqual(read(raw).output, {"items": ["un"]})

    def test_out_of_schema_outputs_are_refused_with_a_french_reason(self):
        for raw, word in (('{"items": ["un"], "autre": 1}', "champ non prévu : autre"), ('{"items": []}', "1 au moins"),
                          ("[]", "objet JSON"), ("", "illisible"), ('{"items": ["' + "x" * 30 + '"]}', "20 au plus"),
                          ('{"items": [NaN]}', "constante"), ("{}", "obligatoire absent : items"),
                          ('{"items": "un"}', "type attendu : liste")):
            reading = read(raw)
            self.assertIsNone(reading.output, raw)
            self.assertIn(word, reading.error)
            self.assertEqual(reading.status, "invalid_output")

    def test_enumerated_values_are_compared_without_case(self):
        schema = {"type": "object", "required": ["k"], "properties": {"k": {"$ref": "#/$defs/kind"}},
                  "$defs": {"kind": {"enum": ["fact", "Zone euro"]}}}
        self.assertEqual(read('{"k": "Zone Euro"}', schema).output, {"k": "Zone euro"})
        self.assertIn("valeur non prévue", read('{"k": "zone"}', schema).error)

    def test_blocks_are_read_one_by_one(self):
        schema = {"type": "object", "additionalProperties": False, "required": ["a", "b"], "properties": {
            "a": {"$ref": "#/$defs/texts"}, "b": {"$ref": "#/$defs/texts"}}, "$defs": {"texts": SCHEMA["properties"]["items"]}}
        reading = read('{"a": ["un"], "b": []}', schema, blocks=("a", "b"))
        self.assertEqual(reading.output, {"a": ["un"]})
        self.assertIn("1 au moins", reading.block_errors["b"])
        reading = read('{"a": ["un"], "inconnu": 1}', schema, blocks=("a", "b"))
        self.assertEqual((reading.output, reading.block_errors), ({"a": ["un"]}, {"b": "bloc absent de la réponse"}))
        reading = read('{"a": []}', schema, blocks=("a", "b"))
        self.assertIsNone(reading.output)
        self.assertEqual(set(reading.block_errors), {"a", "b"})

    def test_the_portable_schema_keeps_properties_named_like_keywords(self):
        schema = {"type": "object", "properties": {"title": {"type": "string", "maxLength": 3},
                                                   "format": {"type": "array", "maxItems": 2, "items": {"type": "string"}}}}
        self.assertEqual(portable_schema(schema), {"type": "object", "properties": {
            "title": {"type": "string"}, "format": {"type": "array", "items": {"type": "string"}}}})


class RouteTest(unittest.TestCase):
    def test_a_model_name_may_contain_a_colon(self):
        self.assertEqual(r.parse_route("t", {"candidates": ["local:qwen:14b"]}).candidates, (("local", "qwen:14b"),))

    def test_invalid_routes_are_refused(self):
        for table in ({"candidates": ["sansmodele"]}, {"candidates": ["a:m"], "min_quality": 2},
                      {"candidates": ["a:m"], "critical": "oui"}):
            with self.assertRaisesRegex(ValueError, "Configuration IA"):
                r.parse_route("t", table)

    def test_results_are_immutable(self):
        result = AIResult("", "a", "m", "t", "1", "ok", {}, Usage(), None, 0, None)
        self.assertEqual(replace(result, call_id="x").call_id, "x")


if __name__ == "__main__":
    unittest.main()
