# MIA : newsletter et analyse d'actions

MIA (Market Intelligence Agent) est un moteur Python libre. Une seule commande produit une newsletter de marché par jour, en français, avec des données arrêtées à 8 h, heure de Paris. Le dépôt contient aussi une méthode écrite pour l'analyse détaillée d'une action ([`equity_research/`](equity_research/README.md)).

C'est un outil de recherche personnel : aucun conseil dans la newsletter, aucun ordre, aucune connexion à un courtier. Version anglaise : [README.md](README.md).

## Ce que fait MIA

| Couche | Qui | Travail |
|---|---|---|
| 1. Collecte et contrôles | Python | Lit des sources officielles gratuites et Yahoo Finance (par la bibliothèque yfinance). Archive chaque document sous son empreinte SHA-256. Ne garde une observation de marché ou une statistique officielle qu'avec l'extrait qui la prouve. |
| 2. Calculs | Python | Variations, surprises, courbes de taux, rotation sectorielle, largeur de marché (part des valeurs en hausse), volatilité, corrélations, régime de marché. Aucune IA ne calcule un chiffre. |
| 3. Causes et rédaction | une IA : la session Claude de l'abonnement du propriétaire, avec n'importe quel modèle d'API en secours, ou ce modèle seul | Cherche pourquoi les marchés ont bougé (pages publiques datées, extraits mot pour mot), puis écrit les textes. Le code contrôle chaque élément et retire ce qu'il ne peut pas prouver. |

Le code décide la catégorie de chaque fait publié : établi, attribué (à son auteur) ou non réalisé (prévision, consensus). Une rumeur n'est jamais publiée. Une hypothèse est toujours présentée comme telle.

MIA est un agent hybride : le code décide, calcule, ouvre les pages et vérifie ; l'IA choisit quoi lire, extrait et rédige. La session Claude répond par fichiers, sans clé ni coût d'API. Une commande branche un modèle d'API qui prend le relais quand elle ne répond pas, ou qui fait tout, pour la newsletter, les études et les questions (voir plus bas). Sans IA, la même commande produit quand même une édition, marquée « dégradée ».

## Installation (Python 3.11 ou plus récent)

```bash
git clone https://github.com/Medbouz1/market-intelligence-agent.git
cd market-intelligence-agent
python -m venv .venv
# activer l'environnement (Windows : .venv\Scripts\activate ; Linux, macOS : source .venv/bin/activate), puis :
python -m pip install -e ".[market]"
```

L'option `market` ajoute yfinance. Sans elle, le collecteur Yahoo échoue avec un message clair et l'édition sort dégradée. L'option `ai` (bibliothèques des fournisseurs d'API) ne sert que pour brancher un modèle d'API. Dans une console Windows, définir `PYTHONUTF8=1`.

## Une seule commande

```bash
market-intelligence-run --config deploy/cloud.toml
```

Neuf étapes : collecte, normalisation, recherche des causes, contrôle des données, analyse, rédaction, contrôle final, rendu, enregistrement. Chacune est sauvegardée : relancer la commande reprend là où elle s'est arrêtée. Elle ne démarre jamais avant l'heure d'arrêt des données.

| Code de sortie | Sens |
|---|---|
| 0 | édition terminée, complète ou dégradée (ou déjà terminée) |
| 1 | édition en échec : rien n'est publié, un diagnostic est écrit |
| 2 | arguments invalides, configuration illisible, ou heure d'arrêt pas encore passée |
| 3 | une autre exécution utilise le même dossier de données |
| 10 | réponse attendue de la session Claude : lire `INDEX.md`, répondre, relancer la même commande |

Le code 10 n'existe qu'avec la session Claude : un modèle d'API répond pendant l'exécution. `--no-ai` produit l'édition sans aucun texte. Tout ce dont l'exploitant a besoin (la journée, les dossiers, les relances, les pannes) est dans [docs/OPERATIONS.md](docs/OPERATIONS.md). Le modèle de la tâche planifiée est dans [deploy/](deploy/README.md).

## Brancher une IA de secours

```bash
python -m pip install -e ".[ai]"
python -m market_intelligence.ai.connect mistral:mistral-large-latest                # en secours de la session Claude
python -m market_intelligence.ai.connect mistral:mistral-large-latest --principal    # pour tout, sans Claude
python -m market_intelligence.ai.connect                                             # voir le choix et les services connus
python -m market_intelligence.ai.connect session                                     # la session Claude seule
```

La session Claude de l'abonnement recherche et rédige. Le modèle branché prend le relais tout seul quand elle ne répond pas : le service local lui fait écrire la newsletter si rien n'a commencé 10 minutes après l'heure, ou si plus rien ne bouge depuis 20 minutes, et les études et les questions dès que la session échoue. Il ne coûte rien tant que la session répond.

Services connus : Anthropic, OpenAI, Gemini, Mistral, DeepSeek, xAI, Groq, OpenRouter et Ollama (modèles de l'ordinateur). Tout autre service compatible avec l'API d'OpenAI se branche par `--adresse`. La clé se met dans une variable d'environnement, jamais dans un fichier. La commande pose une petite question au modèle avant d'enregistrer le choix, et affiche le coût estimé d'une édition. Détails et limites : [docs/AI_PROVIDER_INTERFACE.md](docs/AI_PROVIDER_INTERFACE.md) §4.

## Ce qui est produit

`reports/AAAA-MM-JJ/` reçoit `market_intelligence.pdf`, `.md` (le même contenu en texte) et `.json` (toutes les données, les sources et les avertissements). La variable `MI_DELIVER_DIR` copie aussi le PDF et le texte dans un autre dossier.

Le rapport a six parties : tableau de bord, intelligence macroéconomique, analyse cross-asset (entre classes d'actifs), risques et scénarios, secteurs, valeurs et portefeuille, agenda avec sources et limites. Le PDF vise 10 à 12 pages.

Une édition est **complète**, **dégradée** (un bandeau en page 1 nomme ce qui manque, la partie 6 donne les causes) ou **en échec** (aucun rapport). Une donnée absente est affichée absente, jamais remplacée.

Tous les dossiers de travail restent hors de git : `raw/`, `runs/`, `reports/`, `history/`, `ledger/`, `ai_calls/`, `research/`.

## Limites

- **Droits sur les données.** Les données Yahoo servent à un usage personnel : aucune rediffusion, et rien de ce que ce moteur collecte chez Yahoo n'entre dans git. Les conditions de Yahoo interdisent la collecte automatisée sans autorisation : le propriétaire accepte ce risque pour un usage personnel seulement. Une licence doit être achetée avant toute publication commerciale. Les courbes de la Bank of England sont lues pour un usage personnel et non commercial. Voir [docs/YAHOO_FINANCE.md](docs/YAHOO_FINANCE.md) et [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).
- **Jamais utilisés :** sources payantes (abonnement, clé ou palier payant, licence à acheter) ; contournement d'un paywall, d'un captcha ou d'un blocage. Les clés gratuites sont admises ; aucune n'est utilisée à ce jour. Les conditions de certains sites gratuits interdisent les robots ou l'IA : [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) les rapporte, et lire ces sites est une décision du propriétaire, pour un usage personnel.
- **Non collecté aujourd'hui :** écarts de crédit américains (montrés par des fonds cotés obligataires, et présentés comme tels), CSI 300, écarts OAT-Bund et BTP-Bund, VSTOXX, indices de CDS. Le calendrier de Yahoo ne contenait aucun consensus lors du contrôle (2 décembre 2026) : un consensus n'apparaît que si la recherche trouve une page datée.
- **Pas dans l'édition quotidienne :** planification, suppression des anciens fichiers. Les fichiers du serveur sont écrits et n'ont jamais été exécutés. Les alertes (édition absente, source figée, PC sur batterie) viennent du service local : [docs/OPERATIONS.md](docs/OPERATIONS.md) §7.
- **Trading ideas :** une règle fixe et son bilan, jamais un conseil. L'avantage mesuré est mince : [docs/TRADING_IDEAS.md](docs/TRADING_IDEAS.md).
- **Recul.** La newsletter sort chaque jour ouvré depuis décembre 2026, avec la session Claude. Avec un modèle d'API, seules des éditions d'essai ont été produites.

## Autres commandes

| Commande | Usage |
|---|---|
| `market-intelligence --input snapshot.json --out reports/…` | ancienne voie : éditions manuelles, démonstrations, anciens snapshots (schémas 0.1 à 0.6) |
| `market-intelligence-collect` | collecteurs officiels seuls (sans Yahoo), pour vérifier |
| `market-intelligence-history import` ou `show` | historique local des prix |
| `market-intelligence-eval` | anticipations échues et leurs scores |
| `python -m market_intelligence.quant …` | imprime le bloc calculé d'une édition archivée |

Un snapshot est le fichier JSON qui contient une édition. Tests : `python -m unittest discover -s tests` (sans réseau ni clé).

## Documents

| Sujet | Où |
|---|---|
| Exploitation quotidienne | [docs/OPERATIONS.md](docs/OPERATIONS.md), [deploy/README.md](deploy/README.md) |
| Architecture, formats, modules | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md), [docs/DOCUMENTATION_TECHNIQUE.md](docs/DOCUMENTATION_TECHNIQUE.md), [docs/TECH_STACK.md](docs/TECH_STACK.md) |
| Sources | [SOURCES_REGISTRY.md](SOURCES_REGISTRY.md), [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md), [docs/YAHOO_FINANCE.md](docs/YAHOO_FINANCE.md), [docs/COLLECTE_AUTOMATISEE.md](docs/COLLECTE_AUTOMATISEE.md) |
| Méthodes | [éditoriale](docs/METHODE_WEB_DU_VENDREDI.md), [analyse](docs/METHODOLOGIE_ANALYSE.md), [calculs](docs/METHODE_QUANT.md), [trading ideas](docs/TRADING_IDEAS.md), [apprentissage](docs/LEARNING_METHODOLOGY.md), [checklist](docs/QUALITY_CHECKLIST.md) |
| Couche IA et coûts | [docs/AI_PROVIDER_INTERFACE.md](docs/AI_PROVIDER_INTERFACE.md), [docs/COST_CONTROL.md](docs/COST_CONTROL.md) |
| Ancienne voie (édition manuelle) | [prompts/market_intelligence_fr.md](prompts/market_intelligence_fr.md) |
| Plan et historique | [ROADMAP.md](ROADMAP.md), [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md), [CHANGELOG.md](CHANGELOG.md) |
| Sécurité, contribution | [docs/SECURITY.md](docs/SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md) |

L'analyse d'actions garde une conclusion ACHAT / CONSERVER / VENTE (BUY / HOLD / SELL) : c'est le résultat d'une méthode écrite, jamais un conseil personnalisé.

Licence MIT. Les listes de membres d'indices de `src/market_intelligence/data/` viennent de Wikipedia (CC BY-SA 4.0).
