"""Shared test fixtures: the 0.2 demo snapshot and its 0.1 projection."""
import copy
import json
from pathlib import Path

DEMO = json.loads((Path(__file__).parent.parent / "examples/demo_snapshot.json").read_text(encoding="utf-8"))

_V02_TOP = ("schema_version", "diagnostic", "morning", "key_event", "watchlist", "cross_signal", "agenda")
_V02_MARKET = ("change_value", "change_unit", "change_abs", "change_abs_unit", "status_label")


def strip_v02(snapshot):
    """Return a 0.1 copy of a 0.2 snapshot (the shape of editions produced before 0.2)."""
    old = copy.deepcopy(snapshot)
    for key in _V02_TOP:
        old.pop(key, None)
    for item in old["markets"]:
        for key in _V02_MARKET:
            item.pop(key, None)
    for item in old["events"]:
        item.pop("date", None)
    for item in old["risks"]:
        item.pop("trigger", None)
        item.pop("invalidation", None)
    for item in old["sources"]:
        item.pop("kind", None)
    return old
