"""Replay adapter: archived answers found by (task, version, input fingerprint). Never uses the network.

Two sources, in the ``path`` of its table:
- a ``.json`` file: ``{"responses": [{"task", "version", "input", "output" or "raw", "usage"}]}``, where
  ``input`` is the fingerprint, or « * » (any input, tests only, with ``any_input = true``);
- a directory: a call journal (``calls-*.jsonl`` and ``raw/``), to replay an edition.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..outputs import read_output
from ..types import AIResult, Capabilities, ProviderUnavailable, Usage, input_fingerprint

ANY = "*"
_CAPABILITIES = Capabilities(structured_output=True, max_context_tokens=10_000_000, max_output_tokens=1_000_000,
                             tools=False, vision=False, batch=False, prices_usd_per_mtok=None,
                             data_classes=frozenset({"public", "private"}), free=True, web=True)


def _raw_text(entry):
    return entry["raw"] if "raw" in entry else json.dumps(entry["output"], ensure_ascii=False)


def _from_file(path):
    entries = json.loads(path.read_text(encoding="utf-8"))["responses"]
    return {(e["task"], e["version"], e["input"]): (_raw_text(e), e.get("usage") or {}) for e in entries}


def _journal_rows(root):
    for path in sorted(root.glob("calls-*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().endswith("}"):
                yield json.loads(line)


def _from_journal(root):
    out = {}
    for row in _journal_rows(root):
        digest = row.get("raw_sha256") if row.get("type") == "call" and row.get("status") == "ok" else None
        raw = root / "raw" / digest[:2] / (digest + ".txt") if digest else None
        if raw is not None and raw.is_file():
            key = (row["task"], row["task_version"], row["input_sha256"])
            out[key] = (raw.read_text(encoding="utf-8"), row.get("usage") or {})
    return out


class ReplayProvider:
    def __init__(self, name, table, responses=None):
        self.name, self._any_input = name, bool(table.get("any_input"))
        self._responses = responses if responses is not None else self._read(table)

    @staticmethod
    def _read(table):
        path = Path(table.get("path") or "")
        if path.is_file():
            return _from_file(path)
        if table.get("path") and path.is_dir():
            return _from_journal(path)
        raise ValueError("Configuration IA : rejeu : fichier ou journal introuvable : " + str(table.get("path")))

    def capabilities(self, model):
        return _CAPABILITIES

    def _find(self, task):
        key = (task.name, task.version, input_fingerprint(task))
        found = self._responses.get(key)
        if found is None and self._any_input:
            found = self._responses.get((task.name, task.version, ANY))
        return found

    def run(self, task, model, *, timeout_s):
        found = self._find(task)
        if found is None:
            raise ProviderUnavailable("aucune réponse archivée pour cette entrée (" + task.name + ")")
        raw, usage = found
        reading = read_output(raw, task)
        return AIResult(call_id="", provider=self.name, model=model, task=task.name, task_version=task.version,
                        status=reading.status, output=reading.output, usage=Usage(**usage), cost_usd=0.0,
                        latency_ms=0, error=reading.error, raw=raw, block_errors=reading.block_errors)
