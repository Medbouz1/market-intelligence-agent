"""Session provider: orders and answers exchanged through files with a Claude session (no key, no network).

``<root>/orders/<key>.json`` and ``<key>.md`` hold a request; the session writes ``<root>/answers/<key>.json``.
Without answer, ``run`` writes the order and raises ``Pending``; the next run reads the answer and applies the same
controls as for any provider. ``<key>`` is the task name and the first characters of its input fingerprint, then
``.repair1``, ``.repair2`` for the repairs, so an answer never serves another input. The session is paid by a
subscription: cost 0, usage unknown, model declared by the answer.
"""
from __future__ import annotations

import json
import os
import re
from importlib import resources
from pathlib import Path

from ..outputs import MAX_ERROR, load_json, read_object
from ..types import AIResult, Capabilities, Pending, ProviderUnavailable, input_fingerprint

ORDERS, ANSWERS, INDEX = "orders", "answers", "INDEX.md"
REPAIRS = 2
_LARGE = 1_000_000
_WRAPPER = ("key", "input_sha256", "model", "output")
_MARK = re.compile(r"\{\{(\w+)\}\}")


def order_key(task):
    """Name of the order: task, input fingerprint, repair number."""
    return task.name + "-" + (task.base or input_fingerprint(task))[:8] + (".repair" + str(task.repair) if task.repair else "")


def template(name):
    """French template of the package (``ai/tasks/_shared``)."""
    path = resources.files("market_intelligence.ai").joinpath("tasks").joinpath("_shared").joinpath(name)
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def fill(text, **values):
    """Template with its « {{name}} » marks replaced in one pass: an inserted value is never read again."""
    return _MARK.sub(lambda mark: str(values[mark[1]]) if mark[1] in values else mark[0], text)


def _write(path, text):
    """Write a file in one step: a session never reads half of an order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)


class SessionProvider:
    """``root``: the exchange directory of the run. ``wait=False``: a missing answer is an unavailability
    (the run ends without it) instead of a ``Pending``."""

    def __init__(self, name, table, *, root, clock, wait=True):
        self.name, self.root, self._clock, self._wait = name, Path(root), clock, wait
        self._repairs = table.get("repairs", REPAIRS)
        self._classes = frozenset(table.get("data_classes") or ["public"])

    def capabilities(self, model):
        return Capabilities(structured_output=False, max_context_tokens=_LARGE, max_output_tokens=_LARGE, tools=True,
                            vision=False, batch=False, prices_usd_per_mtok=None, data_classes=self._classes, free=True,
                            web=True, exchange=True, repairs=self._repairs)

    # --- orders ------------------------------------------------------------------------------

    def order_path(self, key):
        return self.root / ORDERS / (key + ".json")

    def answer_path(self, key):
        return self.root / ANSWERS / (key + ".json")

    def _order(self, task, key):
        return {"key": key, "task": task.name, "task_version": task.version, "input_sha256": input_fingerprint(task),
                "created_at": self._clock().isoformat(timespec="seconds"), "repair": task.repair,
                "answer_path": str(self.answer_path(key).resolve()), "rules": task.system,
                "instruction": task.instruction, "context": [{"id": p.id, "text": p.text} for p in task.context],
                "output_schema": task.output_schema}

    def _existing(self, key):
        """Order already written, when readable."""
        try:
            return load_json(self.order_path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def write_order(self, task):
        """Write the order in its two forms, once; True when it was written now."""
        key = order_key(task)
        existing = self._existing(key)
        if existing is not None and existing.get("input_sha256") == input_fingerprint(task):
            return False
        order = self._order(task, key)
        _write(self.order_path(key), json.dumps(order, ensure_ascii=False, indent=1) + "\n")
        _write(self.order_path(key).with_suffix(".md"), order_text(order))
        return True

    # --- answers -------------------------------------------------------------------------------

    def run(self, task, model, *, timeout_s):
        key = order_key(task)
        path = self.answer_path(key)
        if not path.is_file():
            if not self._wait:
                raise ProviderUnavailable("réponse de la session absente (" + key + ")")
            self.write_order(task)
            raise Pending(key, str(path))
        return self._read(task, key, path.read_text(encoding="utf-8-sig", errors="replace"))

    def _read(self, task, key, text):
        model, reading, raw = "modèle non déclaré", None, text
        wrapper, error = read_wrapper(text, key, input_fingerprint(task))
        if error is None:
            model, raw = wrapper["model"].strip(), json.dumps(wrapper["output"], ensure_ascii=False, sort_keys=True)
            reading = read_object(wrapper["output"], task)
            error = reading.error
        return AIResult(call_id="", provider=self.name, model=model, task=task.name, task_version=task.version,
                        status=reading.status if reading else "invalid_output",
                        output=reading.output if reading else None, usage=None, cost_usd=0.0, latency_ms=None,
                        error=error, raw=raw, block_errors=reading.block_errors if reading else {})


def read_wrapper(text, key, fingerprint):
    """(answer object, None), or (None, French error): the file must echo the key and the input of its order."""
    try:
        wrapper = load_json(text)
    except ValueError as exc:
        return None, "fichier de réponse illisible (JSON attendu) : " + str(exc)[:MAX_ERROR]
    if not isinstance(wrapper, dict):
        return None, "fichier de réponse : objet JSON attendu"
    absent = [name for name in _WRAPPER if name not in wrapper]
    if absent:
        return None, "fichier de réponse : champ absent : " + ", ".join(absent)
    if wrapper["key"] != key or wrapper["input_sha256"] != fingerprint:
        return None, "fichier de réponse : key ou input_sha256 différent de l'ordre " + key
    if not isinstance(wrapper["model"], str) or not wrapper["model"].strip():
        return None, "fichier de réponse : model absent"
    return wrapper, None


# --- readable forms ------------------------------------------------------------------------------

def order_text(order):
    """The order as the session reads it: complete, in French."""
    context = "\n\n".join("### " + part["id"] + "\n\n" + part["text"] for part in order["context"])
    schema = json.dumps(order["output_schema"], ensure_ascii=False, indent=1)
    return fill(template("session_order.md"), rules=order["rules"], instruction=order["instruction"], schema=schema,
                key=order["key"], input_sha256=order["input_sha256"], answer_path=order["answer_path"],
                task=order["task"], created_at=order["created_at"], context=context)


def write_index(root, keys, *, now, resume_command):
    """``orders/INDEX.md``: what a session reads first. Without pending order, it says there is nothing to do."""
    root = Path(root)
    rows = "\n".join("| " + str(n) + " | `" + str((root / ORDERS / (key + ".md")).resolve()) + "` | `"
                     + str((root / ANSWERS / (key + ".json")).resolve()) + "` |" for n, key in enumerate(keys, 1))
    name = "session_index.md" if keys else "session_index_empty.md"
    text = fill(template(name), rows=rows, count=len(keys), now=now.isoformat(timespec="seconds"),
                resume_command=resume_command)
    _write(root / ORDERS / INDEX, text)
    return root / ORDERS / INDEX

