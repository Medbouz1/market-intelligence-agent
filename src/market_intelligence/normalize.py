"""Collection bundle -> data blocks of a 0.4 snapshot (docs/DATA_CONTRACT.md §4). No network, no AI.

``normalize`` computes what the assistant used to declare: market status, changes, verification status.
It never invents: a missing, late or stale value is None with its reason. Nothing observed or published
after the edition cutoff is used. A contract error raises ``ValueError`` (French message); an item of a
secondary block that cannot be used is left out and named in the note of the ``normalize`` stage. Written
blocks are not produced here, except those the data alone give (events, agenda, morning band).

Modules: ``normalize_select`` (which observation), ``normalize_market`` (one market), ``normalize_calendar``
(events, agenda, releases with figures), ``normalize_blocks`` (statistics, headlines, morning band),
``normalize_series`` (archived series, ``seed_history``), ``normalize_base`` (shared).
"""
from __future__ import annotations

from datetime import datetime

from . import normalize_blocks as blocks
from . import normalize_calendar as calendar
from .fmt import PARIS
from .normalize_base import build_context, cited_sources, edition_config, is_text, safe_text, source_entry, source_id
from .normalize_market import collector_name, failure_text, failures, markets, missing_markets
from .normalize_select import usable_rows
from .normalize_series import load_archived, seed_history

__all__ = ["SCHEMA_VERSION", "collector_name", "edition_config", "normalize", "seed_history", "source_entry",
           "source_id"]
SCHEMA_VERSION = "0.4"


# --- edition and production --------------------------------------------------------------

def _log(bundle, ctx):
    out = []
    for entry in (bundle.get("log") or []) + ctx.log:
        note = entry.get("note")
        out.append(dict(entry, note=safe_text(note)) if is_text(note) else dict(entry))
    return out


def _collect_stage(bundle, ctx):
    """Outcome of the collection, with the sources that failed; failed when nothing was read."""
    failed = failures(ctx)
    status = "failed" if not ctx.pages else "partial" if failed else "ok"
    return {"name": "collect", "status": status, "started_at": bundle["run"]["started_at"],
            "ended_at": bundle["run"]["ended_at"],
            "note": " ; ".join(failure_text(ident, errors, ctx) for ident, errors, _codes in failed) or None}


def _normalize_stage(started, ended, ctx):
    return {"name": "normalize", "status": "partial" if ctx.notes else "ok", "started_at": started.isoformat(),
            "ended_at": ended.isoformat(), "note": ctx.stage_note()}


def _missing_critical(ctx):
    """Failed critical collectors: marked so by the collection, or named (collector or source id) in
    ``[collect] critical_sources``."""
    critical, down = set(ctx.cfg.get("collect", {}).get("critical_sources", [])), []
    for entry in ctx.collectors:
        ident = str(entry.get("id"))
        names = {ident, entry.get("source_id")} | {d["source_id"] for d in ctx.documents.values()
                                                   if d.get("collector") == ident}
        if entry.get("status") == "failed" and (entry.get("critical") is True or critical & names):
            down.append(collector_name(ident, ctx))
    return [{"block": "sources", "items": down, "reason": "source_unavailable"}] if down else []


def _missing_events(bundle, events):
    if len(events) == calendar.MAX_EVENTS:
        return []
    return [{"block": "events", "reason": "input_missing" if bundle.get("calendar") else "source_unavailable"}]


def _missing_morning(band, ctx):
    if band:
        return []
    return [{"block": "morning", "reason": "source_unavailable" if blocks.morning_codes(ctx.cfg) else "input_missing"}]


def _edition(bundle, missing, stages, ctx):
    collection = {"started_at": bundle["run"]["started_at"], "ended_at": bundle["run"]["ended_at"],
                  "pages_opened": ctx.pages, "log": _log(bundle, ctx)}
    budget = ctx.cfg.get("collect", {}).get("budget_pages")
    if budget is not None:
        collection["budget_pages"] = budget
    return {"date": bundle["edition"]["date"], "asof": bundle["edition"]["asof"], "timezone": "Europe/Paris",
            "period_start": ctx.period_start.isoformat(), "collection": collection,
            "production": {"pipeline": "automated", "bundle_id": bundle.get("bundle_id"), "stages": stages,
                           "missing": missing}}


def normalize(bundle, cfg, history=None, *, store=None, previous_bundles=(), period_start=None, now=None):
    """Data blocks of a 0.4 snapshot.

    ``history``: {code: rows of ``history_series.load_all``}; ``store``: the raw store, to read the archived
    series; ``previous_bundles``: bundles of the earlier editions (consensus archived before a release, earlier
    vintages); ``period_start``: cutoff of the previous edition (ISO text or datetime), by default the previous
    business day at 08:00 in Paris; ``now``: time written in the ``normalize`` stage (the clock by default).
    ``edition.production.mode`` is left to ``schema_v4.finalize_mode``.
    """
    started = now or datetime.now(PARIS)
    ctx = build_context(bundle, cfg, history, period_start, store, previous_bundles)
    ctx.archived = load_archived(bundle, ctx)
    core, extended = markets(usable_rows(bundle, ctx), bundle, ctx)
    entries = calendar.entries(bundle, ctx)
    events, agenda = calendar.dates(entries, ctx)
    releases = calendar.releases(blocks.statistics(bundle, ctx), entries, ctx)
    headlines, band = blocks.headlines(bundle, ctx), blocks.morning(extended, ctx)
    missing = (missing_markets(core) + _missing_critical(ctx) + _missing_events(bundle, events)
               + _missing_morning(band, ctx))
    stages = [_collect_stage(bundle, ctx), _normalize_stage(started, now or datetime.now(PARIS), ctx)]
    return {"schema_version": SCHEMA_VERSION, "edition": _edition(bundle, missing, stages, ctx), "synthetic": False,
            "sources": cited_sources(ctx), "markets": core, "markets_ext": extended, "releases": releases,
            "headlines": headlines, "events": events, "agenda": agenda, "morning": band,
            "portfolio": {"status": "inaccessible"}}
