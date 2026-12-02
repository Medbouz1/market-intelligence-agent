"""Shared base of the normalisation: 0.4 configuration, edition context, bundle documents and their sources."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from .engine import parse_time
from .fmt import PARIS
from .provenance import _later, _publication, publication_day
from .schema_v2 import find_advice

BUNDLE_VERSION = "1"
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
CONTRACT_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
IN_SESSION = ("spot", "future_last", "intraday")     # an edition's value of these types is not a daily close
CLOSES_OF = {"intraday": "close"}                    # an index level in session is compared with its closes
_EXAMPLES = 3                                        # details shown for one reason of the stage note


# --- configuration ------------------------------------------------------------------

def edition_config(cfg):
    """Configuration of a 0.4+ edition: the 0.4 instruments (``[instruments.extended_v4]``) join the extended
    universe. Idempotent, the argument is not modified; a key of ``[instruments.extended]`` wins."""
    instruments = cfg.get("instruments", {})
    extended = dict(instruments.get("extended", {}))
    for code, spec in instruments.get("extended_v4", {}).items():
        extended[code] = spec | extended.get(code, {})
    return cfg | {"instruments": instruments | {"extended": extended}}


def option(cfg, key, default):
    return cfg.get("normalize", {}).get(key, default)


def statistic_tables(cfg):
    """{id: configured labels} of the official statistics (``[collect] statistics``: a table by id, or a list
    with ids)."""
    conf = cfg.get("collect", {}).get("statistics", {})
    if isinstance(conf, dict):
        return {ident: entry for ident, entry in conf.items() if isinstance(entry, dict)}
    return {entry["id"]: entry for entry in conf if isinstance(entry, dict) and "id" in entry}


# --- context ----------------------------------------------------------------------------

@dataclass
class Context:
    cfg: dict
    cutoff: datetime
    period_start: datetime
    documents: dict                                  # sha256 -> document
    collectors: list
    history: dict
    store: object = None                             # raw store, to read the archived series
    older: list = field(default_factory=list)        # [(older bundle, {sha256: document})], newest first
    pages: int = 0                                   # documents read by this run
    archived: dict = field(default_factory=dict)     # code -> archived daily series of the bundle
    cited: list = field(default_factory=list)        # sha256 of the documents that found something, in order
    publications: dict = field(default_factory=dict)  # sha256 -> (published_at, precision) of each item, or None
    notes: dict = field(default_factory=dict)        # (what, why) -> what could not be used
    info: list = field(default_factory=list)         # what was left out with nothing wrong with it
    log: list = field(default_factory=list)          # entries added to the collection log (stale)
    rejected: dict = field(default_factory=dict)     # code -> reasons of unused observations
    cache: dict = field(default_factory=dict)        # read once (calendar of the older bundles)

    @property
    def day(self):
        return self.cutoff.astimezone(PARIS).date()

    def cite(self, document, published_at=None, precision=None, weak=False):
        """Source id of a document that founds an item published at ``published_at`` (None when unknown);
        ``weak``: the calendar, whose citation neither dates nor undates the document."""
        sha = document["sha256"]
        self.documents.setdefault(sha, document)     # a document of an older bundle
        if sha not in self.cited:
            self.cited.append(sha)
        if not weak:
            known = (published_at, precision) if published_at and precision in ("exact", "date") else None
            self.publications.setdefault(sha, []).append(known)
        return source_id(document)

    def reject(self, what, why, detail=None):
        """Keep the trace of something that could not be used (note of the normalize stage)."""
        self.notes.setdefault((what, why), []).append(detail)

    def stage_note(self):
        """« communiqués écartés (2) : source non officielle : titre, titre ; … », None without anything to say."""
        parts = []
        for (what, why), details in self.notes.items():
            named = [safe_text(d, 80) for d in details if d]
            text = what + " (" + str(len(details)) + ") : " + why
            if named:
                text += " : " + ", ".join(named[:_EXAMPLES]) + (", …" if len(named) > _EXAMPLES else "")
            parts.append(text)
        return " ; ".join(parts + self.info) or None


# --- texts and values ----------------------------------------------------------------------

def is_text(value):
    return isinstance(value, str) and value.strip() != ""


def is_finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def french_date(day):
    """« 08/01/2030 » for a date or an ISO date."""
    return (date.fromisoformat(day) if isinstance(day, str) else day).strftime("%d/%m/%Y")


def safe_text(text, limit=200):
    """Text of a collector, shortened; withheld when its wording would trip the advice guard."""
    text = " ".join(str(text).split())[:limit]
    return "détail retiré (formulation interdite)" if find_advice(text) else text


def business_days(start, end):
    """Weekdays after ``start`` up to ``end`` included (dates or ISO dates)."""
    start, end = (date.fromisoformat(d) if isinstance(d, str) else d for d in (start, end))
    return sum(1 for n in range((end - start).days) if (end - timedelta(days=n)).weekday() < 5)


def next_business_day(day, count=1):
    """The ``count``-th weekday after ``day`` (public holidays are not known)."""
    for _ in range(count):
        day += timedelta(days=1)
        while day.weekday() >= 5:
            day += timedelta(days=1)
    return day


def month_of(contract):
    """Contract month « AAAA-MM » of an observation or a series, or None."""
    month = contract.get("month") if isinstance(contract, dict) else None
    return month if isinstance(month, str) and CONTRACT_MONTH.fullmatch(month) else None


# --- documents and sources -------------------------------------------------------------------

def source_id(document):
    """``<source_id>-<8 hex>``: one snapshot source per document."""
    return document["source_id"] + "-" + document["sha256"][:8]


def source_entry(document):
    """Snapshot source of a bundle document (read verbatim by the code)."""
    publisher = document.get("publisher") or document.get("origin")
    title = document.get("title") or document["source_id"]
    if " - " not in title and publisher:
        title = publisher + " - " + title
    published = document.get("published_at") or None
    precision = document.get("published_precision") or ("exact" if published else "unknown")
    return {"id": source_id(document), "kind": document.get("kind"), "title": title, "url": document["url"],
            "origin": document.get("origin") or publisher, "published_at": published,
            "published_precision": precision, "retrieved_at": document["retrieved_at"],
            "read_mode": "verbatim", "document": document["sha256"]}


def published_late(document, cutoff):
    published, precision = _publication(source_entry(document))
    return published is not None and _later(published, precision, cutoff)


def vintage_key(vintage):
    """Sortable text of a vintage: UTC time for an ISO time, the text itself for a date, '' when absent."""
    try:
        return parse_time(vintage).astimezone(timezone.utc).isoformat()
    except ValueError:
        return vintage if isinstance(vintage, str) else ""


def item_late(item, cutoff):
    """Why a collected item was not known at the cutoff, whatever its document says, or None."""
    if item.get("after_cutoff") is True:
        return "publiée après l'heure d'arrêt"
    if item.get("published_at") and item.get("published_precision") in ("exact", "date"):
        published, precision = _publication(item)
        if _later(published, precision, cutoff):
            return "publiée après l'heure d'arrêt"
    return "millésime postérieur à l'heure d'arrêt" if _vintage_late(item.get("vintage"), cutoff) else None


def _vintage_late(vintage, cutoff):
    if isinstance(vintage, str) and ISO_DAY.fullmatch(vintage):
        return vintage > cutoff.astimezone(PARIS).date().isoformat()
    try:
        return parse_time(vintage) > cutoff
    except ValueError:
        return False


def find_document(sha, ctx, where):
    if sha not in ctx.documents:
        raise ValueError(where + " : document inconnu (" + str(sha) + ")")
    return ctx.documents[sha]


def _latest(publications):
    """Latest (published_at, precision) of the items a document founds; None when one of them is unknown."""
    if not publications or None in publications:
        return None
    return max(publications, key=lambda p: (publication_day(p[0]), p[1] == "date", vintage_key(p[0])))


def cited_sources(ctx):
    """One source per cited document; an undated document takes the publication of the latest item it founds."""
    out, ids = [], set()
    for sha in ctx.cited:
        entry = source_entry(ctx.documents[sha])
        latest = _latest(ctx.publications.get(sha))
        if entry["published_precision"] == "unknown" and latest:
            entry["published_at"], entry["published_precision"] = latest
        if entry["id"] in ids:
            raise ValueError("Deux documents ont le même identifiant de source : " + entry["id"])
        ids.add(entry["id"])
        out.append(entry)
    return out


# --- building the context ----------------------------------------------------------------------

def _previous_business_morning(cutoff):
    day = cutoff.astimezone(PARIS).date() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return datetime(day.year, day.month, day.day, 8, tzinfo=PARIS)


def _older(bundles, cutoff):
    """[(bundle, its documents)] of the bundles of earlier editions, newest first; any other is left out, so
    that nothing collected after the cutoff can be read."""
    out = []
    for bundle in bundles or ():
        if bundle.get("bundle_version") == BUNDLE_VERSION and parse_time(bundle["edition"]["asof"]) < cutoff:
            out.append((bundle, {doc["sha256"]: doc for doc in bundle.get("documents") or []}))
    return sorted(out, key=lambda pair: parse_time(pair[0]["edition"]["asof"]), reverse=True)


def build_context(bundle, cfg, history=None, period_start=None, store=None, previous_bundles=()):
    if bundle.get("bundle_version") != BUNDLE_VERSION:
        raise ValueError("Version de bundle inconnue : " + repr(bundle.get("bundle_version")))
    edition = bundle["edition"]
    if edition.get("timezone") != "Europe/Paris":
        raise ValueError("Bundle : fuseau de référence Europe/Paris obligatoire")
    cutoff = parse_time(edition["asof"])
    if period_start is None:
        period_start = _previous_business_morning(cutoff)
    elif not isinstance(period_start, datetime):
        period_start = parse_time(period_start)
    if period_start >= cutoff:
        raise ValueError("Début de période postérieur à l'heure d'arrêt : " + str(period_start))
    documents = {doc["sha256"]: doc for doc in bundle.get("documents") or []}
    return Context(edition_config(cfg), cutoff, period_start, documents, bundle.get("collectors") or [],
                   history or {}, store=store, older=_older(previous_bundles, cutoff), pages=len(documents))
