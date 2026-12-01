"""Snapshot 0.3 rules: edition timestamps, source and market provenance, point-in-time.

Called by ``engine.validate`` after the 0.1 and 0.2 rules, only for ``schema_version "0.3"``.
Raises ``ValueError`` on a blocking problem, returns quality warnings otherwise.
"""
from __future__ import annotations

from .config import get_config, instrument_spec
from .engine import MARKETS
from .provenance import (
    check_collection_log, check_edition, check_observation, check_point_in_time, check_sources,
)

# Integration points of the 0.3 modules still to come (not imported yet). Each entry is
# (block, check) where check(data, sources, cutoff, cfg) raises ValueError or returns warnings.
# The observations of markets_ext are already checked below (provenance.check_observation):
# crossasset only adds its own rules (derived spreads, regime, co-movements), never repeats them.
#   ("releases", macro.check_releases)               surprises macroéconomiques
#   ("cross_asset", crossasset.check_readings)       lectures : corrélation, attribution, hypothèse
#   ("scenarios", scenarios.check_scenarios)         trois trajectoires, probabilités
#   ("sectors", sectors.check_sectors)               secteurs d'intérêt
#   ("opportunities", sectors.check_opportunities)   hypothèses de marché ou « aucune »
#   ("resolutions", learning.check_resolutions)      anticipations échues résolues
#   ("portfolio", portfolio_intel.check_portfolio)   relevé fourni, taux de change sourcés
MODULE_CHECKS = []


def _check_markets(data, sources, cutoff, cfg):
    warnings = []
    for item in data["markets"]:
        if item.get("value") is not None:
            code = item["instrument"]
            warnings += check_observation(item, instrument_spec(code, cfg), sources, cutoff, cfg, code)
    return warnings


def _extended_code(item, n, seen):
    """Instrument code of the n-th markets_ext entry: present, not in the table, not repeated."""
    code = item.get("instrument") if isinstance(item, dict) else None
    if not isinstance(code, str) or not code.strip():
        raise ValueError("Marchés étendus, entrée " + str(n) + " : instrument absent")
    if code in MARKETS:
        raise ValueError("Marchés étendus : " + code + " figure déjà dans le tableau des marchés (markets)")
    if code in seen:
        raise ValueError("Marchés étendus : instrument en double : " + code)
    return code


def _check_markets_ext(data, sources, cutoff, cfg):
    """Extended instruments: configured, distinct from the table, under the provenance rules of markets."""
    block = data.get("markets_ext")
    if block is None:
        return []
    if not isinstance(block, list):
        raise ValueError("Marchés étendus (markets_ext) : liste attendue")
    warnings, seen = [], set()
    for n, item in enumerate(block, 1):
        code = _extended_code(item, n, seen)
        seen.add(code)
        spec = instrument_spec(code, cfg)
        if spec is None:
            raise ValueError(code + " : instrument inconnu de la configuration")
        warnings += check_observation(item, spec, sources, cutoff, cfg, code)
    return warnings


def validate_v3(data, sources, cutoff, cfg=None):
    """Check the 0.3 provenance. ``sources`` maps id → source, ``cutoff`` is the edition time."""
    cfg = get_config() if cfg is None else cfg
    warnings = check_edition(data["edition"], cutoff)
    warnings += check_sources(data, cutoff, cfg)
    warnings += check_collection_log(data["edition"])
    warnings += _check_markets(data, sources, cutoff, cfg)
    warnings += _check_markets_ext(data, sources, cutoff, cfg)
    warnings += check_point_in_time(data, sources, cutoff)
    for _block, check in MODULE_CHECKS:
        warnings += check(data, sources, cutoff, cfg)
    return warnings
