"""Research by a model that cannot browse: it chooses, the code acts, it reads, the code checks.

Two turns. In each one the model names the titles to open and the words to search (``plan_research``); the code opens
the pages (``pages``) and searches the titles; the model reads them, a few at a time (``read_pages``). It never writes an
address: it only names references. Its answers go through the control of a session's (``research.read_answer``), and since
the code holds the pages, each extract is proven word for word. Any model that answers in JSON will do.
"""
from __future__ import annotations

import json

from ..collect.fetch import fetch
from ..fmt import PARIS
from . import documents as docs
from . import research as rs
from .entries import compact
from .facts import Proof
from .leads import searched
from .pages import open_pages
from .researchview import lead_view
from .taskdefs import dossier_part, load_task

TURNS = 2
UNUSED = ("mesures", "niveaux_reserves")                      # parts of the dossier that serve the writing alone
TITLES = ("pistes", "communiques_officiels", "sites_fermes")  # of no use once the pages are open
OFFICIAL_CUT = 3                      # a release of results or minutes are read three times further than an article


def available(engine):
    """True when a model can both choose the pages and read them."""
    return engine.available("plan_research") and engine.available("read_pages")


def _declared(lead, page, number):
    """The document of an opened page, in the shape a session declares its own."""
    return {"id": "D" + str(number), "url": lead["url"], "title": lead["title"], "publisher": lead["publisher"],
            "origin": lead["publisher"], "kind": lead.get("kind") or "press", "published_at": lead["published_at"],
            "published_precision": lead.get("published_precision") or "exact", "retrieved_at": page.at.isoformat(),
            "read_mode": "verbatim", "lang": lead["lang"] or "en"}


def _offered(lead):
    """A title without its address, which the model never writes."""
    return {key: value for key, value in lead.items() if key != "url"}


def _shown(view, without):
    """The dossier of a call, sent again each time: without the parts the call has no use for, nor any layout."""
    kept = {key: list(map(_offered, value)) if key in ("pistes", "communiques_officiels") else value
            for key, value in view.items() if key not in without}
    return dossier_part(json.dumps(kept, ensure_ascii=False, separators=(",", ":")), cache=True)


class Desk:
    """The research of one dossier, shown as ``view``. ``search``: {words: rows} for a list of words, or None; ``get``: reading of a page."""

    def __init__(self, engine, cfg, *, dossier, view, sources, cutoff, oldest, search=None, get=fetch):
        self.engine, self.cfg, self.dossier, self.sources = engine, cfg, dossier, sources
        self.cutoff, self.oldest, self.search, self.get = cutoff, oldest, search, get
        self.to_choose, self.to_read = _shown(view, UNUSED), _shown(view, UNUSED + TITLES)
        self.founds, self.log, self.read, self.closed, self.documents = [], [], [], [], 0
        self.lost = {}                                        # {cause: calls without an answer}: a budget reached, a service down

    def research(self, titles, official=()):
        """([``Research``], page log): the titles are those of the dossier, its official releases apart."""
        known, new, left = list(titles), [], rs.settings(self.cfg)["page_budget"]
        for turn in range(TURNS - 1, -1, -1):
            leads = {lead["id"]: lead for lead in [*official, *known]}
            plan = self._plan({"tours_restants": turn, "pages_restantes": left, "nouvelles_pistes": [_offered(lead_view(lead)) for lead in new],
                               "pages_lues": self.read, "pages_fermees": self.closed, "faits_trouves": self._told()}, leads)
            chosen = [ref for ref in dict.fromkeys(plan["pages"]) if ref in leads and ref not in self.read + self.closed][:left]
            left -= len(chosen)
            self._open([leads[ref] for ref in chosen])
            new = searched(plan["searches"], self.search, known, self.oldest, self.cutoff) if turn and left and self.search else []
            known += new
            if not left or not (chosen or new):
                break
        return self.founds, self.log

    def _ask(self, task, check=None):
        outcome = self.engine.run(task, check)
        if outcome.result is None and (check is None or check.best is None):
            self.lost[outcome.reason] = self.lost.get(outcome.reason, 0) + 1
        return outcome

    def _plan(self, state, leads):
        """What to open and to search. Without a readable answer: the order of the code at first, nothing more afterwards."""
        part = dossier_part(json.dumps(compact(state), ensure_ascii=False, indent=1), part_id="ETAT")
        outcome = self._ask(load_task("plan_research").build([self.to_choose, part]))
        return outcome.result.output if outcome.result else {"pages": [] if self.log else list(leads), "searches": []}

    def _told(self):
        """What the research already holds, in a few words each."""
        return [text for found in self.founds for text in [fact["text"] for fact in found.facts]
                + [item["mover"] + " : " + item["reason"] for item in found.movers]]

    def _open(self, leads):
        """Open the pages of these leads, note each one, and have the model read those that opened."""
        pages, opened = open_pages([lead["url"] for lead in leads], self.cutoff, get=self.get), []
        for lead in leads:
            page = pages[lead["url"]]
            self.log.append({"url": lead["url"], "at": page.at.astimezone(PARIS).isoformat(timespec="seconds"), "status": page.status}
                            | ({"note": page.note} if page.note else {}))
            (self.read if page.status == "ok" else self.closed).append(lead["id"])
            if page.status == "ok":
                self.documents += 1
                opened.append((_declared(lead, page, self.documents), page.text))
        limit = docs.settings(self.cfg)["max_document_chars"]
        shown = [docs.Document(Proof(declared["id"], declared, text),
                               docs._cut(text, limit * (OFFICIAL_CUT if declared["kind"] == "official" else 1))[0],
                               declared["title"], declared["publisher"], declared["published_at"]) for declared, text in opened]
        for group in docs.batches(shown, self.cfg):
            self._read(group)

    def _read(self, group):
        """Facts, reasons, consensus and issues of forecasts that one group of pages proves."""
        documents = [document.proof.source for document in group]
        texts = {document.proof.id: document.proof.text for document in group}

        def read(result):
            mark = {"call_id": result.call_id, "task": result.task, "task_version": result.task_version}
            return rs.read_answer(result.output | {"documents": documents, "log": []}, dossier=self.dossier, sources=self.sources,
                                  cutoff=self.cutoff, now=self.engine.clock(), cfg=self.cfg, extraction=mark, texts=texts)
        check = rs.ResearchCheck(read)
        self._ask(load_task("read_pages").build([self.to_read] + [docs.part(document) for document in group]), check)
        if check.best is not None:
            self.founds.append(self._new(check.best))

    def _new(self, found):
        """The same research without what an earlier page already gave."""
        for name, key in (("facts", "text"), ("movers", "mover"), ("consensus", "release"), ("resolutions", "forecast_id")):
            seen = {item[key] for before in self.founds for item in getattr(before, name)}
            setattr(found, name, [item for item in getattr(found, name) if item[key] not in seen])
        return found
