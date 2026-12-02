# Feuille de route de développement

Plan de la transformation du Market Intelligence Agent en premier moteur de QUORUM AI. Le travail avance par phases. Chaque phase se termine par :
- un livrable vérifiable ;
- des tests ;
- le cas échéant, une décision de l'utilisateur (porte de validation, notée **Décision**).

Une fonctionnalité n'est marquée « livrée » qu'une fois implémentée et testée.

**Critère de réussite global.** Si l'abonnement conversationnel s'arrête, la production continue avec les données des sources autorisées. Une donnée manquante est affichée comme manquante, jamais remplacée. La qualité de la rédaction peut varier ; la chaîne, les calculs et la production du rapport restent opérationnels. Sans licence de données de marché, la couverture automatique se limite aux UST 2 et 10 ans, aux Bund 2 et 10 ans et à l'EUR/USD en taux de référence BCE de la veille (voir « Porte avant la phase 5 »).

## Ordre retenu

L'ordre suit la priorité : rendre la production autonome avant de l'enrichir.

```
0 Stabilisation ─► 1 Conception ─► 2 Collecte ─► 3 Couche IA ─► décision licence ─► 5 Première édition autonome ─► 6 Production serveur
                                                                                                    │
                                                                         4 Moteur quantitatif ◄─────┘ (enrichissements, ensuite)
                                                                         7 Apprentissage (continu, corrections d'abord)
```

La phase 4 (ajouts du moteur quantitatif, liste numérotée plus bas) passe **après** la première édition autonome : enrichir une chaîne qui dépend encore d'une session d'assistant ne réduit pas le risque principal.

**Étapes de la mission et phases.**
- Étape A : Python et API d'IA dans le nuage (phase 3).
- Étape B : routeur et API interchangeables (phases 3 à 5).
- Étape C : modèles locaux et API, quand le serveur héberge des modèles (phase 6 et après).

La production pilotée par l'assistant n'est pas une de ces étapes : c'est « la voie actuelle ». Elle reste la voie de production jusqu'à la bascule ([OPERATIONS.md](OPERATIONS.md) §4), puis devient la voie de secours.

## Phase 0 : stabilisation (livrée le 2 décembre 2026 ; fusion en attente de décision)

| Livrable | Statut |
|---|---|
| Analyse des PR #3 et #4 et de leur dépendance | fait |
| Correction des trois échecs de rendu de la CI (police large de Linux) : horodatage du bandeau jamais abrégé, colonne de variation des valeurs à suivre dimensionnée par son contenu, tuiles en trois lignes de quatre | fait, CI verte |
| `--config` transmis au rendu texte et PDF (incohérence entre la documentation et le code) | fait |
| Tests de mise en page avec la police large (Vera, fournie avec ReportLab) sur toute machine | fait |

Ordre d'intégration proposé :
1. #3 dans `main` ;
2. #4 dans `main` (sa base devient `main`) ;
3. `feat/quorum-fondations` (phase 1).

Fusion avec commit de fusion, pour préserver l'historique.

**Décision** : fusion des PR #3 puis #4.

## Phase 1 : conception (branche `feat/quorum-fondations`)

Livrables : [ARCHITECTURE.md](ARCHITECTURE.md), [TECH_STACK.md](TECH_STACK.md), [DATA_CONTRACT.md](DATA_CONTRACT.md), [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md), [DATA_SOURCES.md](DATA_SOURCES.md), [COST_CONTROL.md](COST_CONTROL.md), [OPERATIONS.md](OPERATIONS.md), [LEARNING_METHODOLOGY.md](LEARNING_METHODOLOGY.md), [CHANGELOG.md](../CHANGELOG.md), étude de la newsletter de référence (hors dépôt).

**Décision** : validation de l'architecture et de l'ordre des phases.

## Phase 2 : collecte automatisable

**Objectif.** Un bundle et un snapshot produits par du code, sans assistant conversationnel, pour les données de marché et les publications officielles des sources autorisées. Sans licence, les données de marché couvertes sont :
- UST 2 et 10 ans (flux XML du Trésor US) ;
- Bund 2 et 10 ans (API de la Bundesbank) ;
- EUR/USD, en taux de référence BCE de la veille (`data_type = "reference_rate"`), pas un cours au comptant à 8h.

S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI restent « non collecté ».

**Livrables.**
- magasin brut (ajout seul) ;
- bundle version 1 et ses contrôles ;
- fonction `fetch` unique, avec un User-Agent stable qui identifie le projet ;
- premiers collecteurs de classe A ([DATA_SOURCES.md](DATA_SOURCES.md) §6), d'abord Trésor US, taux de référence BCE et Bundesbank ;
- sources critiques déclarées dans la configuration (`[collect] critical_sources`) ;
- normalisation vers le snapshot (`normalize.py`). Elle calcule ce que l'assistant fournissait :
  - `change_value`, à partir de l'observation précédente du même instrument et du même `data_type` dans l'historique local (`change_origin = "computed"`, `comparison_basis` = date de cette observation) ;
  - `markets[].status`, d'après le `data_type` ;
  - `verification.status`, d'après les recoupements et les règles 0.3 existantes (source officielle ou deux origines indépendantes : `confirmed`). Le code de provenance actuel vérifie un statut déclaré ; il ne le calcule pas ;
- mode de validation des données seules pour l'étape ④ (par exemple `validate(data, stage="data")`). Il est à écrire : `engine.validate` actuel exige le diagnostic, trois risques, trois événements et le rendez-vous clé ;
- schéma 0.4 :
  - `edition.production` (`mode`, `pipeline`, `bundle_id`, `stages`, `missing`), `sources[].document`, `markets[].collector` ;
  - en mode `degraded`, les blocs rédigés des schémas 0.2 et 0.3 deviennent facultatifs ; chaque bloc absent est listé dans `edition.production.missing[]` ;
- tests de version de `engine`, `view` et `cli` : 0.4 et suivantes traitées comme des sur-ensembles de 0.3 ;
- `crossasset` : « indéterminé » dès qu'un instrument attendu n'a pas été collecté ;
- avertissement « recherche terminée après le cutoff » adapté au pipeline `automated`, où la collecte après l'heure d'arrêt est normale ([OPERATIONS.md](OPERATIONS.md) §3) ;
- commande de collecte seule.

**Acceptation.**
- Tous les collecteurs ont des tests sur documents archivés, sans réseau.
- Une collecte réelle de 5 jours ouvrés produit des bundles valides.
- Leurs valeurs sont comparées à l'édition de l'assistant du même jour : seulement pour un même instrument, un même `data_type` et une même date d'observation, aux tolérances près. Tout autre écart est enregistré et expliqué ; il n'a pas à concorder.
- Les snapshots 0.1 à 0.3 restent validés et rendus à l'identique (tests de non-régression).

**Décision.** Autoriser des collecteurs réseau vers des sources officielles. Cela lève la règle antérieure « aucun collecteur, aucune API » (voir [COLLECTE_AUTOMATISEE.md](COLLECTE_AUTOMATISEE.md)). S'y ajoute la création éventuelle de comptes gratuits (classe B).

## Phase 3 : couche IA indépendante des fournisseurs

**Objectif.** Une couche IA indépendante des fournisseurs (interface, routeur, budget, contrôle de preuve) et les tâches d'extraction. La rédaction suit en phase 5.

**Livrables.**
- interface et types, adaptateur de rejeu, journal des appels, budget ;
- contrôle de preuve, validation par schéma ;
- adaptateur Anthropic (premier fournisseur) ;
- routeur et disjoncteur ;
- adaptateur compatible OpenAI, avec son profil local ;
- jeux d'évaluation des tâches d'extraction ;
- schéma 0.5 : `edition.production.ai` et `*.extraction` ;
- avis d'édition dégradée, rendu à partir de `edition.production.missing[].block` :
  - bandeau « ÉDITION DÉGRADÉE » en page 1 ;
  - une ligne sous le bandeau qui nomme les blocs absents ;
  - la liste complète, avec les causes, en tête du bloc « Limites des données » de la partie 6 (Agenda, sources et limites) ;
- commande de synthèse des coûts.

**Acceptation.**
- Tests sans réseau sur réponses archivées.
- Un appel réel par tâche, avec un budget d'essai approuvé.
- Le mode dégradé est déclenché et rendu dans les cas « budget nul » et « aucun fournisseur ».
- Les snapshots 0.1 à 0.4 restent validés et rendus (tests de non-régression).

**Décision.**
- Création d'une clé d'API Anthropic dédiée, avec plafond de dépense ;
- montants des plafonds ([COST_CONTROL.md](COST_CONTROL.md) §4) ;
- budget des essais.

## Porte avant la phase 5 : licence de données de marché

**Décision.** Prendre ou non une licence de données de marché, avec droits de stockage, d'affichage et d'usage par une IA ([DATA_SOURCES.md](DATA_SOURCES.md) §5.1, §5.7 et §6). Offres et prix restent à vérifier.

Sans licence :
- les éditions automatiques couvrent seulement les UST 2 et 10 ans, les Bund 2 et 10 ans et l'EUR/USD en taux de référence BCE de la veille (phase 2) ;
- S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI sont « non collecté » ;
- chaque édition automatique est dégradée par construction ;
- les règles de régime et les co-mouvements qui demandent ces instruments donnent « indéterminé » ;
- la phase 5 se déroule quand même, sur ce périmètre.

Avec licence, le collecteur du fournisseur suit les règles de la phase 2 et rejoint la chaîne avant la phase 5.

## Phase 5 : première édition autonome

**Objectif.** La commande `market-intelligence-run` produit une édition, de la collecte au PDF, sans intervention. D'abord sur le poste actuel. Sans licence, l'édition ne couvre que les données des sources autorisées et sort dégradée.

**Livrables.**
- orchestrateur : étapes, verrou, état, reprise, issues ;
- nouvelle entrée `market-intelligence-run` dans `[project.scripts]` de `pyproject.toml`, comme `market-intelligence-history` et `market-intelligence-eval`. La commande `market-intelligence --input` reste inchangée ;
- découpage de `engine.build_report` :
  - à l'étape ⑤, avant la rédaction, l'analyse des données seules : provenance et confiance, surprises macro, écarts calculés, régime, co-mouvements, indicateurs techniques ;
  - à l'étape ⑦, les contrôles et analyses des blocs rédigés : scénarios, secteurs et opportunités, `scenario_links` ;
- tâches de rédaction. Chaque bloc rédigé obligatoire des schémas 0.2 et 0.3 a sa tâche, d'extraction (③) ou de rédaction (⑥) ;
- jeu d'évaluation de la rédaction. Mesure de qualité : part des textes qui passent le contrôle de preuve et la garde anti-recommandation, plus une note de relecture humaine sur liste de contrôle. Pendant la période d'amorçage seulement, une route peut porter `allow_unevaluated = true`, qui admet un candidat jamais évalué ;
- contrôle final (⑦), qui valide les blocs rédigés ;
- diagnostic d'échec ;
- comparaison automatique avec l'édition de l'assistant, selon la règle de la phase 2 (même instrument, même `data_type`, même date d'observation).

**Acceptation.** 10 éditions consécutives sans intervention ([OPERATIONS.md](OPERATIONS.md) §4).

**Décision.** Bascule : la voie actuelle passe en secours.

## Phase 6 : production sur le serveur

**Objectif.** Génération quotidienne autonome sur le serveur Ubuntu existant.

**Livrables.**
- audit du serveur (Docker, PostgreSQL, systemd, sauvegardes, dépendances), sans rien installer avant. Ces éléments sont déclarés par l'utilisateur, à confirmer par cet audit ;
- image Docker ;
- minuterie systemd ;
- interface `storage/` et schéma PostgreSQL `mia` ;
- import des fichiers existants ;
- notifications et surveillance ;
- tests de reprise.

**Acceptation.** 10 éditions autonomes sur le serveur. Reprise vérifiée pour chaque cas de [OPERATIONS.md](OPERATIONS.md) §3.

**Décision.**
- Accès au serveur et inventaire ;
- canal de notification ;
- emplacement de diffusion du PDF.

## Phase 4 : moteur quantitatif (après la phase 5)

Liste unique des ajouts de la phase 4. Les autres documents y renvoient par son numéro (« phase 4, n° 3 »). Les numéros sont stables : un nouvel ajout prend le numéro suivant ; un ajout abandonné garde le sien, marqué « abandonné ».

Classement : disponibilité des données d'abord (classe A, puis classe B, puis source à confirmer, puis licence ; classes de [DATA_SOURCES.md](DATA_SOURCES.md) §2), valeur et effort ensuite.

| N° | Ajout | Données | Sans source autorisée |
|---|---|---|---|
| 1 | Courbes souveraines et pentes par pays : Trésor US (30 ans, courbe réelle), Bundesbank (30 ans), gilts, JGB, courbes `YC` de la zone euro | classe A ; codes de séries et conditions de réutilisation à confirmer ([DATA_SOURCES.md](DATA_SOURCES.md) §3.1) | « non collecté » |
| 2 | Horizons calculés : 5 séances, semaine en cours, depuis le début de l'année, écart au plus haut sur 52 semaines, séries | classe A, à partir de l'historique local, pour les instruments collectés seulement (taux, taux de référence BCE) | indices et matières premières : aucun horizon sans licence ([DATA_SOURCES.md](DATA_SOURCES.md) §5.1) |
| 3 | Agenda du lendemain en heure de Paris, importance fixée par la configuration | classe A : flux Fed et BCE, calendrier Eurostat ; consensus exclu (n° 8) | « non collecté » |
| 4 | Tableau macro enrichi : sous-composantes, précédent révisé (le décompte des surprises est au n° 8) | classe A (Eurostat, BLS v1) ; classe B pour BLS v2, BEA et Census, si les comptes sont créés | « non collecté » |
| 5 | Stocks hebdomadaires de pétrole et de gaz | classe B : EIA (clé gratuite) | « non collecté » |
| 6 | Crédit : écarts OAS ICE BofA (US IG, US HY ; euro HY à vérifier) | classe B : FRED, datés J−1 ; séries « Pre-Approval Required » : accords écrits d'ICE et de la Fed de Saint-Louis exigés, archivage interdit par l'API FRED ([DATA_SOURCES.md](DATA_SOURCES.md) §3.5, §5.3) | « non collecté » |
| 7 | Écarts OAT-Bund et BTP-Bund | source P1 à confirmer : Webstat (classe B), Banca d'Italia, Banco de España ([DATA_SOURCES.md](DATA_SOURCES.md) §5.10) | non calculés |
| 8 | Consensus daté et décompte des surprises | licence d'un fournisseur de consensus (à vérifier), ou article daté en mode manuel ([DATA_SOURCES.md](DATA_SOURCES.md) §5.8) | champ vide, aucune surprise calculée |
| 9 | Performances en euros, calculées avec les taux de référence BCE ; conventions de cotation explicites et testées | taux de classe A, mais les prix convertis (indices, matières premières) demandent la licence | non calculées |
| 10 | Rotation sectorielle (Stoxx 600, GICS du S&P 500) | licence ([DATA_SOURCES.md](DATA_SOURCES.md) §5.2) | « non mesurée » |
| 11 | Largeur de marché, d'abord sur des indices courts (CAC 40, Euro Stoxx 50, Dow Jones) | licence : cours des constituants ([DATA_SOURCES.md](DATA_SOURCES.md) §3.3, §5.1) | non calculée |
| 12 | Volatilité (VIX, VSTOXX, MOVE) et CDS indiciels (iTraxx, CDX) | licence ou accord écrit ; `VIXCLS` de FRED si ses droits le permettent ([DATA_SOURCES.md](DATA_SOURCES.md) §5.3 à §5.5) | « non collecté » |

Schéma 0.6 : `sector_indices`, `constituents`, `curves`, ajoutés de façon additive. Les snapshots antérieurs restent validés, avec des tests de non-régression.

Chaque ajout doit avoir sa source autorisée ([DATA_SOURCES.md](DATA_SOURCES.md)). Une donnée sans source reste absente du rapport, et cette absence est indiquée.

## Phase 7 : apprentissage (continu)

**Corrections à faire d'abord.** Écarts entre le code et la documentation, relevés le 2 décembre ; voir [LEARNING_METHODOLOGY.md](LEARNING_METHODOLOGY.md).

| Priorité | Correction |
|---|---|
| P0 | Le suivi des anticipations lit le registre et l'historique au moment de la génération, pas à l'heure d'arrêt de l'édition. Une édition régénérée intègre donc des résolutions postérieures (biais d'anticipation). Il faut filtrer à l'heure d'arrêt. |
| P1 | Probabilités implicites de marché : à marquer dans un champ dédié (`probability_basis`) et dans le registre, pour ne jamais les confondre avec des probabilités objectives. |
| P1 | Les scores calculés sous le seuil d'échantillon figurent encore dans le JSON (`sufficient: false`). Il faut les retirer, ou les isoler clairement, et compter le seuil en résolutions. |
| P2 | Documentation : [ARCHITECTURE_CIBLE.md](ARCHITECTURE_CIBLE.md) dit que chaque opportunité est enregistrée dans `ledger/forecasts.jsonl`. Le code écrit les hypothèses de marché dans `hypotheses.jsonl`. |

**Ensuite.**
- faux positifs ;
- taxonomie des erreurs d'interprétation ;
- comparaison par fournisseur et par version de consigne ;
- stockage PostgreSQL.

## Décisions en attente hors phases

- Sort de `equity_research/` dans le dépôt public : décision ACHAT / CONSERVER / VENTE et données brutes Yahoo.
- Suppression des branches absorbées (`feat/fusion-equity-research`, `codex/sources-registry`, fusionnées par les PR #2 et #1). Rien n'est supprimé sans accord.

## Blocages connus

| Blocage | Effet | Contournement |
|---|---|---|
| Pas d'accès au serveur Ubuntu depuis cette session | phase 6 non démarrable | phases 2, 3 et 5 sur le poste actuel, conteneur testé localement |
| Pas de clé d'API | appels réels impossibles | développement et tests sur réponses archivées ; test d'intégration ignoré sans clé |
| Indices actions, matières premières et change au comptant : aucune source gratuite réutilisable par un programme ([DATA_SOURCES.md](DATA_SOURCES.md) §5.1, §5.7) | S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI « non collecté » dans toute édition automatique ; EUR/USD seulement en taux de référence BCE de la veille ; régime et co-mouvements qui en dépendent « indéterminé » ; chaque édition automatique est dégradée | décision de licence avant la phase 5 ; sans licence, la donnée reste « non collecté », jamais inventée ni remplacée |
