# Market Intelligence Agent — Guide français

**Reproduire un rapport quotidien de veille macro-financière par recherche web directe, puis le valider et le publier en PDF A4.**

La méthode de référence est documentée dans [docs/METHODE_WEB_DU_VENDREDI.md](docs/METHODE_WEB_DU_VENDREDI.md). Le prompt prêt à l'emploi est dans [prompts/market_intelligence_fr.md](prompts/market_intelligence_fr.md).

## Périmètre réel

Le processus repose sur la recherche web et la navigation ordinaires de l'assistant : requêtes ciblées, consultation des pages publiques, vérification des dates et fuseaux, recoupement des chiffres, lecture des publications officielles et de la presse financière, analyse et rédaction.

- Pas d'API FRED/SEC/Reuters.
- Pas de clé API, abonnement, compte ou connecteur supplémentaire.
- Pas de scraping ni de contournement de paywall.
- Pas d'accès IBKR : le rapport indique que le portefeuille n'est pas accessible, sauf nouvel instantané daté fourni par l'utilisateur.
- Pas d'exécution d'ordres.

**Le navigateur/recherche web est utilisé par l'assistant, pas par le code Python du dépôt.** Le code intervient après la recherche pour contrôler la provenance du snapshot, puis générer le PDF/JSON. Une exécution du CLI seule ne collecte aucune cotation ni actualité.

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

## Workflow quotidien

### 1. Préparer l'espace de recherche

```bash
python tools/new_research_workspace.py --date YYYY-MM-DD
```

Le script, écrit avec la bibliothèque standard Python, crée :
- `research/YYYY-MM-DD/research_log.md` : journal des pages réellement consultées ;
- `research/YYYY-MM-DD/snapshot.json` : structure de données à remplir après vérification.

Il ne fait aucune requête réseau et ne remplit aucune valeur de marché. Le snapshot commence avec `synthetic=true`, ce qui bloque volontairement sa publication.

### 2. Effectuer la recherche web

Copier le prompt [prompts/market_intelligence_fr.md](prompts/market_intelligence_fr.md) dans l'assistant disposant d'une recherche web. Suivre les étapes de [la méthode du vendredi](docs/METHODE_WEB_DU_VENDREDI.md) : indices, taux, devises, matières premières, macroéconomie, actualité et résultats d'entreprises.

Priorité aux sources primaires (administrateurs d'indices, banques centrales, Trésors, instituts statistiques, émetteurs), puis recoupement par Reuters accessible et autres médias financiers. Yahoo Finance, Investing.com et Boursorama peuvent servir de recoupement, pas de preuve primaire universelle.

Chaque chiffre doit conserver son URL exacte, son horodatage, son statut (clôture, fixing, référence, intraday, différé ou indisponible), son unité et sa base de comparaison. Toute donnée absente reste indisponible.

### 3. Construire le snapshot

Renseigner le JSON à partir des observations effectivement vérifiées. Le schéma de démonstration [examples/demo_snapshot.json](examples/demo_snapshot.json) illustre la structure, mais ses chiffres sont fictifs et ne doivent jamais être réutilisés comme données réelles.

Une fois toutes les observations et sources réelles vérifiées, définir `synthetic=false`. Ne jamais le faire pour un snapshot incomplet ou contenant des valeurs de démonstration.

Pour IBKR, ne pas se connecter. Utiliser le statut `inaccessible` et le message « Portefeuille IBKR non accessible pour cette édition ». Ne pas recycler de positions historiques.

### 4. Contrôler et générer le PDF

```bash
python -m unittest discover -s tests -v
python -m market_intelligence.cli --input research/YYYY-MM-DD/snapshot.json --out reports/YYYY-MM-DD
```

Le programme vérifie les champs, les sources, les horodatages, les statuts et les trois risques/événements, puis produit un PDF A4 et un JSON. Il ne recherche pas les données à la place de l'assistant.

### 5. Vérifier le livrable

Ouvrir le PDF et contrôler les sept sections, les tableaux, les sources, les dates, les avertissements, la pagination et la cohérence avec le snapshot. Si le PDF ne peut pas être vérifié, fournir le rapport en texte et le signaler ; ne jamais présenter une maquette comme un rapport terminé.

## Structure du rapport

1. Synthèse exécutive.
2. Tableau marchés : S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, Treasury 2Y/10Y, Bund 2Y/10Y, EUR/USD, or, Brent et WTI.
3. Analyse macroéconomique et financière, avec séparation des faits, explications attribuées et hypothèses.
4. Trois risques majeurs et scénarios conditionnels.
5. Trois événements prioritaires à venir, horaires et fuseaux vérifiés.
6. Sources effectivement consultées.
7. Impact portefeuille IBKR (inaccessible par défaut).

## Sources et contrôles

- [Registre permanent des sources](SOURCES_REGISTRY.md)
- [Méthode web détaillée du 27 novembre](docs/METHODE_WEB_DU_VENDREDI.md)
- [Prompt opérationnel](prompts/market_intelligence_fr.md)
- [Checklist qualité](docs/QUALITY_CHECKLIST.md)
- [Architecture et limites](docs/ARCHITECTURE.md)

Le dépôt ne donne aucun droit d'accès aux flux payants ni de redistribution. Vérifier les conditions des sources consultées, respecter les paywalls et ne jamais prétendre qu'une donnée est temps réel sans preuve.

## Sécurité et usage

Ne jamais committer identifiants, tokens, cookies, relevés IBKR ou positions privées. Le rapport est un document de recherche, pas un conseil en investissement ni un signal d'achat/vente. Aucune connexion courtier et aucun ordre ne sont autorisés.
