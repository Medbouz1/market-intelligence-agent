"""Economic calendar of a bundle -> events, agenda and releases with figures (0.4). No AI, nothing made up.

The official calendars give dates; an aggregator gives dates, Paris times and figures (``actual``,
``expected``, ``previous``, ``revised``). Labels, importance and units are those a line carries, else those of
``[normalize.calendar] rules``, else those of the aggregator's table (``[yahoo.calendar] indicators``). Rules:
- a time is marked verified only when the source gives it; a release needs one;
- the period is [its start, cutoff): a figure due at the cutoff is to come, and published in the next edition;
- the official statistic wins over the aggregator for the realised value;
- a consensus counts only when it was archived before the release: the newest bundle read before it, this one
  (read two hours after the cutoff at most) or an older one (read before the cutoff), with its reading time.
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
from .macro import IMPORTANCE, MAX_DECIMALS, last_reading
from .normalize_base import ISO_DAY, find_document, is_finite, is_text, next_business_day, option, statistic_tables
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
_MEASURE = re.compile(r",? (?:variation|sur un|rythme) .*$")
_AFTER_ID = re.compile(r"[^A-Za-z0-9]")


# --- table of indicators ----------------------------------------------------------------------

@dataclass(frozen=True)
class Table:
    """Rules (titles), indicators of the aggregator, zones by region and statistics by indicator."""
    rules: list
    zones: dict
    statistics: dict                 # indicator or title -> ids of official statistics

    def zone(self, raw):
        """(zone shown, followed or not): by region for an aggregator, else the zone of the calendar."""
        region = raw.get("region")
        if not is_text(region):
            return raw.get("zone"), True
        zone = self.zones.get(region.strip()) or self.zones.get(region.strip().upper())
        return zone, zone is not None

    def rule(self, raw, zone):
        """(rank, rule) of a line: the indicator its ``event_id`` names, else the first title that matches."""
        named = [(n, r) for n, r in enumerate(self.rules) if r.get("id") and _names(raw.get("event_id"), r["id"])]
        if named:
            return max(named, key=lambda pair: len(pair[1]["id"]))
        return next(((n, r) for n, r in enumerate(self.rules)
                     if r.get("zone") in (None, zone) and matches(r, raw["title"])), (len(self.rules), {}))

    def official(self, raw, rule):
        """Ids of the official statistics a line publishes."""
        given = rule.get("statistic") or []
        found = {given} if isinstance(given, str) else set(given)
        for key in (rule.get("id"), clean(raw["title"])):
            found |= self.statistics.get(key, set())
        return frozenset(found)


def _conf(ctx, key, default):
    return option(ctx.cfg, "calendar", {}).get(key, default)


def _names(event_id, ident):
    """True when an event id is an indicator, or begins with it (« US-CPI-YOY|2026-11 »)."""
    if not is_text(event_id) or not event_id.startswith(ident):
        return False
    rest = event_id[len(ident):]
    return rest == "" or (_AFTER_ID.match(rest) is not None and not re.match(r"-[A-Z]", rest))


def clean(title):
    """Title without the marks an aggregator adds (« CPI YY, NSA * »)."""
    return " ".join(title.split()).rstrip("* ")


def matches(rule, title):
    return bool(rule.get("match")) and re.search(rule["match"], clean(title), re.IGNORECASE) is not None


def _checked(rule):
    try:
        re.compile(rule["match"])
        valid = rule.get("importance") in IMPORTANCE | {None}
    except (KeyError, TypeError, re.error):
        valid = False
    if not valid:
        raise ValueError("Configuration invalide : [normalize.calendar] rules : " + repr(rule))
    return rule


def _indicators(conf, zones):
    """Rules of the aggregator's table: [id, region, name (whole expression), label, unit, decimals, importance]."""
    out = []
    for entry in conf.get("indicators", []):
        ident, region, name, label, unit, decimals, importance = entry
        out.append({"id": ident, "zone": zones.get(region), "match": "^(?:" + name + ")$", "label": label,
                    "unit": unit, "decimals": decimals, "importance": importance})
    return out


def table(ctx):
    """Table of the configuration: ``[normalize.calendar]`` first, then ``[yahoo.calendar]``."""
    aggregator = ctx.cfg.get("yahoo", {}).get("calendar", {})
    zones = aggregator.get("zones", {}) | _conf(ctx, "zones", {})
    statistics = {}
    for ident, names in _conf(ctx, "statistics", {}).items():
        for name in names:
            statistics.setdefault(name, set()).add(ident)
    for ident, entry in statistic_tables(ctx.cfg).items():
        for title in entry.get("releases", []):
            statistics.setdefault(clean(title), set()).add(ident)
    rules = [_checked(rule) for rule in _conf(ctx, "rules", []) + _indicators(aggregator, zones)]
    return Table(rules, zones, statistics)


# --- reading -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    """One calendar line: its date, its verified Paris time when the source gives one, its place in the table."""
    raw: dict
    document: dict
    title: str
    zone: str | None
    rule: dict
    order: int                       # position of the rule in the table
    statistics: frozenset            # official statistics it publishes
    day: date
    moment: datetime | None

    @property
    def official(self):
        """A calendar of dates (institution), not the line of an aggregator (region, figures)."""
        return (self.document.get("kind") in ("official", "calendar")
                and not any(key in self.raw for key in _AGGREGATOR_KEYS))

    @property
    def importance(self):
        levels = (self.rule.get("importance") if "id" not in self.rule else None, self.raw.get("importance"),
                  self.rule.get("importance"))
        return next((level for level in levels if level in IMPORTANCE), "low")

    @property
    def label(self):
        """French label: the one the line carries, else that of the table, else the title."""
        return next((t.strip() for t in (self.raw.get("label"), self.rule.get("label")) if is_text(t)), self.title)

    @property
    def labelled(self):
        return is_text(self.raw.get("label")) or is_text(self.rule.get("label"))

    @property
    def identity(self):
        return identity(self.raw, self.zone, self.day)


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
    """What names one event in every bundle: its ``event_id`` and its day (the oldest bundles have an id without it),
    else zone, title, period and day."""
    if is_text(raw.get("event_id")):
        ident, day = raw["event_id"].strip(), day.isoformat()
        return ident if ident.endswith(day) else ident + "|" + day
    return "|".join((zone or "", clean(raw["title"]).casefold(), _period(raw), day.isoformat()))


def _period(raw):
    return next((raw[key].strip() for key in ("period", "for") if is_text(raw.get(key))), UNKNOWN_PERIOD)


def _entry(raw, document, when, zone, rows):
    order, rule = rows.rule(raw, zone)
    return Entry(raw, document, clean(raw["title"]), zone, rule, order, rows.official(raw, rule), *when)


def entries(bundle, ctx):
    """Calendar lines of a bundle that can be read; the others are counted in the stage note."""
    rows, out, foreign = table(ctx), [], 0
    for raw in bundle.get("calendar") or []:
        title, when = raw.get("title"), event_time(raw)
        if not is_text(title) or when is None or find_advice(title) or find_advice(raw.get("label") or ""):
            ctx.reject("rendez-vous écartés", "titre, date ou formulation", title)
            continue
        zone, followed = rows.zone(raw)
        if not followed:
            foreign += 1
            continue
        document = find_document(raw.get("document"), ctx, "Calendrier « " + title + " »")
        out.append(_entry(raw, document, when, zone, rows))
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


def _tags(entry):
    """What tells that two lines are the same publication: an official statistic, a rule, an event, a title."""
    tags = {("statistic", s) for s in entry.statistics} | {("event", entry.identity), ("title", entry.title.casefold())}
    return tags | ({("rule", entry.order)} if entry.rule else set())


def _same(found):
    """Groups of lines that are the same publication (linked by a tag, whatever the order)."""
    groups = []
    for entry in found:
        tags, members, others = _tags(entry), [entry], []
        for known, linked in groups:
            if known & tags:
                tags, members = tags | known, linked + members
            else:
                others.append((known, linked))
        groups = others + [(tags, members)]
    return [members for _tags_of, members in groups]


def _short(label):
    """Label of an agenda line, without its measure: « Inflation (CPI), variation annuelle » -> « Inflation (CPI) »."""
    return _MEASURE.sub("", label)


def _lower_first(label):
    """« Emploi non agricole » -> « emploi non agricole » ; « PIB » and « ISM » keep their capitals."""
    return label[0].lower() + label[1:] if label[1:2].islower() else label


def _name(members):
    """(label of one publication, shown after its zone or not): the official calendar's, else the best aggregator's."""
    best = min(members, key=lambda e: (not e.official, RANK[e.importance], e.order, e.title))
    labelled = next((e for e in sorted(members, key=lambda e: (not e.official, RANK[e.importance], e.order))
                     if e.labelled), None)
    if labelled is not None:
        return _lower_first(_short(labelled.label)) if labelled.zone else _short(labelled.label), True
    return best.title, not best.official


def _publication(events, moment):
    """One line of the agenda from the publications of one time: the most important ones name it."""
    importance = min((e.importance for members in events for e in members), key=RANK.get)
    leaders = [m for m in events if any(e.importance == importance for e in m)]
    names = dict(_name(m) for m in sorted(leaders, key=lambda m: min(e.order for e in m)))
    first, zone = leaders[0][0], leaders[0][0].zone
    documents = {e.document["sha256"]: e.document for members in leaders for e in members}
    title = " ; ".join(list(names)[:MAX_LABELS])
    return Publication(zone + " : " + title if zone and any(names.values()) else title, zone, importance,
                       moment.date() if moment else first.day, moment, list(documents.values()))


def publications(found):
    """Lines of the agenda: the same event in two calendars is one line, with the time one of them gives; so are
    the figures published together (same zone, same time)."""
    days = {}
    for entry in found:
        days.setdefault((entry.zone, entry.day), []).append(entry)
    lines = {}
    for (zone, day), members in days.items():
        for n, group in enumerate(_same(members)):
            timed = [e.moment for e in sorted(group, key=lambda e: not e.official) if e.moment]
            moment = timed[0] if timed else None
            lines.setdefault((zone, moment) if moment else (zone, day, n), ([], moment))[0].append(group)
    return [_publication(groups, moment) for groups, moment in lines.values()]


def _chronological(item):
    return item.day, item.moment.timestamp() if item.moment else math.inf, item.title


def _coming(entry, ctx, last):
    future = entry.moment >= ctx.cutoff if entry.moment else entry.day >= ctx.day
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
        ctx.cache["calendar"], rows = [], table(ctx)
        for bundle, documents in ctx.older:
            lines = {}
            for raw in bundle.get("calendar") or []:
                when = event_time(raw)
                if is_text(raw.get("title")) and when is not None and raw.get("document") in documents:
                    lines[identity(raw, rows.zone(raw)[0], when[0])] = (documents[raw["document"]], raw)
            ctx.cache["calendar"].append(lines)
    return ctx.cache["calendar"]


def _versions(entry, ctx):
    """[(document, calendar line, latest reading accepted)] of the same event, the newest reading first: this bundle,
    then the older ones."""
    yield entry.document, entry.raw, last_reading(ctx.cutoff)
    for lines in _older_lines(ctx):
        if entry.identity in lines:
            yield *lines[entry.identity], ctx.cutoff


def consensus(entry, moment, ctx, weak=False):
    """Expected figure of the newest reading archived before ``moment``, with its source and reading time, or None."""
    for document, raw, limit in _versions(entry, ctx):
        read = parse_time(document["retrieved_at"])
        if is_finite(raw.get("expected")) and read < moment and read <= limit:
            return {"value": raw["expected"], "source_id": ctx.cite(document, weak=weak),
                    "asof": document["retrieved_at"]}
    return None


# --- releases with figures --------------------------------------------------------------------

def _decimals(entry, unit):
    """Displayed decimals: given, else those of the figures (one at least for a percentage or an index)."""
    for given in (entry.raw.get("decimals"), entry.rule.get("decimals")):
        if isinstance(given, int) and not isinstance(given, bool) and 0 <= given <= MAX_DECIMALS:
            return given
    figures = [entry.raw[key] for key in _FIGURES if is_finite(entry.raw.get(key))]
    used = [-Decimal(str(f)).normalize().as_tuple().exponent for f in figures]
    return min(MAX_DECIMALS, max([1 if unit in ("%", "pts") else 0] + used))


def _unit(entry):
    return next((u.strip() for u in (entry.raw.get("unit"), entry.rule.get("unit")) if is_text(u)), None)


def _status(entry, ctx, last):
    """published, upcoming or None (no time, out of the window, nothing to show)."""
    if entry.moment is None:
        return None
    if ctx.period_start <= entry.moment < ctx.cutoff:
        return "published" if is_finite(entry.raw.get("actual")) else None
    known = any(is_finite(entry.raw.get(key)) for key in ("expected", "previous"))
    return "upcoming" if entry.moment >= ctx.cutoff and entry.day <= last and known else None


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
    return out | {key: entry.rule[key] for key in _COPIED if key in entry.rule}


def _twin(entry, official):
    """Official release of the same statistic on the same day (one day apart at most), or None."""
    for name, release in official:
        day = parse_time(release["released_at"]).astimezone(PARIS).date()
        if name in entry.statistics and abs((day - entry.day).days) <= 1:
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
    for entry in (e for e in found if not e.official):
        status, twin = _status(entry, ctx, last), _twin(entry, official)
        if twin is not None:
            _complete(twin, entry, ctx)
        elif status and entry.importance != "low" and entry.identity not in seen:
            seen.add(entry.identity)
            if entry.zone and _unit(entry):
                out.append(_release(entry, status, ctx))
            else:
                ctx.reject("publications écartées", "zone ou unité absente", entry.title)
    limit = _conf(ctx, "max_releases", MAX_RELEASES)
    if len(out) > limit:
        ctx.info.append(str(len(out) - limit) + " publications au-delà des " + str(limit) + " affichées")
        ranked = sorted(out, key=lambda r: (_sort_key(r)[0], RANK[r["importance"]], _sort_key(r)[1]))
        out = ranked[:limit]                        # the published ones first, then by importance and time
    return _unique(sorted(out, key=_sort_key))
