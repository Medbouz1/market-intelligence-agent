"""Compact technical rows of the quant block: the indicators of ``technicals`` on the completed sessions.

Same keys as ``technicals.technical_summary`` (averages 20, 50 and 200 only), with the instrument, its time and
its sources. Descriptive: no signal, no forecast.
"""
from __future__ import annotations

from ..technicals import KINDS, technical_summary
from .inputs import Missing, by_reason, french_dates

PERIODS = (20, 50, 200)
KEPT = ("n", "last", "last_date", "rsi14", "macd", "atr14", "hv20", "momentum20", "support", "resistance",
        "change_unit")
_LEFT_OUT = "MM100"


def _rows(track):
    return [{"date": row["date"], "close": row["close"], "high": row["high"], "low": row["low"],
             "unit": track.spec.get("unit")} for row in track.rows]


def _row(inputs, code):
    track = inputs.track(code)
    if track.spec.get("kind") not in KINDS:
        raise Missing("nature de série inconnue")
    day = track.rows[-1]["date"]
    summary = technical_summary(_rows(track), track.spec["kind"], inputs.cfg, until=day)
    notes = [french_dates(text) for text in summary["notes"]] + ([track.note] if track.note else [])
    return {"instrument": code, "label": track.label, "asof": track.asof, "date": day} | {
        key: summary[key] for key in KEPT} | {
            "sma": {str(n): summary["sma"][n] for n in PERIODS},
            "price_vs_sma": {str(n): summary["price_vs_sma"][n] for n in PERIODS},
            "missing": [text for text in summary["missing"] if not text.startswith(_LEFT_OUT)],
            "source_ids": inputs.use(track), "note": " ; ".join(notes) or None}


def technicals(inputs):
    """(rows, note): one row per configured instrument whose sessions are known."""
    rows, absent = [], {}
    for code in inputs.settings["technicals"]["instruments"]:
        try:
            rows.append(_row(inputs, code))
        except Missing as exc:
            spec = inputs.spec(code)
            absent[spec["label"] if spec else code] = str(exc)
    if not rows:
        raise Missing("aucun instrument : " + (by_reason(absent) or "liste vide"))
    return rows, by_reason(absent)
