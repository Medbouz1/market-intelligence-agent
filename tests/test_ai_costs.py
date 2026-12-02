import unittest

from market_intelligence.ai.costs import cost_usd, estimate_cost, estimate_tokens, parse_prices
from market_intelligence.ai.types import AITask, Capabilities, ContextPart, Usage, input_fingerprint

HAIKU = parse_prices({"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125,
                      "long_threshold": 100_000, "long_input": 0.50, "long_output": 2.50,
                      "long_cache_read": 0.05, "long_cache_write": 0.625})
SONNET = parse_prices({"input": 2.0, "output": 10.0, "cache_read": 0.10, "cache_write": 2.50})


def task(**kw):
    base = dict(name="extract_facts", version="1", system="consigne", instruction="extrais",
                context=(ContextPart("D1", "texte du document", "public", False),),
                output_schema={"type": "object"}, max_output_tokens=1000, effort="low", data_class="public")
    return AITask(**(base | kw))


def caps(prices=SONNET, free=False):
    return Capabilities(structured_output=True, max_context_tokens=1_000_000, max_output_tokens=128_000,
                        tools=False, vision=False, batch=False, prices_usd_per_mtok=prices,
                        data_classes=frozenset({"public"}), free=free)


class CostTest(unittest.TestCase):
    def test_every_kind_of_token_is_priced(self):
        usage = Usage(input_tokens=1_000_000, output_tokens=100_000, cache_read_tokens=200_000,
                      cache_write_tokens=100_000)
        self.assertAlmostEqual(cost_usd(usage, SONNET), 2.0 + 1.0 + 0.02 + 0.25)

    def test_a_long_prompt_uses_the_second_rate_card_caches_included(self):
        self.assertAlmostEqual(cost_usd(Usage(input_tokens=100_000, output_tokens=0), HAIKU), 0.01)
        usage = Usage(input_tokens=50_000, output_tokens=1_000, cache_read_tokens=50_001)
        self.assertAlmostEqual(cost_usd(usage, HAIKU), (50_000 * 0.5 + 50_001 * 0.05 + 1_000 * 2.5) / 1e6)

    def test_unknown_prices_give_no_cost_and_a_free_model_costs_zero(self):
        self.assertIsNone(cost_usd(Usage(10, 10), None))
        self.assertEqual(cost_usd(Usage(10, 10), None, free=True), 0.0)

    def test_a_negative_or_missing_price_is_refused(self):
        for table in ({"input": -1, "output": 2}, {"input": 1}, {"input": True, "output": 1},
                      {"input": 1, "output": float("nan")}):
            with self.assertRaisesRegex(ValueError, "prix"):
                parse_prices(table)

    def test_the_token_estimate_is_an_upper_bound_of_the_text(self):
        t = task(context=(ContextPart("D1", "x" * 2_500, "public", False),))
        self.assertGreaterEqual(estimate_tokens(t, chars_per_token=2.5), 1_000)

    def test_the_estimated_cost_counts_the_whole_output(self):
        t = task(max_output_tokens=10_000, context=(ContextPart("D1", "x" * 25_000, "public", True),))
        floor = (10_000 * 2.0 + 10_000 * 10.0) / 1e6
        self.assertGreater(estimate_cost(t, caps(), chars_per_token=2.5), floor)
        self.assertIsNone(estimate_cost(t, caps(prices=None), chars_per_token=2.5))
        self.assertEqual(estimate_cost(t, caps(prices=None, free=True), chars_per_token=2.5), 0.0)

    def test_the_estimate_uses_the_long_card_when_it_may_apply(self):
        def estimate(size):
            t = task(context=(ContextPart("D", "x" * size, "public", False),))
            return estimate_cost(t, caps(HAIKU), chars_per_token=2.5)
        self.assertGreater(estimate(300_000), 50 * estimate(1_000))


class FingerprintTest(unittest.TestCase):
    def test_same_task_same_fingerprint_and_every_part_counts(self):
        base = input_fingerprint(task())
        self.assertEqual(base, input_fingerprint(task()))
        self.assertEqual(len(base), 64)
        for change in (dict(version="2"), dict(system="autre"), dict(instruction="autre"), dict(effort="high"),
                       dict(max_output_tokens=9), dict(output_schema={"type": "array"}),
                       dict(context=(ContextPart("D2", "texte du document", "public", False),))):
            self.assertNotEqual(base, input_fingerprint(task(**change)), change)


if __name__ == "__main__":
    unittest.main()
