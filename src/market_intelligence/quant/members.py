"""Names and sectors of the index members, from the lists of the Yahoo collector when it is there."""
from __future__ import annotations

from ..normalize_base import safe_text


def load(cfg):
    """({index: {ticker: {"name", "sector"}}}, why it is empty or None)."""
    try:
        from ..yahoo.constituents import members
        return members(cfg), None
    except (ImportError, KeyError):
        return {}, "noms et secteurs absents : listes de membres non configurées"
    except (ValueError, OSError) as exc:
        return {}, "noms et secteurs absents : " + safe_text(str(exc))
