"""Shared base of the normalisation: 0.4 configuration, edition context, bundle documents and their sources."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .engine import parse_time
from .fmt import PARIS
from .provenance import _later, _publication
from .schema_v2 import find_advice

BUNDLE_VERSION = "1"
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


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


# --- context and documents -------------------------------------------------------------

@dataclass
class Context:
    cfg: dict
    cutoff: datetime
    period_start: datetime
    documents: dict                                  # sha256 -> document
    collectors: list
    history: dict
    cited: list = field(default_factory=list)        # sha256 of the documents that found something, in order
    notes: list = field(default_factory=list)        # what could not be used, and why
    info: list = field(default_factory=list)         # what was left out by a cap (nothing wrong with it)
    log: list = field(default_factory=list)          # entries added to the collection log (stale)
    rejected: dict = field(default_factory=dict)     # code -> reasons of unused observations

    @property
    def day(self):
        return self.cutoff.astimezone(PARIS).date()

    def cite(self, document):
        if document["sha256"] not in self.cited:
            self.cited.append(document["sha256"])
        return source_id(document)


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


def find_document(sha, ctx, where):
    if sha not in ctx.documents:
        raise ValueError(where + " : document inconnu (" + str(sha) + ")")
    return ctx.documents[sha]


def cited_sources(ctx):
    out, ids = [], set()
    for sha in ctx.cited:
        entry = source_entry(ctx.documents[sha])
        if entry["id"] in ids:
            raise ValueError("Deux documents ont le même identifiant de source : " + entry["id"])
        ids.add(entry["id"])
        out.append(entry)
    return out


def _previous_business_morning(cutoff):
    day = cutoff.astimezone(PARIS).date() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return datetime(day.year, day.month, day.day, 8, tzinfo=PARIS)


def build_context(bundle, cfg, history, period_start):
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
                   history or {})
