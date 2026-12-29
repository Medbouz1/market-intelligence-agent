"""Archived official documents offered to the extraction tasks of an API provider.

A headline of an official feed gives the text of its linked page when the bundle holds it, else its own entry of
the feed. A document is offered only when it is dated before the cutoff and recent enough. The plain text is a
deterministic reading of the archived one: an extract is proven against it, word for word.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from html.parser import HTMLParser

from ..engine import parse_time
from ..fmt import PARIS
from ..provenance import _publication
from .facts import Proof, source_error
from .grounding import squash
from .taskdefs import document_part

DEFAULTS = {"max_documents": 40, "max_document_chars": 12_000, "max_age_hours": 96, "batch_documents": 6,
            "batch_chars": 30_000, "max_event_days": 45}
_TEXTUAL = ("text/", "application/xml", "application/rss", "application/atom", "application/xhtml", "application/json")
_SKIPPED = {"script", "style", "noscript", "svg", "nav", "header", "footer", "form", "template",
            "ix:header"}                                         # hidden accounting tags of a filing with the SEC
_BREAKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article", "title",
           "description", "item", "td", "th", "ul", "ol"}


@dataclass(frozen=True)
class Document:
    """A document offered to a task: its proof, and what the model reads."""
    proof: Proof
    part_text: str
    title: str
    publisher: str
    published: str
    cut: bool = False


def settings(cfg):
    """``[ai.extraction]`` with its defaults."""
    return DEFAULTS | ((cfg.get("ai") or {}).get("extraction") or {})


# --- plain text -------------------------------------------------------------------------------

class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self._depth = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIPPED:
            self._depth += 1
        elif tag in _BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIPPED:
            self._depth = max(0, self._depth - 1)
        elif tag in _BREAKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._depth:
            self.parts.append(data)

    def unknown_decl(self, data):
        """CDATA sections of feeds."""
        if data.startswith("CDATA["):
            self.handle_data(data[len("CDATA["):])


def plain_text(text):
    """Readable text of an HTML, XML or plain document: one line per block, spaces collapsed."""
    if "<" not in text and "&" not in text:
        lines = text.splitlines()
    else:
        reader = _Text()
        reader.feed(text)
        reader.close()
        joined = "".join(reader.parts)
        if "<" in joined:                        # escaped markup inside a feed entry
            inner = _Text()
            inner.feed(joined)
            inner.close()
            joined = "".join(inner.parts)
        lines = joined.splitlines()
    return "\n".join(line for line in map(squash, lines) if line)


# --- sources ------------------------------------------------------------------------------------

def _entry_source(document, headline, number):
    """Source of a feed entry: the feed is the document read, the entry gives its own publication."""
    sha = document["sha256"]
    title = squash(headline["title"])
    publisher = squash(headline.get("publisher") or document.get("publisher") or "")
    return {"id": document["source_id"] + "-E" + str(number) + "-" + sha[:8], "kind": document.get("kind"),
            "title": publisher + " - " + title if publisher and " - " not in title else title, "url": document["url"],
            "origin": document.get("origin") or publisher, "published_at": headline.get("published_at"),
            "published_precision": headline.get("published_precision") or "unknown",
            "retrieved_at": document["retrieved_at"], "read_mode": "verbatim", "document": sha}


def _page_source(document, headline):
    """Source of a linked page: its own publication, else the one its feed gives."""
    sha = document["sha256"]
    title = squash(document.get("title") or headline["title"])
    publisher = squash(document.get("publisher") or headline.get("publisher") or "")
    dated = document.get("published_at") and document.get("published_precision") in ("exact", "date")
    origin = document if dated else headline
    return {"id": document["source_id"] + "-" + sha[:8], "kind": document.get("kind"),
            "title": publisher + " - " + title if publisher and " - " not in title else title, "url": document["url"],
            "origin": document.get("origin") or publisher, "published_at": origin.get("published_at"),
            "published_precision": origin.get("published_precision") or "unknown",
            "retrieved_at": document["retrieved_at"], "read_mode": "verbatim", "document": sha}


def _readable(document, store):
    kind = (document.get("content_type") or "text/html").lower()
    return kind.startswith(_TEXTUAL) and store.has(document["sha256"])


def _linked(headline, pages, store):
    """Archived page the headline points to, or None."""
    page = pages.get(headline.get("url"))
    return page if page is not None and page["sha256"] != headline["document"] and _readable(page, store) else None


def _offer(headline, number, documents, pages, store):
    """(source, text) of a headline, or None when its document is not readable."""
    page = _linked(headline, pages, store)
    if page is not None:
        return _page_source(page, headline), plain_text(store.text(page["sha256"]))
    feed = documents.get(headline["document"])
    if feed is None or not store.has(feed["sha256"]) or headline["extract"] not in store.text(feed["sha256"]):
        return None
    return _entry_source(feed, headline, number), plain_text(headline["extract"])


def _moment(source):
    """Sortable publication time (end of day when only the day is known)."""
    published, precision = _publication(source)
    if precision == "date":
        return parse_time(published.isoformat() + "T23:59:59+00:00")
    return published


def _cut(text, limit):
    """Text cut at a line end, and whether it was cut: the journal says so."""
    if len(text) <= limit:
        return text, False
    kept = text[:limit]
    return kept[:kept.rfind("\n")] if "\n" in kept else kept, True


def select_documents(bundle, store, cutoff, cfg):
    """(documents, French notes) offered to the extraction, the most recent first."""
    conf, notes, out, seen = settings(cfg), [], [], set()
    documents = {d["sha256"]: d for d in bundle.get("documents") or []}
    pages = {d.get("url"): d for d in documents.values()}
    for number, headline in enumerate(bundle.get("headlines") or [], 1):
        closed = headline.get("after_cutoff") or headline.get("kind") == "lead"          # a title of the press proves nothing
        offered = None if closed else _offer(headline, number, documents, pages, store)
        if offered is None:
            continue
        source, text = offered
        error = source_error(source, cutoff, cfg)
        if error:
            notes.append(squash(headline["title"])[:80] + " : " + error)
            continue
        if cutoff - _moment(source) > timedelta(hours=conf["max_age_hours"]) or (source["document"], text) in seen:
            continue
        seen.add((source["document"], text))
        out.append((source, text, headline))
    out.sort(key=lambda item: _moment(item[0]), reverse=True)
    if len(out) > conf["max_documents"]:
        notes.append(str(len(out) - conf["max_documents"]) + " documents au-delà de la limite, non lus")
    return [_document("D" + str(n), *item, conf) for n, item in enumerate(out[:conf["max_documents"]], 1)], notes


def _document(doc_id, source, text, headline, conf):
    shown, cut = _cut(text, conf["max_document_chars"])
    published = _moment(source).astimezone(PARIS).isoformat(timespec="minutes") \
        if source["published_precision"] == "exact" else str(source["published_at"])[:10]
    return Document(Proof(doc_id, source, text), shown, squash(headline["title"]),
                    squash(headline.get("publisher") or ""), published, cut)


def batches(documents, cfg):
    """Documents grouped for the calls: bounded in number and in size."""
    conf, out, size = settings(cfg), [], 0
    for document in documents:
        full = out and (len(out[-1]) >= conf["batch_documents"] or size + len(document.part_text) > conf["batch_chars"])
        if not out or full:
            out.append([])
            size = 0
        out[-1].append(document)
        size += len(document.part_text)
    return out


def part(document):
    """Delimited context part of a document."""
    return document_part(document.proof.id, document.part_text, title=document.title, publisher=document.publisher,
                         published=document.published)
