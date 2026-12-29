"""Prose of a study by the session exchange: research, then writing, with the controls of the newsletter.

A text may only quote the figures of the entries it cites (facts proven by an extract, measures of the report). The
rating is not part of the answer: whatever the session writes, it stays the one the code computed.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import replace
from urllib.parse import urlsplit

from ..ai import agent, leads
from ..ai import research as rs
from ..ai.blocks_base import Context, alternatives_errors, text_errors, unknown_refs, with_alternatives
from ..ai.categories import LABELS, weakest
from ..ai.dossier import Dossier, _facts
from ..ai.entries import Entry
from ..ai.facts import numbered
from ..ai.grounding import add_value, new_grounds, squash
from ..ai.prose import is_attributed, strongest
from ..ai.researchview import lead_view
from ..ai.router import AI_DISABLED, GROUNDING, INVALID, Check, Verdict
from ..ai.taskdefs import _SHARED, _read, dossier_part, load_task
from ..ai.types import AITask
from ..collect.fetch import FetchError, fetch
from ..engine import parse_time
from ..provenance import organisation
from . import filings, tasks, view
from . import texts as t
from .flows import segment

_RATING = re.compile(r"\b(BUY|HOLD|SELL)\b")


# --- dossier ------------------------------------------------------------------------------------------

def measures(report):
    """Sentences of the report that a text may cite: the same ones as printed."""
    shown = view.build(report)
    first = shown["first"]
    out = ["Cours " + first["price"] + " ; fourchette de juste valeur " + first["fair"] + ". " + first["verdict"]]
    out += [name + " : " + state + ". " + text for name, state, text, _decisive in first["lines"]] + first["levels"]
    out += [name + " : " + value for name, value in first["key"]]
    for _title, blocks in shown["sections"][:10]:
        for block in blocks:
            if block[0] == "p":
                out.append(block[1])
            elif block[0] == "bullets":
                out += block[1]
            elif block[0] == "table" and len(block[2]) <= 16:
                out += [" ; ".join(head + " " + cell for head, cell in zip(block[1], row) if cell not in ("", t.DASH))
                        for row in block[2]]
    return [text.replace("**", "") for text in dict.fromkeys(out)]


def build_dossier(report, facts, cfg):
    base = new_grounds(cfg)
    add_value(base, [report["asof"], report["price"]["date"]])
    entries = [Entry("QT" + str(n), "quant", {"ref": "QT" + str(n), "texte": text})
               for n, text in enumerate(measures(report), 1)]
    header = {"societe": report["name"], "titre": report["ticker"], "donnees_arretees_a": t.moment(report["asof"]),
              "activite_selon_yahoo": report["identity"].get("longBusinessSummary")}
    if report.get("income_flow"):
        header["periode_du_graphique"] = t.period(report["income_flow"])
    return Dossier(_facts(facts) + entries, header, base, cfg)


def company_config(report, cfg):
    """Configuration whose official hosts include the site of the company."""
    cfg = copy.deepcopy(cfg)
    host = (urlsplit(report["identity"].get("website") or "").hostname or "").removeprefix("www.")
    if host:
        cfg["ai"].setdefault("session", {}).setdefault("official_hosts", []).append(host)
    return cfg


def _values(report):
    return {"name": report["name"], "ticker": report["ticker"], "cutoff": t.moment(report["asof"])}


# --- research --------------------------------------------------------------------------------------------

def research(report, store, engine, cfg, *, search=None, get=fetch):
    """({"facts", "sources", "log"}, pending key) of the research, by a session that browses or by the agent.

    ``search`` and ``get``: search of titles and reading of a page, for a model that cannot browse (``ai.agent``)."""
    cfg = company_config(report, cfg)
    dossier = build_dossier(report, [], cfg)
    split = [tasks.SEGMENTS.format(period=t.period(report["income_flow"]))] if report.get("income_flow") else []
    shown = dossier.view() | {"priorites": split + list(tasks.QUESTIONS)}
    if engine.available("research_press"):
        found, log, pending = _by_session(report, dossier, shown, engine, cfg)
    elif agent.available(engine):
        (found, log), pending = _by_agent(report, dossier, shown, engine, cfg, search, get), None
    else:
        found, log, pending = [], [], None
    found = [rs.archive(one, store, cfg) for one in found]
    return {"facts": numbered([fact for one in found for fact in one.facts]), "log": log,
            "sources": list({source["id"]: source for one in found for source in one.sources}.values())}, pending


def _by_agent(report, dossier, shown, engine, cfg, search, get):
    """([``Research``], page log) of a model without browser: titles of a quarter, filings of a US company."""
    asof, log, official = parse_time(report["asof"]), [], []
    try:
        official = filings.leads(report["ticker"], asof, get)
    except (FetchError, KeyError, ValueError) as exc:                       # the titles of the press remain
        log = [{"url": filings.TICKERS, "at": engine.clock().isoformat(timespec="seconds"),
                "status": getattr(exc, "status", "failed"), "note": "dépôts de la société non lus : " + str(exc)}]
    titles = leads.of_company(report["name"], report["ticker"], asof, search)
    shown = shown | {"communiques_officiels": list(map(lead_view, official)), "pistes": list(map(lead_view, titles))}
    desk = agent.Desk(engine, cfg, dossier=dossier, text=json.dumps(shown, ensure_ascii=False, indent=1), sources={}, cutoff=asof,
                      oldest=asof - leads.QUARTER, search=search, get=get)
    found, opened = desk.research(titles, official)
    return found, log + opened


def _by_session(report, dossier, shown, engine, cfg):
    """([``Research``], page log, pending key) of a session that opens the pages itself."""
    conf = rs.settings(cfg)
    values = _values(report) | {"page_budget": conf["page_budget"], "time_budget": conf["time_budget_minutes"],
                                "forbidden_sites": ", ".join(conf["forbidden_hosts"]) or "aucun"}
    text = json.dumps(shown, ensure_ascii=False, indent=1)
    task = load_task("research_press").build([dossier_part(text)], values=values)
    task = replace(task, instruction=tasks.RESEARCH_INSTRUCTION.format(
        website=report["identity"].get("website") or "officiel", **values).strip())

    def read(result):
        mark = {"call_id": result.call_id, "task": result.task, "task_version": result.task_version}
        return rs.read_answer(result.output | {"consensus": [], "movers": [], "resolutions": []}, dossier=dossier,
                              sources={}, cfg=cfg, now=engine.clock(), cutoff=parse_time(report["asof"]), extraction=mark)
    check = rs.ResearchCheck(read)
    outcome = engine.run(task, check)
    if outcome.pending or check.best is None:
        return [], [], outcome.pending
    return [check.best], check.best.log, None


# --- writing ------------------------------------------------------------------------------------------------

def _item_problems(item, ctx, block):
    problems = unknown_refs(item["refs"], ctx)
    if problems:
        return problems
    if block == "segments" and segment(squash(item["text"])) is None:
        return [(INVALID, "format attendu : " + tasks.SEGMENT_FORMAT)]
    hypothesis = item["kind"] == "hypothesis"
    problems = text_errors(item["text"], item["refs"], ctx, hypothesis=hypothesis)
    if _RATING.search(item["text"]):
        problems.append((INVALID, "la note est imprimée par le code, elle ne s'écrit pas"))
    if item["kind"] == "interpretation" and not is_attributed(item["text"]):
        problems.append((GROUNDING, "interprétation sans auteur"))
    return problems + (alternatives_errors(item, ctx) if hypothesis else [])


def _printed(item, ctx):
    """Item as the report prints it: text, nature, category of its weakest fact, sources."""
    entries = [ctx.dossier.entries[ref] for ref in item["refs"]]
    category = weakest([entry.category for entry in entries])
    sources = [ctx.sources[sid] for sid in ctx.dossier.sources(item["refs"]) if sid in ctx.sources]
    text = with_alternatives(item["text"], item["alternatives"]) if item["kind"] == "hypothesis" else squash(item["text"])
    return {"kind": item["kind"], "text": text, "category": LABELS.get(category, "Calculé"), "refs": item["refs"],
            "sources": [{"label": organisation(s), "url": s["url"], "date": s["published_at"]} for s in sources]}


class WriteCheck(Check):
    """Keeps, block by block, the best items seen; what is refused is asked again within the provider's repairs."""

    def __init__(self, ctx):
        super().__init__()
        self.ctx, self.kept, self.reasons = ctx, {}, {}

    def control(self, result):
        problems = [block + " : " + error for block, error in result.block_errors.items()]
        for block, items in result.output.items():
            good, bad = [], []
            for number, item in enumerate(items, 1):
                found = _item_problems(item, self.ctx, block)
                if found:
                    bad.append(strongest(found))
                    problems.append(block + ", élément " + str(number) + " : " + " ; ".join(text for _, text in found))
                else:
                    good.append(_printed(item, self.ctx))
            if len(good) >= tasks.BLOCKS[block][0] and len(good) >= len(self.kept.get(block, ())):
                self.kept[block] = good
            elif block not in self.kept:
                self.reasons[block] = bad[0] if bad else INVALID
        return Verdict(not problems, self.kept, GROUNDING if problems else None, tuple(problems))


def write(report, facts, sources, engine, cfg):
    """({"blocks", "missing", "sources", ...}, pending key) of the written parts."""
    if not engine.available("write_edition"):
        return {"blocks": {}, "missing": [{"block": b, "reason": AI_DISABLED} for b in tasks.BLOCKS], "sources": []}, None
    cfg = company_config(report, cfg)
    dossier = build_dossier(report, facts, cfg)
    ctx = Context(dossier, {"edition": {"asof": report["asof"]}}, cfg, {s["id"]: s for s in sources})
    engine.router.routes.setdefault(tasks.NAME, engine.router.routes["write_edition"])
    task = AITask(name=tasks.NAME, version=tasks.VERSION, data_class="public", blocks=tuple(tasks.BLOCKS),
                  system=_read(_SHARED, "write.md") + "\n\n" + tasks.SYSTEM.strip(), output_schema=tasks.SCHEMA,
                  context=(dossier_part(dossier.text()),), instruction=tasks.INSTRUCTION.format(**_values(report)),
                  max_output_tokens=12000, effort="high")
    check = WriteCheck(ctx)
    outcome = engine.run(task, check)
    if outcome.pending:
        return None, outcome.pending
    missing = [{"block": b, "reason": check.reasons.get(b) or outcome.reason or INVALID} for b in tasks.BLOCKS
               if b not in check.kept]
    cited = {s["url"] for items in check.kept.values() for item in items for s in item["sources"]}
    return {"blocks": check.kept, "missing": missing, "facts": facts, "ai": engine.production(),
            "sources": [s for s in sources if s["url"] in cited]}, None
