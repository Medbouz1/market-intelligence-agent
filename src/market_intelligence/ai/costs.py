"""Prices, cost of a call and cost estimates. Pure functions; every price comes from the configuration.

The estimate is an upper bound: tokens counted from the characters (``chars_per_token`` is set low on purpose),
the whole output allowance, and the cache-write price, since the system prompt is always marked as cached.
"""
from __future__ import annotations

import json
import math

from .types import Prices

MTOK = 1_000_000
OVERHEAD_TOKENS = 600          # wrappers and the output-format instructions added by the provider


def _price(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("Configuration IA : prix invalide (" + name + " : " + repr(value) + ")")
    return float(value)


def _card(table, prefix=""):
    """(input, output, cache read, cache write); the cache prices default to the input price and 1.25 times it."""
    base = _price(table.get(prefix + "input"), prefix + "input")
    output = _price(table.get(prefix + "output"), prefix + "output")
    read = _price(table.get(prefix + "cache_read", base), prefix + "cache_read")
    write = _price(table.get(prefix + "cache_write", base * 1.25), prefix + "cache_write")
    return base, output, read, write


def parse_prices(table):
    """``Prices`` of a configuration table, or None without table."""
    if not table:
        return None
    threshold = table.get("long_threshold")
    if threshold is None:
        return Prices(*_card(table))
    if isinstance(threshold, bool) or not isinstance(threshold, int) or threshold <= 0:
        raise ValueError("Configuration IA : prix invalide (long_threshold : " + repr(threshold) + ")")
    return Prices(*_card(table), long_threshold=threshold, long=Prices(*_card(table, "long_")))


def _rate(prices, prompt_tokens):
    long_prompt = prices.long is not None and prompt_tokens > prices.long_threshold
    return prices.long if long_prompt else prices


def cost_usd(usage, prices, free=False):
    """Cost of the reported tokens; 0 for a free model, None when the prices are unknown."""
    if free:
        return 0.0
    if prices is None:
        return None
    rate = _rate(prices, usage.prompt_tokens)
    return (usage.input_tokens * rate.input + usage.output_tokens * rate.output
            + usage.cache_read_tokens * rate.cache_read + usage.cache_write_tokens * rate.cache_write) / MTOK


def _tokens(text, chars_per_token):
    return math.ceil(len(text) / chars_per_token)


def estimate_tokens(task, *, chars_per_token):
    """Upper bound of the prompt tokens: system, context, instruction and output schema."""
    schema = json.dumps(task.output_schema, ensure_ascii=False)
    texts = [task.system, task.instruction, schema] + [part.text for part in task.context]
    return OVERHEAD_TOKENS + sum(_tokens(text, chars_per_token) for text in texts)


def estimate_cost(task, capabilities, *, chars_per_token):
    """Upper bound of the cost of one call; 0 for a free model, None when the prices are unknown."""
    if capabilities.free:
        return 0.0
    if capabilities.prices_usd_per_mtok is None:
        return None
    prompt = estimate_tokens(task, chars_per_token=chars_per_token)
    rate = _rate(capabilities.prices_usd_per_mtok, prompt)
    return (prompt * max(rate.input, rate.cache_write) + task.max_output_tokens * rate.output) / MTOK
