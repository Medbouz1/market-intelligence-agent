"""Snapshot 0.3 rules: edition timestamps, source and market provenance, point-in-time, module blocks.

Called by ``engine.validate`` after the 0.1 and 0.2 rules, for ``schema_version "0.3"`` and later.
Raises ``ValueError`` on a blocking problem, returns quality warnings otherwise.
"""
from __future__ import annotations

from . import crossasset, learning, macro, portfolio_intel, scenarios, sectors
from .config import get_config, instrument_spec
from .provenance import (
    check_collection_log, check_edition, check_observation, check_point_in_time, check_sources,
)
from .schema_v2 import find_advice

RISK_TEXTS = ("title", "trigger", "invalidation", "upside", "downside")
EVENT_TEXTS = ("title", "impact")
MORNING_TEXTS = ("label", "value_text", "note")
MARKET_TEXTS = ("status_label", "notes")          # valued or not (an unavailable market keeps its notes)
RELEASE_LABELS = ("indicator", "zone", "period")


def _check_sectors(data, sources, cutoff, cfg):
    """``sectors.check_sectors`` under the common signature (its rules do not depend on the cutoff)."""
    return sectors.check_sectors(data, sources, cfg)


def _check_scenarios(data, sources, cutoff, cfg):
    """``scenarios.check_scenarios`` once the edition writes scenarios: one ``scenarios`` key on any risk
    (even null) makes the three blocks mandatory on every risk. A 0.3 edition with none keeps the 0.2
    risks (title, trigger, invalidation), rendered as such: transitional, until every 0.3 edition carries them."""
    if not any(isinstance(risk, dict) and "scenarios" in risk for risk in data["risks"]):
        return []
    return scenarios.check_scenarios(data, sources, cutoff, cfg)


# (block, check): check(data, sources, cutoff, cfg) raises ValueError or returns warnings, in this order.
# markets_ext is not listed: it is checked once, with the markets, by crossasset.check_markets_ext.
MODULE_CHECKS = [
    ("releases", macro.check_releases),                    # surprises macroéconomiques
    ("cross_asset", crossasset.check_readings),            # lectures : corrélation, attribution, hypothèse
    ("scenarios", _check_scenarios),                       # trois trajectoires, probabilités
    ("sectors", _check_sectors),                           # secteurs d'intérêt
    ("opportunities", sectors.check_opportunities),        # hypothèses de marché ou « aucune »
    ("resolutions", learning.check_resolutions),           # anticipations échues résolues
    ("portfolio", portfolio_intel.check_portfolio),        # relevé fourni, taux de change sourcés
]


def _check_markets(data, sources, cutoff, cfg):
    warnings = []
    for item in data["markets"]:
        if item.get("value") is not None:
            code = item["instrument"]
            warnings += check_observation(item, instrument_spec(code, cfg), sources, cutoff, cfg, code)
    return warnings


def _check_markets_ext(data, sources, cutoff, cfg):
    """One pass over markets_ext: crossasset's rules, which end with those of markets (check_observation).
    An empty non-list ({}, "") is refused as well: crossasset reads it as an absent block."""
    block = data.get(crossasset.BLOCK)
    if block is not None and not isinstance(block, list):
        raise ValueError(crossasset.BLOCK + " : liste attendue")
    return crossasset.check_markets_ext(data, sources, cutoff, cfg)


def _indexed(data, field, keys):
    """(path, text) of ``keys`` for each entry of the list ``data[field]``."""
    for n, item in enumerate(data.get(field) or []):
        if isinstance(item, dict):
            for key in keys:
                yield field + "[" + str(n) + "]." + key, item.get(key)


def _written(data):
    """(path, text) of the printed texts no other rule reads (each module guards its own texts;
    key_event and watchlist reasons are guarded by the 0.2 rules, valued markets by check_observation)."""
    edition = data.get("edition")
    if isinstance(edition, dict):
        yield "edition.notes", edition.get("notes")
    diagnostic = data.get("diagnostic")
    if isinstance(diagnostic, dict):
        yield "diagnostic.text", diagnostic.get("text")
    yield from _indexed(data, "summary", ("theme", "text"))
    yield from _indexed(data, "macro", ("section", "text"))
    yield "cross_signal", data.get("cross_signal")
    yield from _indexed(data, "risks", RISK_TEXTS)
    yield from _indexed(data, "events", EVENT_TEXTS)
    yield from _indexed(data, "agenda", ("title",))
    yield from _indexed(data, "morning", MORNING_TEXTS)
    yield from _indexed(data, "watchlist", ("name", "move_text"))
    yield from _indexed(data, "markets", MARKET_TEXTS)
    yield from _indexed(data, "markets_ext", MARKET_TEXTS)
    yield from _indexed(data, "releases", RELEASE_LABELS)


def _check_advice(data):
    """No buy or sell recommendation in any written text (§2.4 to §2.7)."""
    for path, text in _written(data):
        word = find_advice(text) if isinstance(text, str) else None
        if word:
            raise ValueError("Recommandation interdite dans " + path + " : " + word)


def validate_v3(data, sources, cutoff, cfg=None, citing=None):
    """Check the 0.3 provenance and blocks. ``sources`` maps id → source, ``cutoff`` is the edition time;
    ``citing`` (default ``data``) is what cites them for the point-in-time rule."""
    cfg = get_config() if cfg is None else cfg
    warnings = check_edition(data["edition"], cutoff)
    warnings += check_sources(data, cutoff, cfg)
    warnings += check_collection_log(data["edition"])
    warnings += _check_markets(data, sources, cutoff, cfg)
    warnings += _check_markets_ext(data, sources, cutoff, cfg)
    warnings += check_point_in_time(data if citing is None else citing, sources, cutoff)
    _check_advice(data)
    for _block, check in MODULE_CHECKS:
        warnings += check(data, sources, cutoff, cfg)
    return warnings
