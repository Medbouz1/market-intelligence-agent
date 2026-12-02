"""Correlations of the quant block: Pearson coefficient of the changes of two series between their common dates.

A change runs from one common date to the next for BOTH series, so a holiday on one side never sets a two-day
change against a one-day one; intervals longer than a week are left out. Changes are simple returns for a price
and differences for a yield, a spread or a volatility index. Below the full window the value is null with its
sample. A correlation is observed, never a cause; its 95 % interval (Fisher) says how little sixty points prove.
"""
from __future__ import annotations

import math
from itertools import combinations

from ..crossasset import COMOVEMENT_NOTE, correlation
from ..normalize_base import french_date
from ..technicals import MAX_GAP_DAYS
from .inputs import Missing, business_age, by_reason, gap_days

NORMAL_95 = 1.96
_NO_VALUE = {"value": None, "n": 0, "value_prev": None, "n_prev": 0, "ci95": None, "asof": None, "date": None,
             "gap_hours": None, "reason": None}


# --- changes between common dates -------------------------------------------------------------

def _change(track, before, after):
    """Change of one series over an interval; None for a return on a price <= 0."""
    if track.spec["kind"] == "price":
        return after / before - 1 if before > 0 else None
    return after - before


def _changes(first, second):
    """([changes of the first], [changes of the second], common dates)."""
    closes = [dict(zip(track.dates, track.closes)) for track in (first, second)]
    days = sorted(closes[0].keys() & closes[1].keys())
    out = []
    for before, after in zip(days, days[1:]):
        if gap_days(before, after) <= MAX_GAP_DAYS:
            pair = [_change(track, c[before], c[after]) for track, c in zip((first, second), closes)]
            out += [pair] if None not in pair else []
    return [x for x, _y in out], [y for _x, y in out], days


def _interval(value, n):
    """95 % confidence interval of a coefficient (Fisher transformation)."""
    if abs(value) >= 1:
        return [value, value]
    centre, spread = math.atanh(value), NORMAL_95 / math.sqrt(n - 3)
    return [math.tanh(centre - spread), math.tanh(centre + spread)]


# --- one pair -----------------------------------------------------------------------------------

def _gap_hours(first, second, day):
    """Hours between the two closing times on a date, None when one of them is unknown."""
    times = [track.close_at(day) for track in (first, second)]
    return None if None in times else abs((times[0] - times[1]).total_seconds()) / 3600


def _asof(first, second, day):
    times = [track.close_at(day) for track in (first, second)]
    return day if None in times else max(times).isoformat()


def _values(xs, ys, window):
    """value, n, value_prev, n_prev, ci95 and reason of two lists of changes."""
    n = min(len(xs), window)
    before = min(max(len(xs) - window, 0), window)
    out = {"n": n, "n_prev": before}
    if n < window:
        return out | {"reason": "historique commun insuffisant (n = " + str(n) + ", " + str(window) + " requis)"}
    value = correlation(xs[-window:], ys[-window:])
    if value is None:
        return out | {"reason": "série constante sur la fenêtre"}
    previous = correlation(xs[-2 * window:-window], ys[-2 * window:-window]) if before == window else None
    return out | {"value": value, "value_prev": previous, "ci95": _interval(value, n)}


def _pair(inputs, codes, window):
    row = {"a": codes[0], "b": codes[1]}
    tracks = []
    for code in codes:
        try:
            tracks.append(inputs.track(code))
        except Missing as exc:
            spec = inputs.spec(code)
            return row | _labels(inputs, codes) | _NO_VALUE | {
                "reason": (spec["label"] if spec else code) + " : " + str(exc), "source_ids": []}
    xs, ys, days = _changes(*tracks)
    row |= {"label_" + key: track.label for key, track in zip("ab", tracks)} | _NO_VALUE
    if not days:
        return row | {"reason": "aucune date commune", "source_ids": []}
    row |= {"date": days[-1], "asof": _asof(*tracks, days[-1]), "gap_hours": _gap_hours(*tracks, days[-1])}
    if business_age(days[-1], inputs.day) > inputs.max_age():
        reason = "dernière date commune trop ancienne (" + french_date(days[-1]) + ")"
        return row | {"reason": reason, "source_ids": []}
    row |= _values(xs, ys, window)
    used = [sid for track in tracks for sid in inputs.use(track, days[-1])] if row["value"] is not None else []
    return row | {"source_ids": sorted(set(used))}


def _labels(inputs, codes):
    specs = [inputs.spec(code) for code in codes]
    return {"label_" + key: spec["label"] if spec else code for key, code, spec in zip("ab", codes, specs)}


# --- block ---------------------------------------------------------------------------------------

def _pairs(conf):
    """Configured pairs in order, then the other pairs of the matrix."""
    pairs = [tuple(codes) for codes in conf["pairs"]]
    known = {frozenset(codes) for codes in pairs}
    return pairs + [codes for codes in combinations(conf["matrix"], 2) if frozenset(codes) not in known]


def _known(inputs, code):
    try:
        return inputs.track(code) is not None
    except Missing:
        return False


def correlations(inputs):
    """(block, note); ``Missing`` when no series of any pair is known, or when the window is too short."""
    conf = inputs.settings["correlations"]
    window, minimum = conf["window"], inputs.cfg["history"]["min_points"]["correlation"]
    if window < max(minimum, 4):
        raise Missing("fenêtre de " + str(window) + " variations inférieure à l'échantillon minimal ("
                      + str(minimum) + ")")
    pairs = _pairs(conf)
    if not any(_known(inputs, code) for codes in pairs for code in codes):
        raise Missing("aucun couple : aucune série disponible")
    rows = [_pair(inputs, codes, window) for codes in pairs]
    absent = {row["label_a"] + " / " + row["label_b"]: row["reason"] for row in rows if row["value"] is None}
    note = by_reason(absent)
    return {"window": window, "pairs": rows, "statement": COMOVEMENT_NOTE,
            "source_ids": sorted({sid for row in rows for sid in row["source_ids"]}), "note": note}, note
