"""Trading ideas: members of an index that fell hard on the same day, found by one fixed rule printed with its record.

The rule (``[quant.ideas]``): for the first time, a member has lost ``fall_pct`` % or more in ``fall_sessions`` sessions, and
at least ``min_names`` members of its universe cross that line the same day. Over ten years, falls shared in that way were
followed by a gain against the index; isolated ones were not (docs/TRADING_IDEAS.md). The ``top`` names with the lowest volume
ratio are kept. The rule is applied again to every session of the panel, so that open and closed ideas are measured on
the same terms: over ``horizon`` sessions, from the close after the signal, against the mean of the members.
An idea is a hypothesis drawn from prices, neither advice nor an order.
"""
from __future__ import annotations

from statistics import mean

from .inputs import Missing, by_reason
from .panels import _sessions, board, panel

RULE = ("fall_sessions", "fall_pct", "min_names", "horizon", "invalid_pct", "top")


def _filled(line, days):
    """Closes of a line on ``days``: the last one known, None before its first close after a suspicious change."""
    known, out, last = dict(zip(line.dates[line.jump:], line.closes[line.jump:])), [], None
    for day in days:
        last = known.get(day, last)
        out.append(last)
    return out


def _crossings(closes, conf):
    """{session: tickers whose fall reaches the line that day, and did not the day before}."""
    span, out = conf["fall_sessions"], {}
    for ticker, line in closes.items():
        below = False
        for i in range(span, len(line)):
            was, below = below, line[i - span] is not None and 100 * (line[i] / line[i - span] - 1) <= -conf["fall_pct"]
            if below and not was:
                out.setdefault(i, []).append(ticker)
    return out


def _ratio(volumes, days, i, conf):
    """Volume of a session over the mean of the sessions before it, None when unknown."""
    before = [volumes[day] for day in days[max(0, i - conf["volume_window"]):i] if volumes.get(day)]
    return volumes[days[i]] / mean(before) if volumes.get(days[i]) and len(before) >= conf["min_volume_points"] else None


def _invalid(reference, conf):
    """Level under which an idea no longer holds."""
    return reference * (1 - conf["invalid_pct"] / 100)


def _follow_up(found, closes, names, days, conf):
    """(open ideas by day of signal, the last first; figures of the closed ones or None)."""
    opened, closed, last, horizon = [], [], len(days) - 1, conf["horizon"]
    for i in sorted(found):
        if i == last:
            continue
        end = min(i + 1 + horizon, last)
        moves = {t: 100 * (line[end] / line[i + 1] - 1) for t, line in closes.items() if line[i + 1] is not None}
        average = mean(moves.values())
        rows = [{"ticker": t, "name": names.get(t, {}).get("name"), "change": moves[t], "relative": moves[t] - average,
                 "invalidated": min(closes[t][i + 1:end + 1]) < _invalid(closes[t][i], conf)} for t, _then in found[i]]
        if i + 1 + horizon <= last:
            closed += [(days[i], row["relative"]) for row in rows]
        else:
            opened.insert(0, {"date": days[i], "sessions": end - i - 1, "rows": rows})
    gains = [gain for _day, gain in closed]
    return opened, {"since": closed[0][0], "n": len(gains), "mean": mean(gains), "worst": min(gains),
                    "won_pct": 100 * sum(gain > 0 for gain in gains) / len(gains)} if gains else None


def _boards(inputs, indices):
    """Boards of the indices that can be read; ``Missing`` when none can."""
    out, refused = [], {}
    for index in indices:
        try:
            found = board(inputs, index)
            issue = found.coverage_issue(inputs.settings["panel"]["min_coverage_pct"], closed_too=True)
            if issue:
                raise Missing(issue)
            out.append(found)
        except Missing as exc:
            refused[index] = str(exc)
    if not out:
        raise Missing(by_reason(refused))
    return out


def _group(inputs, universe, conf):
    boards = _boards(inputs, universe["indices"])
    lines = {line.ticker: line for found in boards for line in found.lines}
    names = {ticker: known for found in boards for ticker, known in found.names.items()}
    entries, volumes = [entry for found in boards for entry in found.entries], {}
    for found in boards:
        more, data = panel(inputs, found.index, "volume")
        entries, volumes = entries + more, volumes | {ticker: dict(zip(*points)) for ticker, points in data.items()}
    days = _sessions([(line.dates, line.closes) for line in lines.values()], inputs.settings["panel"]["session_share_pct"])
    closes, last = {ticker: _filled(line, days) for ticker, line in lines.items()}, len(days) - 1
    crossed = _crossings(closes, conf)
    crossed[last] = [ticker for ticker in crossed.get(last, []) if lines[ticker].change is not None]
    movers = inputs.settings["movers"]
    found = {}
    for i, tickers in crossed.items():
        if len(tickers) >= conf["min_names"]:
            ratios = [(ticker, _ratio(volumes.get(ticker, {}), days, i, movers)) for ticker in tickers]
            found[i] = sorted(ratios, key=lambda pair: (pair[1] is None, pair[1], pair[0]))[:conf["top"]]
    opened, closed = _follow_up(found, closes, names, days, conf)
    new = [{"ticker": t, "name": names.get(t, {}).get("name"), "sector": names.get(t, {}).get("sector"),
            "change_1d": lines[t].change, "fall": 100 * (closes[t][last] / closes[t][last - conf["fall_sessions"]] - 1),
            "volume_ratio": ratio, "reference": closes[t][last], "before": closes[t][last - conf["fall_sessions"]],
            "invalid": _invalid(closes[t][last], conf)} for t, ratio in found.get(last, [])]
    return {"universe": universe["name"], "asof": boards[0].asof, "date": days[last], "currency": universe["currency"],
            "crossed": len(crossed[last]), "new": new, "open": opened, "closed": closed, "record": universe["record"],
            "rule": {key: conf[key] for key in RULE},
            "source_ids": sorted({inputs.cite(entry, days[last]) for entry in entries})}


def ideas(inputs):
    """(groups, note): one group per universe of ``[quant.ideas]`` that can be read, with or without a new idea."""
    conf, groups, refused = inputs.settings["ideas"], [], {}
    for universe in conf["universes"]:
        try:
            groups.append(_group(inputs, universe, conf))
        except Missing as exc:
            refused[universe["name"]] = str(exc)
    if not groups:
        raise Missing(by_reason(refused))
    return groups, by_reason(refused)
