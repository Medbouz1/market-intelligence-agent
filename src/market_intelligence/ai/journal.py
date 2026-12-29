"""Append-only journal of the AI calls (JSONL, one file per month) with the raw responses archived beside it.

Each call writes two lines: « start » with the estimated cost, before the request, and « call » with the
measured cost, after it. A call that never ended keeps its estimate, so a crash cannot hide a spending. An answer
read from a session's file writes one « call » line, once. Other events (orders written, candidates set aside,
elements refused, alerts) are lines of their own. No key, no header and no whole document ever enters the
journal: secrets are scrubbed and every free text is cut.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from ..fmt import PARIS
from ..runstate import EditionLock

MAX_TEXT = 400
_SCRUBBED = "[clé masquée]"


class CallJournal:
    """``root``: the ``ai_calls`` directory (created on the first record). ``clock`` returns an aware datetime."""

    def __init__(self, root, *, clock, bundle_id=None, secrets=()):
        self.root, self.clock, self.bundle_id = Path(root), clock, bundle_id
        self._secrets = [secret for secret in secrets if secret]

    # --- writing -----------------------------------------------------------------------

    def start(self, **fields):
        """The call is about to be sent: its estimate is committed to the budget."""
        self._append("start", fields)

    def end(self, *, raw="", **fields):
        """The call ended, in any way; its raw response is archived and referred to by hash."""
        self._append("call", fields | {"raw_sha256": self._archive(raw)})

    def event(self, kind, **fields):
        """Any other fact worth keeping: order written, candidate set aside, element refused, alert."""
        self._append(kind, fields)

    def event_once(self, kind, **fields):
        """The same event is written once a month: a run that reads the same answers again adds nothing."""
        wanted = {"type": kind, "bundle_id": self.bundle_id} | self._clean(fields)
        if not any(all(record.get(key) == value for key, value in wanted.items()) for record in self.records()):
            self._append(kind, fields)

    def _append(self, kind, fields):
        now = self.clock().astimezone(PARIS)
        record = {"type": kind, "at": now.isoformat(timespec="seconds"), "bundle_id": self.bundle_id}
        line = json.dumps(record | self._clean(fields), ensure_ascii=False, sort_keys=True)
        path = self._path(now)
        with EditionLock(self.root, wait=True):           # a study and an edition may write at once
            torn = path.exists() and path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(("\n" if torn else "") + line + "\n")
                handle.flush()
                os.fsync(handle.fileno())

    def _body(self, raw):
        body = self._scrub(raw).encode("utf-8")
        return body, hashlib.sha256(body).hexdigest()

    def _archive(self, raw):
        if not raw:
            return None
        body, digest = self._body(raw)
        path = self._raw_path(digest)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        return digest

    def _scrub(self, text):
        for secret in self._secrets:
            text = text.replace(secret, _SCRUBBED)
        return text

    def _clean(self, value):
        if isinstance(value, dict):
            return {key: self._clean(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._clean(item) for item in value]
        if isinstance(value, str):
            text = self._scrub(value)
            return text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1] + "…"
        return value

    # --- reading -----------------------------------------------------------------------

    def _path(self, moment):
        return self.root / ("calls-" + moment.astimezone(PARIS).strftime("%Y-%m") + ".jsonl")

    def _raw_path(self, digest):
        return self.root / "raw" / digest[:2] / (digest + ".txt")

    def raw(self, digest):
        """Archived raw response."""
        return self._raw_path(digest).read_text(encoding="utf-8")

    def records(self, moment=None):
        """Records of the month of ``moment`` (now by default). A torn line (interrupted write) holds no end
        of call: its « start » keeps counting. Any other unreadable line is an error, never a zero."""
        path = self._path(moment or self.clock())
        if not path.exists():
            return []
        out = []
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            if not line.strip(" \r\0"):                      # zeros: what a power cut leaves of a line
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as exc:
                if line.startswith('{"') and not line.rstrip().endswith("}"):
                    continue
                raise ValueError("Journal des appels IA illisible : " + path.name + ", ligne " + str(number)) from exc
        return out

    def calls(self, moment=None):
        return [record for record in self.records(moment) if record["type"] == "call"]

    def events(self, kind, moment=None):
        return [record for record in self.records(moment) if record["type"] == kind]

    def edition_calls(self, call_ids=()):
        """Calls of this bundle; without bundle, the calls named by ``call_ids``."""
        if self.bundle_id is None:
            return [call for call in self.calls() if call["call_id"] in set(call_ids)]
        return [call for call in self.calls() if call.get("bundle_id") == self.bundle_id]

    def _last(self, wanted):
        found = [call for call in self.calls() if all(call.get(key) == value for key, value in wanted.items())]
        return found[-1] if found else None

    def find_answer(self, *, task, task_version, provider, model, input_sha256):
        """Last valid answer of this bundle to the same input, or None: a resumed run never pays twice."""
        if self.bundle_id is None:
            return None
        found = self._last({"task": task, "task_version": task_version, "provider": provider, "model": model,
                            "input_sha256": input_sha256, "bundle_id": self.bundle_id, "status": "ok"})
        stored = found is not None and found.get("raw_sha256") and self._raw_path(found["raw_sha256"]).exists()
        return found if stored else None

    def find_raw(self, *, provider, input_sha256, raw):
        """Call already journaled for this very answer to this very input, or None."""
        return self._last({"provider": provider, "input_sha256": input_sha256, "bundle_id": self.bundle_id,
                           "raw_sha256": self._body(raw)[1] if raw else None})


def spent(records):
    """Dollars committed by ``records``: measured costs, else the estimates (unknown cost, call never ended)."""
    started = {r["call_id"]: r.get("estimated_cost_usd") or 0.0 for r in records if r["type"] == "start"}
    total = 0.0
    for record in records:
        if record["type"] == "call":
            estimate = started.pop(record["call_id"], 0.0)
            total += estimate if record.get("cost_usd") is None else record["cost_usd"]
    return total + sum(started.values())
