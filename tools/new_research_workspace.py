#!/usr/bin/env python3
"""Create a dated Market Intelligence research workspace (stdlib only)."""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

MARKETS = [
    ("S&P 500", "index points"), ("Nasdaq 100", "index points"),
    ("CAC 40", "index points"), ("Euro Stoxx 50", "index points"),
    ("UST 2Y", "%"), ("UST 10Y", "%"),
    ("Bund 2Y", "%"), ("Bund 10Y", "%"),
    ("EUR/USD", "USD per EUR"), ("Gold", "USD/troy oz"),
    ("Brent", "USD/barrel"), ("WTI", "USD/barrel"),
]


def build_snapshot(report_date: str) -> dict:
    cutoff = datetime.fromisoformat(report_date).replace(
        hour=8, minute=0, second=0, microsecond=0,
        tzinfo=ZoneInfo("Europe/Paris"),
    )
    return {
        "edition": {
            "date": report_date,
            "asof": cutoff.isoformat(),
            "timezone": "Europe/Paris",
            "period_start": None,
            "period_end": cutoff.isoformat(),
        },
        # Keep draft templates blocked by the CLI until real research is complete.
        "synthetic": True,
        "sources": [],
        "summary": [],
        "markets": [
            {
                "instrument": name, "value": None, "change": None,
                "unit": unit, "status": "unavailable", "asof": None,
                "source_id": None, "delay_minutes": None,
                "comparison_basis": None, "notes": "À rechercher et vérifier",
            }
            for name, unit in MARKETS
        ],
        "macro": [],
        "risks": [
            {"title": "", "upside": "", "downside": ""}
            for _ in range(3)
        ],
        "events": [
            {"title": "", "asof": None, "impact": "",
             "source_ids": [], "verified": False}
            for _ in range(3)
        ],
        "portfolio": {
            "status": "inaccessible", "positions": [], "nav": None,
            "cash": None, "asof": None,
        },
    }


def build_log(report_date: str) -> str:
    return f"""# Journal de recherche — {report_date}

- Cutoff : 08:00 Europe/Paris
- Début de période : à renseigner depuis le rapport précédent
- Fin de période : {report_date} 08:00 Europe/Paris

## Sources effectivement consultées

| ID | Type (primaire/presse/agrégateur/calendrier) | Titre | URL exacte | Publié/mis à jour | Consulté à (fuseau) | Faits extraits / limites |
|---|---|---|---|---|---|---|

## Vérification des marchés

Pour chaque valeur, noter l'instrument exact, l'unité/devise, le statut (close/fixing/reference/intraday/delayed/unavailable), l'heure d'observation, le délai et la base de comparaison.

## Actualités macroéconomiques et financières

Séparer :
- Faits publiés et chiffres exacts :
- Explications attribuées à une source :
- Hypothèses conditionnelles :
- Informations non vérifiées ou indisponibles :

## Risques et scénarios

1.
2.
3.

## Événements à venir

1.
2.
3.

## Portefeuille

Par défaut : « Portefeuille IBKR non accessible pour cette édition ».
Ne pas se connecter à IBKR. N'utiliser aucun instantané historique comme portefeuille actuel.

## Contrôle avant publication

- [ ] Chaque chiffre a une URL exacte et un horodatage prouvé
- [ ] Statut clôture/fixing/intraday/différé explicite
- [ ] Variations comparables et même devise/unité
- [ ] Faits, interprétations et hypothèses séparés
- [ ] Trois risques et trois événements vérifiés
- [ ] PDF comparé au JSON, pages vérifiées
- [ ] Aucune donnée privée, aucun ordre, aucune donnée fictive
"""


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a dated research log and JSON snapshot template."
    )
    parser.add_argument("--date", default=datetime.now(
        ZoneInfo("Europe/Paris")).date().isoformat(),
        help="Report date YYYY-MM-DD (default: today in Europe/Paris)")
    parser.add_argument("--out", type=Path, default=Path("research"))
    args = parser.parse_args()
    datetime.strptime(args.date, "%Y-%m-%d")
    folder = args.out / args.date
    folder.mkdir(parents=True, exist_ok=True)
    snapshot_path = folder / "snapshot.json"
    log_path = folder / "research_log.md"
    snapshot_path.write_text(
        json.dumps(build_snapshot(args.date), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    log_path.write_text(build_log(args.date), encoding="utf-8")
    print(f"Research workspace created: {folder}")
    print(f"- {snapshot_path}")
    print(f"- {log_path}")
    print("No market data was fetched. Populate only from sources actually consulted.")
    print("After completing and verifying all real research, set synthetic=false.")


if __name__ == "__main__":
    main()
