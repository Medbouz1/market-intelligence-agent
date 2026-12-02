"""Sectors of interest and market hypotheses (schema 0.3, ARCHITECTURE_CIBLE §2.7).

Checks raise ``ValueError`` on a blocking problem and return quality warnings otherwise.
Views turn validated blocks into display-ready dicts. No recommendation, no order:
every written text goes through the no-recommendation guard (``find_advice`` plus the
trade-idea forms it misses), and an opportunity is always shown under ``OPPORTUNITY_LABEL``.
A reference level is checked against the observed level of its instrument, never taken on trust.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date
from decimal import Decimal

from .config import get_config, instrument_spec
from .fmt import NB, PARIS, number, typo
from .provenance import agrees, organisation
from .schema_v2 import find_advice

NATURES = {"structurel", "conjoncturel", "indetermine"}
MOVES = {"hausse", "baisse"}
OPPORTUNITY_LABEL = "Hypothèse de marché, pas une recommandation."
NO_RECOMMENDATION = ("Recommandation : aucune. Ce rapport est une analyse de recherche, "
                     "pas un conseil en investissement.")
OPPORTUNITY_STATUSES = {"none", "some"}
NATURE_LABELS = {"structurel": "Structurel", "conjoncturel": "Conjoncturel", "indetermine": "Indéterminé"}
MOVE_LABELS = {"hausse": "Hausse", "baisse": "Baisse"}

_TEXT_LISTS = ("catalysts", "risks", "exposed")
_SOURCED_TEXTS = ("relative_performance", "flows")
_OPPORTUNITY_TEXTS = ("thesis", "conditions", "risks", "invalidation")
_OBSERVED_BLOCKS = ("markets", "markets_ext")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_MAX_DECIMALS = 6

# Trade-idea wordings that schema_v2.find_advice lets through, read on lowercase text without accents.
# Only advice forms (infinitive, imperative, nominal call): descriptive forms such as « achats nets »,
# « positions longues nettes », « prises de bénéfices », « s'accumuler » or « surpondèrent » pass.
# To be moved into schema_v2._ADVICE by its owner, so that every module shares one guard.
_TRADE_ADVICE = [re.compile(p) for p in (
    r"\b(sur|sous)[- ]?ponder(er|ez|ons)\b",
    r"\b(over|under)weight\b",
    r"\bposition (longue|courte|acheteuse|vendeuse)\b(?! nette)",
    r"\bgo(ing)? (long|short)\b",
    r"\bshort(er|ez|ons)\b",
    r"\bjou(er|ez|ons) la (hausse|baisse)\b",
    r"\bobjectifs? de (cours|prix)\b",
    r"\b(price target|target price)\b",
    r"\b(point|niveau|zone|prix)s? d'entree\b",
    r"\bentry (point|level)\b",
    r"\bprendre (des|ses|vos|nos|les) (benefices|profits)\b",
    r"\btake profits?\b",
    r"(?<!')\baccumul(er|ez|ons)\b",
    r"\bstop(-loss| loss)?\b(?![- ]and[- ]go)",
    r"\b(opportunite|occasion|signal|ordre|conseil)s? (d'achat|de vente)\b",
    r"\bordres? (limite|a cours limite|au marche)\b",
    r"\b(opinion|conseil|signal)s?\s*:\s*(achat|vente)\b",
    r"^(achat|vente)\b(?! (au|de) detail| nette?\b)",
)]


# --- shared helpers -------------------------------------------------------------------

def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _sourced(ids, sources):
    """True for a non-empty list of known source ids."""
    return isinstance(ids, list) and bool(ids) and all(isinstance(r, str) and r in sources for r in ids)


def _iso_date(value):
    """The date of an 'AAAA-MM-JJ' string, else None."""
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _fold(text):
    """Lowercase text without accents, typographic apostrophe straightened (as find_advice reads it)."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c)).lower().strip()


def _advice(text):
    """The recommendation wording in ``text``: the shared guard first, then the trade-idea forms."""
    word = find_advice(text)
    if word:
        return word
    folded = _fold(text)
    for pattern in _TRADE_ADVICE:
        match = pattern.search(folded)
        if match:
            return match.group(0)
    return None


def _guard(texts, prefix):
    """Raise on the first recommendation wording; ``texts`` yields (path, text)."""
    for path, text in texts:
        word = _advice(text) if isinstance(text, str) else None
        if word:
            raise ValueError("Recommandation interdite dans " + prefix + path + " : " + word)


# --- sectors ------------------------------------------------------------------------------

def _sector_name(item, n, seen):
    """Stripped name of the n-th sector (1-based): an object with a name not seen before."""
    if not isinstance(item, dict):
        raise ValueError("Secteurs, entrée " + str(n) + " : objet attendu")
    if not _text(item.get("name")):
        raise ValueError("Secteurs, entrée " + str(n) + " : nom absent")
    name = item["name"].strip()
    if name.casefold() in seen:
        raise ValueError("Secteurs : secteur en double : " + name)
    return name


def _text_list(item, field, where):
    """The list of non-empty texts in ``field`` ([] when absent)."""
    value = item.get(field)
    if value is None:
        return []
    if not isinstance(value, list) or not all(_text(v) for v in value):
        raise ValueError(where + " : " + field + " : liste de textes non vides attendue")
    return value


def _check_sourced_text(item, field, sources, where):
    """Optional {text, source_ids}: a text and at least one known source."""
    block = item.get(field)
    if block is None:
        return
    if not isinstance(block, dict) or not _text(block.get("text")):
        raise ValueError(where + " : " + field + " : texte absent")
    if not _sourced(block.get("source_ids"), sources):
        raise ValueError(where + " : " + field + " : source absente ou inconnue")


def _check_nature(item, where):
    nature, rationale = item.get("nature"), item.get("nature_rationale")
    if not isinstance(nature, str) or nature not in NATURES:
        raise ValueError(where + " : nature invalide (structurel, conjoncturel ou indetermine)")
    if rationale is not None and not isinstance(rationale, str):
        raise ValueError(where + " : justification de la nature : texte attendu (nature_rationale)")
    if nature != "indetermine" and not _text(rationale):
        raise ValueError(where + " : justification de la nature absente (nature_rationale)")


def _sector_sources(item, sources, where):
    """Known sources are required when cited; a sector citing none is only flagged."""
    ids = item.get("source_ids")
    if ids is None or ids == []:
        return [where + " : aucune source citée (source_ids)"]
    if not isinstance(ids, list):
        raise ValueError(where + " : source_ids : liste attendue")
    for ref in ids:
        if not isinstance(ref, str) or ref not in sources:
            raise ValueError(where + " : source inconnue (" + str(ref) + ")")
    return []


def _sector_texts(item):
    """(path, text) of every text written in a sector."""
    yield "name", item.get("name")
    for field in _TEXT_LISTS:
        for n, text in enumerate(item.get(field) or []):
            yield field + "[" + str(n) + "]", text
    for field in _SOURCED_TEXTS:
        block = item.get(field)
        if isinstance(block, dict):
            yield field + ".text", block.get("text")
    yield "nature_rationale", item.get("nature_rationale")


def _check_sector(item, name, sources, names):
    where = "Secteur " + name
    catalysts, risks, _exposed = (_text_list(item, field, where) for field in _TEXT_LISTS)
    if not catalysts and not risks:
        raise ValueError(where + " : au moins un catalyseur ou un risque")
    for field in _SOURCED_TEXTS:
        _check_sourced_text(item, field, sources, where)
    _check_nature(item, where)
    warnings = _sector_sources(item, sources, where)
    if name not in names:
        warnings.insert(0, where + " : hors de la liste de la configuration ([sectors] names)")
    return warnings


def check_sectors(data, sources, cfg):
    """Rules of the ``sectors`` block; ``sources`` maps id → source. Returns quality warnings."""
    block = data.get("sectors") or []
    if not isinstance(block, list):
        raise ValueError("Secteurs (sectors) : liste attendue")
    cfg = get_config() if cfg is None else cfg
    names = set(cfg.get("sectors", {}).get("names", []))
    warnings, seen = [], set()
    for n, item in enumerate(block):
        name = _sector_name(item, n + 1, seen)
        seen.add(name.casefold())
        warnings += _check_sector(item, name, sources, names)
        _guard(_sector_texts(item), "sectors[" + str(n) + "].")
    return warnings


# --- opportunities ------------------------------------------------------------------------

def _opportunity_items(block, status):
    """Items of the block: « none » needs a statement and no item, « some » at least one item."""
    items, statement = block.get("items"), block.get("statement")
    if statement is not None and not isinstance(statement, str):
        raise ValueError("Opportunités : constat (statement) : texte attendu")
    if status == "none":
        if items:
            raise ValueError("Opportunités : statut none avec des éléments (items)")
        if not _text(statement):
            raise ValueError("Opportunités : statut none sans constat (statement)")
        return []
    if items is None or items == []:
        raise ValueError("Opportunités : statut some sans élément (items)")
    if not isinstance(items, list):
        raise ValueError("Opportunités : items : liste attendue")
    return items


def _opportunity_where(item, n):
    """Message prefix of the n-th item (1-based): an object naming its asset."""
    if not isinstance(item, dict):
        raise ValueError("Opportunité " + str(n) + " : objet attendu")
    if not _text(item.get("asset")):
        raise ValueError("Opportunité " + str(n) + " : actif absent (asset)")
    return "Opportunité " + str(n) + " (" + item["asset"].strip() + ")"


def _check_horizon(value, day, where):
    end = _iso_date(value)
    if end is None:
        raise ValueError(where + " : horizon_end invalide (date AAAA-MM-JJ attendue)")
    if end < day:
        raise ValueError(where + " : horizon_end antérieur à l'édition (" + day.isoformat() + ")")


def _instrument_warnings(code, level, cfg, where):
    """An instrument should be configured and come with its reference level."""
    warnings = []
    if instrument_spec(code, cfg) is None:
        warnings.append(where + " : instrument " + code + " inconnu de la configuration, "
                        "hypothèse non évaluable sur l'historique")
    if level is None:
        warnings.append(where + " : instrument " + code + " sans niveau de référence (reference_level), "
                        "hypothèse non évaluable")
    return warnings


def _observation(data, code):
    """(block, item) of the valued observation of ``code`` in markets, then markets_ext; else None."""
    for block in _OBSERVED_BLOCKS:
        for item in data.get(block) or []:
            if isinstance(item, dict) and item.get("instrument") == code and _number(item.get("value")):
                return block, item
    return None


def _level_unit(code, observation, cfg):
    """Unit that selects the [verification] tolerance: the instrument's, else the observation's."""
    spec = instrument_spec(code, cfg)
    return spec["unit"] if spec else (observation.get("unit") or "")


def _plain(value):
    """A level in French with its own decimals."""
    return number(value, _decimals(value))


def _reference_provenance(level, code, data, cfg, where):
    """Warnings when the level is not the observed level of its instrument (the ledger evaluates on it)."""
    found = _observation(data, code) if code is not None else None
    if found is None:
        subject = (code + " sans valeur observée dans markets ou markets_ext" if code
                   else "aucun instrument (instrument)")
        return [where + " : niveau de référence non sourcé : " + subject]
    block, observation = found
    if agrees(level, observation["value"], _level_unit(code, observation, cfg), cfg):
        return []
    return [where + " : niveau de référence " + _plain(level) + " éloigné de la valeur observée de "
            + code + " dans " + block + " (" + _plain(observation["value"]) + "), au-delà de la "
            "tolérance [verification] : chiffre à vérifier, l'évaluation de l'hypothèse en dépend"]


def _check_reference(item, data, cfg, where):
    """Reference level: a number or null, matching the observation of its instrument."""
    level, code = item.get("reference_level"), item.get("instrument")
    if level is not None and not _number(level):
        raise ValueError(where + " : niveau de référence non numérique (reference_level)")
    if code is not None and not _text(code):
        raise ValueError(where + " : instrument invalide (texte attendu)")
    warnings = _instrument_warnings(code, level, cfg, where) if code is not None else []
    if level is not None:
        warnings += _reference_provenance(level, code, data, cfg, where)
    return warnings


def _opportunity_texts(item):
    """(path, text) of every text written in an opportunity, the instrument code included."""
    yield "asset", item.get("asset")
    yield "instrument", item.get("instrument")
    for field in _OPPORTUNITY_TEXTS:
        yield field, item.get(field)


def _check_opportunity(item, n, data, sources, day, cfg):
    where = _opportunity_where(item, n + 1)
    for field in _OPPORTUNITY_TEXTS:
        if not _text(item.get(field)):
            raise ValueError(where + " : champ " + field + " vide")
    move = item.get("expected_move")
    if not isinstance(move, str) or move not in MOVES:
        raise ValueError(where + " : mouvement attendu invalide (hausse ou baisse)")
    _check_horizon(item.get("horizon_end"), day, where)
    if not _sourced(item.get("source_ids"), sources):
        raise ValueError(where + " : source absente ou inconnue")
    _guard(_opportunity_texts(item), "opportunities.items[" + str(n) + "].")
    return _check_reference(item, data, cfg, where)


def check_opportunities(data, sources, cutoff, cfg):
    """Rules of the ``opportunities`` block; ``cutoff`` is the edition time. Returns quality warnings."""
    block = data.get("opportunities")
    if block is None or block == {}:
        return []
    if not isinstance(block, dict):
        raise ValueError("Opportunités (opportunities) : objet attendu")
    status = block.get("status")
    if not isinstance(status, str) or status not in OPPORTUNITY_STATUSES:
        raise ValueError("Opportunités : statut invalide (none ou some)")
    items = _opportunity_items(block, status)
    _guard([("statement", block.get("statement"))], "opportunities.")
    cfg = get_config() if cfg is None else cfg
    day = cutoff.astimezone(PARIS).date()
    warnings = []
    for n, item in enumerate(items):
        warnings += _check_opportunity(item, n, data, sources, day, cfg)
    return warnings


# --- views --------------------------------------------------------------------------------

def _t(text):
    """French typography on a written text; None when empty."""
    return typo(text) if _text(text) else None


def _sources(data):
    return {s["id"]: s for s in data.get("sources") or [] if isinstance(s, dict) and "id" in s}


def _links(ids, sources):
    """{org, url} of each cited page, once per URL, in citation order (unknown ids skipped)."""
    out, seen = [], set()
    for ref in ids or []:
        src = sources.get(ref) if isinstance(ref, str) else None
        if src is None or src.get("url") in seen:
            continue
        seen.add(src.get("url"))
        out.append({"org": organisation(src), "url": src.get("url")})
    return out


def _sourced_view(block, sources):
    if not isinstance(block, dict) or not _text(block.get("text")):
        return None
    return {"text": _t(block["text"]), "links": _links(block.get("source_ids"), sources)}


def _sector_view(item, sources):
    nature = item.get("nature")
    view = {"name": _t(item.get("name")), "nature": nature, "nature_label": NATURE_LABELS.get(nature),
            "nature_rationale": _t(item.get("nature_rationale"))}
    view.update({field: [_t(text) for text in item.get(field) or []] for field in _TEXT_LISTS})
    view.update({field: _sourced_view(item.get(field), sources) for field in _SOURCED_TEXTS})
    view["links"] = _links(item.get("source_ids"), sources)
    return view


def sectors_view(data):
    """Display-ready sectors of a validated snapshot or report: typography, nature label, links."""
    sources = _sources(data)
    return [_sector_view(item, sources) for item in data.get("sectors") or []]


def _decimals(value):
    """Decimals of the level as written (capped), so the display adds no precision."""
    exponent = Decimal(str(value)).as_tuple().exponent
    return min(max(0, -exponent), _MAX_DECIMALS)


def _reference_text(item, cfg):
    """Level in French with the instrument's decimals and unit, else with its own decimals."""
    level, code = item.get("reference_level"), item.get("instrument")
    if not _number(level):
        return None
    spec = instrument_spec(code, cfg) if _text(code) else None
    if spec is None or spec.get("decimals") is None:
        return number(level, _decimals(level))
    text = number(level, spec["decimals"])
    return text + NB + spec["unit"] if spec.get("unit") else text


def _opportunity_view(item, sources, cfg):
    end, move = _iso_date(item.get("horizon_end")), item.get("expected_move")
    view = {"asset": _t(item.get("asset")),
            "instrument": item.get("instrument") if _text(item.get("instrument")) else None,
            "expected_move": move, "move_label": MOVE_LABELS.get(move) if isinstance(move, str) else None,
            "reference_level": item.get("reference_level"), "reference_text": _reference_text(item, cfg),
            "horizon_end": item.get("horizon_end"), "horizon_text": end.strftime("%d/%m/%Y") if end else None,
            "links": _links(item.get("source_ids"), sources)}
    view.update({field: _t(item.get(field)) for field in _OPPORTUNITY_TEXTS})
    return view


def opportunities_view(data, cfg=None):
    """Display-ready opportunities, always under OPPORTUNITY_LABEL; status None when the block is absent."""
    block = data.get("opportunities") or {}
    items = (block.get("items") or []) if block.get("status") == "some" else []
    cfg = get_config() if cfg is None and items else cfg
    sources = _sources(data)
    return {"status": block.get("status"), "statement": _t(block.get("statement")),
            "items": [_opportunity_view(item, sources, cfg) for item in items],
            "label": OPPORTUNITY_LABEL}
