"""Versioned task definitions (``ai/tasks/<task>/``): prompt, output schema, examples, limits.

A writing task is a list of blocks: its schema and its rules are composed from the shared definitions
(``tasks/_shared/blocks.json`` and ``block_<name>.md``), so the single order of a session and the separate tasks of
an API provider follow the same rules. In the same way ``read_pages`` takes its keys, schema and rules, from
``research_press`` (``keys_of``). A task's content is hashed: ``task.toml`` carries the hash of the version it
declares, and a test refuses a prompt changed without a new version. Documents and dossiers are framed here as
delimited data.
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from .types import AITask, ContextPart

RESEARCH = ("research_press",)
AGENT = ("plan_research", "read_pages")                   # the same research, by a model that cannot browse
EXTRACTION = ("extract_facts", "extract_events", "extract_releases")
EDITION = ("write_edition",)
WRITING = ("write_summary", "write_diagnostic", "write_risks", "write_cross_asset", "write_sectors", "write_watch")
TASKS = RESEARCH + AGENT + EXTRACTION + EDITION + WRITING
_SHARED = "_shared"


@dataclass(frozen=True)
class TaskDef:
    name: str
    version: str
    stage: str                     # "research", "plan", "extract" or "write"
    system: str
    instruction: str
    schema: dict
    blocks: tuple
    examples: list
    max_output_tokens: int
    effort: str
    needs: tuple
    declared_hash: str
    content_hash: str

    def build(self, context, *, values=None, blocks=None, data_class="public"):
        """The ``AITask`` of one call; ``values`` fills the « {{name}} » marks of the system and instruction,
        ``blocks`` restricts a writing task to some of its blocks."""
        blocks = tuple(self.blocks if blocks is None else blocks)
        schema = compose(blocks) if blocks else self.schema
        return AITask(name=self.name, version=self.version, system=_fill(self.system, values),
                      context=tuple(context), instruction=_fill(self.instruction, values), output_schema=schema,
                      max_output_tokens=self.max_output_tokens, effort=self.effort, data_class=data_class,
                      needs=self.needs, blocks=blocks)


def _fill(text, values):
    for name, value in (values or {}).items():
        text = text.replace("{{" + name + "}}", str(value))
    return text


def _read(task, name):
    path = resources.files(__package__).joinpath("tasks").joinpath(task).joinpath(name)
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


# --- shared blocks -----------------------------------------------------------------------------

@lru_cache(maxsize=None)
def _definitions():
    return json.loads(_read(_SHARED, "blocks.json"))["$defs"]


def _refs(value):
    """Names of the definitions referred to by a schema."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "$ref":
                yield inner.removeprefix("#/$defs/")
            else:
                yield from _refs(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _refs(inner)


def _reachable(names):
    found, todo = {}, list(names)
    while todo:
        name = todo.pop()
        if name not in found:
            found[name] = _definitions()[name]
            todo += _refs(found[name])
    return {name: found[name] for name in sorted(found)}


def compose(blocks):
    """JSON schema of an answer made of ``blocks``."""
    return {"type": "object", "additionalProperties": False, "required": list(blocks),
            "properties": {block: {"$ref": "#/$defs/" + block} for block in blocks}, "$defs": _reachable(blocks)}


# --- loading --------------------------------------------------------------------------------------

def _examples_text(examples):
    if not examples:
        return ""
    parts = ["\n\n# Exemples (fictifs)\n"]
    for example in examples:
        parts.append("Entrée :\n" + example["input"].strip() + "\n\nRéponse :\n"
                     + json.dumps(example["output"], ensure_ascii=False, indent=1) + "\n")
    return "\n".join(parts)


def _borrowed(meta):
    """(schema, rules) of the keys that a task takes from another one: both answers obey the same text."""
    schema, prompt = json.loads(_read(meta["keys_of"], "schema.json")), _read(meta["keys_of"], "prompt.md")
    rules = [re.search("^## `" + key + r"\[\].*?(?=^#)", prompt, re.M | re.S)[0] for key in meta["keys"]]
    return schema | {"required": meta["keys"], "properties": {key: schema["properties"][key] for key in meta["keys"]}}, rules


def _system(name, meta, examples, rules):
    parts = [_read(_SHARED, meta["stage"] + ".md"), _read(name, "prompt.md")] + rules
    parts += [_read(_SHARED, "block_" + block + ".md") for block in meta.get("blocks") or []]
    return "\n\n".join(part.strip() for part in parts) + _examples_text(examples)


@lru_cache(maxsize=None)
def load_task(name):
    """Definition of a task, read from the package."""
    if name not in TASKS:
        raise ValueError("Tâche IA inconnue : " + str(name))
    meta = tomllib.loads(_read(name, "task.toml"))
    blocks, examples = tuple(meta.get("blocks") or ()), json.loads(_read(name, "examples.json"))
    borrowed, rules = _borrowed(meta) if meta.get("keys_of") else (None, [])
    schema = compose(blocks) if blocks else borrowed or json.loads(_read(name, "schema.json"))
    system = _system(name, meta, examples, rules)
    content = json.dumps([system, meta["instruction"], schema, meta["max_output_tokens"], meta["effort"],
                          meta.get("needs") or []], ensure_ascii=False, sort_keys=True)
    return TaskDef(name=name, version=meta["version"], stage=meta["stage"], system=system,
                   instruction=meta["instruction"].strip(), schema=schema, blocks=blocks, examples=examples,
                   max_output_tokens=meta["max_output_tokens"], effort=meta["effort"],
                   needs=tuple(meta.get("needs") or ()), declared_hash=meta["content_sha256"],
                   content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest())


# --- framing of the data -----------------------------------------------------------------

def _tag(kind, text):
    """Delimiter that the text cannot contain: it carries the hash of the text itself."""
    return kind + "-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def document_part(doc_id, text, *, title="", publisher="", published="", data_class="public"):
    """A document as delimited data: metadata and body inside the same unforgeable delimiter."""
    body = "\n".join(["Titre : " + title, "Émetteur : " + publisher, "Publication : " + published, "", text])
    tag = _tag("document", body)
    return ContextPart(doc_id, "<" + tag + ' id="' + doc_id + '">\n' + body + "\n</" + tag + ">", data_class)


def dossier_part(text, *, part_id="DOSSIER", cache=False):
    """The computed dossier, framed as data as well: its facts come from documents."""
    tag = _tag("dossier", text)
    return ContextPart(part_id, "<" + tag + ">\n" + text + "\n</" + tag + ">", "public", cache)
