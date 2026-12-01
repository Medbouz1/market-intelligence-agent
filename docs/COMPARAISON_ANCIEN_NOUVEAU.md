# Ancienne et nouvelle méthode : comparaison

Ce document compare la veille produite jusqu'au 1er décembre 2026 (schéma 0.1 en production, 0.2 en revue) avec le système d'intelligence de marché (schéma 0.3). La section 3 donne les résultats mesurés sur l'édition réelle du 1er décembre, reconstituée en 0.3. Les éditions réelles restent hors dépôt.

## 1. Collecte et fiabilité des données

| Sujet | Avant (0.1 / 0.2) | Maintenant (0.3) |
|---|---|---|
| Horodatage d'une donnée | Un seul champ `asof` ; heures déduites enregistrées comme réelles | Observation, publication, collecte, avec la précision de l'heure (exacte, conventionnelle, date, estimée) |
| Source | Identifiant et URL | Classe (officielle, agence, agrégateur, calendrier, estimée), origine du contenu, publication, consultation, mode de lecture |
| Indépendance | Non modélisée : une dépêche Reuters reprise par deux sites comptait deux fois | Origine calculée ; deux relais d'une même origine = une seule source |
| Vérification | Texte libre dans les notes | Statut (confirmé, source unique, contradictoire, non vérifié, estimé) ; « confirmé » exige une source officielle ou deux origines indépendantes, sinon blocage |
| Niveau de confiance | Absent | Calculé par règles (élevée, moyenne, faible) avec ses raisons |
| Type de donnée | Mêlé au statut (« clôture » pour un settlement) | Clôture, settlement, fixing, rendement de courbe, spot, future… ; contrat obligatoire pour un future |
| Contradictions | Choix implicite d'une valeur | Écart documenté ; la valeur divergente reste visible |
| Point-in-time | Contrôlé pour les cotations seulement | Contrôlé pour toute source citée (marchés, faits, diagnostic, publications) |
| Lecture des pages | Résumés de l'outil acceptés | Mode de lecture déclaré ; un chiffre lu en résumé est refusé ; extrait mot pour mot conservé |
| Journal de collecte | Journal libre, hors rapport | Journal structuré (réussites et échecs) affiché dans les limites des données |
| Calendrier de l'édition | « Édition de 8h00 » | Données arrêtées, fenêtre de collecte réelle, heure de génération, version du code |

## 2. Analyse

| Sujet | Avant | Maintenant |
|---|---|---|
| Statistiques | Texte libre | Réalisé, consensus daté, précédent, révisé ; surprise et variation calculées séparément ; sensibilité, déjà intégré, réaction |
| Marchés suivis | 12 instruments | 12 plus un univers étendu configurable : indices US, européens et asiatiques, Treasury 30 ans, DXY, USD/JPY, GBP/USD, argent, gaz, cuivre, VIX, crédit IG et HY |
| Grandeurs dérivées | Interdites | Pentes et écarts de taux calculés, avec l'écart d'heures entre les observations |
| Relations entre actifs | Phrase d'interprétation | Régime descriptif ; co-mouvements : observé, concomitant, cohérent statistiquement ou historique insuffisant ; lectures typées (corrélation, attribution, hypothèse avec alternatives) |
| Scénarios | Défavorable et détente | Central, favorable, défavorable ; déclencheurs mesurables, horizon daté, actifs, confirmations, invalidation ; probabilités justifiées et sommant à 100, ou absentes faute de base |
| Secteurs | Absents | Catalyseurs, risques, performance relative, sociétés exposées, nature structurelle ou conjoncturelle |
| Opportunités | Absentes | Hypothèses de marché documentées, ou « aucune » explicite ; jamais de recommandation |
| Analyse technique | Absente | MM20/50/100/200, RSI, MACD, ATR, volatilité historique, momentum, supports et résistances, sur historique local ; « historique insuffisant » sinon |
| Portefeuille | Poids additionnant des devises différentes | Conversion par taux sourcés, concentration (HHI), sensibilité aux taux, liens avec les scénarios ; IBKR jamais connecté |
| Mémoire des anticipations | Aucune | Registre des scénarios et des hypothèses, résolutions sourcées, Brier, log-loss, calibration, rendement hypothétique après coûts, avec seuil d'échantillon |

## 3. Résultats mesurés sur l'édition réelle du 1er décembre

Complété après la génération de l'édition de validation (voir plus bas).
