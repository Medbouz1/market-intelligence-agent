"""Control of the facts proposed by a model, whatever the task: extracts, figures, attribution, category.

A ``Proof`` is a document the facts may cite: its snapshot source, and its archived text when the code holds it
(for a page read by a session, only the extracts are archived). A refused fact is returned as a rejection with
its reason; a rumour is a rejection of its own, kept in the journal and never published.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..provenance import _later, _publication, check_sources, origin_of
from . import categories
from .grounding import (MAX_EXTRACT, MIN_EXTRACT, add_text, add_value, extract_error, new_grounds, plain, squash,
                        text_problems)
from .prose import _MARKUP, advice_word, is_hearsay
from .router import ADVICE, GROUNDING, INVALID

RUMOUR = "rumour"
_SENTENCE = re.compile(r"(?<=[.!?;])\s+")


@dataclass(frozen=True)
class Proof:
    """Document that may be cited: ``text`` is None when only the extracts are archived."""
    id: str
    source: dict
    text: str | None = None

    @property
    def summary(self):
        return self.source.get("read_mode") == "summary"


def source_error(source, cutoff, cfg, *, dated=True):
    """French reason why a source cannot prove a fact at the cutoff, or None (0.3 source rules, point in time)."""
    try:
        check_sources({"sources": [source]}, cutoff, cfg)
        published, precision = _publication(source)
    except ValueError as exc:
        return str(exc)
    if published is None:
        return "document sans date de publication" if dated else None
    if _later(published, precision, cutoff):
        return "document publié après l'arrêt des données"
    return None


# --- evidence -------------------------------------------------------------------------------

def evidence_error(extract, proof):
    """Why an extract proves nothing: not found in the archived text, or absent for a session page."""
    if proof.text is not None:
        return extract_error(extract, proof.text)
    size = len(squash(extract))
    return None if MIN_EXTRACT <= size <= MAX_EXTRACT else "extrait absent, trop court ou trop long"


def has_figure(text, cfg):
    """True when the text carries a number, a date or an hour: with empty grounds, any of them is a problem."""
    return bool(text_problems(text, new_grounds(cfg)))


def extract_grounds(extract, proof, cfg):
    """Figures of one extract, and the publication day of its document."""
    out = new_grounds(cfg)
    add_text(out, extract)
    if proof.source.get("published_at"):
        add_value(out, proof.source["published_at"])
    return out


def unproven(texts, extract, proof, cfg):
    """French reason why the extract does not prove every figure of ``texts``, or None."""
    error = evidence_error(extract, proof)
    if error:
        return error
    if proof.summary and any(has_figure(text, cfg) for text in texts):
        return "chiffre lu dans un résumé"
    grounds = extract_grounds(extract, proof, cfg)
    problems = [problem for text in texts for problem in text_problems(text, grounds)]
    return problems[0].replace("du dossier", "de l'extrait") if problems else None


def _kept_evidence(fact, proofs, cfg):
    """(evidence that proves the fact, French reasons of the others)."""
    kept, reasons, texts = [], [], [fact["text"]] + list(fact.get("figures") or [])
    for item in fact["evidence"]:
        proof = proofs.get(item["document"])
        reason = ("document inconnu ou refusé (" + item["document"] + ")" if proof is None
                  else unproven(texts, item["extract"], proof, cfg))
        if reason:
            reasons.append(reason)
        else:
            kept.append((item, proof))
    return kept, reasons


# --- attribution and category -----------------------------------------------------------------

def _verified_attribution(fact, kept):
    """Declared author when the extract, the title, the archived text or the publisher names him, else ''."""
    name = plain(fact.get("attribution") or "").strip()
    if not name:
        return ""
    for item, proof in kept:
        where = [item["extract"], proof.source.get("title") or "", proof.source.get("origin") or "", proof.text or ""]
        if any(name in plain(text) for text in where):
            return fact["attribution"].strip()
    return ""


def claim_sentences(text, extract, cfg):
    """Sentences of the extract that carry a figure of the text; the whole extract when none does."""
    def numbers(value):
        grounds = new_grounds(cfg)
        add_text(grounds, value)
        return set(grounds.numbers)
    wanted = numbers(text)
    found = [s for s in _SENTENCE.split(squash(extract)) if wanted & numbers(s)] if wanted else []
    return found or [extract]


def _category(fact, kept, sources, cfg):
    """(category or None, author, French reason)."""
    ids = [proof.source["id"] for _item, proof in kept]
    texts = [fact["text"]] + [s for item, _p in kept for s in claim_sentences(fact["text"], item["extract"], cfg)]
    proposed = fact["category"]
    if fact["kind"] == "interpretation" and proposed == categories.ESTABLISHED:
        proposed = categories.STATEMENT
    author = _verified_attribution(fact, kept) or origin_of(kept[0][1].source, cfg)
    category, reason = categories.decide(proposed, texts=texts, attribution=author, source_ids=ids,
                                         sources=sources, cfg=cfg)
    return category, "" if category == categories.ESTABLISHED else author, reason


# --- one fact -----------------------------------------------------------------------------------

def _form_problem(text):
    word = advice_word(text)
    if word:
        return {"reason": ADVICE, "detail": "formulation de conseil (" + word + ")"}
    return {"reason": INVALID, "detail": "lien ou balisage interdit"} if _MARKUP.search(text) else None


def _hearsay(fact, kept):
    return is_hearsay(fact["text"]) or any(is_hearsay(item["extract"]) for item, _proof in kept)


def check_fact(fact, proofs, sources, cfg, *, extraction):
    """(fact of the dossier, None), or (None, rejection {"reason", "detail"})."""
    problem = _form_problem(fact["text"])
    if problem:
        return None, problem
    if fact["category"] == categories.RUMOUR:
        return None, {"reason": RUMOUR, "detail": fact["text"]}
    kept, reasons = _kept_evidence(fact, proofs, cfg)
    if not kept:
        return None, {"reason": GROUNDING, "detail": " ; ".join(dict.fromkeys(reasons))}
    if _hearsay(fact, kept):
        return None, {"reason": RUMOUR, "detail": fact["text"]}
    known = sources | {proof.source["id"]: proof.source for _item, proof in kept}
    category, author, reason = _category(fact, kept, known, cfg)
    if category is None:
        return None, {"reason": GROUNDING, "detail": reason}
    return _accepted(fact, kept, category, author, cfg, extraction), None


def _accepted(fact, kept, category, author, cfg, extraction):
    sector = fact.get("sector") or ""
    names = (cfg.get("sectors") or {}).get("names") or []
    return {"text": squash(fact["text"]), "kind": fact["kind"], "category": category, "attribution": author,
            "theme": fact["theme"], "section": fact["section"], "zone": fact["zone"],
            "sector": sector if sector in names else "", "company": fact.get("company") or "",
            "source_ids": list(dict.fromkeys(proof.source["id"] for _item, proof in kept)),
            "evidence": [{"source_id": proof.source["id"], "extract": squash(item["extract"])} for item, proof in kept],
            "extraction": dict(extraction)}


# --- a list of facts ------------------------------------------------------------------------------

def check_facts(proposed, proofs, sources, cfg, *, extraction):
    """(accepted facts, rejections): the same text is kept once."""
    accepted, rejections, seen = [], [], set()
    for number, fact in enumerate(proposed, 1):
        kept, rejection = check_fact(fact, proofs, sources, cfg, extraction=extraction)
        if rejection:
            rejections.append({"element": "fait " + str(number)} | rejection)
        elif plain(kept["text"]) not in seen:
            seen.add(plain(kept["text"]))
            accepted.append(kept)
    return accepted, rejections


def numbered(facts):
    """Facts with their identifier in the edition."""
    return [dict(fact) | {"id": "fait-" + str(n)} for n, fact in enumerate(facts, 1)]
