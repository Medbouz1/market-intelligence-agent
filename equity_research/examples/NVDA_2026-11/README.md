# Exemple de référence — NVIDIA (NASDAQ : NVDA), novembre 2026

Application complète de la [méthode](../../METHODOLOGY.md) à NVIDIA.

| | |
|---|---|
| Collecte yfinance | 29/11/2026, 23:35 UTC (yfinance 1.8.0) — 0 erreur |
| Dernière clôture | 27/11/2026 — **150,49 $** |
| Cahier des charges | [docs/brief_mission_NVDA.md](../../docs/brief_mission_NVDA.md) |
| Rapport | [report/NVDA_rapport_analyse.pdf](report/NVDA_rapport_analyse.pdf) (24 pages) |
| Notebook | [notebooks/NVDA_analyse.ipynb](notebooks/NVDA_analyse.ipynb) (exécuté, sorties incluses) |

## Résultat

**Décision : HOLD** — sentiment Neutral, juste valeur estimée ~151 $, horizon 12–24 mois.

| Note /10 | |
|---|---|
| Qualité fondamentale | 9,0 |
| Valorisation | 6,1 |
| Analyse technique | 1,7 |
| Momentum | 2,0 |
| Risque (10 = faible) | 3,7 |
| Potentiel de croissance | 8,0 |

| Niveau | Valeur |
|---|---|
| DCF Bear / Base / Bull | 46 $ / 124 $ / 227 $ (pondéré 25/50/25 : 130 $) |
| WACC (CAPM) | 12,6 % — rf 4,94 %, bêta 1,73, ERP 4,5 % |
| P/E TTM ajusté | 17,9x — percentile 0,2 % sur 5 ans |
| Zone d'achat | 115–125 $ |
| Prise de bénéfices | 190–205 $ |
| Invalidation | clôture hebdomadaire < 110 $ |
| Scénarios 12 mois | 110 $ (30 %) · 193 $ (45 %) · 301 $ (25 %) |

Points saillants : croissance de +103 % du CA au T3 FY2027, marge opérationnelle de 66 % ; mais conversion cash dégradée au T2 FY2027
(OCF/RN 0,40, créances +55 % en un trimestre), death cross SMA50/200 le 27/11/2026, volatilité 20 j de 128 % et départ du CEO
fondateur le 12/11/2026.

## Rejouer l'exemple

```bash
python src/run_all.py                                   # depuis la racine du dépôt (dossier par défaut)
python src/run_all.py --workdir examples/NVDA_2026-11   # équivalent explicite
```

Les données de `data/` sont figées : le rapport régénéré est identique. Pour une version à jour, utiliser un nouveau dossier de travail
avec `--fetch` (voir le README principal).

## Particularités de cet exemple

- Le T3 FY2027 (clos le 25/10/2026) n'était pas encore dans les états trimestriels yfinance : CA, marge brute et résultat net
  **dérivés** (TTM − 3 trimestres), signalés dans le rapport.
- FY2022 absent des états annuels Yahoo (4 exercices seulement).
- TSMC : états en TWD convertis en USD (`data/FX_USDTWD_daily.csv`).
- Collecte exécutée sur un poste local (l'environnement cloud d'analyse n'avait pas accès à Yahoo Finance).
- Contexte qualitatif (segments, gouvernance, capex des hyperscalers) : sources publiques listées en annexe du rapport.
