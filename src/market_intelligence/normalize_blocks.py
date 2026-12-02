"""Bundle -> secondary data blocks of a 0.4 snapshot: releases, events and agenda, official headlines.

Nothing is made up: an entry that cannot be used is left out and named in ``ctx.notes``; a time is marked
verified only when the source gives it. Called by ``normalize``.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

from .engine import parse_time
from .fmt import PARIS, hour_text, to_paris
from .macro import IMPORTANCE
from .normalize_base import (
    ISO_DAY, find_document, is_finite, is_text, item_late, option, published_late, safe_text, vintage_key,
)
from .schema_v2 import MAX_AGENDA, find_advice

MAX_EVENTS = 3
MAX_HEADLINES = 12                  # [normalize] max_headlines
CALENDAR_DAYS = 14                  # [normalize] calendar_days
_RANK = {"high": 0, "medium": 1, "low": 2}
_LANG = re.compile(r"[a-z]{2}")
_RELEASE_TEXTS = ("indicator", "zone", "period", "unit")


# --- releases -------------------------------------------------------------------------

def _statistic_config(cfg, rid):
    """Configured labels of a statistic (``[collect] statistics``: a table by id, or a list with ids)."""
    conf = cfg.get("collect", {}).get("statistics", {})
    if isinstance(conf, dict):
        entry = conf.get(rid)
        return entry if isinstance(entry, dict) else {}
    return next((e for e in conf if isinstance(e, dict) and e.get("id") == rid), {})


def _previous_period(period):
    """Period before « AAAA-MM » or « AAAA-Qn », else None."""
    match = re.fullmatch(r"(\d{4})-(Q?)(\d{1,2})", period or "")
    if not match:
        return None
    year, quarter, n = int(match[1]), match[2], int(match[3])
    year, n = (year, n - 1) if n > 1 else (year - 1, 4 if quarter else 12)
    return "{:04d}-Q{}".format(year, n) if quarter else "{:04d}-{:02d}".format(year, n)


def _revision(stat, stats):
    """(previous, revised_previous): the previous period's earlier vintage, when the bundle has it and it differs."""
    previous, revised = stat.get("previous"), stat.get("revised_previous")
    if revised is not None or previous is None:
        return previous, revised if revised != previous else None
    before = _previous_period(stat.get("period"))
    older = [s for s in stats if s.get("id") == stat["id"] and s.get("period") == before
             and is_finite(s.get("actual")) and vintage_key(s.get("vintage")) < vintage_key(stat.get("vintage"))]
    first = max(older, key=lambda s: vintage_key(s.get("vintage")), default=None)
    if first is not None and first["actual"] != previous:
        return first["actual"], previous
    return previous, None


def _release_issue(stat, document, ctx):
    """Why a statistic is not a release of this edition, or None ('' when it is simply out of the period or late)."""
    if not is_text(stat.get("id")) or not is_finite(stat.get("actual")):
        return "identifiant ou valeur absents"
    if not all(is_text(stat.get(key)) for key in _RELEASE_TEXTS):
        return "libellé, zone, période ou unité absents"
    try:
        released = parse_time(stat.get("released_at"))
    except ValueError:
        return "heure de publication inconnue"
    if not ctx.period_start < released <= ctx.cutoff or item_late(stat, ctx.cutoff):
        return ""
    return "document publié après l'heure d'arrêt" if published_late(document, ctx.cutoff) else None


def _release(stat, rid, stats, document, ctx):
    conf = _statistic_config(ctx.cfg, stat["id"])
    importance = next((v for v in (conf.get("importance"), stat.get("importance")) if v in IMPORTANCE), "medium")
    previous, revised = _revision(stat, stats)
    out = {"id": rid, "indicator": stat["indicator"], "zone": stat["zone"], "period": stat["period"],
           "status": "published", "released_at": stat["released_at"], "scheduled_at": None,
           "source_id": ctx.cite(document, stat["released_at"], "exact"), "unit": stat["unit"],
           "decimals": stat.get("decimals"),
           "actual": stat["actual"], "previous": previous, "revised_previous": revised, "consensus": None,
           "importance": importance, "vintage": stat.get("vintage"), "collector": stat.get("collector")}
    return out | {key: conf[key] for key in ("higher_means", "why_it_matters", "sensitive_assets") if key in conf}


def releases(bundle, ctx):
    """Statistics released in the edition period: the latest vintage of each (id, period)."""
    stats, kept = bundle.get("statistics") or [], {}
    for stat in stats:
        document = find_document(stat.get("document"), ctx, "Statistique " + str(stat.get("id")))
        issue = _release_issue(stat, document, ctx)
        if issue:
            ctx.notes.append("statistique " + str(stat.get("id")) + " écartée : " + issue)
        elif issue is None:
            key = (stat["id"], stat["period"])
            if key not in kept or vintage_key(stat.get("vintage")) > vintage_key(kept[key][0].get("vintage")):
                kept[key] = (stat, document)
    out, ids = [], set()
    for stat, document in sorted(kept.values(), key=lambda k: parse_time(k[0]["released_at"]), reverse=True):
        rid = stat["id"] if stat["id"] not in ids else stat["id"] + "-" + stat["period"]
        ids.add(rid)
        out.append(_release(stat, rid, stats, document, ctx))
    return out


# --- events, agenda, headlines -----------------------------------------------------------

def _event_time(entry):
    """(date, verified Paris time or None): the time only when the source gives it; None without any date."""
    try:
        start = to_paris(entry.get("start"))
    except ValueError:
        start = None
    if start is not None:
        return start.date(), start if entry.get("time_verified") is True else None
    day = entry.get("date")
    try:
        return (date.fromisoformat(day), None) if isinstance(day, str) and ISO_DAY.fullmatch(day) else None
    except ValueError:
        return None


def _upcoming(bundle, ctx):
    """Calendar entries from the cutoff to ``calendar_days`` later, dated in Paris, without duplicates."""
    out, seen, last = [], set(), ctx.day + timedelta(days=option(ctx.cfg, "calendar_days", CALENDAR_DAYS))
    for entry in bundle.get("calendar") or []:
        title, when = entry.get("title"), _event_time(entry)
        if not is_text(title) or when is None or find_advice(title):
            ctx.notes.append("rendez-vous écarté (titre, date ou formulation) : " + safe_text(title))
            continue
        day, moment = when
        past = moment <= ctx.cutoff if moment else day < ctx.day
        if past or day > last or (title, day) in seen:
            continue
        seen.add((title, day))
        importance = entry.get("importance") if entry.get("importance") in IMPORTANCE else "low"
        document = find_document(entry.get("document"), ctx, "Calendrier « " + title + " »")
        out.append({"title": title, "day": day, "moment": moment, "importance": importance, "entry": entry,
                    "document": document})
    return out


def _chronological(item):
    return item["day"], item["moment"].timestamp() if item["moment"] else math.inf, item["title"]


def _event(item, ctx):
    return {"title": item["title"], "date": item["day"].isoformat(),
            "asof": item["moment"].isoformat() if item["moment"] else None, "impact": None,
            "verified": item["moment"] is not None, "source_ids": [ctx.cite(item["document"])],
            "zone": item["entry"].get("zone"), "importance": item["importance"]}


def _agenda_item(item, ctx):
    return {"date": item["day"].isoformat(), "title": item["title"],
            "when": hour_text(item["moment"]) if item["moment"] else "",
            "time_verified": item["moment"] is not None, "source_ids": [ctx.cite(item["document"])],
            "zone": item["entry"].get("zone"), "importance": item["importance"]}


def calendar(bundle, ctx):
    """(events, agenda): the next three by importance then date, the rest in the agenda by date. Fewer than
    three entries: no event is made up (the caller lists ``events`` as missing)."""
    ranked = sorted(_upcoming(bundle, ctx), key=lambda i: (_RANK[i["importance"]],) + _chronological(i))
    others = sorted(ranked[MAX_EVENTS:], key=_chronological)
    if len(others) > MAX_AGENDA:
        ctx.info.append(str(len(others) - MAX_AGENDA) + " rendez-vous au-delà des " + str(MAX_AGENDA)
                        + " de l'agenda")
    return ([_event(item, ctx) for item in ranked[:MAX_EVENTS]],
            [_agenda_item(item, ctx) for item in others[:MAX_AGENDA]])


def _headline_key(entry, ctx):
    """Sort key of a headline published in the period, None when out of it; ValueError when undated.
    A date alone counts from the day of the period start to the eve of the cutoff."""
    if entry.get("published_precision") == "date":
        day = date.fromisoformat(str(entry.get("published_at"))[:10])
        inside = ctx.period_start.astimezone(PARIS).date() <= day < ctx.day
        return (day.isoformat(), 0.0) if inside else None
    moment = parse_time(entry.get("published_at"))
    inside = ctx.period_start < moment <= ctx.cutoff and not entry.get("after_cutoff")
    return (moment.astimezone(PARIS).date().isoformat(), moment.timestamp()) if inside else None


def _headline_issue(entry, document):
    """Why a headline cannot be used, or None. Its own publication time places it before the cutoff: the
    feed it was read in may have been generated later. A title is a quotation: no advice guard."""
    if not is_text(entry.get("title")):
        return "titre absent"
    return None if document.get("kind") == "official" else "source non officielle"


def _headline(entry, document, ctx):
    lang, at, precision = entry.get("lang"), entry["published_at"], entry.get("published_precision") or "exact"
    return {"title": entry["title"], "publisher": entry.get("publisher") or document.get("publisher"),
            "published_at": at, "published_precision": precision,
            "lang": lang if isinstance(lang, str) and _LANG.fullmatch(lang) else None,
            "source_id": ctx.cite(document, at, precision)}


def headlines(bundle, ctx):
    """Official headlines of the period, newest first, at most ``max_headlines``."""
    kept, seen = [], set()
    for entry in bundle.get("headlines") or []:
        document = find_document(entry.get("document"), ctx, "Communiqué")
        issue = _headline_issue(entry, document)
        try:
            key = None if issue else _headline_key(entry, ctx)
        except ValueError:
            issue = "date de publication invalide"
        if issue:
            ctx.notes.append("communiqué écarté (" + issue + ") : " + safe_text(entry.get("title")))
        elif key is not None and (entry.get("publisher"), entry["title"]) not in seen:
            seen.add((entry.get("publisher"), entry["title"]))
            kept.append((key, entry, document))
    kept.sort(key=lambda k: k[0], reverse=True)
    limit = option(ctx.cfg, "max_headlines", MAX_HEADLINES)
    if len(kept) > limit:
        ctx.info.append(str(len(kept) - limit) + " communiqués au-delà des " + str(limit) + " affichés")
    return [_headline(entry, document, ctx) for _key, entry, document in kept[:limit]]
