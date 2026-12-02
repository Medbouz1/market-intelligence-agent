"""Bundle -> secondary data blocks of a 0.4 snapshot: official statistics, official headlines, morning band.

Nothing is made up: an entry that cannot be used is left out and named in the note of the stage. The
calendar (events, agenda, releases with figures) is in ``normalize_calendar``. Called by ``normalize``.
"""
from __future__ import annotations

import re
from datetime import date

from .config import instrument_spec
from .engine import parse_time
from .fmt import NB, PARIS, _MONTHS, number
from .macro import IMPORTANCE
from .normalize_base import (
    find_document, is_finite, is_text, item_late, month_of, option, published_late, vintage_key,
)
from .schema_v2 import MAX_MORNING, MORNING_UNITS, _tracked_instrument

MAX_HEADLINES = 12                  # [normalize] max_headlines
_LANG = re.compile(r"[a-z]{2}")
_RELEASE_TEXTS = ("indicator", "zone", "period", "unit")


# --- official statistics -----------------------------------------------------------------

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
    """(previous, revised_previous): the previous period's earlier vintage, when a bundle has it and it differs."""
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


def _known_statistics(bundle, ctx):
    """Statistics of this bundle and of the older ones (earlier vintages)."""
    return (bundle.get("statistics") or []) + [s for older, _docs in ctx.older for s in older.get("statistics") or []]


def statistics(bundle, ctx):
    """[(statistic id, release)] of the statistics released in the edition period: the latest vintage of each
    (id, period), newest first."""
    stats, kept = _known_statistics(bundle, ctx), {}
    for stat in bundle.get("statistics") or []:
        document = find_document(stat.get("document"), ctx, "Statistique " + str(stat.get("id")))
        issue = _release_issue(stat, document, ctx)
        if issue:
            ctx.reject("statistiques écartées", issue, str(stat.get("id")))
        elif issue is None:
            key = (stat["id"], stat["period"])
            if key not in kept or vintage_key(stat.get("vintage")) > vintage_key(kept[key][0].get("vintage")):
                kept[key] = (stat, document)
    out, ids = [], set()
    for stat, document in sorted(kept.values(), key=lambda k: parse_time(k[0]["released_at"]), reverse=True):
        rid = stat["id"] if stat["id"] not in ids else stat["id"] + "-" + stat["period"]
        ids.add(rid)
        out.append((stat["id"], _release(stat, rid, stats, document, ctx)))
    return out


# --- official headlines --------------------------------------------------------------------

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
            ctx.reject("communiqués écartés", issue, entry.get("title"))
        elif key is not None and (entry.get("publisher"), entry["title"]) not in seen:
            seen.add((entry.get("publisher"), entry["title"]))
            kept.append((key, entry, document))
    kept.sort(key=lambda k: k[0], reverse=True)
    limit = option(ctx.cfg, "max_headlines", MAX_HEADLINES)
    if len(kept) > limit:
        ctx.info.append(str(len(kept) - limit) + " communiqués au-delà des " + str(limit) + " affichés")
    return [_headline(entry, document, ctx) for _key, entry, document in kept[:limit]]


# --- morning band ----------------------------------------------------------------------------

def _level(item, spec):
    decimals = spec["decimals"] if isinstance(spec.get("decimals"), int) else 2
    return number(item["value"], decimals) + (NB + spec["unit"] if spec.get("unit") else "")


def _morning_note(item):
    """« mars 2030, différé de 10 min » : contract month of a future, delay of the source."""
    parts, month = [], month_of(item.get("contract"))
    if month:
        parts.append(_MONTHS[int(month[5:]) - 1] + " " + month[:4])
    if item.get("delay_minutes"):
        parts.append("différé de " + str(item["delay_minutes"]) + " min")
    return ", ".join(parts) or None


def _morning_item(item, spec):
    out = {"label": spec["label"], "value_text": _level(item, spec), "asof": item["asof"],
           "source_ids": [item["source_id"]], "note": _morning_note(item)}
    if item.get("change_value") is not None and item.get("change_unit") in MORNING_UNITS:
        out |= {"change_value": item["change_value"], "change_unit": item["change_unit"]}
    return out


def morning_codes(cfg):
    return option(cfg, "morning", [])


def morning(extended, ctx):
    """Morning band: the instruments of ``[normalize] morning`` that have a value, in that order, six at most,
    never one of the 12 of the table (0.2 rule)."""
    items, out = {item["instrument"]: item for item in extended}, []
    for code in morning_codes(ctx.cfg):
        spec, item = instrument_spec(code, ctx.cfg), items.get(code)
        if spec is None or _tracked_instrument(spec["label"]):
            ctx.reject("bande du matin", "instrument inconnu ou du tableau", code)
        elif item is not None and item.get("value") is not None:
            out.append(_morning_item(item, spec))
    if len(out) > MAX_MORNING:
        ctx.info.append(str(len(out) - MAX_MORNING) + " instruments au-delà des " + str(MAX_MORNING)
                        + " de la bande du matin")
    return out[:MAX_MORNING]
