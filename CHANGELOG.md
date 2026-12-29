# Journal des modifications

Ce journal suit l'esprit de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Les entrées les plus récentes sont en haut.

- Les versions désignent le **schéma du snapshot et du rapport** (0.1 à 0.6). La version du paquet (`__version__` et `pyproject.toml`) reste 0.1.0 à ce jour.
- Les dates sont celles des commits. Les identifiants entre parenthèses renvoient aux commits.
- Fusionnées dans `main` le 2 décembre 2026 : la version 0.2 (PR #3), la version 0.3 (PR #4) et la conception (PR #5).

## Non publié : agent hybride (branche feat/agent-hybride), 2026-12-29

### Décision du propriétaire

- MIA (newsletter et études) devient un agent hybride : le code fait tout ce qui s'automatise, une IA cherche et rédige. La session Claude reste l'IA de tous les jours ; n'importe quelle API prend le relais si elle s'arrête, disparaît, ou si l'abonnement prend fin.

### Ajouté

- **Relais automatique** (`alerts.py`, `control.py`) : quand la session Claude n'a pas commencé la newsletter 10 minutes après l'heure, ou ne bouge plus depuis 20 minutes, le service local la fait écrire par le modèle branché, en gardant les étapes qu'elle a finies ; études et questions passent au modèle dès que la session échoue. Un modèle qui ne rend rien laisse l'édition en attente et n'efface aucun texte de la session. Option `--backup` des commandes. Avec `--principal`, le modèle fait tout et le service lance la newsletter à l'heure, sans Claude.
- **Brancher une IA par une commande** (`ai/connect.py`) : Anthropic, OpenAI, Gemini, Mistral, DeepSeek, xAI, Groq, OpenRouter, Ollama ou tout service compatible ; un appel d'essai trouve la forme de requête que le serveur accepte ; le choix vaut pour la newsletter, les études et les questions d'AlphaLab.
- **Clé d'Anthropic sous un nom à part**, `MIA_ANTHROPIC_API_KEY` : `claude -p` dépense toute clé `ANTHROPIC_API_KEY` présente au lieu de l'abonnement. Le service local cache cette dernière aux sessions qu'il lance.
- **Recherche par un modèle sans navigateur** (`ai/agent.py`, `ai/pages.py`) : il choisit les titres et les recherches, le code ouvre les pages, il lit, le code prouve chaque extrait mot pour mot. `robots.txt` respecté, page payante laissée fermée.
- **Études par ce même agent**, avec les dépôts à la SEC des sociétés américaines (`equity/filings.py`).
- **Pistes de la recherche** (`ai/leads.py`) : titres datés de cinq fils ouverts, et titres cherchés par le nom de chaque valeur qui bouge, dans la langue de sa place de cotation. Les sites qui refusent toute lecture sont laissés de côté pour un temps.
- **Trading ideas** en partie 5 (`quant/ideas.py`) : une règle fixe, ses idées en cours et son bilan ([règle et mesure](docs/TRADING_IDEAS.md)).
- **Nouvelles séries** : MOVE, gaz européen (TTF), aluminium, blé.
- **Recherche incomplète dite** : les demandes à l'IA restées sans réponse (budget atteint, panne) sont comptées et écrites, dans la newsletter comme dans l'étude.
- **Alertes** (`alerts.py`) : newsletter absente à 8 h 30, IA de secours utilisée ou en échec, source figée depuis une semaine, PC sur batterie la veille au soir ; surveillance extérieure facultative (`MI_PING_URL`).
- `newsletter.json` : champs `ideas` et `alerts`. `/v1/status` : champs `ai` et `alerts`.

### Corrigé

- **Lundi matin** : or, argent, cuivre, gaz et futures sur indices manquaient (7, 14, 21 et 28 décembre), car Yahoo n'y nomme pas le contrat ; le plus échangé est pris.
- **Lendemain de jour férié** : les contrats à terme montraient une variation presque nulle, celle depuis leur propre clôture ; ils montrent cette clôture et sa variation. L'Euro Stoxx 50 manquait, faute de devise chez Yahoo.
- Les anticipations échues les plus anciennes n'étaient plus proposées à la recherche : les trois plus anciennes y sont toujours.
- Contrôle des chiffres : « $24B », « 25bps », « $1.8 trillion », « Dec. 8-9 », « 2e trimestre » et « FY27 » n'étaient pas lus dans les extraits. Des faits prouvés étaient refusés, dont des hausses de taux de 25 pb.
- Une réponse d'API d'une forme inattendue arrêtait l'étude ; elle compte maintenant comme un appel raté, à son coût estimé. Une panne de l'IA laisse à l'étude ses chiffres et sa note.
- Journal des appels : une étude et une édition lancées ensemble perdaient des lignes, donc des dépenses.
- PDF : neuf pages pleines plutôt qu'une dixième presque vide.
- Point en double après les explications d'une hypothèse ; anticipations comptées « à résoudre » alors que l'édition les résout ; « 1 jours ouvrés ».

## Non publié : schémas 0.4 à 0.6, moteur autonome (branche feat/moteur-autonome), 2026-12-02

### Décisions du propriétaire

- **Un seul produit quotidien, une seule commande** : `market-intelligence-run --config deploy/cloud.toml`. L'ancienne procédure de 8 h (un snapshot 0.3 rempli à la main, puis `market-intelligence --input …`) reste utilisable pour les éditions manuelles, les démonstrations et les anciens snapshots. Elle devient l'ancienne voie. La méthode éditoriale ne change pas.
- **Mode CLOUD** : la couche 3 est une session Claude de l'abonnement du propriétaire, par fichiers. Aucune clé, aucun coût d'API. Le mode HYBRIDE (modèles locaux) vient plus tard. Les fournisseurs d'API sont dans le code, éteints.
- **Données** : sources officielles gratuites lues par des collecteurs, et Yahoo Finance par yfinance pour un usage personnel. Aucune rediffusion ; rien de ce que le moteur collecte chez Yahoo n'entre dans git ; une licence doit être achetée avant toute publication commerciale. L'ancienne règle « aucune API, aucun collecteur » ne vaut plus pour la newsletter quotidienne. Décision du soir : seul un paiement exclut une source (abonnement, clé ou palier payant, licence à acheter) ; les clés et comptes gratuits sont admis, créés par le propriétaire. L'abonnement IBKR est la seule dépense acceptée, et l'accès direct reste interdit sans nouvelle autorisation. La liste des sites jamais ouverts est supprimée (`[ai.session] forbidden_hosts` est vide). Reste interdit : contourner un paywall, un captcha ou un blocage.
- **Aucune connexion IBKR, aucun ordre.** Aucune recommandation dans la newsletter. L'analyse d'actions garde sa conclusion ACHAT / CONSERVER / VENTE, résultat d'une méthode écrite.
- **Cinq sortes d'information** : établi, attribué, non réalisé, rumeur (jamais publiée), hypothèse (toujours présentée comme telle).
- L'intégration QUORUM / AlphaLab et le serveur viennent plus tard.

### Ajouté

- **Commande d'une édition** (`run.py`, `runstate.py`) : neuf étapes reprenables, verrou, issue complète, dégradée ou en échec, attente de la session (code 10), livraison dans un dossier (9346b75, c1ff0ea, 8dc0eb4, 4a90eaf). `market-intelligence-run` est un script du paquet (ce43946).
- **Collecte officielle** (`collect/`) : sortie réseau unique, magasin brut en ajout seul, bundle contrôlé extrait par extrait, collecteurs du Trésor américain, de la BCE, de la Bundesbank, de la Bank of England, du ministère des Finances du Japon, de la Fed et d'Eurostat ; commande `market-intelligence-collect` (18ede52, e38b20a, 65b558c, 0caa6b1).
- **Yahoo Finance** (`yahoo/`, `series.py`) : séances connues à l'heure d'arrêt, contrats à terme exacts, panneaux des membres de quatre indices, agenda économique, résultats attendus, titres de presse ; listes de membres tirées de Wikipedia (a4822fe, 8ca3a47, 67103fe, 6b6d97b).
- **Normalisation** (`normalize*.py`, `curves.py`, `horizons.py`, `history_series.py`) : du bundle aux données du snapshot ; variations, statut et vérification calculés par le code ; un historique par instrument, type de donnée et échéance (c7c5715, 273d6b7, 8a8bf88, 144fe85, 12e7572).
- **Schémas 0.4 et 0.5** (`schema_v4.py`) : bloc `edition.production`, édition dégradée, validation des données seules, communiqués officiels, catégories décidées par le code, trace des appels d'IA ; deux démonstrations (0e26726, b3a1c5c, df2aac0).
- **Schéma 0.6** (`schema_v6.py`) : bloc calculé `quant`, mise en page finale (10 à 12 pages visées) en PDF et en texte, une démonstration (1dd9b01, 1ecc33a, c1ce746, 0103980).
- **Moteur quantitatif** (`quant/`) : horizons, courbes miniatures, courbes de taux, rotation sectorielle, styles, largeur de marché, plus fortes variations, volatilité, corrélations, indicateurs techniques, résultats à venir ; commande de contrôle ; [méthode écrite](docs/METHODE_QUANT.md) (bcd7cde, dd57efc, 7f861e8, 56e8cfb). Dernière séance achevée des marchés affichés à leur cours du matin (ccecb72).
- **Couche IA** (`ai/`) : tâches versionnées, session par fichiers, adaptateurs d'API éteints, contrôle de preuve, dossier, budget, journal, contrôle de forme d'une réponse (f0c9077, 9810696, e05cade, fafd80c).
- **Equity Research, compte de résultat en flux** (`equity/flows.py`) : diagramme de Sankey adapté au type de société (entreprise, foncière, banque, assureur, société en perte), avec la répartition par activité quand elle est prouvée.
- **Déploiement** (`deploy/`) : configuration CLOUD, consigne de la tâche planifiée ; image Docker et minuterie systemd, écrites et jamais exécutées (9346b75, 8dc0eb4, f707172, d4b0945).
- **Documentation** : README, exploitation, architecture, contrat de données, sources, couche IA, coûts et feuilles de route alignés sur le code. Les documents d'étape (audit, comparaison, conceptions) sont marqués « historique ».

### Modifié

- Suivi des anticipations : registre et historique lus à l'heure d'arrêt ; scores sous le seuil d'échantillon retirés du rapport ; heure d'enregistrement sur chaque résolution (b3a1c5c).
- Régime de marché et co-mouvements : « indéterminé » dès qu'un instrument attendu manque (0e26726) ; un remplaçant déclaré peut servir pour l'écart de crédit américain (1dd9b01).
- L'avertissement « recherche terminée après le cutoff » ne concerne plus les éditions automatiques : leur collecte a toujours lieu après l'heure d'arrêt (0e26726).
- Consensus d'une publication à venir : une lecture faite pendant la collecte est admise avant l'heure prévue de la publication (c8475f2). Un consensus daté au jour seul est accepté (ce43946).
- Garde anti-recommandation : le nom exact d'une société suivie n'est pas un conseil (1dd9b01, d3cd24c).
- Consignes de rédaction : une seule catégorie par élément, trajectoires de scénario qui s'excluent, déclencheurs et secteurs plus courts, dix éléments d'analyse au plus (93179c8). Consigne de recherche : ordre de préférence des sources (824bc22).
- Preuve d'un fait : ses chiffres se contrôlent dans son texte seulement (5301208).
- Verrou tenu par le système, une seule édition à la fois par dossier de données. La période couverte part de la dernière édition sortie. Une erreur d'argument ou de configuration donne une ligne et le code 2 (b705867).

### Corrigé

- Défauts vus sur la première édition réelle (2 décembre 2026) : valeurs à suivre, scénarios et secteurs coupés, pastilles des faits, heures, journal de collecte ; consensus et valeurs précédentes rangés dans l'agenda de la partie 6 ; une édition collectée plus de deux heures après son heure d'arrêt le dit en page 1 (4936eae, 550f864).
- Dates abrégées reconnues par le contrôle de preuve ; raisons des valeurs en mouvement imprimées à côté d'elles (ce43946).
- Pannes (b705867) : une réponse qui fait échouer la recherche ou la rédaction donne une édition dégradée ; une copie de livraison impossible est un avertissement ; un bundle, un historique ou un registre illisible est nommé et laissé de côté pour les calculs ; la cause des textes refusés est dans le rapport ; aucun chemin local dans les traces.
- Mise en page finale (f78b737) : mini-courbe au-dessus de la ligne de séance, noms de l'agenda écrits une fois, registre vide en une limite, aucune page blanche.
- Code que rien n'appelait, retiré (9d64069).

### Sécurité

- En-tête `User-Agent` générique, sans nom ni adresse (0caa6b1).
- `raw/`, `runs/` et `ai_calls/` ajoutés au `.gitignore` versionné (c1ff0ea).

## Conception (PR #5, fusionnée le 2 décembre 2026, 122e211), 2026-12-02

### Ajouté

- Conception de la phase 1, documents seulement, aucune fonctionnalité nouvelle : architecture actuelle et cible (`docs/ARCHITECTURE.md`, réécrit), choix technologiques (`docs/TECH_STACK.md`), contrat de données et schémas 0.4 à 0.6 prévus (`docs/DATA_CONTRACT.md`), interface des fournisseurs d'IA et routeur (`docs/AI_PROVIDER_INTERFACE.md`), évaluation des sources pour la collecte automatique (`docs/DATA_SOURCES.md`), maîtrise des coûts (`docs/COST_CONTROL.md`), exploitation (`docs/OPERATIONS.md`), méthodologie d'apprentissage (`docs/LEARNING_METHODOLOGY.md`), feuille de route par phases (`docs/DEVELOPMENT_ROADMAP.md`) et ce journal.
- Audit du 2 décembre : stabilisation de la PR #4 (`docs/AUDIT.md`, §8).

## 0.3 : intelligence de marché (PR #4, fusionnée le 2 décembre 2026, 596dddb), 2026-12-01 au 2026-12-02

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

## 0.2 : veille visuelle (PR #3, fusionnée le 2 décembre 2026, a95090a), 2026-12-01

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

## 0.1 : moteur initial, 2026-11-16 au 2026-11-30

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
