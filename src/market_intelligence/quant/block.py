"""Assembly of the ``quant`` block: every sub-block on its own, its sources, and why something is missing.

``compute`` is pure: it returns the block and the sources to add. ``build`` is the call of the pipeline: it adds
those sources to ``snapshot["sources"]`` (its only effect) and returns the block. A sub-block that cannot be
computed is absent; ``meta[<sub-block>]`` always gives its source ids and, when something is missing, its note.
"""
from __future__ import annotations

import importlib

from ..engine import MARKETS
from ..normalize_base import safe_text
from . import members as constituents
from .breadth import breadth
from .correlations import correlations
from .curve_points import curves
from .earnings import earnings
from .horizon_rows import horizons, sparklines
from .ideas import ideas
from .inputs import Missing, french_dates, open_inputs
from .movers import movers
from .relative import rotation, rotation_codes, styles
from .technical_rows import technicals
from .volatility import volatility


def _sparklines(inputs):
    return sparklines(inputs, list(MARKETS) + rotation_codes(inputs))


# Each returns (value, note), or (value, note, source ids) when the value cannot carry its sources.
COMPUTED = {"horizons": horizons, "sparklines": _sparklines, "curves": curves, "rotation": rotation, "styles": styles,
            "breadth": breadth, "movers": movers, "ideas": ideas, "volatility": volatility,
            "correlations": correlations, "technicals": technicals, "earnings": earnings}
SUB_BLOCKS = tuple(COMPUTED)


def _cited(value):
    """Source ids cited at any depth."""
    if isinstance(value, dict):
        found = set(value.get("source_ids") or [])
        return found.union(*(_cited(inner) for key, inner in value.items() if key != "source_ids"))
    if isinstance(value, list):
        return set().union(*(_cited(inner) for inner in value))
    return set()


def _one(inputs, compute_one):
    """(value or None, note, source ids) of one sub-block, whatever happens in it."""
    try:
        value, note, *ids = compute_one(inputs)
    except Missing as exc:
        return None, french_dates(str(exc)), []
    except Exception as exc:          # one sub-block never stops the others; the reason is published in its note
        return None, "calcul impossible (" + type(exc).__name__ + " : " + safe_text(str(exc)) + ")", []
    if not value:
        return None, note or "aucune donnée", []
    return value, french_dates(note) if note else None, sorted(_cited(value).union(*ids))


def _loaders(load_ohlcv, load_panel):
    """The injected loaders, else those of ``series``; a loader that is not there says so for each series."""
    if load_ohlcv is not None and load_panel is not None:
        return load_ohlcv, load_panel
    try:
        series = importlib.import_module("market_intelligence.series")
    except ImportError:
        series = None

    def absent(entry, store, until=None):
        raise Missing("lecteur de séries absent (market_intelligence.series)")
    return (load_ohlcv or getattr(series, "load_ohlcv", absent), load_panel or getattr(series, "load_panel", absent))


def compute(bundle, snapshot, cfg, *, store=None, history=None, load_ohlcv=None, load_panel=None, members=None):
    """(block, sources to add to the snapshot). Nothing is modified.

    ``history``: {code: rows of ``history.load``}; ``load_ohlcv`` and ``load_panel``: readers of the archived
    series (``market_intelligence.series`` by default); ``members``: {index: {ticker: {"name", "sector"}}}, read
    from the packaged lists by default. ValueError when the bundle and the snapshot are not of one edition.
    """
    load_ohlcv, load_panel = _loaders(load_ohlcv, load_panel)
    members, issue = constituents.load(cfg) if members is None else (members, None)
    inputs = open_inputs(bundle, snapshot, cfg, store=store, history=history, load_ohlcv=load_ohlcv,
                         load_panel=load_panel, members=members)
    inputs.members_issue = issue
    block, meta = {}, {}
    for name, compute_one in COMPUTED.items():
        value, note, ids = _one(inputs, compute_one)
        if value is not None:
            block[name] = value
        meta[name] = {"source_ids": ids, "note": note}
    used = {sid for entry in meta.values() for sid in entry["source_ids"]}
    return block | {"meta": meta}, [source for source in inputs.new_sources() if source["id"] in used]


def build(bundle, snapshot, cfg, *, store, history=None, load_ohlcv=None, load_panel=None, members=None):
    """The ``quant`` block of an edition. Adds the sources of the series it cites to ``snapshot["sources"]``
    (idempotent) and changes nothing else; the caller writes the block. Arguments: see ``compute``."""
    block, sources = compute(bundle, snapshot, cfg, store=store, history=history, load_ohlcv=load_ohlcv,
                             load_panel=load_panel, members=members)
    snapshot.setdefault("sources", []).extend(sources)
    return block
