"""The three risks and their scenarios: measurable triggers, allowed horizons, probabilities only on a cited base."""
from __future__ import annotations

from decimal import Decimal

from ..config import instrument_spec
from ..engine import MARKETS
from ..scenarios import KEYS, LABELS, MIN_RATIONALE, _check_risk
from . import categories
from .blocks_base import text_errors, unknown_refs
from .grounding import plain, squash
from .prose import has_future
from .router import GROUNDING, INVALID

NO_PROBABILITY = -1
_TEXTS = ("hypothesis", "horizon", "impacts", "invalidation")
_LISTS = ("catalysts", "confirmations")


# --- assets -------------------------------------------------------------------------------------

def _asset_names(ctx):
    """{plain name: name of the snapshot}: instrument codes for markets, configured names for sectors."""
    out = {}
    extended = (ctx.cfg.get("instruments") or {}).get("extended") or {}
    for code in list(MARKETS) + list(extended):
        out[plain(code)] = out[plain(instrument_spec(code, ctx.cfg)["label"])] = code
    for name in (ctx.cfg.get("sectors") or {}).get("names") or []:
        out[plain(name)] = name
    return out


def _assets(raw, ctx):
    """Assets written with the names of the edition; unknown ones are left out."""
    names = _asset_names(ctx)
    return list(dict.fromkeys(names[plain(text)] for text in raw["assets"] if plain(text) in names))


# --- probabilities ---------------------------------------------------------------------------------

def _probability_base(raw_risk, ctx):
    """True when cited forecasts (category « expectation ») give each of the three probabilities, sum 100."""
    values = [raw_risk[key]["probability"] for key in KEYS]
    if any(not 0 <= value <= 100 for value in values) or sum(values) != 100:
        return False
    for key in KEYS:
        scenario = raw_risk[key]
        entries = [ctx.dossier.entries[ref] for ref in scenario["refs"]]
        forecasts = [entry.ref for entry in entries if entry.category == categories.EXPECTATION]
        grounds = ctx.dossier.grounds(forecasts)
        known = "%" in grounds.numbers.get(Decimal(scenario["probability"]), ())
        if not forecasts or not known or len(scenario["rationale"].strip()) < MIN_RATIONALE:
            return False
    return True


# --- checks --------------------------------------------------------------------------------------------

def _prefixed(problems, where):
    return [(reason, where + " : " + text) for reason, text in problems]


def _scenario_texts(scenario):
    """(text, is a hypothesis) of a scenario."""
    for name in _TEXTS:
        if scenario[name].strip():
            yield scenario[name], name == "hypothesis"
    for name in _LISTS:
        for text in scenario[name]:
            yield text, False
    for trigger in scenario["triggers"]:
        yield trigger["indicator"] + " : " + trigger["condition"], False


def _scenario_errors(scenario, key, risk_refs, ctx):
    where = LABELS[key].lower()
    problems = unknown_refs(scenario["refs"], ctx)
    if problems:
        return _prefixed(problems, where)
    refs = list(dict.fromkeys(risk_refs + scenario["refs"]))
    for text, hypothesis in _scenario_texts(scenario):
        problems += text_errors(text, refs, ctx, hypothesis=hypothesis, levels=True, direction=False)
    if scenario["impacts"].strip() and has_future(scenario["impacts"]):
        problems.append((INVALID, "futur affirmatif dans les effets"))
    if scenario["horizon_end"] not in ctx.dossier.horizons():
        problems.append((INVALID, "horizon_end hors de horizons_autorises (" + scenario["horizon_end"] + ")"))
    return _prefixed(problems, where)


def _risk_errors(raw, ctx):
    problems = unknown_refs(raw["refs"], ctx)
    if problems:
        return problems
    for name in ("title", "trigger", "invalidation"):
        problems += text_errors(raw[name], raw["refs"], ctx, levels=True, direction=False)
    for key in KEYS:
        problems += _scenario_errors(raw[key], key, raw["refs"], ctx)
    if not ctx.dossier.sources(raw["refs"] + [ref for key in KEYS for ref in raw[key]["refs"] if not unknown_refs([ref], ctx)]):
        problems.append((GROUNDING, "risque sans aucune entrée sourcée"))
    return problems


# --- building ------------------------------------------------------------------------------------------

def _scenario(raw, probable, ctx):
    return {"hypothesis": squash(raw["hypothesis"]), "catalysts": [squash(t) for t in raw["catalysts"] if t.strip()],
            "triggers": [{"indicator": squash(t["indicator"]), "condition": squash(t["condition"])} for t in raw["triggers"]],
            "horizon": squash(raw["horizon"]), "horizon_end": raw["horizon_end"], "assets": _assets(raw, ctx),
            "impacts": squash(raw["impacts"]), "confirmations": [squash(t) for t in raw["confirmations"] if t.strip()],
            "invalidation": squash(raw["invalidation"]), "probability": raw["probability"] if probable else None,
            "rationale": squash(raw["rationale"]) if probable else None, "source_ids": ctx.dossier.sources(raw["refs"])}


def _risk(raw, probable, ctx):
    return {"title": squash(raw["title"]), "trigger": squash(raw["trigger"]), "invalidation": squash(raw["invalidation"]),
            "scenarios": {key: _scenario(raw[key], probable, ctx) for key in KEYS}}


def _probable(raw, label, ctx, draft):
    """True when the probabilities may be kept; given without a base, they are dropped and logged."""
    if all(raw[key]["probability"] == NO_PROBABILITY for key in KEYS):
        return False
    problems = [p for key in KEYS for p in text_errors(raw[key]["rationale"] or "-", raw[key]["refs"], ctx, direction=False)]
    if not problems and _probability_base(raw, ctx):
        return True
    draft.note("risks", label + ", probabilités", GROUNDING, "probabilités sans base citée : non publiées")
    return False


def build_risks(raw, ctx, draft):
    """Exactly three risks, or none: one refused risk refuses the block."""
    risks, refused = [], False
    for number, item in enumerate(raw, 1):
        label = "risque " + str(number)
        problems = _risk_errors(item, ctx)
        risk = None if problems else _risk(item, _probable(item, label, ctx, draft), ctx)
        if risk:
            try:
                _check_risk(risk, number - 1, ctx.sources, ctx.day)
            except ValueError as exc:
                problems = [(INVALID, str(exc))]
        if problems:
            draft.reject("risks", label, problems)
            refused = True
        else:
            risks.append(risk)
    if refused or len(risks) != 3:
        return None, draft.reason("risks")
    return risks, None
