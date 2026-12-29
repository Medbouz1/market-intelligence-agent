"""What another application may read of the newsletter: one small file, ``newsletter.json``, beside the delivered editions.

Texts are those of the report, already formatted. Nothing in it is a position, an account or an instruction, and a reader
never has to know the schema of the snapshots (docs/ALPHA_LAB_INTEGRATION.md, contract of the fields).
"""
from __future__ import annotations

import hashlib
import re

from .alerts import frozen
from .fmt import hour_text, to_paris
from .runstate import read_json, strict, write_json
from .view import _links as source_links, build_view

VERSION = "mi-newsletter-1"
FILE = "newsletter.json"
KEPT = 60                                   # editions listed, newest first
_TILE = ("code", "label", "value_text", "unit", "change_text", "direction", "status_text", "observed_text", "data_class", "confidence")
_SCENARIO = ("key", "label", "hypothesis", "triggers", "impacts", "invalidation", "probability_text")
_AGENDA = ("date", "day", "hour", "title", "detail", "consensus", "previous", "key")
_RELEASE = ("label", "zone", "period_text", "unit_text", "importance", "actual", "consensus", "previous", "surprise",
            "surprise_direction", "delta")

_IDEA = ("ticker", "name", "sector", "fall", "volume", "reference", "before", "invalid", "results", "reason")
_IDEA_VALUES = ("fall", "volume_ratio", "reference", "before", "invalid")


def _links(block):
    return [{"label": link["org"], "url": link["url"]} for link in (block or {}).get("links") or () if link.get("url")]


def _text(block, *names):
    return None if not block else {name: block.get(name) for name in names} | {"sources": _links(block)}


def _risk(item):
    return {"title": item["title"], "trigger": item["trigger"], "invalidation": item["invalidation"],
            "scenarios": [{name: one.get(name) for name in _SCENARIO} for one in item.get("scenarios") or ()]}


def _release(row, published, sources):
    """A published figure of the PDF table, at its Paris time, with its own sources (the PDF may name them once)."""
    dt = to_paris(published["when"])
    return ({"date": dt.date().isoformat(), "hour": hour_text(dt)} | {k: row.get(k) for k in _RELEASE}
            | {"sources": _links({"links": source_links(published["source_ids"], sources)})})


def _ideas(shown, computed):
    """Trading ideas of a universe: the texts of the PDF, and for each stock its figures as computed."""
    return {"universe": shown["universe"], "title": shown["title"], "lines": [line.replace("**", "") for line in shown["lines"]],
            "new": [{k: row[k] for k in _IDEA} | {"fall": row["fall"]["text"], "values": {k: raw.get(k) for k in _IDEA_VALUES}, "sources": _links(row)}
                    for row, raw in zip(shown["new"], computed["new"])]}


def latest(report, cfg=None):
    """Content of the latest edition, from the same display model as the PDF."""
    v = build_view(report, cfg)
    regime = v.get("regime") or {}
    published = {r["id"]: r for r in (report.get("analytics") or {}).get("releases") or ()}
    sources = {s["id"]: s for s in report["sources"]}
    return {
        "date": report["edition"]["date"], "asof": report["edition"]["asof"], "generated_at": report["generated_at"],
        "title": v["title_date"], "outcome": report["edition"]["production"]["mode"], "synthetic": report["synthetic"],
        "diagnostic": _text(v.get("diagnostic"), "text"),
        "regime": {"label": regime["label"], "rule": regime["rule"], "note": regime["note"]} if regime else None,
        "weather": [{k: w[k] for k in ("name", "direction", "main")} for w in v.get("weather") or ()],
        "markets": [{k: tile.get(k) for k in _TILE} | {"sources": _links({"links": [tile["source"]] if tile.get("source") else []})}
                    for tile in v.get("tiles") or ()],
        "morning": [{k: m[k] for k in ("name", "direction", "main", "detail")} for m in v.get("morning") or ()],
        "key_event": _text(v.get("key_event"), "title", "when", "why", "watch"),
        "watchlist": [{k: w[k] for k in ("name", "direction", "move", "reason")} for w in v.get("watchlist") or ()],
        "highlights": [_text(item, "theme", "text", "category") for item in v.get("summary") or ()],
        "ideas": [_ideas(*pair) for pair in zip(v.get("ideas") or (), (report.get("quant") or {}).get("ideas") or ())],
        "releases": [_release(row, published[row["id"]], sources) for row in v.get("releases") or ()],
        "risks": [_risk(item) for item in v.get("scenarios") or ()],
        "agenda": [{k: row.get(k) for k in _AGENDA} for row in v.get("agenda_rows") or ()],
        "limits": list(v.get("limits") or ()), "alerts": frozen(report, cfg)}


def _files(folder):
    return {path.suffix[1:]: {"path": folder.name + "/" + path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in (folder / ("market_intelligence" + suffix) for suffix in (".pdf", ".md", ".json")) if path.is_file()}


def publish(report, reports, now, cfg=None):
    """Write the file. An older edition made again never replaces the latest one; its line of the list is refreshed."""
    folders = sorted((p for p in reports.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)), reverse=True)
    path, content = reports / FILE, latest(report, cfg)
    if path.is_file() and (old := read_json(path)).get("interface") == VERSION and old["latest"]["date"] > content["date"]:
        content = old["latest"]
    write_json(path, strict({"interface": VERSION, "written_at": now.isoformat(timespec="seconds"), "research_only": True,
                             "latest": content, "editions": [{"date": p.name, "files": _files(p)} for p in folders[:KEPT]]}))
