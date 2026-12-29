"""Display model of what schema 0.4 and 0.5 add: degraded banner, causes, headlines, categories, production, failure.

Pure functions over a validated report, called by ``view.build_view``; plain French texts, unescaped.
Before 0.4 every function returns an empty value, so that older editions are rendered as they were.
"""
from __future__ import annotations

from .config import instrument_spec
from .engine import at_least
from .fmt import NB, hour_text, number, to_paris
from .provenance import publication_day
from .schema_v4 import STAGES, is_automated, is_failed, missing_entries, production

NOT_COLLECTED = "Non collecté"
DEGRADED_TITLE = "ÉDITION DÉGRADÉE"
FAILED_TITLE = "ÉDITION EN ÉCHEC"
FAILED_PART = "Diagnostic d'échec"
MAX_HEADLINES = 30                       # default of [report] max_headlines
BLOCK_LABELS = {
    "events": "événements", "summary": "mouvements du jour", "macro": "analyse par zone et par thème",
    "diagnostic": "diagnostic du matin", "key_event": "rendez-vous clé", "risks": "risques et scénarios",
    "cross_asset": "lectures cross-asset", "cross_signal": "signal transversal", "sectors": "secteurs",
    "opportunities": "hypothèses de marché", "morning": "bande du matin", "watchlist": "valeurs à suivre",
    "markets": "marchés", "markets_ext": "marchés étendus", "releases": "publications macroéconomiques",
    "headlines": "communiqués officiels", "agenda": "agenda", "sources": "sources critiques"}
_ITEM_WORDS = {"markets": ("instrument", "instruments"), "markets_ext": ("instrument", "instruments")}
REASON_TEXTS = {
    "not_licensed": "Donnée sous licence, licence non prise (non collecté)",
    "source_unavailable": "Source critique indisponible",
    "ai_disabled": "IA désactivée ou aucun fournisseur actif",
    "budget_exceeded": "Budget d'IA atteint",
    "provider_unavailable": "Fournisseurs d'IA indisponibles",
    "invalid_output": "Sortie de l'IA invalide après réparation",
    "grounding_rejected": "Texte refusé : chiffre non prouvé par les sources",
    "advice_rejected": "Texte refusé par la garde anti-recommandation",
    "input_missing": "Bloc dont il dépend absent"}
REASON_SHORT = {
    "not_licensed": "licence non prise", "source_unavailable": "source indisponible", "ai_disabled": "IA désactivée",
    "budget_exceeded": "budget atteint", "provider_unavailable": "IA indisponible", "invalid_output": "sortie invalide",
    "grounding_rejected": "chiffre non prouvé", "advice_rejected": "texte refusé", "input_missing": "donnée absente"}
_REASON_ORDER = ("not_licensed", "source_unavailable", "input_missing", "ai_disabled", "provider_unavailable",
                 "budget_exceeded", "invalid_output", "grounding_rejected", "advice_rejected")
CATEGORY_LABELS = {"established": "Établi", "statement": "Attribué", "expectation": "Non réalisé"}
CATEGORY_NOTE = ("Établi : publication officielle ou deux origines indépendantes ; Attribué : propos d'une personne ou "
                 "d'une institution nommée ; Non réalisé : prévision, consensus ou scénario.")
# Chips the final edition (0.6) adds; a reading says by itself that it is attributed.
CHIP_LABELS = CATEGORY_LABELS | {"reading": "Lecture attribuée", "data": "Données"}
FINAL_CATEGORY_NOTE = CATEGORY_NOTE.rstrip(".") + " ; Données : cours collectés et calculs de l'édition."
COMPUTED_NOTE = "1 semaine et 1 mois : variations calculées par le code depuis l'historique local."
NO_CONSENSUS_NOTE = ("Consensus daté d'avant la publication non trouvé : aucune surprise calculée. Variation sur la "
                     "période = réalisé − précédent (révisé s'il existe), calculée.")
HEADLINES_NOTE = "Titres dans leur langue d'origine, sans interprétation ; [n] : numéro de la source en partie 6."
STAGE_LABELS = {"collect": "collecte", "normalize": "normalisation", "extract": "extraction",
                "validate_data": "validation des données", "analyse": "analyse", "write": "rédaction",
                "final_check": "contrôle final"}
STAGE_WORDS = {"ok": "terminée", "partial": "partielle", "failed": "en échec", "skipped": "non exécutée"}
PIPELINE_WORDS = {"automated": "Chaîne automatique", "assistant": "Voie assistant"}
MODE_WORDS = {"complete": "complète", "degraded": "dégradée", "failed": "échec"}
SESSION_COST = "session d'abonnement, sans coût d'API"
NO_MARKET = "aucune valeur de marché collectée"
NOTHING_PUBLISHED = ("Aucun tableau de marché n'est publié et rien n'est enregistré : ni historique, ni registre des "
                     "anticipations.")


def _text(value):
    return " ".join(value.split()).rstrip(" .") if isinstance(value, str) and value.strip() else None


# --- degraded editions --------------------------------------------------------------------

def _item_label(code, block, cfg):
    spec = instrument_spec(code, cfg) if block in ("markets", "markets_ext") else None
    return spec["label"] if spec else code


def _short_entry(entry):
    """« marchés (7 instruments) », « sources critiques (1) », « diagnostic du matin »."""
    label, items = BLOCK_LABELS[entry["block"]], entry.get("items")
    if not items:
        return label
    words = _ITEM_WORDS.get(entry["block"])
    return label + " (" + str(len(items)) + (" " + words[len(items) > 1] if words else "") + ")"


def _full_entry(entry, cfg):
    items = [_item_label(code, entry["block"], cfg) for code in entry.get("items") or []]
    return BLOCK_LABELS[entry["block"]] + (" (" + ", ".join(items) + ")" if items else "")


def degraded(report):
    """Page-1 banner of a degraded edition: title and one line naming the absent blocks; else None."""
    if production(report).get("mode") != "degraded":
        return None
    names = ", ".join(_short_entry(entry) for entry in missing_entries(report))
    return {"title": DEGRADED_TITLE,
            "line": "Blocs absents : " + names + ". Causes en partie 6, « Limites des données »."}


def missing_lines(report, cfg):
    """Every absent block with its cause, one line per cause."""
    entries = missing_entries(report)
    lines = []
    for reason in _REASON_ORDER:
        found = [_full_entry(entry, cfg) for entry in entries if entry["reason"] == reason]
        if found:
            lines.append(REASON_TEXTS[reason] + " : " + ", ".join(found) + ".")
    return lines


def lost_research(lost):
    """« recherche incomplète : 3 demandes à l'IA sans réponse (budget atteint) » for {cause: calls}; None when nothing was lost."""
    parts = [str(calls) + " demande" + ("s" if calls > 1 else "") + " à l'IA sans réponse (" + REASON_SHORT[cause] + ")"
             for cause, calls in (lost or {}).items()]
    return "recherche incomplète : " + ", ".join(parts) if parts else None


def missing_instruments(report):
    """{code: cause} of the instruments ``missing`` lists (a whole block counts for all its instruments)."""
    out = {}
    for entry in missing_entries(report):
        if entry["block"] in ("markets", "markets_ext"):
            codes = entry.get("items") or [item["instrument"] for item in report.get(entry["block"]) or []
                                           if item.get("value") is None]
            out.update({code: entry["reason"] for code in codes})
    return out


def absent_blocks(report):
    """Names of the blocks listed as wholly absent."""
    return {entry["block"] for entry in missing_entries(report) if not entry.get("items")}


def table_markets(report):
    """Extended markets of the tables: all of them but those the morning band shows (marked ``morning``)."""
    items = report.get("markets_ext") or []
    return [item for item in items if not item.get("morning")] if report.get("morning") else items


# --- headlines and categories ----------------------------------------------------------------

def _published(item):
    """(sort key, « 02/12 14h15 »): Paris time; the day alone or nothing when the hour is unknown."""
    precision, at = item.get("published_precision"), item.get("published_at")
    if precision == "exact":
        dt = to_paris(at)
        return dt.isoformat(), dt.strftime("%d/%m") + " " + hour_text(dt)
    if precision == "date":
        day = publication_day(at)
        return day.isoformat(), day.strftime("%d/%m") + ", heure inconnue"
    return "", "date inconnue"


def category(item):
    """Category shown for an item (0.5), None when it has none."""
    value = item.get("category")
    return value if value in CATEGORY_LABELS else None


def headlines(report, sources, numbers, cfg):
    """(rows, number left out): official titles, latest first, quoted as published."""
    items = report.get("headlines") if at_least(report.get("schema_version"), "0.4") else None
    rows = []
    for item in items or []:
        key, when = _published(item)
        source = sources.get(item.get("source_id")) or {}
        rows.append((key, {"when_text": when, "publisher": item["publisher"], "title": item["title"],
                           "lang": item.get("lang"), "number": numbers.get(item.get("source_id")),
                           "url": source.get("url"), "category": category(item)}))
    rows = [row for _key, row in sorted(rows, key=lambda r: r[0], reverse=True)]
    limit = (cfg.get("report") or {}).get("max_headlines", MAX_HEADLINES)
    return rows[:limit], max(0, len(rows) - limit)


def category_legend(view):
    """Block that prints the legend of the badges: the first one, in reading order, that shows a badge."""
    for block in ("headlines", "macro", "summary"):
        items = view[block] if block != "macro" else [b for group in view["macro"] for b in group["blocks"]]
        if any(item.get("category") for item in items):
            return block
    return None


# --- production block ---------------------------------------------------------------------------

def _stage_text(stage):
    note = _text(stage.get("note"))
    text = STAGE_LABELS[stage["name"]] + " : " + STAGE_WORDS[stage["status"]]
    return text + (" (" + note + ")" if note and stage["status"] != "ok" else "")


def _stages(report):
    stages = production(report).get("stages") or []
    return sorted(stages, key=lambda s: STAGES.index(s["name"]))


def _dollars(amount):
    return number(amount, 2) + NB + "$"


def _ai_line(ai):
    if not ai:
        return None
    if not ai["calls"]:
        return "IA : aucun appel"
    budget = " (budget journalier " + _dollars(ai["budget_day_usd"]) + ")" if ai.get("budget_day_usd") else ""
    cost = (SESSION_COST if ai.get("mode") == "session" and not ai["cost_usd"]
            else "coût " + _dollars(ai["cost_usd"]) + budget)
    calls = str(ai["calls"]) + (" appels" if ai["calls"] > 1 else " appel")
    models = " · modèle" + ("s" if len(ai["models"]) > 1 else "") + " : " + ", ".join(ai["models"]) if ai["models"] else ""
    return "IA : " + calls + " · " + cost + models


def production_lines(report):
    """How the edition was produced: pipeline and outcome, stages, then calls, cost and models of the AI."""
    block = production(report)
    if not block:
        return []
    bundle = "lot de collecte " + block["bundle_id"] if block.get("bundle_id") else None
    head = " · ".join(x for x in (PIPELINE_WORDS.get(block.get("pipeline")), bundle,
                                  "issue : " + MODE_WORDS[block["mode"]]) if x)
    stages = " · ".join(_stage_text(s) for s in _stages(report))
    return [line for line in (head, "Étapes : " + stages if stages else None, _ai_line(block.get("ai"))) if line]


# --- failed editions -------------------------------------------------------------------------------

def failure(report, cfg):
    """Short diagnosis of a failed edition: failed stages and cause, other stages, absent blocks, failed sources."""
    if not is_failed(report):
        return None
    stages = _stages(report)
    failed = [s for s in stages if s["status"] == "failed"]
    causes = [STAGE_LABELS[s["name"]] + " : en échec" + (" — " + _text(s["note"]) if _text(s.get("note")) else "")
              for s in failed] or [NO_MARKET]
    others = " · ".join(_stage_text(s) for s in stages if s["status"] != "failed")
    return {"title": FAILED_TITLE, "causes": causes, "stages": "Autres étapes : " + others if others else None,
            "missing": missing_lines(report, cfg), "note": NOTHING_PUBLISHED}


def safety(report, default):
    """Safety line of the banner: the automated pipeline reads archived documents, it does not search the web."""
    return "Sources publiques archivées · aucune connexion IBKR · aucun ordre" if is_automated(report) else default

