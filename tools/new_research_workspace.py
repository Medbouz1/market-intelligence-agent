#!/usr/bin/env python3
"""Create a dated Market Intelligence research workspace (stdlib only, no network).

Writes ``<out>/<date>/snapshot.json``, a schema 0.3 skeleton that stays ``synthetic: true``
until the research is complete, and ``research_log.md``, a blank evidence ledger whose columns
follow the schema. An existing snapshot or log is never overwritten, unless ``--force`` is given:
the file is then first kept as a dated copy.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tomllib
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA_VERSION = "0.3"
PARIS = ZoneInfo("Europe/Paris")
DEFAULT_BUDGET_PAGES = 60
SNAPSHOT_NAME = "snapshot.json"
LOG_NAME = "research_log.md"
CONFIG = Path(__file__).resolve().parents[1] / "src" / "market_intelligence" / "default_config.toml"
SCENARIO_KEYS = ("central", "favorable", "adverse")

MARKETS = [
    ("S&P 500", "index points"), ("Nasdaq 100", "index points"),
    ("CAC 40", "index points"), ("Euro Stoxx 50", "index points"),
    ("UST 2Y", "%"), ("UST 10Y", "%"),
    ("Bund 2Y", "%"), ("Bund 10Y", "%"),
    ("EUR/USD", "USD per EUR"), ("Gold", "USD/troy oz"),
    ("Brent", "USD/barrel"), ("WTI", "USD/barrel"),
]


# --- snapshot skeleton ------------------------------------------------------------------

def _cutoff(report_date: str) -> datetime:
    return datetime.fromisoformat(report_date).replace(
        hour=8, minute=0, second=0, microsecond=0, tzinfo=PARIS)


def _edition(report_date: str, budget_pages: int) -> dict:
    cutoff = _cutoff(report_date).isoformat()
    return {
        "date": report_date, "asof": cutoff, "timezone": "Europe/Paris",
        "period_start": None, "period_end": cutoff,
        # Real research window and end of writing: set by the collector, never guessed.
        "produced_at": None,
        "collection": {"started_at": None, "ended_at": None, "pages_opened": None,
                       "budget_pages": budget_pages, "log": []},
    }


def _market(name: str, unit: str) -> dict:
    """One of the 12 instruments, unavailable until a page actually read gives its value."""
    return {
        "instrument": name, "value": None, "change": None, "change_value": None,
        "change_unit": "pb" if name.startswith(("UST", "Bund")) else "%",
        "change_abs": None, "change_abs_unit": None, "status_label": None,
        "unit": unit, "status": "unavailable", "asof": None,
        "source_id": None, "delay_minutes": None,
        "comparison_basis": None, "notes": "À rechercher et vérifier",
        # 0.3 provenance (ARCHITECTURE_CIBLE §2.3), required as soon as a value exists.
        "data_type": None, "contract": None, "asof_precision": None, "collected_at": None,
        "change_origin": None, "changes": {"1w": None, "1m": None},
        "verification": {"status": None, "checks": [], "discrepancy": None},
        "extract": None,
    }


def _scenario() -> dict:
    return {"hypothesis": "", "catalysts": [], "triggers": [{"indicator": "", "condition": ""}],
            "horizon": "", "horizon_end": None, "assets": [], "impacts": "", "confirmations": [],
            "invalidation": "", "probability": None, "rationale": "", "source_ids": []}


def _risk() -> dict:
    # Probabilities stay null unless a reasonable base exists (implied odds, history, explicit reasoning).
    return {"title": "", "trigger": "", "upside": "", "downside": "", "invalidation": "",
            "scenarios": {key: _scenario() for key in SCENARIO_KEYS}}


def _event() -> dict:
    return {"title": "", "date": None, "asof": None, "impact": "", "source_ids": [], "verified": False}


def build_snapshot(report_date: str, budget_pages: int = DEFAULT_BUDGET_PAGES) -> dict:
    """Schema 0.3 skeleton: every block present, nothing filled, ``synthetic: true``."""
    return {
        "schema_version": SCHEMA_VERSION,
        "edition": _edition(report_date, budget_pages),
        # Keep draft templates blocked by the CLI until real research is complete.
        "synthetic": True,
        "sources": [],
        # Page 1. Diagnostic: facts or attributed readings already in summary/macro, no hypothesis.
        "diagnostic": {"text": "", "source_ids": []},
        "summary": [],
        "markets": [_market(name, unit) for name, unit in MARKETS],
        # Configured extended instruments only; one not collected is left out, never invented.
        "markets_ext": [],
        # Other markets before 8:00 (Asian indices, index futures): never one of the 12 instruments.
        "morning": [],
        "macro": [],
        "releases": [],
        "cross_asset": {"readings": []},
        "risks": [_risk() for _ in range(3)],
        "cross_signal": None,
        "events": [_event() for _ in range(3)],
        # Points to watch, not recommendations: no buy/sell wording.
        "key_event": {"event_index": 0, "why": "", "watch": ""},
        "watchlist": [],
        "agenda": [],
        "sectors": [],
        # « none » with a statement, or « some » with market hypotheses: an explicit choice is required.
        "opportunities": {"status": None, "statement": "", "items": []},
        "resolutions": [],
        "fx_rates": [],
        "portfolio": {"status": "inaccessible", "positions": [], "nav": None, "cash": None, "asof": None},
    }


# --- research log ---------------------------------------------------------------------------

def _extended_universe() -> list[tuple[str, str]]:
    """(code, label) of the configured extended instruments; empty when the configuration is absent."""
    try:
        config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    extended = config.get("instruments", {}).get("extended", {})
    return [(code, spec.get("label", code)) for code, spec in extended.items()]


def _header(report_date: str) -> str:
    return f"""# Journal de recherche — {report_date}

- Cutoff : 08:00 Europe/Paris (données arrêtées à 8h00)
- Début de période : à renseigner depuis le rapport précédent
- Fin de période : {report_date} 08:00 Europe/Paris
- Collecte réelle : début et fin à noter (collection.started_at, collection.ended_at) ; fin de rédaction (produced_at)
- Budget de recherche : pages ouvertes / pages prévues (collection.pages_opened, collection.budget_pages)
"""


def _sources_section() -> str:
    return """
## Sources effectivement consultées

| ID | URL exacte | Origine (producteur du contenu) | Type (official/press/aggregator/calendar/estimate) | Publié à (fuseau) | Précision (exact/date/unknown) | Consulté à (fuseau) | Mode de lecture (verbatim/browser/summary) | Extrait (mot pour mot, avec le chiffre) | Statut de collecte (ok/failed/paywall/not_found/stale/summary_only/blocked) |
|---|---|---|---|---|---|---|---|---|---|

- Une même dépêche lue chez deux relais reste une seule origine : deux relais ne se confirment pas.
- Une source lue en résumé (summary) ne fonde ni une valeur de marché ni une valeur réalisée : relire le texte brut.
- Une source publiée après 8h00 ne fonde aucun fait, aucune valeur et aucun diagnostic.
- Chaque page ouverte, réussie ou non, entre dans le journal de collecte (collection.log : url, at, status, note).
  Un paywall n'est jamais contourné.
"""


def _markets_section() -> str:
    return """
## Vérification des marchés

Pour chaque valeur, noter :
- l'instrument exact, l'unité ou la devise, le statut (close/fixing/reference/intraday/delayed/unavailable) ;
- le type de donnée (data_type : close, settlement, fixing, reference_rate, yield_curve, bond_yield, spot,
  future_last, intraday, estimate) et, pour settlement et future_last, l'échéance du contrat (contract.month, AAAA-MM) ;
- l'heure d'observation (asof) et sa précision (asof_precision : exact, convention, date, estimated) ;
- l'heure de collecte (collected_at, par défaut l'heure de consultation de la source) ;
- la variation, son origine (change_origin : published ou computed, avec comparison_basis) et, si publiées,
  les variations sur une semaine et un mois (changes.1w, changes.1m) ;
- la vérification (verification.status : confirmed seulement si la source est officielle ou si deux origines
  indépendantes concordent ; single_source, contradicted avec l'écart documenté, unverified, estimated) ;
- l'extrait court, mot pour mot, qui contient le chiffre (extract).
"""


def _universe_section() -> str:
    rows = "\n".join(f"- [ ] {code} ({label})" for code, label in _extended_universe())
    rows = rows or "- voir [instruments.extended] dans default_config.toml"
    return f"""
## Univers étendu (markets_ext)

Instruments facultatifs de la configuration, hors des 12 du tableau. Un instrument non collecté n'est pas
inventé : il apparaît « non collecté » dans le rapport.

{rows}
"""


def _macro_section() -> str:
    return """
## Publications macroéconomiques (releases)

| ID | Indicateur | Zone | Période | Statut (published/upcoming) | Publiée ou prévue à | Réalisé | Consensus (source, date avant publication, fourchette) | Précédent | Révisé | Déjà intégré (priced_in) | Réaction (fenêtre horaire) | Lecture (interprétation ou hypothèse) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|

Une amélioration par rapport au précédent n'est pas une surprise : seul compte l'écart au consensus.

## Actualités macroéconomiques et financières

Séparer :
- Faits publiés et chiffres exacts :
- Explications attribuées à une source :
- Hypothèses conditionnelles :
- Informations non vérifiées ou indisponibles :

## Lectures cross-asset

- Corrélation (constat chiffré sourcé, ou co-mouvement de la configuration calculé par le code) :
- Lecture attribuée (« selon … », avec sa source) :
- Hypothèse (au conditionnel, avec ses explications alternatives) :
"""


def _page_one_section() -> str:
    return """
## Page 1

- Diagnostic (3 à 5 phrases ; faits et explications attribuées déjà présents dans la synthèse ou l'analyse, aucune hypothèse) :
- Bande « Ce matin avant 8h » (hors des 12 instruments : indices asiatiques, contrats à terme…, chacun sourcé et daté) :
- Rendez-vous clé (l'un des trois événements ; pourquoi ; à regarder, formulé comme hypothèse) :
- Valeurs à suivre (0 à 6 ; société, mouvement, raison) : points de vigilance, pas de recommandation.
"""


def _risks_section() -> str:
    blocks = "\n".join(
        f"""{n}. Risque :
   - Scénario central : hypothèse, déclencheur mesurable, horizon (date), invalidation, probabilité et justification
   - Scénario favorable : idem
   - Scénario défavorable : idem"""
        for n in (1, 2, 3))
    return f"""
## Risques et scénarios

Probabilités entières, somme de 100, chacune justifiée ; sans base raisonnable, elles restent vides.

{blocks}
"""


def _sectors_section() -> str:
    return """
## Secteurs et opportunités

- Secteurs (catalyseurs, risques, performance relative sourcée, flux, sociétés exposées ;
  nature structurel, conjoncturel ou indéterminé, avec sa justification) :
- Opportunités : « aucune » explicite, ou hypothèses de marché (mouvement attendu, niveau de référence observé,
  conditions, risques, invalidation, horizon). Hypothèse de marché, pas une recommandation.
"""


def _resolutions_section() -> str:
    return """
## Résolution des anticipations échues

Lister les anticipations arrivées à échéance (market-intelligence-eval, registre hors git), puis établir
l'issue observée à partir de faits sourcés. Le code ne devine jamais une issue.

| forecast_id (AAAA-MM-JJ:r<risque>:<scénario>) | Issue (central/favorable/adverse/invalidated/unresolved) | Résolue à (resolved_at, avant 8h00) | Preuve (evidence) | Sources |
|---|---|---|---|---|

Une issue « unresolved » se note sans preuve inventée ; toutes les autres exigent une preuve et une source.
"""


def _closing_sections() -> str:
    return """
## Événements à venir

1.
2.
3.

## Portefeuille

Par défaut : « Portefeuille IBKR non accessible pour cette édition ».
Ne pas se connecter à IBKR. N'utiliser aucun instantané historique comme portefeuille actuel.

## Contrôle avant publication

- [ ] Chaque chiffre a une URL exacte, un extrait et un horodatage prouvé
- [ ] Type de donnée, contrat et précision de l'heure renseignés ; statut de vérification justifié
- [ ] Aucune source publiée après 8h00 dans les faits ; aucune valeur lue en résumé
- [ ] Variations comparables et même devise/unité
- [ ] Faits, interprétations et hypothèses séparés
- [ ] Trois risques avec trois scénarios ; probabilités justifiées ou absentes
- [ ] Trois événements vérifiés ; publications avec consensus sourcé
- [ ] Journal de collecte complet (échecs et paywalls compris)
- [ ] PDF comparé au JSON, pages vérifiées
- [ ] Aucune donnée privée, aucun ordre, aucune donnée fictive ; synthetic passé à false en dernier
"""


def build_log(report_date: str) -> str:
    """Blank research log: evidence ledger with the columns of the 0.3 schema."""
    return "".join((_header(report_date), _sources_section(), _markets_section(), _universe_section(),
                    _macro_section(), _page_one_section(), _risks_section(), _sectors_section(),
                    _resolutions_section(), _closing_sections()))


# --- files -------------------------------------------------------------------------------------

def _dated_copy(path: Path, now: datetime) -> Path:
    """Copy ``path`` next to itself as ``<name>.<AAAAMMJJ-HHMMSS>[-n].bak`` and return the copy."""
    stamp = now.astimezone(PARIS).strftime("%Y%m%d-%H%M%S")
    copy, n = path.with_name(f"{path.name}.{stamp}.bak"), 1
    while copy.exists():
        n += 1
        copy = path.with_name(f"{path.name}.{stamp}-{n}.bak")
    shutil.copy2(path, copy)
    return copy


def _refusal(existing: list[Path]) -> str:
    names = ", ".join(str(path) for path in existing)
    if len(existing) == 1:
        return ("fichier déjà présent, non écrasé : " + names
                + ". Relancer avec --force pour le remplacer (une copie datée est conservée).")
    return ("fichiers déjà présents, non écrasés : " + names
            + ". Relancer avec --force pour les remplacer (une copie datée de chacun est conservée).")


def create_workspace(report_date: str, out: Path, force: bool = False,
                     budget_pages: int = DEFAULT_BUDGET_PAGES, now: datetime | None = None) -> dict:
    """Write the snapshot and the log of ``report_date`` under ``out``.

    Raises FileExistsError, before writing anything, when one of them exists and ``force`` is false.
    With ``force``, each existing file is first kept as a dated copy. Returns
    {"folder", "snapshot", "log", "copies"}.
    """
    folder = Path(out) / report_date
    texts = {folder / SNAPSHOT_NAME: json.dumps(build_snapshot(report_date, budget_pages),
                                                ensure_ascii=False, indent=2) + "\n",
             folder / LOG_NAME: build_log(report_date)}
    existing = [path for path in texts if path.exists()]
    if existing and not force:
        raise FileExistsError(_refusal(existing))
    moment = now or datetime.now(PARIS)
    copies = [_dated_copy(path, moment) for path in existing]
    folder.mkdir(parents=True, exist_ok=True)
    for path, text in texts.items():
        with path.open("w" if force else "x", encoding="utf-8") as handle:
            handle.write(text)
    return {"folder": folder, "snapshot": folder / SNAPSHOT_NAME, "log": folder / LOG_NAME, "copies": copies}


# --- command line ----------------------------------------------------------------------------

def _report_date(value: str) -> str:
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise argparse.ArgumentTypeError("date AAAA-MM-JJ attendue : " + value) from None
    return value


def _budget(value: str) -> int:
    if not value.isdigit():
        raise argparse.ArgumentTypeError("nombre entier de pages attendu : " + value)
    return int(value)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Crée le journal de recherche et le gabarit de snapshot 0.3 d'une édition datée.")
    parser.add_argument("--date", type=_report_date,
                        default=datetime.now(PARIS).date().isoformat(),
                        help="date de l'édition AAAA-MM-JJ (par défaut : aujourd'hui, heure de Paris)")
    parser.add_argument("--out", type=Path, default=Path("research"),
                        help="dossier des espaces de recherche (par défaut : research, hors git)")
    parser.add_argument("--budget-pages", type=_budget, default=DEFAULT_BUDGET_PAGES,
                        help="budget de recherche en pages (par défaut : 60)")
    parser.add_argument("--force", action="store_true",
                        help="remplacer un snapshot ou un journal existant, après en avoir gardé une copie datée")
    return parser


def _print_created(paths: dict) -> None:
    print(f"Espace de recherche créé : {paths['folder']}")
    print(f"- {paths['snapshot']}")
    print(f"- {paths['log']}")
    for copy in paths["copies"]:
        print(f"Copie de l'ancien fichier conservée : {copy}")
    print("Aucune donnée de marché n'a été collectée par ce script : ne remplir qu'avec des sources "
          "effectivement consultées.")
    print("Le snapshot reste synthetic=true ; ne passer synthetic=false qu'une fois toute la recherche "
          "réelle faite et vérifiée.")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        paths = create_workspace(args.date, args.out, force=args.force, budget_pages=args.budget_pages)
    except FileExistsError as exc:
        print("ERREUR : " + str(exc), file=sys.stderr)
        return 1
    _print_created(paths)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
