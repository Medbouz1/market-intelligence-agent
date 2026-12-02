# Architecture du Market Intelligence Agent

Le Market Intelligence Agent (MIA) est le premier composant industrialisé de QUORUM AI (rôle SCOUT : veille, collecte, recherche). Ce document décrit :
- l'architecture en place (schéma 0.3) ;
- l'architecture cible retenue le 2 décembre 2026 ;
- les règles qui ne changent pas.

| Sujet | Document |
|---|---|
| Choix technologiques | [TECH_STACK.md](TECH_STACK.md) |
| Contrat de collecte et snapshot | [DATA_CONTRACT.md](DATA_CONTRACT.md) |
| Fournisseurs d'IA, routeur | [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) |
| Budgets | [COST_CONTROL.md](COST_CONTROL.md) |
| Sources | [DATA_SOURCES.md](DATA_SOURCES.md) |
| Exploitation | [OPERATIONS.md](OPERATIONS.md) |
| Phases | [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) |
| Schéma 0.3 et rapport | [ARCHITECTURE_CIBLE.md](ARCHITECTURE_CIBLE.md) |
| Modules, fonctions | [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) |

> **Statut.** La partie 2 et les paragraphes « Aujourd'hui » des parties 6 et 7 décrivent ce qui existe et qui est testé. Le reste des parties 3 à 10 décrit une **cible** : rien n'y est implémenté tant que [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) ne l'indique pas comme livré et testé.

## 1. Principes

1. **Le snapshot reste le contrat central.** Toute la chaîne aval (validation, analyse, rendu, historique, registre) consomme déjà le snapshot 0.3. La collecte automatique produit ce même snapshot ; elle ne crée pas un second format de rapport. Les versions 0.4, 0.5 et 0.6 ajoutent des champs sans rien retirer (partie 4).
2. **Python calcule, l'IA lit et rédige.** Les calculs financiers, les contrôles de preuve, la validation et le rendu sont déterministes et testés. Un modèle d'IA :
   - extrait des faits de documents qu'on lui fournit ;
   - rédige à partir d'un dossier calculé par le code.
   Aucune logique financière n'est enfermée dans un fournisseur.
3. **La preuve d'abord.** Une donnée extraite par l'IA n'est retenue que si :
   - son extrait figure mot pour mot dans le document brut archivé ;
   - chaque chiffre cité figure dans cet extrait.

   Un texte rédigé ne peut citer que des chiffres présents dans le dossier calculé.
4. **Fournisseurs interchangeables.** Fournisseurs d'IA et sources de données passent par des interfaces. Chacun se désactive dans la configuration, sans toucher au code métier.
5. **Dégradation honnête.** Trois issues possibles :
   - édition complète ;
   - édition dégradée, signalée en page 1, avec la liste des blocs absents et leurs causes ;
   - diagnostic d'échec.

   Aucune édition ne laisse croire que tout a été vérifié. Une donnée absente est affichée absente, jamais remplacée.
6. **Rejouable.** Les documents bruts et les réponses d'IA sont archivés. La même entrée (bundle, historique local, réponses d'IA archivées) redonne le même rapport.
7. **Garde-fous inchangés.**
   - Aucune recommandation d'achat ou de vente, aucun ordre.
   - Aucune connexion IBKR sans nouvelle autorisation explicite.
   - Aucun secret dans git.

## 2. État actuel (schéma 0.3, PR #3 et #4)

```
Assistant conversationnel (tâche planifiée, recherche web)
        │  pages publiques ouvertes, journal de collecte, extraits
        ▼
Snapshot JSON 0.3 ──► validation (engine, schema_v2, schema_v3)
                          │ erreurs bloquantes ► aucun rapport
                          ▼
                 analyse déterministe (provenance, macro, crossasset, scenarios,
                 sectors, technicals, portfolio_intel, learning)
                          ▼
                 vue unique ──► PDF A4 en six parties, texte, JSON
                          ▼
                 historique des prix et registre des anticipations (hors git)
```

Ce que fait le code et ce qu'il ne fait pas : [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md). En bref :
- le code ne fait **aucun** appel réseau ;
- la collecte est faite par un assistant conversationnel, lancé chaque matin par une tâche planifiée sur un poste Windows. Ce document l'appelle « la voie actuelle ».

La production dépend donc d'une session d'assistant ouverte. L'architecture cible lève cette dépendance. Son critère de réussite : la production continue avec les données des sources autorisées ; une donnée manquante est montrée comme manquante, jamais remplacée.

## 3. Architecture cible

```
          ┌──────── Orchestrateur d'édition (commande market-intelligence-run) ────────┐
          │ verrou · état par étape · reprise · budget IA · journal · issue            │
          └────────────────────────────────────────────────────────────────────────────┘
 ① Collecte       ② Normalisation  ③ Extraction IA  ④ Validation     ⑤ Analyse        ⑥ Rédaction IA   ⑦ Contrôle  ⑧ Rendu          ⑨ Enregistrement
 collecteurs ──►  bundle ──►       documents ──►    des données ──►  des données ──►  à partir du ──►  final ──►   PDF, texte, ──►  historique, registre,
 (API, flux,      champs de        faits, stats,    (nouveau mode    (provenance,     dossier          (blocs      JSON             journal des appels IA,
  pages           données du       événements       « données »)     surprises,       calculé          écrits,                      diffusion
  officielles)    snapshot,        avec extraits                     écarts, régime,                   scénarios,
                  variations                                         co-mouvements,                    secteurs)
                  calculées                                          indicateurs)
      │                                 │                                                  │
      ▼                                 ▼                                                  ▼
 magasin brut                      journal des appels IA (fournisseur, modèle, version de consigne, jetons, coût, durée)
 (ajout seul, empreinte SHA-256)
```

| Étape | Responsable | Entrée → sortie | Déterministe | En cas d'échec |
|---|---|---|---|---|
| ① Collecte | collecteurs Python, un par source | sources autorisées → documents bruts archivés + observations | oui | source notée en échec dans le journal ; la donnée reste `null` et « indisponible ». Source critique en échec : édition dégradée (partie 5) |
| ② Normalisation | `normalize.py` (nouveau code) | bundle → champs de données du snapshot : marchés, publications lues dans une API structurée (Eurostat, BLS), sources, journal. Calcule ce que l'assistant fournissait : la variation, le statut de marché et le statut de vérification (détail ci-dessous) | oui | erreur de contrat : édition en échec |
| ③ Extraction | tâches IA via le routeur | documents (communiqués, flux d'actualité autorisés) → faits, publications, événements, chacun avec extrait | non, mais vérifiée | extraction refusée par le contrôle de preuve : écartée et journalisée. Bloc écrit absent : listé dans `edition.production.missing[]`, édition dégradée |
| ④ Validation des données | **nouveau mode de validation limité aux données**, à écrire (par exemple `validate(data, stage="data")`) | snapshot sans les blocs écrits | oui | erreurs bloquantes : diagnostic d'échec |
| ⑤ Analyse des données | modules existants, sur les données seules : provenance et confiance, surprises macro, écarts dérivés, régime, co-mouvements, indicateurs techniques | données validées → dossier analytique | oui | indicateur « historique insuffisant » ou « indéterminé », jamais inventé |
| ⑥ Rédaction | tâches IA via le routeur | dossier analytique → blocs écrits confiés à ⑥ (tableau ci-dessous) | non, mais contrôlée | budget atteint ou fournisseurs indisponibles : blocs absents, listés dans `edition.production.missing[]` ; édition dégradée |
| ⑦ Contrôle final | validation complète, blocs écrits compris (`engine.validate` avec la règle 0.4 du mode dégradé), contrôle des chiffres cités, garde anti-recommandation ; puis analyses et contrôles des blocs écrits : scénarios, secteurs et hypothèses de marché (`opportunities`), liens entre portefeuille et scénarios (`scenario_links`) | snapshot complet | oui | texte refusé : retiré, listé dans `missing[]`, édition dégradée |
| ⑧ Rendu | `view`, `pdf`, `markdown` existants | rapport → PDF, texte, JSON | oui | le texte et le JSON restent écrits même si le PDF échoue (comportement actuel) |
| ⑨ Enregistrement | `history`, `learning` existants + journal IA | édition réelle → stockage | oui, idempotent | l'édition n'est pas terminée ; une nouvelle exécution reprend à ⑨ |

**Ce que calcule la normalisation (②).** En mode automatique, l'assistant ne fournit plus les champs qu'il remplissait. `normalize.py` les calcule :
- `change_value` : à partir de l'observation précédente du même instrument et du même `data_type` dans l'historique local ; `change_origin = "computed"` et `comparison_basis` = date de cette observation précédente. Sans observation précédente, `change_value` reste `null` et `comparison_basis` en donne la raison (règle 0.2 existante) ;
- `markets[].status` : d'après le `data_type` ;
- `verification.status` : d'après les recoupements du bundle, avec les règles 0.3 existantes (source officielle, ou deux origines indépendantes : `confirmed`).

Le code de provenance actuel **vérifie** un statut déclaré ; il ne le calcule pas. Ce calcul est donc du code nouveau.

**Pourquoi un nouveau mode de validation (④).** L'actuel `engine.validate` exige le diagnostic, trois risques, trois événements et le rendez-vous clé (`key_event`). Il refuserait un snapshot sans blocs écrits. L'étape ④ utilise donc un mode limité aux données (marchés, sources, journal de collecte, publications), à écrire. Les blocs écrits sont validés en ⑦.

**Blocs écrits et étape responsable.** Chaque bloc écrit des schémas 0.2 et 0.3 est confié à une tâche d'extraction (③) ou de rédaction (⑥). Un bloc absent est listé dans `edition.production.missing[]` (partie 5). Les publications (`releases`) sont une donnée, et non un bloc écrit : elles viennent de ② (API structurée) ou de ③ (communiqués) et sont validées en ④.

| Bloc écrit | Étape | Remarque |
|---|---|---|
| `events` (trois), `agenda` | ③ | dates et heures lues dans des documents archivés |
| faits (dans le dossier de rédaction) | ③ | un fait n'est retenu qu'avec son extrait prouvé ; il n'écrit aucun bloc directement |
| éléments de `summary` et `macro`, `fact` compris | ⑥ | `write_summary`, à partir des faits prouvés à ③ |
| `morning` | ⑥ | `write_watch`, à partir des seules valeurs présentes dans le dossier |
| `diagnostic`, `key_event` | ⑥ | `key_event` désigne l'un des trois `events` |
| `risks` : titre, déclencheur, invalidation, scénarios | ⑥ | règles 0.3 des probabilités inchangées |
| éléments `interpretation` et `hypothesis` de `summary` et `macro` ; lectures de `cross_asset` ; `cross_signal` | ⑥ | |
| `sectors`, `opportunities`, `watchlist` | ⑥ | `sectors` est absent sans licence d'indices sectoriels ([DATA_SOURCES.md](DATA_SOURCES.md) §5.2) |
| `resolutions` | aucune | pas de tâche : bloc absent des éditions automatiques, ce que le schéma 0.3 permet ; les anticipations échues restent signalées par `learning.due` |

**Ordre retenu.** L'analyse des données (⑤) précède la rédaction (⑥). Le modèle rédige ainsi à partir des surprises, des écarts de taux, du régime et des indicateurs déjà calculés et vérifiés. Il ne recalcule rien et n'apporte aucun chiffre nouveau. Les analyses qui portent sur des blocs écrits (scénarios, secteurs, hypothèses de marché, liens avec le portefeuille) ne peuvent pas précéder la rédaction : elles passent en ⑦. Aujourd'hui, `engine.build_report` valide tout le snapshot, puis calcule tout en une fois. Il devra être scindé en deux : analyse des données (⑤) et contrôle des blocs écrits (⑦). C'est un travail futur.

**Couverture sans licence de données.** Avec les seules sources autorisées et gratuites, une édition automatique couvre :
- UST 2 ans et 10 ans (flux XML du Trésor américain) ;
- Bund 2 ans et 10 ans (API de la Bundesbank) ;
- EUR/USD, au taux de référence BCE de la veille (`data_type = "reference_rate"`), pas un cours au comptant à 8 h.

S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI restent « non collecté », sauf si l'utilisateur prend une licence de données de marché, avec droits de stockage, d'affichage et d'usage par une IA. La décision de prendre ou non cette licence est une porte de validation explicite, **avant la phase 5**. Sans licence, toute édition automatique est dégradée par construction. Les règles de régime et les co-mouvements qui ont besoin de ces instruments donnent « indéterminé ».

**Heure d'arrêt et collecte.** L'exécution démarre à 8 h 00, heure de Paris, qui est l'heure d'arrêt des données. La collecte a donc lieu après l'arrêt ; c'est normal dans la chaîne automatique. Le point-in-time est garanti par `published_at` et `asof`, pas par l'heure de collecte. L'avertissement actuel « recherche terminée après le cutoff » sera adapté pour `pipeline = "automated"` (phase 2).

**Pas de navigation autonome en production.** Ce sont les collecteurs, à partir des sources inscrites au registre, qui ouvrent les pages et les flux. Le modèle ne reçoit que des documents déjà archivés. Une recherche web par l'IA (pour découvrir une actualité hors des flux) reste possible plus tard, comme tâche à part. Deux conditions :
- toute URL trouvée est récupérée et archivée par le code avant usage ;
- le contrôle de preuve s'applique sans exception.

## 4. Composants

Nouveaux paquets dans `src/market_intelligence/`. Les noms sont indicatifs ; ils sont arrêtés à l'implémentation de chaque phase.

| Paquet | Rôle | Phase |
|---|---|---|
| `collect/` | interface `Collector`, magasin brut (adressage par empreinte, ajout seul), bundle, collecteurs par source ; lit la liste des sources critiques (`[collect] critical_sources`) | 2 |
| `normalize.py` | bundle → champs de données du snapshot ; calcul de la variation, du statut de marché et du statut de vérification (partie 3) | 2 |
| `ai/` | interface fournisseur, adaptateurs (Anthropic, compatible OpenAI, rejeu), routeur, budget, journal des appels. Les modèles locaux passent par le profil local de l'adaptateur compatible OpenAI | 3 |
| `ai/tasks/` | une tâche = consigne versionnée + schéma JSON de sortie + contrôles | 3 et 5 |
| `grounding.py` | contrôle de preuve : extrait présent dans le document, chiffres présents dans l'extrait ou dans le dossier | 3 |
| `curves.py` | pentes et écarts de courbes (phase 4, n° 1 et n° 7). UST et Bund : sources de classe A. Gilts et JGB : codes de séries et conditions de réutilisation à confirmer ([DATA_SOURCES.md](DATA_SOURCES.md) §3.1). Écarts OAT-Bund et BTP-Bund : **dépendent d'une source P1 à confirmer** (§5.10) ; non calculés sinon | 4 |
| `rotation.py` | rotation sectorielle (phase 4, n° 10). **Dépend d'une licence** d'indices sectoriels (DATA_SOURCES §5.2) ; non calculée sinon | 4 |
| `breadth.py` | largeur de marché (phase 4, n° 11). **Dépend d'une licence** pour les cours des constituants (DATA_SOURCES §5.1) ; non calculée sinon | 4 |
| `orchestrator.py` | commande `market-intelligence-run` : étapes, verrou, état, reprise, issue (complète, dégradée, échec) | 5 |
| `storage/` | interface de stockage : fichiers aujourd'hui, PostgreSQL ensuite | 6 |

Les numéros renvoient à la liste unique des ajouts de la phase 4, dans [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md). Cette liste est classée d'abord par disponibilité des données : les sources de classe A passent avant les données sous licence.

**Versions du schéma.** Chaque version ajoute des champs sans en retirer. Les snapshots plus anciens restent validés, avec des tests de non-régression à chaque étape. Détail : [DATA_CONTRACT.md](DATA_CONTRACT.md).
- 0.4 (phase 2) : `edition.production` (`mode`, `pipeline`, `bundle_id`, `stages`, `missing`), `sources[].document`, `markets[].collector`, règle d'optionalité du mode dégradé (partie 5) ;
- 0.5 (phase 3) : `edition.production.ai` et `*.extraction` ;
- 0.6 (phase 4) : `sector_indices`, `constituents`, `curves`.

Les modules existants (`engine`, `schema_v3`, `provenance`, `macro`, `crossasset`, `scenarios`, `sectors`, `technicals`, `history`, `portfolio_intel`, `learning`, `view`, `pdf`, `markdown`) ne changent pas de rôle. Cinq évolutions sont prévues :
- dans `engine`, le mode de validation limité aux données (④) ;
- dans `engine`, la scission de `build_report` entre analyse des données (⑤) et contrôle des blocs écrits (⑦) ;
- dans `provenance`, l'avertissement de collecte après l'heure d'arrêt, adapté au pipeline automatique (phase 2) ;
- dans `engine`, `view` et `cli`, les tests de version : ils ne reconnaissent aujourd'hui que « 0.3 » pour les règles 0.3, l'analyse et l'enregistrement. Les versions 0.4 et suivantes doivent être traitées comme des sur-ensembles de 0.3 (phase 2) ;
- dans `crossasset`, une règle de régime ou un co-mouvement dont un instrument attendu n'a pas été collecté donne « indéterminé », au lieu de « partiel » aujourd'hui (phase 2).

**Étapes de l'IA.** La mission nomme trois étapes :
- étape A : Python et API d'IA en nuage (phase 3) ;
- étape B : routeur et API interchangeables (phases 3 à 5) ;
- étape C : modèles locaux et API, une fois que le serveur héberge des modèles (phase 6 et après).

La production actuelle par l'assistant n'est aucune de ces étapes : c'est la voie actuelle (partie 2).

## 5. Issues d'une édition

| Issue | Condition | Ce que voit le lecteur |
|---|---|---|
| Complète | données validées, chaque instrument du tableau couvert par une source autorisée, blocs écrits présents et contrôlés | rapport normal |
| Dégradée | données validées, mais au moins un bloc écrit absent (budget, panne, texte refusé), une source critique indisponible, ou un instrument du tableau sans source autorisée (« non collecté ») | bandeau « ÉDITION DÉGRADÉE » en page 1 ; sous le bandeau, une ligne qui nomme les blocs absents ; la liste complète, avec les causes, en tête du bloc « Limites des données » de la partie 6 (« Agenda, sources et limites ») ; les données et calculs disponibles restent présents |
| Échec | contrat ou validation des données (④) en échec, ou aucune donnée de marché collectée | court diagnostic (étape, cause, sources en échec), sans tableau de marché |

Sans licence de données de marché, toute édition automatique est dégradée par construction (partie 3). Les instruments non collectés restent visibles dans le tableau, avec la mention « non collecté ».

**Sources critiques.** Leur liste est déclarée dans la configuration (`[collect] critical_sources`, phase 2). Une source critique en échec rend l'édition dégradée. Une autre source en échec laisse seulement sa donnée « indisponible ».

**Règle du schéma 0.4 pour le mode dégradé.** Quand `edition.production.mode = "degraded"`, les blocs écrits deviennent facultatifs : `diagnostic`, `summary`, `risks`, `key_event`, `morning`, `watchlist` et les autres blocs écrits des schémas 0.2 et 0.3. Chaque bloc absent figure dans `edition.production.missing[]`, avec son nom (`block`) et sa cause. Sans cette règle, le validateur actuel refuserait toute édition à laquelle manque l'un de ces blocs.

L'issue est écrite dans le JSON (bloc `edition.production`, schéma 0.4, voir [DATA_CONTRACT.md](DATA_CONTRACT.md)). Le registre des anticipations ne reçoit rien d'une édition en échec. Une édition dégradée n'y écrit que ses scénarios contrôlés.

## 6. Stockage

**Aujourd'hui.** Fichiers locaux, hors git (listés dans `.gitignore`) :
- `research/` : snapshots et journaux de recherche ;
- `reports/` : rapports produits (JSON, texte, PDF), dossier par défaut de `--out` ;
- `history/` : prix ;
- `ledger/` : anticipations, hypothèses de marché et résolutions.

**Cible, phases 2 à 5.** Trois nouveaux dossiers, hors git eux aussi (à ajouter au `.gitignore`) :
- `raw/` (phase 2) : documents bruts, nommés par leur empreinte SHA-256, en ajout seul ;
- `ai_calls/` (phase 3) : journal des appels IA, en ajout seul ;
- `runs/` (phase 5) : un dossier par exécution, avec son fichier d'état ([OPERATIONS.md](OPERATIONS.md) §2).

**Cible, phase 6.** L'instance PostgreSQL du serveur, dans un schéma dédié (`mia`), sans seconde instance. Cette instance est déclarée par l'utilisateur, à confirmer par l'audit de la phase 6. Tables prévues :
- `editions`, `documents` (métadonnées ; le contenu reste sur disque, par empreinte) ;
- `observations` (avec millésime), `releases` ;
- `ai_calls`, `forecasts`, `resolutions`, `warnings`.

Règles de stockage :
- rien n'est écrasé ;
- une révision crée une nouvelle ligne datée.

**Sauvegarde (cible).** Les sept dossiers `research/`, `reports/`, `history/`, `ledger/`, `raw/`, `ai_calls/` et `runs/` entrent dans les sauvegardes du serveur. Ces sauvegardes sont déclarées par l'utilisateur, à confirmer par l'audit de la phase 6.

La migration passe par l'interface `storage/` et un import des fichiers existants. Elle ne commence qu'après l'audit du serveur (dépendances, sauvegardes, droits).

## 7. Exécution

**Aujourd'hui : la voie actuelle.** Une tâche planifiée sur un poste Windows lance une session d'assistant, qui remplit le snapshot. La commande `market-intelligence --input … --out …` produit ensuite le rapport. Cette voie reste la voie de production jusqu'à la bascule (critère : [OPERATIONS.md](OPERATIONS.md) §4). Elle devient ensuite la voie de secours.

**Comparaison avec l'édition de l'assistant (cible).** Elle sert au critère de bascule et à l'acceptation de la phase 2. On ne compare que le même instrument, le même `data_type` et la même date d'observation, aux tolérances près. Toute autre différence est consignée et expliquée ; elle n'a pas à concorder.

**Cible.** La commande d'édition tourne d'abord sur le poste actuel (phase 5), puis sur le serveur Ubuntu (phase 6) :
- nouvelle commande `market-intelligence-run`, déclarée dans `[project.scripts]` de `pyproject.toml` comme `market-intelligence-history` et `market-intelligence-eval` ; la commande actuelle `market-intelligence --input` ne change pas ;
- déclenchement à 8 h 00, heure de Paris, c'est-à-dire à l'heure d'arrêt des données ; heures écrites en ISO 8601 avec leur décalage et comparées en UTC ;
- exécution idempotente : une édition est identifiée par sa date et son heure d'arrêt des données ;
- verrou d'exécution ;
- une édition n'est « terminée » qu'après la réussite de ⑨ ; une exécution interrompue reprend à la première étape non terminée, ⑨ compris ;
- notification de l'issue.

Sur le serveur, l'exécution passe par une image Docker du paquet et une minuterie systemd réglée sur le fuseau de Paris. Docker, systemd, PostgreSQL et les sauvegardes du serveur sont déclarés par l'utilisateur, à confirmer par l'audit de la phase 6.

Détails : [OPERATIONS.md](OPERATIONS.md).

## 8. Sécurité

- Les clés d'API vivent dans des variables d'environnement ou les secrets systemd ; jamais dans git ni dans les journaux.
- Chaque fournisseur a une clé dédiée, un plafond de dépense chez le fournisseur quand il le permet, et un budget interne ([COST_CONTROL.md](COST_CONTROL.md)).
- Les collecteurs s'identifient par un en-tête `User-Agent` stable, qui nomme le projet. Le contact exigé par la SEC vient d'une variable d'environnement, jamais de git.
- Les documents collectés sont des données, jamais des instructions. Une réponse d'IA ne peut modifier ni la configuration, ni les sources autorisées, ni les permissions. Elle n'est qu'un JSON validé par le code.
- Les modèles n'ont aucun outil d'action en production : ni navigation, ni écriture de fichiers, ni réseau.
- La politique de [SECURITY.md](SECURITY.md) s'applique inchangée (IBKR, données personnelles, absence d'ordres).

## 9. La méthode actuelle est préservée

La [méthode web](METHODE_WEB_DU_VENDREDI.md) reste la référence de fond. Le pipeline automatique en applique les mêmes règles :
- hiérarchie des sources P1, P2, P3 ;
- heure d'arrêt des données ;
- recoupement par origines indépendantes ;
- séparation des faits, des explications attribuées et des hypothèses ;
- valeurs indisponibles laissées vides.

Deux choses changent :
- l'exécutant : des collecteurs et des tâches IA contrôlées au lieu d'une session d'assistant ;
- la couverture : une édition automatique ne lit que les sources autorisées à la collecte automatique (partie 3) ; le reste est « non collecté ».

La voie actuelle reste disponible comme voie de secours après la bascule.

## 10. Réutilisation par QUORUM AI

Les briques suivantes sont génériques et pourront servir aux autres agents (ANALYST, HUNTER, GUARDIAN, AUDITOR) :
- l'interface fournisseur d'IA, le routeur et le budget ;
- le magasin brut et le contrat de bundle ;
- l'orchestrateur par étapes ;
- le contrôle de preuve.

Elles restent dans ce paquet tant qu'un seul agent les utilise. On les extraira dans un paquet commun quand un deuxième agent en aura besoin, pas avant.
