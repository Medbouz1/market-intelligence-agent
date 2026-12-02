"""Provenance rules of schema 0.3: origins, independence, verification, confidence, point-in-time.

Pure functions. A blocking problem raises ``ValueError`` with a French message;
quality warnings are returned as lists of strings. The code never chooses between
contradicting sources and never declares a level of confidence it cannot compute.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from urllib.parse import urlparse

from .config import instrument_spec
from .engine import parse_time
from .fmt import PARIS, hour_text, number
from .schema_v2 import SOURCE_KINDS, _plain_numbers, find_advice

DATA_TYPES = {"close", "settlement", "fixing", "reference_rate", "yield_curve",
              "bond_yield", "spot", "future_last", "intraday", "estimate"}
TIME_PRECISIONS = {"exact", "convention", "date", "estimated"}
VERIFICATION = {"confirmed", "single_source", "contradicted", "unverified", "estimated"}
READ_MODES = {"verbatim", "browser", "summary"}
CHANGE_ORIGINS = {"published", "computed"}
PUBLISHED_PRECISIONS = {"exact", "date", "unknown"}
LOG_STATUSES = {"ok", "failed", "paywall", "not_found", "stale", "summary_only", "blocked"}
CONTRACT_TYPES = {"settlement", "future_last"}
HORIZONS = ("1w", "1m")

_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_TOKEN = re.compile(r"\d+(?:,\d+)*")
_ROW_FIGURE = re.compile(r"(?<![\w.])\d+\.\d+(?![\d.])")
_CLASS_BY_KIND = {"official": "officielle", "press": "agence", "aggregator": "agrégateur",
                  "calendar": "agence", "estimate": "estimée"}
_TIME_WORDS = {"exact": "exacte", "convention": "conventionnelle"}
_LOOSE_TIME = {"date": "heure d'observation connue à la date seulement", "estimated": "heure d'observation estimée"}


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _at(where, message):
    return where + " : " + message if where else message


# --- origins and independence -------------------------------------------------

def _host(source):
    """Host of the source URL, in lower case and without « www. » ('' when absent)."""
    url = source.get("url")
    host = urlparse(url).hostname if isinstance(url, str) else None
    return (host or "").removeprefix("www.")


def _title_parts(source):
    """(publisher before « - », rest of the title); the publisher is '' without the separator."""
    title = source.get("title") if isinstance(source.get("title"), str) else ""
    head, sep, rest = title.partition(" - ")
    return (head.strip(), rest) if sep else ("", title)


def organisation(source):
    """Publisher named before « - » in the title, else the URL host (without www.), else the source id."""
    return _title_parts(source)[0] or _host(source) or str(source.get("id", ""))


def _pattern_origin(text, cfg):
    """Configured origin whose pattern matches leftmost in ``text`` (list order breaks ties), or None."""
    best = None
    for pattern, name in cfg["sources"]["origin_patterns"] if text else ():
        found = re.search(pattern, text, re.IGNORECASE)
        if found and (best is None or found.start() < best[0]):
            best = (found.start(), name)
    return best[1] if best else None


def title_origin(source, cfg):
    """Agency named by the title: searched in the publisher first, then leftmost in the rest; or None."""
    publisher, rest = _title_parts(source)
    return _pattern_origin(publisher, cfg) or _pattern_origin(rest, cfg)


def _identity(source, cfg):
    """(origin, established, host): established when declared or recognised by a configured pattern."""
    declared = source.get("origin")
    if _text(declared):
        return _pattern_origin(declared, cfg) or declared.strip(), True, _host(source)
    named = title_origin(source, cfg)
    if named:
        return named, True, _host(source)
    return organisation(source), False, _host(source)


def origin_of(source, cfg):
    """Producer of the content: ``origin`` (canonical name when a pattern recognises it), else the
    agency named by the title, else the publisher, else the URL host."""
    return _identity(source, cfg)[0]


def _same_origin(a, b):
    """Same name, or same host when one of the two origins is only a publisher read in the title."""
    if a[0].casefold() == b[0].casefold():
        return True
    return a[2] != "" and a[2] == b[2] and not (a[1] and b[1])


def independent_origins(source_ids, sources, cfg):
    """Distinct origins of the known sources, named after their first appearance.

    Two sources share an origin when their names match (case-insensitive), or when they share a host
    and one of them has no established origin. Linked groups merge, so the count does not depend
    on the order of the sources.
    """
    groups = []
    for ref in source_ids:
        if ref not in sources:
            continue
        ident = _identity(sources[ref], cfg)
        linked = [g for g in groups if any(_same_origin(ident, other) for other in g)]
        if not linked:
            groups.append([ident])
            continue
        for group in linked[1:]:
            linked[0].extend(group)
        groups = [g for g in groups if not any(g is group for group in linked[1:])]
        linked[0].append(ident)
    return [g[0][0] for g in groups]


def agrees(a, b, unit, cfg):
    """True when two levels match: yields (%) and spreads (pb) to level_tolerance_pb basis points,
    any other unit to the relative level_relative_tolerance."""
    tol = cfg["verification"]
    x, y = Decimal(str(a)), Decimal(str(b))
    if unit in ("%", "pb"):
        return abs(x - y) * (100 if unit == "%" else 1) <= Decimal(str(tol["level_tolerance_pb"]))
    return abs(x - y) <= Decimal(str(tol["level_relative_tolerance"])) * max(abs(x), abs(y))


def change_agrees(a, b, unit, cfg):
    """True when two changes match: % to change_tolerance_pct points, pb to change_tolerance_pb."""
    keys = {"%": "change_tolerance_pct", "pb": "change_tolerance_pb"}
    if unit not in keys:
        raise ValueError("Aucune tolérance de variation configurée pour l'unité : " + str(unit))
    return abs(Decimal(str(a)) - Decimal(str(b))) <= Decimal(str(cfg["verification"][keys[unit]]))


def _level_unit(item, cfg):
    spec = instrument_spec(item.get("instrument"), cfg)
    return spec["unit"] if spec else (item.get("unit") or "")


def _proof_issue(source):
    """Why a cross-check from ``source`` cannot serve as evidence, or None."""
    if source.get("read_mode") == "summary":
        return "lu en résumé"
    if source.get("kind") == "estimate":
        return "de type estimation"
    return None


def concordant_sources(item, unit, sources, cfg):
    """Ids of the cross-checks declared concordant whose value agrees with the item's within tolerance;
    sources read in summary and estimates never count."""
    out = []
    for check in (item.get("verification") or {}).get("checks") or []:
        if (isinstance(check, dict) and check.get("agrees") is True and check.get("source_id") in sources
                and _proof_issue(sources[check["source_id"]]) is None
                and _number(check.get("value")) and agrees(check["value"], item["value"], unit, cfg)):
            out.append(check["source_id"])
    return out


def evidence_origins(item, sources, cfg, unit=None):
    """Independent origins of the primary source and of the concordant cross-checks."""
    unit = _level_unit(item, cfg) if unit is None else unit
    return independent_origins([item.get("source_id")] + concordant_sources(item, unit, sources, cfg),
                               sources, cfg)


# --- publication times ----------------------------------------------------------

_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def publication_day(value):
    """Paris calendar day of a date-precision publication: « AAAA-MM-JJ » alone, or an ISO timestamp."""
    if isinstance(value, str) and _DAY.fullmatch(value.strip()):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError("Date ISO 8601 invalide : " + value) from exc
    return parse_time(value).astimezone(PARIS).date()


def _publication(source):
    """(published datetime, or Paris day when only the date is known, or None; precision).

    The precision defaults to exact when a time is given."""
    sid = str(source.get("id"))
    precision = source.get("published_precision")
    if precision is None:
        precision = "exact" if source.get("published_at") else "unknown"
    if precision not in PUBLISHED_PRECISIONS:
        raise ValueError("Source " + sid + " : précision de publication (published_precision) inconnue")
    if precision == "unknown":
        return None, precision
    if not source.get("published_at"):
        raise ValueError("Source " + sid + " : published_at obligatoire avec published_precision " + precision)
    if precision == "date":
        return publication_day(source["published_at"]), precision
    return parse_time(source["published_at"]), precision


def _later(published, precision, moment):
    """True when the publication comes after ``moment`` (by Paris calendar day if only the date is known)."""
    if precision == "date":
        return published > moment.astimezone(PARIS).date()
    return published > moment


# --- edition, sources, collection log -------------------------------------------

def _page_count(collection, key):
    value = collection.get(key)
    if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
        raise ValueError("Édition : collection." + key + " doit être un entier positif ou nul")
    return value


def _automated(edition):
    """True for the automated pipeline (0.4), which starts at the cutoff: collecting after it is normal,
    the point-in-time rule rests on ``published_at`` and ``asof`` (DATA_CONTRACT §1)."""
    production = edition.get("production")
    return isinstance(production, dict) and production.get("pipeline") == "automated"


def check_edition(edition, cutoff):
    """0.3 edition rules: collection window present and ordered, research ending after the cutoff noted
    (except in the automated pipeline)."""
    coll = edition.get("collection")
    if not isinstance(coll, dict) or not coll.get("started_at") or not coll.get("ended_at"):
        raise ValueError("Édition : collection.started_at et collection.ended_at obligatoires en 0.3")
    started, ended = parse_time(coll["started_at"]), parse_time(coll["ended_at"])
    if started > ended:
        raise ValueError("Édition : collecte incohérente (started_at > ended_at)")
    if edition.get("produced_at") and ended > parse_time(edition["produced_at"]):
        raise ValueError("Édition : collecte incohérente (ended_at > produced_at)")
    warnings = []
    opened, budget = _page_count(coll, "pages_opened"), _page_count(coll, "budget_pages")
    if opened is not None and budget is not None and opened > budget:
        warnings.append("budget de recherche dépassé (" + str(opened) + " pages ouvertes, "
                        + str(budget) + " prévues)")
    if ended > cutoff and not _automated(edition):
        warnings.append("recherche terminée après le cutoff (données arrêtées à "
                        + hour_text(cutoff.astimezone(PARIS)) + ", collecte jusqu'à "
                        + hour_text(ended.astimezone(PARIS)) + ")")
    return warnings


def _check_origin(item, cfg):
    """An origin or a « Organisme - titre » title; a declared origin agrees with the agency of the title."""
    sid, declared = str(item.get("id")), item.get("origin")
    if declared is not None and not _text(declared):
        raise ValueError("Source " + sid + " : origine (origin) vide")
    if declared is None and not _title_parts(item)[0]:
        raise ValueError("Source " + sid + " : origine (origin) ou titre au format « Organisme - titre » obligatoire")
    named = title_origin(item, cfg)
    if declared is not None and named and named.casefold() != origin_of(item, cfg).casefold():
        raise ValueError("Source " + sid + " : origine déclarée (" + declared.strip()
                         + ") différente de l'agence nommée par le titre (" + named + ")")


def check_sources(data, cutoff, cfg):
    """0.3 source rules: kind, retrieved_at and read_mode required; no reading before publication;
    an origin that can be told apart (declared, or the publisher of a « Organisme - titre » title).

    ``cutoff`` is part of the stable signature; point-in-time is checked separately.
    """
    for item in data["sources"]:
        sid = str(item.get("id"))
        if item.get("kind") not in SOURCE_KINDS:
            raise ValueError("Source " + sid + " : type (kind) absent ou inconnu")
        if item.get("read_mode") not in READ_MODES:
            raise ValueError("Source " + sid + " : mode de lecture (read_mode) absent ou inconnu")
        if not item.get("retrieved_at"):
            raise ValueError("Source " + sid + " : heure de consultation (retrieved_at) obligatoire")
        retrieved = parse_time(item["retrieved_at"])
        published, precision = _publication(item)
        if published is not None and _later(published, precision, retrieved):
            raise ValueError("Source " + sid + " : consultée avant sa publication (retrieved_at < published_at)")
        _check_origin(item, cfg)
    return []


def check_collection_log(edition):
    """Collection log entries: https URL, ISO time, known status, no advice in notes."""
    log = (edition.get("collection") or {}).get("log", [])
    if not isinstance(log, list):
        raise ValueError("Journal de collecte : liste attendue (collection.log)")
    for n, entry in enumerate(log, 1):
        where = "Journal de collecte, entrée " + str(n)
        entry = entry if isinstance(entry, dict) else {}
        url = urlparse(entry.get("url") or "")
        if url.scheme != "https" or not url.netloc:
            raise ValueError(where + " : URL HTTPS obligatoire")
        try:
            parse_time(entry.get("at"))
        except ValueError as exc:
            raise ValueError(where + " : heure invalide (at)") from exc
        if entry.get("status") not in LOG_STATUSES:
            raise ValueError(where + " : statut inconnu (" + str(entry.get("status")) + ")")
        word = find_advice(entry.get("note") or "")
        if word:
            raise ValueError(where + " : recommandation interdite (note) : " + word)
    return []


# --- one market observation -------------------------------------------------------

def _figures(text):
    """Every number of a text, read with either decimal convention (thousands separators removed)."""
    out = set()
    for token in _TOKEN.findall(_plain_numbers(text)):
        parts = token.split(",")
        out.add(Decimal("".join(parts[:-1]) + "." + parts[-1]) if len(parts) > 1 else Decimal(token))
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            out.add(Decimal("".join(parts)))
    return out


def value_in_extract(value, extract):
    """True when the extract quotes the value (French or English spelling, or a row of an official file:
    comma-separated values, long binary decimals), sign ignored."""
    wanted = abs(Decimal(str(value)))
    return wanted in _figures(extract) or any(float(figure) == float(wanted)
                                              for figure in _ROW_FIGURE.findall(extract))


def _check_types(item, where):
    if item.get("data_type") not in DATA_TYPES:
        raise ValueError(_at(where, "type de donnée (data_type) absent ou inconnu"))
    if item.get("asof_precision") not in TIME_PRECISIONS:
        raise ValueError(_at(where, "précision de l'heure (asof_precision) absente ou inconnue"))
    if item["data_type"] in CONTRACT_TYPES:
        month = (item.get("contract") or {}).get("month")
        if not isinstance(month, str) or not _MONTH.fullmatch(month):
            raise ValueError(_at(where, "échéance du contrat (contract.month, AAAA-MM) obligatoire pour "
                                 + item["data_type"]))


def _check_times(item, primary, cutoff, where):
    """Observation time present and before the cutoff; collection not before observation."""
    if not item.get("asof"):
        raise ValueError(_at(where, "heure d'observation (asof) absente"))
    observed = parse_time(item["asof"])
    if observed > cutoff:
        raise ValueError(_at(where, "observation après cutoff"))
    collected = item.get("collected_at") or primary.get("retrieved_at")
    if collected and parse_time(collected) < observed:
        raise ValueError(_at(where, "collecte antérieure à l'observation (collected_at < asof)"))
    return observed


def _check_change(item, spec, where):
    change = item.get("change_value")
    if change is None:
        return []
    if not _number(change) or item.get("change_unit") != spec["change_unit"]:
        raise ValueError(_at(where, "unité de variation invalide"))
    if item.get("change_origin") not in CHANGE_ORIGINS:
        raise ValueError(_at(where, "origine de la variation (change_origin) absente ou inconnue"))
    if item["change_origin"] == "computed" and not _text(item.get("comparison_basis")):
        return [_at(where, "variation calculée sans base de comparaison (comparison_basis)")]
    return []


def _check_changes(item, spec, sources, where):
    changes = item.get("changes")
    if changes is None:
        return []
    if not isinstance(changes, dict):
        raise ValueError(_at(where, "variations (changes) : objet {1w, 1m} attendu"))
    for horizon, entry in changes.items():
        if horizon not in HORIZONS:
            raise ValueError(_at(where, "horizon de variation inconnu : " + str(horizon)))
        if entry is None:
            continue
        if not isinstance(entry, dict) or not _number(entry.get("value")):
            raise ValueError(_at(where, "variation " + horizon + " non numérique"))
        if entry.get("unit") != spec["change_unit"]:
            raise ValueError(_at(where, "unité de la variation " + horizon + " invalide"))
        if entry.get("origin") not in CHANGE_ORIGINS:
            raise ValueError(_at(where, "origine de la variation " + horizon + " absente ou inconnue"))
        _check_change_source(entry.get("source_id"), horizon, sources, where)
    return []


def _check_change_source(sid, horizon, sources, where):
    """A 1w/1m change rests on a known source read in full, not on a summary."""
    if sid is None:
        return
    if sid not in sources:
        raise ValueError(_at(where, "variation " + horizon + " : source inconnue (" + str(sid) + ")"))
    if sources[sid].get("read_mode") == "summary":
        raise ValueError(_at(where, "variation " + horizon + " : source " + sid
                             + " lue en résumé : relire le texte brut"))


def _check_entries(checks, sources, cutoff, where):
    if not isinstance(checks, list):
        raise ValueError(_at(where, "recoupements (verification.checks) : liste attendue"))
    for check in checks:
        sid = check.get("source_id") if isinstance(check, dict) else None
        if sid not in sources:
            raise ValueError(_at(where, "recoupement avec source inconnue (" + str(sid) + ")"))
        if not isinstance(check.get("agrees"), bool):
            raise ValueError(_at(where, "recoupement " + sid + " : agrees doit être un booléen"))
        if check.get("value") is not None and not _number(check["value"]):
            raise ValueError(_at(where, "recoupement " + sid + " : valeur non numérique"))
        if check.get("asof") and parse_time(check["asof"]) > cutoff:
            raise ValueError(_at(where, "recoupement " + sid + " observé après le cutoff"))


def _check_warnings(item, spec, sources, cfg, where):
    """Checks declared concordant that cannot serve as evidence."""
    warnings = []
    for check in item["verification"].get("checks") or []:
        if check["agrees"] is not True:
            continue
        sid = check["source_id"]
        issue = _proof_issue(sources[sid])
        if check.get("value") is None:
            warnings.append(_at(where, "recoupement " + sid + " sans valeur, non retenu comme preuve"))
        elif issue:
            warnings.append(_at(where, "recoupement " + sid + " " + issue + ", non retenu comme preuve"))
        elif not agrees(check["value"], item["value"], spec["unit"], cfg):
            warnings.append(_at(where, "recoupement " + sid + " déclaré concordant mais hors tolérance ("
                                + _shown(check["value"], spec) + " contre " + _shown(item["value"], spec) + ")"))
    return warnings


def _shown(value, spec):
    return number(value, spec["decimals"] if isinstance(spec.get("decimals"), int) else 2)


def _documented(discrepancy, sources, where):
    if isinstance(discrepancy, dict) and discrepancy:
        if "source_id" in discrepancy and discrepancy["source_id"] not in sources:
            raise ValueError(_at(where, "écart documenté avec source inconnue (" + str(discrepancy["source_id"]) + ")"))
        return True
    return _text(discrepancy)


def _check_verification(item, spec, primary, sources, cutoff, cfg, where):
    ver = item.get("verification")
    if not isinstance(ver, dict) or ver.get("status") not in VERIFICATION:
        raise ValueError(_at(where, "statut de vérification (verification.status) absent ou inconnu"))
    checks = ver.get("checks")
    _check_entries([] if checks is None else checks, sources, cutoff, where)
    status = ver["status"]
    if (status == "confirmed" and primary.get("kind") != "official"
            and len(evidence_origins(item, sources, cfg, spec["unit"])) < 2):
        raise ValueError(_at(where, "donnée non vérifiée présentée comme confirmée"))
    if status == "contradicted" and not _documented(ver.get("discrepancy"), sources, where):
        raise ValueError(_at(where, "statut contradicted sans écart documenté (discrepancy)"))
    return _check_warnings(item, spec, sources, cfg, where)


def _check_extract(item, where):
    if not _text(item.get("extract")):
        return [_at(where, "extrait de la source absent (extract)")]
    if not value_in_extract(item["value"], item["extract"]):
        return [_at(where, "valeur introuvable dans l'extrait")]
    return []


def _written(item):
    """(field, text) of every text written by the collector (the extract is a quotation)."""
    yield "notes", item.get("notes")
    yield "comparison_basis", item.get("comparison_basis")
    ver = item.get("verification") or {}
    discrepancy = ver.get("discrepancy")
    yield "verification.discrepancy", discrepancy.get("note") if isinstance(discrepancy, dict) else discrepancy
    for n, check in enumerate(ver.get("checks") or []):
        yield "verification.checks[" + str(n) + "].note", check.get("note")


def _check_wording(item, where):
    for field, text in _written(item):
        word = find_advice(text) if isinstance(text, str) else None
        if word:
            raise ValueError(_at(where, "recommandation interdite (" + field + ") : " + word))


def check_observation(item, spec, sources, cutoff, cfg, where):
    """0.3 rules for one valued observation of ``markets`` or ``markets_ext``; ``where`` prefixes messages."""
    if item.get("value") is None:
        return []
    if not spec:
        raise ValueError(_at(where, "instrument inconnu de la configuration"))
    if not _number(item["value"]):
        raise ValueError(_at(where, "cotation non numérique"))
    primary = sources.get(item.get("source_id"))
    if primary is None:
        raise ValueError(_at(where, "source inconnue (" + str(item.get("source_id")) + ")"))
    _check_types(item, where)
    observed = _check_times(item, primary, cutoff, where)
    if primary.get("read_mode") == "summary":
        raise ValueError(_at(where, "source " + primary["id"] + " lue en résumé : relire le texte brut"))
    warnings = _check_verification(item, spec, primary, sources, cutoff, cfg, where)
    _check_wording(item, where)
    warnings += _check_change(item, spec, where)
    warnings += _check_changes(item, spec, sources, where)
    warnings += _check_extract(item, where)
    hours = (cutoff - observed).total_seconds() / 3600
    limit = spec.get("freshness_hours") or cfg["time"]["default_freshness_hours"]
    if hours > limit:
        warnings.append(_at(where, "donnée ancienne (" + str(round(hours)) + " h, seuil "
                            + "{:g}".format(limit) + " h)"))
    return warnings


# --- point in time ------------------------------------------------------------------

CALENDAR_BLOCKS = ("events", "agenda", "key_event")
_NOT_CITING = ("schema_version", "edition", "synthetic", "sources")


def _refs(value):
    """Every source id cited in a block: ``source_id`` values and ``source_ids`` items, at any depth."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "source_id" and isinstance(inner, str):
                yield inner
            elif key == "source_ids" and isinstance(inner, list):
                yield from (ref for ref in inner if isinstance(ref, str))
            else:
                yield from _refs(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _refs(inner)


def _dated(item):
    """True for a headline with its own publication time (checked by ``schema_v4.check_headlines``)."""
    return isinstance(item, dict) and item.get("published_precision") in ("exact", "date")


def _cited(data):
    """(ids cited by a market, a fact, an analysis or a realised value; ids cited by the calendar only;
    ids cited by dated headlines only).

    Every block cites strongly except the calendar (``CALENDAR_BLOCKS``), the upcoming releases and the
    dated headlines (0.4), so a block added by a later module is covered without being listed here.
    """
    strong, weak, dated = set(), set(), set()
    for key, block in data.items():
        if key in _NOT_CITING:
            continue
        if key == "releases" and isinstance(block, list):
            for item in block:
                upcoming = isinstance(item, dict) and item.get("status") == "upcoming"
                (weak if upcoming else strong).update(_refs(item))
        elif key == "headlines" and isinstance(block, list):
            for item in block:
                (dated if _dated(item) else strong).update(_refs(item))
        else:
            (weak if key in CALENDAR_BLOCKS else strong).update(_refs(block))
    return strong, weak - strong, dated - strong - weak


def _undated(sid, published, precision, cutoff):
    """Warning for a strongly cited source that cannot be placed before the cutoff, or None."""
    if published is None:
        return "source sans date de publication, contrôle point-in-time impossible : " + sid
    if precision == "date" and published == cutoff.astimezone(PARIS).date():
        return "source publiée le jour du cutoff, heure inconnue : " + sid
    return None


def check_point_in_time(data, sources, cutoff):
    """A source published after the cutoff may not support a market, a fact, an analysis or a realised
    value; a strongly cited source with an unknown time or published on the cutoff day is flagged."""
    strong, weak, dated = _cited(data)
    warnings = []
    for sid, source in sources.items():
        published, precision = _publication(source)
        if published is not None and _later(published, precision, cutoff):
            if sid in strong:
                raise ValueError("source publiée après le cutoff : " + sid)
            by = ("citée seulement par l'agenda : " if sid in weak else
                  "citée seulement par des communiqués datés : " if sid in dated else "non citée : ")
            warnings.append("source publiée après le cutoff, " + by + sid)
        elif sid in strong:
            message = _undated(sid, published, precision, cutoff)
            warnings += [message] if message else []
    return warnings


# --- confidence, data class, simultaneity ----------------------------------------------

def _weak_reasons(item, primary, origins):
    status = (item.get("verification") or {}).get("status")
    reasons = []
    if status == "estimated" or item.get("data_type") == "estimate" or primary.get("kind") == "estimate":
        reasons.append("donnée estimée")
    if status == "unverified":
        reasons.append("donnée non vérifiée")
    if status == "contradicted":
        reasons.append("sources contradictoires (écart documenté)")
    if primary.get("read_mode") == "summary":
        reasons.append("source lue en résumé")
    if primary.get("kind") == "aggregator" and len(origins) < 2 and item.get("asof_precision") == "estimated":
        reasons.append("agrégateur seul, heure estimée")
    return reasons


def confidence(item, sources, cfg):
    """Computed confidence level (élevée, moyenne, faible) with its reasons; never declared."""
    primary = sources.get(item.get("source_id"))
    if primary is None or item.get("value") is None:
        return {"level": "faible", "reasons": ["source inconnue" if primary is None else "valeur indisponible"]}
    origins = evidence_origins(item, sources, cfg)
    reasons = _weak_reasons(item, primary, origins)
    if reasons:
        return {"level": "faible", "reasons": reasons}
    precision = item.get("asof_precision")
    if primary.get("kind") == "official" and precision in _TIME_WORDS:
        return {"level": "élevée", "reasons": ["source officielle, heure " + _TIME_WORDS[precision]]}
    if len(origins) >= 2:
        return {"level": "élevée", "reasons": [str(len(origins)) + " origines indépendantes concordantes : "
                                               + ", ".join(origins)]}
    reasons = ["une seule origine : " + origins[0]]
    if precision in _LOOSE_TIME:
        reasons.append(_LOOSE_TIME[precision])
    return {"level": "moyenne", "reasons": reasons}


def data_class(item, sources):
    """Displayed class: officielle, agence, agrégateur, estimée or non vérifiée."""
    status = (item.get("verification") or {}).get("status")
    if status == "unverified":
        return "non vérifiée"
    if status == "estimated" or item.get("data_type") == "estimate":
        return "estimée"
    primary = sources.get(item.get("source_id")) or {}
    return _CLASS_BY_KIND.get(primary.get("kind"), "non vérifiée")


def describe(item, sources, cfg):
    """Report block of one valued observation: confidence, data class and evidence origins."""
    return {"confidence": confidence(item, sources, cfg), "data_class": data_class(item, sources),
            "origins": evidence_origins(item, sources, cfg)}


def time_alignment(items):
    """Largest gap (hours, UTC) between the observation times of the valued items."""
    timed = [(parse_time(i["asof"]), i.get("instrument", i.get("code")))
             for i in items if i.get("value") is not None and i.get("asof")]
    if not timed:
        return {"spread_hours": None, "earliest": None, "latest": None, "count": 0}
    first = min(timed, key=lambda t: t[0])
    last = max(timed, key=lambda t: t[0])
    spread = (last[0] - first[0]).total_seconds() / 3600
    return {"spread_hours": round(spread, 2), "earliest": first[1], "latest": last[1], "count": len(timed)}
