"""Configuration: packaged defaults, deep-merged with an optional override file.

The override comes from ``load_config(path)``, else from the ``MI_CONFIG``
environment variable. Tables are merged recursively; scalars and arrays replace.
No network, no I/O besides reading the two TOML files.
"""
from __future__ import annotations

import copy
import os
import re
import tomllib
from importlib import resources
from pathlib import Path

from .fmt import INSTRUMENTS

ENV_VAR = "MI_CONFIG"
DEFAULT_NAME = "default_config.toml"
_FMT_KEYS = ("label", "decimals", "unit", "change_unit", "threshold", "group")
_SPEC_DEFAULTS = ("decimals", "unit", "change_unit", "threshold", "asset_class", "kind", "id", "group")
_cache = None


def deep_merge(base, override):
    """Copy of ``base`` with ``override`` merged in: tables recursively, other values replaced."""
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _parse(text, label):
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError("Configuration invalide (" + label + ") : " + str(exc)) from exc


def _read_override(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError("Fichier de configuration introuvable : " + str(path))
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Configuration invalide (" + str(path) + ") : encodage UTF-8 attendu") from exc
    return _parse(text, str(path))


def _check(cfg):
    """Reject origin patterns that are not [regex, name] pairs of strings or do not compile."""
    for entry in cfg.get("sources", {}).get("origin_patterns", []):
        if not (isinstance(entry, list) and len(entry) == 2 and all(isinstance(x, str) for x in entry)):
            raise ValueError("Configuration invalide : motif d'origine attendu [expression, origine] : " + repr(entry))
        try:
            re.compile(entry[0])
        except re.error as exc:
            raise ValueError("Configuration invalide : motif d'origine incorrect " + repr(entry[0])
                             + " (" + str(exc) + ")") from exc
    return cfg


def load_config(path=None):
    """Default configuration merged with ``path``, else with the file named by ``MI_CONFIG``."""
    default = resources.files(__package__).joinpath(DEFAULT_NAME).read_text(encoding="utf-8")
    cfg = _parse(default, DEFAULT_NAME)
    override = path if path is not None else (os.environ.get(ENV_VAR) or None)
    if override is not None:
        cfg = deep_merge(cfg, _read_override(override))
    return _check(cfg)


def get_config():
    """Cached ``load_config()``. Treat the result as read-only."""
    global _cache
    if _cache is None:
        _cache = load_config()
    return _cache


def reset_cache():
    """Forget the cached configuration (after changing ``MI_CONFIG``, in tests)."""
    global _cache
    _cache = None


def instrument_spec(code, cfg):
    """Display and provenance spec of an instrument, or None when unknown.

    The 12 table instruments merge ``fmt.INSTRUMENTS`` with ``[instruments.core]``;
    the others come from ``[instruments.extended]``. Keys: code, label, decimals, unit,
    change_unit, threshold, asset_class, kind, id, freshness_hours, group (None when the
    configuration does not give it; label defaults to the code).
    """
    instruments = cfg.get("instruments", {})
    if code in INSTRUMENTS:
        base = INSTRUMENTS[code]
        spec = {key: getattr(base, key) for key in _FMT_KEYS}
        spec.update(instruments.get("core", {}).get(code, {}))
    elif code in instruments.get("extended", {}):
        spec = dict(instruments["extended"][code])
    else:
        return None
    spec["code"] = code
    spec.setdefault("label", code)
    spec.setdefault("freshness_hours", cfg["time"]["default_freshness_hours"])
    for key in _SPEC_DEFAULTS:
        spec.setdefault(key, None)
    return spec
