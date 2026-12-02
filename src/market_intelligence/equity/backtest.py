"""Two fixed trading rules against holding, on the share, its sector fund, its benchmark and its peers.

Signal at the close of a session, executed at the next open; the night belongs to the previous position. Costs on
each change of position, cash unpaid (prudent). No parameter is optimised: what an optimisation finds on one share
does not last. Nothing here enters the rating.
"""
from __future__ import annotations

from . import returns as rt
from .maths import cagr, median, stdev
from .technical import sma_series

COST = 0.0010                             # per side, on the change of exposure
RULES = {"hold": "Conserver", "trend": "Moyennes 50 / 200",
         "trend_vol": "Au-dessus de la moyenne 200, moitié quand la volatilité est élevée"}
MINIMUM = 756


def adjusted(rows):
    """Opens and closes with dividends reinvested; None when a price is missing."""
    if any(r["open"] is None or r["adj_close"] is None for r in rows):
        return None
    return [{"date": r["date"], "open": r["open"] * r["adj_close"] / r["close"], "close": r["adj_close"]} for r in rows]


def signal(rule, closes):
    """Exposure decided at each close, from 0 to 1; 0 until the indicators exist."""
    if rule == "hold":
        return [1.0] * len(closes)
    slow = sma_series(closes, 200)
    if rule == "trend":
        fast = sma_series(closes, 50)
        return [0.0 if s is None else float(f > s) for f, s in zip(fast, slow)]
    vols = [None] * 20 + rt.volatility_series(closes, 20)
    out = []
    for i, (close, mean200) in enumerate(zip(closes, slow)):
        if mean200 is None or close <= mean200:
            out.append(0.0)
            continue
        past = sorted(v for v in vols[max(0, i - 252):i] if v is not None)
        high = past[int(0.8 * (len(past) - 1))] if len(past) >= 126 else None
        out.append(0.5 if high is not None and vols[i] is not None and vols[i] > high else 1.0)
    return out


def simulate(rows, exposure, start=0):
    """Daily returns of a rule from ``start``: [(date, return, position, turnover)]."""
    out, first = [], max(start, 1)
    for i in range(first, len(rows)):
        now, before = exposure[i - 1], exposure[i - 2] if i > first else 0.0
        night = rows[i]["open"] / rows[i - 1]["close"] - 1
        day = rows[i]["close"] / rows[i]["open"] - 1
        turnover = abs(now - before)
        out.append((rows[i]["date"], (1 + before * night) * (1 + now * day) - 1 - turnover * COST, now, turnover))
    return out


def measure(simulated):
    """Annual growth, volatility, Sharpe against zero, deepest fall, exposure and number of entries."""
    daily = [r for _, r, _, _ in simulated]
    value, path = 1.0, [1.0]
    for r in daily:
        value *= 1 + r
        path.append(value)
    vol = stdev(daily) * rt.TRADING_DAYS ** 0.5
    growth = cagr(1.0, path[-1], len(daily) / rt.TRADING_DAYS)
    positions = [0.0] + [p for _, _, p, _ in simulated]
    return {"cagr": growth, "volatility": vol, "sharpe": sum(daily) / len(daily) * rt.TRADING_DAYS / vol if vol else None,
            "max_drawdown": rt.max_drawdown(path), "exposure": sum(positions[1:]) / len(daily),
            "entries": sum(1 for a, b in zip(positions, positions[1:]) if a == 0 and b > 0)}


def run(label, ticker, rows):
    """Measures of the rules on one series from the first day all indicators exist; None when it is too short."""
    prices = adjusted(rows)
    if prices is None or len(prices) < MINIMUM:
        return None
    closes = [r["close"] for r in prices]
    start = 252
    return {"label": label, "ticker": ticker, "start": prices[start]["date"], "end": prices[-1]["date"],
            "rules": {rule: measure(simulate(prices, signal(rule, closes), start)) for rule in RULES}}


def study(ds):
    """Rules on the share and on the series that control the choice of the share."""
    out = [run(ds.company.name, ds.company.ticker, ds.company.prices)]
    if ds.sector_etf:
        out.append(run("Fonds sectoriel", ds.sector_etf.ticker, ds.sector_etf.prices))
    if ds.benchmark:
        out.append(run(ds.benchmark_label, ds.benchmark.ticker, ds.benchmark.prices))
    peers = [found for found in (run(p.name, p.ticker, p.prices) for p in ds.peers) if found]
    if peers:
        out.append({"label": "Médiane de " + str(len(peers)) + " pairs", "ticker": None, "rules": {
            rule: {key: median([p["rules"][rule][key] for p in peers]) for key in peers[0]["rules"][rule]} for rule in RULES}})
    return [found for found in out if found is not None]
