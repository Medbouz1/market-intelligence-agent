# Contrat de données

Formats échangés entre les étapes de l'[architecture](ARCHITECTURE.md), tels que le code les écrit et les contrôle :
- le **magasin brut** : les documents reçus, jamais réécrits ;
- le **bundle** : le résultat de la collecte ;
- le **snapshot** : le fichier qui contient une édition, format central de toute la chaîne.

Les ordres et les réponses de la couche IA sont dans [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md). Les règles du snapshot, champ par champ, sont dans [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) §4.

> **Statut.** Tout ce qui suit est implémenté et testé, sauf ce qui est marqué « à faire ». Schémas : 0.1 à 0.6.

## 1. Règles communes

**Horodatage.**
- Toute heure est écrite en ISO 8601 avec son décalage. Le code compare en UTC et affiche en heure de Paris. Les changements d'heure viennent de la base de fuseaux (`zoneinfo`).
- Une donnée porte jusqu'à six instants :

| Instant | Champ | Sens |
|---|---|---|
| observation | `asof` (snapshot), `observed_at` (bundle) | heure à laquelle la valeur était vraie sur le marché |
| précision | `asof_precision` | `exact`, `convention`, `date`, `estimated` |
| publication | `published_at` + `published_precision` | heure à laquelle la source a rendu l'information publique |
| consultation | `retrieved_at` | heure de lecture |
| arrêt des données | `edition.asof` | rien d'observé ou de publié après ne fonde une valeur, un fait ou une analyse |
| génération | `generated_at` | heure de production du rapport, posée par le code |

**Heure d'arrêt et collecte.** La collecte automatique commence à l'heure d'arrêt ou après ; plus tôt, elle est refusée. `retrieved_at` est donc postérieur à l'arrêt. La règle point-in-time (ne garder que ce qui était connu à l'arrêt) repose sur l'observation, la publication et le millésime, jamais sur l'heure de lecture. L'avertissement « recherche terminée après le cutoff » ne concerne plus que les éditions manuelles. La période est [début, arrêt[ : une publication prévue à l'heure d'arrêt exacte est à venir dans l'édition du jour, publiée dans la suivante.

**Identifiants.**

| Objet | Forme |
|---|---|
| édition | `AAAA-MM-JJ_HHMM` (jour et heure d'arrêt, Paris) |
| bundle | `AAAA-MM-JJ_HHMM_<8 hexadécimaux>` |
| document brut | empreinte SHA-256 du contenu |
| source du snapshot | `<source_id>-<8 premiers hexadécimaux de l'empreinte>` : une par document |
| source lue par la session | `<ORIGINE>-<8 premiers hexadécimaux de l'empreinte de l'extrait archivé>` |
| appel d'IA | `call_id` |

**Rien n'est écrasé.** Un document brut est immuable. Une révision est une nouvelle observation, avec son millésime (`vintage`). Une seconde collecte produit un nouveau bundle.

**Indisponible plutôt qu'inventé.** Une valeur absente vaut `null`, avec `status = "unavailable"` et sa cause dans `notes`.

## 2. Magasin brut

- `raw/<2 premiers caractères>/<empreinte>.<extension>` : le contenu reçu, tel quel.
- `raw/<2 premiers caractères>/<empreinte>.meta.json` : URL, statut HTTP, type, en-têtes utiles, heure de lecture, collecteur, taille. Pour une page lue par la session : seuls les extraits sont archivés, avec `capture: "session_extract"`.
- Un contenu identique n'est écrit qu'une fois. À la lecture, l'empreinte est vérifiée.
- Taille maximale d'un document : `[collect] max_bytes` (8 Mo).
- Commande d'édition : dossier `raw/`. Commande `market-intelligence-collect` seule : `[collect] raw_dir` (`research/raw`).

**Conservation.** Règle : 13 mois, et plus longtemps pour un document lié à une anticipation non résolue. À faire : aucun code ne l'applique, la suppression est manuelle ([OPERATIONS.md](OPERATIONS.md) §10). Les documents de presse ou sous conditions servent à l'audit interne : jamais publiés, ni versionnés, ni joints au rapport.

## 3. Bundle de collecte (version 1)

Un fichier JSON par exécution. Valeurs fictives dans l'exemple.

```json
{
  "bundle_version": "1",
  "bundle_id": "2030-01-08_0800_9f2c1a7b",
  "edition": {"date": "2030-01-08", "asof": "2030-01-08T08:00:00+01:00", "timezone": "Europe/Paris"},
  "run": {"started_at": "…", "ended_at": "…", "code_version": "0.1.0", "config_hash": "sha256:…"},
  "collectors": [
    {"id": "ust_par_yield", "version": "1", "status": "ok", "source_id": "UST-YIELD", "critical": true,
     "instruments": ["UST 2Y"], "errors": [], "notes": [], "documents": 1, "observations": 250,
     "series": 0, "headlines": 0, "calendar": 0, "statistics": 0}
  ],
  "documents": [
    {"sha256": "…", "url": "https://…", "source_id": "UST-YIELD", "title": "Organisme - titre",
     "publisher": "…", "origin": "…", "kind": "official", "published_at": "…", "published_precision": "exact",
     "retrieved_at": "…", "http_status": 200, "content_type": "application/xml", "collector": "ust_par_yield"}
  ],
  "observations": [
    {"instrument": "UST 2Y", "value": 1.11, "unit": "%", "data_type": "yield_curve", "contract": null,
     "observed_at": "…", "asof_precision": "convention", "published_at": "…", "published_precision": "exact",
     "vintage": "2030-01-07", "extract": "<extrait exact>", "document": "…", "collector": "ust_par_yield"}
  ],
  "series": [], "headlines": [], "calendar": [], "statistics": [],
  "log": [{"url": "https://…", "at": "…", "status": "ok", "collector": "ust_par_yield", "note": null}],
  "checks": []
}
```

| Liste | Contenu |
|---|---|
| `observations` | une valeur de marché à une heure. Yahoo ajoute `ticker`, `delay_minutes`, `reference` (clôture précédente et sa preuve), `flags` |
| `series` | une série de prix ou un panneau de membres : ce qu'il est et le document qui contient les lignes. Jamais les lignes |
| `headlines` | un communiqué officiel (titre, heure, lien), ou un titre de presse relayé par Yahoo (`kind: "lead"`, piste de recherche) |
| `calendar` | un rendez-vous ; Yahoo ajoute les valeurs (`actual`, `expected`, `previous`, `revised`) et les résultats de sociétés |
| `statistics` | une statistique officielle (Eurostat), avec période, millésime et valeur précédente |
| `log` | une ligne par appel, échecs compris ; les membres des indices tiennent en une ligne |
| `checks` | recoupements déclarés. Aucun collecteur n'en produit aujourd'hui |

Statut d'un collecteur : `ok`, `partial`, `failed`, `skipped`. Statut d'une ligne du journal : liste `provenance.LOG_STATUSES`.

**Contrôles bloquants** (`collect/bundle.py`) :
- version, identifiant, date d'édition et fenêtre de collecte cohérents ; collecte jamais commencée avant l'arrêt ;
- chaque document existe dans le magasin, avec la bonne empreinte, et a été lu dans la fenêtre, après sa publication ;
- l'extrait figure mot pour mot dans le document. La valeur d'une observation et d'une statistique, le titre d'un communiqué, le titre et la date d'un rendez-vous figurent dans l'extrait ;
- instrument, unité, type de donnée et échéance connus de la configuration : un collecteur n'élargit jamais l'univers ;
- un élément postérieur à l'arrêt porte `after_cutoff` : il reste dans le bundle, inutilisé ;
- un recoupement porte sur le même instrument, le même type et le même jour ; `agrees` est recalculé.

Un élément refusé est écarté et nommé dans les erreurs de son collecteur. Les autres continuent.

## 4. Du bundle au snapshot

`normalize.py` et ses modules (`normalize_*`). **Calculé** : le code calcule le champ, aucun collecteur ne le déclare.

| Champ du snapshot | Règle |
|---|---|
| `edition.period_start` | heure d'arrêt de la dernière édition antérieure sortie (complète ou dégradée) ; à défaut, 8 h le jour ouvré précédent, et `edition.previous_edition` vaut `false` |
| `edition.collection` | fenêtre réelle, journal, nombre de documents lus |
| observation retenue | première entrée de `[collect.priority]` dont l'observation n'est pas périmée ; sans liste : la plus récente, officielle d'abord |
| `markets[]`, `markets_ext[]` | `value`, `unit`, `data_type`, `contract`, `asof`, `asof_precision`, `extract`, `source_id`, `collector`, `delay_minutes` |
| `status` | **calculé** d'après `data_type` : `yield_curve`, `bond_yield`, `reference_rate` donnent `reference` ; `fixing` donne `fixing` ; `close`, `settlement` donnent `close` ; `spot`, `future_last`, `intraday` donnent `delayed` |
| `change_value` | **calculé** depuis l'observation précédente de même type et de même échéance (historique local, bundle, série archivée). `comparison_basis` donne la date. Plus de 3 jours ouvrés d'écart, ou aucune observation : `null`, avec la raison |
| `changes.1w`, `changes.1m` | **calculé** de la même façon, à 7 jours et à un mois |
| `verification` | **calculé** : `contradicted` si un recoupement est hors tolérance, avec l'écart ; `confirmed` si la source est officielle ou si deux origines indépendantes concordent ; sinon `single_source` |
| instrument sans valeur | `null`, `unavailable`, cause dans `notes` (licence non prise, source en échec, donnée périmée, publiée trop tard) ; les 12 instruments du tableau restent présents |
| `sources[]` | une par document cité, `read_mode = "verbatim"`, `document` = empreinte complète |
| `releases[]` | statistiques officielles, complétées par l'agenda de Yahoo. La valeur officielle l'emporte ; un consensus ne compte que s'il a été archivé avant la publication, deux heures au plus après l'arrêt (au-delà, l'édition est « reconstituée » : dernière lecture d'un bundle antérieur faite avant l'arrêt) |
| `events[]`, `agenda[]` | calendriers (Eurostat, Yahoo) : les trois rendez-vous les plus importants, puis cinq autres. L'heure est « vérifiée » seulement si la source la donne |
| `headlines[]` | communiqués officiels de la période, 12 au plus (`[normalize] max_headlines`). Les titres de presse de Yahoo n'y entrent jamais |
| `morning[]` | instruments de `[normalize] morning` qui ont une valeur, six au plus, jamais un des 12 |
| `quant` | calculé ensuite par `quant.build` à partir des séries archivées ([METHODE_QUANT.md](METHODE_QUANT.md)) |
| `portfolio` | toujours `{"status": "inaccessible"}` : la chaîne ne se connecte jamais à IBKR |
| `synthetic` | toujours `false` |

**Préférences par défaut.** Taux américains, allemands, britanniques et japonais : source officielle seulement. EUR/USD : cours au comptant de Yahoo, sinon taux de référence de la BCE. Autres instruments : Yahoo.

**Péremption.** 3 jours ouvrés par défaut ; 1 pour un cours en séance ; 4 pour les gilts et les JGB (`[instruments.staleness]`).

**Historique.** `seed_history` ajoute les séances des séries archivées et les observations officielles antérieures : une série par instrument, type de donnée et échéance ([DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) §7.1).

**Ensuite.** La recherche (étape 3) peut ajouter un consensus à une publication, une raison à une valeur en mouvement, des sources et des lignes de journal. La rédaction (étape 6) ajoute les blocs écrits.

## 5. Schémas 0.4 à 0.6, tels qu'implémentés

Chaque version est un sur-ensemble de la précédente. Les snapshots 0.1 à 0.5 sont toujours validés et rendus (tests de non-régression, démonstrations dans `examples/`).

| Version | Ajout | Contenu |
|---|---|---|
| 0.4 | `edition.production` | `pipeline`, `mode`, `bundle_id`, `stages[]`, `missing[]` |
| 0.4 | `sources[].document` | empreinte du document brut (obligatoire en automatique) |
| 0.4 | `markets[].collector`, `markets_ext[].collector` | collecteur de la valeur (obligatoire en automatique) |
| 0.4 | `headlines[]` | communiqués officiels, cités tels que publiés |
| 0.4 | `[instruments.extended_v4]` | 13 instruments de plus : Bund 30 ans, gilts, JGB, HYG, LQD, quatre de la bande du matin |
| 0.4 | règle du mode dégradé, validation des données seules (`stage="data"`) | ci-dessous |
| 0.5 | `edition.production.ai` | `mode`, `calls`, `cost_usd`, `models` ; `budget_day_usd` pour un fournisseur payant |
| 0.5 | `extraction` | `{call_id, task, task_version}` sur un élément venu de l'IA |
| 0.5 | `category` | sur `summary[]`, `macro[]`, `headlines[]` ; décidée par le code ([ARCHITECTURE.md](ARCHITECTURE.md) §6) |
| 0.6 | `quant` | `horizons`, `sparklines`, `curves`, `rotation`, `styles`, `breadth`, `movers`, `ideas` ([TRADING_IDEAS.md](TRADING_IDEAS.md)), `volatility`, `correlations`, `technicals`, `earnings`, `meta` |

Une édition automatique sort en 0.6. Le plan initial prévoyait en 0.6 trois blocs (`curves`, `sector_indices`, `constituents`) : ils sont remplacés par le bloc unique `quant`.

```json
"production": {
  "pipeline": "automated", "mode": "degraded", "bundle_id": "2030-01-08_0800_9f2c1a7b",
  "stages": [{"name": "collect", "status": "ok", "started_at": "…", "ended_at": "…", "note": null}],
  "missing": [{"block": "markets", "items": ["Gold"], "reason": "source_unavailable"},
              {"block": "key_event", "reason": "grounding_rejected"}],
  "ai": {"mode": "session", "calls": 2, "cost_usd": 0.0, "models": ["…"]}
}
```

- `pipeline` : `automated`, ou `assistant` pour une édition manuelle qui porte ce bloc.
- `mode` : calculé (`finalize_mode`). `failed` si la collecte, la normalisation ou le contrôle des données est en échec, ou sans valeur de marché ; `degraded` si `missing` contient une entrée ; `complete` sinon.
- `stages[]` : les étapes 1 à 6, recopiées au contrôle final. L'étape 7 s'y ajoute quand elle a refusé les textes, avec la cause. Les étapes 7 à 9 sont suivies dans `state.json`.
- `missing[]` : `block`, `items` (facultatif), `reason`. Les valeurs de `reason` et leur sens sont dans [OPERATIONS.md](OPERATIONS.md) §8.

**Règle du mode dégradé.** Dans une édition automatique ou dégradée, chaque bloc écrit est présent, ou nommé dans `missing`. Un bloc absent sans entrée reste une erreur bloquante. Les blocs de données gardent toutes leurs règles. Blocs écrits : `events`, `summary`, `macro`, `diagnostic`, `key_event`, `risks`, `cross_asset`, `cross_signal`, `sectors`, `opportunities`, `morning`, `watchlist`.

**Validation par étape.**
- Étape 4 : `engine.validate(data, stage="data")` (0.3 et suivants) ignore les blocs écrits.
- Étape 7 : validation complète, catégories, extraction, bloc `quant`, garde anti-recommandation.

**Rendu.** Édition dégradée : bandeau en page 1, causes en tête des « Limites des données » (partie 6). Édition 0.6 : mise en page finale ([DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) §4.18).

## 6. Évolution du contrat

- Toute modification du snapshot passe par une version de schéma, des tests de non-régression sur les versions antérieures et une note dans [CHANGELOG.md](../CHANGELOG.md).
- Une rupture exigerait un outil de migration testé. Elle n'est jamais silencieuse.
- Le bundle a sa propre version. Un bundle d'une version inconnue est refusé.
