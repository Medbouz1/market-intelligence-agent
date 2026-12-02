"""Market breadth of an index: advancers and decliners, share above the averages, 52-week extremes.

Equal weight for every counted line: the breadth says how many members moved, not how much the index did.
Extremes are read on closes. A statistic needs most of the lines (``[quant.panel] min_coverage_pct``): below,
it is null and the reason gives the sample.
"""
from __future__ import annotations

import math
import statistics
from bisect import bisect_left
from datetime import date, timedelta

from ..horizons import YEAR_DAYS
from ..technicals import MAX_GAP_DAYS
from .inputs import by_reason, gap_days
from .panels import CLOSED, NO_CLOSE, count, each

FIGURES = ("advancers", "decliners", "unchanged", "above_ma50_pct", "above_ma200_pct", "new_high_52w", "new_low_52w",
           "equal_weight_1d", "median_1d")


# --- one line -----------------------------------------------------------------------------

def _allowance(n, conf):
    """Sessions a line may miss in a window of ``n``."""
    return math.ceil(n * conf["max_missing_pct"] / 100)


def above_average(line, n, conf):
    """True or False against the mean of its last ``n`` closes, None when the line has no such window: too short,
    too many missing sessions, or a suspicious jump inside."""
    if len(line.closes) < n or line.jump > len(line.closes) - n:
        return None
    reach = n + _allowance(n, conf)
    if len(line.sessions) >= reach and line.dates[-n] < line.sessions[-reach]:
        return None
    return line.closes[-1] > sum(line.closes[-n:]) / n


def extreme(line, day, conf):
    """1 for a close above every close of the previous 52 weeks, -1 below, 0 otherwise; None without 52 weeks."""
    start = (date.fromisoformat(day) - timedelta(days=YEAR_DAYS)).isoformat()
    if gap_days(start, line.dates[0]) > MAX_GAP_DAYS:
        return None
    first = bisect_left(line.dates, start)
    window = line.closes[first:-1]
    expected = len(line.sessions) - 1 - bisect_left(line.sessions, start)
    if not window or line.jump > first or len(window) < expected - _allowance(expected, conf):
        return None
    last = line.closes[-1]
    return 1 if last > max(window) else -1 if last < min(window) else 0


# --- one index -----------------------------------------------------------------------------

def _share(found, counted, label, conf, reasons):
    """(eligible results, True when they speak for the index)."""
    known = [value for value in found if value is not None]
    if len(known) * 100 >= conf["min_coverage_pct"] * counted:
        return known, True
    reasons.append(label + " : historique insuffisant (" + count(len(known), "titre") + " sur " + str(counted) + ")")
    return known, False


def _averages(lines, conf, reasons):
    out = {}
    for n in (50, 200):
        known, enough = _share([above_average(line, n, conf) for line in lines], len(lines), "MM" + str(n), conf,
                               reasons)
        out["above_ma" + str(n) + "_pct"] = 100 * sum(known) / len(known) if enough else None
        out["eligible_ma" + str(n)] = len(known)
    return out


def _extremes(lines, day, conf, reasons):
    known, enough = _share([extreme(line, day, conf) for line in lines], len(lines), "52 semaines", conf, reasons)
    return {"new_high_52w": known.count(1) if enough else None, "new_low_52w": known.count(-1) if enough else None,
            "eligible_52w": len(known)}


def _changes(lines):
    changes = [line.change for line in lines]
    return {"advancers": sum(c > 0 for c in changes), "decliners": sum(c < 0 for c in changes),
            "unchanged": sum(c == 0 for c in changes), "equal_weight_1d": math.fsum(changes) / len(changes),
            "median_1d": statistics.median(changes)}


def _note(board):
    absent = sum(line.reason == NO_CLOSE for line in board.lines) + board.members - len(board.lines)
    closed = sum(line.reason == CLOSED for line in board.lines)
    notes = [count(absent, "titre") + " sans clôture comparable"] if absent else []
    if closed:
        notes.append(count(closed, "titre") + " d'une place fermée")
    notes += [board.jumps()] if board.jumps() else []
    return " ; ".join(notes) or None


def _row(inputs, board):
    conf, lines, reasons = inputs.settings["panel"], board.counted, []
    row = {"index": board.index, "asof": board.asof, "date": board.day, "members": board.members,
           "covered": len(lines)} | dict.fromkeys(FIGURES) | {"eligible_ma50": 0, "eligible_ma200": 0,
                                                              "eligible_52w": 0}
    issue = board.coverage_issue(conf["min_coverage_pct"])
    if issue:
        reasons.append(issue)
    else:
        row |= _changes(lines) | _averages(lines, conf, reasons) | _extremes(lines, board.day, conf, reasons)
    return row | {"reason": " ; ".join(reasons) or None, "note": _note(board),
                  "source_ids": sorted({inputs.cite(entry, board.day) for entry in board.entries})}


def breadth(inputs):
    """(rows, note): one row per index of the panels; the note names those that are missing and the lists of members
    read after the cutoff."""
    rows, refused = each(inputs, lambda board: _row(inputs, board))
    late = {e.get("index"): e["coverage"]["list_note"] for e in inputs.series
            if (e.get("coverage") or {}).get("list_note")}
    return rows, by_reason(late | refused)
