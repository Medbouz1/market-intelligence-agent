# Market Intelligence Agent — Guide français

**Reproduire un rapport quotidien de veille macro-financière par recherche web directe, puis le valider, l'analyser et le publier en PDF A4, en JSON et en version texte.**

La méthode de référence est documentée dans [docs/METHODE_WEB_DU_VENDREDI.md](docs/METHODE_WEB_DU_VENDREDI.md). Le prompt prêt à l'emploi est dans [prompts/market_intelligence_fr.md](prompts/market_intelligence_fr.md). Le fonctionnement du code est décrit dans [docs/DOCUMENTATION_TECHNIQUE.md](docs/DOCUMENTATION_TECHNIQUE.md).

## Périmètre réel

Le processus repose sur la recherche web et la navigation ordinaires de l'assistant : requêtes ciblées, consultation des pages publiques, vérification des dates et fuseaux, recoupement des chiffres, lecture des publications officielles et de la presse financière, analyse et rédaction.

- Pas d'API FRED/SEC/Reuters.
- Pas de clé API, abonnement, compte ou connecteur supplémentaire.
- Pas de scraping ni de contournement de paywall.
- Pas d'accès IBKR : le rapport indique que le portefeuille n'est pas accessible, sauf nouvel instantané daté fourni par l'utilisateur.
- Pas d'exécution d'ordres.
- Pas de recommandation d'achat ou de vente : les opportunités éventuelles sont des hypothèses de marché, étiquetées comme telles.
- Pas de chiffre, de consensus ni de probabilité inventés : une donnée absente reste absente.

**Le navigateur/recherche web est utilisé par l'assistant, pas par le code Python du dépôt.** Le code intervient après la recherche pour contrôler la provenance du snapshot, calculer ce qui ne se saisit pas (niveau de confiance, surprises, écarts de taux, régime, co-mouvements, indicateurs, expositions, scores), puis générer le PDF, le JSON et la version texte. Une exécution du CLI seule ne collecte aucune cotation ni actualité.

## Installation

Sur Windows ou Linux (Python 3.11 minimum) :

```bash
git clone https://github.com/Medbouz1/market-intelligence-agent.git
cd market-intelligence-agent
python -m venv .venv
# Activer l'environnement virtuel :
# Windows : .venv\\Scripts\\activate
# Linux/macOS : source .venv/bin/activate
python -m pip install -e .
```

L'installation déclare trois commandes : `market-intelligence`, `market-intelligence-history` et `market-intelligence-eval`. Dépendances : `reportlab`, et `tzdata` sous Windows.

## Workflow quotidien

### 1. Préparer l'espace de recherche

```bash
python tools/new_research_workspace.py --date YYYY-MM-DD
```

Le script, écrit avec la bibliothèque standard Python, crée :
- `research/YYYY-MM-DD/research_log.md` : journal des pages réellement consultées, avec les colonnes du schéma 0.3 (origine, publication, précision, consultation, mode de lecture, extrait, statut de collecte) ;
- `research/YYYY-MM-DD/snapshot.json` : structure de données 0.3 à remplir après vérification.

Il ne fait aucune requête réseau et ne remplit aucune valeur de marché. Le snapshot commence avec `synthetic=true`, ce qui bloque volontairement sa publication. Il refuse d'écraser un espace existant ; `--force` remplace les fichiers après en avoir gardé une copie datée (`.bak`). `--budget-pages N` fixe le budget de pages (60 par défaut), `--out DOSSIER` le dossier parent (`research` par défaut).

### 2. Revoir les anticipations échues

```bash
market-intelligence-eval --date YYYY-MM-DD
```

La commande lit le registre local (`ledger/`) et l'historique (`history/`), sans réseau. Elle liste les anticipations dont l'horizon est échu, à résoudre dans le bloc `resolutions` du snapshot avec leurs sources, puis les scores et le rendement hypothétique des hypothèses de marché (« échantillon insuffisant » tant que moins de 20 cas sont résolus).

### 3. Effectuer la recherche web

Copier le prompt [prompts/market_intelligence_fr.md](prompts/market_intelligence_fr.md) dans l'assistant disposant d'une recherche web. Suivre les étapes de [la méthode du vendredi](docs/METHODE_WEB_DU_VENDREDI.md) : indices, taux, devises, matières premières, univers étendu, macroéconomie avec consensus, actualité et résultats d'entreprises, risques et scénarios, secteurs.

Priorité aux sources primaires (administrateurs d'indices, banques centrales, Trésors, instituts statistiques, émetteurs), puis recoupement par Reuters accessible et autres médias financiers. Yahoo Finance, Investing.com et Boursorama peuvent servir de recoupement, pas de preuve primaire universelle. Deux pages qui reprennent la même dépêche sont **une seule origine**.

Chaque chiffre doit conserver son URL exacte, son horodatage, son statut (clôture, fixing, référence, intraday, différé ou indisponible), son type de donnée, son unité et sa base de comparaison. Toute donnée absente reste indisponible. Le journal de collecte garde aussi les échecs (paywall, page introuvable, lecture en résumé seulement).

### 4. Construire le snapshot

Renseigner le JSON à partir des observations effectivement vérifiées. Les exemples [examples/demo_snapshot.json](examples/demo_snapshot.json) (schéma 0.2) et [examples/demo_snapshot_v3.json](examples/demo_snapshot_v3.json) (schéma 0.3, tous les blocs) illustrent la structure, mais leurs chiffres sont fictifs et ne doivent jamais être réutilisés comme données réelles.

Une fois toutes les observations et sources réelles vérifiées, définir `synthetic=false`. Ne jamais le faire pour un snapshot incomplet ou contenant des valeurs de démonstration.

Pour IBKR, ne pas se connecter. Utiliser le statut `inaccessible` et le message « Portefeuille IBKR non accessible pour cette édition ». Ne pas recycler de positions historiques.

### 5. Contrôler et générer les rapports

```bash
python -m unittest discover -s tests -v
market-intelligence --input research/YYYY-MM-DD/snapshot.json --out reports/YYYY-MM-DD
```

(`python -m market_intelligence.cli` est équivalent.) Le programme vérifie les champs, les sources, les horodatages, la provenance, les statuts, les risques et événements, puis écrit `market_intelligence.json`, `market_intelligence.md` et `market_intelligence.pdf`. Il ne recherche pas les données à la place de l'assistant. Une erreur bloquante arrête la génération (« ERREUR : … ») ; les avertissements sont imprimés et repris dans le rapport.

Options :
- `--allow-synthetic` : rendre une édition fictive (démonstration, tests) ; elle n'est jamais enregistrée ;
- `--config FICHIER.toml` : configuration fusionnée avec celle livrée (aussi par la variable `MI_CONFIG`) ;
- `--history-dir DOSSIER`, `--ledger-dir DOSSIER` : historique et registre (par défaut `history/` et `ledger/`, relatifs au dossier courant) ;
- `--no-record` : n'alimente ni l'historique ni le registre.

Pour une édition réelle au schéma 0.3, la CLI ajoute ensuite les valeurs vérifiées à l'historique local et les scénarios, hypothèses de marché et résolutions au registre. Une nouvelle exécution n'ajoute rien de plus. Les valeurs estimées, contredites ou non vérifiées, ou dont l'heure est estimée, restent hors de l'historique.

### 6. Vérifier le livrable

Relire la version texte et le PDF : six parties, en-tête « Données arrêtées à 8h00 · collecte 8h14–8h25 · rapport généré à 8h27 » (exemple), blocs indisponibles signalés en une ligne. Ouvrir le PDF et contrôler les sections, les tableaux, les sources, les dates, les avertissements, la pagination et la cohérence avec le snapshot. Si le PDF ne peut pas être vérifié, fournir le rapport en texte et le signaler ; ne jamais présenter une maquette comme un rapport terminé.

## Historique local et registre des anticipations

```bash
market-intelligence-history import --instrument "UST 10Y" --csv mes_clotures.csv [--unit %] [--origin user_csv|official]
market-intelligence-history show --instrument "UST 10Y" [--until YYYY-MM-DD] [--kind price|rate|spread|vol]
```

`import` fusionne un CSV `date,close[,high,low,volume]` (dates AAAA-MM-JJ, point décimal) dans `history/` sans jamais écraser une valeur existante : une clôture différente pour une date déjà présente est signalée comme conflit. `show` affiche le résumé de la série, ses ruptures (changement de contrat, de type de donnée ou d'unité) et les indicateurs techniques descriptifs, ou la raison pour laquelle chacun n'est pas calculé (« historique insuffisant »).

| Dossier | Contenu | Écrit par |
|---|---|---|
| `research/` | snapshots et journaux des éditions réelles | l'assistant, à partir du gabarit |
| `reports/` | rapports JSON, texte et PDF | `market-intelligence` |
| `history/` | un CSV par instrument | `market-intelligence` (éditions réelles 0.3) et `market-intelligence-history import` |
| `ledger/` | `forecasts.jsonl`, `hypotheses.jsonl`, `resolutions.jsonl` | `market-intelligence` (éditions réelles 0.3) |

Ces quatre dossiers sont exclus de Git par le `.gitignore` versionné : aucune édition réelle, aucun historique de prix et aucun registre n'est publié dans le dépôt.

## Structure du rapport

1. Synthèse exécutive.
2. Tableau marchés : S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, Treasury 2Y/10Y, Bund 2Y/10Y, EUR/USD, or, Brent et WTI.
3. Analyse macroéconomique et financière, avec séparation des faits, explications attribuées et hypothèses.
4. Trois risques majeurs et scénarios conditionnels.
5. Trois événements prioritaires à venir, horaires et fuseaux vérifiés.
6. Sources effectivement consultées.
7. Impact portefeuille IBKR (inaccessible par défaut).

Le rapport (version texte et PDF, construits à partir du même modèle de présentation) range ces sept sections en six parties, quelle que soit la version du snapshot ; un bloc absent est omis :

| Partie | Contenu |
|---|---|
| 1. Tableau de bord | en-tête horodaté, diagnostic, régime de marché, météo, tuiles des 12 marchés, bande du matin, rendez-vous clé, valeurs et secteurs à surveiller |
| 2. Intelligence macroéconomique | publications (réalisé, consensus, précédent ou révisé, surprise, lecture), analyse par zone, publications à venir |
| 3. Analyse cross-asset | mouvements du jour, marchés étendus, couverture, écarts calculés, simultanéité, co-mouvements, lectures, indicateurs techniques |
| 4. Risques et scénarios | trois trajectoires par risque, probabilités justifiées ou absentes, signal transversal, suivi des anticipations |
| 5. Secteurs, valeurs et portefeuille | secteurs, hypothèses de marché ou « aucune », quatre registres, portefeuille |
| 6. Agenda, sources et limites | agenda, provenance des marchés, sources par classe, journal de collecte, limites |

Dans le PDF, la partie 1 occupe la page 1 (bandeau avec données arrêtées, fenêtre de collecte et heure de génération) ; les parties suivantes commencent sur une nouvelle page quand il reste peu de place. La CLI avertit si la partie 1 déborde.

## Analyse détaillée d'une action (`equity_research/`)

Le dossier [`equity_research/`](equity_research/) contient la méthode d'analyse financière institutionnelle d'une action, importée le 30 novembre 2026 avec son historique depuis l'ancien dépôt `equity-research-method` : fondamentaux, valorisation (multiples et DCF à trois scénarios), analyse technique, statistiques de risque, cycles, backtests sans look-ahead, scénarios à 6 et 12 mois et décision BUY / HOLD / SELL.

- Méthode : [equity_research/METHODOLOGY.md](equity_research/METHODOLOGY.md)
- Mode d'emploi : [equity_research/README.md](equity_research/README.md)
- Exemple de référence : [NVIDIA (NVDA), novembre 2026](equity_research/examples/NVDA_2026-11/) — rapport PDF de 24 pages, notebook, 17 graphiques, données et résultats.

Cette analyse est **distincte de la veille quotidienne** : comme pour l'exemple NVDA, elle collecte ses données avec la bibliothèque yfinance (Yahoo Finance), tandis que la veille suit la méthode web décrite plus haut. Ses dépendances sont dans `equity_research/requirements.txt` et ses commandes se lancent depuis le dossier `equity_research/`.

## Sources et contrôles

- [Registre permanent des sources](SOURCES_REGISTRY.md), avec l'univers étendu et les sources de consensus
- [Méthode web détaillée du 27 novembre](docs/METHODE_WEB_DU_VENDREDI.md)
- [Prompt opérationnel](prompts/market_intelligence_fr.md)
- [Checklist qualité](docs/QUALITY_CHECKLIST.md)
- [Architecture actuelle et cible](docs/ARCHITECTURE.md), [choix technologiques](docs/TECH_STACK.md), [contrat de données](docs/DATA_CONTRACT.md), [fournisseurs d'IA](docs/AI_PROVIDER_INTERFACE.md), [sources pour la collecte automatique](docs/DATA_SOURCES.md), [maîtrise des coûts](docs/COST_CONTROL.md), [exploitation](docs/OPERATIONS.md), [apprentissage](docs/LEARNING_METHODOLOGY.md), [feuille de route de développement](docs/DEVELOPMENT_ROADMAP.md), [journal des modifications](CHANGELOG.md)
- [Documentation technique](docs/DOCUMENTATION_TECHNIQUE.md)
- [Méthodologie d'analyse](docs/METHODOLOGIE_ANALYSE.md) et [architecture cible](docs/ARCHITECTURE_CIBLE.md)
- [Feuille de route](ROADMAP.md)

Le dépôt ne donne aucun droit d'accès aux flux payants ni de redistribution. Vérifier les conditions des sources consultées, respecter les paywalls et ne jamais prétendre qu'une donnée est temps réel sans preuve.

## Sécurité et usage

Ne jamais committer identifiants, tokens, cookies, relevés IBKR ou positions privées. Le rapport est un document de recherche, pas un conseil en investissement ni un signal d'achat/vente. Aucune connexion courtier et aucun ordre ne sont autorisés.
