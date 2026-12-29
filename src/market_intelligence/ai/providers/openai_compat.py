"""OpenAI and compatible servers through the official ``openai`` SDK (chat completions, ``base_url``).

Capabilities are declared in the configuration, never assumed: a compatible interface guarantees neither the
respect of a schema nor the context size. Without native structured output, or when the server refuses one of our
schemas, the schema is given in the prompt and the answer is validated locally like any other. The ``local`` profile is this adapter with a local
``base_url``, no key, and ``free = true`` in its capabilities.
"""
from __future__ import annotations

import json
import time

from ..outputs import Reading, portable_schema, read_output
from ..types import (AIResult, AuthError, InvalidRequest, ProviderUnavailable, RateLimited, Refused, Usage)
from . import capabilities_of

NO_KEY = "aucune-cle"                  # the SDK wants a non-empty key; a local server ignores it
_NOT_SENT = ("ConnectError", "ConnectTimeout", "PoolTimeout")
_SCHEMA_NOTE = ("\n\nRéponds uniquement par un objet JSON valide, sans texte autour, conforme à ce schéma JSON :\n")


def _client(key, base_url, timeout_s):
    import openai
    return openai.OpenAI(api_key=key or NO_KEY, base_url=base_url, timeout=timeout_s, max_retries=0)


class OpenAICompatProvider:
    """``client_factory(key, base_url, timeout_s)`` is replaced in tests by a client without network."""

    def __init__(self, name, table, key, client_factory=_client):
        if not table.get("base_url"):
            raise ValueError("Configuration IA : " + name + " : base_url obligatoire")
        self.name, self._table, self._key, self._factory = name, table, key, client_factory

    def capabilities(self, model):
        return capabilities_of(self.name, self._table, model)

    def run(self, task, model, *, timeout_s):
        import openai
        started = time.monotonic()
        client = self._factory(self._key, self._table["base_url"], timeout_s)
        try:
            response = self._create(client, task, model)
        except openai.APIStatusError as exc:
            raise _status_error(exc) from exc
        except openai.APIConnectionError as exc:
            raise ProviderUnavailable("connexion impossible : " + type(exc).__name__,
                                      billed_unknown=not _never_sent(exc)) from exc
        except openai.OpenAIError as exc:
            raise InvalidRequest("SDK openai : " + str(exc)) from exc
        return self._result(task, model, response, int(1000 * (time.monotonic() - started)))

    def _create(self, client, task, model):
        import openai
        try:
            return client.chat.completions.create(**self.request_parameters(task, model))
        except openai.APIStatusError as exc:
            caps = self.capabilities(model)
            if exc.status_code not in (400, 422) or not (caps.structured_output and caps.json_mode):
                raise
            return client.chat.completions.create(**self.request_parameters(task, model, schema=False))

    def request_parameters(self, task, model, schema=True):
        """Keyword arguments of ``client.chat.completions.create``; ``schema=False``: the schema goes in the prompt."""
        caps = self.capabilities(model)
        system = task.system
        parameters = {"model": model,
                      self._table.get("max_tokens_param", "max_completion_tokens"): task.max_output_tokens}
        if caps.structured_output and schema:
            parameters["response_format"] = {"type": "json_schema", "json_schema": {
                "name": task.name, "strict": True, "schema": portable_schema(task.output_schema)}}
        else:
            system += _SCHEMA_NOTE + json.dumps(task.output_schema, ensure_ascii=False)
            if caps.json_mode:
                parameters["response_format"] = {"type": "json_object"}
        if caps.effort:
            parameters["reasoning_effort"] = task.effort
        content = "\n\n".join([part.text for part in task.context] + [task.instruction])
        parameters["messages"] = [{"role": "system", "content": system}, {"role": "user", "content": content}]
        return parameters

    def _result(self, task, model, response, latency_ms):
        usage = _usage(response.usage)
        if not response.choices:
            raise ProviderUnavailable("réponse sans contenu", usage=usage)
        choice = response.choices[0]
        raw = _text(choice.message.content)
        if getattr(choice.message, "refusal", None) or choice.finish_reason == "content_filter":
            raise Refused("refus du modèle (" + str(choice.finish_reason) + ")", usage=usage, raw=raw)
        cut = choice.finish_reason == "length"
        reading = Reading(None, "réponse coupée : sortie maximale atteinte") if cut else read_output(raw, task)
        return AIResult(call_id="", provider=self.name, model=response.model or model, task=task.name,
                        task_version=task.version, status=reading.status, output=reading.output, usage=usage,
                        cost_usd=None, latency_ms=latency_ms, error=reading.error, raw=raw,
                        stop_reason=choice.finish_reason, block_errors=reading.block_errors)


def _text(content):
    """Text of a message; some servers send it in parts, with the thoughts of the model apart."""
    if isinstance(content, list):
        return "".join(part["text"] for part in content if part.get("type") == "text")
    return content or ""


def _usage(usage):
    """Tokens reported by the server; cached prompt tokens are read at the cache price, the rest in full.
    None when the server reports nothing: the budget then counts the whole estimate."""
    prompt = getattr(usage, "prompt_tokens", None) or 0
    # Some servers count the thoughts in the total alone.
    written = max(getattr(usage, "completion_tokens", None) or 0, (getattr(usage, "total_tokens", None) or 0) - prompt)
    if not prompt or not written:
        return None
    details = getattr(usage, "prompt_tokens_details", None)
    cached = min((getattr(details, "cached_tokens", None) or 0) if details else 0, prompt)
    return Usage(input_tokens=prompt - cached, output_tokens=written, cache_read_tokens=cached)


def _never_sent(exc):
    cause = exc.__cause__
    return cause is not None and type(cause).__name__ in _NOT_SENT


def _retry_after(exc):
    value = exc.response.headers.get("retry-after") if exc.response is not None else None
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None


def _status_error(exc):
    status, code = exc.status_code, str(getattr(exc, "code", None) or "")
    message = str(status) + " " + (code or type(exc).__name__)
    if status in (401, 402, 403) or code == "insufficient_quota":
        return AuthError(message)
    if status == 429:
        return RateLimited(message, retry_after=_retry_after(exc))
    if status >= 500 or status in (408, 409):
        return ProviderUnavailable(message)
    return InvalidRequest(message + " : " + str(exc)[:200])
