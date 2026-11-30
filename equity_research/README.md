# equity-research-method

Méthode d'**analyse financière institutionnelle d'une action**, entièrement en Python avec **yfinance** comme source :
fondamentaux, valorisation (multiples + DCF à 3 scénarios), analyse technique, statistiques de risque, cycles et sentiment,
backtests sans look-ahead, scénarios à 6/12 mois et recommandation BUY / HOLD / SELL.

📘 **Méthode détaillée : [METHODOLOGY.md](METHODOLOGY.md)**
📊 **Exemple de référence : [NVIDIA (NVDA), novembre 2026](examples/NVDA_2026-11/)** — rapport PDF de 24 pages, notebook exécuté, 17 graphiques, données et résultats.

> Projet d'analyse à visée informative. Ne constitue pas un conseil en investissement personnalisé.

## Démarrage rapide

```bash
git clone https://github.com/Medbouz1/equity-research-method.git
cd equity-research-method
python -m venv .venv
# Windows : .venv\Scripts\activate      macOS/Linux : source .venv/bin/activate
pip install -r requirements.txt

# Rejouer l'exemple de référence à partir des données figées
python src/run_all.py

# Nouvelle analyse avec collecte yfinance fraîche (dossier de travail séparé)
python src/run_all.py --workdir analyses/NVDA_2027-02 --fetch
```

Notebook : `jupyter lab examples/NVDA_2026-11/notebooks/NVDA_analyse.ipynb` puis *Run All*.

## Structure

```
equity-research-method/
├── METHODOLOGY.md            # la méthode, étape par étape, et comment l'adapter à un autre titre
├── docs/
│   └── brief_mission_NVDA.md # cahier des charges d'origine de l'analyse NVDA
├── src/                      # code partagé (mise en œuvre de référence)
│   ├── paths.py              # dossier de travail (EQR_WORKDIR / --workdir)
│   ├── fetch_data.py         # collecte yfinance → data/
│   ├── data_loader.py        # chargement + contrôles qualité
│   ├── fundamentals.py       # états financiers, ratios, qualité des bénéfices
│   ├── valuation.py          # multiples, P/E historique, pairs, DCF, sensibilité
│   ├── indicators.py         # indicateurs techniques, supports/résistances, VWAP
│   ├── quant.py              # risque, VaR/CVaR, bêtas, drawdowns, stress
│   ├── cycles.py             # publications, RSI, phases, saisonnalité
│   ├── backtest.py           # moteur de backtest, optimisation, walk-forward
│   ├── analysis.py           # orchestration + hypothèses + notation
│   ├── charts.py             # graphiques
│   ├── report.py             # rapport PDF
│   ├── build_notebook.py     # génère le notebook
│   └── run_all.py            # point d'entrée
└── examples/
    └── NVDA_2026-11/         # exemple de référence (données figées au 27/11/2026)
        ├── README.md
        ├── report/NVDA_rapport_analyse.pdf
        ├── notebooks/NVDA_analyse.ipynb
        ├── figures/          # 17 PNG
        ├── results/          # 49 tableaux + summary.json
        └── data/             # 62 fichiers yfinance bruts + _metadata.json
```

## Ce que couvre la méthode

| Bloc | Contenu |
|---|---|
| Données | Prix 10 ans (J/H/M), intraday, états annuels et trimestriels, consensus, pairs, indices, taux ; contrôles qualité automatiques |
| Fondamental | Croissance, marges, ROE/ROA/ROIC, FCF et conversion, accruals, BFR (DSO/DIO/DPO), liquidité, dette |
| Valorisation | P/E, PEG, P/S, VE/EBITDA, VE/EBIT, FCF yield, earnings yield ; P/E historique ; pairs ; DCF Bear/Base/Bull, sensibilité, rendement implicite |
| Technique | SMA/EMA, croisements, ADX/DMI, RSI, MACD, stochastique, ROC, Bollinger, ATR, vol. historique, OBV, CMF, VWAP, S/R, divergences |
| Quantitatif | Sharpe, Sortino, Calmar, VaR/CVaR (3 méthodes), distribution, corrélations, bêtas, stress tests |
| Cycles | Réactions aux résultats, surachat/survente, accumulation/distribution, saisonnalité, excès spéculatif |
| Backtests | 4 stratégies, frais, exécution J+1, train/test, walk-forward, robustesse sur les pairs |
| Synthèse | Scénarios 6/12 mois probabilisés, notes /10, juste valeur, zones, invalidation, décision |

## Exigences

Python 3.10+ (testé en 3.12 sous Windows et 3.13 sous Linux). Dépendances dans `requirements.txt`.
yfinance nécessite un accès réseau à Yahoo Finance pour la collecte ; l'exemple se rejoue sans réseau.
