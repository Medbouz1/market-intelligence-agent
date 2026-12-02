"""Macro releases of schema 0.3 (``releases``): checks, surprises and display rows.

The code computes two separate quantities, each displayed with the mention « calculé »:

- the surprise: realised value minus the market consensus;
- the change over the period: realised value minus the revised previous value, else the previous one.

Both are the gap between the figures shown: each term is first rounded half-up to the release
``decimals``, so two equal figures never show a non-zero gap. A value carrying more decimals than
shown is flagged by a warning.

Rule of reading: « une amélioration par rapport au précédent n'est pas une surprise ;
seule compte l'attente du marché ».

Pure functions, no I/O. A blocking problem raises ``ValueError`` with a French message;
quality warnings are returned as lists of strings. No value is ever estimated: a missing
term gives ``None``, never a guess.
"""
from __future__ import annotations

import copy
import math
import re
from datetime import date, datetime, time
from decimal import Decimal

from .engine import parse_time
from .fmt import NB, PARIS, _round, number
from .schema_v2 import find_advice

RELEASE_STATUS = {"published", "upcoming"}
IMPORTANCE = {"high", "medium", "low"}
INTERPRETATION_KINDS = {"interpretation", "hypothesis"}
DEFAULT_DECIMALS = 1
MAX_DECIMALS = 4
CALCULATED = "(calculé)"

_REQUIRED_TEXTS = ("indicator", "zone", "period", "unit")
_OPTIONAL_TEXTS = ("why_it_matters", "higher_means")
_WRITTEN_BLOCKS = ("priced_in", "reaction", "interpretation")
_STATUS_LABEL = {"published": "publié", "upcoming": "à venir"}
_STATUS_RANK = {"published": 0, "upcoming": 1}
_IMPORTANCE_RANK = {"high": 0, "medium": 1, "low": 2}


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _number(value):
    """A finite int or float: json.loads lets NaN and Infinity through, bool is not a number."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _known(ref, sources):
    return isinstance(ref, str) and ref in sources


def _decimals(release):
    """Displayed decimals of the release (1 when absent or null)."""
    value = release.get("decimals")
    return DEFAULT_DECIMALS if value is None else value


def _time(value, where, field):
    """ISO 8601 time with a time zone, or ValueError naming the field."""
    try:
        return parse_time(value)
    except ValueError as exc:
        raise ValueError(where + " : " + field + " invalide (ISO 8601 avec fuseau attendu)") from exc


# --- checks ---------------------------------------------------------------------------

def _release_id(item, n, seen):
    """Id of the n-th entry: an object with a non-empty id not seen before."""
    if not isinstance(item, dict):
        raise ValueError("Publications macro, entrée " + str(n) + " : objet attendu")
    rid = item.get("id")
    if not _text(rid):
        raise ValueError("Publications macro, entrée " + str(n) + " : identifiant (id) absent")
    if rid in seen:
        raise ValueError("Publications macro : identifiant en double : " + rid)
    return rid


def _check_labels(release, where):
    """Required labels, optional texts that are texts (else they skip the advice guard), sensitive assets."""
    for field in _REQUIRED_TEXTS:
        if not _text(release.get(field)):
            raise ValueError(where + " : champ " + field + " vide")
    for field in _OPTIONAL_TEXTS:
        if release.get(field) is not None and not isinstance(release[field], str):
            raise ValueError(where + " : " + field + " : texte attendu")
    assets = release.get("sensitive_assets")
    if assets is not None and (not isinstance(assets, list) or not all(_text(a) for a in assets)):
        raise ValueError(where + " : sensitive_assets : liste de libellés non vides attendue")


def _check_fields(release, where):
    """Labels, decimals, status, importance and numeric previous values."""
    _check_labels(release, where)
    d = _decimals(release)
    if not isinstance(d, int) or isinstance(d, bool) or not 0 <= d <= MAX_DECIMALS:
        raise ValueError(where + " : decimals doit être un entier de 0 à 4")
    status = release.get("status")
    if not isinstance(status, str) or status not in RELEASE_STATUS:
        raise ValueError(where + " : statut inconnu (" + str(status) + "), published ou upcoming attendu")
    importance = release.get("importance")
    if not isinstance(importance, str) or importance not in IMPORTANCE:
        raise ValueError(where + " : importance doit valoir high, medium ou low")
    for field in ("previous", "revised_previous"):
        if release.get(field) is not None and not _number(release[field]):
            raise ValueError(where + " : " + field + " non numérique")


def _check_published(release, where, sources, cutoff):
    """(release time, warnings) of a published release: numeric value, time before the cutoff,
    known source read in full (§2.2: a realised value never rests on a summary)."""
    if not _number(release.get("actual")):
        raise ValueError(where + " : valeur réalisée (actual) numérique obligatoire")
    if not _text(release.get("released_at")):
        raise ValueError(where + " : date de publication (released_at) obligatoire")
    released = _time(release["released_at"], where, "released_at")
    if released > cutoff:
        raise ValueError(where + " : publication postérieure au cutoff (released_at " + release["released_at"] + ")")
    sid = release.get("source_id")
    if not _known(sid, sources):
        raise ValueError(where + " : source de la valeur réalisée inconnue (" + str(sid) + ")")
    if sources[sid].get("read_mode") == "summary":
        raise ValueError(where + " : source " + sid + " lue en résumé : relire le texte brut")
    warnings = []
    kind = sources[sid].get("kind")
    if kind != "official":
        warnings.append(where + " : valeur réalisée non officielle (source " + sid + ", type " + str(kind) + ")")
    if release.get("previous") is None:
        warnings.append(where + " : valeur précédente absente (previous)")
    return released, warnings


def _check_unknown_figure(release, where):
    """Before the release, no market reaction and no reading of the figure: at most a hypothesis."""
    if release.get("actual") is not None:
        raise ValueError(where + " : publication à venir avec une valeur réalisée (actual doit être null)")
    if release.get("reaction") is not None:
        raise ValueError(where + " : publication à venir : réaction de marché impossible (reaction)")
    reading = release.get("interpretation")
    if isinstance(reading, dict) and reading.get("kind") != "hypothesis":
        raise ValueError(where + " : publication à venir : interprétation impossible, "
                         "hypothèse (kind hypothesis) seulement")


def _check_upcoming(release, where, sources):
    """An upcoming release has no realised value nor reaction; its time and source are checked when given."""
    _check_unknown_figure(release, where)
    if release.get("scheduled_at") is not None:
        _time(release["scheduled_at"], where, "scheduled_at")
    sid = release.get("source_id")
    if sid is not None and not _known(sid, sources):
        raise ValueError(where + " : source inconnue (" + str(sid) + ")")
    return []


def _check_range(bounds, value, where):
    """Optional [low, high] range of the forecasts, containing the consensus."""
    if bounds is None:
        return
    if not isinstance(bounds, (list, tuple)) or len(bounds) != 2 or not all(_number(b) for b in bounds):
        raise ValueError(where + " : consensus : fourchette (range) [bas, haut] de deux nombres attendue")
    if not bounds[0] <= value <= bounds[1]:
        raise ValueError(where + " : consensus : fourchette (range) incohérente, bas ≤ consensus ≤ haut attendu")


def last_reading(cutoff):
    """Latest time at which the collection may read an upcoming consensus; later, the edition is « reconstituée »."""
    from .view_final import LATE_COLLECTION          # not at import time: the collection does not load the display
    return cutoff + LATE_COLLECTION


def _reading_end(data, cutoff):
    """Latest time at which an upcoming consensus may be read: the cutoff, or the end of the collection (up to
    ``last_reading``) in the automated pipeline, which starts at the cutoff."""
    edition = data.get("edition") if isinstance(data.get("edition"), dict) else {}
    production, collection = edition.get("production"), edition.get("collection")
    if not (isinstance(production, dict) and production.get("pipeline") == "automated" and isinstance(collection, dict)):
        return cutoff
    try:
        return max(cutoff, min(parse_time(collection["ended_at"]), last_reading(cutoff)))
    except (KeyError, TypeError, ValueError, AttributeError):       # the edition checks say why
        return cutoff


def _too_late(release, asof, where, limits):
    """True when an upcoming consensus is dated after what the edition may know: after the cutoff, or, for a
    reading of the automated collection, after its end or after the scheduled time."""
    cutoff, end = limits
    scheduled = release.get("scheduled_at")
    before = scheduled is None or asof <= _time(scheduled, where, "scheduled_at")
    return asof > (end if before else cutoff)


def _consensus_moment(text, where):
    """Time of a consensus; one dated by its day alone counts until the end of that day in Paris."""
    if not (isinstance(text, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", text)):
        return _time(text, where, "consensus : asof")
    try:
        return datetime.combine(date.fromisoformat(text), time(23, 59, 59), PARIS)
    except ValueError as exc:
        raise ValueError(where + " : consensus : asof invalide (date ou heure ISO 8601 attendue)") from exc


def _consensus_date(release, where, released, limits):
    """Warnings on the consensus date: undated, after the release, or too late if upcoming."""
    cons = release["consensus"]
    if cons.get("asof") is None:
        return [where + " : consensus non daté (antériorité à la publication non vérifiable)"]
    asof = _consensus_moment(cons["asof"], where)
    if released is not None and asof > released:
        return [where + " : consensus daté après la publication (asof " + cons["asof"] + ")"]
    if released is None and _too_late(release, asof, where, limits):
        return [where + " : consensus daté après le cutoff (asof " + cons["asof"] + ")"]
    return []


def _check_consensus(release, where, sources, released, limits):
    """Optional consensus: numeric value, known source, coherent range, dated before the release.

    The surprise rests on it: a source read in summary is flagged (not blocked, it is no realised value)."""
    cons = release.get("consensus")
    if cons is None:
        return []
    if not isinstance(cons, dict):
        raise ValueError(where + " : consensus : objet attendu")
    if not _number(cons.get("value")):
        raise ValueError(where + " : consensus : valeur numérique obligatoire")
    sid = cons.get("source_id")
    if not _known(sid, sources):
        raise ValueError(where + " : consensus sans source connue (" + str(sid) + ")")
    _check_range(cons.get("range"), cons["value"], where)
    warnings = _consensus_date(release, where, released, limits)
    if sources[sid].get("read_mode") == "summary":
        warnings.append(where + " : consensus : source " + sid
                        + " lue en résumé (surprise à confirmer sur le texte brut)")
    return warnings


def _more_precise(value, decimals):
    """True for a number carrying more decimals than shown (4.15 with 1 decimal; 4.0 with 0 is not)."""
    return _number(value) and Decimal(str(value)).normalize().as_tuple().exponent < -decimals


def _numeric_fields(release):
    """(field, values) of every figure shown for a release, once its fields are checked."""
    cons = release.get("consensus") or {}
    yield "actual", [release.get("actual")]
    yield "previous", [release.get("previous")]
    yield "revised_previous", [release.get("revised_previous")]
    yield "consensus.value", [cons.get("value")]
    yield "consensus.range", list(cons.get("range") or [])


def _check_precision(release, where):
    """Warnings for figures more precise than ``decimals``: rounded on display and in the computed gaps."""
    d = _decimals(release)
    warnings = []
    for field, values in _numeric_fields(release):
        if any(_more_precise(v, d) for v in values):
            warnings.append(where + " : " + field + " : valeur plus précise que decimals ("
                            + ", ".join(str(v) for v in values) + ", decimals = " + str(d)
                            + ") : arrondie à l'affichage et dans les écarts calculés")
    return warnings


def _check_block_sources(block, field, where, sources):
    """Known source_ids, at least one unless the block is an interpretation of kind hypothesis."""
    ids = block.get("source_ids")
    ids = [] if ids is None else ids
    if not isinstance(ids, list):
        raise ValueError(where + " : " + field + " : source_ids : liste attendue")
    if not ids and not (field == "interpretation" and block.get("kind") == "hypothesis"):
        raise ValueError(where + " : " + field + " : source obligatoire (source_ids)")
    unknown = [str(ref) for ref in ids if not _known(ref, sources)]
    if unknown:
        raise ValueError(where + " : " + field + " : source inconnue (" + ", ".join(unknown) + ")")


def _check_written(release, where, sources):
    """priced_in, reaction and interpretation: optional objects with a text and their sources."""
    for field in _WRITTEN_BLOCKS:
        block = release.get(field)
        if block is None:
            continue
        if not isinstance(block, dict):
            raise ValueError(where + " : " + field + " : objet attendu")
        if field == "interpretation" and block.get("kind") not in INTERPRETATION_KINDS:
            raise ValueError(where + " : interpretation : nature (kind) interpretation ou hypothesis attendue")
        if not _text(block.get("text")):
            raise ValueError(where + " : " + field + " : texte vide")
        _check_block_sources(block, field, where, sources)


def _written_texts(release):
    """(field, text) of every text written by the collector."""
    yield "why_it_matters", release.get("why_it_matters")
    yield "higher_means", release.get("higher_means")
    for field in _WRITTEN_BLOCKS:
        block = release.get(field)
        if isinstance(block, dict):
            yield field + ".text", block.get("text")


def _check_wording(release, where):
    """No buy or sell wording in any written text."""
    for field, text in _written_texts(release):
        word = find_advice(text) if isinstance(text, str) else None
        if word:
            raise ValueError(where + " : recommandation interdite (" + field + ") : " + word)


def _check_release(release, where, sources, limits):
    _check_fields(release, where)
    if release["status"] == "published":
        released, warnings = _check_published(release, where, sources, limits[0])
    else:
        released, warnings = None, _check_upcoming(release, where, sources)
    warnings += _check_consensus(release, where, sources, released, limits)
    _check_written(release, where, sources)
    _check_wording(release, where)
    return warnings + _check_precision(release, where)


def check_releases(data, sources, cutoff, cfg):
    """Check the ``releases`` block; ``sources`` maps id → source, ``cutoff`` is the edition time.

    ``cfg`` completes the signature shared by the 0.3 module checks; no rule here depends on it.
    """
    block = data.get("releases") or []
    if not isinstance(block, list):
        raise ValueError("Publications macro (releases) : liste attendue")
    warnings, seen, limits = [], set(), (cutoff, _reading_end(data, cutoff))
    for n, item in enumerate(block, 1):
        rid = _release_id(item, n, seen)
        seen.add(rid)
        warnings += _check_release(item, "Publication " + rid, sources, limits)
    return warnings


# --- computed quantities ---------------------------------------------------------------

def _shown(value, decimals):
    """The figure as displayed: rounded half-up to ``decimals`` on its decimal value."""
    return Decimal(str(_round(value, decimals)))


def _difference(a, b, decimals):
    """Gap between the shown figures of a and b, exact on decimals; None when a term is missing."""
    if not (_number(a) and _number(b)):
        return None
    return _round(_shown(a, decimals) - _shown(b, decimals), decimals) + 0.0     # + 0.0 turns −0.0 into 0.0


def _consensus_value(release):
    cons = release.get("consensus")
    return cons.get("value") if isinstance(cons, dict) else None


def surprise(release):
    """Realised value minus the consensus, both as shown (``decimals``); None when either is missing."""
    return _difference(release.get("actual"), _consensus_value(release), _decimals(release))


def change_vs_previous(release):
    """Realised value minus the revised previous value (the previous one when not revised)."""
    revised = release.get("revised_previous")
    base = release.get("previous") if revised is None else revised
    return _difference(release.get("actual"), base, _decimals(release))


# --- display rows ----------------------------------------------------------------------

def _value_text(value, decimals):
    return number(value, decimals) if _number(value) else None


def _consensus_text(release, decimals):
    """« 4,2 (4,0–4,3) »: the consensus and, when given, the range of the forecasts."""
    cons = release.get("consensus")
    if not isinstance(cons, dict) or not _number(cons.get("value")):
        return None
    text = number(cons["value"], decimals)
    bounds = cons.get("range")
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2 and all(_number(b) for b in bounds):
        text += " (" + number(bounds[0], decimals) + "–" + number(bounds[1], decimals) + ")"
    return text


def _previous_text(release, decimals):
    """« 4,0 », or « 4,0, révisé 3,9 » when the previous value was revised."""
    previous = _value_text(release.get("previous"), decimals)
    revised = _value_text(release.get("revised_previous"), decimals)
    if revised is None:
        return previous
    return (previous + ", " if previous else "") + "révisé " + revised


def _calculated_text(value, unit, decimals):
    """Signed computed difference with its unit (« pt » for a rate in %) and the mention « calculé »."""
    if value is None:
        return None
    word = "pt" if unit == "%" else (unit or "")
    return number(value, decimals, sign=True) + (NB + word if word else "") + " " + CALCULATED


def _direction(value):
    """Sign of the surprise between shown figures: 0 exactly when actual and consensus show the same."""
    return None if value is None else (value > 0) - (value < 0)


def _source_ids(release):
    """Every cited source id, without duplicates, in order: value, consensus, written blocks."""
    cons = release.get("consensus")
    refs = [release.get("source_id"), cons.get("source_id") if isinstance(cons, dict) else None]
    for field in _WRITTEN_BLOCKS:
        block = release.get(field)
        if isinstance(block, dict):
            refs += block.get("source_ids") or []
    out = []
    for ref in refs:
        if _text(ref) and ref not in out:
            out.append(ref)
    return out


def _copy(block):
    return copy.deepcopy(block) if isinstance(block, dict) else None


def _row(release):
    decimals, unit, status = _decimals(release), release.get("unit"), release.get("status")
    value = surprise(release)
    return {
        "id": release.get("id"), "indicator": release.get("indicator"),
        "zone": release.get("zone"), "period": release.get("period"),
        "status_label": _STATUS_LABEL.get(status),
        "when": release.get("released_at" if status == "published" else "scheduled_at") or None,
        "unit": unit,
        "actual_text": _value_text(release.get("actual"), decimals),
        "consensus_text": _consensus_text(release, decimals),
        "previous_text": _previous_text(release, decimals),
        "surprise_value": value,
        "surprise_text": _calculated_text(value, unit, decimals),
        "surprise_direction": _direction(value),
        "delta_text": _calculated_text(change_vs_previous(release), unit, decimals),
        "higher_means": release.get("higher_means"),
        "importance": release.get("importance"),
        "why": release.get("why_it_matters"),
        "sensitive": list(release.get("sensitive_assets") or []),
        "priced_in": _copy(release.get("priced_in")),
        "reaction": _copy(release.get("reaction")),
        "interpretation": _copy(release.get("interpretation")),
        "source_ids": _source_ids(release),
    }


def _rank(release):
    return (_STATUS_RANK.get(release.get("status"), len(_STATUS_RANK)),
            _IMPORTANCE_RANK.get(release.get("importance"), len(_IMPORTANCE_RANK)))


def release_rows(releases):
    """Display rows of validated releases: published before upcoming, high importance first,
    input order otherwise. Texts use French numbers; computed differences say « calculé »."""
    return [_row(release) for release in sorted(releases or [], key=_rank)]
