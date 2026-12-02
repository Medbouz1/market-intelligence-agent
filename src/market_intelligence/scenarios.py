"""Risks and scenarios of schema 0.3: three paths per risk, optional probabilities.

Pure functions. ``check_scenarios`` raises ``ValueError`` with a French message on a blocking
problem and returns quality warnings; ``scenario_view`` and ``most_likely`` read a risk.
No probability is ever computed or filled in here: absent probabilities stay absent.
The readers take the edition's ``schema_version``: a block is read only from 0.3 on, the versions
whose scenarios are validated, and probabilities are shown only when they meet §2.6.
"""
from __future__ import annotations

from .engine import at_least
from .fmt import edition_day, typo
from .schema_v2 import _iso_date, _text, find_advice

SCHEMA = "0.3"
KEYS = ("central", "favorable", "adverse")
LABELS = {"central": "Scénario central", "favorable": "Scénario favorable", "adverse": "Scénario défavorable"}
MIN_RATIONALE = 20
NO_PROBABILITY_NOTE = "Probabilités non estimées : base insuffisante pour les chiffrer."
LEGACY_NOTE = "Édition antérieure au schéma 0.3 : ni scénario central ni probabilités."

_LEGACY_SIDES = (("favorable", "upside"), ("adverse", "downside"))
_RISK_TEXTS = ("title", "trigger", "invalidation", "upside", "downside")
_SCENARIO_TEXTS = ("hypothesis", "horizon", "impacts", "invalidation", "rationale")
_TEXT_LISTS = ("catalysts", "confirmations", "assets")
_OPTIONAL_TEXTS = ("impacts", "rationale")


def _probability(value):
    """True for an integer probability from 0 to 100 (booleans and floats excluded)."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100


def _justified(rationale):
    """True for a rationale of at least MIN_RATIONALE characters, surrounding spaces excluded."""
    return _text(rationale) and len(rationale.strip()) >= MIN_RATIONALE


def _risk_name(risk, n):
    title = risk.get("title")
    return "Risque « " + title.strip() + " »" if _text(title) else "Risque " + str(n + 1)


# --- validation ---------------------------------------------------------------------

def _text_list(value, field, where):
    """A list of non-empty texts (absent counts as empty); returns it."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(_text(v) for v in value):
        raise ValueError(where + " : " + field + " doit être une liste de textes non vides")
    return value


def _check_triggers(triggers, where):
    if not isinstance(triggers, list) or not triggers:
        raise ValueError(where + " : au moins un déclencheur mesurable obligatoire (triggers)")
    for n, trig in enumerate(triggers, 1):
        if not isinstance(trig, dict) or not (_text(trig.get("indicator")) and _text(trig.get("condition"))):
            raise ValueError(where + " : déclencheur " + str(n) + " incomplet (indicator et condition obligatoires)")


def _check_horizon(sc, day, where):
    if not _text(sc.get("horizon")):
        raise ValueError(where + " : horizon vide (horizon)")
    end = _iso_date(sc.get("horizon_end"))
    if end is None:
        raise ValueError(where + " : date de fin d'horizon invalide, AAAA-MM-JJ attendu (horizon_end) : "
                         + str(sc.get("horizon_end")))
    if end < day:
        raise ValueError(where + " : fin d'horizon " + end.isoformat() + " antérieure à l'édition du "
                         + day.isoformat())


def _check_source_ids(ids, sources, where):
    if ids is None:
        return
    if not isinstance(ids, list):
        raise ValueError(where + " : source_ids doit être une liste")
    unknown = [str(ref) for ref in ids if not isinstance(ref, str) or ref not in sources]
    if unknown:
        raise ValueError(where + " : source inconnue (" + ", ".join(unknown) + ")")


def _check_scenario(sc, sources, day, where):
    """Blocking rules of one scenario; returns its warnings."""
    if not isinstance(sc, dict):
        raise ValueError(where + " : objet attendu")
    if not _text(sc.get("hypothesis")):
        raise ValueError(where + " : hypothèse vide (hypothesis)")
    _check_triggers(sc.get("triggers"), where)
    if not _text(sc.get("invalidation")):
        raise ValueError(where + " : invalidation vide (invalidation)")
    _check_horizon(sc, day, where)
    for field in ("catalysts", "confirmations"):
        _text_list(sc.get(field), field, where)
    for field in _OPTIONAL_TEXTS:
        if sc.get(field) is not None and not isinstance(sc[field], str):
            raise ValueError(where + " : " + field + " doit être un texte")
    _check_source_ids(sc.get("source_ids"), sources, where)
    assets = _text_list(sc.get("assets"), "assets", where)
    return [] if assets else [where + " : actifs concernés non précisés"]


def _check_probabilities(block, where):
    """All or none; integers from 0 to 100 summing to exactly 100; each one justified."""
    given = {}
    for key in KEYS:
        value = block[key].get("probability")
        if value is None:
            continue
        if not _probability(value):
            raise ValueError(where + ", " + LABELS[key].lower() + " : probabilité entière de 0 à 100 attendue ("
                             + repr(value) + ")")
        given[key] = value
    if not given:
        return
    if len(given) < len(KEYS):
        missing = [key for key in KEYS if key not in given]
        raise ValueError(where + " : probabilités toutes renseignées ou toutes absentes (manquantes : "
                         + ", ".join(missing) + ")")
    total = sum(given.values())
    if total != 100:
        raise ValueError(where + " : somme des probabilités égale à " + str(total) + ", 100 attendu")
    for key in KEYS:
        if not _justified(block[key].get("rationale")):
            raise ValueError(where + ", " + LABELS[key].lower() + " : justification de la probabilité absente ou "
                             "trop courte (" + str(MIN_RATIONALE) + " caractères minimum, rationale)")


def _written(risk, n):
    """(path, text) of every text written for a risk and its scenarios."""
    base = "risks[" + str(n) + "]"
    for field in _RISK_TEXTS:
        yield base + "." + field, risk.get(field)
    block = risk.get("scenarios")
    for key in KEYS:
        sc = block.get(key) if isinstance(block, dict) else None
        if not isinstance(sc, dict):
            continue
        path = base + ".scenarios." + key
        for field in _SCENARIO_TEXTS:
            yield path + "." + field, sc.get(field)
        for field in _TEXT_LISTS:
            for i, text in enumerate(sc.get(field) or []):
                yield path + "." + field + "[" + str(i) + "]", text
        for i, trig in enumerate(sc.get("triggers") or []):
            for part in ("indicator", "condition"):
                yield path + ".triggers[" + str(i) + "]." + part, trig.get(part)


def _check_wording(risk, n):
    for path, text in _written(risk, n):
        word = find_advice(text) if isinstance(text, str) else None
        if word:
            raise ValueError("Recommandation interdite dans " + path + " : " + word)


def _check_risk(risk, n, sources, day):
    if not isinstance(risk, dict):
        raise ValueError("Risque " + str(n + 1) + " : objet attendu")
    where = _risk_name(risk, n)
    block = risk.get("scenarios")
    if not isinstance(block, dict):
        raise ValueError(where + " : bloc scenarios obligatoire (central, favorable, adverse)")
    unknown = [str(key) for key in block if key not in KEYS]
    if unknown:
        raise ValueError(where + " : scénario inconnu : " + ", ".join(unknown))
    warnings = []
    for key in KEYS:
        if key not in block:
            raise ValueError(where + " : " + LABELS[key].lower() + " manquant (" + key + ")")
        warnings += _check_scenario(block[key], sources, day, where + ", " + LABELS[key].lower())
    _check_probabilities(block, where)
    _check_wording(risk, n)
    return warnings


def check_scenarios(data, sources, cutoff, cfg):
    """0.3 rules of the risk scenarios. ``cutoff`` and ``cfg`` are unused (MODULE_CHECKS signature)."""
    day = edition_day(data["edition"]["asof"])
    warnings = []
    for n, risk in enumerate(data["risks"]):
        warnings += _check_risk(risk, n, sources, day)
    return warnings


# --- reading ------------------------------------------------------------------------

def _probabilities(risk, schema_version):
    """{key: probability} of a 0.3 risk meeting §2.6 (integers, sum 100, each justified), else None."""
    block = risk.get("scenarios")
    if not at_least(schema_version, SCHEMA) or not isinstance(block, dict):
        return None
    if not all(isinstance(block.get(key), dict) for key in KEYS):
        return None
    values = {key: block[key].get("probability") for key in KEYS}
    if not all(_probability(v) for v in values.values()) or sum(values.values()) != 100:
        return None
    if not all(_justified(block[key].get("rationale")) for key in KEYS):
        return None
    return values


def most_likely(risk, schema_version):
    """Key of the most probable scenario; None before 0.3, when not quantified or tied at the top."""
    values = _probabilities(risk, schema_version)
    if values is None:
        return None
    top = max(values.values())
    leaders = [key for key in KEYS if values[key] == top]
    return leaders[0] if len(leaders) == 1 else None


def _t(text):
    return typo(text) if _text(text) else None


def _texts(values):
    return [typo(v) for v in values or [] if _text(v)]


def _trigger_texts(triggers):
    """« indicateur : condition » for each complete trigger."""
    return [typo(t["indicator"].strip() + " : " + t["condition"].strip()) for t in triggers or []
            if isinstance(t, dict) and _text(t.get("indicator")) and _text(t.get("condition"))]


def _entry(key, sc, probability=None):
    """Display-ready scenario: French typography applied, absent texts None, absent lists empty.

    ``probability`` is the checked value, never the raw field of the snapshot.
    """
    return {
        "key": key, "label": LABELS[key], "hypothesis": _t(sc.get("hypothesis")),
        "catalysts": _texts(sc.get("catalysts")),
        "triggers": _trigger_texts(sc.get("triggers")),
        "horizon": _t(sc.get("horizon")), "horizon_end": sc.get("horizon_end"),
        "assets": _texts(sc.get("assets")), "impacts": _t(sc.get("impacts")),
        "confirmations": _texts(sc.get("confirmations")), "invalidation": _t(sc.get("invalidation")),
        "probability": probability, "rationale": _t(sc.get("rationale")),
        "source_ids": list(sc.get("source_ids") or []),
    }


def _legacy_entries(risk):
    """Favorable and adverse paths of a 0.1/0.2 risk, from upside and downside only."""
    return [_entry(key, {"hypothesis": risk.get(field)}) for key, field in _LEGACY_SIDES if _text(risk.get(field))]


def _entries(block, values):
    """The scenarios of a 0.3 block, with their probability only when the set is valid."""
    return [_entry(key, block[key], values[key] if values else None)
            for key in KEYS if isinstance(block.get(key), dict)]


def scenario_view(risk, schema_version):
    """Presentation of a risk and its scenarios.

    Before 0.3 (or without block) only upside/downside are mapped: a block found in an earlier
    edition was never validated, so it is ignored.
    """
    block = risk.get("scenarios")
    legacy = not at_least(schema_version, SCHEMA) or not isinstance(block, dict)
    values = _probabilities(risk, schema_version)
    scenarios = _legacy_entries(risk) if legacy else _entries(block, values)
    given = values is not None
    return {
        "title": _t(risk.get("title")), "trigger": _t(risk.get("trigger")),
        "invalidation": _t(risk.get("invalidation")), "legacy": legacy,
        "probabilities_given": given,
        "note": None if given else (LEGACY_NOTE if legacy else NO_PROBABILITY_NOTE),
        "scenarios": scenarios,
    }
