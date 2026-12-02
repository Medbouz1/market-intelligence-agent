"""The final check of the run, tried on a copy before the written blocks leave the AI layer.

The run drops every written block when ``engine.validate`` refuses one of them: here, the one block that makes the
edition invalid is left out alone, with its cause.
"""
from __future__ import annotations

import copy

from ..engine import validate
from ..schema_v4 import WRITTEN_BLOCKS, finalize_mode, mark_missing, present, relaxed_blocks
from .router import ADVICE, INPUT_MISSING, INVALID

_STAGE = {"name": "write", "status": "ok", "started_at": None, "ended_at": None, "note": None}
_EVENTS = 3


def final_error(snapshot, cfg):
    """What ``engine.validate`` refuses in the edition once its absent blocks are listed, or None."""
    trial = copy.deepcopy(snapshot)
    production = trial["edition"].setdefault("production", {})
    production["stages"] = production.get("stages") or [dict(_STAGE)]
    listed = relaxed_blocks(trial)
    for block in WRITTEN_BLOCKS:
        short = block == "events" and len(trial.get("events") or []) < _EVENTS
        if block not in listed and (short or not present(trial, block)):
            mark_missing(trial, block, INPUT_MISSING)
    finalize_mode(trial)
    try:
        validate(trial, cfg)
    except ValueError as exc:
        return str(exc)
    return None


def _guilty(snapshot, blocks, error, cfg):
    """The block whose absence makes the edition valid, else the one whose absence clears this error, else None. The
    last blocks are tried first: a block only rests on the previous ones."""
    left = {b: final_error({k: v for k, v in snapshot.items() if k != b}, cfg) for b in reversed(blocks)}
    return next((b for b in left if left[b] is None), None) or next((b for b in left if left[b] != error), None)


def drop_refused(snapshot, blocks, cfg):
    """Take out of the snapshot the blocks that the final check would refuse: [(block, reason, French detail)]. When
    no single block explains the refusal, nothing more is taken out and the last entry has no block."""
    blocks, dropped = list(blocks), []
    error = final_error(snapshot, cfg)
    while error is not None:
        found = _guilty(snapshot, blocks, error, cfg)
        if found is None:
            return dropped + [(None, INVALID, error)]
        snapshot.pop(found)
        blocks.remove(found)
        dropped.append((found, ADVICE if "Recommandation interdite" in error else INVALID, error))
        error = final_error(snapshot, cfg)
    return dropped
