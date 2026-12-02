"""Claude through the official ``anthropic`` SDK (Messages API, billed API access, never a chat subscription).

- Structured output: ``output_config.format`` with the task's schema; the answer is validated again locally.
- Adaptive thinking with ``output_config.effort``; no sampling parameter (the API refuses them).
- Prompt caching: one breakpoint on the system prompt, one on the last context part marked ``cache``.
- Streaming, so a long answer never hits an idle timeout. SDK retries are off: the router retries, under budget.
- ``stop_reason``: « refusal » raises ``Refused``; a truncated answer is an invalid output.
- Server-side refusal fallbacks are not used: the design moves a refusal to the route's next candidate, with
  its own budget check and its own line in the journal, and never works around it inside a call.

The key comes from the environment variable named by the configuration and is passed explicitly, so the SDK
reads no other credential of the machine. The base URL is explicit for the same reason.
"""
from __future__ import annotations

import time

from ..outputs import Reading, read_output
from ..types import (AIResult, AuthError, InvalidRequest, ProviderUnavailable, RateLimited, Refused, Usage)
from . import capabilities_of

DEFAULT_BASE_URL = "https://api.anthropic.com"
TRUNCATED = {"max_tokens": "réponse coupée : sortie maximale atteinte",
             "model_context_window_exceeded": "réponse coupée : contexte du modèle dépassé"}
_NOT_SENT = ("ConnectError", "ConnectTimeout", "PoolTimeout")
_AUTH_STATUS, _BUSY_STATUS = (401, 402, 403), (408, 409, 429)
_AUTH_TYPES = ("authentication_error", "billing_error", "permission_error")
_SERVER_TYPES = ("api_error", "overloaded_error", "timeout_error")


def _client(key, base_url, timeout_s):
    import anthropic
    return anthropic.Anthropic(api_key=key, base_url=base_url, timeout=timeout_s, max_retries=0)


class AnthropicProvider:
    """``client_factory(key, base_url, timeout_s)`` is replaced in tests by a client without network."""

    def __init__(self, name, table, key, client_factory=_client):
        self.name, self._table, self._key, self._factory = name, table, key, client_factory
        self._base_url = table.get("base_url") or DEFAULT_BASE_URL

    def capabilities(self, model):
        return capabilities_of(self.name, self._table, model)

    def run(self, task, model, *, timeout_s):
        import anthropic
        started = time.monotonic()
        opened = [False]
        try:
            message = self._stream(task, model, timeout_s, opened)
        except anthropic.APIStatusError as exc:
            raise _status_error(exc) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailable("connexion impossible : " + type(exc).__name__,
                                      billed_unknown=opened[0] or not _never_sent(exc)) from exc
        except anthropic.AnthropicError as exc:
            raise InvalidRequest("SDK anthropic : " + str(exc)) from exc
        except OSError as exc:
            raise ProviderUnavailable("flux interrompu : " + type(exc).__name__, billed_unknown=True) from exc
        return self._result(task, model, message, int(1000 * (time.monotonic() - started)))

    def _stream(self, task, model, timeout_s, opened):
        import httpx2
        client = self._factory(self._key, self._base_url, timeout_s)
        try:
            with client.messages.stream(**request_parameters(task, model)) as stream:
                opened[0] = True
                return stream.get_final_message()
        except httpx2.HTTPError as exc:               # a broken stream surfaces unwrapped
            raise ProviderUnavailable("flux interrompu : " + type(exc).__name__, billed_unknown=True) from exc

    def _result(self, task, model, message, latency_ms):
        usage, raw = _usage(message.usage), _text(message)
        if message.stop_reason == "refusal":
            category = getattr(message.stop_details, "category", None) if message.stop_details else None
            raise Refused("refus du modèle (catégorie : " + str(category or "non précisée") + ")", usage=usage, raw=raw)
        cut = TRUNCATED.get(message.stop_reason)
        reading = Reading(None, cut) if cut else read_output(raw, task)
        return AIResult(call_id="", provider=self.name, model=message.model or model, task=task.name,
                        task_version=task.version, status=reading.status, output=reading.output, usage=usage,
                        cost_usd=None, latency_ms=latency_ms, error=reading.error, raw=raw,
                        stop_reason=message.stop_reason, block_errors=reading.block_errors)


def request_parameters(task, model):
    """Keyword arguments of ``client.messages.stream`` for a task."""
    import anthropic
    return {
        "model": model,
        "max_tokens": task.max_output_tokens,
        "system": [{"type": "text", "text": task.system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": _content(task)}],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": task.effort,
                          "format": {"type": "json_schema", "schema": anthropic.transform_schema(task.output_schema)}},
    }


def _content(task):
    """Context parts then the instruction; the breakpoint sits on the last part of the stable prefix."""
    blocks = [{"type": "text", "text": part.text} for part in task.context]
    cached = [n for n, part in enumerate(task.context) if part.cache]
    if cached:
        blocks[cached[-1]]["cache_control"] = {"type": "ephemeral"}
    return blocks + [{"type": "text", "text": task.instruction}]


def _text(message):
    """Answer text: blocks are read by type (an answer may begin with thinking blocks)."""
    return "".join(block.text for block in message.content if block.type == "text")


def _usage(usage):
    return Usage(input_tokens=usage.input_tokens or 0, output_tokens=usage.output_tokens or 0,
                 cache_read_tokens=usage.cache_read_input_tokens or 0,
                 cache_write_tokens=usage.cache_creation_input_tokens or 0)


def _never_sent(exc):
    """True when the connection itself failed: the request was not received, so not billed."""
    cause = exc.__cause__
    return cause is not None and type(cause).__name__ in _NOT_SENT


def _retry_after(exc):
    value = exc.response.headers.get("retry-after") if exc.response is not None else None
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None


def _status_error(exc):
    """Typed error of an HTTP status. An error sent inside an open stream carries its type, with status 200."""
    kind, status = getattr(exc, "type", None), exc.status_code
    message = str(status) + " " + str(kind or type(exc).__name__)
    if getattr(exc, "error_code", None):
        message += " (" + str(exc.error_code) + ")"
    streaming = status < 400
    if status in _AUTH_STATUS or kind in _AUTH_TYPES or _spend_cap(exc):
        return AuthError(message)
    if status == 429 or kind == "rate_limit_error":
        return RateLimited(message, retry_after=_retry_after(exc), billed_unknown=streaming)
    if status >= 500 or status in _BUSY_STATUS or kind in _SERVER_TYPES:
        return ProviderUnavailable(message, billed_unknown=streaming)
    return InvalidRequest(message + " : " + str(getattr(exc, "api_message", None) or exc)[:200])


def _spend_cap(exc):
    """A spend cap reached at the provider does not clear by waiting: the provider is cut, not retried."""
    return "spend_limit" in str(getattr(exc, "error_code", None) or "")
