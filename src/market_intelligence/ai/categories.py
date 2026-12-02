"""Category of a fact: what its wording allows. The decision is ``schema_v4.decide_category`` (evidence), reused here.

The model proposes; the wording only lowers the proposal: a hearsay is a rumour (journal only), a wording of forecast
is an expectation, an interpretation is at most an attributed statement.
"""
from __future__ import annotations

from .prose import is_expected, is_hearsay

ESTABLISHED, STATEMENT, EXPECTATION, RUMOUR = "established", "statement", "expectation", "rumour"
LABELS = {ESTABLISHED: "Établi", STATEMENT: "Attribué", EXPECTATION: "Non réalisé", RUMOUR: "À confirmer"}
_WEAKEST_FIRST = (EXPECTATION, STATEMENT, ESTABLISHED)


def proposal(proposed, kind, texts):
    """Category to submit to the decision, read in the fact and the extracts that prove it (``texts``)."""
    if proposed == RUMOUR or any(is_hearsay(text) for text in texts):
        return RUMOUR
    if proposed == EXPECTATION or any(is_expected(text) for text in texts):
        return EXPECTATION
    return STATEMENT if kind == "interpretation" and proposed == ESTABLISHED else proposed


def weakest(categories):
    """Category of a text that rests on several facts: the least established one; None without category."""
    given = [category for category in categories if category in _WEAKEST_FIRST]
    return min(given, key=_WEAKEST_FIRST.index) if given else None
