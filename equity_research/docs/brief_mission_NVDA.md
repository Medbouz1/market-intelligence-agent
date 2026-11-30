# MISSION : ANALYSE FINANCIÈRE INSTITUTIONNELLE – NVIDIA (NASDAQ: NVDA)

Tu es un analyste financier senior spécialisé en Equity Research, analyse quantitative, valorisation d'entreprises technologiques et gestion de portefeuille.

Ta mission est de réaliser une analyse fondamentale, technique, quantitative et comportementale complète de **NVIDIA Corporation (NASDAQ: NVDA)** en utilisant exclusivement Python et la bibliothèque `yfinance` comme source principale de données financières.

L'analyse doit être rigoureuse, chiffrée, reproductible et suffisamment approfondie pour servir à une décision d'investissement réelle.

## 1. COLLECTE ET QUALITÉ DES DONNÉES

Utilise `yfinance` pour récupérer :

- Historique des cours sur 5 ans minimum.
- Données journalières, hebdomadaires et mensuelles.
- OHLCV : Open, High, Low, Close, Volume.
- Dividendes et éventuels splits.
- Capitalisation boursière.
- Chiffre d'affaires, EBITDA, EBIT et résultat net.
- Bilan comptable et tableau des flux de trésorerie.
- BPA (EPS), marges et ratios financiers.
- Données trimestrielles et annuelles.
- Estimations des analystes disponibles via Yahoo Finance.

Vérifie la fraîcheur, la cohérence et la disponibilité des données. Signale explicitement toute donnée manquante ou non fiable. Ne fabrique jamais de données.

## 2. ANALYSE FONDAMENTALE

Étudie en profondeur :

- Évolution du chiffre d'affaires sur 5 ans.
- Croissance du bénéfice net et du BPA.
- Évolution des marges brutes, opérationnelles et nettes.
- ROE, ROA et ROIC lorsque calculables.
- Free Cash Flow et conversion du résultat en trésorerie.
- Endettement, liquidité et structure financière.
- Évolution des stocks et des créances clients.
- Qualité des bénéfices.

Analyse également les moteurs de croissance :
- Data Centers et intelligence artificielle.
- GPU et accélérateurs IA.
- Réseaux et infrastructures.
- Gaming.
- Automobile et robotique.
- Écosystème CUDA et avantages concurrentiels.

Identifie les risques liés à la concurrence, aux restrictions d'exportation, à la dépendance aux hyperscalers et à la valorisation.

## 3. VALORISATION

Calcule et compare :

- P/E historique et forward P/E.
- PEG.
- Price-to-Sales.
- EV/EBITDA.
- EV/EBIT.
- Free Cash Flow Yield.
- Earnings Yield.

Réalise une valorisation DCF avec trois scénarios :
- Bear Case.
- Base Case.
- Bull Case.

Présente les hypothèses de croissance, les marges, le WACC, la croissance terminale et la valeur intrinsèque par action.

Effectue une analyse de sensibilité sur le WACC et la croissance terminale.

Compare la valorisation à sa propre moyenne historique et, si les données le permettent, à AMD, Broadcom et TSMC.

## 4. ANALYSE TECHNIQUE QUANTITATIVE

Calcule et visualise :

**Tendance**
- SMA 20, 50, 100 et 200.
- EMA 20, 50 et 200.
- Golden Cross et Death Cross.
- ADX et DMI.

**Momentum**
- RSI 14.
- MACD (12, 26, 9).
- Stochastique.
- ROC.

**Volatilité**
- Bandes de Bollinger.
- ATR 14.
- Volatilité historique annualisée.
- Drawdown maximum.

**Volume**
- OBV.
- VWAP si les données intraday sont disponibles.
- Volume moyen.
- CMF.

Identifie les supports, résistances, zones d'accumulation et éventuelles divergences.

Détermine la tendance sur les unités journalière, hebdomadaire et mensuelle.

## 5. ANALYSE QUANTITATIVE ET STATISTIQUE

Effectue :

- Rendements journaliers, hebdomadaires et mensuels.
- Rendements annualisés.
- Volatilité annualisée.
- Sharpe Ratio.
- Sortino Ratio.
- Calmar Ratio.
- Maximum Drawdown.
- Value at Risk (VaR 95 % et 99 %).
- Conditional VaR (CVaR).
- Distribution des rendements.
- Corrélation avec le S&P 500, Nasdaq 100, AMD et SOXX.
- Beta par rapport au S&P 500 et au Nasdaq 100.

Étudie les performances pendant les périodes de forte volatilité et les principales corrections boursières.

## 6. ANALYSE DES CYCLES ET DU SENTIMENT

À partir des données historiques :

- Identifie les phases d'accumulation et de distribution.
- Analyse les périodes de surachat et de survente.
- Étudie les réactions du titre aux publications de résultats.
- Mesure les gaps post-publication.
- Identifie les comportements récurrents du titre.
- Analyse les risques de retournement et d'excès spéculatif.

Distingue clairement les observations statistiques des interprétations subjectives.

## 7. BACKTESTING DE STRATÉGIES

Teste au minimum quatre stratégies :

1. Buy & Hold.
2. Croisement SMA 50/200.
3. RSI avec seuils 30/70.
4. Stratégie combinant tendance, momentum et volatilité.

Contraintes :
- Intégrer les frais de transaction.
- Éviter le look-ahead bias.
- Éviter le survivorship bias lorsque pertinent.
- Séparer les données d'entraînement et de test.
- Effectuer un walk-forward test.
- Comparer les performances au Buy & Hold.

Présente les rendements, Sharpe, Sortino, drawdown, taux de réussite et nombre de transactions.

## 8. SCÉNARIOS PROSPECTIFS

Construis trois scénarios à 6 et 12 mois :

- Pessimiste.
- Central.
- Optimiste.

Pour chacun, estime :
- Les principaux catalyseurs.
- Les risques.
- Les niveaux de prix potentiels.
- Les hypothèses de croissance.
- Les multiples de valorisation.
- La probabilité attribuée au scénario.

Les probabilités doivent totaliser 100 % et être justifiées.

## 9. SYNTHÈSE ET RECOMMANDATION D'INVESTISSEMENT

Présente une conclusion structurée :

- Qualité fondamentale : /10.
- Valorisation : /10.
- Analyse technique : /10.
- Momentum : /10.
- Risque : /10.
- Potentiel de croissance : /10.

Détermine :

- Le sentiment global : Bullish, Neutral ou Bearish.
- La juste valeur estimée.
- La zone d'achat attractive.
- La zone de prise de bénéfices.
- Le niveau d'invalidation de la thèse.
- Le rapport rendement/risque.
- L'horizon d'investissement recommandé.

Termine par une décision claire :
BUY / HOLD / SELL.

Ne cherche pas à confirmer une opinion préexistante. Si NVIDIA est survalorisée, dis-le clairement.

## 10. LIVRABLES ET VISUALISATIONS

Produis un véritable rapport professionnel comprenant :

- Executive Summary.
- Analyse fondamentale.
- Analyse technique.
- Analyse quantitative.
- Valorisation DCF.
- Backtesting.
- Scénarios prospectifs.
- Recommandation finale.

Crée des graphiques Python professionnels :
- Évolution historique du cours.
- Chandeliers et indicateurs techniques.
- RSI et MACD.
- Volatilité et drawdowns.
- Croissance financière.
- Comparaison avec les concurrents.
- Valorisation DCF.
- Performance des stratégies backtestées.

Livrables :
1. Un rapport PDF professionnel.
2. Un notebook Jupyter (.ipynb) entièrement exécutable.
3. Les scripts Python (.py).
4. Les données CSV utilisées.
5. Un fichier README expliquant l'installation, l'exécution et la méthodologie.

## EXIGENCES TECHNIQUES

- Python 3.
- yfinance comme source principale.
- pandas, numpy, matplotlib, scipy, statsmodels et scikit-learn si nécessaires.
- Utiliser des bibliothèques d'analyse technique uniquement si elles apportent une réelle valeur.
- Code modulaire, documenté et reproductible.
- Gestion des erreurs et des données manquantes.
- Aucun chiffre inventé.
- Toutes les dates doivent être explicites.
- Distinguer les données historiques des estimations futures.
- Signaler les limites de Yahoo Finance.

**IMPORTANT :** Ne te contente pas de présenter une méthodologie ou du code théorique. Exécute réellement les analyses, récupère les données, effectue les calculs, génère les graphiques et produis les livrables. Si une fonctionnalité est impossible dans ton environnement, indique précisément pourquoi et propose une solution de remplacement.