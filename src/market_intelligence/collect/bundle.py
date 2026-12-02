"""Collection bundle, version 1: what one run collected, with the proof of every item.

``validate_bundle`` raises ``ValueError`` (French message) on the first blocking problem and returns
the quality warnings otherwise. Every figure, title or date must be quoted by an extract that is
found word for word in a document of the raw store (docs/DATA_CONTRACT.md §3).
"""
from __future__ import annotations

import functools
import html
import json
import os
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from ..config import instrument_spec
from ..engine import parse_time
from ..fmt import PARIS
from ..macro import IMPORTANCE
from ..provenance import (
    CONTRACT_TYPES, DATA_TYPES, PUBLISHED_PRECISIONS, TIME_PRECISIONS, agrees, check_collection_log,
    publication_day, value_in_extract,
)
from ..schema_v2 import SOURCE_KINDS
from .base import universe

BUNDLE_VERSION = "1"
STATUS_WORDS = {"ok": "collecté", "partial": "partiel", "failed": "échec", "skipped": "ignoré"}
ITEM_LISTS = ("observations", "series", "headlines", "calendar", "statistics")
SERIES_KINDS = {"ohlcv", "panel"}
_LISTS = ("collectors", "documents", "log", "checks") + tuple(k for k in ITEM_LISTS if k != "series")
_ID = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{4})_[0-9a-f]{8}")
_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_DATE = re.compile(r"\d{4}-\d{2}(?:-\d{2})?(?:T[\d:.]+)?|\d{4}-Q\d|\d{4}/\d{1,2}/\d{1,2}"
                   r"|\d{1,2}/\d{1,2}/\d{2,4}|\d{1,2}:\d{2}(?::\d{2})?")
_NUMBER = re.compile(r"(?<![\w.])([-−]?)(\d+(?:\.\d+)?)(?!\d|\.\d)")
_MINUS_FIGURE = re.compile(r"[-−]\s?\d")
_SPACES = re.compile(r"\s+")
_FOLD = re.compile(r"\r?\n[ \t]")
_TAGS = re.compile(r"<!\[CDATA\[|\]\]>")
_DOCUMENT_TEXTS = ("source_id", "title", "publisher", "collector")


# --- quotations ---------------------------------------------------------------------

def quotes_value(value, extract):
    """True when the extract writes the value, with its sign (CSV rows, XML or French spelling); the
    figures of a date or of a time do not count."""
    extract = _DATE.sub(" ", extract)
    wanted = Decimal(str(value))
    signs = {bool(sign) for sign, figure in _NUMBER.findall(extract)
             if Decimal(figure) == abs(wanted) or float(figure) == abs(float(value))}
    if signs:
        return wanted == 0 or (wanted < 0) in signs
    return value_in_extract(value, extract) and (wanted >= 0 or _MINUS_FIGURE.search(extract) is not None)


def plain(text):
    """Text of a feed or iCalendar excerpt: unfolded, entities and CDATA marks removed, spaces collapsed."""
    text = html.unescape(_TAGS.sub("", _FOLD.sub("", text)))
    text = text.replace("\\,", ",").replace("\\;", ";")
    return _SPACES.sub(" ", html.unescape(text)).strip()


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _https(url):
    parts = urlsplit(url) if isinstance(url, str) else None
    return parts is not None and parts.scheme == "https" and bool(parts.netloc)


# --- one item -------------------------------------------------------------------------

class Proofs:
    """Documents of a bundle and their texts, read once from the raw store."""

    def __init__(self, documents, store, cfg, asof):
        self.documents = {d["sha256"]: d for d in documents}
        self.store, self.cfg, self.asof = store, universe(cfg), asof
        self._texts = {}

    def document(self, item, where):
        sha = item.get("document")
        if sha not in self.documents or not self.store.has(sha):
            raise ValueError(where + " : document absent du bundle ou du magasin brut (" + str(sha) + ")")
        return self.documents[sha]

    def text(self, sha):
        if sha not in self._texts:
            self._texts[sha] = self.store.text(sha)
        return self._texts[sha]

    def extract(self, item, where):
        """The extract of the item, found word for word in its document."""
        self.document(item, where)
        extract = item.get("extract")
        if not _text(extract):
            raise ValueError(where + " : extrait absent (extract)")
        if extract not in self.text(item["document"]):
            raise ValueError(where + " : extrait introuvable dans le document")
        return extract


def _published(item, where):
    """(published time, or Paris day, or None; precision) of a document or an item."""
    precision = item.get("published_precision")
    if precision not in PUBLISHED_PRECISIONS:
        raise ValueError(where + " : précision de publication (published_precision) absente ou inconnue")
    if precision == "unknown":
        if item.get("published_at") is not None:
            raise ValueError(where + " : published_at présent avec une précision inconnue")
        return None, precision
    value = item.get("published_at")
    return (publication_day(value) if precision == "date" else parse_time(value)), precision


def _after(moment, reference):
    """True when a time, or a Paris day, comes after ``reference``."""
    if isinstance(moment, datetime):
        return moment > reference
    return moment is not None and moment > reference.astimezone(PARIS).date()


def _check_marked(item, moments, proofs, where):
    """Whatever comes after the cutoff carries ``after_cutoff``: it stays in the bundle, unused."""
    flag = item.get("after_cutoff", False)
    if not isinstance(flag, bool):
        raise ValueError(where + " : after_cutoff doit être un booléen")
    if not flag and any(_after(m, proofs.asof) for m in moments):
        raise ValueError(where + " : postérieur à l'heure d'arrêt et non marqué (after_cutoff)")


def _check_contract(item, where):
    if item["data_type"] not in CONTRACT_TYPES:
        return
    month = (item.get("contract") or {}).get("month")
    if not isinstance(month, str) or not _MONTH.fullmatch(month):
        raise ValueError(where + " : échéance du contrat (contract.month) obligatoire")


def check_observation(item, proofs):
    where = "Observation " + str(item.get("instrument"))
    spec = instrument_spec(item.get("instrument"), proofs.cfg)
    if not spec:
        raise ValueError(where + " : instrument absent de la configuration")
    if not _number(item.get("value")):
        raise ValueError(where + " : valeur non numérique")
    if item.get("unit") != spec["unit"]:
        raise ValueError(where + " : unité différente de la configuration (" + str(item.get("unit")) + ")")
    if item.get("data_type") not in DATA_TYPES:
        raise ValueError(where + " : type de donnée (data_type) inconnu")
    if item.get("asof_precision") not in TIME_PRECISIONS:
        raise ValueError(where + " : précision de l'heure (asof_precision) inconnue")
    _check_contract(item, where)
    observed = parse_time(item.get("observed_at"))
    published, _ = _published(item, where) if "published_precision" in item else (None, "unknown")
    _check_marked(item, (observed, published), proofs, where)
    if observed > parse_time(proofs.document(item, where)["retrieved_at"]) and not item.get("after_cutoff"):
        raise ValueError(where + " : collecte antérieure à l'observation")
    if not quotes_value(item["value"], proofs.extract(item, where)):
        raise ValueError(where + " : valeur introuvable dans l'extrait")


def check_headline(item, proofs):
    where = "Communiqué " + str(item.get("title"))
    extract = proofs.extract(item, where)
    if not _text(item.get("title")) or item["title"] not in plain(extract):
        raise ValueError(where + " : titre introuvable dans l'extrait")
    if not _text(item.get("publisher")) or not _text(item.get("lang")):
        raise ValueError(where + " : éditeur (publisher) et langue (lang) obligatoires")
    if not _https(item.get("url")):
        raise ValueError(where + " : URL HTTPS obligatoire")
    published, _ = _published(item, where)
    _check_marked(item, (published,), proofs, where)


def _event_days(item, where):
    """Days an event may be written with: ``date``, or ``start`` in its own zone, in UTC and in Paris."""
    start, day = item.get("start"), item.get("date")
    if (start is None) == (day is None):
        raise ValueError(where + " : une heure (start) ou une date (date), l'une des deux")
    if not isinstance(item.get("time_verified"), bool) or (item["time_verified"] and start is None):
        raise ValueError(where + " : time_verified demande une heure (start)")
    try:
        if start is None:
            return {date.fromisoformat(day)}
        moment = parse_time(start)
        return {moment.date(), moment.astimezone(timezone.utc).date(), moment.astimezone(PARIS).date()}
    except (ValueError, TypeError) as exc:
        raise ValueError(where + " : date invalide") from exc


def check_calendar(item, proofs):
    where = "Agenda " + str(item.get("title"))
    extract = proofs.extract(item, where)
    if not _text(item.get("title")) or item["title"] not in plain(extract):
        raise ValueError(where + " : titre introuvable dans l'extrait")
    days = _event_days(item, where)
    if not any(day.isoformat() in extract or day.strftime("%Y%m%d") in extract for day in days):
        raise ValueError(where + " : date introuvable dans l'extrait")
    if not _text(item.get("publisher")) or not _text(item.get("zone")):
        raise ValueError(where + " : éditeur (publisher) et zone obligatoires")
    if item.get("importance") not in IMPORTANCE:
        raise ValueError(where + " : importance doit valoir high, medium ou low")
    if not _https(item.get("url")):
        raise ValueError(where + " : URL HTTPS obligatoire")


def check_statistic(item, proofs):
    where = "Statistique " + str(item.get("id"))
    for key in ("id", "indicator", "zone", "period", "unit"):
        if not _text(item.get(key)):
            raise ValueError(where + " : champ " + key + " obligatoire")
    if not isinstance(item.get("decimals"), int) or isinstance(item["decimals"], bool):
        raise ValueError(where + " : décimales (decimals) entières obligatoires")
    if not _number(item.get("actual")):
        raise ValueError(where + " : valeur réalisée (actual) non numérique")
    extract = proofs.extract(item, where)
    if item["period"] not in extract:
        raise ValueError(where + " : période introuvable dans l'extrait")
    for key in ("actual", "previous"):
        if item.get(key) is not None and not (_number(item[key]) and quotes_value(item[key], extract)):
            raise ValueError(where + " : valeur introuvable dans l'extrait (" + key + ")")
    released, vintage = parse_time(item.get("released_at")), parse_time(item.get("vintage"))
    if released > vintage:
        raise ValueError(where + " : publication (released_at) postérieure au millésime (vintage)")
    _check_marked(item, (released, vintage), proofs, where)


def check_series(item, proofs):
    """A price series: what it is and the archived document that holds its rows, never the rows."""
    where = "Série " + str(item.get("ticker") or item.get("name") or item.get("instrument"))
    proofs.document(item, where)
    code = item.get("instrument")
    if code is not None and not instrument_spec(code, proofs.cfg):
        raise ValueError(where + " : instrument absent de la configuration (" + str(code) + ")")
    if item.get("kind") not in SERIES_KINDS:
        raise ValueError(where + " : nature de la série (kind) inconnue (" + str(item.get("kind")) + ")")
    if item.get("data_type") is not None and item["data_type"] not in DATA_TYPES:
        raise ValueError(where + " : type de donnée (data_type) inconnu")
    if "rows" in item:
        raise ValueError(where + " : les lignes restent dans le document archivé, pas dans le bundle")


ITEM_CHECKS = {"observations": check_observation, "series": check_series, "headlines": check_headline,
               "calendar": check_calendar, "statistics": check_statistic}


def identity(kind, item):
    """What makes two items of a list the same one. A headline is the same whatever the feed it was read in."""
    if kind == "observations":
        return item["collector"], item["instrument"], item["data_type"], item["observed_at"]
    if kind == "statistics":
        return item["collector"], item["id"], item["period"]
    if kind == "headlines":
        return (item["url"],)
    if kind == "calendar":
        return item["collector"], item["title"], item.get("start") or item.get("date")
    return item["collector"], item.get("ticker"), item.get("kind"), item.get("field"), item["document"]


# --- the whole bundle --------------------------------------------------------------------

def _check_shape(bundle):
    if not isinstance(bundle, dict) or bundle.get("bundle_version") != BUNDLE_VERSION:
        version = bundle.get("bundle_version") if isinstance(bundle, dict) else None
        raise ValueError("Version de bundle inconnue : " + str(version))
    for key in ("edition", "run"):
        if not isinstance(bundle.get(key), dict):
            raise ValueError("Bundle : bloc " + key + " absent")
    for key in _LISTS + ("series",):
        found = bundle.get(key, [] if key == "series" else None)
        if not isinstance(found, list) or not all(isinstance(x, dict) for x in found):
            raise ValueError("Bundle : liste " + key + " absente ou invalide")


def _items(bundle, key):
    """Items of a list; ``series`` may be absent from an earlier bundle."""
    return bundle.get(key) or []


def _check_edition(bundle):
    """The cutoff; it agrees with the identifier and with the edition date."""
    edition = bundle["edition"]
    if edition.get("timezone") != "Europe/Paris":
        raise ValueError("Bundle : fuseau de référence Europe/Paris obligatoire")
    asof = parse_time(edition.get("asof"))
    paris = asof.astimezone(PARIS)
    if edition.get("date") != paris.date().isoformat():
        raise ValueError("Bundle : date d'édition différente du jour de l'heure d'arrêt")
    found = _ID.fullmatch(str(bundle.get("bundle_id")))
    if not found or found.group(1) != edition["date"] or found.group(2) != paris.strftime("%H%M"):
        raise ValueError("Bundle : identifiant (bundle_id) invalide : " + str(bundle.get("bundle_id")))
    return asof


def _check_run(run, asof):
    started, ended = parse_time(run.get("started_at")), parse_time(run.get("ended_at"))
    if started > ended:
        raise ValueError("Bundle : collecte incohérente (started_at > ended_at)")
    if started < asof:
        raise ValueError("Bundle : collecte commencée avant l'heure d'arrêt")
    if not _text(run.get("code_version")) or not str(run.get("config_hash")).startswith("sha256:"):
        raise ValueError("Bundle : code_version et config_hash obligatoires")
    return started, ended


def _check_collectors(bundle):
    ids = [c.get("id") for c in bundle["collectors"]]
    if len(set(ids)) != len(ids) or not all(_text(i) for i in ids):
        raise ValueError("Bundle : collecteurs sans identifiant ou en double")
    for c in bundle["collectors"]:
        if c.get("status") not in STATUS_WORDS:
            raise ValueError("Collecteur " + c["id"] + " : statut inconnu (" + str(c.get("status")) + ")")
    for key in ("documents", "log") + ITEM_LISTS:
        for item in _items(bundle, key):
            if item.get("collector") not in ids:
                raise ValueError("Bundle : collecteur inconnu dans " + key
                                 + " (" + str(item.get("collector")) + ")")


def check_document(doc, store, window):
    """One archived document, read inside the collection window."""
    sha = str(doc.get("sha256"))
    where = "Document " + sha[:8]
    if not store.has(sha):
        raise ValueError(where + " : absent du magasin brut")
    store.get(sha)
    for key in _DOCUMENT_TEXTS:
        if not _text(doc.get(key)):
            raise ValueError(where + " : champ " + key + " obligatoire")
    if not _https(doc.get("url")):
        raise ValueError(where + " : URL HTTPS obligatoire")
    if doc.get("kind") not in SOURCE_KINDS:
        raise ValueError(where + " : type (kind) inconnu")
    retrieved = parse_time(doc.get("retrieved_at"))
    if not window[0] <= retrieved <= window[1]:
        raise ValueError(where + " : consultation hors de la fenêtre de collecte")
    published, _ = _published(doc, where)
    if _after(published, retrieved):
        raise ValueError(where + " : consulté avant sa publication")


def _check_unique(items, key, label):
    seen = set()
    for item in items:
        ident = key(item)
        if ident in seen:
            raise ValueError(label + " en double : " + " ".join(str(part) for part in ident))
        seen.add(ident)


def _check_cross(check, bundle, proofs):
    """A cross-check rests on its own document and on the same instrument, type and day as an observation."""
    where = "Recoupement " + str(check.get("instrument"))
    if not _number(check.get("value")):
        raise ValueError(where + " : valeur (value) absente")
    doc = proofs.document(check, where)
    if check.get("source_id") != doc["source_id"]:
        raise ValueError(where + " : source_id différent de celui du document")
    extract = proofs.extract(check, where) if "extract" in check else proofs.text(check["document"])
    if not quotes_value(check["value"], extract):
        raise ValueError(where + " : valeur introuvable dans le document")
    when = parse_time(check.get("asof"))
    if when > proofs.asof:
        raise ValueError(where + " : observé après l'heure d'arrêt")
    same = [o for o in bundle["observations"]
            if o["instrument"] == check.get("instrument") and o["document"] != check["document"]
            and o["data_type"] == check.get("data_type", o["data_type"])
            and parse_time(o["observed_at"]).date() == when.date()]
    if not same:
        raise ValueError(where + " : aucune observation du même instrument, du même type et du même jour")
    unit = instrument_spec(check["instrument"], proofs.cfg)["unit"]
    if check.get("agrees") is not agrees(check["value"], same[0]["value"], unit, proofs.cfg):
        raise ValueError(where + " : agrees différent de la comparaison calculée")


def _warnings(bundle):
    out = []
    for c in bundle["collectors"]:
        if c["status"] in ("partial", "failed"):
            out.append("collecteur " + c["id"] + " : " + STATUS_WORDS[c["status"]] + " ("
                       + ("; ".join(str(e) for e in c.get("errors") or []) or "aucune donnée") + ")")
            if c.get("critical") and c["status"] == "failed":
                out.append("source critique indisponible : " + str(c.get("source_id")))
    if not any(not o.get("after_cutoff") for o in bundle["observations"]):
        out.append("aucune observation de marché utilisable à l'heure d'arrêt")
    marked = sum(1 for key in ITEM_LISTS for i in _items(bundle, key) if i.get("after_cutoff"))
    if marked:
        out.append(str(marked) + " élément(s) postérieur(s) à l'heure d'arrêt, conservé(s) sans être utilisé(s)")
    return out


def validate_bundle(bundle, store, cfg):
    """Quality warnings of a valid bundle; ``ValueError`` (French) when a rule is broken."""
    _check_shape(bundle)
    asof = _check_edition(bundle)
    window = _check_run(bundle["run"], asof)
    _check_collectors(bundle)
    for doc in bundle["documents"]:
        check_document(doc, store, window)
    _check_unique(bundle["documents"], lambda d: (d["sha256"],), "Document")
    proofs = Proofs(bundle["documents"], store, cfg, asof)
    for key, check in ITEM_CHECKS.items():
        for item in _items(bundle, key):
            check(item, proofs)
    for key, label in (("observations", "Observation"), ("statistics", "Statistique")):
        _check_unique(bundle[key], functools.partial(identity, key), label)
    for check in bundle["checks"]:
        _check_cross(check, bundle, proofs)
    check_collection_log({"collection": {"log": bundle["log"]}})
    return _warnings(bundle)


def save_bundle(bundle, path):
    """Write the bundle as JSON, in one step."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(bundle, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def load_bundle(path):
    """Read a bundle; an unknown version is refused."""
    try:
        bundle = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("Bundle illisible : " + str(path)) from exc
    _check_shape(bundle)
    return bundle
