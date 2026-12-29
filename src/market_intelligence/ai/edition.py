"""The two AI stages of an edition: ``extract`` (③, facts) and ``write`` (⑥, written blocks).

Both return copies: the snapshot given is never changed. A refused element is removed and logged, its block is
listed in ``missing`` with its REASONS value. With a session provider the result may hold ``pending``: an order has
been written, ``orders/INDEX.md`` says what to do, and the run stops until the answer exists. Without engine,
everything returns cleanly with the reason « ai_disabled ».
"""
from __future__ import annotations

import copy
import json

from ..collect.fetch import fetch
from ..engine import SCHEMA_VERSIONS, at_least, parse_time
from ..fmt import edition_day
from ..provenance import _refs
from ..schema_v4 import missing_entries, present, settle_categories
from . import agent, extraction, research
from . import documents as docs
from .blocks import ORDER as WRITTEN
from .dossier import build_dossier, edition_words
from .facts import numbered
from .finalcheck import drop_refused
from .leads import oldest_title
from .researchview import official_leads, research_view
from .router import AI_DISABLED, GROUNDING, INPUT_MISSING, UNAVAILABLE, Check
from .taskdefs import dossier_part, load_task
from .writing import Writer

SCHEMA_AI = "0.5"                                          # first version that allows ``edition.production.ai``
ONLY_DATA = ("morning",)                                   # written block that no task fills: values of the dossier only
MAX_EVENTS, MAX_AGENDA = 3, 5


# --- snapshot helpers --------------------------------------------------------------------------

def _mark_ai(snapshot, engine):
    """``edition.production.ai`` of the calls made so far, and the schema version that allows it."""
    block = engine.production()
    if block is None:
        return
    snapshot["edition"].setdefault("production", {})["ai"] = block
    version = snapshot.get("schema_version")
    if version in SCHEMA_VERSIONS and not at_least(version, SCHEMA_AI):
        snapshot["schema_version"] = SCHEMA_AI


def _merge(missing):
    """One entry per (block, reason), items merged; an entry without items (the whole block) wins."""
    out = {}
    for entry in missing:
        key = (entry["block"], entry["reason"])
        if key not in out:
            out[key] = copy.deepcopy(entry)
        elif not entry.get("items"):
            out[key].pop("items", None)
        elif out[key].get("items"):
            out[key]["items"] = list(dict.fromkeys(out[key]["items"] + entry["items"]))
    return list(out.values())


def _add_sources(snapshot, sources):
    known = {item["id"] for item in snapshot.setdefault("sources", [])}
    snapshot["sources"] += [source for source in sources if source["id"] not in known]


def _listed(snapshot, block):
    return any(entry.get("block") == block for entry in missing_entries(snapshot))


def _unlist(snapshot, block):
    """A block completed here is no longer missing."""
    production = snapshot["edition"].get("production") or {}
    if production.get("missing"):
        production["missing"] = [entry for entry in production["missing"] if entry.get("block") != block]


def _extraction_mark(result):
    return {"call_id": result.call_id, "task": result.task, "task_version": result.task_version}


# --- research: by a session that browses, or by a model that chooses what the code opens ---------------

def _research_values(snapshot, cfg):
    conf = research.settings(cfg)
    words = edition_words(snapshot["edition"])
    return {"edition_date": words["date"], "cutoff": words["arret_des_donnees"], "page_budget": conf["page_budget"],
            "time_budget": conf["time_budget_minutes"], "forbidden_sites": ", ".join(conf["forbidden_hosts"]) or "aucun"}


def _research(snapshot, bundle, report, engine, cfg, leads):
    """(``Research`` or None, pending key, {cause: calls without an answer})."""
    dossier, text = research_view(snapshot, bundle, report, cfg, leads)
    task = load_task("research_press").build([dossier_part(text)], values=_research_values(snapshot, cfg))
    sources = {item["id"]: item for item in snapshot.get("sources") or []}

    def read(result):
        return research.read_answer(result.output, dossier=dossier, sources=sources, cfg=cfg, now=engine.clock(),
                                    cutoff=parse_time(snapshot["edition"]["asof"]), extraction=_extraction_mark(result))
    check = research.ResearchCheck(read)
    outcome = engine.run(task, check)
    return check.best, outcome.pending, {} if check.best or outcome.pending else {outcome.reason: 1}


def _agent(snapshot, bundle, report, store, engine, cfg, leads, search, get):
    """([``Research``], page log, {cause: calls without an answer}) of a model without browser."""
    dossier, text = research_view(snapshot, bundle, report, cfg, leads)
    cutoff = parse_time(snapshot["edition"]["asof"])
    desk = agent.Desk(engine, cfg, dossier=dossier, view=json.loads(text), cutoff=cutoff, oldest=oldest_title(cutoff), search=search, get=get,
                      sources={item["id"]: item for item in snapshot.get("sources") or []})
    return *desk.research((leads or {}).get("titles") or [], official_leads(dossier, bundle)), desk.lost


def _apply_log(snapshot, log, cfg):
    """Pages of the research in the collection log, counted in the research window."""
    collection = snapshot["edition"].get("collection")
    if not isinstance(collection, dict) or not log:
        return
    collection["log"] = list(collection.get("log") or []) + log
    if isinstance(collection.get("pages_opened"), int):
        collection["pages_opened"] += len(log)
    if isinstance(collection.get("budget_pages"), int):
        collection["budget_pages"] += research.settings(cfg)["page_budget"]
    last = max((entry["at"] for entry in log), key=parse_time)
    produced = snapshot["edition"].get("produced_at")
    if collection.get("ended_at") and parse_time(last) > parse_time(collection["ended_at"]) \
            and not (produced and parse_time(produced) < parse_time(last)):
        collection["ended_at"] = last


def _apply_consensus(snapshot, found):
    by_id = {release.get("id"): release for release in snapshot.get("releases") or []}
    for item in found.consensus:
        release = by_id.get(item["release"])
        if release is not None and not release.get("consensus"):
            release["consensus"] = {"value": item["value"], "source_id": item["source_id"], "asof": item["asof"],
                                    "range": item["range"], "extraction": dict(found.mark)}


def _apply_reasons(snapshot, found):
    """Reasons of the movers and of the ideas in the computed block, with their source, printed under the names."""
    known, quant = {item["mover"]: item for item in found.movers}, snapshot.get("quant") or {}
    for group in (quant.get("movers") or []) + (quant.get("ideas") or []):
        for row in (group.get("up") or []) + (group.get("down") or []) + (group.get("new") or []):
            if row.get("ticker") in known:
                row["reason"] = known[row["ticker"]]["reason"]
                row["source_ids"] = [known[row["ticker"]]["source_id"]]


def _apply_research(snapshot, found, store, cfg):
    """Archive, sources, consensus, reasons and resolutions of the research; its facts and reasons."""
    research.archive(found, store, cfg)
    _add_sources(snapshot, found.sources)
    if found.resolutions:
        snapshot["resolutions"] = (snapshot.get("resolutions") or []) + [
            item | {"extraction": dict(found.mark)} for item in found.resolutions]
    _apply_consensus(snapshot, found)
    _apply_reasons(snapshot, found)
    return found.facts + research.mover_facts(found)


# --- extraction by an API provider -------------------------------------------------------------------

def _batches(name, documents, read, engine, cfg):
    """(accepted elements, worst reason or None) of a task run on every batch of documents."""
    accepted, reasons, pending = [], [], None
    for group in docs.batches(documents, cfg):
        proofs = {document.proof.id: document.proof for document in group}
        task = load_task(name).build([docs.part(document) for document in group])
        check = Check(lambda output, result, proofs=proofs: read(output, proofs, _extraction_mark(result)))
        outcome = engine.run(task, check)
        if outcome.pending:
            pending = outcome.pending
            break
        if outcome.result is None:
            reasons.append(outcome.reason)
        else:
            accepted += outcome.verdict.value
            reasons += [GROUNDING] if outcome.verdict.rejections and not outcome.verdict.value else []
    return accepted, (reasons[0] if reasons else None), pending


def _used_sources(elements, documents):
    """Sources of the documents that the kept elements cite."""
    by_id = {document.proof.source["id"]: document.proof.source for document in documents}
    ids = {sid for element in elements for sid in _refs(element)}
    return [by_id[sid] for sid in by_id if sid in ids]


def _place_events(snapshot, found):
    """Complete the three events, then the agenda, with the extracted ones (the calendar of the code first)."""
    known = {(e.get("title"), e.get("date")) for e in (snapshot.get("events") or []) + (snapshot.get("agenda") or [])}
    rank = {"high": 0, "medium": 1, "low": 2}
    new = sorted((e for e in found if (e["title"], e["date"]) not in known),
                 key=lambda e: (rank.get(e["importance"], 3), e["date"], e["title"]))
    events = list(snapshot.get("events") or [])
    if len(events) + len(new) >= MAX_EVENTS > len(events):
        taken, new = new[:MAX_EVENTS - len(events)], new[MAX_EVENTS - len(events):]
        snapshot["events"] = events + taken
    agenda = list(snapshot.get("agenda") or [])
    for event in new[:max(0, MAX_AGENDA - len(agenda))]:
        hour = event["asof"][11:16].replace(":", "h") if event["asof"] else ""
        agenda.append({"date": event["date"], "title": event["title"], "when": hour, "time_verified": event["verified"],
                       "source_ids": event["source_ids"], "zone": event["zone"], "importance": event["importance"],
                       "extraction": event["extraction"]})
    if agenda:
        snapshot["agenda"] = agenda


def _api_facts(snapshot, documents, engine, cfg):
    sources = {item["id"]: item for item in snapshot.get("sources") or []}

    def read(output, proofs, mark):
        return extraction.read_facts(output, proofs, sources, cfg, mark)
    return _batches("extract_facts", documents, read, engine, cfg)


def _api_events(snapshot, documents, engine, cfg):
    day, limit = edition_day(snapshot["edition"]["asof"]), docs.settings(cfg)["max_event_days"]

    def read(output, proofs, mark):
        return extraction.read_events(output, proofs, day, cfg, mark, limit)
    return _batches("extract_events", documents, read, engine, cfg)


def _api_releases(snapshot, documents, engine, cfg):
    sources = {item["id"]: item for item in snapshot.get("sources") or []}
    cutoff, known = parse_time(snapshot["edition"]["asof"]), list(snapshot.get("releases") or [])

    def read(output, proofs, mark):
        return extraction.read_releases(output, proofs, known, sources, cutoff, cfg, mark)
    return _batches("extract_releases", documents, read, engine, cfg)


def _extract_api(snapshot, bundle, store, engine, cfg):
    """(facts, missing, pending) of the extraction tasks that a provider can run."""
    if not any(engine.available(name) for name in ("extract_facts", "extract_events", "extract_releases")):
        return [], [], None
    documents, notes = docs.select_documents(bundle or {}, store, parse_time(snapshot["edition"]["asof"]), cfg)
    for note in notes + [d.title[:80] + " : document coupé" for d in documents if d.cut]:
        engine.journal.event_once("document", detail=note)
    facts, missing, reason = [], [], None
    if not documents:
        return [], [], None
    if engine.available("extract_facts"):
        facts, reason, pending = _api_facts(snapshot, documents, engine, cfg)
        if pending:
            return [], [], pending
    if engine.available("extract_events") and len(snapshot.get("events") or []) < MAX_EVENTS:
        events, reason, pending = _api_events(snapshot, documents, engine, cfg)
        if pending:
            return [], [], pending
        _place_events(snapshot, events)
        _add_sources(snapshot, _used_sources(snapshot.get("events") or [], documents)
                     + _used_sources(snapshot.get("agenda") or [], documents))
        if len(snapshot.get("events") or []) == MAX_EVENTS:
            _unlist(snapshot, "events")
        elif reason:
            missing.append({"block": "events", "reason": reason})
    if engine.available("extract_releases"):
        releases, reason, pending = _api_releases(snapshot, documents, engine, cfg)
        if pending:
            return [], [], pending
        snapshot["releases"] = list(snapshot.get("releases") or []) + releases
        _add_sources(snapshot, _used_sources(releases, documents))
        if reason and not snapshot["releases"]:
            missing.append({"block": "releases", "reason": reason})
    _add_sources(snapshot, _used_sources(facts, documents))
    return facts, missing, None


# --- stage 3 -------------------------------------------------------------------------------------------

def _missing_events(snapshot, reason):
    """Entry for a block of events that is neither whole nor already listed as missing."""
    whole = len(snapshot.get("events") or []) == MAX_EVENTS
    return [] if whole or _listed(snapshot, "events") else [{"block": "events", "reason": reason}]


def extract(snapshot, bundle, store, engine, cfg, report=None, leads=None, search=None, get=fetch):
    """Facts and events of the edition: ``{"snapshot", "facts", "missing", "pending", "lost"}``; ``lost``: {cause: calls of
    the research without an answer}.

    ``report``: ``engine.data_report`` when it is already known (the research dossier then holds its analytics).
    ``leads``: {"titles", "closed_sites"}, where the research may look (``ai.leads``). ``search`` and ``get``: search of
    titles and reading of a page, for a model that cannot browse (``ai.agent``)."""
    out = copy.deepcopy(snapshot)
    if engine is None:
        return {"snapshot": out, "facts": [], "missing": _missing_events(out, AI_DISABLED), "pending": []}
    facts, lost = [], {UNAVAILABLE: 1}
    if engine.available("research_press"):
        found, pending, lost = _research(out, bundle, report, engine, cfg, leads)
        if pending:
            return _waiting(snapshot, engine, pending, facts=[])
        if found is not None:
            facts += _apply_research(out, found, store, cfg)
            _apply_log(out, found.log, cfg)
    elif agent.available(engine):
        founds, log, lost = _agent(out, bundle, report, store, engine, cfg, leads, search, get)
        for found in founds:
            facts += _apply_research(out, found, store, cfg)
        _apply_log(out, log, cfg)
    extracted, missing, pending = _extract_api(out, bundle, store, engine, cfg)
    if pending:
        return _waiting(snapshot, engine, pending, facts=[])
    _mark_ai(out, engine)
    engine.publish_index([])
    if not any(entry["block"] == "events" for entry in missing):
        missing += _missing_events(out, INPUT_MISSING)
    return {"snapshot": out, "facts": numbered(facts + extracted), "pending": [], "missing": _merge(missing), "lost": lost}


def _waiting(snapshot, engine, key, **kw):
    """The run stops: nothing of the stage is kept, the index tells the session what to do."""
    engine.publish_index([key])
    return {"snapshot": copy.deepcopy(snapshot), "missing": [], "pending": [key]} | kw


# --- stage 6 ---------------------------------------------------------------------------------------------

def _without_matter(snapshot, dossier):
    """Blocks that the dossier holds nothing for: no task is called for them."""
    out = set()
    if not any(entry.data["index"] is not None for entry in dossier.of("event")):
        out.add("key_event")
    sectoral = any(entry.view.get("secteur") for entry in dossier.of("fact") + dossier.of("quant"))
    if not sectoral:
        out.add("sectors")
    if not any(entry.data["reason"] for entry in dossier.of("mover")) \
            and not (dossier.of("mover") and any(entry.view.get("societe") for entry in dossier.of("fact"))):
        out.add("watchlist")
    if not dossier.of("market") and not dossier.of("ext"):
        out |= {"cross_asset", "cross_signal", "opportunities"}
    return out


def _prune_sources(snapshot, facts):
    """Sources brought by the facts and cited by nothing in the end: they stay in the journal, not in the annexes."""
    brought = {sid for fact in facts for sid in fact["source_ids"]}
    cited = set()
    for key, value in snapshot.items():
        if key not in ("sources", "edition"):
            cited |= set(_refs(value))
    snapshot["sources"] = [s for s in snapshot.get("sources") or [] if s["id"] in cited or s["id"] not in brought]


def _settle(snapshot, engine, cfg):
    """Categories settled by ``schema_v4``, once and for all; every change is in the journal."""
    for note in settle_categories(snapshot, cfg):
        item = note["item"]
        engine.journal.event_once("category", block=note["block"], element=item.get("text") or item.get("title"),
                                  proposed=note["proposed"], category=note["category"], action=note["action"],
                                  detail=note["note"])


def _drop_refused(snapshot, writer, engine, cfg):
    """Entries of ``missing`` for the written blocks that the final check of the run would refuse, taken out here."""
    missing = []
    for block, reason, detail in drop_refused(snapshot, [b for b in writer.wanted if present(snapshot, b)], cfg):
        engine.journal.event_once("final_check", block=block, reason=reason, detail=detail)
        missing += [{"block": block, "reason": reason}] if block else []
    return missing


def _written(snapshot, writer, facts):
    accepted, reasons, removed = writer.result()
    for block, value in accepted.items():
        snapshot[block] = value
    _prune_sources(snapshot, facts)
    missing = [{"block": block, "reason": reason} for block, reason in reasons.items()]
    for block, elements in removed.items():
        missing += [{"block": block, "reason": reason, "items": [element]} for element, reason in elements]
    return missing


def write(snapshot, report, facts, engine, cfg):
    """Written blocks of the edition: ``{"snapshot", "missing", "pending"}``. Blocks already present are kept."""
    out = copy.deepcopy(snapshot)
    wanted = [block for block in WRITTEN if not present(out, block)]
    absent = [{"block": b, "reason": AI_DISABLED if engine is None else INPUT_MISSING} for b in ONLY_DATA
              if not present(out, b) and not _listed(out, b)]
    if engine is None:
        return {"snapshot": out, "missing": [{"block": b, "reason": AI_DISABLED} for b in wanted] + absent, "pending": []}
    dossier = build_dossier(out, report, facts, cfg)
    skipped = set(wanted) if dossier.is_empty() else _without_matter(out, dossier) & set(wanted)
    absent += [{"block": block, "reason": INPUT_MISSING} for block in wanted if block in skipped]
    writer = Writer(out, dossier, engine, cfg, [block for block in wanted if block not in skipped])
    if writer.wanted and engine.available("write_edition"):
        writer.run_order()
    if writer.open_blocks and not writer.pending:
        writer.run_tasks()
    if writer.pending:
        return _waiting(snapshot, engine, writer.pending[0])
    missing = _written(out, writer, facts) + absent
    _mark_ai(out, engine)
    _settle(out, engine, cfg)
    missing = _merge(missing + _drop_refused(out, writer, engine, cfg))
    engine.publish_index([])
    return {"snapshot": out, "missing": missing, "pending": []}
