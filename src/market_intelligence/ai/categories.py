"""Category of a fact, decided by code: established, statement, expectation, or rumour (never published).

The model proposes; the code only downgrades. ``established`` needs an official source or two independent
origins (``provenance.independent_origins``, the count behind ``evidence_origins``); otherwise the fact becomes
a ``statement`` when it is attributed, else it is refused. A wording of forecast is an ``expectation``; a hearsay
is a ``rumour``, kept in the journal only. A market hypothesis is not a rumour: it keeps the kind « hypothesis ».
"""
from __future__ import annotations

from ..provenance import independent_origins
from .prose import is_expected, is_hearsay

ESTABLISHED, STATEMENT, EXPECTATION, RUMOUR = "established", "statement", "expectation", "rumour"
CATEGORIES = (ESTABLISHED, STATEMENT, EXPECTATION, RUMOUR)
LABELS = {ESTABLISHED: "Établi", STATEMENT: "Attribué", EXPECTATION: "Non réalisé", RUMOUR: "À confirmer"}
_WEAKEST_FIRST = (EXPECTATION, STATEMENT, ESTABLISHED)


def is_proven(source_ids, sources, cfg):
    """True with an official source read in full, or with two independent origins."""
    known = [ref for ref in source_ids if ref in sources and sources[ref].get("read_mode") != "summary"
             and sources[ref].get("kind") != "estimate"]
    if any(sources[ref].get("kind") == "official" for ref in known):
        return True
    return len(independent_origins(known, sources, cfg)) >= 2


def decide(proposed, *, texts, attribution, source_ids, sources, cfg):
    """(category, None), or (None, French reason) when the fact is refused.

    ``texts``: the fact and its extracts; ``attribution``: name verified by the caller, or ''."""
    if proposed not in CATEGORIES:
        return None, "catégorie inconnue (" + str(proposed) + ")"
    if proposed == RUMOUR or any(is_hearsay(text) for text in texts):
        return RUMOUR, None
    proven = is_proven(source_ids, sources, cfg)
    if proposed == EXPECTATION or any(is_expected(text) for text in texts):
        return (EXPECTATION, None) if proven or attribution else (None, "anticipation sans auteur identifié")
    if proposed == ESTABLISHED and proven:
        return ESTABLISHED, None
    if attribution:
        return STATEMENT, None
    if proposed == STATEMENT:
        return None, "déclaration sans auteur identifié dans le document"
    return None, "fait non établi : ni source officielle, ni deux origines indépendantes, ni auteur identifié"


def weakest(categories):
    """Category of a text that rests on several facts: the least established one; None without category."""
    given = [category for category in categories if category in _WEAKEST_FIRST]
    return min(given, key=_WEAKEST_FIRST.index) if given else None
