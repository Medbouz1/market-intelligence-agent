"""Largest moves of the session in each index, among the lines whose liquidity is established.

A line appears only with a price, a volume on the day, and a usual volume (shares and money) above the configured
minima: an illiquid line never does, and without volumes there is no list at all. The volume ratio is the volume
of the session over the mean of the twenty sessions before it. A move is a fact; its cause is not looked for here.
"""
from __future__ import annotations

from bisect import bisect_left

from .inputs import Missing, by_reason
from .panels import count, each, panel


def _usual(line, points, conf):
    """(volume of the session, mean of the sessions before it), None when unknown."""
    dates, values = points
    at = bisect_left(dates, line.dates[-1])
    if at >= len(dates) or dates[at] != line.dates[-1] or not values[at] > 0:
        return None
    window = line.sessions[-(conf["volume_window"] + 1):-1]
    before = values[bisect_left(dates, window[0]):at] if window else []
    if len(before) < conf["min_volume_points"]:
        return None
    return values[at], sum(before) / len(before)


def _ratio(line, points, conf):
    """Volume ratio of a liquid line, None for a line that must not appear."""
    if line.closes[-1] < conf["min_price"]:
        return None
    found = _usual(line, points, conf)
    if found is None:
        return None
    volume, mean = found
    if mean < conf["min_avg_volume"] or mean * line.closes[-1] < conf["min_avg_turnover"]:
        return None
    return volume / mean


def _mover(line, ratio, names):
    known = names.get(line.ticker) or {}
    return {"ticker": line.ticker, "name": known.get("name"), "sector": known.get("sector"), "change_1d": line.change,
            "volume_ratio": ratio}


def _group(inputs, board):
    conf = inputs.settings["movers"]
    issue = board.coverage_issue(inputs.settings["panel"]["min_coverage_pct"])
    if issue:
        raise Missing(issue)
    entries, volumes = panel(inputs, board.index, "volume")
    if not entries:
        raise Missing("volumes absents : liquidité non vérifiable")
    counted = board.counted
    liquid = [(line, ratio) for line in counted
              if (ratio := _ratio(line, volumes.get(line.ticker) or ([], []), conf)) is not None]
    ranked = sorted(liquid, key=lambda pair: (-pair[0].change, pair[0].ticker))
    up = [_mover(line, ratio, board.names) for line, ratio in ranked if line.change > 0]
    ranked = sorted(liquid, key=lambda pair: (pair[0].change, pair[0].ticker))
    down = [_mover(line, ratio, board.names) for line, ratio in ranked if line.change < 0]
    aside = len(counted) - len(liquid)
    notes = [count(aside, "titre") + (" écartés" if aside > 1 else " écarté") + " (liquidité)"] if aside else []
    notes += [board.jumps()] if board.jumps() else []
    return {"universe": board.index, "asof": board.asof, "date": board.day, "eligible": len(liquid),
            "up": up[:conf["top"]], "down": down[:conf["top"]], "note": " ; ".join(notes) or None,
            "source_ids": sorted({inputs.cite(entry, board.day) for entry in board.entries + entries})}


def movers(inputs):
    """(groups, note): one group per index whose volumes are known."""
    groups, refused = each(inputs, lambda board: _group(inputs, board))
    notes = [text for text in (by_reason(refused), inputs.members_issue) if text]
    return groups, " ; ".join(notes) or None
