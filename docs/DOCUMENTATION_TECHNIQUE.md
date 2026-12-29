# Documentation technique

Ce document décrit le code tel qu'il est : paquet `src/market_intelligence`, outil `tools/new_research_workspace.py` et tests. Ce qu'il ne répète pas :

| Sujet | Document |
|---|---|
| étapes, issues, catégories, modes | [ARCHITECTURE.md](ARCHITECTURE.md) |
| magasin brut, bundle, normalisation, contenu des schémas 0.4 à 0.6 | [DATA_CONTRACT.md](DATA_CONTRACT.md) |
| formules du bloc `quant` | [METHODE_QUANT.md](METHODE_QUANT.md) |
| ordres de la session, contrôle de preuve | [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) |
| méthode d'analyse | [METHODOLOGIE_ANALYSE.md](METHODOLOGIE_ANALYSE.md) |

[ARCHITECTURE_CIBLE.md](ARCHITECTURE_CIBLE.md) est le document de conception du schéma 0.3, gardé comme historique. Quand le code s'en écarte, l'écart est signalé ici (« État actuel »).

## 1. Principes d'implémentation

- **Dépendances** : [TECH_STACK.md](TECH_STACK.md). Python 3.11 minimum (`tomllib`). Le moteur n'importe ni pandas ni numpy.
- **Réseau** : seuls `collect/fetch.py`, `yahoo/client.py` (par yfinance), `yahoo/wikipedia.py` et les deux adaptateurs d'API (éteints) ouvrent une connexion. Valider, calculer et rendre un snapshot n'en ouvre aucune. Aucune clé, aucun courtier, aucun ordre.
- **Fonctions pures** partout, sauf aux bords :
  - `run.py` et `runstate.py` : dossier de l'édition, état, verrou, livraison ;
  - `collect/run.py`, `collect/store.py` et `yahoo/` : collecte et magasin brut ;
  - `ai/providers/` et `ai/journal.py` : ordres, réponses, journal des appels ;
  - `cli.py` lit le snapshot et écrit les rapports ;
  - `history.py`, `history_series.py` et `learning.py` lisent et écrivent l'historique et le registre ;
  - `pdf.py` écrit le PDF ; `fonts.py` cherche les polices du système ;
  - `config.py` lit les deux fichiers de configuration.
- **Erreurs** : un problème bloquant lève `ValueError` avec un message en français ; la génération s'arrête. Un problème de qualité est un **avertissement** (chaîne de caractères) : il est repris dans `report["quality_warnings"]`, puis dans la rubrique « Contrôles automatiques » du rapport.
- **Langues** : textes affichés en français (espaces insécables et signe moins typographique via `fmt.py`), identifiants en anglais.

## 2. Les deux voies

**Voie quotidienne.** `market_intelligence.run` : neuf étapes, de la collecte à l'enregistrement ([ARCHITECTURE.md](ARCHITECTURE.md) §3). Elle produit elle-même un snapshot 0.6, puis passe par les mêmes validation, analyse, génération et évaluation que l'ancienne voie.

**Ancienne voie.** Un snapshot déjà rempli, par `market-intelligence` :

```
COLLECTE (assistant, pages lues)   research/D/snapshot.json + research_log.md   (hors git)
   │   gabarit : tools/new_research_workspace.py
   ▼
VALIDATION                         engine.validate → schema_v2 → schema_v3 → schema_v4 → schema_v6
   │                               (provenance + contrôles des modules)
   ▼
ANALYSE                            engine.build_report : provenance et bloc analytics
   │                               (provenance, crossasset, macro, scenarios, sectors, technicals, portfolio_intel)
   ▼
GÉNÉRATION                         view.build_view → markdown.render_markdown, pdf.render_pdf
   │                               reports/D/market_intelligence.{json,md,pdf}
   ▼
ÉVALUATION                         history (history/*.csv), learning (ledger/*.jsonl)   (hors git)
```

| Étage | Entrée | Sortie | Modules |
|---|---|---|---|
| Collecte manuelle | pages web publiques, lues par l'assistant | snapshot JSON, journal de recherche | aucun ; `tools/new_research_workspace.py` crée les gabarits |
| Validation | snapshot | avertissements, ou `ValueError` | `engine.py`, `schema_v2.py`, `schema_v3.py`, `schema_v4.py`, `schema_v6.py`, `provenance.py`, contrôles de `macro.py`, `crossasset.py`, `scenarios.py`, `sectors.py`, `learning.py`, `portfolio_intel.py` |
| Analyse | snapshot validé, historique et bloc du registre | rapport (dict) avec `provenance` et `analytics` | `engine.py`, `provenance.py`, `crossasset.py`, `macro.py`, `scenarios.py`, `sectors.py`, `technicals.py`, `portfolio_intel.py` |
| Génération | rapport | modèle de présentation, Markdown, PDF | `view*.py`, `markdown*.py`, `pdf*.py`, `fmt.py`, `fonts.py` |
| Évaluation | rapport d'une édition réelle (0.3 et suivantes) | lignes d'historique, anticipations, résolutions, scores | `history.py`, `history_series.py`, `learning.py` |

### Déroulé d'une exécution de `market-intelligence`

1. Lecture du snapshot (JSON illisible : statut 1).
2. Refus d'une édition fictive (`synthetic: true`) sans `--allow-synthetic` : statut 2.
3. Chargement de la configuration (`config.load_config`, `--config` ou `MI_CONFIG`).
4. Édition 0.3 et suivantes : lecture de l'historique des instruments de l'édition (si le dossier existe) et calcul du bloc du registre (`learning.block`) **à l'heure d'arrêt de l'édition** : anticipations échues, scores, hypothèses (si le dossier du registre existe).
5. `engine.build_report` : validation, puis provenance et bloc `analytics`. Fonction pure : aucune lecture de fichier.
6. Pose de `generated_at` (heure de Paris, à la seconde) et de `code_version` (`market_intelligence.__version__`).
7. Écriture de `market_intelligence.json`, puis `.md`, puis `.pdf`.
8. Édition réelle (`synthetic: false`) au schéma 0.3 ou suivant, qui n'est pas en échec, sans `--no-record` : ajout à l'historique (`history.append_from_report`), puis au registre (`learning.record`, `learning.record_resolutions`).

Une édition invalide n'écrit rien. Les rapports sont écrits avant l'enregistrement : si l'enregistrement échoue (par exemple une résolution qui vise une anticipation absente du registre), la CLI sort en statut 1 alors que les rapports existent déjà, et une partie de l'historique a pu être ajoutée. Une nouvelle exécution reste idempotente.

## 3. Modules et API publiques

Les signatures ci-dessous sont celles du code. Les fonctions dont le nom commence par `_` sont internes.

### 3.1 Transverse

| Module | Rôle | API publique |
|---|---|---|
| `__init__.py` | version du paquet | `__version__` (« 0.1.0 », reprise dans `code_version`) |
| `__main__.py` | `python -m market_intelligence` | appelle `cli.main` |
| `config.py` + `default_config.toml` | chargement et fusion de la configuration | `config.load_config(path=None)`, `config.get_config()` (copie en cache, en lecture seule), `config.reset_cache()`, `config.deep_merge(base, override)`, `config.instrument_spec(code, cfg)` ; constantes `config.ENV_VAR` (« MI_CONFIG »), `config.DEFAULT_NAME` |
| `fmt.py` | nombres, dates et statuts en français ; table des 12 instruments | `fmt.number(x, decimals, sign=False)`, `fmt.change_text(value, unit)`, `fmt.direction(value, threshold)`, `fmt.typo(text)`, `fmt.to_paris(iso)`, `fmt.edition_day(asof)`, `fmt.hour_text(dt)`, `fmt.status_text(status, asof)` ; `fmt.INSTRUMENTS`, `fmt.WEATHER_GROUPS`, `fmt.PARIS`, `fmt.NB`, `fmt.MINUS` |

`config.instrument_spec` rend, pour un code connu, `code`, `label`, `decimals`, `unit`, `change_unit`, `threshold`, `asset_class`, `kind`, `id`, `freshness_hours` et `group` ; `None` pour un code inconnu. Les 12 instruments du tableau fusionnent `fmt.INSTRUMENTS` et `[instruments.core]` ; les autres viennent de `[instruments.extended]`.

### 3.2 Validation

| Module | Rôle | API publique |
|---|---|---|
| `engine.py` | règles 0.1, routage des versions, rapport | `engine.validate(data, cfg=None, stage="full")` → avertissements (`stage="data"` : données seules, étape ④) ; `engine.at_least(version, minimum)` ; `engine.parse_time(value)` (ISO 8601 avec fuseau obligatoire) ; constantes `engine.MARKETS`, `engine.STATES`, `engine.KINDS`, `engine.SCHEMA_VERSIONS`, `engine.V03_KEYS`, `engine.ANALYTICS_KEYS`, `engine.DATA_ANALYTICS_KEYS`, `engine.REPORT_KEYS` |
| `schema_v2.py` | règles 0.2 : page 1, variations numériques, « un chiffre, une seule place » | `schema_v2.validate_v2(data, sources, cutoff, relaxed=frozenset())`, `schema_v2.find_advice(text)` (garde anti-recommandation commune) ; `schema_v2.SOURCE_KINDS` |
| `schema_v4.py` | règles 0.4 et 0.5 (§4.16) : production, mode dégradé, documents, collecteurs, communiqués, catégories, extraction | contrôles : `schema_v4.check_structure(data, cfg=None, stage="full")`, `schema_v4.validate_v4(data, sources, cutoff, cfg=None, stage="full")` ; écriture par la chaîne : `schema_v4.mark_missing(snapshot, block, reason, items=None)`, `schema_v4.finalize_mode(snapshot)`, `schema_v4.settle_categories(snapshot, cfg=None)` ; décision : `schema_v4.decide_category(item, sources, cfg=None)` ; constantes `schema_v4.WRITTEN_BLOCKS`, `schema_v4.DATA_BLOCKS`, `schema_v4.REASONS`, `schema_v4.CATEGORIES`, `schema_v4.STAGES` |
| `schema_v6.py` | règles 0.6 (§4.17) : bloc calculé `quant`, aucun identifiant interne dans la prose | `schema_v6.validate_v6(data, sources, cutoff, stage="full")`, `schema_v6.check_quant(data, sources, cutoff)` ; lecture : `schema_v6.rows(quant, name)`, `schema_v6.note(quant, name)`, `schema_v6.source_ids(quant, name)` ; `schema_v6.prose_ids(sources)` |
| `schema_v3.py` | orchestration des règles 0.3 | `schema_v3.validate_v3(data, sources, cutoff, cfg=None, citing=None)` ; `schema_v3.MODULE_CHECKS` (liste ordonnée de couples bloc, contrôle) ; `schema_v3.RISK_TEXTS`, `schema_v3.EVENT_TEXTS` |
| `provenance.py` | origines, indépendance, vérification, confiance, point-in-time | contrôles : `provenance.check_edition(edition, cutoff)`, `provenance.check_sources(data, cutoff, cfg)`, `provenance.check_collection_log(edition)`, `provenance.check_observation(item, spec, sources, cutoff, cfg, where)`, `provenance.check_point_in_time(data, sources, cutoff)` ; calculs : `provenance.origin_of(source, cfg)`, `provenance.independent_origins(source_ids, sources, cfg)`, `provenance.evidence_origins(item, sources, cfg, unit=None)`, `provenance.agrees(a, b, unit, cfg)`, `provenance.change_agrees(a, b, unit, cfg)`, `provenance.confidence(item, sources, cfg)`, `provenance.data_class(item, sources)`, `provenance.describe(item, sources, cfg)`, `provenance.time_alignment(items)`, `provenance.value_in_extract(value, extract)`, `provenance.organisation(source)` |

Chaque contrôle de `schema_v3.MODULE_CHECKS` a la signature `(data, sources, cutoff, cfg)` et lève `ValueError` ou rend des avertissements. Ordre : `releases` (`macro.check_releases`), `cross_asset` (`crossasset.check_readings`), `scenarios` (adaptateur transitoire, voir §4.11), `sectors` (adaptateur de `sectors.check_sectors`), `opportunities` (`sectors.check_opportunities`), `resolutions` (`learning.check_resolutions`), `portfolio` (`portfolio_intel.check_portfolio`).

### 3.3 Analyse

| Module | Rôle | API publique |
|---|---|---|
| `macro.py` | publications, surprises | `macro.check_releases(data, sources, cutoff, cfg)`, `macro.surprise(release)`, `macro.change_vs_previous(release)`, `macro.release_rows(releases)` ; `macro.CALCULATED` |
| `crossasset.py` | marchés étendus, écarts, régime, co-mouvements, lectures | `crossasset.check_markets_ext(data, sources, cutoff, cfg)`, `crossasset.check_readings(data, sources, cutoff=None, cfg=None)`, `crossasset.all_markets(report)`, `crossasset.coverage(data, cfg)`, `crossasset.signs(markets_by_code, cfg)`, `crossasset.derived(markets_by_code, cfg)`, `crossasset.regime(markets_by_code, cfg, strict=False)`, `crossasset.comovements(markets_by_code, cfg, history=None, cutoff=None, strict=False)`, `crossasset.correlation(xs, ys)` ; `crossasset.REGIME_NOTE`, `crossasset.COMOVEMENT_NOTE`, `crossasset.READING_KINDS` |
| `scenarios.py` | trois trajectoires, probabilités | `scenarios.check_scenarios(data, sources, cutoff, cfg)`, `scenarios.scenario_view(risk, schema_version)`, `scenarios.most_likely(risk, schema_version)` ; `scenarios.KEYS`, `scenarios.LABELS`, `scenarios.MIN_RATIONALE`, `scenarios.NO_PROBABILITY_NOTE`, `scenarios.LEGACY_NOTE` |
| `sectors.py` | secteurs, hypothèses de marché | `sectors.check_sectors(data, sources, cfg)`, `sectors.check_opportunities(data, sources, cutoff, cfg)`, `sectors.sectors_view(data)`, `sectors.opportunities_view(data, cfg=None)` ; `sectors.OPPORTUNITY_LABEL`, `sectors.NO_RECOMMENDATION`, `sectors.NATURES`, `sectors.MOVES` |
| `technicals.py` | indicateurs en fonctions pures (dernier point, sans regarder le futur) | `technicals.sma(xs, n)`, `technicals.ema(xs, n)`, `technicals.rsi(xs, n=14)` (Wilder), `technicals.macd(xs, fast=12, slow=26, signal=9)`, `technicals.atr(highs, lows, closes, n=14)`, `technicals.hist_vol(xs, n=20, kind='price', unit=None)`, `technicals.momentum(xs, n=20, kind='price', unit=None)`, `technicals.relative_strength(a, b, n=20)`, `technicals.support_resistance(xs, window=20)`, `technicals.drawdown(xs)`, `technicals.technical_summary(rows, kind, cfg, until=None)` ; `technicals.KINDS`, `technicals.MAX_GAP_DAYS`, `technicals.MAX_MEDIAN_GAP_DAYS` |
| `portfolio_intel.py` | relevé fourni, conversions, expositions | `portfolio_intel.check_portfolio(data, sources, cutoff, cfg)`, `portfolio_intel.check_portfolio_v3(data, cutoff, cfg=None)`, `portfolio_intel.convert(amount, currency, base, fx_rates)`, `portfolio_intel.exposures(portfolio, fx_rates, *, cutoff=None, sources=None, cfg=None)`, `portfolio_intel.scenario_links(portfolio, risks)` ; `portfolio_intel.REGISTERS` |
| `engine.py` | assemblage du rapport | `engine.build_report(data, cfg=None, history=None, ledger=None)` (rapport final), `engine.data_report(snapshot, cfg=None, history=None, ledger=None)` (étape ⑤ : données seules, mêmes fonctions), `engine.portfolio_analysis(p)` |

Contenu des calculs :
- `crossasset.derived` : chaque écart `[[derived]]` dont les deux valeurs existent ; deux rendements en % donnent des points de base ; `gap_hours` et `aligned` (tolérance `[time] alignment_tolerance_hours`).
- `crossasset.regime` : première règle `[[regime.rules]]` vérifiée sur les signes affichés (seuil de chaque instrument), « Indéterminé » sous `[regime] min_inputs` entrées connues, sinon `default_label`. `strict` (0.4 et suivantes) : une règle qui cite un instrument non collecté, ou sans variation, ne peut pas être lue ; sauf si une règle précédente est vérifiée, le régime est « Indéterminé », et `rule` nomme les instruments manquants. En 0.3, rien ne change.
- `crossasset.comovements` (`strict` : « indéterminé » dès qu'un instrument attendu n'est pas collecté ou n'a pas de variation) : pour chaque `[[comovements]]`, `match` (oui, partiel, non, indéterminé), `concomitance` (écart d'heures des instruments qui ont bougé) et `statistics` : corrélation des variations quotidiennes de chaque instrument avec le premier listé, sur l'historique connu au cutoff et depuis la dernière rupture, publiée seulement à partir de `[history.min_points] correlation` intervalles communs.
- `macro.surprise` et `macro.change_vs_previous` : différences calculées sur les valeurs arrondies à `decimals` (arrondi au plus proche, moitié vers le haut), pour que l'écart affiché corresponde aux chiffres affichés.
- `provenance.confidence` : élevée (source officielle à l'heure exacte ou conventionnelle, ou deux origines indépendantes concordantes), faible (estimée, non vérifiée, contradictoire, lue en résumé, ou agrégateur seul à l'heure estimée), moyenne sinon ; avec ses raisons.

### 3.4 Génération

| Module | Rôle | API publique |
|---|---|---|
| `view.py` | modèle de présentation commun au texte et au PDF | `view.build_view(report, cfg=None)` ; `view.PART_TITLES`, `view.PART_BLOCKS`, `view.TILE_ROWS`, `view.ASSET_CLASSES`, `view.MISSING_SCENARIOS`, `view.NO_LEDGER`, `view.NO_TECHNICALS`, `view.NO_OPPORTUNITY` |
| `view_production.py` | ce que 0.4 et 0.5 ajoutent au modèle : bandeau dégradé, causes, communiqués, catégories, production, échec | `view_production.degraded(report)`, `view_production.missing_lines(report, cfg)`, `view_production.headlines(report, sources, numbers, cfg)`, `view_production.production_lines(report)`, `view_production.failure(report, cfg)` ; libellés `BLOCK_LABELS`, `REASON_TEXTS`, `REASON_SHORT`, `CATEGORY_LABELS` |
| `view_final.py` | édition finale (0.6) : blocs courts, textes nettoyés, annexes compactes | `view_final.clean(report)`, `view_final.overlay(view, report, ctx, links, words)`, `view_final.arrange(view)` ; `view_final.PART_BLOCKS`, `view_final.MAX_SECTORS`, `view_final.SCENARIO_HEADS` |
| `view_quant.py` | modèle d'affichage du bloc `quant`, en fonctions pures | `view_quant.markets_table`, `sessions` (dernière séance achevée), `curves`, `rotation`, `styles`, `breadth`, `movers`, `ideas`, `volatility`, `correlations`, `technicals`, `earnings` ; `view_quant.HEAT` (seuils de teinte) |
| `markdown.py` | version texte en six parties | `markdown.render_markdown(report, cfg=None)` ; `markdown.RENDER` (bloc → fonction de rendu) |
| `markdown_final.py` | texte de l'édition finale (0.6), mêmes blocs et même ordre que le PDF | `markdown_final.RENDER_FINAL` (complète `markdown.RENDER`) |
| `pdf.py` | PDF A4 en six parties | `pdf.render_pdf(report, output, fonts=None, cfg=None)` → `{pages, sections}` (première page de chaque partie), `pdf.dashboard_overflows(layout)` ; `pdf.SECTIONS` (titres des parties), `pdf.RENDER` (bloc → méthode de rendu) |
| `pdf_production.py` | blocs PDF de 0.4 et 0.5 (mixin de `pdf._Builder`) | `pdf_production.ProductionBlocks` |
| `pdf_final.py`, `pdf_quant.py` | PDF de l'édition finale (0.6) : mise en page et blocs écrits ; blocs calculés de la partie 3 | `pdf_final.FinalBuilder`, `pdf_final.fitted(view, fonts, part_break)`, `pdf_final.fit_dashboard(view, fonts)` ; `pdf_final.SCALES`, `pdf_final.PAGES`, `pdf_final.MIN_FILL` |
| `pdf_charts.py` | graphiques vectoriels : mini-courbes, courbes de taux, matrice de corrélations, barre hausses / baisses | `draw_sparkline`, `Sparkline`, `CurvePanel`, `Heatmap`, `SplitBar` |
| `pdf_base.py` | palette et ajustement des textes | `fit_text`, `heat_color(step)`, `mix(color, amount)` |
| `pdf_widgets.py` | éléments vectoriels du PDF | tuiles avec pastille de confiance, pastilles de la météo, barres, frise (`Tiles`, `Chips`, `Bars`, `Timeline`) |
| `fonts.py` | polices : Segoe UI (Windows), DejaVu Sans (Linux, CI), sinon Helvetica | `fonts.register_fonts(candidates=None)`, `fonts.safe_text(text, fonts)` |

`view.build_view` rend chaque bloc sous sa clé et `parts` : la liste des six parties `{number, title, blocks}`, où `blocks` ne contient que les blocs qui ont des données. Un bloc indisponible est omis sans titre vide. Le texte et le PDF parcourent tous deux `parts`, pour toutes les versions du snapshot.

PDF : la partie 1 occupe la page 1 (bandeau avec données arrêtées, fenêtre de collecte et heure de génération ; mise en page plus dense si nécessaire) ; `pdf.dashboard_overflows` signale un débordement et la CLI avertit. Les parties 2 à 6 commencent sur une nouvelle page s'il reste moins de `[report] part_break_min_space_mm`. Les barres ne portent aucun chiffre ; un niveau de marché n'est imprimé qu'une fois (tuiles pour les 12, tableau étendu pour `markets_ext`).

**Éditions dégradées (0.4).** Bandeau « ÉDITION DÉGRADÉE » en page 1 (et rappel en tête des pages suivantes), une ligne qui nomme les blocs absents, liste complète par cause en tête de « Limites des données ». Une tuile non collectée écrit « Non collecté » et sa cause courte. Aucun titre vide : un bloc absent disparaît ; la partie 2 suit la partie 1 sans saut de page forcé ; les instruments non collectés, les co-mouvements illisibles et les bases de comparaison communes sont dits une seule fois. `pdf.render_pdf` mesure aussi `overflow` (la partie 1 d'une édition dégradée tient-elle en page 1).

**Édition en échec (0.4).** Une seule page : étape et cause de l'échec, autres étapes, blocs absents, sources en échec. Aucun tableau de marché.

**Catégories (0.5).** Pastille colorée et mot (« Établi », « Attribué », « Non réalisé ») devant l'élément ; la légende est écrite une fois. L'édition finale (0.6) ajoute « Lecture attribuée » et « Données » (fait qui ne repose que sur des cours et des calculs). Un élément `rumour` n'est jamais rendu, ni repris dans le JSON du rapport.

La CLI transmet la configuration chargée (`--config`, sinon `MI_CONFIG`, sinon celle livrée) à la validation, à l'analyse et aux deux rendus (`render_markdown(report, cfg=…)`, `render_pdf(report, sortie, cfg=…)`). Appelés sans `cfg`, les rendus lisent `config.get_config()`.

Mise en page : les 12 tuiles forment trois lignes de quatre (Actions ; Taux ; Change et matières premières). Le bandeau donne une ligne entière à l'horodatage, qui n'est jamais abrégé. La colonne « variation » des valeurs à suivre s'élargit à son plus long mot insécable. Les tests de mise en page tournent avec la police du système et avec Vera Sans (livrée avec ReportLab, mêmes chasses latines que DejaVu Sans, la police de Linux) : un texte qui ne tiendrait que sous Windows échoue aussi en local.

### 3.5 Évaluation et commandes

| Module | Rôle | API publique |
|---|---|---|
| `history.py` | historique local, import CSV, ruptures | `history.load(code, directory)`, `history.append_from_report(report, directory, allow_synthetic=False)`, `history.import_csv(code, path, directory, origin='user_csv', unit=None)`, `history.since_break(rows)`, `history.until(rows, day)`, `history.file_for(code, directory)`, `history.directory_from(cfg, override=None)`, `history.main(argv=None)` ; `history.COLUMNS`, `history.ORIGINS`, `history.BREAK_FIELDS`, `history.STORED_STATUSES` |
| `learning.py` | registre, résolutions, scores, rendement hypothétique | `learning.forecast_id(day_iso, risk_index, key)`, `learning.hypothesis_id(day_iso, index)`, `learning.group_of(fid)`, `learning.forecasts_from_report(report)`, `learning.hypotheses_from_report(report)`, `learning.record(report, directory, allow_synthetic=False)`, `learning.check_resolutions(data, sources, cutoff, cfg=None)`, `learning.record_resolutions(report, directory, allow_synthetic=False)`, `learning.due(directory, day, asof=None)`, `learning.score(directory, cfg, asof=None)`, `learning.evaluate_hypotheses(directory, history_directory, cfg, day, loader=None, asof=None)`, `learning.block(directory, history_directory, cfg, asof)` (bloc d'une édition, à son heure d'arrêt), `learning.main(argv=None)` ; `learning.OUTCOMES`, `learning.FORECASTS`, `learning.HYPOTHESES`, `learning.RESOLUTIONS` |
| `history_series.py` | une série par instrument, type de donnée et échéance, à côté des fichiers simples | `history_series.name`, `keys`, `load`, `load_all`, `load_codes`, `latest`, `load_edition`, `append`, `append_edition` |
| `cli.py` | ligne de commande de l'ancienne voie | `cli.main(argv=None)` |
| `run.py` | commande d'une édition : neuf étapes, livraison, diagnostic | `run.run_edition(day, cutoff, cfg, folders, env, *, now, force=False, use_ai=True, wait=True, fetcher=None, extra=None)`, `run.folders_from(cfg, root, env)`, `run.edition_asof(day, cutoff)`, `run.extra_collectors(cfg)`, `run.main(argv=None)` |
| `runstate.py` | état d'une exécution, dossiers `run-NN`, verrou tenu par le système | `runstate.RunState`, `runstate.open_run(edition_dir, edition, now, force=False)`, `runstate.EditionLock`, `runstate.EditionLocked`, `runstate.sha256_file`, `runstate.write_json`, `runstate.read_json` |

### 3.6 Outil de gabarit (`tools/new_research_workspace.py`)

Hors paquet, bibliothèque standard seulement : `build_snapshot(report_date, budget_pages=60)`, `build_log(report_date)`, `create_workspace(report_date, out, force=False, budget_pages=60, now=None)`, `main(argv=None)`.
- Le snapshot créé est un squelette 0.3, `synthetic: true` : les 12 marchés avec tous leurs champs à `null`, trois risques avec les trois scénarios vides, `opportunities.status` à `null` (choix explicite obligatoire). Les listes à longueur variable (sources, `markets_ext`, `releases`, lectures, secteurs, résolutions, `fx_rates`) restent vides : leurs champs sont décrits par les tableaux du journal.
- Le journal `research_log.md` reprend les colonnes du schéma 0.3 et liste l'univers étendu lu dans `default_config.toml`.
- Refus d'écraser si `snapshot.json` ou `research_log.md` existe ; `--force` garde d'abord une copie datée `<nom>.<AAAAMMJJ-HHMMSS>[-n].bak`.

### 3.7 Collecte (`collect/`, `yahoo/`, `series.py`)

| Module | Rôle |
|---|---|
| `collect/fetch.py` | sortie réseau : `fetch(url, *, allowed_hosts, …)`, HTTPS et hôtes déclarés seulement |
| `collect/store.py` | magasin brut : `RawStore` ; lecture bornée des archives ZIP |
| `collect/bundle.py` | contrôles d'un bundle : `validate_bundle`, `save_bundle`, `load_bundle` |
| `collect/run.py` | `collect(edition_date, asof, cfg, store, *, now, fetcher, extra_collectors)` |
| `collect/base.py` | types communs (`Request`, `Item`, `Parsed`) |
| `ust.py`, `ecb_fx.py`, `bundesbank.py`, `boe.py`, `mof_jgb.py`, `rss.py`, `ical.py`, `eurostat.py` | un format par module : `requests(settings, asof)` et `parse(body, settings, …)`. Les instances sont dans `[collect.collectors]` |
| `yahoo/collect.py` | `collect_yahoo(ctx)` : collecteur supplémentaire ([YAHOO_FINANCE.md](YAHOO_FINANCE.md)) |
| `yahoo/client.py` | seule importation de yfinance : appels bornés, reprises, budget de temps |
| `yahoo/markets.py`, `contracts.py`, `fx.py`, `sessions.py`, `guards.py`, `specs.py` | instruments, échéances exactes, journées de change, séances connues à l'arrêt, garde-fous |
| `yahoo/panels.py`, `constituents.py`, `wikipedia.py` | membres des indices : cours, listes, mise à jour des listes |
| `yahoo/agenda.py`, `news.py`, `documents.py` | agenda économique et résultats, titres de presse, documents CSV archivés |
| `series.py` | relit les séries archivées : `load_ohlcv`, `load_panel`, `closed_at` |

### 3.8 Normalisation (`normalize*.py`, `curves.py`, `horizons.py`)

| Module | Rôle |
|---|---|
| `normalize.py` | `normalize(bundle, cfg, history=None, *, store, previous_bundles, period_start, now)` : données du snapshot |
| `normalize_base.py` | contexte, documents cités, retards, `edition_config` |
| `normalize_select.py` | quelle observation retenir : échéance, heure, priorité, péremption |
| `normalize_market.py` | un instrument : valeur, statut, variations, vérification, cause d'absence |
| `normalize_series.py` | séries archivées ; `seed_history` alimente l'historique |
| `normalize_blocks.py` | statistiques officielles, communiqués, bande du matin |
| `normalize_calendar.py` | rendez-vous et publications chiffrées, consensus archivé |
| `curves.py`, `horizons.py` | pentes et écarts ; références et bornes des horizons, reprises par `quant/` |

### 3.9 Moteur quantitatif (`quant/`)

`quant.compute(bundle, snapshot, cfg, …)` rend le bloc et ses sources. `quant.build` les ajoute au snapshot. Un module par sous-bloc : `horizon_rows` (horizons et courbes miniatures), `curve_points`, `relative` (rotation et styles), `panels` et `breadth`, `movers`, `ideas` (docs/TRADING_IDEAS.md), `volatility`, `correlations`, `technical_rows`, `earnings`. `inputs` ouvre les séries connues à l'arrêt, `jumps` écarte les sauts suspects, `members` nomme les sociétés.

### 3.10 Couche IA (`ai/`)

| Module | Rôle |
|---|---|
| `edition.py` | les deux étapes : `extract(snapshot, bundle, store, engine, cfg, report=None)`, `write(snapshot, report, facts, engine, cfg)` |
| `engine.py`, `router.py`, `providers/` | moteur d'une édition, choix du fournisseur, adaptateurs (`session`, `replay`, `anthropic_sdk`, `openai_compat`) |
| `taskdefs.py`, `tasks/` | consignes et schémas versionnés |
| `dossier.py`, `entries.py`, `quantview.py`, `researchview.py` | ce que la session reçoit |
| `research.py`, `facts.py`, `grounding.py`, `categories.py`, `extraction.py` | contrôle des faits, des extraits, des chiffres et des catégories |
| `blocks*.py`, `prose.py`, `writing.py`, `finalcheck.py` | contrôle des blocs écrits, élément par élément, puis essai du contrôle final |
| `outputs.py`, `check_answer.py` | forme d'une réponse |
| `journal.py`, `budget.py`, `costs.py`, `quality.py` | journal, plafonds, prix, résultats d'évaluation |
| `connect.py` | choix de l'IA par une commande : essai, limites, prix, plafonds, `control/ai.json` ; `with_choice(cfg, root)` l'applique |
| `leads.py` | pistes : titres datés du bundle et recherche par nom ; sites laissés de côté |
| `agent.py`, `pages.py` | recherche par un modèle sans navigateur ; ouverture des pages (robots.txt, paywall, texte de l'article) |
| `ask.py` | réponse à une question d'AlphaLab par le modèle branché |
| `documents.py` | documents archivés proposés aux tâches d'extraction, groupes de pages à lire (API) |
| `types.py` | types et erreurs |

## 4. Schéma, champ par champ

Légende : **B** = bloquant (`ValueError`), **A** = avertissement, **-** = facultatif sans contrôle, **P** = règle du prompt, non contrôlée par le code.

### 4.1 Versions et routage

| Règle | Type |
|---|---|
| `schema_version` ∈ « 0.1 » à « 0.6 » ; absent = 0.1. Chaque version est un sur-ensemble de la précédente (`engine.at_least`) | B |
| Bloc 0.2 (`diagnostic`, `key_event`, `watchlist`, `morning`, `agenda`, `cross_signal`, variations numériques) sans `schema_version` | B |
| Bloc 0.3 (`markets_ext`, `releases`, `sectors`, `opportunities`, `cross_asset`, `resolutions`, `fx_rates`) ou `risks[].scenarios` hors 0.3 | B |
| Blocs 0.5 (`edition.production.ai`, `extraction`, `category`) en 0.4 | B |
| Bloc 0.6 (`quant`) en 0.4 ou 0.5 | B |
| À partir de 0.4, `engine.config_for(version, cfg)` ajoute les instruments de `[instruments.extended_v4]` ; 0.1 à 0.3 ne les connaissent pas | - |
| Les règles d'une version s'appliquent à cette version et aux suivantes | - |
| `stage="data"` : réservé à 0.3 et suivantes ; les blocs écrits (`schema_v4.WRITTEN_BLOCKS`) sont ignorés | B |

Rétrocompatibilité : une édition 0.1 ou 0.2 se valide et se rend toujours ; `analytics` vaut `None` et `provenance` `{}` avant 0.3.

### 4.2 Racine

Clés obligatoires (B) : `edition`, `synthetic` (booléen), `sources`, `summary`, `markets`, `macro`, `risks`, `events`, `portfolio`. Clés 0.2 : `diagnostic`, `key_event`, `watchlist`, `morning`, `agenda`, `cross_signal`. Clés 0.3 : `markets_ext`, `releases`, `cross_asset`, `sectors`, `opportunities`, `resolutions`, `fx_rates`. Le snapshot ne contient jamais `generated_at` ni `code_version`.

### 4.3 `edition`

| Champ | Règle | Type |
|---|---|---|
| `asof` | cutoff des données, ISO 8601 avec fuseau | B |
| `timezone` | « Europe/Paris » | B |
| `period_start`, `produced_at` | ISO 8601 avec fuseau s'ils sont présents | B |
| `previous_edition` | `false` quand aucune édition antérieure n'est sortie (édition automatique) : l'en-tête écrit « depuis le … » | - |
| `collection.started_at`, `collection.ended_at` | obligatoires en 0.3 ; `started_at` ≤ `ended_at` ≤ `produced_at` | B |
| `collection.ended_at` après le cutoff | « recherche terminée après le cutoff » (normal, mais affiché ; édition manuelle seulement) | A |
| `collection.pages_opened`, `collection.budget_pages` | entiers positifs ou nuls | B |
| `pages_opened` > `budget_pages` | « budget de recherche dépassé » | A |
| `collection.log[]` | liste ; chaque entrée : `url` HTTPS, `at` ISO avec fuseau, `status` ∈ `ok`, `failed`, `paywall`, `not_found`, `stale`, `summary_only`, `blocked` ; `note` sans recommandation | B |

### 4.4 `sources[]`

| Champ | Règle | Type |
|---|---|---|
| `id` | unique | B |
| `url` | HTTPS avec hôte | B |
| `kind` | `official`, `press`, `aggregator`, `calendar` ou `estimate` (obligatoire en 0.3) | B |
| `read_mode` | `verbatim`, `browser` ou `summary` | B |
| `retrieved_at` | obligatoire, ISO avec fuseau ; antérieur à `published_at` (au jour près si la précision est `date`) | B |
| `published_precision` | `exact`, `date` ou `unknown` ; défaut : `exact` si `published_at` existe, sinon `unknown` | B |
| `published_at` | obligatoire sauf précision `unknown` ; avec la précision `date`, « AAAA-MM-JJ » seul est accepté et comparé au cutoff et à `retrieved_at` par jour calendaire (Europe/Paris) | B |
| `origin` | non vide s'il est présent ; sinon titre « Organisme - titre » obligatoire ; une origine déclarée qui contredit l'agence nommée par le titre | B |
| `title` | sert à déduire l'organisme et l'agence | - |

**Origine et indépendance** (`provenance.origin_of`, `provenance.independent_origins`). L'origine est `origin` (ramené à son nom canonique par `[sources] origin_patterns`), sinon l'agence reconnue dans le titre, sinon l'organisme écrit avant « - », sinon l'hôte de l'URL. Deux sources ont la même origine si leurs noms coïncident, ou si elles partagent un hôte et que l'une n'a pas d'origine établie (déclarée ou reconnue par un motif). Les groupes liés fusionnent : le compte ne dépend pas de l'ordre.

### 4.5 `markets[]` (12 instruments) et `markets_ext[]`

Règles 0.1 et 0.2 (`markets`) :

| Champ | Règle | Type |
|---|---|---|
| `instrument` | les 12 codes de `engine.MARKETS`, chacun une fois | B |
| `status` | `close`, `intraday`, `fixing`, `reference`, `delayed` ou `unavailable` | B |
| `value` | nombre ; `null` seulement avec `unavailable` et `change` nul | B |
| `source_id`, `asof` | source connue, heure ISO avant le cutoff | B |
| `delay_minutes` | absent avec `delayed` | A |
| `change_value`, `change_unit` | clé présente (0.2) ; nombre dans l'unité de l'instrument (% ou pb) ; `null` exige `comparison_basis` | B |
| `change_abs`, `change_abs_unit` | nombre, unité `pts`, `USD` ou vide ; signe contraire à `change_value` | B / A |
| Variation inhabituelle ou minuscule | probable erreur d'unité | A |
| Âge > 72 h | en 0.1 et 0.2 seulement (en 0.3 : fraîcheur par instrument) | A |

Règles 0.3 (`provenance.check_observation`), pour chaque valeur non nulle de `markets` et de `markets_ext` :

| Champ | Règle | Type |
|---|---|---|
| `data_type` | `close`, `settlement`, `fixing`, `reference_rate`, `yield_curve`, `bond_yield`, `spot`, `future_last`, `intraday`, `estimate` | B |
| `asof_precision` | `exact`, `convention`, `date`, `estimated` | B |
| `contract.month` | AAAA-MM, obligatoire pour `settlement` et `future_last` | B |
| `collected_at` | défaut : `retrieved_at` de la source ; antérieur à `asof` | B |
| Source primaire lue en résumé | « relire le texte brut » | B |
| `verification.status` | `confirmed`, `single_source`, `contradicted`, `unverified`, `estimated` | B |
| `verification.checks[]` | `source_id` connu, `agrees` booléen, `value` numérique, `asof` avant le cutoff | B |
| `confirmed` sans source officielle ni deux origines indépendantes concordantes | « donnée non vérifiée présentée comme confirmée » | B |
| `verification.discrepancy` | obligatoire avec `contradicted` : texte, ou objet dont la `source_id` est connue | B |
| Recoupement déclaré concordant mais sans valeur, lu en résumé, estimé ou hors tolérance | non retenu comme preuve | A |
| `change_origin` | `published` ou `computed`, obligatoire dès que `change_value` existe ; l'unité doit être celle de l'instrument | B |
| `comparison_basis` | absente avec `change_origin: "computed"` | A |
| `changes.1w`, `changes.1m` | `value` numérique, `unit` de l'instrument, `origin`, `source_id` connue et non lue en résumé | B |
| `extract` | absent, ou valeur introuvable dans l'extrait | A |
| Âge > `freshness_hours` de l'instrument (EUR/USD 30 h, autres 72 h par défaut) | « donnée ancienne » | A |
| `notes`, `comparison_basis`, `discrepancy`, `checks[].note` | aucune recommandation | B |

Règles propres à `markets_ext` (`crossasset.check_markets_ext`) : liste (B) ; `instrument` présent, configuré dans `[instruments.extended]`, absent des 12 et non répété (B) ; valeur nulle seulement avec `status: "unavailable"` et sans variation (B) ; valeur avec source connue, `asof` avant le cutoff, `change_unit` de la configuration (B). Les instruments configurés non valorisés sont listés « non collectés » (`crossasset.coverage`).

**Calculé, jamais saisi** : `report["provenance"][code]` = `{confidence: {level, reasons}, data_class, origins}` pour chaque valeur de `markets` et `markets_ext`.

### 4.6 Règle point-in-time (`provenance.check_point_in_time`)

| Situation | Type |
|---|---|
| Source publiée après le cutoff et citée par un bloc « fort » (tout bloc sauf `events`, `agenda`, `key_event` et les publications à venir) | B |
| Même source citée seulement par le calendrier, ou non citée | A |
| Source citée par un bloc fort sans date de publication, ou publiée le jour du cutoff avec une date seule | A |
| Communiqué (`headlines`, 0.4) daté : le contrôle porte sur sa propre publication, car le flux qui le contient change après l'arrêt. Sa source publiée après le cutoff, si rien d'autre ne la cite | A |

Un bloc ajouté plus tard est couvert d'office : toute clé `source_id` ou `source_ids`, à toute profondeur, compte comme citation.

### 4.7 Blocs rédigés 0.1 et 0.2

| Bloc | Règles principales | Type |
|---|---|---|
| `summary[]`, `macro[]` | `kind` ∈ `fact`, `interpretation`, `hypothesis` ; sources connues ; un fait ou une interprétation a au moins une source ; texte non vide | B |
| `diagnostic` | texte et sources connues, reprises par la synthèse ou l'analyse (hors hypothèses) ; plus de 650 caractères | B / A |
| `morning[]` | 6 au plus ; libellé ; aucun des 12 instruments ; sources connues ; `asof` avant le cutoff ; variation en % ou pb, sinon `value_text` | B |
| `key_event` | `event_index` 0, 1 ou 2 ; `why` et `watch` non vides, sans recommandation ; texte long | B / A |
| `watchlist[]` | 6 au plus ; nom, mouvement, raison, `direction` −1, 0 ou 1, sources ; raison sans recommandation ; sens contraire au signe | B / A |
| `events[]` | exactement 3 ; `date` AAAA-MM-JJ ; `verified` exige sources et `asof` ; date passée ou différente de l'heure vérifiée | B / A |
| `agenda[]` | 5 au plus ; date, titre, sources connues ; `time_verified` exige `when` et des sources | B |
| `risks[]` | exactement 3 ; `trigger` et `invalidation` non vides | B |
| Répétition d'un niveau ou d'une variation des 12 marchés dans le diagnostic, la synthèse, l'analyse, le rendez-vous clé ou les notes | « chiffres déjà dans le tableau » | A |

**État actuel.** La règle « un chiffre, une seule place » n'est contrôlée que pour les 12 marchés ; pour `markets_ext`, elle est assurée par le rendu (niveaux seulement dans le tableau étendu de la partie 3) et par le prompt.

### 4.8 `releases[]` (`macro.check_releases`)

| Champ | Règle | Type |
|---|---|---|
| `id` | non vide, unique | B |
| `indicator`, `zone`, `period`, `unit` | textes non vides | B |
| `decimals` | entier de 0 à 4 (défaut 1) | B |
| `status` | `published` ou `upcoming` | B |
| `importance` | `high`, `medium` ou `low` | B |
| `previous`, `revised_previous` | nombres s'ils sont présents | B |
| `published` : `actual`, `released_at` | nombre ; heure avant le cutoff | B |
| `published` : `source_id` | connue, non lue en résumé | B |
| `published` : qualité | source de la valeur réalisée non officielle ; `previous` absent | A |
| `upcoming` | `actual` nul, aucune `reaction`, `interpretation` seulement `hypothesis` ; `scheduled_at` ISO s'il est présent | B |
| `consensus` | objet ; `value` numérique ; `source_id` connue ; `range` [bas, haut] qui contient la valeur | B |
| `consensus.asof` | absent, postérieur à la publication, ou (publication à venir) postérieur au cutoff. Une date seule vaut jusqu'à la fin du jour, heure de Paris. Édition automatique : une lecture faite pendant la collecte, deux heures au plus après le cutoff, est admise avant l'heure prévue | A |
| `consensus.source_id` | source lue en résumé : surprise à confirmer | A |
| `priced_in`, `reaction`, `interpretation` | objets avec texte et sources connues (une interprétation `hypothesis` peut n'en avoir aucune) ; `interpretation.kind` ∈ `interpretation`, `hypothesis` | B |
| Précision | valeur plus précise que `decimals` : arrondie à l'affichage et dans les écarts | A |
| `why_it_matters`, `higher_means`, textes de `priced_in`, `reaction`, `interpretation` | aucune recommandation | B |

Calculé : surprise et variation sur la période (`macro.release_rows`, mention « (calculé) »).

### 4.9 `cross_asset.readings[]` (`crossasset.check_readings`)

| Règle | Type |
|---|---|
| `cross_asset` objet, `readings` liste | B |
| `kind` ∈ `correlation`, `attributed`, `hypothesis` ; `text` non vide ; `source_ids` connues | B |
| `attributed` sans source | B |
| `correlation` sans source et sans `computed: true` | B |
| `computed: true` : `comovement` nommé dans `[[comovements]]`, aucun chiffre écrit | B |
| `hypothesis` sans `alternatives` non vides, ou sans verbe au conditionnel | B |
| Formulation causale dans une corrélation, ou hors conditionnel dans une hypothèse | B |
| Futur affirmatif dans une corrélation ou une hypothèse | B |
| Recommandation dans un texte | B |

### 4.10 `risks[].scenarios` (`scenarios.check_scenarios`)

| Règle | Type |
|---|---|
| Bloc `scenarios` avec exactement `central`, `favorable`, `adverse` | B |
| Chaque scénario : `hypothesis`, au moins un `triggers[]` `{indicator, condition}`, `invalidation`, `horizon`, `horizon_end` AAAA-MM-JJ pas avant le jour de l'édition | B |
| `catalysts`, `confirmations`, `assets` : listes de textes ; `impacts`, `rationale` : textes ; `source_ids` connues | B |
| `assets` vide | A |
| Probabilités : toutes ou aucune ; entiers de 0 à 100 ; somme exactement 100 ; `rationale` d'au moins 20 caractères pour chacune | B |
| Recommandation dans un texte du risque ou de ses scénarios | B |
| Aucune probabilité inventée sans base | P |

**État actuel (transitoire).** `schema_v3.MODULE_CHECKS` passe par un adaptateur : ces règles ne s'appliquent que si au moins un risque porte la clé `scenarios` ; elles deviennent alors obligatoires pour les trois risques. Une édition 0.3 sans aucun bloc `scenarios` est acceptée et rendue avec la mention `view.MISSING_SCENARIOS`. Le prompt, lui, exige les trois trajectoires.

### 4.11 `sectors[]` et `opportunities`

| Champ | Règle | Type |
|---|---|---|
| `sectors[].name` | non vide, sans doublon (casse ignorée) ; hors de `[sectors] names` | B / A |
| `catalysts`, `risks`, `exposed` | listes de textes ; au moins un catalyseur ou un risque | B |
| `relative_performance`, `flows` | `{text, source_ids}` avec au moins une source connue | B |
| `nature` | `structurel`, `conjoncturel` ou `indetermine` ; `nature_rationale` obligatoire sauf `indetermine` | B |
| `source_ids` | absentes : avertissement ; inconnues : bloquant | A / B |
| `opportunities.status` | `none` (constat `statement` obligatoire, aucun élément) ou `some` (au moins un élément) | B |
| Élément : `asset`, `thesis`, `conditions`, `risks`, `invalidation` | textes non vides | B |
| Élément : `expected_move` | `hausse` ou `baisse` | B |
| Élément : `horizon_end` | AAAA-MM-JJ, pas avant le jour de l'édition | B |
| Élément : `source_ids` | au moins une source connue | B |
| Élément : `reference_level` | nombre ou nul ; instrument inconnu de la configuration, niveau absent, ou niveau éloigné de la valeur observée dans `markets`/`markets_ext` | B / A |
| Tous les textes des secteurs et des opportunités | aucune recommandation, y compris « surpondérer », « objectif de cours », « point d'entrée », « stop » | B |
| Bloc `opportunities` absent ou `{}` | accepté par le code ; le prompt exige un statut explicite | P |

### 4.12 `resolutions[]` (`learning.check_resolutions`)

| Règle | Type |
|---|---|
| Liste ; chaque entrée un objet | B |
| `forecast_id` au format `AAAA-MM-JJ:r<risque>:<scénario>`, daté **avant** le jour de l'édition | B |
| `outcome` ∈ `central`, `favorable`, `adverse`, `invalidated`, `unresolved` | B |
| `resolved_at` : obligatoire, avant le cutoff, pas avant le jour de l'anticipation | B |
| `evidence` et `source_ids` (connues) obligatoires sauf `unresolved` ; recommandation dans `evidence` | B |
| Deux issues différentes pour le même risque d'une édition | B |
| Même issue donnée deux fois | A |

À l'enregistrement (`learning.record_resolutions`), deux contrôles s'ajoutent : l'anticipation doit exister dans le registre, et `resolved_at` doit suivre strictement son émission (cutoff de son édition, sinon `created_at`). Une issue contraire à celle déjà enregistrée est refusée.

### 4.13 `portfolio` et `fx_rates`

| Règle | Type |
|---|---|
| `status` `inaccessible` (ni positions ni NAV) ou `verified` | B |
| `verified` : NAV > 0, `asof` avant le cutoff, positions avec `ticker`, `quantity`, `market_value`, `currency` | B |
| 0.3 : relevé plus ancien que `[portfolio] max_age_days` | B |
| 0.3 : `base_currency` ISO, `cash` numérique, `ticker` texte, `currency` ISO, `market_value` numérique, `duration` ≥ 0 | B |
| `fx_rates[]` : `pair` de six lettres (« EURUSD »), `rate` > 0, `source_id` connue, `asof` avant le cutoff et pas plus ancien que `max_age_days`, une seule cotation par paire | B |
| Position dans une devise sans taux : poids non calculés | A |
| Écart NAV / positions + liquidités ; temps réel non déterminé | A |

Avec un portefeuille `inaccessible`, `fx_rates` est accepté et sans effet.

### 4.14 Garde anti-recommandation

`schema_v2.find_advice` repère « acheter », « vendre », « renforcer », « alléger », « à l'achat », « à la vente », « buy », « sell », « recommand… » (accents et casse ignorés). Elle s'applique en 0.2 à `watchlist[].reason`, `key_event.why` et `key_event.watch`, et en 0.3 aussi à : `diagnostic.text`, `summary[].text`, `macro[].text`, `cross_signal`, `risks[]` (`title`, `trigger`, `invalidation`, `upside`, `downside`), `events[]` (`title`, `impact`), `agenda[].title`, `edition.notes`, `morning[]` (`label`, `value_text`, `note`), `watchlist[]` (`name`, `move_text`), `status_label` et `notes` de chaque marché (disponible ou non), les intitulés (`summary[].theme`, `macro[].section`, `releases[]` : `indicator`, `zone`, `period`), aux textes de `releases`, des lectures cross-asset, des scénarios, des notes de marché, du journal de collecte, des secteurs, des opportunités et des résolutions. `sectors.py` ajoute les formes de conseil propres aux secteurs et opportunités. Les titres des sources, recopiés tels que publiés, ne sont pas filtrés.

### 4.15 Rapport produit (`market_intelligence.json`)

Clés : `schema_version`, `edition`, `synthetic`, `sources`, `summary`, `markets`, `macro`, `risks`, `events`, `portfolio` (résultat de `engine.portfolio_analysis`), `quality_warnings`, `diagnostic`, `key_event`, `cross_signal`, `morning`, `watchlist`, `agenda`, `research_only` (toujours `true`), `orders_enabled` (toujours `false`), les sept clés 0.3 (`{}` ou `[]` si absentes), `provenance`, `analytics`, `headlines` (0.4 et suivantes), `quant` (0.6), puis `generated_at` et `code_version` posés par la commande. Une édition en échec ne porte que son bloc `edition` : aucune donnée refusée n'est reprise.

`engine.data_report` (étape ⑤) rend les clés de données (`markets`, `markets_ext`, `releases`, `headlines`, `events`, `agenda`, `sources`, `portfolio`, `provenance`…) et les analyses de `engine.DATA_ANALYTICS_KEYS` : tout `analytics` sauf `scenarios`, `sectors`, `opportunities` et `scenario_links`, qui portent sur les blocs écrits (étape ⑦).

`analytics` (0.3 et suivantes, sinon `None`), dans l'ordre de `engine.ANALYTICS_KEYS` :

| Clé | Contenu |
|---|---|
| `alignment` | `provenance.time_alignment` sur les valeurs de `markets` et `markets_ext` : `spread_hours`, `earliest`, `latest`, `count` |
| `derived` | écarts calculés |
| `regime` | `{label, rule, inputs, known, note}` |
| `comovements` | `{name, expected, observed, match, concomitance, statistics, alternatives, note}` par co-mouvement |
| `coverage` | `{collected, missing}` de l'univers étendu |
| `releases` | lignes de `macro.release_rows` |
| `scenarios` | `scenarios.scenario_view` de chaque risque |
| `sectors`, `opportunities` | `sectors.sectors_view`, `sectors.opportunities_view` |
| `technicals` | `{code: technicals.technical_summary}` pour chaque instrument configuré dont l'historique, coupé au cutoff, n'est pas vide |
| `exposures`, `scenario_links` | seulement si le portefeuille est `verified`, sinon `None` |
| `learning` | bloc du registre calculé par la commande (`learning.block` : `due`, `score`, `hypotheses`), sinon `None`. Sous le seuil d'échantillon, les mesures (Brier, log-loss, taux, calibration, rendements, variations) n'y figurent pas : seuls restent les comptes et le message |

Point-in-time des indicateurs techniques : jour retenu = le plus tôt de la veille du cutoff (heure de Paris) et de la date d'observation de l'instrument dans l'édition. Les lignes sont coupées à ce jour (`history.until`), puis limitées à la série ouverte par la dernière rupture (`history.since_break`). Une clôture datée du jour du cutoff n'entre donc pas dans les indicateurs de l'édition.

### 4.16 Schémas 0.4 et 0.5 (`schema_v4`)

| Élément | Règle | Type |
|---|---|---|
| `edition.production` | facultatif (édition de l'assistant) ; sinon `pipeline` (`automated`, `assistant`), `mode` (`complete`, `degraded`, `failed`), `bundle_id` (obligatoire en automatique, sauf échec), `stages[]` (noms et statuts connus, sans doublon, heures ordonnées), `missing[]` (`block`, `items` facultatif, `reason` de `REASONS`, sans doublon bloc et cause) | B |
| Mode | il découle du contenu (`finalize_mode`) : `failed` si la collecte, la normalisation ou la validation des données échoue, ou sans aucune valeur de marché ; `degraded` si `missing` n'est pas vide ; `complete` sinon | B |
| Règle dégradée | édition dégradée, ou automatique : chaque bloc de `WRITTEN_BLOCKS` est présent ou nommé dans `missing` ; `events` et `risks` peuvent alors compter moins de trois éléments ; un bloc unique (`diagnostic`, `key_event`, `cross_signal`, `opportunities`) nommé absent ne peut pas être présent | B |
| Instruments | un instrument nommé dans `missing` existe et n'a pas de valeur ; en automatique, tout instrument du tableau sans valeur y est nommé | B |
| `sources[].document` | empreinte SHA-256 ; obligatoire en automatique ; un identifiant terminé par 8 hexadécimaux porte ceux de son document | B |
| `markets[].collector`, `markets_ext[].collector` | texte ; obligatoire pour une valeur en automatique | B |
| `headlines[]` | titre, organisme, source connue, précision de publication, publication avant le cutoff ; langue sur deux lettres. Titre cité tel que publié, hors garde anti-recommandation | B |
| `headlines[]` publié le jour du cutoff, heure inconnue | nombre dans les avertissements | A |
| `edition.production.ai` (0.5) | `calls`, `cost_usd`, `models`, `budget_day_usd` et `mode` facultatifs | B |
| `extraction` (0.5) | `call_id`, `task`, `task_version` non vides, partout où la clé figure | B |
| `category` (0.5) de `summary`, `macro`, `headlines` | la catégorie décidée par le code (`decide_category`) est celle qui est écrite | B |
| `category` = `rumour` | gardée dans le journal, jamais rendue | A |

Décision des catégories : `established` exige une source officielle lue en entier, ou deux origines indépendantes ; à défaut `statement` si l'élément est attribué (`attributed_to`, organisme d'un communiqué, `kind` « interpretation », ou publication officielle) et sourcé ; à défaut il est refusé. `expectation` exige une source. Une hypothèse (`kind` « hypothesis ») garde sa nature : seule `expectation` y est admise. `settle_categories` applique ces décisions au snapshot et rend une ligne de journal par changement.

Une édition en échec n'est contrôlée que pour ce que son diagnostic imprime.

### 4.17 Schéma 0.6 (`schema_v6`)

Le bloc `quant` est facultatif, chacun de ses sous-blocs aussi. Il est calculé à partir des séries archivées (`market_intelligence.quant`, docs/METHODE_QUANT.md) ; ici sont contrôlés sa structure, ses types, ses sources et ses dates.

| Élément | Règle | Type |
|---|---|---|
| `quant.<sous-bloc>` | structure et types de chaque sous-bloc (`horizons`, `sparklines`, `curves`, `rotation`, `styles`, `breadth`, `movers`, `ideas`, `volatility`, `correlations`, `technicals`, `earnings`) ; une liste peut être donnée telle quelle ou sous `{"rows", "source_ids", "note"}` | B |
| `quant.meta.<sous-bloc>` | `source_ids` connus, `note` texte ou nulle : sources et note du sous-bloc, ou raison de son absence | B |
| `source_ids`, à toute profondeur | identifiants de sources connues | B |
| `asof`, `date`, `refs`… | rien après le cutoff (une date du jour même est admise) ; `earnings[].date` : jamais avant l'édition | B |
| `horizons[].session` | objet ou nul : dernière séance achevée (`date`, `close`, `change`, `reference_date`) d'un marché affiché à son cours du matin | B |
| `movers[].reason`, `ideas[].new[].reason` | exige `source_ids` sur la ligne | B |
| Textes libres (`note`, `reason`) | garde anti-recommandation | B |
| Identifiant interne de source dans un texte rédigé | nommé dans l'avertissement ; remplacé par l'organisme au rendu | A |

### 4.18 Édition finale (0.6)

Une édition 0.6 se rend dans une seule version courte (`view["layout"] == "final"`) ; 0.1 à 0.5 gardent leur mise en page.

- **Page 1** : tableau de bord, une mini-courbe de 60 séances par tuile (aucun chiffre ajouté). Une tuile au cours du matin donne aussi sa dernière séance achevée (« Séance du 01/12 : … »). Trois densités, puis moins de valeurs à suivre (trois au moins, la suite en partie 5) pour tenir en une page (`fit_dashboard`). Une collecte commencée plus de deux heures après l'arrêt y est dite (« Édition reconstituée »). Les contrats à terme et cryptoactifs de la bande du matin (`"morning": true` dans `markets_ext`) ne sont pas répétés dans la table « Marchés ».
- **Table « Marchés »** : niveau (marchés étendus seulement), 1 j, 5 j, mois, année, écart au plus haut 52 semaines ; les 12 marchés n'y montrent que leurs horizons, leur « 1 j » est une flèche. La teinte donne l'ampleur, le signe le sens (`view_quant.HEAT`, sur la valeur affichée).
- **Risques** : trois colonnes, au plus six champs, jamais coupés ; un horizon commun est écrit une fois. **Secteurs** : six au plus, en entier, les autres nommés. **Indicateurs techniques** : instruments dont l'historique suffit, les autres sur une ligne.
- **Agenda (partie 6)** : rendez-vous et publications à venir dans une seule table, par date, avec consensus et valeur précédente ; le rendez-vous clé est marqué.
- **Annexes** : provenance, une ligne par famille de sources avec les calculs qu'elle nourrit ; sources groupées par organisme (plage de numéros au-delà de six pages) ; avertissements par type, avec leur nombre ; instruments absents avec leur cause.
- **Textes** : identifiant interne de source → organisme ; citation que les polices ne dessinent pas → retirée, la phrase reste ; texte complet dans `market_intelligence.json`.
- **Taille** : `fitted` essaie les tailles `SCALES` pour obtenir 10 à 12 pages (pas de minimum pour une édition dégradée) et une dernière page remplie à 40 % au moins, sans page intérieure remplie à moins de 75 %. Si aucune taille ne donne tout, neuf pages pleines passent avant dix pages dont la dernière est presque vide. Un titre n'est jamais seul en bas de page (`titled`), une note ne commence jamais une page (dernière ligne de sa table).
- **Données seules** (sans texte d'IA) : les parties sans contenu ne sont pas publiées et le bandeau le dit ; les registres passent alors en partie 6.

## 5. Configuration

`src/market_intelligence/default_config.toml` est livré avec le paquet. Une surcharge vient de `--config chemin.toml`, sinon de la variable d'environnement `MI_CONFIG`. Fusion (`config.deep_merge`) :
- une **table** complète la table par défaut, récursivement ;
- une **valeur simple ou une liste remplace** la valeur par défaut. Les tableaux de tables (`[[derived]]`, `[[regime.rules]]`, `[[comovements]]`) et `origin_patterns` sont des listes : une surcharge qui en déclare un remplace toute la liste. Pour ajouter un élément, recopier les éléments à garder.

Un fichier introuvable, non UTF-8 ou TOML invalide lève `ValueError` ; chaque motif d'origine doit être une paire `[expression, origine]` d'expressions régulières valides.

| Section | Clés | Utilisée par |
|---|---|---|
| `[time]` | `alignment_tolerance_hours` (6), `default_freshness_hours` (72) | simultanéité, écarts, co-mouvements ; fraîcheur |
| `[verification]` | `level_relative_tolerance` (0,1 %), `level_tolerance_pb` (1) ; `change_tolerance_pct`, `change_tolerance_pb` | niveaux : concordance des recoupements, niveau de référence des hypothèses. Variations : lues par `provenance.change_agrees`, qu'aucun contrôle n'appelle encore |
| `[sources]` | `origin_patterns` (Reuters, Bloomberg, AFP, Associated Press, Dow Jones, Xinhua) | origine et indépendance |
| `[instruments.core."<code>"]` | `id`, `asset_class`, `kind`, `freshness_hours` des 12 instruments | provenance, historique, indicateurs |
| `[instruments.extended."<code>"]` | `label`, `decimals`, `unit`, `change_unit`, `threshold`, `asset_class`, `kind`, `id`, `freshness_hours` | `markets_ext`, couverture, rendu |
| `[[derived]]` | `code`, `label`, `minuend`, `subtrahend`, `unit` | écarts calculés |
| `[regime]` et `[[regime.rules]]` | `min_inputs`, `default_label` ; règles `label`, `all`, `any`, `none` | régime de marché |
| `[regime.substitutes."<code>"]` (0.4 et suivantes, valeur du code si absente) | `code`, `sign` (1 ou −1), `label` ; par défaut « US HY OAS » → HYG, signe inversé | régime et co-mouvements, quand l'instrument attendu n'est pas collecté |
| `[instruments.extended_v4."<code>"]` | mêmes clés que `extended` | instruments connus à partir de 0.4 (`engine.config_for`) |
| `[[comovements]]` | `name`, `expected` (code → signe), `alternatives` | co-mouvements, lectures calculées |
| `[history]` et `[history.min_points]` | `dir` ; points minimaux de `sma20` à `sma200`, `rsi14`, `macd`, `atr14`, `hv20`, `momentum20`, `correlation` | historique, indicateurs, corrélations |
| `[ledger]` | `dir`, `min_resolved` (20), `cost_bps` (5) | registre, scores, rendement hypothétique |
| `[sectors]` | `names` | contrôle des secteurs |
| `[portfolio]` | `max_age_days` (5) | âge du relevé et des taux |
| `[collect]`, `[collect.collectors.<id>]`, `[collect.priority]`, `[collect.statistics.<id>]` | magasin, taille maximale, délais par hôte, sources critiques ; un collecteur ; ordre de préférence des observations d'un instrument ; statistiques suivies | collecte, normalisation |
| `[instruments.licence]`, `[instruments.staleness]` | instruments sans source autorisée ; âge maximal d'une valeur, en jours ouvrés | normalisation |
| `[normalize]`, `[normalize.calendar]` | nombre de communiqués, bande du matin, importance et zones du calendrier | normalisation |
| `[quant]` et ses sous-sections | définitions et seuils des sous-blocs ([METHODE_QUANT.md](METHODE_QUANT.md)) | moteur quantitatif |
| `[yahoo]` et ses sous-sections | activation, budget, séances, instruments, panneaux, agenda, titres ([YAHOO_FINANCE.md](YAHOO_FINANCE.md) §7) | collecteur Yahoo |
| `[ai]`, `[ai.session]`, `[ai.budget]`, `[ai.providers.<nom>]`, `[ai.routes.<tâche>]` | activation, limites de la recherche, plafonds, fournisseurs, candidats par tâche ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §4) | couche IA |
| `[run]` (absente de la configuration livrée) | `runs_dir`, `raw_dir`, `reports_dir`, `ai_calls_dir`, `deliver_dir` | commande d'édition |
| `[report]` | `part_break_min_space_mm` (70) ; `max_headlines` (30, valeur du code si la clé est absente) | PDF : une partie commence sur une nouvelle page s'il reste moins de cette hauteur ; nombre de communiqués affichés |

`kind` vaut `price`, `rate`, `spread` ou `vol` : il fixe le calcul des variations (rendement pour un prix, différence en pb pour un taux ou un écart, en points pour la volatilité).

## 6. Ligne de commande

### 6.1 `market-intelligence`

```bash
market-intelligence --input research/AAAA-MM-JJ/snapshot.json --out reports/AAAA-MM-JJ \
    [--allow-synthetic] [--config fichier.toml] [--history-dir DOSSIER] [--ledger-dir DOSSIER] [--no-record]
```

Équivalents : `python -m market_intelligence.cli` et `python -m market_intelligence`.

| Option | Effet |
|---|---|
| `--input` | snapshot JSON (obligatoire) |
| `--out` | dossier des rapports (défaut `reports`) |
| `--allow-synthetic` | autorise une édition fictive ; elle n'est jamais enregistrée |
| `--config` | configuration fusionnée avec celle livrée |
| `--history-dir` | historique local (défaut `[history] dir`, relatif au dossier courant) |
| `--ledger-dir` | registre des anticipations (défaut `[ledger] dir`) |
| `--no-record` | n'alimente ni l'historique ni le registre |

Statuts de sortie : 0 en cas de succès ; 2 pour une édition fictive sans `--allow-synthetic` ; 1 avec « ERREUR : … » sur la sortie d'erreur pour un snapshot illisible, une règle bloquante ou un échec d'enregistrement. Sorties imprimées : chemins des rapports, avertissement si la page 1 du PDF déborde, avertissements de qualité, puis le résumé de l'enregistrement ou la raison de son absence (« Édition fictive », « Édition au schéma 0.2 », « Édition en échec », « --no-record »).

### 6.2 `market-intelligence-history`

```bash
market-intelligence-history import --instrument "UST 10Y" --csv fichier.csv [--dir D] [--config C] [--origin user_csv|official] [--unit %]
market-intelligence-history show --instrument "UST 10Y" [--dir D] [--config C] [--kind price|rate|spread|vol] [--until AAAA-MM-JJ]
```

- `import` : CSV `date,close[,high,low,volume]`, dates AAAA-MM-JJ, point décimal. L'unité vient de `--unit`, sinon de l'historique, sinon de la configuration ; elle doit égaler la dernière unité de l'historique. Affiche lignes ajoutées, déjà présentes, complétées et conflits.
- `show` : nombre de lignes, ruptures, nature de la série, dernière valeur, indicateurs calculables et raison de chaque indicateur non calculé. `--until` coupe la série à une date.
- Statut 1 : « Erreur : … » pour un fichier ou une configuration invalide ; « Aucun historique pour … » quand `show` ne trouve pas de série.

### 6.3 `market-intelligence-eval`

```bash
market-intelligence-eval [--ledger D] [--history H] [--config C] [--date AAAA-MM-JJ]
```

Imprime, au jour donné (défaut : aujourd'hui à Paris) : les anticipations échues à résoudre, la qualité des anticipations (scores seulement si l'échantillon suffit), le rendement hypothétique des hypothèses de marché et les variations des hypothèses de taux, puis « Mesures descriptives du passé, sans valeur prédictive. » Statut 1 (« ERREUR : … ») pour un registre corrompu ; statut 2 pour une date invalide.

### 6.4 `tools/new_research_workspace.py`

```bash
python tools/new_research_workspace.py [--date AAAA-MM-JJ] [--out research] [--budget-pages 60] [--force]
```

Crée `<out>/<date>/snapshot.json` et `research_log.md` (§3.6). Statut 1 avec un message qui cite `--force` si l'un des deux fichiers existe ; statut 2 pour une date ou un budget invalide.

### 6.5 `market-intelligence-run`

La commande de l'édition quotidienne. Options, codes de sortie et dossiers : [OPERATIONS.md](OPERATIONS.md) §3 à §5.

### 6.6 `market-intelligence-collect`

```bash
market-intelligence-collect [--date AAAA-MM-JJ] [--cutoff HH:MM] [--config C] [--raw-dir D] [--out FICHIER]
```

Collecteurs officiels seuls, sans Yahoo. Défaut : magasin `research/raw`, bundle `research/bundle.json`. Statut 0 si au moins une observation, 1 sinon.

### 6.7 Outils sans script

| Commande | Effet |
|---|---|
| `python -m market_intelligence.quant --bundle B --snapshot S --raw DOSSIER [--history-dir D] [--only sous-bloc]` | imprime le bloc calculé d'une édition archivée ; n'écrit rien |
| `python -m market_intelligence.ai.check_answer <réponse>` | contrôle de forme d'une réponse de session |
| `python -m market_intelligence.yahoo.wikipedia --out DOSSIER` | met à jour les listes de membres (réseau) |

## 7. Historique local et registre des anticipations

### 7.1 Historique (`history/`, hors git)

- Un fichier CSV par instrument : `history.file_for` remplace tout caractère autre que lettres ASCII, chiffres, `.`, `_` et `-` par `_` (« S&P 500 » → `S_P_500.csv`, « EUR/USD » → `EUR_USD.csv`).
- Colonnes (`history.COLUMNS`) : `date`, `close`, `high`, `low`, `volume`, `unit`, `data_type`, `contract`, `source`, `origin` (`edition`, `user_csv`, `official` ou `series`), `collected_at`, `break`.
- **Entrée depuis une édition** (`history.append_from_report`) : valeurs de `markets` et `markets_ext` dont le statut de vérification est `confirmed` ou `single_source`, ni `data_type: "estimate"`, ni `asof_precision: "estimated"`. Les autres sont exclues avec leur raison. La date de la ligne est celle de l'observation, dans le fuseau écrit. Une édition fictive est refusée.
- **Édition automatique** (`history_series`) : une série par instrument, type de donnée et échéance. Le fichier simple garde la première série quotidienne de l'instrument ; toute autre série a son fichier (`EUR_USD.spot.csv`, `Gold.future_last.2027-02.csv`). Un cours en séance et un contrat à terme ont toujours le leur. Les clôtures viennent des séries archivées (`seed_history`) ; le cours de 8 h n'y entre pas. `market-intelligence-history show` lit le fichier simple ; pour une autre série, donner son nom (`--instrument "EUR/USD.spot"`).
- **Fusion** : une date nouvelle est ajoutée ; la même date avec la même clôture complète les champs vides ; une clôture différente garde la valeur existante et produit un conflit. Écriture par fichier temporaire, puis remplacement atomique. Idempotent.
- **Ruptures** : `break = "1"` quand le contrat, le type de donnée ou l'unité change. `history.since_break` garde les lignes depuis la dernière rupture ; `history.until` coupe à une date et s'applique avant.
- **Indicateurs** (`technicals.technical_summary`) : moyennes mobiles 20, 50, 100 et 200 avec la position du dernier cours, RSI 14, MACD 12/26/9, ATR 14 (plus haut et plus bas requis), volatilité 20 jours annualisée, momentum 20 jours, plus bas et plus haut des 20 clôtures précédentes. Seuils : `[history.min_points]`. La série est coupée après un trou de plus de `MAX_GAP_DAYS` jours ; une fenêtre dont l'écart médian dépasse `MAX_MEDIAN_GAP_DAYS` n'est pas quotidienne et n'est pas calculée. Taux et écarts : différences en pb ; volatilité : points. Chaque indicateur manquant a sa raison (« historique insuffisant (n = …) »). Force relative et drawdown existent comme fonctions mais ne figurent pas dans le résumé.

### 7.2 Registre (`ledger/`, hors git)

| Fichier | Contenu | Clé d'idempotence |
|---|---|---|
| `forecasts.jsonl` | un enregistrement par scénario : `forecast_id`, `edition_date`, `edition_asof`, `risk_index`, `risk_title`, `scenario`, `probability`, `horizon_end`, `triggers`, `invalidation`, `reference_levels` (valeurs de `markets` et `markets_ext`), `created_at` | `forecast_id` |
| `hypotheses.jsonl` | une ligne par hypothèse de marché (`opportunities.status = "some"`) : `hypothesis_id` (`AAAA-MM-JJ:o<n>`), actif, instrument, mouvement attendu, niveau, heure, type et contrat de la référence, `horizon_end`, `created_at` | `hypothesis_id` |
| `resolutions.jsonl` | `forecast_id`, `group`, `outcome`, `resolved_at`, `evidence`, `source_ids`, `recorded_edition`, `recorded_at` (heure de génération de l'édition qui enregistre ; absent des premières lignes) | issue par groupe |

- Identifiants : `AAAA-MM-JJ:r<risque>:<scénario>` (risques numérotés à partir de 1) ; un **groupe** est `AAAA-MM-JJ:r<risque>`.
- Une édition fictive est refusée. Fichiers en UTF-8, une ligne JSON par enregistrement ; une ligne illisible lève « Registre corrompu ».
- `learning.due` : groupes dont le plus lointain `horizon_end` est passé et sans issue définitive (`unresolved` laisse le groupe à résoudre).
- `learning.score` : sur les groupes résolus en `central`, `favorable` ou `adverse` dont les trois probabilités somment à 100 :
  - score de Brier multi-classes (moyenne de la somme des carrés des écarts) ;
  - log-loss (plancher `MIN_PROBABILITY`) ;
  - taux de réalisation du scénario le plus probable (égalités exclues) ;
  - calibration par tranche de 10 points.

  `sufficient` vaut vrai à partir de `[ledger] min_resolved` groupes ; sinon le message dit « Échantillon insuffisant (n = …) : aucune conclusion ». Les groupes `invalidated` et ceux sans probabilité sont comptés à part.
- `learning.evaluate_hypotheses` : clôture de sortie = première ligne d'historique datée au plus tôt à `horizon_end`, strictement après l'édition et au plus tard au jour d'évaluation. Prix : rendement signé en %, coûts déduits (2 × `cost_bps`). Taux et écarts : variation signée en pb, sans coût, rapportée à part. Exclusions avec raison (instrument absent ou inconnu, niveau manquant, nature non évaluée, rupture de série entre la référence et la sortie). Même seuil d'échantillon.

- **Lecture à l'heure d'arrêt** (`learning.block`, `asof`) : une édition ancienne régénérée plus tard donne le même bloc. Sont écartés :
  - les anticipations et hypothèses de l'édition elle-même ou d'une édition postérieure, ou enregistrées (`created_at`) après l'arrêt ;
  - les issues établies après l'arrêt, ou enregistrées par cette édition ou une édition postérieure (`recorded_edition`), ou après l'arrêt (`recorded_at`) ;
  - les clôtures datées du jour de l'arrêt ou après, ou collectées (`collected_at`) après l'arrêt.

  Sans `asof` (`market-intelligence-eval`), tout le registre est lu.

## 8. Tests et intégration continue

```bash
PYTHONPATH=src python -B -m unittest discover -s tests            # suite complète
PYTHONPATH=src python -B -m unittest tests.test_provenance       # un module
```

Les données de test sont fictives (« EXEMPLE FICTIF », URL `example.org`) ; les fichiers sont écrits en dossiers temporaires. Seule exception : `tests/fixtures/collect/` contient de courts extraits de documents officiels librement réutilisables ([leur note](../tests/fixtures/collect/README.md)). `tests/helpers.py` fournit les éditions d'essai : `DEMO` (0.2), `strip_v02(DEMO)` (0.1), `DEMO_V3`, `DEMO_V3_FULL`, `DEMO_V4` (automatique dégradée), `DEMO_V5` (automatique complète), `DEMO_V6` (0.6 complète), `data_only()` (0.6 sans texte), `to_v04` et `failed_edition`. Aucun test n'ouvre de connexion.

| Module de test | Objet |
|---|---|
| `test_engine`, `test_schema_v2`, `test_schema_v3` | règles 0.1, 0.2, 0.3, routage, rétrocompatibilité, bloc `analytics` |
| `test_provenance`, `test_config` | provenance, origines, confiance ; chargement et fusion de la configuration |
| `test_macro`, `test_crossasset`, `test_scenarios`, `test_sectors`, `test_portfolio_intel` | contrôles et calculs de chaque module |
| `test_technicals`, `test_history`, `test_learning` | indicateurs, historique local, registre et scores |
| `test_view`, `test_view_v3`, `test_markdown`, `test_pdf`, `test_pdf_widgets`, `test_fmt`, `test_fonts` | rendu |
| `test_cli`, `test_research_workspace`, `test_demo_v3` | CLI, gabarit, démonstration 0.3 complète |
| `test_schema_v4`, `test_report_v4`, `test_render_v4` | schémas 0.4 et 0.5 : contrôles, rapports (données, dégradé, complet, échec), rendu |
| `test_learning_pit` | bloc du registre à l'heure d'arrêt, seuil d'échantillon |
| `test_schema_v6` | schéma 0.6 : bloc `quant`, `meta`, dates et sources, identifiants dans la prose, substituts du régime |
| `test_view_quant`, `test_view_final`, `test_render_v6`, `test_pdf_charts` | édition finale : modèle, texte, PDF (pages, titres, taille, page 1, données seules, sous-blocs absents), graphiques |
| `test_regression_v123` | éditions 0.1 à 0.3 rendues à l'identique |
| `test_collect_*` | sortie réseau (simulée), magasin brut, bundle, lecture des formats, exécution |
| `test_yahoo_*`, `test_series` | client simulé, séances, garde-fous, instruments, panneaux, agenda, documents, relecture |
| `test_normalize*`, `test_curves`, `test_horizons` | du bundle aux données du snapshot |
| `test_quant_*` | chaque sous-bloc, assemblage, commande, durée |
| `test_ai_*` | tâches, session, fournisseurs simulés, routeur, preuve, blocs, budget, parcours complet par la commande |
| `test_runstate` | état, reprise, verrou |

Intégration continue (`.github/workflows/tests.yml`, à chaque push et pull request) : Ubuntu, Python 3.11, polices DejaVu, `pip install -e .`, contrôle qu'une police Unicode est trouvée, suite complète, puis rendu de `examples/demo_snapshot.json` (schéma 0.2) avec `--allow-synthetic` et vérification que le PDF, le JSON et le Markdown existent. Les démonstrations 0.3 à 0.6 ne sont pas rendues par une étape de la CI ; les tests les rendent.

## 9. Recettes

### 9.1 Ajouter un instrument à l'univers étendu

Sans toucher au code :
1. Ajouter une table dans la configuration (fichier de surcharge ou `default_config.toml`) :
   ```toml
   [instruments.extended."FTSE 100"]
   label = "FTSE 100"
   decimals = 2
   unit = ""
   change_unit = "%"        # % (prix), pb (taux, écarts de crédit), pts (volatilité)
   threshold = 0.25         # en dessous : variation affichée « stable »
   asset_class = "actions"  # actions, taux, devises, matieres_premieres, volatilite, credit ; sinon « Autres »
   kind = "price"           # price, rate, spread ou vol
   id = "UKX"
   freshness_hours = 72
   ```
2. Édition manuelle : l'entrée de `markets_ext` utilise ce code exact dans `instrument`, avec les champs de provenance 0.3. Édition automatique : un collecteur doit donner une observation à ce code (`[collect.collectors.<id>]` ou `[yahoo.instruments]`) ; `[instruments.extended_v4]` réserve l'instrument aux schémas 0.4 et suivants.
3. Documenter sa source primaire dans [SOURCES_REGISTRY.md](../SOURCES_REGISTRY.md).

L'instrument entre alors dans la couverture, le tableau étendu (groupé par `asset_class`), la provenance, l'historique et les indicateurs. Une table ajoutée par surcharge complète les autres sans les remplacer. Le gabarit de recherche liste l'univers lu dans `default_config.toml` seulement.

Les **12 instruments du tableau** sont fixés dans le code (`engine.MARKETS`, `fmt.INSTRUMENTS`, `view.TILE_ROWS`, groupes de la météo) : en ajouter un demande une évolution du code et des tests, pas seulement de la configuration.

### 9.2 Ajouter une règle de régime

```toml
[[regime.rules]]
label = "Aversion au risque"
all = [["S&P 500", -1]]                       # toutes vraies
any = [["VIX", 1], ["US HY OAS", 1]]           # au moins une vraie (si la liste existe)
none = [["Gold", -1]]                         # aucune vraie
```

- Codes : ceux des 12 marchés ou de l'univers étendu ; signes −1, 0 ou 1, lus sur la variation affichée et le seuil de l'instrument.
- Les règles sont essayées **dans l'ordre** : la première vérifiée donne le libellé. Aucune : `default_label`. Moins de `min_inputs` signes connus parmi les codes cités : « Indéterminé ».
- Une liste `[[regime.rules]]` dans un fichier de surcharge **remplace** toutes les règles par défaut : recopier celles à garder.
- Une condition mal formée lève « Configuration invalide » à la génération.

### 9.3 Ajouter un co-mouvement

```toml
[[comovements]]
name = "Pentification par le haut"
expected = {"UST 10Y" = 1, "UST 2Y" = 0, "EUR/USD" = -1}
alternatives = ["hausse des primes de terme", "offre de titres longs"]
```

- `expected` associe un code à un signe −1, 0 ou 1. Le **premier** code sert de référence pour les corrélations.
- Le rapport dit si la configuration est observée (oui, partielle, non, indéterminée), si les mouvements sont concomitants (`[time] alignment_tolerance_hours`) et sa corrélation sur l'historique local, publiée à partir de `[history.min_points] correlation` intervalles communs.
- Une lecture `correlation` calculée (`"computed": true`) peut le citer par son `name` exact.
- Comme les règles de régime, `[[comovements]]` en surcharge remplace la liste entière.

### 9.4 Ajouter un écart calculé

```toml
[[derived]]
code = "US 2s30s"
label = "Pente US 2-30 ans"
minuend = "UST 30Y"
subtrahend = "UST 2Y"
unit = "pb"
```

Calculé seulement si les deux valeurs existent ; deux rendements en % donnent des pb ; unités incompatibles : erreur de configuration.

## 10. Ce que le code ne fait pas

- Aucune source payante, aucun paywall contourné ; les clés gratuites sont admises, aucune n'est utilisée à ce jour.
- Aucune connexion à IBKR ou à un autre courtier, aucun ordre.
- Aucune recommandation d'achat ou de vente ; une hypothèse de marché est toujours étiquetée comme telle.
- Aucun chiffre calculé par une IA. Aucune issue d'anticipation devinée, aucune probabilité calculée à la place d'une source.
- Aucun jour férié connu : les dates sont celles des données.
- Aucune planification, aucune notification, aucune suppression de fichier.
- Aucune édition réelle, aucun historique et aucun registre dans le dépôt : `raw/`, `runs/`, `research/`, `reports/`, `history/`, `ledger/` et `ai_calls/` sont dans `.gitignore`.
