"""Snapshot 0.4 and 0.5 rules: production block, degraded mode, headlines, documents, categories, extraction.

Called by ``engine.validate`` after the 0.1 to 0.3 rules, for ``schema_version "0.4"`` and later
(DATA_CONTRACT §5). Raises ``ValueError`` on a blocking problem, returns quality warnings otherwise.

- ``edition.production`` says how the edition was produced and what it lacks. A written block is
  optional once ``missing`` names it with its cause; absent without an entry, it stays blocking.
- A failed edition carries no analysis: only its production block is checked.
- A category (0.5) is proposed by an AI task and decided here: « established » needs an official
  source or two independent origins, else the item is at most an attributed statement.

``mark_missing``, ``finalize_mode`` and ``settle_categories`` are the writers of the pipeline: they
change the snapshot they receive; everything else is pure.
"""
from __future__ import annotations

import math
import re

from .config import get_config, instrument_spec
from .engine import MARKETS, at_least, parse_time
from .fmt import PARIS
from .provenance import PUBLISHED_PRECISIONS, _proof_issue, evidence_origins, independent_origins, publication_day
from .schema_v2 import _number, _text

PIPELINES = ("automated", "assistant")
MODES = ("complete", "degraded", "failed")
STAGES = ("collect", "normalize", "extract", "validate_data", "analyse", "write", "final_check")
STAGE_STATUSES = ("ok", "partial", "failed", "skipped")
FAILING_STAGES = ("collect", "normalize", "validate_data")      # a failure here leaves no usable data
REASONS = frozenset({"not_licensed", "source_unavailable", "ai_disabled", "budget_exceeded", "provider_unavailable",
                     "invalid_output", "grounding_rejected", "advice_rejected", "input_missing"})
# Blocks given to an extraction or writing task (AI_PROVIDER_INTERFACE §1). ``agenda`` (calendar, optional)
# and ``resolutions`` (no task) are not among them: an edition without them lacks nothing.
WRITTEN_BLOCKS = ("events", "summary", "macro", "diagnostic", "key_event", "risks", "cross_asset", "cross_signal",
                  "sectors", "opportunities", "morning", "watchlist")
DATA_BLOCKS = ("markets", "markets_ext", "releases", "headlines", "agenda", "sources")
BLOCKS = WRITTEN_BLOCKS + DATA_BLOCKS                            # names allowed in ``missing``
SINGLE_BLOCKS = ("diagnostic", "key_event", "cross_signal", "opportunities")      # there or not, never partial
EMPTY_LISTS = ("summary", "macro", "risks", "events")            # read by the 0.1 to 0.3 rules as lists
CALENDAR_LISTS = ("events", "agenda")
CATEGORIES = ("established", "statement", "expectation", "rumour")
CATEGORY_BLOCKS = ("summary", "macro", "headlines")
EXTRACTION_KEYS = ("call_id", "task", "task_version")
_MISSING = "edition.production.missing"
_BUNDLE = re.compile(r"\d{4}-\d{2}-\d{2}_\d{4}_[0-9a-f]{8}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_FINGERPRINT = re.compile(r"-([0-9a-f]{8})$")          # end of the id of a collected document's source
_LANG = re.compile(r"[a-z]{2}")


# --- reading ------------------------------------------------------------------------------

def production(data):
    """The ``edition.production`` object of a 0.4 or later snapshot, {} when absent."""
    if not at_least(data.get("schema_version"), "0.4"):
        return {}
    block = (data.get("edition") or {}).get("production")
    return block if isinstance(block, dict) else {}


def is_failed(data):
    return production(data).get("mode") == "failed"


def is_automated(data):
    return production(data).get("pipeline") == "automated"


def present(data, block):
    """True when a written block holds something (an empty list, text or set of readings does not)."""
    value = data.get(block)
    if block == "cross_asset":
        value = value.get("readings") if isinstance(value, dict) else None
    return bool(value.strip() if isinstance(value, str) else value)


def has_market_value(data):
    items = list(data.get("markets") or []) + list(data.get("markets_ext") or [])
    return any(isinstance(item, dict) and item.get("value") is not None for item in items)


def missing_entries(data):
    """The well-formed entries of ``production.missing`` ([] before 0.4)."""
    entries = production(data).get("missing")
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def relaxed_blocks(data):
    """Blocks an edition may lack, wholly or in part: those its ``missing`` list names."""
    return frozenset(entry.get("block") for entry in missing_entries(data)
                     if isinstance(entry.get("block"), str))


def filled(data):
    """Copy of the snapshot (one level) where the lists read by the older rules exist: [] when absent."""
    return data | {block: data.get(block) or [] for block in EMPTY_LISTS if block in relaxed_blocks(data)}


def data_only(data):
    """Copy of the snapshot (one level) without its written blocks: what stage « data » reads."""
    kept = {key: value for key, value in data.items() if key not in WRITTEN_BLOCKS}
    return kept | {block: [] for block in EMPTY_LISTS}


# --- production block ---------------------------------------------------------------------

def _known(value, allowed):
    return isinstance(value, str) and value in allowed


def _check_stage(item, where):
    if not isinstance(item, dict) or not _known(item.get("name"), STAGES):
        raise ValueError(where + " : étape inconnue")
    if not _known(item.get("status"), STAGE_STATUSES):
        raise ValueError(where + " : statut inconnu (" + str(item.get("status")) + ")")
    if item.get("note") is not None and not isinstance(item["note"], str):
        raise ValueError(where + " : note : texte attendu")
    times = []
    for key in ("started_at", "ended_at"):
        try:
            times.append(parse_time(item[key]) if item.get(key) else None)
        except ValueError as exc:
            raise ValueError(where + " : " + key + " : " + str(exc)) from None
    if all(times) and times[0] > times[1]:
        raise ValueError(where + " : fin antérieure au début")


def _check_stages(stages, automated):
    where = "edition.production.stages"
    if not isinstance(stages, list) or (automated and not stages):
        if stages is None and not automated:
            return
        raise ValueError(where + " : liste des étapes attendue")
    seen = set()
    for n, item in enumerate(stages, 1):
        _check_stage(item, where + "[" + str(n) + "]")
        if item["name"] in seen:
            raise ValueError(where + " : étape en double : " + item["name"])
        seen.add(item["name"])


def _check_entry(entry, where):
    if not isinstance(entry, dict):
        raise ValueError(where + " : objet attendu")
    _check_mark(entry.get("block"), entry.get("reason"), where)
    items = entry.get("items")
    if items is not None and (not isinstance(items, list) or not items or not all(_text(i) for i in items)):
        raise ValueError(where + " : items : liste de textes non vides attendue")


def _check_mark(block, reason, where):
    if not _known(block, BLOCKS):
        raise ValueError(where + " : bloc inconnu (" + str(block) + ")")
    if not _known(reason, REASONS):
        raise ValueError(where + " : cause inconnue (" + str(reason) + ")")


def _check_missing_list(entries):
    if not isinstance(entries, list):
        raise ValueError(_MISSING + " : liste attendue")
    seen = set()
    for n, entry in enumerate(entries, 1):
        _check_entry(entry, _MISSING + "[" + str(n) + "]")
        key = (entry["block"], entry["reason"])
        if key in seen:
            raise ValueError(_MISSING + " : entrée en double : " + " / ".join(key))
        seen.add(key)


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _amount(value):
    return _number(value) and math.isfinite(value) and value >= 0


def _check_ai(ai, version):
    where = "edition.production.ai"
    if ai is None:
        return
    if not at_least(version, "0.5"):
        raise ValueError('Blocs 0.5 présents (' + where + ') : schema_version "0.5" obligatoire')
    if not isinstance(ai, dict):
        raise ValueError(where + " : objet attendu")
    if ai.get("mode") is not None and not _text(ai["mode"]):
        raise ValueError(where + " : mode : texte attendu")
    if not _count(ai.get("calls")):
        raise ValueError(where + " : calls : entier positif ou nul attendu")
    if not _amount(ai.get("cost_usd")):
        raise ValueError(where + " : cost_usd : montant positif ou nul attendu")
    models = ai.get("models")
    if not isinstance(models, list) or not all(_text(m) for m in models):
        raise ValueError(where + " : models : liste de noms attendue")
    budget = ai.get("budget_day_usd")
    if budget is not None and not (_amount(budget) and budget > 0):
        raise ValueError(where + " : budget_day_usd : montant positif attendu")


def check_production(data, stage="full"):
    """Shape of ``edition.production``; at stage « data » the mode, the stages and the list of missing
    blocks are not settled yet."""
    block = data["edition"].get("production")
    if block is None:
        return
    if not isinstance(block, dict):
        raise ValueError("edition.production : objet attendu")
    if not _known(block.get("pipeline"), PIPELINES):
        raise ValueError("edition.production : pipeline inconnu (" + str(block.get("pipeline")) + ")")
    mode, automated = block.get("mode"), block["pipeline"] == "automated"
    if not (_known(mode, MODES) or (stage == "data" and mode is None)):
        raise ValueError("edition.production : mode inconnu (" + str(mode) + ")")
    bundle = block.get("bundle_id")
    optional = not automated or mode == "failed"
    if not (bundle is None and optional) and not (isinstance(bundle, str) and _BUNDLE.fullmatch(bundle)):
        raise ValueError("edition.production : bundle_id attendu (AAAA-MM-JJ_HHMM_<8 hexadécimaux>)")
    if stage == "full" or block.get("stages") is not None:
        _check_stages(block.get("stages"), automated)
    if stage == "full" or block.get("missing") is not None:
        _check_missing_list(block.get("missing"))
    _check_ai(block.get("ai"), data.get("schema_version"))


def _failed_stage(block):
    stages = block.get("stages")
    return any(isinstance(s, dict) and s.get("status") == "failed" and s.get("name") in FAILING_STAGES
               for s in (stages if isinstance(stages, list) else []))


def _expected_mode(data, block):
    """Mode the content of the edition gives (DATA_CONTRACT §5)."""
    if _failed_stage(block) or not has_market_value(data):
        return "failed"
    return "degraded" if block.get("missing") else "complete"


def check_mode(data):
    """The declared mode is the one the content gives."""
    block = production(data)
    if not block:
        return
    expected, mode = _expected_mode(data, block), block.get("mode")
    if mode == expected:
        return
    if not has_market_value(data) and mode != "failed":
        raise ValueError("edition.production : aucune valeur de marché collectée : édition en échec (mode failed)")
    raise ValueError("edition.production : mode " + str(mode) + " déclaré, " + expected + " attendu")


def check_failed(data):
    """A failed edition: its production block and cutoff only, nothing else is published."""
    edition = data.get("edition")
    if not isinstance(edition, dict):
        raise ValueError("Champ manquant : edition")
    parse_time(edition.get("asof"))
    if not isinstance(data.get("synthetic"), bool):
        raise ValueError("synthetic doit être un booléen")
    check_production(data)
    check_mode(data)


# --- degraded rule ------------------------------------------------------------------------

def _valued(data, block):
    return {item.get("instrument") for item in data.get(block) or []
            if isinstance(item, dict) and item.get("value") is not None}


def _check_listed_instruments(data, cfg):
    """Listed instruments exist and have no value; in an automated edition every one without value is listed."""
    listed = set()
    for entry in missing_entries(data):
        block = entry.get("block")
        if block not in ("markets", "markets_ext"):
            continue
        for code in entry.get("items") or []:
            if block == "markets" and code not in MARKETS or instrument_spec(code, cfg) is None:
                raise ValueError(_MISSING + " : instrument inconnu de " + block + " : " + code)
            if code in _valued(data, block):
                raise ValueError(_MISSING + " : " + code + " listé absent mais valeur présente")
            listed.add(code)
    if is_automated(data):
        for item in data.get("markets") or []:
            if item.get("value") is None and item["instrument"] not in listed:
                raise ValueError(item["instrument"] + " : sans valeur et absent de " + _MISSING)


def check_blocks(data):
    """The degraded rule: a written block is there, or ``missing`` names it. It applies to a degraded
    edition and to every automated one (a complete automated edition holds all its written blocks)."""
    block = production(data)
    if not (block.get("mode") == "degraded" or block.get("pipeline") == "automated"):
        return
    listed = relaxed_blocks(data)
    for name in WRITTEN_BLOCKS:
        if not present(data, name) and name not in listed:
            raise ValueError("Bloc absent sans entrée dans " + _MISSING + " : " + name)
        if present(data, name) and name in listed and name in SINGLE_BLOCKS:
            raise ValueError("Bloc listé absent mais présent : " + name)


# --- sources and collectors -----------------------------------------------------------------

def _check_documents(data):
    automated = is_automated(data)
    for item in data["sources"]:
        sid, document = str(item.get("id")), item.get("document")
        if document is None and not automated:
            continue
        if not isinstance(document, str) or not _SHA256.fullmatch(document):
            raise ValueError("Source " + sid + " : document : empreinte SHA-256 attendue")
        named = _FINGERPRINT.search(sid)
        if automated and named and named.group(1) != document[:8]:
            raise ValueError("Source " + sid + " : identifiant portant l'empreinte d'un autre document ("
                             + document[:8] + " attendu)")


def _check_collectors(data):
    automated = is_automated(data)
    for block in ("markets", "markets_ext"):
        for item in data.get(block) or []:
            required = automated and item.get("value") is not None
            if (required or item.get("collector") is not None) and not _text(item.get("collector")):
                raise ValueError(item["instrument"] + " : collecteur (collector) obligatoire")


# --- headlines --------------------------------------------------------------------------------

def _headline_day(item, cutoff, where):
    """« same_day » when only the day is known and it is the cutoff day; a later publication is refused."""
    precision, at = item.get("published_precision"), item.get("published_at")
    if not _known(precision, PUBLISHED_PRECISIONS):
        raise ValueError(where + " : précision de publication (published_precision) inconnue")
    if precision == "unknown":
        return None
    try:
        published = publication_day(at) if precision == "date" else parse_time(at)
    except ValueError as exc:
        raise ValueError(where + " : heure de publication (published_at) : " + str(exc)) from None
    limit = cutoff.astimezone(PARIS).date() if precision == "date" else cutoff
    if published > limit:
        raise ValueError(where + " : publié après le cutoff")
    return "same_day" if precision == "date" and published == limit else None


def check_headlines(data, sources, cutoff):
    """Official press titles, quoted as published: no advice guard on a quotation. The point-in-time
    check rests on the publication of each title, since a feed keeps changing after the cutoff."""
    block = data.get("headlines")
    if block is not None and not isinstance(block, list):
        raise ValueError("Communiqués (headlines) : liste attendue")
    same_day = 0
    for n, item in enumerate(block or [], 1):
        where = "Communiqué " + str(n)
        if not isinstance(item, dict) or not all(_text(item.get(k)) for k in ("title", "publisher")):
            raise ValueError(where + " : titre (title) et organisme (publisher) obligatoires")
        if not isinstance(item.get("source_id"), str) or item["source_id"] not in sources:
            raise ValueError(where + " : source inconnue (" + str(item.get("source_id")) + ")")
        lang = item.get("lang")
        if lang is not None and not (isinstance(lang, str) and _LANG.fullmatch(lang)):
            raise ValueError(where + " : langue (lang) : code de deux lettres attendu")
        same_day += _headline_day(item, cutoff, where) == "same_day"
    return [str(same_day) + " communiqué(s) publié(s) le jour du cutoff, heure inconnue"] if same_day else []


# --- categories (0.5) ----------------------------------------------------------------------------

def _usable(item, sources):
    """Known sources of an item that can serve as evidence (neither a summary nor an estimate)."""
    ids = [ref for ref in item.get("source_ids") or [] if isinstance(ref, str)]
    if isinstance(item.get("source_id"), str):
        ids.append(item["source_id"])
    return [ref for ref in dict.fromkeys(ids) if ref in sources and _proof_issue(sources[ref]) is None]


def _established(item, ids, sources, cfg):
    if any(sources[ref].get("kind") == "official" for ref in ids):
        return True
    origins = independent_origins(ids, sources, cfg)
    if len(origins) < 2 and isinstance(item.get("verification"), dict) and _number(item.get("value")):
        origins = evidence_origins(item, sources, cfg)
    return len(origins) >= 2


def _attributed(item, ids, sources):
    """A named person or institution said it: ``attributed_to``, the publisher of a headline, an attributed
    reading (kind interpretation) or the institution of an official publication; always with a source."""
    return bool(ids) and (_text(item.get("attributed_to")) or _text(item.get("publisher"))
                          or item.get("kind") == "interpretation"
                          or any(sources[ref].get("kind") == "official" for ref in ids))


def _decision(category, action, note=None):
    return {"category": category, "action": action, "note": note}


def _decide_fact(proposed, item, sources, cfg):
    ids = _usable(item, sources)
    if proposed == "expectation":
        return _decision("expectation", "kept") if ids else _decision(None, "rejected", "attente sans source")
    if proposed == "established" and _established(item, ids, sources, cfg):
        return _decision("established", "kept")
    if not _attributed(item, ids, sources):
        return _decision(None, "rejected", "ni source officielle, ni deux origines indépendantes, ni attribution")
    if proposed == "statement":
        return _decision("statement", "kept")
    return _decision("statement", "downgraded", "une seule origine non officielle : propos attribué, pas un fait établi")


def decide_category(item, sources, cfg=None):
    """Category the code gives to an item (``summary``, ``macro``, ``headlines``, extracted fact) whose
    ``category`` was proposed: {"category", "action", "note"}.

    Actions: « none » (nothing proposed), « kept », « downgraded » (established → statement),
    « rejected » (the item is not published), « journal » (a rumour: kept in the journal, never
    rendered), « dropped » (a hypothesis keeps its kind and loses the category).
    """
    cfg = get_config() if cfg is None else cfg
    proposed = item.get("category")
    if proposed is None:
        return _decision(None, "none")
    if not _known(proposed, CATEGORIES):
        return _decision(None, "rejected", "catégorie inconnue")
    if item.get("kind") == "hypothesis":
        return (_decision("expectation", "kept") if proposed == "expectation"
                else _decision(None, "dropped", "une hypothèse garde sa nature, sans catégorie"))
    if proposed == "rumour":
        return _decision("rumour", "journal", "information « à confirmer », non publiée")
    return _decide_fact(proposed, item, sources, cfg)


def _source_map(snapshot):
    return {item.get("id"): item for item in snapshot.get("sources") or [] if isinstance(item, dict)}


def settle_categories(snapshot, cfg=None):
    """Apply ``decide_category`` to ``summary``, ``macro`` and ``headlines``: categories corrected, rejected
    items and rumours taken out. Returns one journal entry per change ({block, item, proposed, category,
    action, note}); changes the snapshot."""
    sources, notes = _source_map(snapshot), []
    for block in CATEGORY_BLOCKS:
        kept = []
        for item in snapshot.get(block) or []:
            proposed, out = item.get("category"), decide_category(item, sources, cfg)
            if out["action"] not in ("none", "kept"):
                notes.append({"block": block, "item": dict(item), "proposed": proposed} | out)
            if out["action"] in ("rejected", "journal"):
                continue
            if out["action"] in ("downgraded", "dropped"):
                item = {k: v for k, v in item.items() if k != "category"}
                item.update({"category": out["category"]} if out["category"] else {})
            kept.append(item)
        if block in snapshot:
            snapshot[block] = kept
    return notes


def _check_categories(data, sources, cfg):
    warnings = []
    for block in CATEGORY_BLOCKS:
        for n, item in enumerate(data.get(block) or [], 1):
            where = block + ", élément " + str(n)
            out = decide_category(item, sources, cfg)
            if out["action"] == "journal":
                warnings.append(where + " : information « à confirmer », non rendue")
            elif out["action"] not in ("none", "kept"):
                raise ValueError(where + " : catégorie " + str(item.get("category")) + " refusée (" + out["note"] + ")")
    return warnings


def published(items):
    """Items that may be rendered: a rumour never is."""
    return [item for item in items or [] if not (isinstance(item, dict) and item.get("category") == "rumour")]


# --- extraction (0.5) -------------------------------------------------------------------------------

def _extractions(value, path):
    """(path, value) of every ``extraction`` key, at any depth."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "extraction":
                yield path, inner
            else:
                yield from _extractions(inner, path + "." + key if path else key)
    elif isinstance(value, list):
        for n, inner in enumerate(value, 1):
            yield from _extractions(inner, path + "[" + str(n) + "]")


def _check_extractions(data):
    for path, value in _extractions({k: v for k, v in data.items() if k != "edition"}, ""):
        if not isinstance(value, dict) or not all(_text(value.get(key)) for key in EXTRACTION_KEYS):
            raise ValueError(path + " : extraction : call_id, task et task_version obligatoires")


def _refuse_05(data):
    """Before 0.5, neither category nor extraction: none of them would be validated."""
    if any(True for _ in _extractions({k: v for k, v in data.items() if k != "edition"}, "")):
        raise ValueError('Blocs 0.5 présents (extraction) : schema_version "0.5" obligatoire')
    for block in CATEGORY_BLOCKS:
        if any(isinstance(item, dict) and "category" in item for item in data.get(block) or []):
            raise ValueError('Blocs 0.5 présents (' + block + '[].category) : schema_version "0.5" obligatoire')


# --- validation ---------------------------------------------------------------------------------------

def check_structure(data, cfg=None, stage="full"):
    """What the edition says of itself, before any other rule: production block, then (final check only)
    the listed instruments, the degraded rule and the mode."""
    check_production(data, stage)
    if stage == "full":
        _check_listed_instruments(data, get_config() if cfg is None else cfg)
        check_blocks(data)
        check_mode(data)


def validate_v4(data, sources, cutoff, cfg=None, stage="full"):
    """Check the 0.4 and 0.5 additions, after ``check_structure`` and the 0.1 to 0.3 rules; ``sources``
    maps id → source, ``cutoff`` is the edition time. Stage « data » leaves the written blocks out."""
    cfg = get_config() if cfg is None else cfg
    _check_documents(data)
    _check_collectors(data)
    warnings = check_headlines(data, sources, cutoff)
    if not at_least(data["schema_version"], "0.5"):
        _refuse_05(data)
    if stage == "data":
        return warnings
    if at_least(data["schema_version"], "0.5"):
        _check_extractions(data)
        warnings += _check_categories(data, sources, cfg)
    return warnings


# --- writers of the pipeline -----------------------------------------------------------------------------

def mark_missing(snapshot, block, reason, items=None):
    """Add ``block`` (or some of its ``items``) to ``edition.production.missing`` with its cause.

    Entries of the same block and cause merge; a mark without items (the whole block) wins over items."""
    _check_mark(block, reason, _MISSING)
    entries = snapshot["edition"].setdefault("production", {}).setdefault("missing", [])
    entry = next((e for e in entries if e.get("block") == block and e.get("reason") == reason), None)
    if entry is None:
        entries.append({"block": block} | ({"items": list(dict.fromkeys(items))} if items else {}) | {"reason": reason})
    elif not items:
        entry.pop("items", None)
    elif "items" in entry:
        entry["items"] = list(dict.fromkeys(entry["items"] + list(items)))


def finalize_mode(snapshot):
    """Set ``edition.production.mode`` from the content and return it: « failed » (collection, contract or
    data validation failed, or no market value), « degraded » (something is listed missing) or « complete »."""
    block = snapshot["edition"].setdefault("production", {})
    block.setdefault("missing", [])
    block["mode"] = _expected_mode(snapshot, block)
    return block["mode"]
