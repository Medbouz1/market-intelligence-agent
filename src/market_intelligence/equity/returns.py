"""Return and risk statistics on plain daily rows. Every figure uses rows up to the last one given, nothing after.

Performance uses closes with dividends reinvested (``adj_close``) when every row has one, else closes.
"""
from __future__ import annotations

import math
from datetime import date
from statistics import NormalDist

from .dataset import add_year
from .maths import cagr, correlation, linear_fit, mean, moments, quantile, stdev

TRADING_DAYS = 252
_NORMAL = NormalDist()


def series(rows, key="adj_close"):
    """[(date, value)] of a column, the close when a row lacks it somewhere."""
    if any(row.get(key) is None for row in rows):
        key = "close"
    return [(row["date"], row[key]) for row in rows]


def since(points, start):
    """Points from a date on, with the last one before it (base of the first return)."""
    later = [p for p in points if p[0] > start]
    before = [p for p in points if p[0] <= start]
    return before[-1:] + later


def window(points, years):
    """Points of the last ``years`` years; None when the history is too short (a month of tolerance)."""
    if not points:
        return None
    start = add_year(points[-1][0], -years)
    if (date.fromisoformat(points[0][0]) - date.fromisoformat(start)).days > 31:
        return None
    return since(points, start)


def returns(points):
    """Simple returns, one less than the points."""
    return [b / a - 1 for (_, a), (_, b) in zip(points, points[1:])]


def weekly(points):
    """Last point of each ISO week."""
    out = {}
    for day, value in points:
        out[tuple(date.fromisoformat(day).isocalendar()[:2])] = (day, value)
    return list(out.values())


def monthly(points):
    """Last point of each month."""
    out = {}
    for day, value in points:
        out[day[:7]] = (day, value)
    return list(out.values())


def aligned(a, b):
    """(values of a, values of b) on their common keys: week or date of each point."""
    table = dict(b)
    days = [day for day, _ in a if day in table]
    left = dict(a)
    return [left[day] for day in days], [table[day] for day in days]


def _weeks(points):
    return [("%d-%02d" % tuple(date.fromisoformat(day).isocalendar()[:2]), value) for day, value in weekly(points)]


def beta(asset, market, years=5, minimum=104):
    """Weekly beta of an asset: {"beta", "r2", "weeks"}; None under ``minimum`` weeks."""
    a, b = _weeks(asset), _weeks(market)
    a, b = a[-(52 * years + 1):], b[-(52 * years + 1):]
    left, right = aligned(a, b)
    if len(left) - 1 < minimum:
        return None
    ra = [y / x - 1 for x, y in zip(left, left[1:])]
    rb = [y / x - 1 for x, y in zip(right, right[1:])]
    fit = linear_fit(rb, ra)
    return None if fit is None else {"beta": fit[0], "r2": fit[2], "weeks": fit[3]}


def weekly_correlation(asset, market, years=3):
    a, b = aligned(_weeks(asset)[-(52 * years + 1):], _weeks(market)[-(52 * years + 1):])
    if len(a) < 60:
        return None
    return correlation([y / x - 1 for x, y in zip(b, b[1:])], [y / x - 1 for x, y in zip(a, a[1:])])


def max_drawdown(values):
    """Deepest fall from a past high, as a negative fraction."""
    peak, worst = values[0], 0.0
    for value in values:
        peak = max(peak, value)
        worst = min(worst, value / peak - 1)
    return worst


def drawdown_episodes(points, depth=-0.20):
    """Falls of at least ``depth`` from a high: {"peak", "trough", "recovery", "fall"}; recovery None when under way."""
    out, peak, peak_day, low, low_day = [], points[0][1], points[0][0], points[0][1], points[0][0]
    for day, value in points[1:]:
        if value >= peak:
            if low / peak - 1 <= depth:
                out.append({"peak": peak_day, "trough": low_day, "recovery": day, "fall": low / peak - 1})
            peak, peak_day, low, low_day = value, day, value, day
        elif value < low:
            low, low_day = value, day
    if low / peak - 1 <= depth:
        out.append({"peak": peak_day, "trough": low_day, "recovery": None, "fall": low / peak - 1})
    return out


def performance(points, years, riskfree=0.0):
    """Annual growth, volatility, Sharpe, Sortino, deepest fall and total return over ``years``; None if too short."""
    found = window(points, years)
    if found is None or len(found) < 30:
        return None
    daily = returns(found)
    rf = (1 + riskfree) ** (1 / TRADING_DAYS) - 1
    excess = [r - rf for r in daily]
    vol = stdev(daily)
    downside = math.sqrt(mean([min(e, 0.0) ** 2 for e in excess]))
    growth = cagr(found[0][1], found[-1][1], len(daily) / TRADING_DAYS)
    return {"years": years, "cagr": growth, "volatility": vol * math.sqrt(TRADING_DAYS),
            "sharpe": mean(excess) / vol * math.sqrt(TRADING_DAYS) if vol else None,
            "sortino": mean(excess) * TRADING_DAYS / (downside * math.sqrt(TRADING_DAYS)) if downside else None,
            "max_drawdown": max_drawdown([v for _, v in found]), "total": found[-1][1] / found[0][1] - 1}


def value_at_risk(points, years=5, level=0.95):
    """One-day loss not exceeded with probability ``level`` (positive fractions): historical, its mean beyond, normal
    and Cornish-Fisher."""
    found = window(points, years)
    if found is None:
        return None
    daily = returns(found)
    stats = moments(daily)
    if stats is None:
        return None
    m, sd, skew, kurt = stats
    cut = quantile(daily, 1 - level)
    z = _NORMAL.inv_cdf(1 - level)
    zcf = z + (z ** 2 - 1) * skew / 6 + (z ** 3 - 3 * z) * kurt / 24 - (2 * z ** 3 - 5 * z) * skew ** 2 / 36
    return {"level": level, "historical": -cut, "expected_shortfall": -mean([r for r in daily if r <= cut]),
            "normal": -(m + z * sd), "cornish_fisher": -(m + zcf * sd), "days": len(daily)}


def distribution(points, years=5):
    """Shape of the daily returns."""
    found = window(points, years)
    daily = returns(found) if found else []
    stats = moments(daily)
    if stats is None:
        return None
    return {"days": len(daily), "mean": stats[0], "deviation": stats[1], "skew": stats[2], "kurtosis": stats[3],
            "worst": min(daily), "best": max(daily), "positive": sum(1 for r in daily if r > 0) / len(daily)}


def volatility(closes, days):
    """Annualised volatility of the last ``days`` log returns."""
    if len(closes) < days + 1:
        return None
    logs = [math.log(b / a) for a, b in zip(closes[-days - 1:], closes[-days:])]
    return stdev(logs) * math.sqrt(TRADING_DAYS)


def volatility_series(closes, days):
    """Annualised volatility at each session from ``days`` on (running sums, same result as ``volatility``)."""
    logs = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    out, total, squares = [], 0.0, 0.0
    for i, value in enumerate(logs):
        total += value
        squares += value * value
        if i >= days:
            total -= logs[i - days]
            squares -= logs[i - days] ** 2
        if i >= days - 1:
            variance = max(0.0, (squares - total * total / days) / (days - 1))
            out.append(math.sqrt(variance * TRADING_DAYS))
    return out
