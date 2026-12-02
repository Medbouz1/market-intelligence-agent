"""Economic calendar of a bundle -> events, agenda and releases with figures (0.4). No AI, nothing made up.

The official calendars give dates; an aggregator gives dates, Paris times and figures (``actual``,
``expected``, ``previous``, ``revised``). The table of ``[normalize.calendar]`` gives the importance and the
French label of an entry. Rules:
- a time is marked verified only when the source gives it; a release needs one;
- the official statistic wins over the aggregator for the realised value (``statistic`` of the table);
- a consensus counts only when it was archived before the release: the newest bundle read before it, this
  one or an older one, with its reading time.
Called by ``normalize``.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from .engine import parse_time
from .fmt import PARIS, hour_text, number, to_paris
from .macro import IMPORTANCE, MAX_DECIMALS
from .normalize_base import ISO_DAY, find_document, is_finite, is_text, next_business_day, option
from .schema_v2 import MAX_AGENDA, find_advice

MAX_EVENTS = 3
DAYS = 14                            # [normalize.calendar] days
UPCOMING_DAYS = 1                    # [normalize.calendar] upcoming_business_days
MAX_RELEASES = 20                    # [normalize.calendar] max_releases
MAX_LABELS = 3
UNKNOWN_PERIOD = "non précisée"
RANK = {"high": 0, "medium": 1, "low": 2}
_FIGURES = ("actual", "expected", "previous", "revised")
_AGGREGATOR_KEYS = _FIGURES + ("event_id", "region")
_COPIED = ("higher_means", "why_it_matters", "sensitive_assets")


@dataclass(frozen=True)
class Entry:
    """One calendar line: its date, its verified Paris time when the source gives one, its place in the table."""
    raw: dict
    document: dict
    title: str
    zone: str | None
    rule: dict | None
    order: int                       # position of the rule in the table
    importance: str
    day: date
    moment: datetime | None

    @property
    def official(self):
        """A calendar of dates (institution), not the line of an aggregator (region, figures)."""
        return (self.document.get("kind") in ("official", "calendar")
                and not any(key in self.raw for key in _AGGREGATOR_KEYS))

    @property
    def label(self):
        return self.rule["label"] if self.rule and is_text(self.rule.get("label")) else self.title

    @property
    def identity(self):
        return identity(self.raw, self.zone, self.day)


# --- reading -------------------------------------------------------------------------------

def _conf(ctx, key, default):
    return option(ctx.cfg, "calendar", {}).get(key, default)


def clean(title):
    """Title without the marks an aggregator adds (« CPI YY, NSA* » : revised figures)."""
    return " ".join(title.split()).rstrip("* ")


def matches(rule, title):
    return re.search(rule["match"], clean(title), re.IGNORECASE) is not None


def _table(ctx):
    """Rules of ``[normalize.calendar]``, checked."""
    rules = _conf(ctx, "rules", [])
    for rule in rules:
        try:
            re.compile(rule["match"])
            valid = rule["importance"] in IMPORTANCE
        except (KeyError, TypeError, re.error):
            valid = False
        if not valid:
            raise ValueError("Configuration invalide : [normalize.calendar] rules : " + repr(rule))
    return rules


def event_time(raw):
    """(Paris date, verified Paris time or None); None without any date. The time only when the source gives it."""
    try:
        start = to_paris(raw.get("start"))
    except ValueError:
        start = None
    if start is not None:
        return start.date(), start if raw.get("time_verified") is True else None
    day = raw.get("date")
    try:
        return (date.fromisoformat(day), None) if isinstance(day, str) and ISO_DAY.fullmatch(day) else None
    except ValueError:
        return None


def identity(raw, zone, day):
    """What names one event in every bundle: its ``event_id``, else zone, title, period and day."""
    if is_text(raw.get("event_id")):
        return raw["event_id"].strip()
    return "|".join((zone or "", clean(raw["title"]).casefold(), _period(raw), day.isoformat()))


def _period(raw):
    return next((raw[key].strip() for key in ("period", "for") if is_text(raw.get(key))), UNKNOWN_PERIOD)


def _zone(raw, ctx):
    """(zone shown, followed or not): the table of regions for an aggregator, else the zone of the calendar."""
    region = raw.get("region")
    if not is_text(region):
        return raw.get("zone"), True
    zones = _conf(ctx, "zones", {})
    zone = zones.get(region.strip()) or zones.get(region.strip().upper())
    return zone, zone is not None


def _entry(raw, document, when, zone, rules):
    found = next(((n, rule) for n, rule in enumerate(rules)
                  if rule.get("zone") in (None, zone) and matches(rule, raw["title"])), (len(rules), None))
    given = raw.get("importance") if raw.get("importance") in IMPORTANCE else "low"
    return Entry(raw, document, clean(raw["title"]), zone, found[1], found[0],
                 found[1]["importance"] if found[1] else given, *when)


def entries(bundle, ctx):
    """Calendar lines of a bundle that can be read; the others are counted in the stage note."""
    rules, out, foreign = _table(ctx), [], 0
    for raw in bundle.get("calendar") or []:
        title, when = raw.get("title"), event_time(raw)
        if not is_text(title) or when is None or find_advice(title):
            ctx.reject("rendez-vous écartés", "titre, date ou formulation", title)
            continue
        zone, followed = _zone(raw, ctx)
        if not followed:
            foreign += 1
            continue
        document = find_document(raw.get("document"), ctx, "Calendrier « " + title + " »")
        out.append(_entry(raw, document, when, zone, rules))
    if foreign:
        ctx.info.append(str(foreign) + " rendez-vous hors des zones suivies")
    return out


# --- events and agenda ------------------------------------------------------------------------

@dataclass(frozen=True)
class Publication:
    """One line of the agenda: what is published at one time (or on one day) in one zone."""
    title: str
    zone: str | None
    importance: str
    day: date
    moment: datetime | None
    documents: list


def _lower_first(label):
    """« Emploi non agricole » -> « emploi non agricole » ; « PIB » and « ISM » keep their capitals."""
    return label[0].lower() + label[1:] if label[1:2].islower() else label


def _title(leaders, zone):
    labels = []
    for entry in sorted(leaders, key=lambda e: (e.order, e.title)):
        label = _lower_first(entry.label) if entry.rule and zone else entry.label
        labels += [] if label in labels else [label]
    prefix = zone + " : " if zone and any(e.rule or not e.official for e in leaders) else ""
    return prefix + " ; ".join(labels[:MAX_LABELS])


def _publication(members, moment):
    importance = min((e.importance for e in members), key=RANK.get)
    leaders = [e for e in members if e.importance == importance]
    documents = {e.document["sha256"]: e.document for e in leaders}
    return Publication(_title(leaders, leaders[0].zone), leaders[0].zone, importance,
                       moment.date() if moment else leaders[0].day, moment, list(documents.values()))


def publications(found):
    """Lines of the agenda: the same event in two calendars is one line, with the time one of them gives; so are
    the figures published together (same zone, same time)."""
    events = {}
    for entry in found:
        name = entry.order if entry.rule else entry.title.casefold()
        events.setdefault((entry.zone, entry.day, name), []).append(entry)
    lines = {}
    for key, members in events.items():
        timed = [e.moment for e in sorted(members, key=lambda e: not e.official) if e.moment]
        moment = timed[0] if timed else None
        lines.setdefault((key[0], moment) if moment else key, ([], moment))[0].extend(members)
    return [_publication(members, moment) for members, moment in lines.values()]


def _chronological(item):
    return item.day, item.moment.timestamp() if item.moment else math.inf, item.title


def _coming(entry, ctx, last):
    future = entry.moment > ctx.cutoff if entry.moment else entry.day >= ctx.day
    return future and entry.day <= last and (entry.official or entry.importance != "low")


def _event(item, ctx):
    return {"title": item.title, "date": item.day.isoformat(),
            "asof": item.moment.isoformat() if item.moment else None, "impact": None,
            "verified": item.moment is not None, "source_ids": [ctx.cite(d, weak=True) for d in item.documents],
            "zone": item.zone, "importance": item.importance}


def _agenda_item(item, ctx):
    return {"date": item.day.isoformat(), "title": item.title, "when": hour_text(item.moment) if item.moment else "",
            "time_verified": item.moment is not None, "source_ids": [ctx.cite(d, weak=True) for d in item.documents],
            "zone": item.zone, "importance": item.importance}


def dates(found, ctx):
    """(events, agenda): the next three publications by importance then date; the five most important others, by
    date. Fewer than three entries: no event is made up (the caller lists ``events`` as missing)."""
    last = ctx.day + timedelta(days=_conf(ctx, "days", DAYS))
    ranked = sorted(publications([e for e in found if _coming(e, ctx, last)]),
                    key=lambda i: (RANK[i.importance],) + _chronological(i))
    others = ranked[MAX_EVENTS:]
    if len(others) > MAX_AGENDA:
        ctx.info.append(str(len(others) - MAX_AGENDA) + " rendez-vous au-delà des " + str(MAX_AGENDA) + " de l'agenda")
    return ([_event(item, ctx) for item in ranked[:MAX_EVENTS]],
            [_agenda_item(item, ctx) for item in sorted(others[:MAX_AGENDA], key=_chronological)])


# --- archived consensus -----------------------------------------------------------------------

def _older_lines(ctx):
    """[{identity: (document, calendar line)}] of the older bundles, newest first (read once)."""
    if "calendar" not in ctx.cache:
        ctx.cache["calendar"] = []
        for bundle, documents in ctx.older:
            lines = {}
            for raw in bundle.get("calendar") or []:
                when = event_time(raw)
                if is_text(raw.get("title")) and when is not None and raw.get("document") in documents:
                    lines[identity(raw, _zone(raw, ctx)[0], when[0])] = (documents[raw["document"]], raw)
            ctx.cache["calendar"].append(lines)
    return ctx.cache["calendar"]


def _versions(entry, ctx):
    """[(document, calendar line)] of the same event, the newest reading first: this bundle, then the older ones."""
    yield entry.document, entry.raw
    for lines in _older_lines(ctx):
        if entry.identity in lines:
            yield lines[entry.identity]


def consensus(entry, moment, ctx, weak=False):
    """Expected figure of the newest reading archived before ``moment``, with its source and reading time, or None."""
    for document, raw in _versions(entry, ctx):
        if is_finite(raw.get("expected")) and parse_time(document["retrieved_at"]) < moment:
            return {"value": raw["expected"], "source_id": ctx.cite(document, weak=weak),
                    "asof": document["retrieved_at"]}
    return None


# --- releases with figures --------------------------------------------------------------------

def _decimals(entry, unit):
    """Displayed decimals: given, else those of the figures (one at least for a percentage or an index)."""
    given = entry.raw.get("decimals")
    if isinstance(given, int) and not isinstance(given, bool) and 0 <= given <= MAX_DECIMALS:
        return given
    figures = [entry.raw[key] for key in _FIGURES if is_finite(entry.raw.get(key))]
    used = [-Decimal(str(f)).normalize().as_tuple().exponent for f in figures]
    return min(MAX_DECIMALS, max([1 if unit in ("%", "pts") else 0] + used))


def _unit(entry):
    return next((u.strip() for u in (entry.raw.get("unit"), (entry.rule or {}).get("unit")) if is_text(u)), None)


def _status(entry, ctx, last):
    """published, upcoming or None (no time, out of the window, nothing to show)."""
    if entry.moment is None:
        return None
    if ctx.period_start < entry.moment <= ctx.cutoff:
        return "published" if is_finite(entry.raw.get("actual")) else None
    known = any(is_finite(entry.raw.get(key)) for key in ("expected", "previous"))
    return "upcoming" if entry.moment > ctx.cutoff and entry.day <= last and known else None


def _release(entry, status, ctx):
    raw, published, unit = entry.raw, status == "published", _unit(entry)
    moment = entry.moment.isoformat()
    previous = raw.get("previous") if is_finite(raw.get("previous")) else None
    revised = raw.get("revised") if is_finite(raw.get("revised")) and raw["revised"] != previous else None
    source = ctx.cite(entry.document, moment, "exact") if published else ctx.cite(entry.document, weak=True)
    out = {"id": entry.identity, "indicator": entry.label, "zone": entry.zone, "period": _period(raw), "status": status,
           "released_at": moment if published else None, "scheduled_at": None if published else moment,
           "source_id": source, "unit": unit, "decimals": _decimals(entry, unit),
           "actual": raw["actual"] if published else None, "previous": previous, "revised_previous": revised,
           "consensus": consensus(entry, entry.moment, ctx, weak=not published), "importance": entry.importance,
           "collector": raw.get("collector")}
    return out | {key: entry.rule[key] for key in _COPIED if entry.rule and key in entry.rule}


def _twin(entry, official):
    """Official release of the same statistic on the same day (one day apart at most), or None."""
    statistic = (entry.rule or {}).get("statistic")
    for name, release in official:
        day = parse_time(release["released_at"]).astimezone(PARIS).date()
        if statistic and name == statistic and abs((day - entry.day).days) <= 1:
            return release
    return None


def _complete(release, entry, ctx):
    """Consensus of the aggregator for an official release; its realised value is only compared."""
    if entry.moment is not None and release["consensus"] is None:
        moment = min(entry.moment, parse_time(release["released_at"]))
        release["consensus"] = consensus(entry, moment, ctx)
    actual = entry.raw.get("actual")
    if is_finite(actual) and actual != release["actual"]:
        d = release["decimals"] if isinstance(release["decimals"], int) else 1
        ctx.info.append(release["indicator"] + " : " + number(release["actual"], d) + " retenu (source officielle), "
                        + number(actual, d) + " chez l'agrégateur")


def _sort_key(release):
    if release["status"] == "published":
        return 0, -parse_time(release["released_at"]).timestamp()
    return 1, parse_time(release["scheduled_at"]).timestamp()


def _unique(found):
    """Same releases with distinct ids."""
    seen = set()
    for release in found:
        base, n = release["id"], 2
        while release["id"] in seen:
            release["id"], n = base + "-" + str(n), n + 1
        seen.add(release["id"])
    return found


def releases(official, found, ctx):
    """Releases of the edition: official statistics ([(id, release)]) completed by the aggregator, then its own
    published and upcoming figures. Newest first, then the next ones; at most ``max_releases``."""
    out, seen = [release for _name, release in official], set()
    last = next_business_day(ctx.day, _conf(ctx, "upcoming_business_days", UPCOMING_DAYS))
    for entry in found:
        status = None if entry.official else _status(entry, ctx, last)
        twin = None if entry.official else _twin(entry, official)
        if twin is not None:
            _complete(twin, entry, ctx)
        elif status and entry.importance != "low" and entry.identity not in seen:
            seen.add(entry.identity)
            if entry.zone and _unit(entry):
                out.append(_release(entry, status, ctx))
            else:
                ctx.reject("publications écartées", "zone ou unité absente", entry.title)
    limit = _conf(ctx, "max_releases", MAX_RELEASES)
    kept = sorted(out, key=_sort_key)[:limit] if len(out) <= limit else _most_important(out, limit)
    if len(out) > limit:
        ctx.info.append(str(len(out) - limit) + " publications au-delà des " + str(limit) + " affichées")
    return _unique(kept)


def _most_important(found, limit):
    """The published ones first, then by importance and time; shown in the usual order."""
    ranked = sorted(found, key=lambda r: (_sort_key(r)[0], RANK[r["importance"]], _sort_key(r)[1]))
    return sorted(ranked[:limit], key=_sort_key)
