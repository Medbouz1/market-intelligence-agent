"""Entry of the dossier: a reference, what may be quoted, the figures reserved to the tables, and the sources."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..fmt import number


@dataclass
class Entry:
    ref: str
    kind: str
    view: dict                                     # what the model reads and may quote
    source_ids: list = field(default_factory=list)
    levels: dict = field(default_factory=dict)     # reserved figures, quotable in the risks only
    category: str | None = None
    attribution: str = ""
    fact_kind: str = ""
    extracts: tuple = ()
    data: dict = field(default_factory=dict)       # link to the snapshot (code, index, row…)


def compact(value):
    """Copy without None, empty texts, lists or objects."""
    if isinstance(value, dict):
        out = {key: compact(item) for key, item in value.items()}
        return {key: item for key, item in out.items() if item not in (None, "", [], {})}
    if isinstance(value, list):
        return [compact(item) for item in value]
    return value


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def percent(value, decimals=1, sign=True):
    """Percentage of the dossier, or None when it is not a number."""
    return number(value, decimals, sign=sign) + " %" if is_number(value) else None


def points(value, decimals=1):
    """Signed gap in percentage points, or None."""
    return number(value, decimals, sign=True) + " pt" if is_number(value) else None


def whole(value):
    """Integer count as text, or None."""
    return number(value, 0) if is_number(value) else None
