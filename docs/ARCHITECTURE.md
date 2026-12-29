# Architecture

Ce document décrit le moteur tel qu'il est dans le code : ses principes, ses neuf étapes, ses composants. La partie 10 dit ce qui vient plus tard.

| Sujet | Document |
|---|---|
| Exploitation quotidienne | [OPERATIONS.md](OPERATIONS.md) |
| Formats des données | [DATA_CONTRACT.md](DATA_CONTRACT.md) |
| Modules, fonctions, schéma champ par champ | [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) |
| Sources et droits | [DATA_SOURCES.md](DATA_SOURCES.md), [YAHOO_FINANCE.md](YAHOO_FINANCE.md) |
| Calculs | [METHODE_QUANT.md](METHODE_QUANT.md), [METHODOLOGIE_ANALYSE.md](METHODOLOGIE_ANALYSE.md) |
| Couche IA, coûts | [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md), [COST_CONTROL.md](COST_CONTROL.md) |
| Choix technologiques | [TECH_STACK.md](TECH_STACK.md) |
| Plan | [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) |

[ARCHITECTURE_CIBLE.md](ARCHITECTURE_CIBLE.md) est le document de conception du schéma 0.3 (décembre 2026). Il est gardé comme historique.

## 1. Principes

1. **Un seul format central.** Toute la chaîne produit et lit un **snapshot** : un fichier JSON qui contient une édition. Chaque version du schéma (0.1 à 0.6) ajoute des champs et n'en retire aucun.
2. **Python calcule, l'IA lit et rédige.** Aucun chiffre ne vient d'un modèle. Le modèle cherche des causes sur des pages publiques et rédige à partir d'un dossier déjà calculé.
3. **La preuve d'abord.** Une observation n'entre que si son extrait figure mot pour mot dans le document archivé. Un chiffre écrit dans un texte doit figurer dans une entrée que ce texte cite.
4. **Heure d'arrêt.** Une édition ne contient que ce qui était connu à 8 h, heure de Paris. La règle porte sur l'heure d'observation et de publication, pas sur l'heure de lecture : la collecte a lieu après 8 h, c'est normal.
5. **Dégradation honnête.** Une donnée absente est affichée absente, avec sa cause. Elle n'est jamais remplacée. Une édition incomplète le dit en page 1.
6. **Rien n'est écrasé.** Documents bruts, exécutions, historique et registre sont en ajout seul.
7. **Garde-fous.** Aucune recommandation dans la newsletter, aucun ordre, aucune connexion IBKR, ni clé ni secret dans git ([SECURITY.md](SECURITY.md)).

## 2. Vue d'ensemble

```
 tâche planifiée ──► market-intelligence-run --config deploy/cloud.toml   (verrou, état, reprise)
                              │
 COUCHE 1, Python, réseau     │  1 collecte        collecteurs officiels + Yahoo ► documents bruts, bundle
                              ▼
 COUCHE 2, Python             2 normalisation      bundle ► données du snapshot, historique, calculs (« quant »)
                              ▼
 COUCHE 3, session Claude     3 recherche          ordre research_press ► faits prouvés, consensus, raisons
                              ▼
 Python, sans réseau          4 contrôle des données
                              5 analyse            provenance, surprises, régime, indicateurs ► dossier
                              ▼
 COUCHE 3, session Claude     6 rédaction          ordre write_edition ► textes, sans ouvrir de page
                              ▼
 Python, sans réseau          7 contrôle final     schéma, preuves, garde anti-recommandation, issue
                              8 rendu              PDF, texte, JSON, livraison
                              9 enregistrement     historique des prix, registre des anticipations
```

Un **bundle** est le fichier JSON produit par la collecte : les documents lus, les observations, les extraits. Un **ordre** est un fichier de consigne écrit par le code pour la session.

## 3. Les neuf étapes

La commande est dans `run.py`. L'état est dans `runstate.py`.

| N° | Étape (`state.json`) | Entrée → sortie | Déterministe | En cas d'échec |
|---|---|---|---|---|
| 1 | `collect` | sources → `raw/`, `bundle.json` | oui, hors réseau | une source en échec est notée, les autres continuent ; aucune observation : édition en échec |
| 2 | `normalize` | bundle, historique, dix derniers bundles → `snapshot.data.json` | oui | erreur de contrat : édition en échec ; un sous-bloc calculé absent dit pourquoi |
| 3 | `extract` | données, rapport calculé → faits, consensus, raisons | non, mais contrôlée | élément sans preuve retiré ; réponse absente : attente (code 10) ; erreur de l'étape : recherche abandonnée, l'édition continue |
| 4 | `validate_data` | données → contrôle du schéma | oui | édition en échec |
| 5 | `analyse` | données → `report.data.json` | oui | édition en échec |
| 6 | `write` | dossier → blocs rédigés | non, mais contrôlée | bloc encore refusé après deux réparations : absent, avec sa cause ; erreur de l'étape : rédaction abandonnée, l'édition continue |
| 7 | `final_check` | snapshot complet → `report.json` | oui | snapshot refusé : tous les textes sont retirés, édition dégradée, cause écrite dans le rapport |
| 8 | `render` | rapport → PDF, texte, JSON, livraison | oui | PDF impossible : texte et JSON livrés quand même ; copie impossible : avertissement |
| 9 | `record` | rapport → historique, registre | oui, sans doublon | édition non terminée : la relance reprend ici |

- **Pourquoi la recherche passe avant le contrôle des données.** Elle peut ajouter un consensus daté. Il doit être contrôlé comme les autres données.
- **Pourquoi l'analyse passe avant la rédaction.** Le modèle rédige à partir des surprises, des écarts, du régime et des mesures déjà calculés. Il ne recalcule rien.
- **Deux contrôles finals.** L'étape 6 essaie déjà le contrôle de l'étape 7 sur une copie. Elle ne retire alors que le bloc en cause.
- **Fichiers du passé.** Un bundle, un historique ou un registre illisible est laissé de côté pour les calculs, et nommé. Deux cas bloquent : un historique que la collecte du jour doit compléter, et le registre au moment de l'enregistrement.
- **Verrou.** Une seule édition à la fois par dossier de données, car l'historique, le registre et le magasin brut sont partagés.
- **Reprise.** Chaque étape enregistre l'empreinte des fichiers qu'elle produit. Une étape terminée n'est refaite que si un de ses fichiers a changé ; toutes les suivantes le sont alors aussi.

## 4. Composants

Paquet `src/market_intelligence/`.

| Composant | Rôle |
|---|---|
| `run.py`, `runstate.py` | commande d'une édition, état, verrou, reprise, livraison |
| `collect/` | sortie réseau unique (`fetch.py`), magasin brut (`store.py`), bundle et ses contrôles (`bundle.py`), collecteurs officiels |
| `yahoo/` | collecteur Yahoo Finance par yfinance : séances, contrats exacts, panneaux des membres, agenda, titres |
| `normalize*.py` | du bundle aux données du snapshot : choix de l'observation, variations, vérification, agenda, publications |
| `series.py`, `history.py`, `history_series.py` | séries archivées, historique local |
| `quant/`, `horizons.py`, `curves.py` | bloc calculé `quant` |
| `provenance.py`, `macro.py`, `crossasset.py`, `technicals.py`, `scenarios.py`, `sectors.py`, `portfolio_intel.py`, `learning.py` | analyses et leurs contrôles |
| `engine.py`, `schema_v2.py`, `schema_v3.py`, `schema_v4.py` (0.4 et 0.5), `schema_v6.py` | validation par version, rapport des données, rapport final |
| `ai/` | couche IA : tâches, ordres de session, fournisseurs, agent de recherche, contrôle de preuve, journal, budget |
| `control.py`, `service.py`, `alerts.py`, `interface.py` | service local pour AlphaLab, alertes, fichier `newsletter.json` |
| `view*.py`, `markdown*.py`, `pdf*.py`, `fmt.py`, `fonts.py` | modèle de présentation commun, texte, PDF |
| `config.py`, `default_config.toml` | configuration |
| `cli.py` | ancienne voie : un snapshot en entrée, trois rapports en sortie |

Seuls `collect/fetch.py` (collecteurs, pages de la recherche, dépôts de la SEC), `yahoo/client.py` (par yfinance), `yahoo/wikipedia.py`, les deux adaptateurs d'API (éteints tant qu'ils ne sont pas branchés) et `alerts.ping` (si `MI_PING_URL` est donnée) ouvrent une connexion.

## 5. Issue d'une édition

| Issue | Condition | Ce que voit le lecteur |
|---|---|---|
| complète | des valeurs de marché, et rien dans `edition.production.missing` | rapport normal |
| dégradée | au moins une entrée dans `missing` : instrument du tableau sans valeur, source critique en échec, bloc rédigé absent | bandeau « ÉDITION DÉGRADÉE » en page 1, liste des causes en partie 6 |
| en échec | une des étapes 1 à 8 échoue, ou aucune valeur de marché | aucun rapport livré ; `ECHEC.md` dans le dossier d'exécution |

- L'issue est calculée par le code (`schema_v4.finalize_mode`), jamais déclarée.
- Sources critiques (`[collect] critical_sources`) : courbe du Trésor américain, taux de référence de la BCE, rendements de la Bundesbank.
- Un sous-bloc de `quant` absent (par exemple une série trop courte) ne dégrade pas l'édition : il est nommé dans les limites.

## 6. Catégories d'information

**Décision du propriétaire (2 décembre 2026) : cinq sortes d'information.** Quatre catégories : le modèle en propose une, le code décide (`schema_v4.decide_category`, `ai/categories.py`). La cinquième, l'hypothèse, est une nature à part.

| Catégorie | Affichage | Condition contrôlée par le code |
|---|---|---|
| `established` | Établi | une source officielle (jamais un résumé), ou deux origines indépendantes |
| `statement` | Attribué | une source et un auteur nommé (personne, institution, agence) |
| `expectation` | Non réalisé | une source ; prévision, consensus ou scénario |
| `rumour` | jamais affichée | gardée dans le journal des appels seulement |

- Une source unique non officielle ne fonde jamais un fait établi : il est abaissé à « attribué ».
- Une formulation de rumeur (« selon des sources proches ») ou de prévision (« devrait ») ne peut qu'abaisser la catégorie proposée.
- Une **hypothèse** (`kind = "hypothesis"`) est écrite au conditionnel, avec une explication de rechange. Elle n'a pas de catégorie, ou « Non réalisé ».
- Dans l'édition finale, deux autres pastilles existent : « Lecture attribuée » (interprétation d'un auteur nommé) et « Données » (fait qui ne repose que sur des cours et des calculs).

## 7. Stockage

Des fichiers locaux, hors git. Le détail des dossiers est dans [OPERATIONS.md](OPERATIONS.md) §5, les formats dans [DATA_CONTRACT.md](DATA_CONTRACT.md). Aucune base de données n'est utilisée.

## 8. Modes

| Mode | Couche 3 | État |
|---|---|---|
| CLOUD | session Claude de l'abonnement, par fichiers ; aucune clé, aucun coût d'API | en place |
| sans IA | aucune : édition dégradée avec données et calculs | en place (`--no-ai`) |
| HYBRIDE | modèles locaux pour l'extraction, session pour le reste | plus tard |
| API | tout modèle d'API, en secours de la session ou seul ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §4) | essayé sur des éditions d'essai ; aucune clé réelle à ce jour |

## 9. La méthode éditoriale est gardée

La [méthode web](METHODE_WEB_DU_VENDREDI.md) reste la référence de fond. Son premier chapitre dit, règle par règle, comment la chaîne l'applique. Deux choses changent :
- l'exécutant : des collecteurs et une session contrôlée, au lieu d'un assistant qui remplit tout le snapshot ;
- les sources de prix : sources officielles et Yahoo Finance, au lieu de pages lues à l'écran.

L'ancienne voie (`market-intelligence --input …`) reste utilisable pour les éditions manuelles.

## 10. Plus tard

- **Serveur.** Image Docker et minuterie systemd sont écrites, jamais exécutées ([deploy/README.md](../deploy/README.md)). Une base PostgreSQL et une interface de stockage sont envisagées.
- **QUORUM / AlphaLab.** Le magasin brut, le bundle, la couche IA et l'orchestrateur sont génériques. Ils seront extraits quand un deuxième agent en aura besoin, pas avant ([ALPHA_LAB_INTEGRATION.md](ALPHA_LAB_INTEGRATION.md)).
- **Analyse d'actions.** Généralisée sur une autre branche. Elle garde sa conclusion ACHAT / CONSERVER / VENTE, résultat d'une méthode écrite.
