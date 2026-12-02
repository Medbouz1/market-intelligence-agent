"""Types exchanged between the edition, the router and the providers, and the typed errors of a provider.

The business code knows no provider: it submits an ``AITask`` and receives an ``AIResult``. Pure data,
no I/O. The fields of ``docs/AI_PROVIDER_INTERFACE.md`` §2 come first; the fields that follow have defaults.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Protocol

DATA_CLASSES = ("public", "private")
EFFORTS = ("low", "medium", "high")
STATUSES = ("ok", "invalid_output", "refused", "error")


@dataclass(frozen=True)
class Prices:
    """Dollars per million tokens. ``long`` replaces the card when the whole prompt exceeds ``long_threshold``."""
    input: float
    output: float
    cache_read: float
    cache_write: float
    long_threshold: int | None = None
    long: "Prices | None" = None


@dataclass(frozen=True)
class Capabilities:
    structured_output: bool
    max_context_tokens: int
    max_output_tokens: int
    tools: bool
    vision: bool
    batch: bool
    prices_usd_per_mtok: Prices | None
    data_classes: frozenset
    free: bool = False             # no marginal cost (local model, subscription session, replay)
    json_mode: bool = False
    effort: bool = False
    web: bool = False              # can open web pages by itself
    exchange: bool = False         # answers through files, possibly on a later run
    repairs: int = 1               # repair requests accepted for one candidate


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def prompt_tokens(self):
        """Every prompt token, cached or not."""
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens


@dataclass(frozen=True)
class ContextPart:
    """One identified piece of context: a delimited document or the dossier. ``cache`` marks a stable prefix."""
    id: str
    text: str
    data_class: str = "public"
    cache: bool = False


@dataclass(frozen=True)
class AITask:
    name: str
    version: str
    system: str
    context: tuple
    instruction: str
    output_schema: dict
    max_output_tokens: int
    effort: str
    data_class: str
    needs: tuple = ()              # capabilities the provider must declare, e.g. ("web",)
    blocks: tuple = ()             # top-level keys of the output checked one by one
    repair: int = 0                # 0 for the first request, then the number of the repair
    base: str = ""                 # fingerprint of the first request, for a repair


@dataclass(frozen=True)
class AIResult:
    call_id: str
    provider: str
    model: str
    task: str
    task_version: str
    status: str
    output: dict | None
    usage: Usage | None            # None: the provider reported nothing
    cost_usd: float | None
    latency_ms: int | None
    error: str | None
    raw: str = field(default="", repr=False)
    stop_reason: str | None = None
    block_errors: dict = field(default_factory=dict)      # {block: French error} of the blocks out of schema


class AIProvider(Protocol):
    name: str

    def capabilities(self, model: str) -> Capabilities: ...

    def run(self, task: AITask, model: str, *, timeout_s: float) -> AIResult: ...


# --- errors ------------------------------------------------------------------------

class ProviderError(Exception):
    """Failure of one call. ``usage`` is set when the provider reported tokens; ``billed_unknown`` when the
    request may have been billed without a report (the budget then counts the whole estimate)."""

    def __init__(self, message, *, usage=None, billed_unknown=False, raw=""):
        super().__init__(message)
        self.usage, self.billed_unknown, self.raw = usage, billed_unknown, raw


class RateLimited(ProviderError):
    """Rate limit (429). ``retry_after``: seconds asked by the provider, or None."""

    def __init__(self, message, *, retry_after=None, **kw):
        super().__init__(message, **kw)
        self.retry_after = retry_after


class ProviderUnavailable(ProviderError):
    """Network, timeout or server error (5xx)."""


class AuthError(ProviderError):
    """Missing or refused key, or account without access: the provider is cut for the whole run."""


class InvalidRequest(ProviderError):
    """Malformed request (4xx): a defect of the code, never retried."""


class Refused(ProviderError):
    """The model declined. Never worked around: the router moves to the next candidate."""


class Pending(Exception):
    """The answer is not there yet: an order has been written, the run stops and waits for it."""

    def __init__(self, key, path=None):
        super().__init__("réponse attendue : " + key)
        self.key, self.path = key, path


# --- fingerprint -------------------------------------------------------------------

def input_fingerprint(task):
    """SHA-256 of everything the model reads for a task: the key of the replay and of the call journal."""
    content = {"task": task.name, "version": task.version, "system": task.system,
               "context": [[part.id, part.text, part.data_class] for part in task.context],
               "instruction": task.instruction, "schema": task.output_schema,
               "max_output_tokens": task.max_output_tokens, "effort": task.effort}
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
