# Méthodologie — Analyse financière institutionnelle d'une action

Ce document décrit la **méthode** appliquée par ce dépôt, indépendamment du titre analysé.
L'exemple de référence est NVIDIA (NVDA), clôture du 27/11/2026 : [`examples/NVDA_2026-11/`](examples/NVDA_2026-11/).

---

## Principes non négociables

1. **Aucun chiffre inventé.** Toute donnée vient de yfinance ou d'un calcul reproductible sur ces données.
2. **Valeurs dérivées signalées.** Si une donnée manque et qu'on la reconstitue (ex. trimestre absent = TTM − 3 trimestres), elle est marquée `dérivé` partout où elle apparaît.
3. **Dates explicites.** Date de collecte (UTC), dernière clôture utilisée, période de chaque statistique.
4. **Historique ≠ estimation.** Les estimations (consensus, DCF, scénarios) sont étiquetées comme telles.
5. **Pas de look-ahead.** Un indicateur ou un signal n'utilise que l'information disponible à la date.
6. **Observation ≠ interprétation.** Dans la partie cycles/sentiment, chaque point est classé `[Observation statistique]` ou `[Interprétation]`.
7. **Ne pas confirmer une opinion.** Les hypothèses sont fixées avant le résultat ; si le titre est cher, on le dit.

---

## Pipeline

```
fetch_data.py ─► data/*.csv + _metadata.json
                     │
data_loader.py ──────┤  normalisation des dates, contrôles qualité
                     ▼
analysis.py  ─► fundamentals · valuation · indicators · quant · cycles · backtest
                     │
                     ├─► results/*.csv + summary.json
charts.py    ─► figures/*.png
report.py    ─► report/<TICKER>_rapport_analyse.pdf
build_notebook.py ─► notebooks/<TICKER>_analyse.ipynb
```

Chaque analyse vit dans un **dossier de travail** (`data/`, `results/`, `figures/`, `report/`, `notebooks/`) ; le code est partagé dans `src/`.

---

## 1. Collecte et qualité des données — `fetch_data.py`, `data_loader.py`

| Élément | Détail |
|---|---|
| Prix | 10 ans journaliers / hebdo / mensuels, OHLCV + Adj Close, dividendes, splits |
| Intraday | 5 min (60 j) et 1 h (730 j) — limites Yahoo — pour le VWAP |
| Fondamentaux | Compte de résultat, bilan, flux : annuels et trimestriels ; `info` (TTM, multiples) |
| Consensus | Estimations BPA / CA, tendance et révisions, recommandations, objectifs de cours, historique des surprises |
| Contexte | Pairs, indices (^GSPC, ^NDX), ETF sectoriel, taux (^IRX, ^TNX), change si états en devise étrangère |

**Contrôles automatiques** : séances, doublons, NaN, volume nul, OHLC incohérents, rendements > 20 % confrontés au marché (un choc confirmé par l'indice n'est pas une erreur de données), couverture de chaque état financier (périodes vides listées).

**Garde-fous** : 3 tentatives par appel, journal des erreurs dans `_metadata.json`, fichier non créé si vide.

---

## 2. Analyse fondamentale — `fundamentals.py`

- **Croissance** : CA, résultat net, BPA (annuel + trimestriel, glissement annuel).
- **Marges** : brute, opérationnelle, EBITDA, nette ; R&D/CA ; SBC/CA ; capex/CA.
- **Rentabilité** : ROE, ROA (sur capitaux moyens), ROIC = EBIT × (1 − taux d'IS) / capital investi moyen.
- **Cash** : FCF = OCF − capex ; FCF après SBC ; FCF/RN ; OCF/RN.
- **Qualité des bénéfices** : accruals = (RN − OCF) / actif moyen ; écart RN vs résultat opérationnel (gains non opérationnels) ; DSO, DIO, DPO.
- **Structure financière** : ratio courant, liquidité réduite, trésorerie nette, dette/fonds propres, couverture des intérêts, retour à l'actionnaire / FCF.
- **Qualitatif** (moteurs de croissance, risques) : sources publiques datées, citées en annexe du rapport, **jamais utilisées dans les calculs**.

---

## 3. Valorisation — `valuation.py`

**Multiples** : P/E TTM et forward, PEG, P/S, VE/EBITDA, VE/EBIT, FCF yield, earnings yield — recalculés quand la définition Yahoo est ambiguë (VE, FCF), devise corrigée pour les ADR.

**Historique propre** : P/E TTM quotidien = cours / somme des 4 derniers BPA publiés, **daté au lendemain de la publication** ; moyenne, médiane, déciles et percentile actuel sur 3 ans, 5 ans, max.

**DCF à 3 scénarios** :

| Paramètre | Méthode |
|---|---|
| Base de départ | Consensus de CA de l'exercice en cours (Yahoo) + trimestre restant (« stub ») |
| Flux | FCF **après SBC** = CA × marge FCF ; marge interpolée linéairement début → fin |
| Horizon | 9 exercices + valeur terminale de Gordon-Shapiro |
| Actualisation | Convention mi-exercice, à partir de la dernière clôture |
| WACC | CAPM : rf = Treasury 10 ans ; bêta = moyenne(bêta Blume du titre, bêta de l'ETF sectoriel) ; ERP = hypothèse explicite |
| Scénarios | Bear / Base / Bull avec trajectoires de croissance, marges, WACC ± 1 pt, g terminal ; probabilités affichées |
| Sorties | Valeur par action, part de la valeur terminale, **sensibilité WACC × g**, **rendement implicite** (TRI qui égalise la valeur au cours) |

**Juste valeur** = 50 % DCF pondéré + 50 % objectif « multiples » du scénario central à 12 mois actualisé au coût des fonds propres.

---

## 4. Analyse technique — `indicators.py`

Formules codées en pandas (lissage de Wilder pour RSI, ATR, ADX) — pas de dépendance à une bibliothèque d'AT.

- **Tendance** : SMA 20/50/100/200, EMA 20/50/200, golden/death cross, ADX/DMI ; score 0–4 par unité de temps (journalier SMA50/200, hebdo SMA10/40, mensuel SMA6/12).
- **Momentum** : RSI 14, MACD (12, 26, 9), stochastique (14, 3, 3), ROC 12 et 63.
- **Volatilité** : Bollinger (20, 2σ), ATR 14, volatilité historique 20/60 j, drawdown.
- **Volume** : OBV, CMF 20, volume moyen, VWAP de séance (intraday) et VWAP ancré au dernier plus haut.
- **Niveaux** : pivots (±10 séances sur 2 ans et ±3 séances récentes) regroupés à ±2,5 % ; profil de volume 12 mois ; divergences RSI/prix sur les deux derniers pivots.

---

## 5. Analyse quantitative — `quant.py`

- Rendements journaliers / hebdo / mensuels, distribution (asymétrie, kurtosis, Jarque-Bera).
- TCAM, volatilité, **Sharpe** et **Sortino** vs T-bill, **Calmar**, drawdown max — sur 10 / 5 / 3 / 1 an, titre + pairs + indices.
- **VaR et CVaR** 95 % / 99 % : historique, gaussienne, Cornish-Fisher.
- Corrélations (hebdo 5 ans, journalier 1 an), **bêtas** vs S&P 500 et Nasdaq 100 (plusieurs fréquences), bêta glissant.
- Épisodes de drawdown > 25 %, périodes de stress datées, régimes de volatilité de marché (seuil calculé sans look-ahead).

---

## 6. Cycles et sentiment — `cycles.py`

- Réactions aux publications : gap d'ouverture, réaction J+1, run-up 10 j, dérive J+1→J+5, corrélation surprise/réaction.
- Statistiques après entrée en surachat (RSI > 70) / survente (RSI < 30).
- Phases accumulation / distribution (rendement 60 j × CMF moyen 60 j).
- Saisonnalité mensuelle, jour de la semaine, comportement après mouvements extrêmes.
- Taux de base : rendements futurs quand le titre est ≥ 30 % sous son plus haut 52 semaines (**biais du survivant signalé**).
- Excès spéculatif : écart au SMA200 et percentile, volumes anormaux, percentile de volatilité.

---

## 7. Backtesting — `backtest.py`

| Règle | Implémentation |
|---|---|
| Exécution | Signal à la clôture J → exécution à l'**ouverture J+1** (nuit portée par la position précédente) |
| Prix | Ajustés des dividendes |
| Frais | 10 bps par côté sur |Δ exposition| (paramètre `COST_BPS`) |
| Cash | Rémunéré au T-bill 13 semaines |
| Échantillons | Entraînement / test séparés + **walk-forward** (3 ans d'optimisation, 1 an de test) |
| Biais de sélection | Mêmes règles appliquées aux pairs et à l'ETF sectoriel |

Stratégies : Buy & Hold ; croisement SMA ; RSI à seuils (avec état) ; stratégie combinée tendance + momentum + filtre de volatilité.
Sorties : TCAM, volatilité, Sharpe, Sortino, drawdown max, Calmar, nombre de trades, taux de réussite, exposition, coûts cumulés.

---

## 8. Scénarios prospectifs — `analysis.forward_scenarios()`

Prix à 6 et 12 mois = BPA de l'exercice suivant (bas / moyen ajusté / haut du consensus) × P/E appliqué.
Chaque scénario liste catalyseurs, risques, croissance, multiples et une **probabilité justifiée** (total 100 %), puis l'espérance pondérée.

---

## 9. Synthèse — `analysis.scorecard()`

Six notes /10 fondées sur des règles chiffrées (qualité fondamentale, valorisation, technique, momentum, risque — 10 = faible —, potentiel de croissance), puis : sentiment global, juste valeur, zone d'achat, zone de prise de bénéfices, niveau d'invalidation, rapport rendement/risque, horizon et décision **BUY / HOLD / SELL**.

---

## Adapter la méthode à un autre titre

Le code est la **mise en œuvre de référence sur NVDA**. Pour un autre titre :

1. **`fetch_data.py`** : modifier `MAIN`, `PEERS`, `BENCH` (ETF sectoriel) et `FX` si un pair publie en devise étrangère.
2. **`fundamentals.py`** : vérifier la date de clôture d'exercice (`fiscal_label`, NVIDIA clôture fin janvier) et la logique du trimestre dérivé.
3. **`valuation.py`** : `VAL_DATE`, `FY27_END` (fin d'exercice en cours).
4. **`analysis.py`** : `scenarios()` (trajectoires DCF), `forward_scenarios()` (multiples, probabilités, catalyseurs), `ERP`, et les fenêtres de `quant.stress_periods()`.
5. **`report.py`** : le texte narratif contient des constats propres à NVDA (gouvernance, segments, sources) — les chiffres sont injectés automatiquement, mais les paragraphes d'interprétation doivent être réécrits.

Créer un dossier de travail, puis : `python src/run_all.py --workdir analyses/<TICKER>_<AAAA-MM> --fetch`.

---

## Limites connues

- yfinance : API non officielle (format et disponibilité non garantis), 4 exercices annuels seulement, décalage après publication, estimations non-GAAP sans date.
- DCF très sensible au WACC et à g ; la prime de risque est une hypothèse.
- Probabilités de scénarios = jugements argumentés, pas des fréquences.
- Statistiques conditionnelles sur un seul titre et peu d'épisodes indépendants.
- Backtests sans impact de marché ni fiscalité ; le choix du titre étudié introduit un biais de sélection.
