# Architecture cible : du rapport de veille à l'intelligence de marché

> **Document historique** (conception du schéma 0.3, décembre 2026). Des commentaires du code citent ses sections. État actuel : [ARCHITECTURE.md](ARCHITECTURE.md).

Ce document décrit l'architecture vers laquelle évolue le Market Intelligence Agent. Il fixe les contrats des nouveaux modules et le schéma 0.3. Il suit l'audit ([AUDIT.md](AUDIT.md)).

Le principe ne change pas : **l'IA collecte par recherche web publique, le code vérifie, calcule et met en forme**. Le code ne va jamais sur le réseau, n'appelle aucune API, ne se connecte pas à IBKR et ne passe aucun ordre.

## 1. Les cinq étages

```
COLLECTE (IA, recherche web)         research/D/snapshot.json + research_log.md   ← hors git
   │  chaque donnée porte sa provenance : publication, consultation, type, contrat, vérification
   ▼
VALIDATION (engine, schema_v2, schema_v3 + modules)
   │  erreurs bloquantes / avertissements ; contrôle du cutoff, de l'indépendance des sources, des probabilités
   ▼
ANALYSE (code déterministe : provenance, macro, crossasset, scenarios, sectors, technicals, portfolio_intel)
   │  niveau de confiance, surprises, écarts de taux, régime, co-mouvements, indicateurs, expositions
   ▼
GÉNÉRATION (view → pdf, markdown)       reports/D/market_intelligence.{json,md,pdf}
   ▼
ÉVALUATION (history, learning)        history/*.csv, ledger/*.jsonl            ← hors git
      historique de prix, registre des anticipations, résolutions, scores (Brier, calibration)
```

Chaque étage a ses propres fonctions pures et ses tests. La configuration (`default_config.toml`, surchargeable) porte les seuils, l'univers d'instruments, les règles d'écarts, de régime et de co-mouvements, et les tailles d'échantillon minimales. On la modifie sans toucher au code.

## 2. Schéma 0.3

Le schéma 0.3 est compatible avec 0.1 et 0.2 : une édition ancienne se valide et se rend toujours, et les blocs absents sont omis. `schema_version: "0.3"` active toutes les règles ci-dessous. Les règles 0.2 restent actives en 0.3.

### 2.1 Édition et horodatages

```json
"edition": {
  "asof": "2026-12-01T08:00:00+01:00",          // cutoff des données (heure d'arrêt)
  "timezone": "Europe/Paris",
  "period_start": "...",                          // début de la période couverte
  "collection": {"started_at": "...", "ended_at": "...", "pages_opened": 41, "budget_pages": 60},
  "produced_at": "..."                            // fin de rédaction du snapshot
}
```

| Règle | Type |
|---|---|
| `collection.started_at` et `ended_at` sont obligatoires en 0.3 | bloquante |
| `started_at` ≤ `ended_at` ≤ `produced_at` | bloquante |
| `ended_at` après le cutoff | avertissement « recherche terminée après le cutoff : données arrêtées à 8h00, publiées plus tard » (normal, mais affiché) |

L'heure de génération du rapport (`generated_at`) et la version du code (`code_version`) sont posées par la CLI, jamais saisies.

L'en-tête ne dit plus « édition de 8h00 ». Il affiche, par exemple : **« Données arrêtées à 8h00 · collecte 8h14–8h25 · rapport généré à 8h27 »**.

### 2.2 Sources

```json
{"id": "RTR-OIL", "title": "Reuters via Yahoo Finance - Oil falls ...", "url": "https://...",
 "kind": "press",                        // official | press | aggregator | calendar | estimate
 "origin": "Reuters",                    // producteur du contenu (facultatif : déduit du titre par la configuration)
 "published_at": "2026-11-30T21:21:00+01:00", "published_precision": "exact",   // exact | date | unknown
 "retrieved_at": "2026-12-01T08:19:00+01:00",
 "read_mode": "verbatim"}                // verbatim | browser | summary
```

| Règle (0.3) | Type |
|---|---|
| `kind`, `retrieved_at` et `read_mode` obligatoires | bloquante |
| `retrieved_at` < `published_at` | bloquante |
| Source publiée après le cutoff et citée par un marché, un fait, un diagnostic ou une valeur réalisée | bloquante (règle point-in-time) |
| Même cas, mais citée ailleurs (agenda, calendrier) | avertissement |
| `read_mode = "summary"` pour une source qui fonde une valeur de marché ou une valeur réalisée | bloquante (« relire le texte brut ») |

L'origine d'une source est `origin` si ce champ est renseigné. Sinon, elle est déduite des motifs de la configuration (`[sources.origin_patterns]` : « Reuters », « Bloomberg », « AFP », « Dow Jones »…). À défaut, c'est l'organisme. **Deux sources de même origine ne sont pas indépendantes.**

### 2.3 Observations de marché

Les champs 0.2 sont conservés. Les ajouts 0.3 portent sur chaque élément de `markets` et de `markets_ext` :

```json
{"instrument": "Brent", "id": "ICE Brent", "value": 90.44, "unit": "$/b",
 "data_type": "settlement",              // close | settlement | fixing | reference_rate | yield_curve |
                                         // bond_yield | spot | future_last | intraday | estimate
 "contract": {"month": "2027-02", "exchange": "ICE"},   // obligatoire si settlement / future_last
 "asof": "2026-11-30T19:30:00+00:00", "asof_precision": "convention",   // exact | convention | date | estimated
 "collected_at": "2026-12-01T08:19:00+01:00",           // par défaut : retrieved_at de la source
 "change_value": -0.44, "change_unit": "%", "change_origin": "published",   // published | computed
 "changes": {"1w": {"value": -2.1, "unit": "%", "origin": "published", "source_id": "..."},
             "1m": {"value": -18.9, "unit": "%", "origin": "published", "source_id": "..."}},
 "verification": {"status": "single_source",     // confirmed | single_source | contradicted | unverified | estimated
                  "checks": [{"source_id": "RTR-OIL2", "value": 90.66, "asof": "...", "agrees": false,
                              "note": "valeur du matin, autre heure"}],
                  "discrepancy": null},
 "extract": "Brent futures settled at $90.44 a barrel",   // extrait court contenant le chiffre
 "source_id": "RTR-OIL", "notes": "..."}
```

| Règle (0.3) | Type |
|---|---|
| `data_type`, `asof_precision` et `verification.status` obligatoires dès qu'une valeur existe | bloquante |
| `contract.month` obligatoire pour `settlement` et `future_last` | bloquante |
| `status = "confirmed"` sans preuve | bloquante : « donnée non vérifiée présentée comme confirmée » |
| `status = "contradicted"` sans `discrepancy` | bloquante. Le code ne choisit jamais : la valeur primaire est affichée avec la mention « écart documenté » et la valeur divergente |
| `change_origin = "computed"` | rendu « calculé » ; avertissement si la base n'est pas décrite (`comparison_basis`) |
| `extract` absent, ou valeur introuvable dans l'extrait | avertissement |
| Changement de contrat par rapport à la veille (historique local) | avertissement « rupture de série » ; la variation n'est pas chaînée |

Une confirmation exige l'une de ces deux preuves :
- la source primaire est `official` ;
- au moins deux **origines indépendantes** sont d'accord dans la tolérance de la configuration.

**Niveau de confiance** : il est calculé par `provenance.confidence`, jamais saisi.

| Niveau | Conditions |
|---|---|
| élevée | source officielle à l'heure exacte ou conventionnelle, ou au moins deux origines indépendantes concordantes |
| faible | donnée estimée, non vérifiée, contradictoire ou lue en résumé, ou agrégateur seul avec une heure estimée |
| moyenne | tous les autres cas |

Les raisons du niveau sont conservées et affichées.

**Classe de donnée** affichée : officielle, agence, agrégateur, estimée ou non vérifiée, déduite de `kind` et du statut.

**Simultanéité** : `provenance.time_alignment` calcule l'écart maximal entre les heures d'observation (en UTC). Toute comparaison (météo, barres, co-mouvements, écarts de taux) qui dépasse la tolérance (6 h par défaut) est signalée.

### 2.4 Surprises macroéconomiques : `releases`

```json
{"id": "EZ-HICP-FLASH-2026-11", "indicator": "Inflation (IPCH, estimation rapide)", "zone": "Zone euro",
 "period": "2026-11", "status": "published",           // published | upcoming
 "released_at": "...", "scheduled_at": null, "source_id": "EUROSTAT",
 "unit": "%", "decimals": 1,
 "actual": 4.1, "previous": 4.0, "revised_previous": null,
 "consensus": {"value": 4.2, "source_id": "PRESS-X", "asof": "...", "range": [4.0, 4.3]},
 "higher_means": "plus d'inflation, pression sur la BCE",
 "importance": "high", "why_it_matters": "...", "sensitive_assets": ["Bund 2 ans", "EUR/USD"],
 "priced_in": {"text": "...", "source_ids": ["..."]},
 "reaction": {"text": "...", "source_ids": ["..."], "window": "11h00-11h30"},
 "interpretation": {"kind": "interpretation", "text": "...", "source_ids": ["..."]}}
```

**Ce que calcule le code** (`macro.surprise`) :
- **surprise** = réalisé − consensus ;
- **variation sur la période** = réalisé − précédent, ou précédent révisé s'il existe.

Les deux sont affichées **séparément**, avec la mention « calculé ». Une amélioration par rapport au mois précédent n'est pas une surprise. Ne compte que l'écart avec ce que le marché attendait.

**Règles :**
- `published` : la valeur réalisée et `released_at` ≤ cutoff sont obligatoires.
- Valeur réalisée tirée d'une source non officielle : avertissement.
- Le consensus doit avoir une source et être daté avant la publication.
- `upcoming` : pas de valeur réalisée, et un consensus si disponible.
- La garde anti-recommandation s'applique à tous les textes.

### 2.5 Cross-asset : `markets_ext`, écarts calculés, régime, co-mouvements, lectures

- **`markets_ext`** : instruments facultatifs de la configuration (`[instruments.extended]`). On y trouve :
  - actions : Dow Jones, Russell 2000, DAX, Nikkei 225, Hang Seng, CSI 300, Kospi ;
  - taux : Treasury 30 ans ;
  - devises : DXY, USD/JPY, GBP/USD ;
  - matières premières : argent, gaz naturel, cuivre ;
  - volatilité : VIX ;
  - crédit : écarts de crédit IG et HY US.

  Le schéma et les règles de provenance sont ceux de `markets`. Un instrument non collecté apparaît dans la ligne de couverture de la partie 3 (« non collecté »), jamais inventé.
- **Écarts calculés** (`crossasset.derived`) : pente US 2-10 ans, écart Treasury 10 ans − Bund 10 ans, écart 2 ans US − Allemagne… Chaque écart est défini dans la configuration et calculé seulement si les deux valeurs existent. Il est affiché avec la mention « calculé » et l'écart d'heure entre les deux observations.
- **Régime de marché** (`crossasset.regime`) : une règle transparente de la configuration, appliquée aux signes affichés (actions, VIX, crédit, dollar, taux). Le résultat (« appétit pour le risque », « aversion au risque », « mixte », « indéterminé ») est toujours présenté avec ses entrées et la mention « règle descriptive, non prédictive ».
- **Co-mouvements** (`crossasset.comovements`) : configurations définies dans la configuration, par exemple « révision monétaire restrictive » = 2 ans ↑, dollar ↑, or ↓. Pour chacune, le code dit :
  - si elle est observée : oui, partielle, non ou indéterminée ;
  - si les mouvements sont concomitants, d'après l'écart d'heures ;
  - si elle est cohérente statistiquement, ce qui demande une corrélation sur l'historique local d'au moins `min_points`. Sinon, la mention est « historique insuffisant (n = …) ».

  **C'est une corrélation observée, jamais une causalité.**
- **Lectures** (`cross_asset.readings`), écrites par l'IA. Chaque lecture a un `kind` :
  - `correlation` : constat chiffré ;
  - `attributed` : explication d'une source citée ;
  - `hypothesis` : hypothèse au conditionnel, avec des explications alternatives obligatoires dans `alternatives`.

### 2.6 Risques et scénarios

Chaque risque garde `title`, `trigger` et `invalidation` (règles 0.2). Il gagne un bloc `scenarios` :

```json
"scenarios": {
  "central":   {"hypothesis": "...", "catalysts": ["..."], "triggers": [{"indicator": "Emploi US (NFP)", "condition": "> consensus"}],
                "horizon": "jusqu'au FOMC du 9/12", "horizon_end": "2026-12-09", "assets": ["UST 2Y", "USD", "Or"],
                "impacts": "...", "confirmations": ["..."], "invalidation": "...",
                "probability": 55, "rationale": "...", "source_ids": ["..."]},
  "favorable": {...}, "adverse": {...}
}
```

| Règle (0.3) | Type |
|---|---|
| Les trois scénarios sont obligatoires, chacun avec au moins un déclencheur mesurable, une invalidation et un `horizon_end` postérieur à l'édition | bloquante |
| Probabilités : toutes ou aucune ; entiers de 0 à 100 ; somme exactement égale à 100 ; justification d'au moins 20 caractères pour chacune | bloquante |
| Aucune probabilité n'est inventée pour faire quantitatif : sans base raisonnable, elles restent vides et le rapport l'indique | règle du prompt |
| Garde anti-recommandation sur tous les textes | bloquante |

### 2.7 Secteurs et opportunités

- **`sectors`**, une entrée par secteur d'intérêt, prise dans la liste de la configuration :
  - catalyseurs et risques ;
  - performance relative (texte sourcé) ;
  - flux et volumes (facultatif) ;
  - sociétés les plus exposées ;
  - nature : `structurel`, `conjoncturel` ou `indetermine`, avec sa justification.
- **`opportunities`** :
  - `{"status": "none", "statement": "Aucune configuration ... aujourd'hui"}` ;
  - ou `{"status": "some", "items": [...]}`. Chaque élément porte : actif, hypothèse de marché, mouvement attendu (`expected_move` : `hausse` ou `baisse`), niveau de référence, conditions, risques, invalidation, `horizon_end`, sources.

Le libellé du rapport est toujours « hypothèse de marché, pas une recommandation ». La garde anti-recommandation s'applique.

### 2.8 Portefeuille

Le principe est inchangé : `inaccessible` par défaut, aucune connexion IBKR. Un relevé fourni par l'utilisateur est validé, puis analysé par `portfolio_intel` :

**Contrôles :**
- âge maximal (`[portfolio] max_age_days`) ;
- conversion des devises par des taux sourcés (`fx_rates`) : sans eux, pas de poids et un avertissement. On n'additionne plus des devises différentes.

**Expositions calculées :**
- par devise, secteur et classe d'actifs ;
- concentration : 5 premières lignes et indice HHI ;
- sensibilité aux taux, si les durations sont fournies ;
- lien avec les actifs cités par les scénarios.

La partie 5 distingue toujours quatre registres : **analyse de marché**, **analyse de portefeuille**, **hypothèse de marché**, et **recommandation : aucune**.

### 2.9 Historique et apprentissage

- **`history/`** (hors git), un CSV par instrument. Colonnes :
  - `date`, `close`, `high`, `low`, `volume` ;
  - `unit`, `data_type`, `contract` ;
  - `source`, `origin` (`edition`, `user_csv` ou `official`), `collected_at`.

  L'alimentation vient de chaque édition réelle (CLI) ou d'un import CSV (`market-intelligence-history import`). Un changement de contrat ou de type de donnée marque une **rupture** : les indicateurs ne traversent jamais une rupture.
- **`ledger/forecasts.jsonl`** (hors git) : chaque scénario de chaque édition, avec :
  - l'identifiant `AAAA-MM-JJ:r<risque>:<scénario>` ;
  - la probabilité ;
  - les déclencheurs et l'invalidation ;
  - `horizon_end` ;
  - les niveaux de référence des marchés.

  Chaque opportunité y est aussi enregistrée. L'écriture est idempotente.
- **`resolutions`** dans le snapshot du jour : l'IA résout les anticipations échues, avec l'issue observée et ses sources. Le code ne devine jamais une issue.
- **`learning.score`** calcule :
  - le score de Brier multi-classes ;
  - la log-loss ;
  - le taux de réalisation du scénario le plus probable ;
  - la calibration par tranche de probabilité.

  Ces mesures ne sont publiées qu'à partir de `min_resolved` résolutions (20 par défaut). En dessous, le rapport dit « échantillon insuffisant (n = …) : aucune conclusion ».
- **`learning.evaluate_hypotheses`** calcule le rendement hypothétique de chaque hypothèse de marché à l'horizon, à partir de l'historique local :
  - coûts déduits (`cost_bps`) ;
  - taux de réussite ;
  - volatilité ;
  - drawdown maximal.

  Avec le même seuil d'échantillon. **Le système ne prétend jamais « apprendre » sans mesure.**

### 2.10 Journal de collecte

`collection.log` dans le snapshot : `[{"url", "at", "status", "note"}]`. Le statut vaut `ok`, `failed`, `paywall`, `not_found`, `stale`, `summary_only` ou `blocked`.

La partie 6 l'affiche, avec les instruments non collectés, dans « Limites des données ».

## 3. Configuration (`src/market_intelligence/default_config.toml`)

Elle est surchargée par `--config chemin.toml` ou par la variable `MI_CONFIG`. Les deux fichiers sont fusionnés en profondeur. Sections :

- `[time]`, `[verification]`, `[sources]` : origines et tolérances ;
- `[instruments.extended.<code>]` : univers étendu ;
- `[[derived]]` : écarts calculés ;
- `[regime]`, `[[comovements]]` ;
- `[history]` et `[ledger]` : dossiers, seuils, coûts ;
- `[sectors]`, `[portfolio]`, `[report]`.

## 4. Nouvelle structure du rapport

| Partie | Contenu | Sections de la méthode reprises |
|---|---|---|
| 1. Tableau de bord | En-tête horodaté ; diagnostic ; régime de marché ; météo ; tuiles regroupées (actions ; taux et devises ; matières premières) avec heure et niveau de confiance ; événement majeur ; valeurs et secteurs à surveiller | §1 Synthèse (diagnostic) ; §2 Tableau des marchés (tuiles) |
| 2. Intelligence macroéconomique | Tableau des publications (réalisé, consensus, précédent ou révisé, surprise, lecture) ; analyse par zone et par thème ; publications à venir avec consensus | §3 Analyse macro |
| 3. Analyse cross-asset | Mouvements du jour (faits de la synthèse) ; marchés étendus par classe d'actifs ; écarts calculés ; simultanéité des observations ; co-mouvements ; lectures (corrélation, attribution, hypothèse) ; indicateurs techniques si l'historique suffit | §1 Synthèse (faits) |
| 4. Risques et scénarios | Trois trajectoires par risque, probabilités justifiées, déclencheurs, horizon, invalidation ; signal transversal ; suivi des anticipations (échues, résolues, scores) | §4 Risques |
| 5. Secteurs, valeurs et portefeuille | Secteurs ; valeurs à suivre ; opportunités ou « aucune » explicite ; sensibilités par scénario ; portefeuille ou « IBKR non accessible » | §7 Portefeuille |
| 6. Agenda, sources et limites | Agenda avec consensus ; tableau de provenance des marchés (type, heure d'observation et de collecte, source, origine, vérification, confiance, notes) ; sources par classe avec publication et consultation ; journal de collecte et limites | §2 Tableau des marchés (détail) ; §5 Agenda ; §6 Sources |

Le nombre de pages n'est pas fixé : une partie commence sur une nouvelle page s'il reste peu de place. Les blocs indisponibles sont signalés en une ligne, jamais remplis artificiellement.

## 5. Modules et responsabilités

| Module | Étage | Contenu |
|---|---|---|
| `config.py` + `default_config.toml` | transverse | Chargement, fusion, valeurs par défaut |
| `provenance.py` | validation / analyse | Origines, indépendance, confiance, classe, simultanéité, règles point-in-time |
| `schema_v3.py` | validation | Orchestration des règles 0.3 |
| `macro.py` | validation / analyse | Publications, surprises |
| `crossasset.py` | validation / analyse | Marchés étendus, écarts calculés, régime, co-mouvements, lectures |
| `scenarios.py` | validation / analyse | Trois trajectoires, probabilités |
| `sectors.py` | validation / analyse | Secteurs, opportunités |
| `technicals.py` | analyse | Indicateurs en fonctions pures (MM, RSI de Wilder, MACD, ATR, volatilité historique, momentum, force relative, supports et résistances, drawdown) |
| `history.py` | évaluation | Historique local, import CSV, ruptures |
| `portfolio_intel.py` | analyse | Expositions, conversions, concentration, liens avec les scénarios |
| `learning.py` | évaluation | Registre, résolutions, scores, rendement hypothétique |
| `view.py`, `pdf.py`, `markdown.py` | génération | Six parties, modèle commun |
| `cli.py` | orchestration | Génération, `generated_at`, enregistrement de l'historique et du registre, sous-commandes `history` et `eval` |

Dépendances : bibliothèque standard, `reportlab`, et `tzdata` sous Windows. Pas de pandas ni de numpy dans le paquet.

## 6. Ce qui reste interdit

- Appels réseau depuis le code, API (FRED, SEC, Reuters…), clés, comptes, scraping, contournement de paywall.
- Connexion à IBKR, ordres, recommandations d'achat ou de vente, « signaux » transformés en ordres.
- Probabilités ou chiffres inventés ; causalité affirmée sans source.
- Éditions réelles, historique de prix et registre des anticipations dans le dépôt public.
