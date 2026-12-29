"""Adapters: ``session`` (files exchanged with a Claude session), ``replay`` (archived answers), ``anthropic`` and
``openai_compat`` (official SDKs).

An adapter is built from its ``[ai.providers.<name>]`` table and the environment. ``create`` never raises for
a provider that cannot be used (missing key, missing SDK, no exchange directory): it returns the French reason
instead. Keys are read from the environment only, by the variable that the table names.
"""
from __future__ import annotations

import importlib.util

from ..costs import parse_prices
from ..types import DATA_CLASSES, Capabilities

ADAPTERS = ("session", "replay", "anthropic", "openai_compat")
_SDK = {"anthropic": "anthropic", "openai_compat": "openai"}


def _flag(table, key, name):
    value = table.get(key, False)
    if not isinstance(value, bool):
        raise ValueError("Configuration IA : " + name + " : " + key + " doit être true ou false")
    return value


def _size(table, key, name):
    value = table.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("Configuration IA : " + name + " : " + key + " : entier positif attendu")
    return value


def _classes(name, table):
    classes = frozenset(table.get("data_classes") or [])
    if not classes <= set(DATA_CLASSES):
        raise ValueError("Configuration IA : " + name + " : data_classes inconnues")
    return classes


def capabilities_of(name, table, model):
    """Declared capabilities of a model: the provider's, completed by the model's own table."""
    declared = dict(table.get("capabilities") or {}) | dict((table.get("models") or {}).get(model) or {})
    where = name + ":" + model
    return Capabilities(
        structured_output=_flag(declared, "structured_output", where),
        max_context_tokens=_size(declared, "max_context_tokens", where),
        max_output_tokens=_size(declared, "max_output_tokens", where),
        tools=_flag(declared, "tools", where), vision=_flag(declared, "vision", where),
        batch=_flag(declared, "batch", where), prices_usd_per_mtok=parse_prices(declared.get("prices")),
        data_classes=_classes(name, table), free=_flag(declared, "free", where),
        json_mode=_flag(declared, "json_mode", where), effort=_flag(declared, "effort", where))


def _missing_key(table, env):
    """Reason why the key is missing, or None (a provider without ``api_key_env`` needs none)."""
    variable = table.get("api_key_env")
    if variable and not (env.get(variable) or "").strip():
        return "clé d'API absente : variable d'environnement " + variable + " non définie"
    return None


def unusable_reason(name, table, env, *, exchange_dir=None):
    """French reason why a provider cannot be used, or None."""
    adapter = table.get("adapter")
    if adapter not in ADAPTERS:
        raise ValueError("Configuration IA : " + name + " : adaptateur inconnu (" + str(adapter) + ")")
    _classes(name, table)
    if not table.get("enabled"):
        return "désactivé dans la configuration"
    if adapter == "session" and exchange_dir is None:
        return "dossier d'échange de la session non fourni (dossier ai/ de l'exécution)"
    sdk = _SDK.get(adapter)
    if sdk and importlib.util.find_spec(sdk) is None:
        return "bibliothèque " + sdk + " absente (dans le dossier du projet : pip install -e \".[ai]\")"
    reason = _missing_key(table, env)
    if reason is None and importlib.util.find_spec("jsonschema") is None:          # no answer could be controlled
        return "bibliothèque jsonschema absente (pip install \"jsonschema>=4\")"
    return reason


def create(name, table, env, *, exchange_dir=None, wait=True, clock=None):
    """(adapter, None), or (None, French reason)."""
    reason = unusable_reason(name, table, env, exchange_dir=exchange_dir)
    if reason:
        return None, reason
    key = (env.get(table["api_key_env"]) or "").strip() if table.get("api_key_env") else None
    if table["adapter"] == "session":
        from .session import SessionProvider
        return SessionProvider(name, table, root=exchange_dir, clock=clock, wait=wait), None
    if table["adapter"] == "replay":
        from .replay import ReplayProvider
        return ReplayProvider(name, table), None
    if table["adapter"] == "anthropic":
        from .anthropic_sdk import AnthropicProvider
        return AnthropicProvider(name, table, key), None
    from .openai_compat import OpenAICompatProvider
    return OpenAICompatProvider(name, table, key), None
