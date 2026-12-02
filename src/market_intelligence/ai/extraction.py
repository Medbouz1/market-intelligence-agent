"""Control of the answers to the extraction tasks of an API provider: facts, events, releases.

Each function turns a schema-valid answer into snapshot elements, or into rejections. An event's date and hour are
read in its extract; a release's value, sign, unit and period are checked against its extract and document.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from ..fmt import PARIS
from ..macro import check_releases
from ..provenance import _publication, value_in_extract
from ..schema_v2 import _iso_date
from .facts import check_facts, evidence_error
from .grounding import days_in, figures_in, hours_in, mentions_month, plain, sign_error, squash
from .prose import _MARKUP, advice_word, is_hearsay
from .router import ADVICE, GROUNDING, INVALID, Verdict

_ZONE_MARKS = {zone: re.compile(pattern) for zone, pattern in (
    ("Europe/Paris", r"\bCES?T\b|(?i:\bparis\b)"), ("Europe/Berlin", r"\bCES?T\b|(?i:\bfrankfurt\b|\bberlin\b)"),
    ("Europe/London", r"\bGMT\b|\bBST\b|(?i:\blondon\b|\buk time\b)"), ("UTC", r"\bUTC\b|\bGMT\b"),
    ("America/New_York", r"\bE[SD]?T\b|(?i:\beastern\b|\bnew york\b|\bwashington\b)"))}
_PERCENT = re.compile(r"%|per ?cent|pour ?cent|percentage|prozent")
MAX_DECIMALS = 4


def _slug(text):
    flat = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").upper()
    return re.sub(r"[^A-Z0-9]+", "-", flat).strip("-")


def verdict(accepted, rejections, proposed):
    """Enough to keep, or a request to repair: a batch is refused when nothing proposed survives."""
    ok = bool(accepted) or proposed == 0
    problems = tuple(r["element"] + " : " + r["detail"] for r in rejections)
    reason = None if ok else next((r["reason"] for r in rejections if r["reason"] in (ADVICE, GROUNDING)), GROUNDING)
    return Verdict(ok, accepted, reason, problems, tuple(rejections))


# --- facts -------------------------------------------------------------------------------------

def read_facts(output, proofs, sources, cfg, extraction):
    accepted, rejections = check_facts(output["facts"], proofs, sources, cfg, extraction=extraction)
    return verdict(accepted, rejections, len(output["facts"]))


# --- events ------------------------------------------------------------------------------------

def _zone_written(zone, extract):
    return zone in _ZONE_MARKS and _ZONE_MARKS[zone].search(extract) is not None


def _event_moment(item, day):
    """Verified Paris time of an event: hour and zone both written in the extract, else None."""
    if not item["time"] or not item["zone_time"]:
        return None
    hour, minute = (int(part) for part in item["time"].split(":"))
    if (hour, minute) not in hours_in(item["extract"]) or not _zone_written(item["zone_time"], item["extract"]):
        return None
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZoneInfo(item["zone_time"])).astimezone(PARIS)


def _event_text_error(item, cfg):
    for text in (item["title"], item["impact"]):
        word = advice_word(text)
        if word:
            return ADVICE, "formulation de conseil (" + word + ")"
        if _MARKUP.search(text) or is_hearsay(text):
            return INVALID, "forme interdite"
    if figures_in(item["impact"], cfg):
        return GROUNDING, "chiffre dans l'impact"
    return None


def _event_day_error(item, day, edition_day, limit):
    if day is None or (day.month, day.day) not in days_in(item["extract"]):
        return "date introuvable dans l'extrait"
    if not edition_day <= day <= limit:
        return "date hors de la période à venir"
    return None


def _check_event(item, proofs, edition_day, limit, cfg):
    """(event of the snapshot, None) or (None, (reason, detail))."""
    proof = proofs.get(item["document"])
    if proof is None:
        return None, (GROUNDING, "document inconnu (" + item["document"] + ")")
    error = evidence_error(item["extract"], proof)
    day = _iso_date(item["date"])
    error = error or _event_day_error(item, day, edition_day, limit)
    if error:
        return None, (GROUNDING, error)
    refused = _event_text_error(item, cfg)
    if refused:
        return None, refused
    moment = _event_moment(item, day)
    return {"title": squash(item["title"]), "date": (moment.date() if moment else day).isoformat(),
            "asof": moment.isoformat() if moment else None, "impact": squash(item["impact"]) or None,
            "verified": moment is not None, "zone": item["zone"], "importance": item["importance"],
            "proof": proof}, None


def read_events(output, proofs, edition_day, cfg, extraction, max_days):
    """Events to come found in the documents; ``source_ids`` are those of their documents."""
    accepted, rejections, limit = [], [], edition_day + timedelta(days=max_days)
    for number, item in enumerate(output["events"], 1):
        event, error = _check_event(item, proofs, edition_day, limit, cfg)
        if error:
            rejections.append({"element": "rendez-vous " + str(number), "reason": error[0], "detail": error[1]})
            continue
        proof = event.pop("proof")
        accepted.append(event | {"source_ids": [proof.source["id"]], "extraction": dict(extraction)})
    return verdict(accepted, rejections, len(output["events"]))


# --- releases ----------------------------------------------------------------------------------

def _written_decimals(value, extract):
    """Decimals of the value as the extract writes it (« 2.0% » keeps one)."""
    decimals = max(0, -Decimal(str(value)).normalize().as_tuple().exponent)
    if decimals == 0:
        zeros = re.search(r"(?<![\d.,])" + str(int(abs(value))) + r"[.,](0{1,4})(?!\d)", extract)
        decimals = len(zeros[1]) if zeros else 0
    return min(decimals, MAX_DECIMALS)


def _value_error(value, extract, proof):
    error = evidence_error(extract, proof)
    if error:
        return error
    if not value_in_extract(value, extract):
        return "valeur absente de l'extrait"
    return sign_error(value, extract)


def _period_error(period, text):
    """The document names the year of the period, and its month when it has one."""
    if period[:4] not in text:
        return "année de la période absente du document"
    if re.fullmatch(r"\d{4}-\d{2}", period) and not mentions_month(text, int(period[5:])):
        return "mois de la période absent du document"
    return None


def _release_error(item, proof, cfg):
    error = _value_error(item["actual"], item["extract"], proof)
    if not error and item["has_previous"]:
        error = _value_error(item["previous"], item["previous_extract"], proof)
    if not error and item["has_revision"]:
        error = _value_error(item["revised_previous"], item["previous_extract"], proof)
    if not error and item["unit"] == "%" and not _PERCENT.search(plain(item["extract"])):
        error = "unité absente de l'extrait"
    error = error or _period_error(item["period"], proof.text or item["extract"])
    if not error and proof.source.get("kind") != "official":
        error = "document non officiel"
    if not error and _publication(proof.source)[1] != "exact":
        error = "heure de publication inconnue"
    if not error and advice_word(item["indicator"] + " " + item["zone"]):
        error = "formulation de conseil"
    return error


def _release(item, proof, extraction):
    return {"id": "-".join((_slug(item["zone"]), _slug(item["indicator"]), item["period"])),
            "indicator": squash(item["indicator"]), "zone": squash(item["zone"]), "period": item["period"],
            "status": "published", "released_at": proof.source["published_at"], "scheduled_at": None,
            "source_id": proof.source["id"], "unit": item["unit"],
            "decimals": _written_decimals(item["actual"], item["extract"]), "actual": item["actual"],
            "previous": item["previous"] if item["has_previous"] else None,
            "revised_previous": item["revised_previous"] if item["has_revision"] else None, "consensus": None,
            "importance": item["importance"], "extraction": dict(extraction)}


def _same(release, others):
    """True when a statistic of the code already covers this indicator, zone and period."""
    key = (plain(release["indicator"]), plain(release["zone"]), release["period"])
    return any((plain(o["indicator"]), plain(o["zone"]), o["period"]) == key or o["id"] == release["id"] for o in others)


def read_releases(output, proofs, known, sources, cutoff, cfg, extraction):
    """Releases found in official documents; a statistic read by the code (``known``) always wins."""
    accepted, rejections = [], []
    for number, item in enumerate(output["releases"], 1):
        proof = proofs.get(item["document"])
        error = "document inconnu (" + item["document"] + ")" if proof is None else _release_error(item, proof, cfg)
        release = None if error else _release(item, proof, extraction)
        if release and _same(release, known + accepted):
            continue
        if release:
            try:
                check_releases({"releases": [release]}, sources | {proof.source["id"]: proof.source}, cutoff, cfg)
            except ValueError as exc:
                error = str(exc)
        if error:
            rejections.append({"element": "publication " + str(number), "reason": GROUNDING, "detail": error})
        else:
            accepted.append(release)
    return verdict(accepted, rejections, len(output["releases"]))

