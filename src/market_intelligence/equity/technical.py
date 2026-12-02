"""Trend, momentum and price levels of a share, from its daily rows. Descriptive: past prices only, no forecast."""
from __future__ import annotations

from datetime import date

from .. import technicals as ti
from . import returns as rt
from .maths import mean, percentile_of

LEVELS = {4: "haussière", 3: "haussière fragile", 2: "neutre", 1: "baissière fragile", 0: "baissière"}


def sma_series(values, n):
    """Moving average at each point, None before the n-th (running sum)."""
    out, total = [], 0.0
    for i, value in enumerate(values):
        total += value
        if i >= n:
            total -= values[i - n]
        out.append(total / n if i >= n - 1 else None)
    return out


def trend_score(closes, fast, slow):
    """0 to 4: close above the fast mean, above the slow one, fast above slow, slow mean rising. None if too short."""
    if len(closes) < slow + 5:
        return None
    f, s, before = ti.sma(closes, fast), ti.sma(closes, slow), ti.sma(closes[:-4], slow)
    last = closes[-1]
    return int(last > f) + int(last > s) + int(f > s) + int(s > before)


def trends(rows):
    """Trend on three time frames (daily 50/200, weekly 10/40, monthly 6/12): score, label, means."""
    points = [(row["date"], row["close"]) for row in rows]
    out = []
    for label, values, fast, slow in (("Journalier (50 / 200 séances)", [v for _, v in points], 50, 200),
                                      ("Hebdomadaire (10 / 40 semaines)", [v for _, v in rt.weekly(points)], 10, 40),
                                      ("Mensuel (6 / 12 mois)", [v for _, v in rt.monthly(points)], 6, 12)):
        score = trend_score(values, fast, slow)
        out.append({"label": label, "score": score, "trend": LEVELS.get(score),
                    "fast": ti.sma(values, fast), "slow": ti.sma(values, slow)})
    return out


def last_cross(rows, fast=50, slow=200):
    """Last crossing of the two means: {"date", "up"}, None without any."""
    closes = [row["close"] for row in rows]
    f, s = sma_series(closes, fast), sma_series(closes, slow)
    found = None
    for i in range(1, len(closes)):
        if None in (f[i - 1], s[i - 1]):
            continue
        before, now = f[i - 1] > s[i - 1], f[i] > s[i]
        if before != now:
            found = {"date": rows[i]["date"], "up": now}
    return found


# --- levels ---------------------------------------------------------------------------------------------

def _pivots(rows, width):
    """Local highs and lows on a window of ± ``width`` sessions (known only ``width`` sessions later)."""
    out = []
    for i in range(width, len(rows) - width):
        around = rows[i - width:i + width + 1]
        if rows[i]["high"] == max(r["high"] for r in around):
            out.append(rows[i]["high"])
        if rows[i]["low"] == min(r["low"] for r in around):
            out.append(rows[i]["low"])
    return out


def levels(rows, tolerance=0.025, top=6):
    """Supports and resistances: pivots of two years (± 10 sessions) and recent ones (± 3), grouped within 2,5 %."""
    recent = [r for r in rows[-504:] if r["high"] is not None and r["low"] is not None]
    groups = []
    for price in sorted(_pivots(recent, 10) + _pivots(recent[-120:], 3)):
        if groups and abs(price / mean(groups[-1]) - 1) <= tolerance:
            groups[-1].append(price)
        else:
            groups.append([price])
    last = rows[-1]["close"]
    found = sorted(({"level": mean(g), "touches": len(g), "distance": mean(g) / last - 1} for g in groups),
                   key=lambda item: (-item["touches"], abs(item["distance"])))[:top]
    return sorted(found, key=lambda item: -item["level"])


# --- indicators -----------------------------------------------------------------------------------------

def stochastic(rows, k=14, smooth=3):
    """Slow stochastic (%K smoothed) of the last session."""
    if len(rows) < k + smooth - 1:
        return None
    out = []
    for end in range(len(rows) - smooth + 1, len(rows) + 1):
        part = rows[end - k:end]
        low, high = min(r["low"] for r in part), max(r["high"] for r in part)
        out.append(50.0 if high == low else 100 * (part[-1]["close"] - low) / (high - low))
    return mean(out)


def money_flow(rows, n=20):
    """Chaikin money flow of the last ``n`` sessions, None when a volume is missing."""
    part = rows[-n:]
    if len(part) < n or any(not r.get("volume") or r["high"] is None or r["low"] is None for r in part):
        return None
    flow = 0.0
    for r in part:
        span = r["high"] - r["low"]
        flow += 0.0 if span == 0 else ((r["close"] - r["low"]) - (r["high"] - r["close"])) / span * r["volume"]
    return flow / sum(r["volume"] for r in part)


def _change(closes, n):
    return None if len(closes) < n + 1 else closes[-1] / closes[-n - 1] - 1


def momentum_12_1(points):
    """Return of the twelve months that end one month ago (the last month left out)."""
    found = rt.window(points, 1)
    if found is None or len(points) < 22:
        return None
    base = found[0][1]
    return points[-22][1] / base - 1


def relative(own, other, days):
    """Return of the share minus that of another series over the same sessions."""
    a, b = rt.aligned(own, other)
    if len(a) < days + 1:
        return None
    return a[-1] / a[-days - 1] - b[-1] / b[-days - 1]


def snapshot(ds):
    """Everything technical about the share at its last close."""
    rows = ds.company.prices
    closes, points = [r["close"] for r in rows], rt.series(rows)
    sma200 = sma_series(closes, 200)
    gaps = [c / s - 1 for c, s in zip(closes, sma200) if s is not None]
    vols = rt.volatility_series(closes, 60)
    year = [c for day, c in ((r["date"], r["close"]) for r in rows) if day > _year_ago(rows[-1]["date"])]
    macd = ti.macd(closes)
    highs, lows = [r["high"] for r in rows[-400:]], [r["low"] for r in rows[-400:]]
    atr = ti.atr(highs, lows, closes[-400:]) if None not in highs and None not in lows else None
    market = rt.series(ds.benchmark.prices) if ds.benchmark else None
    fund = rt.series(ds.sector_etf.prices) if ds.sector_etf else None
    volumes = [r["volume"] for r in rows[-50:]]
    return {"close": closes[-1], "sma20": ti.sma(closes, 20), "sma50": ti.sma(closes, 50), "sma100": ti.sma(closes, 100),
            "sma200": ti.sma(closes, 200), "trends": trends(rows), "cross": last_cross(rows), "levels": levels(rows),
            "rsi": ti.rsi(closes[-400:]), "macd": None if macd is None else {"line": macd[0], "signal": macd[1],
                                                                             "histogram": macd[2]},
            "stochastic": stochastic([r for r in rows[-40:] if r["high"] is not None and r["low"] is not None]),
            "money_flow": money_flow(rows), "atr_share": None if atr is None else atr / closes[-1],
            "change_1m": _change(closes, 21), "change_3m": _change(closes, 63), "change_6m": _change(closes, 126),
            "change_1y": _change(closes, 252), "momentum_12_1": momentum_12_1(points),
            "vs_market_3m": relative(points, market, 63) if market else None,
            "vs_market_1y": relative(points, market, 252) if market else None,
            "vs_sector_3m": relative(points, fund, 63) if fund else None,
            "vs_sector_1y": relative(points, fund, 252) if fund else None,
            "gap_200": gaps[-1] if gaps else None, "gap_200_percentile": percentile_of(gaps, gaps[-1]) if gaps else None,
            "vol20": rt.volatility(closes, 20), "vol60": rt.volatility(closes, 60),
            "vol60_percentile": percentile_of(vols[-756:], vols[-1]) if len(vols) >= 252 else None,
            "vol60_median": sorted(vols[-756:])[len(vols[-756:]) // 2] if len(vols) >= 252 else None,
            "high_52w": max(year), "low_52w": min(year), "from_high": closes[-1] / max(year) - 1,
            "volume_ratio": volumes[-1] / mean(volumes) if len(volumes) == 50 and all(volumes) else None,
            "traded_value": mean([r["volume"] * r["close"] for r in rows[-60:] if r["volume"]])}


def _year_ago(day):
    found = date.fromisoformat(day)
    try:
        return found.replace(year=found.year - 1).isoformat()
    except ValueError:
        return found.replace(year=found.year - 1, day=28).isoformat()
