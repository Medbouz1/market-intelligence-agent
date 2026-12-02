# Roadmap — méthode web Market Intelligence

> Historique des versions du schéma. Le plan par phases (collecte automatique, couche IA, production autonome) est dans [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md).

## v0.1 — socle de recherche reproductible
- [x] Registre des sources publiques et règles de provenance
- [x] Prompt opérationnel français
- [x] Méthode de recherche web étape par étape
- [x] Journal de recherche et snapshot vierges générés par Python standard library
- [x] Validation déterministe du snapshot
- [x] Génération PDF A4 et JSON
- [x] Tests automatiques

## v0.2 — page 1 visuelle et version texte
- [x] Page 1 « L'essentiel » du PDF : tuiles avec flèches et signes, météo des marchés, rendez-vous clé, valeurs à suivre
- [x] Version texte `market_intelligence.md` générée depuis le même snapshot
- [x] Règle « un chiffre, une seule place » contrôlée pour les 12 marchés
- [x] Garde anti-recommandation sur les valeurs à suivre et le rendez-vous clé

## v0.3 — intelligence de marché (implémenté et testé)
- [x] Schéma 0.3 compatible avec 0.1 et 0.2 : les éditions anciennes se valident et se rendent toujours
- [x] Configuration externe (`default_config.toml`), surchargeable par `--config` ou `MI_CONFIG`
- [x] Provenance de chaque source et de chaque valeur : publication, consultation, observation, mode de lecture, origine et indépendance des origines, statut de vérification, type de donnée, contrat, extrait ; règle point-in-time au cutoff ; journal de collecte avec les échecs
- [x] Niveau de confiance, classe de donnée et simultanéité calculés, jamais saisis
- [x] Publications macroéconomiques : consensus sourcé, précédent, révisé ; surprise et variation sur la période calculées séparément
- [x] Univers étendu (`markets_ext`), écarts de taux calculés, régime de marché descriptif, co-mouvements avec corrélation sur l'historique local, lectures cross-asset contrôlées (causalité, conditionnel, alternatives)
- [x] Trois trajectoires par risque et discipline des probabilités (toutes ou aucune, entiers, somme 100, justification)
- [x] Secteurs d'intérêt et hypothèses de marché, ou « aucune » explicite
- [x] Garde anti-recommandation étendue aux textes des blocs 0.3
- [x] Portefeuille fourni : âge maximal, conversion par des taux sourcés, expositions, concentration, sensibilité aux taux, liens avec les scénarios
- [x] Historique local des prix hors git (CSV par instrument), import CSV, ruptures de série, indicateurs techniques descriptifs coupés au cutoff
- [x] Registre des anticipations hors git : enregistrement idempotent, résolutions sourcées, scores (Brier, log-loss, taux de réalisation, calibration) et rendement hypothétique des hypothèses de marché, publiés comme concluants seulement à partir de 20 cas
- [x] CLI : `generated_at` et `code_version` posés par le code ; `--config`, `--history-dir`, `--ledger-dir`, `--no-record` ; commandes `market-intelligence-history` et `market-intelligence-eval`
- [x] Version texte et PDF en six parties, construits à partir du même modèle de présentation ; en-tête honnête (données arrêtées, collecte, génération) ; blocs indisponibles en une ligne ; liens distingués par page source ; barres sans chiffres ; saut de page par partie selon `[report] part_break_min_space_mm`
- [x] Gabarit de recherche 0.3 qui refuse d'écraser un espace existant (`--force` avec copie datée)
- [x] Démonstration 0.3 complète et fictive (`examples/demo_snapshot_v3.json`)

## Restant à développer

Fonctionnalités prévues par [l'architecture cible](docs/ARCHITECTURE_CIBLE.md) ou relevées pendant le développement, pas encore livrées :

- [x] CLI : la configuration de `--config` est transmise au rendu (Markdown et PDF)
- [x] Rendu identique en largeur sous Windows et Linux : tests de mise en page avec la police large (Vera / DejaVu)
- [ ] Règle des scénarios stricte : aujourd'hui, les trois trajectoires ne sont exigées que si au moins un risque porte un bloc `scenarios` ; passer à `scenarios.check_scenarios` sans condition une fois les jeux d'essai complétés
- [ ] Garde anti-recommandation commune : reprendre dans `schema_v2` les formes propres aux secteurs (surpondérer, objectif de cours, point d'entrée, stop) pour tous les modules ; contrôler aussi la bande du matin
- [ ] « Un chiffre, une seule place » contrôlé aussi pour `markets_ext` et pour la bande du matin face à l'univers étendu
- [ ] Indicateurs techniques : force relative et drawdown existent comme fonctions (`technicals`) mais ne figurent pas dans le résumé du rapport
- [ ] Versions : `__version__` et la version du `pyproject.toml` (0.1.0) à faire évoluer ensemble pour que `code_version` distingue les éditions 0.3
- [ ] Intégration continue : rendre aussi la démonstration 0.3 et exercer `market-intelligence-history` et `market-intelligence-eval` sur des données fictives
- [ ] Tâche planifiée de 8h (hors dépôt) : passer au schéma 0.3 et au nouveau prompt ; le gabarit renvoie désormais le code 1 si l'espace du jour existe déjà
- [ ] Contrôle automatique de la documentation (règles conservées dans le prompt et la méthode, absence de chemin local et d'adresse e-mail)

## Priorités suivantes — sans changer de méthode
- [x] Renforcer les tests du snapshot réel et des cas de données indisponibles (démonstration 0.3 au format d'une édition réelle, tests de la CLI ; les éditions réelles restent hors du dépôt)
- [ ] Améliorer la lisibilité du PDF et les notes de source sans changer le périmètre de recherche
- [ ] Ajouter un contrôle automatique de cohérence entre les valeurs du snapshot et les tableaux du PDF
- [ ] Conserver un historique daté des éditions publiées, sans données privées
- [ ] Vérifier les liens et les calendriers des sources publiques à intervalles réguliers, à commencer par les URL ajoutées le 1er décembre 2026 au registre (univers étendu, consensus)

## Hors périmètre explicite
- Collecteurs API FRED, SEC, Reuters ou autres
- Clés API, nouveaux comptes, abonnements ou connecteurs
- Scraping ou contournement de paywalls
- Connexion IBKR ou à un autre courtier
- Passation d'ordres ou exécution automatique
- Remplacement de la recherche web directe par une nouvelle méthode de collecte
- Recommandations d'achat ou de vente, ou transformation d'une hypothèse de marché en signal ou en ordre
- Publication d'éditions réelles, d'historique de prix ou du registre des anticipations dans le dépôt public
- `equity_research/` : sa décision BUY/HOLD/SELL et sa collecte yfinance restent à arbitrer par l'utilisateur (voir [l'audit](docs/AUDIT.md))

Toute évolution doit préserver la méthode décrite dans [docs/METHODE_WEB_DU_VENDREDI.md](docs/METHODE_WEB_DU_VENDREDI.md). Aucun nouveau service externe ou accès financier ne doit être ajouté implicitement.
