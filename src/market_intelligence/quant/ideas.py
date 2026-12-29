"""Trading ideas: members of an index that fell hard on the same day, found by one fixed rule printed with its record.

The rule (``[quant.ideas]``): for the first time, a member has lost ``fall_pct`` % or more in ``fall_sessions`` sessions, and
at least ``min_names`` companies of its universe cross that line the same day. Over ten years, falls shared in that way were
followed by a gain against the index; isolated ones were not (docs/TRADING_IDEAS.md). The ``top`` names with the lowest volume
ratio are kept. The rule is applied again to every session of the panel, so that open and closed ideas are measured on
the same terms: over ``horizon`` sessions, from the close after the signal, against the mean of the members. A window that
holds a change that looks like an unadjusted split is not measured: the idea stays, and says so.
An idea is a hypothesis drawn from prices, neither advice nor an order.
"""
from __future__ import annotations

from statistics import mean

from .inputs import Missing, by_reason
from .jumps import suspicious
from .panels import _sessions, board, panel

RULE = ("fall_sessions", "fall_pct", "min_names", "horizon", "invalid_pct", "top")


def _filled(line, days, rules):
    """(close, its day, part) of a line on ``days``: the last one known, None before its first. A suspicious change opens
    another part: closes of two parts are never compared."""
    known, part, out, last = {}, 0, [], None
    for i, (day, close) in enumerate(zip(line.dates, line.closes)):
        part += i > 0 and suspicious(line.closes[i - 1], close, rules)
        known[day] = close, day, part
    for day in days:
        last = known.get(day, last)
        out.append(last)
    return out


def _move(line, start, end):
    """Change in % between two sessions; None before the first close, or across a suspicious change."""
    return 100 * (line[end][0] / line[start][0] - 1) if line[start] is not None and line[start][2] == line[end][2] else None


def _crossings(closes, days, conf):
    """{session: tickers whose fall reaches the line that day, and is known not to have the day before}."""
    span, out = conf["fall_sessions"], {}
    for ticker, line in closes.items():
        was = None
        for i in range(span, len(line)):
            if line[i] is None or line[i][1] != days[i]:                     # its exchange is closed: its next session tells
                continue
            fall = _move(line, i - span, i)
            below = None if fall is None else fall <= -conf["fall_pct"]
            if below and was is False:
                out.setdefault(i, []).append(ticker)
            was = below
    return out


def _companies(ratios, names):
    """The quietest share class of each company: « Société (Class A) » and « Société (Class B) » are one name."""
    out = {}
    for ticker, ratio in sorted(ratios, key=lambda pair: (pair[1] is None, pair[1], pair[0])):
        out.setdefault((names.get(ticker, {}).get("name") or ticker).partition(" (Class")[0], (ticker, ratio))
    return list(out.values())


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
    unmeasured = 0
    for i in sorted(found):
        if i == last:
            continue
        end = min(i + 1 + horizon, last)
        average, rows = mean(move for line in closes.values() if (move := _move(line, i + 1, end)) is not None), []
        for ticker, _ratio_then in found[i]:
            line = closes[ticker]
            change = None if _move(line, i, end) is None else _move(line, i + 1, end)
            rows.append({"ticker": ticker, "name": names.get(ticker, {}).get("name"), "change": change,
                         "relative": None if change is None else change - average,
                         "invalidated": change is not None and min(line[i + 1:end + 1])[0] < _invalid(line[i][0], conf)})
        if i + 1 + horizon <= last:
            closed += [(days[i], row["relative"]) for row in rows if row["change"] is not None]
            unmeasured += sum(row["change"] is None for row in rows)
        else:
            opened.insert(0, {"date": days[i], "sessions": end - i - 1, "rows": rows})
    gains = [gain for _day, gain in closed]
    return opened, {"since": closed[0][0], "n": len(gains), "unmeasured": unmeasured, "mean": mean(gains), "worst": min(gains),
                    "won_pct": 100 * sum(gain > 0 for gain in gains) / len(gains)} if gains else None


def _boards(inputs, indices):
    """(boards of the indices that can be read, {index: why not}); ``Missing`` when none can."""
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
    return out, refused


def _group(inputs, boards, universe, conf):
    lines = {line.ticker: line for found in boards for line in found.lines}
    names = {ticker: known for found in boards for ticker, known in found.names.items()}
    entries, volumes = [entry for found in boards for entry in found.entries], {}
    for found in boards:
        more, data = panel(inputs, found.index, "volume")
        entries, volumes = entries + more, volumes | {ticker: dict(zip(*points)) for ticker, points in data.items()}
    days = _sessions([(line.dates, line.closes) for line in lines.values()], inputs.settings["panel"]["session_share_pct"])
    rules, last = inputs.settings["jumps"], len(days) - 1
    closes = {ticker: _filled(line, days, rules) for ticker, line in lines.items()}
    crossed = _crossings(closes, days, conf)
    crossed[last] = [ticker for ticker in crossed.get(last, []) if lines[ticker].change is not None]
    movers = inputs.settings["movers"]
    crossed = {i: _companies([(t, _ratio(volumes.get(t, {}), days, i, movers)) for t in tickers], names)
               for i, tickers in crossed.items()}
    found = {i: companies[:conf["top"]] for i, companies in crossed.items() if len(companies) >= conf["min_names"]}
    opened, closed = _follow_up(found, closes, names, days, conf)
    new = [{"ticker": t, "name": names.get(t, {}).get("name"), "sector": names.get(t, {}).get("sector"),
            "change_1d": lines[t].change, "fall": _move(closes[t], last - conf["fall_sessions"], last),
            "volume_ratio": ratio, "reference": closes[t][last][0], "before": closes[t][last - conf["fall_sessions"]][0],
            "invalid": _invalid(closes[t][last][0], conf)} for t, ratio in found.get(last, [])]
    return {"universe": universe["name"], "asof": boards[0].asof, "date": days[last], "currency": universe["currency"],
            "crossed": len(crossed[last]), "new": new, "open": opened, "closed": closed, "record": universe["record"],
            "rule": {key: conf[key] for key in RULE},
            "source_ids": sorted({inputs.cite(entry, days[last]) for entry in entries})}


def ideas(inputs):
    """(groups, note): one group per universe of ``[quant.ideas]`` that can be read, with or without a new idea."""
    conf, groups, refused = inputs.settings["ideas"], [], {}
    for universe in conf["universes"]:
        try:
            boards, missing = _boards(inputs, universe["indices"])
            groups.append(_group(inputs, boards, universe, conf))
            refused |= missing
        except Missing as exc:
            refused[universe["name"]] = str(exc)
    if not groups:
        raise Missing(by_reason(refused))
    return groups, by_reason(refused)
