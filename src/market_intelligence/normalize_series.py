"""Archived daily series of a bundle (``series``), and the seeding of the local history.

The rows of a series live in its archived document: ``market_intelligence.series`` reads them (completed
sessions only, nothing after the cutoff). They give the previous close of a price in session, the changes of
a first edition and, with their highs and lows, the local history. One unreadable series never stops the
others: it is named in the note of the stage, or in ``excluded``.
"""
from __future__ import annotations

import importlib
from datetime import date, datetime
from typing import NamedTuple

from . import history_series
from .config import instrument_spec
from .normalize_base import (
    ISO_DAY, IN_SESSION, build_context, is_finite, is_text, month_of, safe_text, source_id,
)
from .normalize_select import (
    STATUS_BY_TYPE, days_of, eligible_rows, main_type, place, priority, select, usable_rows,
)
from .provenance import CONTRACT_TYPES, agrees

UNREAD = "séries archivées écartées"


class Archived(NamedTuple):
    """One archived daily series of an instrument: data type and contract month, clean rows, document."""
    key: tuple
    rows: list
    document: dict


# --- reading -----------------------------------------------------------------------------

def _reader():
    """``market_intelligence.series``, imported when a bundle has series; None when it is not installed."""
    try:
        return importlib.import_module(__package__ + ".series")
    except ImportError:
        return None


def _issue(entry, ctx):
    """Why a series of the bundle cannot be used, or None."""
    spec = instrument_spec(entry["instrument"], ctx.cfg)
    if spec is None:
        return "instrument inconnu de la configuration"
    if entry.get("data_type") not in STATUS_BY_TYPE:
        return "type de donnée sans règle (" + str(entry.get("data_type")) + ")"
    if entry.get("unit") is not None and (entry["unit"] or "") != (spec["unit"] or ""):
        return "unité différente de celle de l'instrument (" + str(entry["unit"]) + ")"
    if entry["data_type"] in CONTRACT_TYPES and month_of(entry.get("contract")) is None:
        return "sans échéance de contrat (série continue)"
    if entry.get("document") not in ctx.documents:
        return "document absent du bundle"
    order = priority(entry["instrument"], ctx.cfg)
    listed = order is None or place(entry, ctx.documents[entry["document"]], order) is not None
    return None if listed else "source non prévue pour l'instrument"


def _day(value):
    """ISO day of a row, None when unreadable."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(value).isoformat() if isinstance(value, str) and ISO_DAY.fullmatch(value) else None
    except ValueError:
        return None


def _clean(rows, ctx):
    """Rows with a day known at the cutoff and a finite close, once per day, by date; a high and a low only
    together and coherent."""
    out = {}
    for row in rows:
        day = _day(row.get("date"))
        if day is None or day > ctx.day.isoformat() or not is_finite(row.get("close")):
            continue
        high, low = row.get("high"), row.get("low")
        coherent = is_finite(high) and is_finite(low) and low <= high
        volume = row.get("volume")
        out[day] = {"date": day, "close": float(row["close"]), "high": float(high) if coherent else None,
                    "low": float(low) if coherent else None, "volume": float(volume) if is_finite(volume) else None}
    return [out[day] for day in sorted(out)]


def _read(entry, reader, ctx):
    """Archived series of one entry, or None (the reason is kept)."""
    issue = _issue(entry, ctx)
    if issue is None:
        try:
            rows = _clean(reader.load_ohlcv(entry, ctx.store, until=ctx.cutoff), ctx)
        except Exception as exc:      # one unreadable document must not stop the edition: its reason is kept
            issue = safe_text(exc) or type(exc).__name__
    if issue is not None:
        ctx.reject(UNREAD, issue, str(entry.get("ticker") or entry["instrument"]))
        return None
    return Archived((entry["data_type"], month_of(entry.get("contract"))), rows, ctx.documents[entry["document"]])


def load_archived(bundle, ctx):
    """{code: [archived daily series]} of the market series of a bundle; {} without the raw store."""
    wanted = [e for e in bundle.get("series") or [] if is_text(e.get("instrument")) and e.get("kind") == "ohlcv"]
    if not wanted:
        return {}
    if ctx.store is None:
        ctx.info.append("séries archivées non lues : magasin brut non fourni")
        return {}
    reader, out = _reader(), {}
    if reader is None:
        ctx.reject(UNREAD, "module de lecture absent")
        return {}
    for entry in wanted:
        found = _read(entry, reader, ctx)
        if found is not None:
            out.setdefault(entry["instrument"], []).append(found)
    return out


# --- seeding the local history -----------------------------------------------------------

def _row_of(row):
    """History row of an official or press observation."""
    return {"date": row.day, "close": float(row.raw["value"]), "unit": row.raw.get("unit") or None,
            "data_type": row.raw["data_type"], "contract": row.contract, "source": source_id(row.document),
            "origin": "official" if row.official else "edition", "collected_at": row.document["retrieved_at"]}


def _series_rows(archived, spec):
    """History rows of an archived daily series."""
    base = {"unit": spec["unit"] or None, "data_type": archived.key[0], "contract": archived.key[1],
            "source": source_id(archived.document), "origin": "series",
            "collected_at": archived.document["retrieved_at"]}
    return [row | base for row in archived.rows]


def _seed_issue(row, others, unit, ctx):
    if row.raw.get("asof_precision") == "estimated":
        return "heure d'observation estimée"
    if any(not agrees(r.raw["value"], row.raw["value"], unit, ctx.cfg) for r in others):
        return "valeur contredite"
    return None


def _observed(code, rows, shown, spec, ctx, excluded):
    """({series: history rows}, {(series, day)} contradicted) of the daily observations of an instrument: each
    series whole, except the one the edition shows, kept before its last day (recorded with the edition)."""
    eligible = {row.index for _n, row in eligible_rows(code, rows, ctx.cfg)}
    out, contradicted = {}, set()
    for key in dict.fromkeys(row.key for row in rows if row.index in eligible and row.key[0] not in IN_SESSION):
        source = shown.source if shown is not None and shown.key == key else None
        for day, (row, others) in days_of(rows, key, eligible, source, ctx.day.isoformat()).items():
            issue = _seed_issue(row, others, spec["unit"], ctx)
            if issue:
                contradicted.add((key, day))
                excluded.append(code + " " + day + " : non enregistré dans l'historique : " + issue)
            elif not (source and day >= shown.day):
                out.setdefault(key, []).append(_row_of(row))
    return out, contradicted


def _seed(code, rows, archived, ctx, result, history_dir):
    """Seed every series of one instrument. The plain history file may only hold its main series: the type of
    the first entry of its priority list, else the one the edition shows."""
    spec = instrument_spec(code, ctx.cfg)
    selection = select(code, rows, ctx) if rows else None
    shown = selection.primary if selection else None
    main = main_type(priority(code, ctx.cfg)) or (shown.raw["data_type"] if shown else None)
    groups, contradicted = _observed(code, rows, shown, spec, ctx, result["excluded"]) if rows else ({}, set())
    for series in archived:
        groups[series.key] = [row for row in _series_rows(series, spec)
                              if (series.key, row["date"]) not in contradicted]
    for key, members in groups.items():
        typed = main is not None and key[0] != main
        out = history_series.append(code, members, history_dir, typed=typed, decimals=spec["decimals"])
        for field in ("added", "skipped", "enriched"):
            result[field] += out[field]
        result["conflicts"] += out["conflicts"]
        if out["new_break"] and code not in result["breaks"]:
            result["breaks"].append(code)


def seed_history(bundle, cfg, history_dir, *, store=None):
    """Feed the local history with what a bundle holds before its edition, one history per (instrument, data
    type, contract): the completed sessions of its archived series (``store``: the raw store; highs and lows
    included) and the earlier observations of each official series.

    Append-only (``history_series``): an existing value is kept and the conflict reported. A price in session,
    an estimated time, a contradicted value and a source the priority list does not name stay out. Returns the
    dict of ``history.append_from_report``.
    """
    ctx = build_context(bundle, cfg, store=store)
    result = {"added": 0, "skipped": 0, "enriched": 0, "conflicts": [], "breaks": [], "excluded": [], "unreadable": []}
    rows, archived = usable_rows(bundle, ctx), load_archived(bundle, ctx)
    for code in dict.fromkeys(list(rows) + list(archived)):
        try:
            _seed(code, rows.get(code, []), archived.get(code, []), ctx, result, history_dir)
        except ValueError as exc:                       # a damaged file stops its instrument only
            result["unreadable"].append(code + " (" + str(exc) + ")")
    for (_what, why), details in ctx.notes.items():
        result["excluded"] += [str(detail or UNREAD) + " : " + why for detail in details]
    return result
