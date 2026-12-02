# Ancienne et nouvelle méthode : comparaison

> **Document historique** (passage au schéma 0.3, décembre 2026). Il ne décrit pas l'édition automatique. État actuel : [ARCHITECTURE.md](ARCHITECTURE.md).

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

L'édition réelle du 1er décembre (cutoff 8h00, Paris) a été produite deux fois. La première fois par la tâche de 8h, en schéma 0.1. La seconde fois en schéma 0.3, avec une recherche web publique complémentaire menée le soir même et limitée aux sources publiées avant le cutoff. Les deux éditions restent hors dépôt. Les chiffres ci-dessous décrivent le processus, pas les marchés.

| Mesure | Édition 0.1 (8h) | Édition 0.3 (validation) |
|---|---|---|
| Marchés du tableau | 12, sans statut de vérification | 12, tous confirmés : source officielle, ou au moins deux origines indépendantes concordantes |
| Marchés étendus | 0 | 17 configurés, dont 16 valorisés (1 indisponible, signalé) |
| Statistiques structurées | 0 (texte libre) | 17 : 10 publiées et 7 à venir ; consensus retenu seulement s'il est daté avant la publication |
| Sources | Identifiant et URL | 106 sources citées, avec publication, consultation, mode de lecture et origine |
| Journal de collecte | Libre, hors rapport | 377 pages tentées : 287 lues, 90 échecs ou pages écartées, affichés par statut et par site |
| Scénarios | 3 risques × 2 trajectoires, sans probabilité | 3 risques × 3 trajectoires. Probabilités pour le risque Fed seulement, tirées de probabilités implicites de marché datées (CME FedWatch) ; les deux autres risques n'en ont pas, faute de base |
| Secteurs et opportunités | Absents | 9 secteurs ; opportunités : « aucune », explicitement |
| Analyse technique | Absente | S&P 500 et Nasdaq 100 sur 2 515 séances (historique local) ; indicateurs vérifiés par un recalcul indépendant |
| Registre des anticipations | Absent | 9 scénarios enregistrés, à résoudre à leur échéance |
| Avertissements automatiques | 0 : les problèmes étaient invisibles | 46, tous explicables : extraits absents dans le journal de 8h, sources publiées sans heure, valeurs réalisées de source non officielle, recherche terminée après le cutoff |
| Pages du PDF | 5 | 21 : 13 d'analyse et 8 d'annexe de traçabilité |
| Génération par le code | < 2 s | 2 s |

**Problèmes que la nouvelle méthode a fait apparaître dans l'édition de 8h :**
- une source publiée après le cutoff (08:04, sans fuseau) servait à une lecture attribuée et à deux recoupements. Elle est retirée ;
- des republications d'une même dépêche Reuters comptaient comme des recoupements distincts ;
- des recoupements pris à une autre heure, ou hors de la tolérance, étaient comptés comme concordants ;
- une variation de l'or arrondie par l'agence a été remplacée par la valeur publiée plus précise ;
- la variation du Brent traversait un changement de contrat. Elle est désormais neutralisée et expliquée ;
- des chiffres lus dans un résumé produit par l'outil de lecture ont été relus dans le texte brut ou écartés.

**Coût et durée.** La collecte web reste faite par l'IA ; le code ne fait aucun appel réseau. Le complément de recherche de la validation a mobilisé cinq agents en parallèle (environ 30 minutes) puis cinq vérificateurs (environ 30 minutes). C'est nettement plus que la tâche de 8h, qui dure une dizaine de minutes. Pour la production quotidienne, il faut donc choisir un périmètre :
- le cœur (12 marchés, publications du jour, scénarios) tient dans la fenêtre du matin ;
- le cross-asset étendu et les secteurs peuvent être limités aux instruments réellement utiles, grâce à la configuration.
