"""Reading of a model's answer: JSON, then the task's JSON schema. Nothing else leaves a provider.

A task made of blocks (``AITask.blocks``) is checked block by block: one block out of schema does not cost the
others. ``portable_schema`` is the subset of JSON Schema that strict-output providers accept; the full schema is
always applied here, whatever the provider enforced on its side.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

MAX_ERRORS, MAX_ERROR = 5, 200
UNREADABLE = "\ufffd"                           # a lone surrogate, which no file can hold, is read as this character
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")
_UNSUPPORTED = ("minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum", "uniqueItems", "pattern",
                "format", "$schema", "title")
_TYPES = {"object": "objet", "array": "liste", "string": "texte", "integer": "entier", "number": "nombre",
          "boolean": "booléen", "null": "null"}


@dataclass(frozen=True)
class Reading:
    """Outcome of the reading of an answer: ``output`` holds the valid part, None when nothing is usable."""
    output: dict | None
    error: str | None = None
    block_errors: dict = field(default_factory=dict)

    @property
    def status(self):
        return "invalid_output" if self.output is None else "ok"


def _reject_constant(name):
    raise ValueError("constante interdite : " + name)


def _json_text(raw):
    """The JSON object of an answer: thoughts, code fences and text around the outermost braces set aside."""
    text = _FENCE.sub("", (raw or "").rpartition("</think>")[2].strip())
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else text


def load_json(text):
    """JSON value of a text without NaN nor Infinity (ValueError otherwise), its lone surrogates ``UNREADABLE``."""
    value = json.loads(text, parse_constant=_reject_constant)
    return json.loads(json.dumps(value, ensure_ascii=False).encode("utf-8", "surrogatepass").decode("utf-8", "replace"))


def _resolve(schema, root):
    ref = schema.get("$ref")
    if not ref:
        return schema
    node = root
    for key in ref.removeprefix("#/").split("/"):
        node = node[key]
    return node


def _fix_case(value, schema, root):
    """Strings that match an enumerated value up to case take its exact spelling (providers may change case)."""
    schema = _resolve(schema, root)
    if isinstance(value, str) and "enum" in schema:
        if value not in schema["enum"]:
            return next((item for item in schema["enum"]
                         if isinstance(item, str) and item.casefold() == value.casefold()), value)
    elif isinstance(value, dict):
        properties = schema.get("properties", {})
        return {key: _fix_case(item, properties.get(key, {}), root) for key, item in value.items()}
    elif isinstance(value, list):
        return [_fix_case(item, schema.get("items", {}), root) for item in value]
    return value


# --- schema ---------------------------------------------------------------------------------

def _missing(error):
    return "champ obligatoire absent : " + ", ".join(k for k in error.validator_value if k not in error.instance)


def _unexpected(error):
    known = error.schema.get("properties", {})
    return "champ non prévu : " + ", ".join(sorted(k for k in error.instance if k not in known))


def _wrong_type(error):
    names = error.validator_value if isinstance(error.validator_value, list) else [error.validator_value]
    return "type attendu : " + " ou ".join(_TYPES.get(name, name) for name in names)


_MESSAGES = {
    "required": _missing, "additionalProperties": _unexpected, "type": _wrong_type,
    "enum": lambda e: "valeur non prévue (attendu : " + ", ".join(map(str, e.validator_value)) + ")",
    "maxLength": lambda e: "texte trop long (" + str(len(e.instance)) + " caractères, " + str(e.validator_value) + " au plus)",
    "minLength": lambda e: "texte trop court (" + str(e.validator_value) + " caractères au moins)",
    "maxItems": lambda e: "trop d'éléments (" + str(len(e.instance)) + ", " + str(e.validator_value) + " au plus)",
    "minItems": lambda e: "trop peu d'éléments (" + str(len(e.instance)) + ", " + str(e.validator_value) + " au moins)",
    "pattern": lambda e: "format non respecté (" + str(e.validator_value) + ")",
    "minimum": lambda e: "valeur trop petite (" + str(e.validator_value) + " au moins)",
    "maximum": lambda e: "valeur trop grande (" + str(e.validator_value) + " au plus)",
}


def _message(error):
    build = _MESSAGES.get(error.validator)
    return (error.json_path + " : " + (build(error) if build else error.message))[:MAX_ERROR]


def schema_error(output, schema):
    """First violations of the schema (French, short), or None."""
    from jsonschema import Draft202012Validator       # imported here: the edition without AI never needs it
    errors = sorted(Draft202012Validator(schema).iter_errors(output), key=lambda e: list(map(str, e.absolute_path)))
    if not errors:
        return None
    return "sortie hors schéma : " + " ; ".join(_message(error) for error in errors[:MAX_ERRORS])


def block_schema(schema, block):
    """Schema of one top-level key, with the shared definitions."""
    return dict(schema["properties"][block]) | {"$defs": schema.get("$defs", {})}


# --- reading -----------------------------------------------------------------------------------

def _read_blocks(output, schema, blocks):
    kept, errors = {}, {}
    for block in blocks:
        if block not in output:
            errors[block] = "bloc absent de la réponse"
            continue
        sub = block_schema(schema, block)
        value = _fix_case(output[block], sub, sub)
        error = schema_error(value, sub)
        if error:
            errors[block] = error
        else:
            kept[block] = value
    if kept:
        return Reading(kept, None, errors)
    return Reading(None, " ; ".join(block + " : " + error for block, error in errors.items()), errors)


def read_object(output, task):
    """``Reading`` of a JSON value against the schema of a task, block by block when it declares blocks."""
    if not isinstance(output, dict):
        return Reading(None, "sortie illisible : objet JSON attendu")
    if task.blocks:
        return _read_blocks(output, task.output_schema, task.blocks)
    output = _fix_case(output, task.output_schema, task.output_schema)
    error = schema_error(output, task.output_schema)
    return Reading(None, error) if error else Reading(output)


def read_output(raw, task):
    """``Reading`` of the text of an answer."""
    try:
        output = load_json(_json_text(raw))
    except ValueError as exc:
        return Reading(None, "sortie illisible (JSON attendu) : " + str(exc)[:MAX_ERROR])
    return read_object(output, task)


def portable_schema(schema):
    """Schema without the keywords that strict-output grammars refuse (checked locally instead)."""
    if isinstance(schema, dict):
        return {key: portable_schema(value) for key, value in schema.items()
                if not (key in _UNSUPPORTED and not isinstance(value, dict))}
    if isinstance(schema, list):
        return [portable_schema(item) for item in schema]
    return schema
