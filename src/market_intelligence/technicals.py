"""Technical indicators as pure functions on lists of floats (oldest first).

Each function returns the value at the LAST point of the list, computed only from
that point and the ones before it (no look-ahead), or None when the history is too
short: never a partial value. No crossover signals, no forecast, no advice.

Series kinds (``kind``), as in ``[instruments]`` of the configuration:
- ``price``: levels > 0; returns are log returns (volatility) or simple returns (momentum), in %.
- ``rate``: a yield; changes are differences, never returns, in basis points (x100 when the
  series is in %).
- ``spread``: a credit spread; differences in basis points (x100 when the series is in %).
- ``vol``: a volatility index (VIX); differences in index points.
Volatilities are annualised with sqrt(252), which assumes one observation per trading day.

``technical_summary`` checks what the pure functions cannot: one unit per series, daily
observations (no indicator crosses a gap of more than MAX_GAP_DAYS calendar days, and each
indicator's window must have a median gap of at most MAX_MEDIAN_GAP_DAYS: business-day
closes have a median gap of 1 day), and no row after the cutoff ``until``. Rendering an
edition MUST pass ``until`` (the edition's observation date) and build the rows with
``history.until`` before ``history.since_break``.
"""
from __future__ import annotations

import math
import re
import statistics
from datetime import date

KINDS = ("price", "rate", "spread", "vol")
CHANGE_UNITS = {"price": "%", "rate": "pb", "spread": "pb", "vol": "pts"}
DEFAULT_UNITS = {"rate": "%", "spread": "pb"}      # quoting unit assumed when the series does not say
SMA_PERIODS = (20, 50, 100, 200)
TRADING_DAYS = 252
MAX_GAP_DAYS = 7          # a longer gap between two closes cuts the series (indicators restart after it)
MAX_MEDIAN_GAP_DAYS = 1   # above it, an indicator window is not daily (weekly, every other day...)

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _period(n):
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("Période invalide : entier supérieur ou égal à 1 attendu (" + repr(n) + ")")
    return n


def _kind(kind):
    if kind not in KINDS:
        raise ValueError("Nature de série inconnue : " + repr(kind) + " (attendu : " + ", ".join(KINDS) + ")")
    return kind


def _scale(kind, unit):
    """Factor turning a difference of the series into its change unit (pb for % rates)."""
    if kind in ("rate", "spread"):
        return 100.0 if (unit or DEFAULT_UNITS[kind]) == "%" else 1.0
    return 1.0


def sma(xs, n):
    """Simple moving average of the last ``n`` values."""
    n = _period(n)
    if len(xs) < n:
        return None
    return sum(xs[-n:]) / n


def _ema_series(xs, n):
    """EMA values from index n-1 on, seeded by the SMA of the first n values; [] if too short."""
    n = _period(n)
    if len(xs) < n:
        return []
    alpha = 2.0 / (n + 1)
    out = [sum(xs[:n]) / n]
    for x in xs[n:]:
        out.append(alpha * x + (1 - alpha) * out[-1])
    return out


def ema(xs, n):
    """Exponential moving average (alpha = 2 / (n + 1)), seeded by the SMA of the first n values."""
    series = _ema_series(xs, n)
    return series[-1] if series else None


def _wilder(values, n):
    """Wilder smoothing of ``values``: simple mean of the first n, then (prev * (n - 1) + x) / n."""
    avg = sum(values[:n]) / n
    for v in values[n:]:
        avg = (avg * (n - 1) + v) / n
    return avg


def rsi(xs, n=14):
    """Wilder RSI over the changes of ``xs``; 100 when the smoothed losses are nil (no decline)."""
    n = _period(n)
    if len(xs) < n + 1:
        return None
    diffs = [b - a for a, b in zip(xs, xs[1:])]
    gain = _wilder([max(d, 0.0) for d in diffs], n)
    loss = _wilder([max(-d, 0.0) for d in diffs], n)
    if loss == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + gain / loss)


def macd(xs, fast=12, slow=26, signal=9):
    """(MACD line, signal line, histogram) at the last point; needs slow + signal - 1 values."""
    fast, slow, signal = _period(fast), _period(slow), _period(signal)
    if fast >= slow:
        raise ValueError("MACD : la période rapide doit être inférieure à la période lente")
    if len(xs) < slow + signal - 1:
        return None
    fast_line = _ema_series(xs, fast)[slow - fast:]          # aligned on the slow EMA (index slow-1 on)
    line = [f - s for f, s in zip(fast_line, _ema_series(xs, slow))]
    signal_line = _ema_series(line, signal)
    return line[-1], signal_line[-1], line[-1] - signal_line[-1]


def atr(highs, lows, closes, n=14):
    """Wilder average true range (unit of the series); None when a high or a low is missing."""
    n = _period(n)
    if highs is None or lows is None:
        return None
    if not len(highs) == len(lows) == len(closes):
        raise ValueError("ATR : plus hauts, plus bas et clôtures de longueurs différentes")
    if any(v is None for v in highs) or any(v is None for v in lows):
        return None
    if len(closes) < n + 1:
        return None
    ranges = [max(h - l, abs(h - prev), abs(l - prev))
              for h, l, prev in zip(highs[1:], lows[1:], closes)]
    return _wilder(ranges, n)


def _changes(xs, kind, unit):
    """Per-period changes: log returns in % (price), or differences in the change unit."""
    if kind == "price":
        if any(x <= 0 for x in xs):
            return None
        return [100.0 * math.log(b / a) for a, b in zip(xs, xs[1:])]
    factor = _scale(kind, unit)
    return [factor * (b - a) for a, b in zip(xs, xs[1:])]


def hist_vol(xs, n=20, kind="price", unit=None):
    """Annualised historical volatility: sample standard deviation of the last ``n`` changes x sqrt(252).

    price: log returns, in %; rate / spread: differences in pb (factor 100 when ``unit`` is '%',
    the default for a rate); vol: differences in index points. None if a price is <= 0.
    """
    n, kind = _period(n), _kind(kind)
    if n < 2:
        raise ValueError("Volatilité historique : au moins deux variations nécessaires")
    if len(xs) < n + 1:
        return None
    changes = _changes(xs[-(n + 1):], kind, unit)
    if changes is None:
        return None
    return statistics.stdev(changes) * math.sqrt(TRADING_DAYS)


def momentum(xs, n=20, kind="price", unit=None):
    """Change over ``n`` periods: simple return in % (price), difference in pb or points otherwise."""
    n, kind = _period(n), _kind(kind)
    if len(xs) < n + 1:
        return None
    base, last = xs[-(n + 1)], xs[-1]
    if kind == "price":
        return None if base <= 0 else 100.0 * (last / base - 1.0)
    return _scale(kind, unit) * (last - base)


def relative_strength(a, b, n=20):
    """Momentum of price series ``a`` minus that of ``b``, in percentage points (same dates)."""
    if len(a) != len(b):
        raise ValueError("Force relative : séries de longueurs différentes, aligner les dates d'abord")
    ma, mb = momentum(a, n), momentum(b, n)
    if ma is None or mb is None:
        return None
    return ma - mb


def support_resistance(xs, window=20):
    """(min, max) of the ``window`` closes before the last one (the last close is excluded)."""
    window = _period(window)
    if len(xs) < window + 1:
        return None
    previous = xs[-(window + 1):-1]
    return min(previous), max(previous)


def drawdown(xs):
    """(maximum drawdown, current drawdown) in %, as negative numbers or 0; price series only."""
    if not xs or any(x <= 0 for x in xs):
        return None
    peak, worst = xs[0], 0.0
    for x in xs:
        peak = max(peak, x)
        worst = min(worst, 100.0 * (x / peak - 1.0))
    return worst, 100.0 * (xs[-1] / peak - 1.0)


# --- summary --------------------------------------------------------------------

def _short(label, n, required, detail=""):
    return label + " : historique insuffisant (n = " + str(n) + detail + ", " + str(required) + " requis)"


def _required(cfg, key, formula_minimum):
    """Sample size: the configured minimum, never below what the formula needs."""
    configured = cfg.get("history", {}).get("min_points", {}).get(key, 0)
    return max(int(configured), formula_minimum)


def _iso_day(text, label):
    """Date of an ISO 'AAAA-MM-JJ' text; ValueError naming ``label`` otherwise."""
    if isinstance(text, str) and _ISO_DATE.fullmatch(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    raise ValueError(label + " invalide « " + str(text) + " » (AAAA-MM-JJ attendu)")


def _days(rows):
    """Dates of the rows, after checking they are valid and in chronological order."""
    days = [_iso_day(row.get("date"), "Historique : date") for row in rows]
    for i in range(1, len(days)):
        if days[i] < days[i - 1]:
            raise ValueError("Historique : dates hors de l'ordre chronologique (" + rows[i]["date"] + ")")
    return days


def _closes(rows):
    """Closing values of the rows, after checking they are present."""
    for row in rows:
        if row.get("close") is None:
            raise ValueError("Historique : clôture manquante au " + str(row.get("date")))
    return [float(row["close"]) for row in rows]


def _check_until(days, until):
    """ValueError when a row is dated after the cutoff ``until`` (point-in-time)."""
    if until is None:
        return
    cutoff = _iso_day(until, "Date de coupure")
    late = [day for day in days if day > cutoff]
    if late:
        raise ValueError("Historique : ligne du " + late[0].isoformat() + " postérieure à la date de coupure "
                         + until + " (point-in-time) : filtrer avec history.until avant since_break")


def _series_unit(rows, kind):
    """Quoting unit of the rows: their single non-empty unit, else the default of the kind.

    Several units raise ValueError: the rows must first be cut at the unit break (since_break).
    """
    units = sorted({row["unit"] for row in rows if row.get("unit")})
    if len(units) > 1:
        raise ValueError("Historique : plusieurs unités dans la série (" + ", ".join(units)
                         + ") : couper l'historique à la rupture (since_break)")
    return units[0] if units else DEFAULT_UNITS.get(kind)


def _unlabelled(rows, kind, unit):
    """Reason when a rate or spread series mixes rows with and without a unit (% and pb would mix)."""
    blank = sum(1 for row in rows if not row.get("unit"))
    if kind not in ("rate", "spread") or not 0 < blank < len(rows):
        return None
    return ("Unité : " + str(blank) + " ligne(s) sans unité dans une série en " + str(unit)
            + " : conversion en points de base non vérifiable, indicateurs non calculés")


def _after_last_gap(rows, days):
    """(rows and days after the last gap longer than MAX_GAP_DAYS, note or None)."""
    for i in range(len(days) - 1, 0, -1):
        gap = (days[i] - days[i - 1]).days
        if gap > MAX_GAP_DAYS:
            note = ("Écart de " + str(gap) + " j entre le " + rows[i - 1]["date"] + " et le " + rows[i]["date"]
                    + " : indicateurs calculés sur les " + str(len(rows) - i) + " lignes depuis le " + rows[i]["date"])
            return rows[i:], days[i:], note
    return rows, days, None


def _not_daily(days):
    """Reason when the median gap between the dates exceeds MAX_MEDIAN_GAP_DAYS, else None."""
    if len(days) < 2:
        return None
    median = statistics.median((b - a).days for a, b in zip(days, days[1:]))
    if median <= MAX_MEDIAN_GAP_DAYS:
        return None
    shown = str(int(median)) if median == int(median) else str(median).replace(".", ",")
    return "historique non quotidien (écart médian " + shown + " j)"


def _position(last, average):
    if average is None:
        return None
    if last > average:
        return "au-dessus"
    if last < average:
        return "au-dessous"
    return "au niveau"


def _trailing_ohlc(rows):
    """Most recent run of rows that all carry a high and a low."""
    start = len(rows)
    while start > 0 and rows[start - 1].get("high") is not None and rows[start - 1].get("low") is not None:
        start -= 1
    return rows[start:]


def _guarded(label, need, window, days, missing, compute, undefined=""):
    """Indicator value when ``need`` rows exist and the last ``window`` dates (all when None) are
    daily, else None with the reason in ``missing``."""
    if len(days) < need:
        missing.append(_short(label, len(days), need))
        return None
    irregular = _not_daily(days[-window:] if window else days)
    if irregular:
        missing.append(label + " : " + irregular)
        return None
    value = compute()
    if value is None and undefined:
        missing.append(label + " : " + undefined)
    return value


def _sma_block(closes, days, cfg, missing):
    averages, positions = {}, {}
    for p in SMA_PERIODS:
        need = _required(cfg, "sma" + str(p), p)
        averages[p] = _guarded("MM" + str(p), need, p, days, missing, lambda p=p: sma(closes, p))
        positions[p] = _position(closes[-1], averages[p]) if averages[p] is not None else None
    return averages, positions


def _atr_block(rows, cfg, missing):
    """Wilder ATR on the trailing run of rows that carry a high and a low."""
    run = _trailing_ohlc(rows)
    if not run:
        missing.append("ATR : plus haut/plus bas non disponibles")
        return None
    need = _required(cfg, "atr14", 15)
    if len(run) < need:
        missing.append(_short("ATR", len(run), need, " avec plus haut/plus bas"))
        return None
    return _guarded("ATR", need, None, [date.fromisoformat(r["date"]) for r in run], missing,
                    lambda: atr([float(r["high"]) for r in run], [float(r["low"]) for r in run],
                                [float(r["close"]) for r in run], 14))


def _blank():
    """Every indicator absent."""
    none = dict.fromkeys(SMA_PERIODS)
    return {"sma": dict(none), "price_vs_sma": dict(none), "rsi14": None, "macd": None, "atr14": None,
            "hv20": None, "momentum20": None, "support": None, "resistance": None}


def _indicators(rows, days, kind, unit, cfg, missing):
    """Indicators of daily rows of one unit, with the reason of each one not computed in ``missing``."""
    closes, out = _closes(rows), {}
    out["sma"], out["price_vs_sma"] = _sma_block(closes, days, cfg, missing)
    out["rsi14"] = _guarded("RSI 14", _required(cfg, "rsi14", 15), None, days, missing, lambda: rsi(closes, 14))
    raw_macd = _guarded("MACD", _required(cfg, "macd", 34), None, days, missing, lambda: macd(closes))
    out["macd"] = dict(zip(("macd", "signal", "hist"), raw_macd)) if raw_macd else None
    out["atr14"] = _atr_block(rows, cfg, missing)
    out["hv20"] = _guarded("Volatilité 20 j", _required(cfg, "hv20", 21), 21, days, missing,
                           lambda: hist_vol(closes, 20, kind, unit),
                           "prix nul ou négatif dans la fenêtre, rendement logarithmique non défini")
    out["momentum20"] = _guarded("Momentum 20 j", _required(cfg, "momentum20", 21), 21, days, missing,
                                 lambda: momentum(closes, 20, kind, unit), "prix de référence nul ou négatif")
    levels = _guarded("Supports et résistances", _required(cfg, "sr20", 21), 21, days, missing,
                      lambda: support_resistance(closes, 20))
    out["support"], out["resistance"] = levels if levels else (None, None)
    return out


def technical_summary(rows, kind, cfg, until=None):
    """Descriptive indicators of history rows (already cut at the last break), with French reasons
    for every indicator that cannot be computed. Thresholds: ``cfg["history"]["min_points"]``.

    ``until`` (AAAA-MM-JJ): a row dated after it raises ValueError; mandatory when rendering an edition.
    Keys: n, last, last_date, sma, price_vs_sma, rsi14, macd, atr14, hv20, momentum20, support,
    resistance, change_unit, missing (reasons) and notes (gap after which the indicators restart).
    """
    kind = _kind(kind)
    days = _days(rows)
    _check_until(days, until)
    closes = _closes(rows)
    unit = _series_unit(rows, kind)
    summary = {"n": len(closes), "last": closes[-1] if closes else None,
               "last_date": rows[-1].get("date") if rows else None, "change_unit": CHANGE_UNITS[kind]}
    blocked = _unlabelled(rows, kind, unit)
    if blocked:
        return summary | _blank() | {"missing": [blocked], "notes": []}
    run, run_days, note = _after_last_gap(rows, days)
    missing = []
    summary |= _indicators(run, run_days, kind, unit, cfg, missing)
    return summary | {"missing": missing, "notes": [note] if note else []}
