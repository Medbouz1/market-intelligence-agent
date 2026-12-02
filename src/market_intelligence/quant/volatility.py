"""Volatility of the quant block: VIX, VIX of three months, their ratio, percentile over one year, realised
volatility over 20 and 60 sessions.

Term ratio = VIX / VIX3M, both closes of the same session. Percentile = share of the closes of the 52 weeks
before the last one that are below it, ties counting for half. Realised volatility = ``technicals.hist_vol``:
annualised standard deviation of daily changes, log returns in % for a price, basis points for a yield.
"""
from __future__ import annotations

from datetime import date, timedelta

from ..horizons import YEAR_DAYS
from ..normalize_base import french_date
from ..technicals import CHANGE_UNITS, MAX_GAP_DAYS, _not_daily, hist_vol
from .inputs import Missing, by_reason, gap_days, since_gap

THREE_MONTHS = "VIX 3 mois"
PERIODS = (20, 60)


# --- VIX ----------------------------------------------------------------------------------

def _previous(track, reasons):
    """(previous close, its date), None when there is none close enough."""
    rows = track.rows
    if len(rows) < 2:
        reasons.append("VIX, clôture précédente : historique insuffisant (n = 1, 2 requis)")
    elif gap_days(rows[-2]["date"], rows[-1]["date"]) > MAX_GAP_DAYS:
        reasons.append("VIX, clôture précédente trop ancienne (" + french_date(rows[-2]["date"]) + ")")
    else:
        return rows[-2]["close"], rows[-2]["date"]
    return None, None


def _percentile(track, minimum, reasons):
    """(percentile, sample) of the last close among those of the 52 weeks before it."""
    last = track.rows[-1]
    start = (date.fromisoformat(last["date"]) - timedelta(days=YEAR_DAYS)).isoformat()
    window = [row["close"] for row in track.rows[:-1] if row["date"] >= start]
    if gap_days(start, track.rows[0]["date"]) > MAX_GAP_DAYS:
        reasons.append("centile du VIX : première clôture le " + french_date(track.rows[0]["date"])
                       + ", 52 semaines requises")
        return None, len(window)
    if len(window) < minimum:
        reasons.append("centile du VIX : historique insuffisant (n = " + str(len(window)) + ", " + str(minimum)
                       + " requis)")
        return None, len(window)
    below = sum(value < last["close"] for value in window)
    ties = sum(value == last["close"] for value in window)
    return 100 * (below + ties / 2) / len(window), len(window)


def _term(inputs, code, vix, reasons):
    """(VIX3M, VIX / VIX3M, source ids) when both closes are of the same session."""
    try:
        track = inputs.track(code)
    except Missing as exc:
        reasons.append(THREE_MONTHS + " : " + str(exc))
        return None, None, []
    day, last = vix.rows[-1]["date"], track.rows[-1]
    same = last if last["date"] == day else next((r for r in track.rows if r["date"] == day), None)
    if same is None:
        reasons.append(THREE_MONTHS + " : pas de clôture le " + french_date(day) + " (dernière le "
                       + french_date(last["date"]) + ")")
        return None, None, []
    ratio = vix.rows[-1]["close"] / same["close"] if same["close"] > 0 else None
    return same["close"], ratio, inputs.use(track, day)


def _vix(inputs, conf, reasons):
    out = dict.fromkeys(("vix", "vix_prev", "vix3m", "term_ratio", "vix_pctile_1y", "asof", "date"))
    out |= {"pctile_n": 0, "refs": {}, "source_ids": []}
    try:
        track = inputs.track(conf["vix"])
    except Missing as exc:
        reasons.append("VIX : " + str(exc))
        return out
    previous, day = _previous(track, reasons)
    vix3m, ratio, ids = _term(inputs, conf["vix3m"], track, reasons)
    percentile, n = _percentile(track, conf["percentile_min_points"], reasons)
    return out | {"vix": track.rows[-1]["close"], "vix_prev": previous, "vix3m": vix3m, "term_ratio": ratio,
                  "vix_pctile_1y": percentile, "pctile_n": n, "asof": track.asof, "date": track.rows[-1]["date"],
                  "refs": {"vix_prev": day} if day else {}, "source_ids": sorted(set(inputs.use(track) + ids))}


# --- realised volatility ------------------------------------------------------------------------

def _realised_one(rows, n, spec):
    """(volatility over ``n`` sessions, reason)."""
    if len(rows) < n + 1:
        return None, "historique insuffisant (n = " + str(len(rows)) + ", " + str(n + 1) + " requis)"
    window = rows[-(n + 1):]
    irregular = _not_daily([date.fromisoformat(row["date"]) for row in window])
    if irregular:
        return None, irregular
    value = hist_vol([row["close"] for row in window], n, spec["kind"], spec.get("unit"))
    return value, None if value is not None else "prix nul ou négatif, rendement logarithmique non défini"


def _realised(inputs, code):
    track = inputs.track(code)
    rows, out, reasons = since_gap(track.rows), {}, []
    for n in PERIODS:
        out["vol" + str(n)], reason = _realised_one(rows, n, track.spec)
        if reason:
            reasons.append(str(n) + " séances : " + reason)
    return {"instrument": code, "label": track.label} | out | {
        "unit": CHANGE_UNITS[track.spec["kind"]], "asof": track.asof, "date": rows[-1]["date"],
        "reason": " ; ".join(reasons) or None, "source_ids": inputs.use(track)}


def volatility(inputs):
    """(block, note); ``Missing`` when neither the VIX nor any realised volatility is known."""
    conf, reasons, rows, absent = inputs.settings["volatility"], [], [], {}
    out = _vix(inputs, conf, reasons)
    for code in conf["realised"]:
        try:
            rows.append(_realised(inputs, code))
        except Missing as exc:
            absent[inputs.spec(code)["label"] if inputs.spec(code) else code] = str(exc)
    if out["vix"] is None and not rows:
        raise Missing(" ; ".join(reasons) or "aucune série")
    ids = set(out["source_ids"]).union(*(row["source_ids"] for row in rows))
    note = by_reason(absent)
    out |= {"realised": rows, "reason": " ; ".join(reasons) or None, "source_ids": sorted(ids), "note": note}
    return out, note
