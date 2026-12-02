"""From the raw blocks of a model to the blocks of the snapshot, element by element.

Each builder reads one raw block, refuses what breaks a rule and returns ``(block, None)`` or ``(None, reason)``. The
references become ``source_ids``; the figures must come from the cited entries; the existing 0.3 rules have the last
word. Blocks are built in ``ORDER``: a block may rest on the previous ones (a diagnostic on the summary).
"""
from __future__ import annotations

from ..crossasset import check_readings
from ..schema_v2 import _check_diagnostic, _check_key_event
from ..schema_v4 import decide_category
from . import categories
from .blocks_base import (Draft, alternatives_errors, cited_facts, keep_figures, repeated, text_errors, unknown_refs,
                          with_alternatives, with_rule)
from .blocks_risks import build_risks
from .blocks_sectors import build_opportunities, build_sectors, build_watchlist
from .grounding import figures_in, squash
from .prose import check_text, has_future, is_attributed, is_conditional, is_expected, strongest
from .router import GROUNDING, INPUT_MISSING, INVALID

ORDER = ("summary", "macro", "diagnostic", "key_event", "cross_asset", "cross_signal", "risks", "sectors",
         "opportunities", "watchlist")
MIN_SUMMARY = 2
_LABELS = {"summary": "synthèse", "macro": "analyse", "cross_asset": "lecture"}


# --- summary and macro --------------------------------------------------------------------------------

def _fact_errors(item, facts):
    """A fact cites something; an unestablished one says who speaks, and a forecast says it is one."""
    if not item["refs"]:
        return [(INVALID, "fait sans référence")]
    weakest = categories.weakest([entry.category for entry in facts])
    problems = []
    if weakest in (categories.STATEMENT, categories.EXPECTATION) and not is_attributed(item["text"]):
        problems.append((GROUNDING, "propos rapporté sans son auteur"))
    if weakest == categories.EXPECTATION and not is_expected(item["text"]):
        problems.append((GROUNDING, "prévision présentée comme un fait"))
    return problems


def _interpretation_errors(item, facts):
    """An interpretation is attributed, and rests on a fact that has an author."""
    if not any(entry.attribution for entry in facts):
        return [(GROUNDING, "lecture sans fait attribué en référence")]
    return [] if is_attributed(item["text"]) else [(GROUNDING, "lecture sans son auteur")]


def _kind_errors(item, ctx):
    if item["kind"] == "hypothesis":
        return alternatives_errors(item, ctx)
    facts = cited_facts(item["refs"], ctx)
    return _fact_errors(item, facts) if item["kind"] == "fact" else _interpretation_errors(item, facts)


def _claim_errors(item, heading, label, draft, ctx):
    problems = unknown_refs(item["refs"], ctx)
    if problems:
        return problems
    hypothesis = item["kind"] == "hypothesis"
    problems = text_errors(item["text"], item["refs"], ctx, hypothesis=hypothesis) + _kind_errors(item, ctx)
    problems += repeated(item["text"], label, draft, ctx)
    if item[heading].strip():
        problems += check_text(item[heading], ctx.dossier.grounds([]), codes=ctx.codes)
    if hypothesis:
        return problems
    facts = {entry.ref for entry in cited_facts(item["refs"], ctx)}
    if facts and facts <= draft.facts:
        problems.append((INVALID, "fait déjà présenté dans un autre élément"))
    if not ctx.dossier.sources(item["refs"]):
        problems.append((GROUNDING, "aucune source derrière les références"))
    return problems


def _claim(item, heading, ctx):
    """(element of ``summary`` or ``macro`` in the snapshot format, problems): its category is the weakest of the
    cited facts, then what ``schema_v4`` decides from its sources."""
    hypothesis = item["kind"] == "hypothesis"
    text = with_alternatives(item["text"], item["alternatives"]) if hypothesis else squash(item["text"])
    out = {"kind": item["kind"], heading: squash(item[heading]), "text": text,
           "source_ids": ctx.dossier.sources(item["refs"])}
    if hypothesis:
        return out, []
    facts = cited_facts(item["refs"], ctx)
    category = categories.weakest([entry.category for entry in facts])
    author = next((entry.attribution for entry in facts if entry.attribution), "")
    if category in (categories.STATEMENT, categories.EXPECTATION) and author:
        out["attributed_to"] = author
    decided = decide_category(out | {"category": category}, ctx.sources, ctx.cfg)
    if decided["action"] in ("rejected", "journal"):
        return None, [(GROUNDING, "catégorie refusée (" + decided["note"] + ")")]
    return out | ({"category": decided["category"]} if decided["category"] else {}), []


def _build_claims(block, heading, raw, ctx, draft):
    kept = []
    for number, item in enumerate(raw, 1):
        label = _LABELS[block] + " " + str(number)
        problems, claim = _claim_errors(item, heading, label, draft, ctx), None
        if not problems:
            claim, problems = _claim(item, heading, ctx)
        if problems:
            draft.reject(block, label, problems)
            continue
        kept.append(claim)
        keep_figures(item["text"], label, draft, ctx)
        if item["kind"] != "hypothesis":
            draft.facts |= {entry.ref for entry in cited_facts(item["refs"], ctx)}
    return kept


def build_summary(raw, ctx, draft):
    kept = _build_claims("summary", "theme", raw, ctx, draft)
    enough = len(kept) >= min(MIN_SUMMARY, len(raw)) and any(item["kind"] != "hypothesis" for item in kept)
    return (kept, None) if enough else (None, draft.reason("summary"))


def build_macro(raw, ctx, draft):
    kept = _build_claims("macro", "section", raw, ctx, draft)
    enough = any(item["kind"] != "hypothesis" for item in kept)
    return (kept, None) if enough else (None, draft.reason("macro"))


# --- diagnostic and key event ----------------------------------------------------------------------------

def _claims(draft):
    return (draft.accepted.get("summary") or []) + (draft.accepted.get("macro") or [])


def _diagnostic_errors(raw, ctx, draft):
    problems = unknown_refs(raw["refs"], ctx)
    if problems:
        return problems
    problems = text_errors(raw["text"], raw["refs"], ctx, bold=True) + repeated(raw["text"], "diagnostic", draft, ctx)
    if is_conditional(raw["text"]) or has_future(raw["text"]):
        problems.append((INVALID, "hypothèse ou futur dans le diagnostic"))
    return problems


def build_diagnostic(raw, ctx, draft):
    """The diagnostic rests on sources that the summary or the analysis cite outside their hypotheses."""
    cited = {sid for item in _claims(draft) if item["kind"] != "hypothesis" for sid in item["source_ids"]}
    if not cited:
        draft.waiting.add("diagnostic")
        return None, INPUT_MISSING
    problems = _diagnostic_errors(raw, ctx, draft)
    ids = [] if problems else [sid for sid in ctx.dossier.sources(raw["refs"]) if sid in cited]
    if not problems and not ids:
        problems = [(GROUNDING, "aucune référence reprise par la synthèse ou l'analyse")]
    if problems:
        draft.reject("diagnostic", "diagnostic", problems)
        return None, strongest(problems)
    block = {"text": squash(raw["text"]), "source_ids": ids}
    return with_rule(block, "diagnostic", draft, lambda: _check_diagnostic(
        {"diagnostic": block, "summary": draft.accepted.get("summary") or [], "macro": draft.accepted.get("macro") or []},
        ctx.sources))


def build_key_event(raw, ctx, draft):
    if not raw["event"].strip():
        return None, INPUT_MISSING
    entry = ctx.dossier.entries.get(raw["event"])
    refs = [raw["event"]] + [ref for ref in raw["refs"] if ref != raw["event"]]
    problems = unknown_refs(refs, ctx)
    if not problems and (entry.kind != "event" or entry.data["index"] is None):
        problems = [(INVALID, "rendez-vous non prioritaire (" + raw["event"] + ")")]
    if not problems:
        problems = text_errors(raw["why"], refs, ctx) + text_errors(raw["watch"], refs, ctx, hypothesis=True)
        problems += repeated(raw["why"] + " " + raw["watch"], "rendez-vous clé", draft, ctx)
    if problems:
        draft.reject("key_event", "rendez-vous clé", problems)
        return None, strongest(problems)
    block = {"event_index": entry.data["index"], "why": squash(raw["why"]), "watch": squash(raw["watch"]),
             "source_ids": ctx.dossier.sources(refs)}
    return with_rule(block, "key_event", draft, lambda: _check_key_event(
        {"key_event": block, "events": ctx.snapshot.get("events") or []}))


# --- cross-asset --------------------------------------------------------------------------------------------

def _reading_errors(item, label, draft, ctx):
    problems = unknown_refs(item["refs"], ctx)
    if problems:
        return problems
    problems = text_errors(item["text"], item["refs"], ctx, hypothesis=item["kind"] == "hypothesis")
    problems += repeated(item["text"], label, draft, ctx)
    if item["kind"] == "hypothesis":
        problems += alternatives_errors(item, ctx)
    if item["kind"] == "attributed":
        problems += _interpretation_errors(item, cited_facts(item["refs"], ctx))
    if item["comovement"] and item["comovement"] not in {e.data["name"] for e in ctx.dossier.of("comovement")}:
        problems.append((INVALID, "co-mouvement inconnu (" + item["comovement"] + ")"))
    if item["comovement"] and figures_in(item["text"], ctx.cfg):
        problems.append((INVALID, "chiffre dans une corrélation calculée"))
    return problems


def _reading(item, ctx):
    out = {"kind": item["kind"], "text": squash(item["text"]), "source_ids": ctx.dossier.sources(item["refs"])}
    if item["kind"] == "correlation" and item["comovement"]:
        out |= {"computed": True, "comovement": item["comovement"]}
    if item["kind"] == "hypothesis":
        out["alternatives"] = [squash(a) for a in item["alternatives"] if a.strip()]
    return out


def _rule_error(reading, ctx):
    """What the 0.3 rules of the readings refuse, or []."""
    try:
        check_readings({"cross_asset": {"readings": [reading]}}, ctx.sources, ctx.cutoff, ctx.cfg)
    except ValueError as exc:
        return [(INVALID, str(exc).partition(" : ")[2] or str(exc))]
    return []


def build_cross_asset(raw, ctx, draft):
    kept = []
    for number, item in enumerate(raw["readings"], 1):
        label = _LABELS["cross_asset"] + " " + str(number)
        problems = _reading_errors(item, label, draft, ctx)
        reading = None if problems else _reading(item, ctx)
        problems = problems or _rule_error(reading, ctx)
        if problems:
            draft.reject("cross_asset", label, problems)
            continue
        kept.append(reading)
        keep_figures(item["text"], label, draft, ctx)
    if kept:
        return {"readings": kept}, None
    return None, draft.reason("cross_asset") if raw["readings"] else INPUT_MISSING


def build_cross_signal(raw, ctx, draft):
    if not raw["text"].strip():
        return None, INPUT_MISSING
    problems = unknown_refs(raw["refs"], ctx)
    if not problems:
        problems = text_errors(raw["text"], raw["refs"], ctx, hypothesis=True) + alternatives_errors(raw, ctx)
        problems += repeated(raw["text"], "signal transversal", draft, ctx)
    if problems:
        draft.reject("cross_signal", "signal transversal", problems)
        return None, strongest(problems)
    return with_alternatives(raw["text"], raw["alternatives"]), None


# --- all blocks -----------------------------------------------------------------------------------------------

BUILDERS = {"summary": build_summary, "macro": build_macro, "diagnostic": build_diagnostic, "key_event": build_key_event,
            "cross_asset": build_cross_asset, "cross_signal": build_cross_signal, "risks": build_risks,
            "sectors": build_sectors, "opportunities": build_opportunities, "watchlist": build_watchlist}


def evaluate(raw, errors, ctx, wanted):
    """``Draft`` of the raw blocks ``{block: value}``; ``errors``: {block: French schema error}."""
    draft = Draft()
    for block in [b for b in ORDER if b in wanted]:
        if block in raw:
            value, reason = BUILDERS[block](raw[block], ctx, draft)
        else:
            value, reason = None, INVALID
            if block in errors:
                draft.rejections.append({"block": block, "element": block, "reason": INVALID, "detail": errors[block]})
        if value is None:
            draft.refused[block] = reason
        else:
            draft.accepted[block] = value
    return draft
