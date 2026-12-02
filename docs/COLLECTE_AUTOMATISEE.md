# Recherche web et vérification des sources — Market Intelligence

> **Méthode opérationnelle active :** consulter [la méthode web du 27 novembre](METHODE_WEB_DU_VENDREDI.md) et le [prompt opérationnel](../prompts/market_intelligence_fr.md). Ce document remplace les anciennes pistes de collecte automatisée pour les éditions quotidiennes.

> **Évolution en cours de décision (2 décembre 2026).** L'[architecture cible](ARCHITECTURE.md) prévoit des collecteurs vers des sources officielles ([DATA_SOURCES.md](DATA_SOURCES.md)) et des fournisseurs d'IA par API. Tant que l'utilisateur n'a pas validé la phase 2 de la [feuille de route](DEVELOPMENT_ROADMAP.md), les règles ci-dessous restent celles de la production quotidienne.

## Périmètre utilisé au quotidien

L'agent effectue la recherche avec les fonctions ordinaires de recherche web et de navigation de sa session :
1. formuler des requêtes ciblées sur les marchés et les actualités depuis le rapport précédent ;
2. ouvrir les pages publiques réellement accessibles ;
3. privilégier les sources primaires pour les données et les communiqués ;
4. recouper les valeurs et les explications avec des sources financières accessibles, notamment Reuters lorsqu'un article est consultable ;
5. relever les URL exactes, les dates/horaires, les fuseaux, les statuts et les limites ;
6. distinguer faits, interprétations attribuées et hypothèses ;
7. remplir le snapshot, exécuter les contrôles et produire le PDF/JSON.

## Ce qui n'est pas utilisé dans cette méthode

- Aucun collecteur FRED, SEC, Reuters ou autre API.
- Aucune clé API, token, compte, abonnement ou connecteur supplémentaire.
- Aucun scraping, contournement de paywall ou collecte automatisée non autorisée.
- Aucune connexion IBKR.

Les références API éventuellement citées dans le registre de sources sont des informations documentaires, pas des dépendances de cette méthode. Ne pas les activer pour reproduire le workflow quotidien.

## Limites

Une page publique peut être différée, incomplète, inaccessible ou protégée par un paywall. L'accès à une page ne prouve pas le temps réel ni un droit de redistribution. Le navigateur peut lire une source ; il ne transforme pas automatiquement une donnée en observation officielle ou comparable.

Si une valeur ne peut pas être vérifiée, conserver value=null et status=unavailable. Ne jamais reprendre silencieusement une ancienne observation.

## Rôle du code Python

Le code du dépôt intervient **après** la recherche web. Il :
- crée un journal de recherche et un snapshot vierges ;
- vérifie les champs, les URLs et les horodatages fournis ;
- génère le rapport PDF A4 et le JSON.

Il ne collecte aucune donnée externe. Voir [l'architecture](ARCHITECTURE.md) et [la checklist qualité](QUALITY_CHECKLIST.md).
