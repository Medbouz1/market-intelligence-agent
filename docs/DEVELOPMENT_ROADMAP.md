# Feuille de route de développement

Plan par phases : ce qui est fait, ce qui vient ensuite, ce qui vient plus tard. Une fonctionnalité n'est « faite » qu'une fois écrite et testée.

- Vue courte et hors périmètre : [ROADMAP.md](../ROADMAP.md).
- Détail des changements : [CHANGELOG.md](../CHANGELOG.md).

**Critère de réussite.** Si la session Claude s'arrête, la production continue avec les données des sources autorisées. Une donnée manquante est affichée manquante, jamais remplacée. Les textes peuvent manquer ; la collecte, les calculs, les contrôles et le rapport restent. Vu sans réseau, sur des documents de test : la même commande avec `--no-ai` rend une édition dégradée.

## 1. État

| Phase | Sujet | État au 2 décembre 2026 |
|---|---|---|
| 0 | Stabilisation | faite ; PR #3 et #4 fusionnées dans `main` |
| 1 | Conception | faite ; PR #5 fusionnée dans `main` |
| 2 | Collecte | faite |
| 3 | Couche IA | faite : session Claude, ou tout modèle d'API branché par une commande ; évaluation comparée à faire |
| 4 | Moteur quantitatif | en grande partie fait (partie 5) |
| 5 | Première édition autonome | commande faite, une édition complète produite ; série de dix à mesurer |
| 6 | Production sur un serveur | plus tard |
| 7 | Apprentissage | en partie fait (partie 6) |

## 2. Décisions du propriétaire (2 décembre 2026)

| Sujet | Décision |
|---|---|
| Produit | une seule newsletter par jour, une seule commande. L'ancienne procédure de 8 h devient l'ancienne voie : elle reste utilisable pour les éditions manuelles, les démonstrations et les anciens snapshots |
| Couche 3 | agent hybride (code et IA) : session Claude de l'abonnement, sans clé ni coût d'API ; tout modèle d'API en secours, ou seul, par une commande (décision du 29 décembre 2026) |
| Données | sources officielles gratuites par collecteurs, Yahoo Finance par yfinance pour un usage personnel. Licence à acheter avant toute publication commerciale ([DATA_SOURCES.md](DATA_SOURCES.md) §1) |
| Courtier | aucune connexion IBKR, aucun ordre, jamais |
| Conseil | aucune recommandation dans la newsletter. L'analyse d'actions garde ACHAT / CONSERVER / VENTE, résultat d'une méthode écrite, jamais un conseil personnalisé |
| Information | cinq sortes. Le code décide quatre catégories : établi, attribué, non réalisé, rumeur (jamais publiée). L'hypothèse est une nature à part, déclarée et contrôlée ([ARCHITECTURE.md](ARCHITECTURE.md) §6) |
| QUORUM / AlphaLab, serveur | plus tard |

## 3. Ce qui est fait, ce qui manque

**Phase 2 : collecte.**
- Fait : magasin brut, bundle contrôlé, dix collecteurs officiels, Yahoo Finance, normalisation, édition dégradée, commande de collecte seule.
- Manque : recoupement automatique entre sources (la liste `checks` du bundle est toujours vide) ; suppression automatique des vieux documents ; calendrier des jours fériés. Le fichier britannique ne garde que le mois en cours : une édition relancée au début du mois suivant n'a plus cette courbe.

**Phase 3 : couche IA.**
- Fait : tâches versionnées, session par fichiers, contrôle de preuve, catégories, journal, budget, adaptateurs d'API testés sans réseau.
- Manque : jeux d'évaluation et commande qui les exécute ; commande de synthèse des dépenses ; essai avec la vraie clé de chaque service.

**Phase 5 : première édition autonome.**
- Fait : neuf étapes, verrou, reprise, livraison, diagnostic d'échec. Une édition complète en mode CLOUD le 2 décembre 2026, sur le poste de développement : 10 pages, deux échanges avec la session, coût d'API nul.
- Manque : dix éditions consécutives sans intervention (critère de fin de phase).

## 4. Ensuite, dans l'ordre

1. **Mesurer dix éditions consécutives** en mode CLOUD : code 0, PDF livré, aucune intervention, causes d'absence lisibles.
2. **Résoudre les anticipations échues** dans l'édition automatique, avec des sources : écrit, à observer sur les premières échéances ([LEARNING_METHODOLOGY.md](LEARNING_METHODOLOGY.md) §3).
3. **Évaluer les hypothèses de marché** posées sur un cours en séance (EUR/USD, or, pétrole…) : écrit, sur la série du niveau de référence.
4. **Prévenir l'exploitant** : diagnostic d'échec livré, alertes de budget imprimées, notification ; reprise d'une copie de livraison en échec.
5. **Intégration continue** : rendre les démonstrations 0.3 à 0.6, exercer les commandes d'historique et d'évaluation, contrôler la documentation (liens, chemins locaux, adresses).
6. **Configuration** : écrire la section `[run]` dans la configuration livrée.
7. **Versions** : faire évoluer `code_version` (0.1.0 depuis l'origine), pour distinguer les éditions.
8. **Conservation** : appliquer la règle des 13 mois par une commande.
9. **Éditions manuelles** : mêmes contrôles que la voie automatique. Les mots interdits des secteurs ne valent pas encore pour tous les textes, « un chiffre, une seule place » ne couvre pas les marchés étendus, et les trois trajectoires ne sont exigées que si un risque en porte.

## 5. Phase 4 : moteur quantitatif

Les numéros sont stables. Un nouvel ajout prend le numéro suivant.

| N° | Ajout | État |
|---|---|---|
| 1 | Courbes souveraines et pentes par pays | fait : États-Unis, Allemagne, Royaume-Uni, Japon (2, 10, 30 ans). Ni courbe réelle, ni courbes `YC` de la zone euro |
| 2 | Horizons calculés | fait : 1 et 5 séances, mois, année, un an, extrêmes de 52 semaines, série de séances |
| 3 | Agenda en heure de Paris, importance par configuration | fait : Eurostat et Yahoo |
| 4 | Tableau macro enrichi | partiel : 7 statistiques Eurostat, 95 indicateurs de l'agenda de Yahoo, précédent révisé. Pas de sous-composantes |
| 5 | Stocks hebdomadaires de pétrole et de gaz | partiel : pétrole brut, quand l'agenda de Yahoo le donne |
| 6 | Écarts de crédit (OAS) | non : aucune source autorisée. Les fonds HYG et LQD montrent le crédit, présentés comme tels |
| 7 | Écarts OAT-Bund et BTP-Bund | non : aucune source autorisée |
| 8 | Consensus daté, surprises | partiel : consensus archivé avant la publication, ou trouvé par la recherche sur une page datée ; surprise calculée. Yahoo n'en donnait aucun le 2 décembre 2026. Pas de décompte des surprises |
| 9 | Performances en euros | non |
| 10 | Rotation sectorielle | fait avec des fonds cotés (11 américains, 19 européens) |
| 11 | Largeur de marché | fait : S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50 |
| 12 | Volatilité et CDS | partiel : VIX, VIX 3 mois, MOVE, volatilité réalisée. Ni VSTOXX, ni CDS |

Chaque ajout doit avoir sa source autorisée. Une donnée sans source reste absente, et le rapport le dit.

## 6. Phase 7 : apprentissage

| Sujet | État |
|---|---|
| Suivi lu à l'heure d'arrêt, pas à l'heure de génération | fait |
| Scores sous le seuil d'échantillon retirés du rapport | fait |
| Champ qui dit la base d'une probabilité (prix de marché, fréquence, jugement) | à faire |
| Résolution des anticipations et hypothèses en séance | fait, à observer (partie 4, points 2 et 3) |
| Faux positifs, types d'erreurs, comparaison par modèle et par version de consigne | plus tard |

## 7. Plus tard

- **Phase 6, serveur.** Image Docker et minuterie systemd : écrites, jamais exécutées ([deploy/README.md](../deploy/README.md)). À faire : audit du serveur, essai de l'image, sauvegardes, notifications, tests de reprise. Un conteneur n'a pas de session Claude : la couche 3 du serveur reste à choisir. PostgreSQL et une interface de stockage sont envisagés.
- **Mode HYBRIDE.** Modèles locaux pour l'extraction, une fois le matériel connu et la qualité mesurée ([TECH_STACK.md](TECH_STACK.md) §4).
- **QUORUM / AlphaLab.** Extraire les parties génériques quand un deuxième agent en aura besoin ([ALPHA_LAB_INTEGRATION.md](ALPHA_LAB_INTEGRATION.md)).
- **Licence de données.** Avant toute publication commerciale.

## 8. Décisions ouvertes

| Sujet | Question |
|---|---|
| Exemple figé de `equity_research/examples/` | il contient des données Yahoo brutes, versionnées avant la décision « rien de Yahoo dans git » : le garder, le remplacer ou le retirer ? |
| Bank of England et autres sources | autorisations à demander, ou collecteurs à éteindre ([DATA_SOURCES.md](DATA_SOURCES.md) §6) |
| Serveur | accès, canal de notification, lieu de diffusion du PDF |
| Fournisseurs d'API | clé, plafonds et budget d'essai, si le propriétaire les allume un jour ([COST_CONTROL.md](COST_CONTROL.md) §4) |
| Branches absorbées | suppression de celles des PR #1 et #2 ; rien n'est supprimé sans accord |

## 9. Blocages connus

| Blocage | Effet |
|---|---|
| Aucune source autorisée pour OAS, CSI 300, VSTOXX, CDS, OAT, BTP, probabilités implicites | « non collecté » |
| Aucune source de consensus utilisable par un programme | champ vide le plus souvent, aucune surprise calculée |
| Yahoo Finance peut limiter ou changer ses données sans préavis | édition dégradée, avec la cause |
| La session Claude dépend de l'application et de l'abonnement | sans elle, l'IA branchée en secours écrit l'édition ; sans secours, une alerte à 8 h 30 |
| Pas d'accès au serveur | phase 6 non démarrée |
