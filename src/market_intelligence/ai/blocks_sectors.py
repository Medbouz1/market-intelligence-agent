"""Sectors, market hypotheses (never advice) and stocks to watch."""
from __future__ import annotations

from ..schema_v2 import _check_watchlist, find_advice
from ..sectors import check_opportunities, check_sectors
from .blocks_base import keep_figures, known_texts, repeated, text_errors, unknown_refs, with_rule
from .grounding import plain, squash
from .quantview import mover_text
from .router import GROUNDING, INPUT_MISSING, INVALID

NO_OPPORTUNITY = ("Aucune configuration ne présente aujourd'hui un rapport rendement/risque assez lisible pour "
                  "formuler une hypothèse de marché.")


def _all_text_errors(texts, refs, label, draft, ctx):
    """Problems of every text of an element, repeated figures included."""
    problems = []
    for text in texts:
        if text.strip():
            problems += text_errors(text, refs, ctx) + repeated(text, label, draft, ctx)
    return problems


def _rule_error(check):
    try:
        check()
    except ValueError as exc:
        return [(INVALID, str(exc))]
    return []


# --- sectors --------------------------------------------------------------------------------------

def _sector_errors(item, label, seen, draft, ctx):
    problems = unknown_refs(item["refs"], ctx)
    if problems:
        return problems
    if item["name"] not in ((ctx.cfg.get("sectors") or {}).get("names") or []):
        problems.append((INVALID, "secteur hors de la configuration (" + item["name"] + ")"))
    if item["name"] in seen:
        problems.append((INVALID, "secteur en double"))
    if not ctx.dossier.sources(item["refs"]):
        problems.append((GROUNDING, "aucune source derrière les références"))
    texts = item["catalysts"] + item["risks"] + [item["nature_rationale"]]
    problems += _all_text_errors(texts, item["refs"], label, draft, ctx)
    body = plain(" ".join(known_texts(item["refs"], ctx)))
    problems += [(GROUNDING, "société absente des entrées citées (" + name + ")") for name in item["exposed"]
                 if plain(name).strip() and plain(name).strip() not in body]
    return problems


def _sector(item, ctx):
    return {"name": item["name"], "catalysts": [squash(t) for t in item["catalysts"] if t.strip()],
            "risks": [squash(t) for t in item["risks"] if t.strip()],
            "exposed": [squash(t) for t in item["exposed"] if t.strip()], "nature": item["nature"],
            "nature_rationale": squash(item["nature_rationale"]), "source_ids": ctx.dossier.sources(item["refs"])}


def build_sectors(raw, ctx, draft):
    kept = []
    for number, item in enumerate(raw, 1):
        label = "secteur " + str(number)
        problems = _sector_errors(item, label, {s["name"] for s in kept}, draft, ctx)
        sector = None if problems else _sector(item, ctx)
        problems = problems or _rule_error(lambda: check_sectors({"sectors": [sector]}, ctx.sources, ctx.cfg))
        if problems:
            draft.reject("sectors", label, problems)
            continue
        kept.append(sector)
        keep_figures(" ".join(sector["catalysts"] + sector["risks"]), label, draft, ctx)
    if kept:
        return kept, None
    return None, draft.reason("sectors") if raw else INPUT_MISSING


# --- market hypotheses ---------------------------------------------------------------------------------

def _opportunity_errors(item, ctx):
    refs = list(dict.fromkeys([item["instrument"]] + item["refs"]))
    problems = unknown_refs(refs, ctx)
    if problems:
        return problems
    if ctx.dossier.entries[item["instrument"]].kind not in ("market", "ext"):
        problems.append((INVALID, "instrument : référence MK ou MX attendue"))
    if item["horizon_end"] not in ctx.dossier.horizons():
        problems.append((INVALID, "horizon_end hors de horizons_autorises (" + item["horizon_end"] + ")"))
    problems += text_errors(item["thesis"], refs, ctx, hypothesis=True)
    for text in (item["asset"], item["conditions"], item["risks"], item["invalidation"]):
        problems += text_errors(text, refs, ctx, direction=False)
    return problems


def _opportunity(item, ctx):
    entry = ctx.dossier.entries[item["instrument"]]
    refs = list(dict.fromkeys([item["instrument"]] + item["refs"]))
    return {"asset": squash(item["asset"]), "instrument": entry.data["code"], "thesis": squash(item["thesis"]),
            "expected_move": item["expected_move"], "reference_level": entry.data["value"],
            "conditions": squash(item["conditions"]), "risks": squash(item["risks"]),
            "invalidation": squash(item["invalidation"]), "horizon_end": item["horizon_end"],
            "source_ids": ctx.dossier.sources(refs)}


def _none(raw, ctx, draft):
    statement = squash(raw["statement"]) or NO_OPPORTUNITY
    problems = text_errors(statement, [], ctx)
    if problems:
        draft.reject("opportunities", "constat", problems)
        return None, draft.reason("opportunities")
    return {"status": "none", "statement": statement, "items": []}, None


def build_opportunities(raw, ctx, draft):
    if raw["status"] == "none":
        return _none(raw, ctx, draft)
    kept = []
    for number, item in enumerate(raw["items"], 1):
        label = "hypothèse de marché " + str(number)
        problems = _opportunity_errors(item, ctx)
        if problems:
            draft.reject("opportunities", label, problems)
        else:
            kept.append(_opportunity(item, ctx))
    if not kept or len(kept) < len(raw["items"]):           # a single block: whole, or not at all
        if not raw["items"]:
            draft.reject("opportunities", "opportunities", [(INVALID, "statut some sans élément")])
        return None, draft.reason("opportunities")
    block = {"status": "some", "statement": None, "items": kept}
    markets = {key: ctx.snapshot.get(key) or [] for key in ("markets", "markets_ext")}
    return with_rule(block, "opportunities", draft, lambda: check_opportunities(
        {"opportunities": block} | markets, ctx.sources, ctx.cutoff, ctx.cfg))


# --- stocks to watch ------------------------------------------------------------------------------------

def _watch_errors(item, label, seen, draft, ctx):
    refs = list(dict.fromkeys([item["mover"]] + item["refs"]))
    problems = unknown_refs(refs, ctx)
    if problems:
        return problems
    entry = ctx.dossier.entries[item["mover"]]
    if entry.kind != "mover":
        return [(INVALID, "valeur : référence MV attendue (" + item["mover"] + ")")]
    if item["mover"] in seen:
        problems.append((INVALID, "valeur en double"))
    proven = entry.data["reason"] or any(ctx.dossier.entries[ref].kind == "fact" for ref in refs)
    if not proven:
        problems.append((GROUNDING, "raison sans source"))
    if not ctx.dossier.sources(refs):
        problems.append((GROUNDING, "aucune source derrière les références"))
    return problems + _all_text_errors([item["reason"]], refs, label, draft, ctx)


def _name(row):
    """Name of the company; its ticker when the name would trip the advice guard of the final check."""
    name = row.get("name") or row["ticker"]
    return row["ticker"] if find_advice(name) else name


def _watch(item, ctx):
    entry = ctx.dossier.entries[item["mover"]]
    row = entry.data["row"]
    refs, move = list(dict.fromkeys([item["mover"]] + item["refs"])), row.get("fall", row["change_1d"])
    return {"name": _name(row), "move_text": mover_text(row, entry.data["universe"]),
            "direction": (move > 0) - (move < 0), "reason": squash(item["reason"]),
            "source_ids": ctx.dossier.sources(refs)}


def build_watchlist(raw, ctx, draft):
    kept, seen = [], set()
    for number, item in enumerate(raw, 1):
        label = "valeur " + str(number)
        problems = _watch_errors(item, label, seen, draft, ctx)
        stock = None if problems else _watch(item, ctx)
        problems = problems or _rule_error(lambda: _check_watchlist({"watchlist": [stock]}, ctx.sources))
        if problems:
            draft.reject("watchlist", label, problems)
            continue
        kept.append(stock)
        seen.add(item["mover"])
    if kept:
        return kept, None
    return None, draft.reason("watchlist") if raw else INPUT_MISSING
