"""Horizon rows (1 day to 1 year, 52-week extremes, streak) and sparklines of the quant block.

The references and the refusals are those of ``horizons``; the figures are recomputed from the reference
closes without rounding. The displayed observation closes the completed sessions of ITS series: same type,
same unit, same contract. Otherwise the row is that of the series alone, and says so.
"""
from __future__ import annotations

from datetime import date

from ..horizons import compute, contract_month, observed_day, reference_at
from ..normalize_base import french_date
from ..provenance import agrees
from ..technicals import MAX_GAP_DAYS
from .inputs import (
    COMPLETED, Missing, exact_change, french_dates, gap_days, grouped, listed, months_before, same_series, since_gap,
)

KEYS = ("1d", "5d", "mtd", "ytd", "1y", "dist_high_52w", "dist_low_52w", "streak")
LABELS = {"1d": "1 jour", "5d": "5 séances", "mtd": "mois", "ytd": "année", "1y": "1 an",
          "dist_high_52w": "plus haut 52 semaines", "dist_low_52w": "plus bas 52 semaines", "streak": "série"}
TOO_SHORT = "historique insuffisant"                # first words of the reasons of ``horizons`` about the depth
OTHER_SERIES = ("calculé sur les clôtures de la série ; l'observation affichée est d'un autre type ou d'une autre "
                "échéance")
_FROM_HORIZONS = {"5d": "sessions_5", "mtd": "mtd", "ytd": "ytd", "dist_high_52w": "high_52w",
                  "dist_low_52w": "low_52w", "streak": "run"}
_CLASSES = {"actions": "Actions", "taux": "Taux", "devises": "Devises", "matieres_premieres": "Matières premières",
            "volatilite": "Volatilité", "credit": "Crédit"}


# --- figures of one series --------------------------------------------------------------------

def _series_rows(rows, spec, data_type, contract):
    return [{"date": row["date"], "close": row["close"], "unit": spec.get("unit"), "data_type": data_type,
             "contract": contract} for row in rows]


def _against(reference, last, spec):
    """(value, reason) of the change between two rows."""
    value = exact_change(reference["close"], last["close"], spec)
    return value, None if value is not None else "prix de référence nul ou négatif (" + reference["date"] + ")"


def _day_change(rows, spec):
    """(value, reference date, reason) since the previous row."""
    if len(rows) < 2:
        return None, None, "historique insuffisant (n = " + str(len(rows)) + ", 2 requis)"
    previous, last = rows[-2], rows[-1]
    gap = gap_days(previous["date"], last["date"])
    if gap > MAX_GAP_DAYS:
        return None, None, "écart de " + str(gap) + " j entre le " + previous["date"] + " et le " + last["date"]
    value, reason = _against(previous, last, spec)
    return value, previous["date"], reason


def _year_change(rows, spec):
    """(value, reference date, reason) since the last row on or before the same day one year earlier."""
    target = months_before(date.fromisoformat(rows[-1]["date"]), 12)
    reference = reference_at(rows[:-1], target)
    if reference is None:
        return None, None, "historique insuffisant : première observation le " + rows[0]["date"] + ", un an requis"
    value, reason = _against(reference, rows[-1], spec)
    return value, reference["date"], reason


def _run(rows, spec):
    """Streak entry of finished sessions (``horizons``)."""
    if not rows:
        return {"value": None, "reference_date": None, "reason": "aucune séance achevée connue", "partial": False}
    last = rows[-1]
    return compute(rows, spec, last["date"], data_type=last["data_type"], contract=last["contract"])["values"]["run"]


def figures(rows, spec, data_type, contract, completed=None):
    """(values, refs, reasons, short reason, note) of an ascending series ending with the observation;
    ``completed``: the rows the streak counts (the finished sessions), all of them by default."""
    rows = _series_rows(rows, spec, data_type, contract)
    found = compute(rows, spec, rows[-1]["date"], data_type=data_type, contract=contract)["values"]
    if completed is not None:
        found["run"] = _run(_series_rows(completed, spec, data_type, contract), spec)
    out = {"1d": _day_change(rows, spec), "1y": _year_change(rows, spec)}
    for key, name in _FROM_HORIZONS.items():
        entry = found[name]
        value = entry["value"]
        if value is not None and key != "streak":
            value = exact_change(entry["reference_value"], rows[-1]["close"], spec)
        out[key] = value, entry["reference_date"], entry["reason"]
    note = None
    if found["run"]["partial"]:
        length = abs(found["run"]["value"])
        sessions = " séances" if length > 1 else " séance"
        note = "série d'au moins " + str(length) + sessions + " : historique tronqué"
    values = {key: out[key][0] for key in KEYS}
    refs = {key: out[key][1] for key in KEYS if out[key][0] is not None}
    reasons = {key: french_dates(out[key][2]) for key in KEYS if out[key][0] is None}
    return values, refs, reasons, _short(reasons, rows), note


def _short(reasons, rows):
    """The reasons in a few words: every horizon the series is too short for shares one."""
    depth = "historique depuis le " + french_date(rows[0]["date"]) + " (n = " + str(len(rows)) + ")"
    return grouped({key: depth if text.startswith(TOO_SHORT) else text for key, text in reasons.items()}, LABELS)


# --- rows -----------------------------------------------------------------------------------

def _blank(reason):
    return dict.fromkeys(KEYS), {}, dict.fromkeys(KEYS, reason), reason, None


def _group(inputs, code, spec):
    for group in inputs.settings["horizons"]["groups"]:
        if code in group["instruments"]:
            return group["name"]
    return _CLASSES.get(spec.get("asset_class"), "Autres")


def finished_session(rows, spec):
    """Last finished session of a series: what a price of the morning does not show; None without two close rows."""
    value, reference, _reason = _day_change(rows, spec)
    if value is None:
        return None
    return {"date": rows[-1]["date"], "close": rows[-1]["close"], "change": value, "reference_date": reference}


def _row(inputs, code, spec, computed, *, asof=None, day=None, data_type=None, source_ids=(), note=None, session=None):
    values, refs, reasons, reason, streak = computed
    notes = [text for text in (note, streak) if text]
    head = {"instrument": code, "label": spec["label"], "group": _group(inputs, code, spec), "asof": asof,
            "date": day, "data_type": data_type, "unit": spec["change_unit"]}
    return head | values | {"session": session, "refs": refs, "reason": reason, "reasons": reasons,
                            "source_ids": sorted(set(source_ids)), "note": " ; ".join(notes) or None}


def _incoherence(rows, item, spec, day, inputs):
    """Why the observation does not belong to the series it would close, or None."""
    same = next((row for row in rows if row["date"] == day), None)
    if same is not None and item.get("data_type") in COMPLETED:
        if agrees(same["close"], item["value"], spec["unit"], inputs.cfg):
            return None
        return "la série contredit l'observation du " + french_date(day)
    before = [row for row in rows if row["date"] < day]
    gap = exact_change(before[-1]["close"], item["value"], spec) if before else None
    if gap is not None and abs(gap) > inputs.settings["max_level_gap"][spec["change_unit"]]:
        return "écart anormal avec la dernière clôture de la série : unité ou série différente"
    return None


def _earlier(inputs, code, item, spec, day):
    """(earlier rows of the observation's own series, their source ids, why the series is refused)."""
    entry = next((e for e in inputs.entries(code) if same_series(e, item)), None)
    if entry is None:
        return [], [], None
    try:
        rows = inputs.ohlcv(entry)
        refused = _incoherence(rows, item, spec, day, inputs)
        before = [] if refused else [row for row in rows if row["date"] < day]
        return before, [inputs.cite(entry, before[-1]["date"])] if before else [], refused
    except Missing as exc:
        return [], [], str(exc)


def _observed_row(inputs, code, item, spec):
    """Row of a valued instrument: its observation closes the sessions of its own series or history."""
    day, data_type, contract = observed_day(item["asof"]).isoformat(), item.get("data_type"), contract_month(item)
    before, ids, refused = _earlier(inputs, code, item, spec, day)
    if not before and refused is None:
        before = inputs.earlier_rows(code, spec, data_type, contract, day)
        other = None if before else _series_row(inputs, code, spec, OTHER_SERIES, series_only=True)
        if other is not None:
            return other
    if refused is not None:
        computed = _blank(refused)
    else:
        completed = None if data_type in COMPLETED else before
        computed = figures(before + [{"date": day, "close": item["value"]}], spec, data_type, contract, completed)
    session = None if data_type in COMPLETED or refused is not None else finished_session(before, spec)
    return _row(inputs, code, spec, computed, asof=item["asof"], day=day, data_type=data_type,
                source_ids=ids + [item["source_id"]], session=session)


def _series_row(inputs, code, spec, note=None, series_only=False):
    """Row of the completed sessions of an instrument, without the displayed observation; None without any."""
    try:
        track = inputs.track(code)
    except Missing:
        return None
    if series_only and track.entry is None:
        return None
    computed = figures(track.rows, spec, track.data_type, track.contract)
    notes = [text for text in (note, track.note) if text]
    return _row(inputs, code, spec, computed, asof=track.asof, day=track.rows[-1]["date"], data_type=track.data_type,
                source_ids=inputs.use(track), note=" ; ".join(notes) or None)


def _instrument(inputs, code, core):
    spec, item = inputs.spec(code), inputs.valued(code)
    if spec is None:
        return None
    if item is not None:
        return _observed_row(inputs, code, item, spec)
    row = _series_row(inputs, code, spec)
    if row is None and code in core:
        reason = (inputs.items.get(code) or {}).get("notes") or "non collecté"
        return _row(inputs, code, spec, _blank(french_dates(reason)))
    return row


def _codes(inputs):
    """Configured order first, then the other instruments of the snapshot."""
    ordered = [code for group in inputs.settings["horizons"]["groups"] for code in group["instruments"]]
    return list(dict.fromkeys(ordered + list(inputs.items)))


def horizons(inputs):
    """(rows, note): one row per instrument of the table, and of the extended universe when something is known."""
    core = {item["instrument"] for item in inputs.snapshot.get("markets") or []}
    rows = [row for row in (_instrument(inputs, code, core) for code in _codes(inputs)) if row is not None]
    empty = [row["label"] for row in rows if len(row["reasons"]) == len(KEYS)]
    partial = [row["label"] for row in rows if 0 < len(row["reasons"]) < len(KEYS)]
    notes = []
    if empty:
        notes.append(str(len(empty)) + (" instruments" if len(empty) > 1 else " instrument")
                     + " sans aucun horizon : " + listed(empty))
    if partial:
        notes.append("horizons incomplets : " + listed(partial))
    return rows, " ; ".join(notes) or None


# --- sparklines -----------------------------------------------------------------------------

def sparklines(inputs, codes):
    """({code: last closes, ascending}, note, source ids); no line below the configured minimum."""
    conf = inputs.settings["sparklines"]
    lines, short, absent, ids = {}, [], [], []
    for code in dict.fromkeys(codes):
        try:
            track = inputs.track(code)
        except Missing:
            absent.append(code)
            continue
        closes = [row["close"] for row in since_gap(track.rows)][-conf["points"]:]
        if len(closes) < conf["min_points"]:
            absent.append(code)
            continue
        lines[code] = closes
        ids += inputs.use(track)
        if len(closes) < conf["points"]:
            short.append(code + " (" + str(len(closes)) + ")")
    notes = []
    if short:
        notes.append("moins de " + str(conf["points"]) + " clôtures : " + listed(short))
    if absent:
        notes.append("sans courbe : " + listed(absent))
    return lines, " ; ".join(notes) or None, sorted(set(ids))
