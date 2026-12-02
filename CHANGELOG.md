# Journal des modifications

Ce journal suit l'esprit de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Les entrées les plus récentes sont en haut.

- Les versions désignent le **schéma du snapshot et du rapport** (0.1, 0.2, 0.3). La version du paquet (`__version__` et `pyproject.toml`) reste 0.1.0 à ce jour.
- Les dates sont celles des commits. Les branches 0.2 et 0.3 ne sont pas fusionnées dans `main`.
- Les identifiants entre parenthèses renvoient aux commits.

## Non publié — fondations QUORUM (branche feat/quorum-fondations)

### Ajouté

- Conception de la phase 1, documents seulement, aucune fonctionnalité nouvelle : architecture actuelle et cible (`docs/ARCHITECTURE.md`, réécrit), choix technologiques (`docs/TECH_STACK.md`), contrat de données et schémas 0.4 à 0.6 prévus (`docs/DATA_CONTRACT.md`), interface des fournisseurs d'IA et routeur (`docs/AI_PROVIDER_INTERFACE.md`), évaluation des sources pour la collecte automatique (`docs/DATA_SOURCES.md`), maîtrise des coûts (`docs/COST_CONTROL.md`), exploitation (`docs/OPERATIONS.md`), méthodologie d'apprentissage (`docs/LEARNING_METHODOLOGY.md`), feuille de route par phases (`docs/DEVELOPMENT_ROADMAP.md`) et ce journal.
- Audit du 2 décembre : stabilisation de la PR #4 (`docs/AUDIT.md`, §8).

## 0.3 — intelligence de marché (PR #4, branche feat/intelligence-marche, non fusionnée) — 2026-12-01 au 2026-12-02

### Ajouté

- Audit du dépôt (156 constats, `docs/AUDIT.md`, `docs/AUDIT_CONSTATS.md`) et architecture cible (`docs/ARCHITECTURE_CIBLE.md`) (443df9b).
- Configuration externe `default_config.toml`, surchargeable par `--config` ou `MI_CONFIG` (6f2af46).
- Provenance de chaque source et de chaque valeur : heures de publication, de collecte et d'observation, type de donnée, contrat, statut de vérification, confiance calculée, indépendance des origines, règle point-in-time au cutoff (6f2af46).
- Schéma 0.3 et routage par version ; les éditions 0.1 et 0.2 se valident et se rendent toujours (6f2af46, c0b8f54).
- Modules d'analyse : surprises macroéconomiques (`macro.py`), lectures cross-asset (`crossasset.py`), trois scénarios par risque (`scenarios.py`), secteurs et hypothèses de marché (`sectors.py`), indicateurs techniques et historique local (`technicals.py`, `history.py`), expositions du portefeuille (`portfolio_intel.py`), registre des anticipations et scores (`learning.py`) (6f2af46).
- Bloc `analytics` du rapport : simultanéité, écarts calculés, régime, co-mouvements, publications, scénarios, secteurs, hypothèses de marché, indicateurs techniques, expositions, suivi des anticipations (c0b8f54).
- Rapport en six parties, en PDF et en texte, construit à partir du même modèle de présentation (c0b8f54).
- CLI : `generated_at` et `code_version` posés par le code ; options `--config`, `--history-dir`, `--ledger-dir`, `--no-record` ; commandes `market-intelligence-history` et `market-intelligence-eval` ; historique et registre alimentés pour les éditions réelles 0.3 seulement (c0b8f54).
- Démonstration 0.3 complète et fictive (`examples/demo_snapshot_v3.json`) et gabarit de recherche 0.3 qui refuse d'écraser un espace existant (c0b8f54).
- Documentation : `docs/METHODOLOGIE_ANALYSE.md` (6f2af46), `docs/DOCUMENTATION_TECHNIQUE.md` (c0b8f54), `docs/COMPARAISON_ANCIEN_NOUVEAU.md` (c0b8f54, 6d4d792).
- Annexe de traçabilité compacte : journal de collecte groupé par statut et par site, tableau de provenance en six colonnes (6d4d792).
- Tests de mise en page exécutés aussi avec Vera Sans (fournie avec ReportLab, mêmes largeurs latines que DejaVu Sans) : un débordement propre à Linux échoue sur toutes les machines (1812c7a).

### Modifié

- Garde anti-recommandation étendue à tous les textes écrits du schéma 0.3 (c0b8f54), puis à tous les textes imprimés (6d4d792).
- Prompt, méthode web, checklist qualité, registre des sources et README mis à jour pour le schéma 0.3 (c0b8f54).
- Écritures non latines imprimées « [...] » au lieu de cases vides (6d4d792).
- Bandeau : les horodatages occupent leur propre ligne et ne sont jamais raccourcis ; la mention de sécurité passe sur la ligne de période (1812c7a).
- Valeurs à suivre : la colonne du mouvement s'élargit jusqu'à son plus long segment insécable (1812c7a).
- Douze tuiles en trois rangées de quatre (Actions ; Taux ; Change et matières premières) : cinq tuiles par rangée étaient trop étroites pour DejaVu Sans (1812c7a).

### Corrigé

- Sources datées sans heure (`published_precision: date`) acceptées et comparées par jour calendaire de Paris (6d4d792).
- Motifs d'origine Dow Jones et MarketWatch : ils ne reconnaissent plus l'indice ni des sites d'apparence voisine (6d4d792).
- En-tête : il affiche la fin réelle de la collecte (6d4d792).
- La CLI transmet la configuration chargée à `render_markdown` et `render_pdf` : l'option `--config` documentée était ignorée par les deux rendus (1812c7a).

### Sécurité

- `research/`, `history/` et `ledger/` ajoutés au `.gitignore` versionné : éditions réelles, historique de prix et registre des anticipations ne sont jamais publiés (443df9b).
- Une édition fictive n'alimente jamais l'historique ni le registre (c0b8f54).

## 0.2 — veille visuelle (PR #3, branche feat/veille-visuelle, non fusionnée) — 2026-12-01

### Ajouté

- Conception et plan de mise en œuvre de la veille visuelle (d6c9785, 8630e52).
- Mise en forme française des nombres, tableau des instruments et seuils de variation (f8f8251).
- Validation du snapshot 0.2 avec garde anti-recommandation (99adbd2).
- Recherche de polices : Segoe UI, DejaVu, repli Helvetica (0fa8c26).
- Modèle de présentation commun au PDF et au texte (d62d25f).
- Tuiles vectorielles, puces, barres divergentes et frise (7083854).
- Mise en page visuelle du PDF selon la maquette validée (a1a1db8).
- Version texte générée à partir des mêmes données que le PDF (3a6c3a3).
- Gabarit 0.2, prompt, checklist et polices de l'intégration continue (84fb0fb).
- Règle « un chiffre, une seule place » : le validateur avertit quand un bloc de texte (diagnostic, synthèse, analyse, rendez-vous clé, notes) répète un niveau ou une variation déjà présent dans le tableau des marchés (8e518ed).

### Modifié

- Page 1 : une longue liste de valeurs à suivre continue en page 2 au lieu d'échouer ; la CLI écrit d'abord la version texte et avertit quand la page 1 déborde (19c7c8e).
- Contrôle des unités : avertissement sur une variation minime (pb saisis en %, mouvement absolu de l'EUR/USD) et sur des signes contradictoires ; les couleurs suivent la variation affichée, arrondie (19c7c8e).
- Garde anti-recommandation : impératifs repérés (renforcez, allégez, achetons, vendons) ; « buy-back », « buy-side » et « sell-side » acceptés (19c7c8e).
- Bande du matin : instruments suivis refusés partout dans le libellé, contrats à terme sur indices permis, une valeur ou une variation exigée (19c7c8e).
- Avertissement quand la date d'un événement diffère de la date de Paris de son heure vérifiée (19c7c8e).
- Typographie : espace fine insécable (U+202F) et trait d'union initial normalisés (19c7c8e).
- Rendez-vous hors de la frise listés dans un paragraphe (19c7c8e).
- Intégration continue : installation de la variante oblique de DejaVu et contrôle qu'une police Unicode est trouvée (19c7c8e).
- Puces de la météo réduites au mot de direction ; barres sans étiquette de valeur ; tableau des 12 marchés imprimé une seule fois dans la version texte ; prompt, checklist et démonstration alignés sur la règle « un chiffre, une seule place » (8e518ed).

### Corrigé

- Point du rendez-vous clé dessiné au premier plan ; ponctuation de la ligne de source (6e1765d).
- Snapshot contenant des blocs 0.2 sans `schema_version` refusé (19c7c8e).
- Éditions 0.1 avec heures d'événement en texte libre ou instruments supplémentaires de nouveau rendues (19c7c8e).
- Mots des puces de la météo gardés entiers avec les polices larges (DejaVu sous Linux) (401539a).

## 0.1 — moteur initial (main) — 2026-11-16 au 2026-11-30

### Ajouté

- Architecture, provenance, sécurité et contrat d'intégration Quorum documentés ; `README.md`, `ROADMAP.md`, `CONTRIBUTING.md`, `pyproject.toml` (d810f22).
- Validation déterministe des données de marché, calculs de portefeuille, CLI PDF et JSON, démonstration fictive (`examples/demo_snapshot.json`), tests et intégration continue (ed59da4).
- Guide de prise en main en français (`README_FR.md`) et checklist qualité avant publication (d4823fa).
- Politique de collecte, conditions des plateformes et garde-fous point-in-time documentés (04ec083), avec leurs liens depuis le README, les sources, l'intégration et la feuille de route (2f5f97b, cfe1514, 54f39ec, dd22bf3).
- Exemple de lecture du taux EUR/USD via l'interface de données officielle de la BCE (`examples/ecb_eurusd.py`) (fa72c93).
- Registre permanent des sources (`SOURCES_REGISTRY.md`) (9bf17b7).
- Méthode de recherche web du vendredi (`docs/METHODE_WEB_DU_VENDREDI.md`) (ea5b344).
- Gabarit d'espace de recherche en bibliothèque standard (`tools/new_research_workspace.py`) et ses tests (4150cab, 514abac).
- Module `equity_research/` d'analyse détaillée d'un titre (fondamental, valorisation, technique, quantitatif, rapport PDF, exemple de référence figé), importé avec son historique, et sa documentation (286ba12, 0d43a9f ; PR #2, 02bb9ae).
- Conception et plan de l'édition quotidienne de semaine produite par une tâche planifiée, sans changement de code (798c22f).

### Modifié

- Prompt générique remplacé par la méthode web du vendredi (a09ef26).
- README français et anglais, checklist qualité, architecture et feuille de route alignés sur la méthode web (2d465cf, e051fff, d5a3465, aad710d, 036e605).
- Guide de collecte par API remplacé par la méthode web (fead064).
- Registre des sources : compatibilité avec le flux web seul précisée (a288d13).

### Sécurité

- Le gabarit de recherche crée un snapshot `synthetic: true` : la CLI refuse de le publier tant que les données réelles ne sont pas vérifiées et le champ passé à `false` (50c70af, 6b4f34e, c1d90f9, 279f9b2).
