"""``python -m market_intelligence.ai.check_answer <answer.json>``: form control of a session's answer.

Run by the session before it ends: the wrapper, the schema (block by block) and the rules that need no dossier
(advice, links, internal references, hearsay). The run applies every control again; this command only spares a
repair. It reads the order beside the answer, writes nothing and uses no network.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .outputs import load_json, read_object
from .prose import _MARKUP, _REFERENCE, advice_word, is_hearsay
from .providers.session import ORDERS, read_wrapper
from .types import AITask

_QUOTED = ("extract", "title", "url", "publisher", "origin", "note", "document", "refs", "mover", "event", "instrument",
           "release", "id", "forecast")


def _task(order):
    """The part of the order that the reading of an answer needs."""
    writes = order["task"].startswith("write_")
    blocks = tuple(order["output_schema"]["properties"]) if writes else ()
    return AITask(name=order["task"], version=order["task_version"], system="", context=(), instruction="",
                  output_schema=order["output_schema"], max_output_tokens=0, effort="low", data_class="public",
                  blocks=blocks)


def _texts(value, path=""):
    """(path, text) of every written text of an answer; quotations and identifiers are left alone."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key not in _QUOTED:
                yield from _texts(inner, path + "." + key if path else key)
    elif isinstance(value, list):
        for number, inner in enumerate(value, 1):
            yield from _texts(inner, path + "[" + str(number) + "]")
    elif isinstance(value, str) and value.strip():
        yield path, value


def _text_problems(text):
    word = advice_word(text)
    if word:
        yield "formulation de conseil (" + word + ")"
    if _MARKUP.search(text):
        yield "lien ou balisage interdit"
    if _REFERENCE.search(text):
        yield "référence interne dans le texte"
    if is_hearsay(text):
        yield "rumeur ou source non identifiée"


def check(path):
    """French problems of an answer file, [] when its form is right."""
    path = Path(path)
    order_path = path.parent.parent / ORDERS / path.name
    if not order_path.is_file():
        return ["ordre introuvable : " + order_path.name]
    if not path.is_file():
        return ["réponse introuvable : " + path.name]
    order = load_json(order_path.read_text(encoding="utf-8"))
    wrapper, error = read_wrapper(path.read_text(encoding="utf-8-sig", errors="replace"), order["key"], order["input_sha256"])
    if error:
        return [error]
    reading = read_object(wrapper["output"], _task(order))
    problems = [block + " : " + text for block, text in reading.block_errors.items()]
    if reading.error and not problems:
        problems = [reading.error]
    return problems + [where + " : " + text for where, value in _texts(reading.output or {}) for text in _text_problems(value)]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m market_intelligence.ai.check_answer",
                                     description="Contrôle de forme d'une réponse de session.")
    parser.add_argument("answer", help="fichier de réponse (dossier answers de l'exécution)")
    problems = check(parser.parse_args(argv).answer)
    text = json.dumps({"ok": not problems, "problems": problems}, ensure_ascii=False, indent=1)
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
