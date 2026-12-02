# Choix technologiques

Décisions arrêtées le 2 décembre 2026 pour le Market Intelligence Agent. Une technologie n'entre dans le projet que si elle apporte un avantage mesurable sur sa mission. Toute nouvelle technologie fait d'abord l'objet d'une recommandation argumentée ici.

## 1. Point de départ

L'existant pèse lourd dans la décision :
- 1 058 tests unitaires en Python ;
- un moteur de validation et de rendu stable (ReportLab) ;
- une génération complète en 2 secondes.

Le travail quotidien est dominé par :
- l'attente réseau (collecte) ;
- la latence des modèles d'IA (plusieurs secondes à quelques minutes).

Le calcul local n'est pas un goulot : quelques milliers de lignes d'historique, une trentaine d'indicateurs.

## 2. Évaluation par technologie

Critères : performances utiles, complexité ajoutée, maintenabilité, maturité des bibliothèques, documentation, compatibilité Ubuntu et Docker, coût d'exploitation, intégration à l'infrastructure existante.

| Technologie | Domaine envisagé | Verdict | Raison |
|---|---|---|---|
| **Python 3.11+** | tout le MIA : collecte, normalisation, calculs, validation, IA, orchestration, rendu | **retenu** | Existant et testé. SDK officiels des fournisseurs d'IA en Python. Bibliothèques financières matures. Aucun besoin de performance qui justifie un autre langage. |
| **SQL (PostgreSQL)** | stockage des éditions, documents, observations, appels IA, anticipations | **retenu, phase 6** | Une instance sur le serveur : déclarée par l'utilisateur, à confirmer par l'audit de la phase 6. Requêtes temporelles (millésimes, point-in-time) naturelles en SQL. Pilote `psycopg` 3. Pas de seconde instance prévue. |
| **Docker** | empaquetage sur le serveur Ubuntu | **retenu, phase 6** | Présence sur le serveur déclarée par l'utilisateur, à confirmer par l'audit de la phase 6. Image prévue : `python:3.12-slim` + polices DejaVu, la même en test et en production. |
| **systemd** (minuteries) | planification quotidienne | **retenu, phase 6** | Présence sur le serveur déclarée par l'utilisateur, à confirmer par l'audit de la phase 6. Gère le fuseau de Paris dans `OnCalendar`, le rattrapage (`Persistent=`) et les journaux. Minuterie prévue à 08:00, heure de Paris (le cutoff). Aucun orchestrateur général supplémentaire. |
| TypeScript / Node.js | API, interfaces, orchestrateur | **non, pour l'instant** | Aucune interface web ni API à servir dans le périmètre actuel. À reconsidérer pour un tableau de bord, ou si l'orchestrateur général de l'infrastructure l'impose. L'échange se ferait alors par la ligne de commande ou par JSON. |
| Go | services concurrents, passerelle | **non** | La collecte compte quelques dizaines de requêtes par jour : la concurrence de Go n'apporte rien. À reconsidérer seulement pour une passerelle d'IA partagée par plusieurs agents QUORUM, à fort débit. |
| Rust | traitements critiques en performance | **non** | Aucun goulot de calcul. Coût de maintenance élevé pour un gain nul. |
| C++ | calcul intensif | **non** | Même raison. Si un calcul lourd apparaît (simulations de Monte-Carlo, grand univers), NumPy suffira d'abord. |

## 3. Bibliothèques

Règle : bibliothèque standard d'abord, une dépendance seulement si elle remplace du code fragile.

| Besoin | Choix | Phase | Remarque |
|---|---|---|---|
| PDF | ReportLab (existant) | — | inchangé |
| Configuration | `tomllib` (standard) | — | inchangé |
| Requêtes HTTP des collecteurs | `urllib.request` (standard) | 2 | Une seule fonction `fetch` : délai maximal, nouvelles tentatives, en-tête `User-Agent` stable qui identifie le projet, taille maximale, archivage. Le contact exigé par la SEC vient d'une variable d'environnement, jamais de git. Le volume ne justifie pas `httpx`. |
| Analyse XML/CSV | `xml.etree`, `csv` (standard) | 2 | flux du Trésor US, de la BCE, de la Bundesbank |
| Validation des sorties d'IA | `jsonschema` | 3 | Les schémas JSON servent aussi aux sorties structurées des fournisseurs ; un seul format pour les deux usages. |
| Fournisseur Anthropic | SDK officiel `anthropic` | 3 | dépendance optionnelle (`pip install .[anthropic]`) |
| Fournisseurs compatibles OpenAI | SDK officiel `openai` avec `base_url` | 3 | Couvre OpenAI, les services compatibles et, par son profil local, les serveurs locaux (Ollama, vLLM, llama.cpp). Dépendance optionnelle (`.[openai]`). |
| PostgreSQL | `psycopg` 3 | 6 | dépendance optionnelle (`.[postgres]`) |
| Calcul numérique | aucun aujourd'hui | — | Les calculs actuels sont en Python pur et testés. NumPy n'entrera que si la largeur de marché le rend utile (phase 4, n° 11 de [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) ; à mesurer). La largeur exige les cours des valeurs des indices, sous licence ([DATA_SOURCES.md](DATA_SOURCES.md) §5) : sans licence, elle n'est pas calculée. |

Le paquet de base reste installable sans aucun SDK d'IA : le rendu d'un snapshot existant ne doit jamais dépendre d'un fournisseur.

## 4. Serveur d'inférence local

La mission découpe l'usage de l'IA en trois étapes :
- **étape A** : Python et API d'IA en nuage (phase 3) ;
- **étape B** : routeur et API interchangeables (phases 3 à 5) ;
- **étape C** : modèles locaux et API, une fois que le serveur héberge des modèles (phase 6 et suivantes).

Le serveur d'inférence local relève de l'étape C. Ces étapes ne désignent pas la production actuelle par l'assistant, appelée « la voie actuelle ».

Aucun choix définitif avant de connaître le matériel du futur serveur. Les trois candidats exposent une API compatible OpenAI. Le profil local de l'adaptateur compatible OpenAI les couvre donc tous, sans changement du code métier.

| Candidat | Quand il convient |
|---|---|
| Ollama | installation la plus simple, un seul utilisateur, modèles quantifiés |
| vLLM | GPU récent, débit élevé, plusieurs requêtes en parallèle |
| llama.cpp (serveur) | CPU seul ou petite mémoire graphique |

Critère de bascule d'une tâche vers un modèle local : il atteint, sur le jeu d'évaluation de cette tâche, le seuil de qualité fixé dans [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md).

## 5. Ce qui reste hors du noyau

`equity_research/` (yfinance, pandas, numpy, scipy) reste un sous-système séparé. Il n'est pas intégré au noyau pour deux raisons :
- ses conclusions ACHAT / CONSERVER / VENTE sont incompatibles avec la méthode de la veille ;
- yfinance est une interface non officielle.

Son sort reste une décision de l'utilisateur. Seuls des calculs purs, réécrits et testés, peuvent en être repris.

## 6. Révision de ces choix

Une décision est revue si l'un de ces faits survient :
- une mesure montre un goulot ;
- un deuxième agent QUORUM partage un composant ;
- l'infrastructure impose un autre langage pour l'intégration.

La révision est documentée ici, avec la mesure qui la justifie.
