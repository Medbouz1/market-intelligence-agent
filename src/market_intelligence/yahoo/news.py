"""Press titles relayed by Yahoo: leads for the research, never facts (the document is an aggregator's).

A title counts when it was published, and last changed, before the cutoff. Pages updated « live » are left out:
their title changes after their publication.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from . import documents
from .client import YahooError
from .documents import quote_url, stamp

COLLECTOR = "yahoo"
_COLUMNS = ("publie", "editeur", "langue", "adresse", "titre")


@dataclass
class Outcome:
    """What the stage gives to the bundle."""
    headlines: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def _usable(row, conf, asof):
    """True for a dated title of a wanted provider, known at the cutoff and recent."""
    if not row["title"] or row["published_at"] is None or not str(row["url"] or "").startswith("https://"):
        return False
    if conf["providers"] and row["provider"] not in conf["providers"]:
        return False
    if not row["provider"] or any(part in row["url"] for part in conf["exclude_urls"]) or ";" in row["url"]:
        return False
    oldest = asof - timedelta(hours=conf["max_age_hours"])
    return oldest <= row["published_at"] and max(row["published_at"], row["updated_at"]) <= asof


def _entry(row, lang):
    return {"kind": "lead", "title": " ".join(row["title"].split()), "publisher": documents.field(row["provider"]),
            "published_at": stamp(row["published_at"]), "published_precision": "exact", "url": row["url"], "lang": lang,
            "collector": COLLECTOR}


def _archive(found, archive, asof, now):
    """Document of the titles, and the entries with their proof."""
    cells = [[e["published_at"], e["publisher"], e["lang"], e["url"], e["title"]] for e, _at in found]
    text, lines = documents.table("titres de presse", {"consulte": stamp(now), "arret": stamp(asof)}, _COLUMNS, cells,
                                  free_last=True)
    sha = archive.put(text, url=quote_url("^GSPC", "news"), title="titres de presse", retrieved_at=now,
                      published_at=max(at for _e, at in found))
    return [entry | {"document": sha, "extract": line} for (entry, _at), line in zip(found, lines)]


def collect(cfg, client, archive, asof, now):
    """Outcome of the news stage; a failing ticker never stops the others."""
    conf, out, kept = cfg["yahoo"]["news"], Outcome(), {}
    answers = client.map(lambda ticker: client.news(ticker, conf["count"]), conf["tickers"])
    for ticker, rows in zip(conf["tickers"], answers):
        if isinstance(rows, YahooError):
            out.errors.append("titres de presse " + ticker + " : " + str(rows))
            continue
        for row in rows:
            if _usable(row, conf, asof):
                kept.setdefault(row["url"], row)
    newest = sorted(kept.values(), key=lambda r: r["published_at"], reverse=True)[:conf["max_items"]]
    if newest:
        out.headlines = _archive([(_entry(row, conf["lang"]), row["published_at"]) for row in newest], archive, asof, now())
    return out
