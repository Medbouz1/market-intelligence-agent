"""Sovereign curves of the quant block: points (latest, previous day, about one month before), and the slopes
and spreads computed by ``curves``.

A point is the yield of the snapshot; its earlier values are rows of the same type before it, from the local
history and the bundle. Levels are in %, as collected: nothing is interpolated. A yield not collected is no
point: the note names it; a slope or a spread without any collected leg is left out.
"""
from __future__ import annotations

from datetime import date

from ..curves import SOVEREIGNS, curves_block
from ..horizons import contract_month, month_before, observed_day, reference_at
from ..technicals import MAX_GAP_DAYS
from .inputs import Missing, french_dates, gap_days, listed


def _codes(inputs):
    """[(country, tenor, instrument)] of the configured yields, in order."""
    return [(country, tenor, prefix + " " + tenor) for country, (prefix, _adjective) in SOVEREIGNS.items()
            for tenor in inputs.settings["curves"]["tenors"] if inputs.spec(prefix + " " + tenor)]


def _earlier(inputs, code, item):
    """Rows of the type of the observation, dated before it."""
    day = observed_day(item["asof"]).isoformat()
    return inputs.earlier_rows(code, inputs.spec(code), item.get("data_type"), contract_month(item), day)


def _previous(rows, day):
    """(row of the previous observation, reason when there is none close enough)."""
    if not rows:
        return None, "historique insuffisant : aucune observation avant le " + day
    if gap_days(rows[-1]["date"], day) > MAX_GAP_DAYS:
        return None, "observation précédente trop ancienne (" + rows[-1]["date"] + ")"
    return rows[-1], None


def _point(inputs, country, tenor, code):
    """Point of a collected yield, None when the snapshot has no value."""
    item = inputs.valued(code)
    if item is None:
        return None
    day = observed_day(item["asof"]).isoformat()
    rows = _earlier(inputs, code, item)
    previous, reason = _previous(rows, day)
    month = reference_at(rows, month_before(date.fromisoformat(day)))
    if reason is None and month is None:
        reason = "historique insuffisant pour un mois : première observation le " + rows[0]["date"]
    return {"country": country, "tenor": tenor, "instrument": code, "label": inputs.spec(code)["label"],
            "value": item["value"], "prev_1d": previous["close"] if previous else None,
            "prev_1m": month["close"] if month else None, "asof": item["asof"], "date": day,
            "refs": {key: row["date"] for key, row in (("1d", previous), ("1m", month)) if row},
            "reason": french_dates(reason) if reason else None, "source_ids": [item["source_id"]]}


def _history(inputs, codes):
    """{code: rows before the observation, in the form of ``history.load``}, for ``curves_block``."""
    out = {}
    for code in codes:
        item = inputs.valued(code)
        out[code] = [{"date": row["date"], "close": row["close"], "unit": "%", "data_type": item.get("data_type"),
                      "contract": contract_month(item)} for row in _earlier(inputs, code, item)]
    return out


def curves(inputs):
    """(block, note): points, slopes and spreads; ``Missing`` without any yield."""
    codes = _codes(inputs)
    points = [point for point in (_point(inputs, *found) for found in codes) if point is not None]
    if not points:
        raise Missing("aucun rendement souverain collecté")
    found = {point["instrument"] for point in points}
    absent = [inputs.spec(code)["label"] for _country, _tenor, code in codes if code not in found]
    note = "points absents : " + listed(absent) if absent else None
    computed = curves_block(inputs.snapshot, _history(inputs, sorted(found)), inputs.cfg)
    slopes, spreads = ([row for row in computed[name] if any(row["dates"].values())] for name in ("slopes", "spreads"))
    ids = {sid for row in points + slopes + spreads for sid in row["source_ids"]}
    return {"points": points, "slopes": slopes, "spreads": spreads, "source_ids": sorted(ids), "note": note}, note
