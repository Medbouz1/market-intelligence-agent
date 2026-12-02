"""Sector rotation and styles: performances and gaps to a benchmark, between closes of common dates.

Everything is measured at the last session of the benchmark. « 1 day » and « 5 sessions » count the sessions of
the benchmark; « 1 month », « 3 months » and « year » start from the last common close on or before the calendar
date. The relative performance is the difference of the two performances, in percentage points, on the same
dates; the quadrant is the sign of that difference over three months, then one month (``[quant.rotation]``).
Closes are price returns, dividends excluded. Descriptive: neither forecast nor signal.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from ..horizons import reference_at
from ..normalize_base import french_date
from ..technicals import MAX_GAP_DAYS
from .inputs import TICKER_SPEC, Missing, by_reason, exact_change, french_dates, gap_days, grouped, months_before

LABELS = {"1d": "1 jour", "5d": "5 séances", "1m": "1 mois", "3m": "3 mois", "ytd": "année"}
SESSIONS = {"1d": 1, "5d": 5}
MISSING_SESSION = "séance absente de la référence"


@dataclass(frozen=True)
class Compared:
    """Performances in %, gaps to the benchmark in points, reference dates, and reasons of what is missing."""
    own: dict
    relative: dict
    refs: dict
    reasons: dict


# --- references ---------------------------------------------------------------------------

def _session_reference(sessions, n, mine, asof):
    """(date ``n`` sessions of the benchmark before, reason)."""
    if len(sessions) <= n:
        return None, "historique insuffisant (n = " + str(len(sessions)) + ", " + str(n + 1) + " requis)"
    window = sessions[-(n + 1):]
    for before, after in zip(window, window[1:]):
        if gap_days(before, after) > MAX_GAP_DAYS:
            return None, "écart de " + str(gap_days(before, after)) + " j entre le " + before + " et le " + after
    if window[0] not in mine:
        return None, "clôture du " + window[0] + " absente"
    if sum(1 for day in mine if window[0] < day <= asof) > n:
        return None, MISSING_SESSION
    return window[0], None


def _calendar_target(key, asof):
    day = date.fromisoformat(asof)
    if key == "ytd":
        return day.replace(month=1, day=1) - timedelta(days=1)
    return months_before(day, {"1m": 1, "3m": 3}[key])


def _calendar_reference(common, key, asof):
    """(last common date on or before the calendar date, reason)."""
    found = reference_at(common, _calendar_target(key, asof))
    if found is None:
        return None, "historique insuffisant : première clôture commune le " + common[0]["date"]
    return found["date"], None


def compare(track, benchmark, skipped=False):
    """``Compared`` of a track with its benchmark, at the last session of the benchmark. ``skipped``: the
    benchmark is known to lack one of the last sessions, so none of them is counted."""
    asof = benchmark.rows[-1]["date"]
    mine = {row["date"]: row["close"] for row in track.rows if row["date"] <= asof}
    theirs = {row["date"]: row["close"] for row in benchmark.rows}
    if asof not in mine:
        raise Missing("dernière clôture le " + french_date(max(mine)) if mine else "aucune clôture avant le "
                      + french_date(asof))
    common = [{"date": day} for day in sorted(mine.keys() & theirs.keys())]
    out = Compared({}, {}, {}, {})
    for key in LABELS:
        if key in SESSIONS and skipped:
            ref, reason = None, MISSING_SESSION
        elif key in SESSIONS:
            ref, reason = _session_reference(benchmark.dates, SESSIONS[key], mine, asof)
        else:
            ref, reason = _calendar_reference(common, key, asof)
        _measure(out, key, ref, reason, (mine, theirs), asof)
    return out


def _measure(out, key, ref, reason, closes, asof):
    changes = [exact_change(c[ref], c[asof], TICKER_SPEC) for c in closes] if ref else [None, None]
    if None in changes:
        out.own[key] = out.relative[key] = None
        out.reasons[key] = french_dates(reason or "prix de référence nul ou négatif (" + str(ref) + ")")
        return
    out.own[key], out.relative[key], out.refs[key] = changes[0], changes[0] - changes[1], ref


# --- rotation -----------------------------------------------------------------------------

def _universes(inputs):
    return inputs.settings["rotation"]["universes"].items()


def _universe_codes(inputs, conf):
    """Configured sectors, then those of the bundle with the role of the universe."""
    found = [e["ticker"] for e in inputs.series
             if e.get("kind") == "ohlcv" and e.get("role") == conf["role"] and e.get("ticker")]
    return [code for code in dict.fromkeys(list(conf["sectors"]) + found) if code not in conf["benchmarks"]]


def _benchmark(inputs, conf):
    """Track of the first benchmark that can be read."""
    refused = None
    for code in conf["benchmarks"]:
        try:
            return inputs.track(code)
        except Missing as exc:
            refused = refused or "référence " + code + " : " + str(exc)
    raise Missing(refused or "aucune référence configurée")


def rotation_codes(inputs):
    """Every code of the rotation tables, the benchmark of each universe before its sectors."""
    out = []
    for _name, conf in _universes(inputs):
        try:
            benchmark = _benchmark(inputs, conf).code
        except Missing:
            benchmark = conf["benchmarks"][0]
        out += [benchmark] + _universe_codes(inputs, conf)
    return out


def _label(inputs, code, conf, track=None):
    if code in conf["sectors"]:
        return conf["sectors"][code]
    entry = track.entry if track is not None and track.entry else {}
    return entry.get("name") or entry.get("sector") or code


def _tracks(inputs, conf):
    """({code: track}, {code: why it is missing}) of the sectors of a universe."""
    tracks, absent = {}, {}
    for code in _universe_codes(inputs, conf):
        try:
            tracks[code] = inputs.track(code)
        except Missing as exc:
            absent[code] = str(exc)
    return tracks, absent


def _skipped(benchmark, tracks):
    """True when most sectors traded on a day, among the last sessions, that the benchmark does not have."""
    known, recent = set(benchmark.dates), benchmark.dates[-(max(SESSIONS.values()) + 1):]
    extra = {}
    for track in tracks.values():
        for day in track.dates:
            if recent[0] < day < recent[-1] and day not in known:
                extra[day] = extra.get(day, 0) + 1
    return any(count * 2 >= len(tracks) for count in extra.values())


def _quadrant(compared, conf):
    """(quadrant, reason): sign of the relative performance over three months, then one month."""
    band, signs = conf["neutral_band"], []
    for key in ("3m", "1m"):
        gap = compared.relative[key]
        if gap is None:
            return None, None                                    # the reason of the horizon says why
        signs.append("+" if gap > band else "-" if gap < -band else None)
    if None in signs:
        return None, "quadrant non défini : performance égale à celle de la référence"
    return next(name for name, definition in conf["quadrants"].items() if definition == signs), None


def _sector_row(inputs, code, track, benchmark, conf, compared):
    quadrant, reason = _quadrant(compared, inputs.settings["rotation"])
    reasons = [text for text in (grouped(compared.reasons, LABELS), reason) if text]
    return {"code": code, "label": _label(inputs, code, conf, track)} | compared.own | {
        "rel_" + key: compared.relative[key] for key in ("1d", "1m", "3m")} | {
            "rank_1m": None, "quadrant": quadrant, "refs": compared.refs, "reason": " ; ".join(reasons) or None,
            "source_ids": sorted(set(inputs.use(track) + inputs.use(benchmark))), "note": track.note}


def _rank(rows):
    """Rank of each row by its one-month performance, the best first; equal performances share their rank."""
    known = [row["1m"] for row in rows if row["1m"] is not None]
    for row in rows:
        if row["1m"] is not None:
            row["rank_1m"] = 1 + sum(1 for value in known if value > row["1m"])
    rows.sort(key=lambda row: (row["rank_1m"] is None, row["rank_1m"] or 0, row["label"]))


def _universe(inputs, name, conf):
    benchmark = _benchmark(inputs, conf)
    tracks, absent = _tracks(inputs, conf)
    skipped, rows = _skipped(benchmark, tracks) if tracks else False, []
    for code, track in tracks.items():
        try:
            compared = compare(track, benchmark, skipped)
        except Missing as exc:
            absent[code] = str(exc)
        else:
            rows.append(_sector_row(inputs, code, track, benchmark, conf, compared))
    if not rows:
        raise Missing("aucune série de secteur")
    _rank(rows)
    own = compare(benchmark, benchmark, skipped)
    names = {_label(inputs, code, conf, tracks.get(code)): reason for code, reason in absent.items()}
    notes = [text for text in (benchmark.note, by_reason(names)) if text]
    return {"universe": name, "benchmark": benchmark.code, "label": conf["label"], "asof": benchmark.asof,
            "date": benchmark.rows[-1]["date"], "refs": own.refs,
            "benchmark_row": {"code": benchmark.code, "label": benchmark.label} | own.own, "rows": rows,
            "source_ids": sorted({sid for row in rows for sid in row["source_ids"]}),
            "note": " ; ".join(notes) or None}


def rotation(inputs):
    """(universes, note); ``Missing`` when none can be measured."""
    found, refused = [], []
    for name, conf in _universes(inputs):
        try:
            found.append(_universe(inputs, name, conf))
        except Missing as exc:
            refused.append(name + " : " + str(exc))
    note = " ; ".join(refused) or None
    if not found:
        raise Missing(note or "aucun univers configuré")
    return found, note


# --- styles -------------------------------------------------------------------------------

def _pair(inputs, pairs):
    """(codes, tracks) of the first pair whose two series are there; ``Missing`` naming the first one otherwise."""
    refused = None
    for codes in pairs:
        try:
            return codes, [inputs.track(code) for code in codes]
        except Missing as exc:
            refused = refused or "/".join(codes) + " : " + str(exc)
    raise Missing(refused or "aucune paire configurée")


def _style(inputs, conf):
    codes, (first, second) = _pair(inputs, conf["pairs"])
    compared = compare(first, second)
    kept = ("1d", "5d", "1m")
    reasons = {key: compared.reasons[key] for key in kept if key in compared.reasons}
    notes = [track.note for track in (first, second) if track.note]
    return {"label": conf["label"], "codes": list(codes), "asof": second.asof, "date": second.rows[-1]["date"]} | {
        "rel_" + key: compared.relative[key] for key in kept} | {
            "refs": {key: compared.refs[key] for key in kept if key in compared.refs},
            "reason": grouped(reasons, {key: LABELS[key] for key in kept}),
            "source_ids": sorted(set(inputs.use(first) + inputs.use(second))), "note": " ; ".join(notes) or None}


def styles(inputs):
    """(rows, note): gap between the two funds of each configured pair; ``Missing`` without any."""
    found, refused = [], {}
    for conf in inputs.settings["styles"]:
        try:
            found.append(_style(inputs, conf))
        except Missing as exc:
            refused[conf["label"]] = str(exc)
    note = by_reason(refused)
    if not found:
        raise Missing(note or "aucun style configuré")
    return found, note
