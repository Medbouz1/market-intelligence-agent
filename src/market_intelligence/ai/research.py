"""Control of the answer to ``research_press``: documents, facts, consensus, reasons of the movers, issues of the due
forecasts, page log.

The code holds no copy of the pages a session read: it archives the extracts (metadata ``capture:
"session_extract"``). It holds the text of those it opened itself for a model without browser (``agent``): every extract is
then proven word for word, and the article is archived. In both cases it refuses what cannot be dated before the cutoff, trusts no declared « official » source outside
the configured list of official hosts, and decides the category of every fact.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from urllib.parse import urlsplit

from ..engine import parse_time
from ..fmt import PARIS
from ..provenance import _publication, publication_day, value_in_extract
from ..schema_v2 import find_advice
from .facts import Proof, check_facts, evidence_error, source_error, unproven
from .grounding import add_text, sign_error, squash
from .outputs import UNREADABLE
from .prose import _MARKUP, advice_word, check_text, is_hearsay, strongest
from .router import ADVICE, GROUNDING, INVALID, Check, Verdict

CAPTURE, ARTICLE = "session_extract", "article_text"
MARGIN = timedelta(minutes=2)
MAX_REFUSED_SHARE = 1 / 3
DEFAULTS = {"page_budget": 40, "time_budget_minutes": 25, "forbidden_hosts": [], "official_hosts": []}


def settings(cfg):
    """``[ai.session]`` with its defaults."""
    return DEFAULTS | ((cfg.get("ai") or {}).get("session") or {})


def https_host(url):
    """Host of an HTTPS address, '' when it is not one (malformed, without host, with credentials)."""
    try:
        parts = urlsplit(url)
        return (parts.hostname or "") if parts.scheme == "https" and not parts.username else ""
    except ValueError:
        return ""


def host_in(url, hosts):
    """True when the host of the URL is one of ``hosts`` or a subdomain of one of them."""
    host = https_host(url)
    return any(host == h or host.endswith("." + h) for h in (str(item).lower().lstrip(".") for item in hosts))


@dataclass
class Research:
    """What the code keeps of an answer. Source ids are those of the answer until ``archive``."""
    facts: list = field(default_factory=list)
    movers: list = field(default_factory=list)
    consensus: list = field(default_factory=list)
    resolutions: list = field(default_factory=list)
    log: list = field(default_factory=list)
    documents: dict = field(default_factory=dict)          # {answer id: accepted document}
    sources: list = field(default_factory=list)            # snapshot sources, filled by ``archive``
    rejections: list = field(default_factory=list)
    mark: dict = field(default_factory=dict)               # {call_id, task, task_version} of the answer
    texts: dict = field(default_factory=dict)              # {answer id: text of a page that the code opened itself}


# --- documents -------------------------------------------------------------------------------

def _source(document, conf):
    """Snapshot source of a declared document; « official » only on a configured official host."""
    title = squash(document["title"])
    if " - " not in title:
        title = squash(document["publisher"]) + " - " + title
    kind = document["kind"]
    if kind == "official" and not host_in(document["url"], conf["official_hosts"]):
        kind = "press"
    return {"id": document["id"], "kind": kind, "title": title, "url": document["url"],
            "origin": squash(document["origin"]), "published_at": document["published_at"],
            "published_precision": document["published_precision"], "retrieved_at": document["retrieved_at"],
            "read_mode": document["read_mode"]}


def _document_error(document, source, cutoff, now, cfg, conf):
    host = https_host(document["url"])
    if not host:
        return "adresse HTTPS invalide"
    if UNREADABLE in "".join(document.values()):
        return "caractère illisible"
    if host_in(document["url"], conf["forbidden_hosts"]):
        return "site interdit (" + host + ")"
    error = source_error(source, cutoff, cfg)
    if error:
        return error
    if parse_time(source["retrieved_at"]) > now + MARGIN:
        return "heure de lecture dans le futur"
    return None


def check_documents(documents, cutoff, now, cfg, texts=None):
    """({id: ``Proof``}, rejections) of the declared documents."""
    proofs, rejections, conf = {}, [], settings(cfg)
    ids = [document["id"] for document in documents]
    for document in documents:
        source = _source(document, conf)
        error = ("identifiant en double" if ids.count(document["id"]) > 1
                 else _document_error(document, source, cutoff, now, cfg, conf))
        if error:
            rejections.append({"element": "document " + document["id"], "reason": GROUNDING, "detail": error})
        else:
            proofs[document["id"]] = Proof(document["id"], source, (texts or {}).get(document["id"]))
    return proofs, rejections


# --- consensus ----------------------------------------------------------------------------------

def _before(proof, moment):
    """True when the document was surely published before ``moment`` (a day alone: an earlier day)."""
    published, precision = _publication(proof.source)
    if precision == "date":
        return published < moment.astimezone(PARIS).date()
    return published is not None and published < moment


def _consensus_day(item, proof, moment):
    """(asof, error): the date of the forecast, before the release; an ISO time when one is known, else the day."""
    text = item["asof"].strip()
    try:
        day = publication_day(text)
    except ValueError:
        return None, "date du consensus invalide"
    if len(text) > 10:
        return (text, None) if parse_time(text) < moment else (None, "consensus daté après la publication")
    if day >= moment.astimezone(PARIS).date():
        return None, "consensus daté du jour de la publication ou après"
    exact = proof.source["published_precision"] == "exact"
    same = exact and publication_day(proof.source["published_at"]) == day
    return (proof.source["published_at"] if same else day.isoformat()), None


def _consensus_values_error(item):
    if not item["low"] <= item["value"] <= item["high"]:
        return "fourchette du consensus incohérente"
    for value in {item["value"], item["low"], item["high"]}:
        if not value_in_extract(value, item["extract"]):
            return "valeur du consensus absente de l'extrait"
        error = sign_error(value, item["extract"])
        if error:
            return error
    return None


def _check_consensus(item, proofs, dossier, cutoff):
    """(accepted, None) or (None, French reason)."""
    entry, proof = dossier.entries.get(item["release"]), proofs.get(item["document"])
    if entry is None or entry.kind != "release":
        return None, "publication inconnue (" + item["release"] + ")"
    if entry.data["has_consensus"]:
        return None, "consensus déjà connu"
    if proof is None:
        return None, "document inconnu ou refusé (" + item["document"] + ")"
    if proof.summary:
        return None, "chiffre lu dans un résumé"
    error = evidence_error(item["extract"], proof) or _consensus_values_error(item)
    if error:
        return None, error
    released = parse_time(entry.data["when"]) if entry.data["published"] else cutoff
    if not _before(proof, released):
        return None, "document publié après la statistique"
    asof, error = _consensus_day(item, proof, released)
    if error:
        return None, error
    bounds = [item["low"], item["high"]] if item["low"] != item["high"] else None
    return {"release": entry.data["id"], "value": item["value"], "range": bounds, "asof": asof,
            "document": item["document"], "extract": squash(item["extract"])}, None


# --- movers ----------------------------------------------------------------------------------------

def _check_mover(item, proofs, dossier, cfg):
    entry, proof = dossier.entries.get(item["mover"]), proofs.get(item["document"])
    if entry is None or entry.kind != "mover":
        return None, (GROUNDING, "valeur inconnue (" + item["mover"] + ")")
    if proof is None:
        return None, (GROUNDING, "document inconnu ou refusé (" + item["document"] + ")")
    word = advice_word(item["reason"])
    if word:
        return None, (ADVICE, "formulation de conseil (" + word + ")")
    if _MARKUP.search(item["reason"]):
        return None, (INVALID, "lien ou balisage interdit")
    if is_hearsay(item["reason"]) or is_hearsay(item["extract"]):
        return None, (GROUNDING, "rumeur ou source non identifiée")
    error = unproven([item["reason"]], item["extract"], proof, cfg)
    if error:
        return None, (GROUNDING, error)
    return {"mover": entry.data["row"]["ticker"], "reason": squash(item["reason"]), "document": item["document"],
            "extract": squash(item["extract"])}, None


# --- due forecasts -------------------------------------------------------------------------------

def _document_moment(proof, issued):
    """Time of a document surely published after ``issued`` (the end of its day when only the day is known), or None."""
    published, precision = _publication(proof.source)
    if precision == "date":
        later = published > issued.astimezone(PARIS).date()
        return datetime.combine(published, time(23, 59, 59), PARIS) if later else None
    return published if published > issued else None


def _entry_moment(entry, forecast):
    """Time of a level, a measure or a published release of the dossier, within the period of a forecast, or None."""
    if entry is None or entry.kind not in ("market", "ext", "quant", "release"):
        return None
    text = entry.data.get("when") if entry.data.get("published") else entry.data.get("asof")
    try:
        moment = parse_time(text)
    except ValueError:                      # no time, or a day alone
        return None
    return moment if forecast["issued"] < moment and moment.astimezone(PARIS).date() <= forecast["end"] else None


def _evidence_moment(item, proofs, issued):
    """(time, None) of a document and its extract that may settle a forecast, or (None, French reason)."""
    proof = proofs.get(item["document"])
    if proof is None:
        return None, "document inconnu ou refusé (" + item["document"] + ")"
    if proof.summary:
        return None, "document lu par un résumé : il ne prouve rien"
    if is_hearsay(item["extract"]):
        return None, "rumeur ou source non identifiée"
    moment, error = _document_moment(proof, issued), evidence_error(item["extract"], proof)
    return (None, error or "document antérieur à l'anticipation") if error or moment is None else (moment, None)


def _settling(item, proofs, dossier, forecast):
    """(evidence kept, references kept, their times, French reasons of the others)."""
    kept, refs, moments, causes = [], [], [], []
    for evidence in item["evidence"]:
        moment, cause = _evidence_moment(evidence, proofs, forecast["issued"])
        if moment:
            kept.append(evidence)
            moments.append(moment)
        else:
            causes.append(cause)
    for ref in item["refs"]:
        moment = _entry_moment(dossier.entries.get(ref), forecast)
        if moment:
            refs.append(ref)
            moments.append(moment)
        else:
            causes.append("référence inconnue ou hors de la période de l'anticipation (" + ref + ")")
    return kept, refs, moments, causes


def _check_resolution(item, proofs, dossier, sources):
    """(accepted, None) or (None, (reason, French detail)): the issue of a due forecast and what proves it."""
    entry = dossier.entries.get(item["forecast"])
    if entry is None or entry.kind != "forecast":
        return None, (GROUNDING, "anticipation inconnue ou non échue (" + item["forecast"] + ")")
    kept, refs, moments, causes = _settling(item, proofs, dossier, entry.data)
    if not moments:
        return None, (GROUNDING, " ; ".join(causes) or "aucune preuve : l'anticipation reste en attente")
    grounds = dossier.grounds([item["forecast"]] + refs, levels=True)
    for evidence in kept:
        add_text(grounds, evidence["extract"])
    problems = check_text(item["justification"], grounds, codes=tuple(sources))
    if problems:
        return None, (strongest(problems), " ; ".join([text for _reason, text in problems] + causes))
    return {"forecast_id": entry.data["id"], "outcome": item["outcome"], "evidence": squash(item["justification"]),
            "resolved_at": max(moments).isoformat(), "proofs": kept, "source_ids": dossier.sources(refs)}, None


# --- log -------------------------------------------------------------------------------------------

def _log_error(entry, now):
    """French reason why an entry cannot enter the log of the edition, or None."""
    if not https_host(entry["url"]):
        return "adresse HTTPS invalide"
    if UNREADABLE in entry["url"] + entry["note"]:
        return "caractère illisible"
    try:
        moment = parse_time(entry["at"])
    except ValueError:
        return "heure invalide"
    return "heure dans le futur" if moment > now + MARGIN else None


def _check_log(entries, now, conf):
    """(log entries in the snapshot format, rejections); an opened forbidden site stays in the log."""
    kept, rejections = [], []
    for number, entry in enumerate(entries, 1):
        where, error = "journal, entrée " + str(number), _log_error(entry, now)
        if error:
            rejections.append({"element": where, "reason": INVALID, "detail": error})
            continue
        note = squash(entry["note"])
        if find_advice(note):
            note = "note retirée (formulation de conseil)"
        kept.append({"url": entry["url"], "at": entry["at"], "status": entry["status"]} | ({"note": note} if note else {}))
        if host_in(entry["url"], conf["forbidden_hosts"]):
            rejections.append({"element": where, "reason": INVALID, "detail": "site interdit ouvert"})
    return kept, rejections


# --- the whole answer ----------------------------------------------------------------------------------

def read_answer(answer, *, dossier, sources, cutoff, now, cfg, extraction, texts=None):
    """``Research`` kept from a schema-valid answer; every refused element is in ``rejections``.

    ``texts``: {document id: text} of the pages that the code opened itself."""
    out, conf = Research(mark=extraction, texts=texts or {}), settings(cfg)
    proofs, out.rejections = check_documents(answer["documents"], cutoff, now, cfg, texts)
    out.documents = {d["id"]: d for d in answer["documents"] if d["id"] in proofs}
    out.facts, refused = check_facts(answer["facts"], proofs, sources, cfg, extraction=extraction)
    out.rejections += refused
    for number, item in enumerate(answer["consensus"], 1):
        kept, error = _check_consensus(item, proofs, dossier, cutoff)
        if kept:
            out.consensus.append(kept)
        else:
            out.rejections.append({"element": "consensus " + str(number), "reason": GROUNDING, "detail": error})
    for number, item in enumerate(answer["movers"], 1):
        kept, error = _check_mover(item, proofs, dossier, cfg)
        if kept and kept["mover"] not in {m["mover"] for m in out.movers}:
            out.movers.append(kept)
        elif error:
            out.rejections.append({"element": "raison " + str(number), "reason": error[0], "detail": error[1]})
    for number, item in enumerate(answer["resolutions"], 1):
        kept, error = _check_resolution(item, proofs, dossier, sources)
        if kept and kept["forecast_id"] in {r["forecast_id"] for r in out.resolutions}:
            error = GROUNDING, "anticipation déjà résolue dans la réponse"
        if error:
            out.rejections.append({"element": "résolution " + str(number), "reason": error[0], "detail": error[1]})
        else:
            out.resolutions.append(kept)
    out.log, refused = _check_log(answer["log"], now, conf)
    out.rejections += refused
    if len(out.log) > conf["page_budget"]:
        out.rejections.append({"element": "journal", "reason": INVALID, "detail": "budget de pages dépassé ("
                               + str(len(out.log)) + " pour " + str(conf["page_budget"]) + ")"})
    return out


class ResearchCheck(Check):
    """Keeps the best research read so far: a first answer with too many refusals is repaired once, and whatever is
    proven in the last answer is kept."""

    def __init__(self, read):
        super().__init__()
        self._read, self.best, self._answers = read, None, 0

    def control(self, result):
        research = self._read(result)
        self._answers += 1
        if self.best is None or len(research.facts) >= len(self.best.facts):
            self.best = research
        refused = [r for r in research.rejections if r["element"].startswith(("fait", "document"))]
        proposed = len(result.output["facts"])
        poor = proposed > 0 and (not research.facts or len(refused) > MAX_REFUSED_SHARE * proposed)
        problems = tuple(r["element"] + " : " + r["detail"] for r in research.rejections)
        ok = not poor or self._answers > 1
        return Verdict(ok, research, None if ok else GROUNDING, problems, tuple(research.rejections))


# --- archive and snapshot ---------------------------------------------------------------------------------

def _slug(text):
    """Stable prefix of a source id: the producer of the content, in capitals."""
    flat = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").upper()
    return (re.sub(r"[^A-Z0-9]+", "-", flat).strip("-") or "PRESSE")[:20].rstrip("-")


def _capture_text(document, extracts, text=None):
    """Archived form of a page: where, when, how, and its text, or the extracts word for word that a session gave."""
    head = ["Texte d'une page ouverte par le code" if text else "Capture d'extraits par une session", "Adresse : " + document["url"], "Titre : " + squash(document["title"]),
            "Éditeur : " + squash(document["publisher"]), "Origine : " + squash(document["origin"]),
            "Publication : " + document["published_at"] + " (" + document["published_precision"] + ")",
            "Lecture : " + document["retrieved_at"] + " (" + document["read_mode"] + ")"]
    body = ["", text] if text else []
    for number, extract in enumerate(() if text else extracts, 1):
        body += ["", "Extrait " + str(number) + " :", extract]
    return "\n".join(head + body) + "\n"


def _used_extracts(research):
    """{answer document id: extracts used, in order}."""
    used = {}
    def add(doc_id, extract):
        if extract not in used.setdefault(doc_id, []):
            used[doc_id].append(extract)
    for fact in research.facts:
        for item in fact["evidence"]:
            add(item["source_id"], item["extract"])
    for item in research.consensus + research.movers + [p for r in research.resolutions for p in r["proofs"]]:
        add(item["document"], item["extract"])
    return used


def _store(document, source, extracts, store, text=None):
    meta = {key: document[key] for key in ("url", "title", "publisher", "origin", "kind", "published_at",
                                           "published_precision", "retrieved_at", "read_mode", "lang")}
    meta |= {"capture": ARTICLE if text else CAPTURE, "collector": "agent" if text else "session", "http_status": None,
             "content_type": "text/plain; charset=utf-8"}
    sha = store.put(_capture_text(document, extracts, text).encode("utf-8"), meta, "txt")
    return source | {"id": _slug(source["origin"]) + "-" + sha[:8], "document": sha}


def archive(research, store, cfg):
    """Archive the extracts and give every element its final source id; returns the research."""
    conf, final = settings(cfg), {}
    for doc_id, extracts in _used_extracts(research).items():
        document = research.documents[doc_id]
        final[doc_id] = _store(document, _source(document, conf), extracts, store, research.texts.get(doc_id))
    research.sources = list({source["id"]: source for source in final.values()}.values())
    ids = {doc_id: source["id"] for doc_id, source in final.items()}
    for fact in research.facts:
        fact["source_ids"] = list(dict.fromkeys(ids[ref] for ref in fact["source_ids"]))
        for item in fact["evidence"]:
            item["source_id"] = ids[item["source_id"]]
    for item in research.consensus + research.movers:
        item["source_id"] = ids[item["document"]]
    for item in research.resolutions:
        proofs = [ids[proof["document"]] for proof in item.pop("proofs")]
        item["source_ids"] = list(dict.fromkeys(proofs + item["source_ids"]))
    return research


def mover_facts(research):
    """Reasons of the movers in the shape carried with the facts."""
    return [{"mover": item["mover"], "reason": item["reason"], "source_ids": [item["source_id"]],
             "evidence": [{"source_id": item["source_id"], "extract": item["extract"]}], "extraction": dict(research.mark)}
            for item in research.movers]
