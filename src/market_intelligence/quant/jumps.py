"""Changes that a price series alone cannot vouch for: a split not adjusted yet, or a data error.

A close that is halved (within a tolerance) looks like a 2-for-1 split, and no large capitalisation moves by
more than the configured limit in one session without a corporate action. Such a change is set aside and
named, never silently kept or dropped: ``[quant.jumps]``.
"""
from __future__ import annotations


def suspicious(before, after, rules):
    """True when the change from ``before`` to ``after`` looks like an unadjusted split or a data error."""
    if before <= 0 or after <= 0:
        return True
    ratio = after / before
    if abs(ratio - 1) * 100 >= rules["max_change_pct"]:
        return True
    return abs(ratio / 0.5 - 1) * 100 <= rules["split_tolerance_pct"]


def last_jump(closes, rules):
    """Index of the first close after the last suspicious change, 0 when there is none."""
    for i in range(len(closes) - 1, 0, -1):
        if suspicious(closes[i - 1], closes[i], rules):
            return i
    return 0
