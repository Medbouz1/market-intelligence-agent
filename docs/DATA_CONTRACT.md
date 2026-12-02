# Contrat de données

Ce document fixe les formats échangés entre les étapes de l'[architecture cible](ARCHITECTURE.md). Il y en a trois :
- le **bundle de collecte** : nouveau ; sortie de la collecte, entrée de la normalisation ;
- le **snapshot** : existant, contrat central. Le schéma 0.3 est décrit dans [ARCHITECTURE_CIBLE.md](ARCHITECTURE_CIBLE.md) et [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) ;
- les **entrées et sorties des tâches d'IA** : voir [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md).

> **Statut.** Le snapshot 0.3 est implémenté et testé. Le reste est une **cible** ; rien n'est implémenté : bundle, magasin brut, normalisation et schéma 0.4 (phase 2), schéma 0.5 (phase 3), schéma 0.6 (phase 4).

## 1. Règles communes

**Horodatage.**
- Toute heure est écrite en ISO 8601 avec son décalage.
- Le code compare en UTC. L'affichage se fait en heure de Paris (`Europe/Paris`, via `zoneinfo`) ; les changements d'heure sont donc gérés par la base de fuseaux, jamais à la main.
- Une donnée porte jusqu'à six instants distincts :

| Instant | Champ | Sens |
|---|---|---|
| observation | `asof` (marchés), `observed_at` (bundle) | heure à laquelle la valeur était vraie sur le marché |
| précision | `asof_precision` | `exact`, `convention`, `date`, `estimated` |
| publication | `published_at` + `published_precision` | heure à laquelle la source a rendu l'information publique |
| consultation | `retrieved_at` | heure à laquelle le collecteur ou l'assistant l'a lue |
| arrêt des données | `edition.asof` | heure d'arrêt de l'édition ; rien de publié après ne peut fonder une valeur, un fait ou une analyse |
| génération | `generated_at` | heure de production du rapport par le code |

**Heure d'arrêt et collecte.**
- Dans la chaîne automatique, l'exécution démarre à l'heure d'arrêt (8h00, heure de Paris). La collecte a donc lieu après `edition.asof`, et `retrieved_at` est postérieur à l'arrêt. C'est normal.
- Le point-in-time repose sur `published_at` et `asof`, jamais sur `retrieved_at`.
- La période est [début, arrêt[ : une publication prévue à l'heure d'arrêt exacte est à venir dans l'édition du jour, publiée dans la suivante.
- Un consensus à venir lu par la collecte compte s'il l'a été deux heures au plus après l'arrêt (limite de l'« édition reconstituée ») ; sinon, la dernière lecture d'un bundle antérieur faite avant l'arrêt.
- Le code actuel ajoute l'avertissement « recherche terminée après le cutoff » à toute édition dont la collecte finit après l'arrêt (`provenance.check_edition`). Il sera adapté pour `pipeline = "automated"` (phase 2).

**Identifiants.**
- `bundle_id` : `AAAA-MM-JJ_HHMM_<8 caractères hexadécimaux>`.
- `source_id` : identifiant stable d'une source, fixé dans la configuration des collecteurs (exemple : `UST-YIELD`).
- Document brut : empreinte SHA-256 de son contenu.
- Source du snapshot (`sources[].id`) : une par document, `<source_id>-<8 premiers caractères hexadécimaux de l'empreinte>`. Une même source peut fournir plusieurs documents, par exemple les courbes nominale et réelle du Trésor américain. Avec `id` = `source_id`, la validation actuelle refuserait le second (« Source en double »).
- Appel d'IA : `call_id`.
- Chaque donnée garde le lien vers le document qui la prouve.

**Rien n'est écrasé.**
- Un document brut est immuable.
- Une révision de statistique est une nouvelle observation, avec son millésime (`vintage`).
- Une seconde collecte du même jour produit un nouveau bundle.

**Indisponible plutôt qu'inventé.**
- Une valeur absente reste `null`, avec `status = "unavailable"`.
- Sa cause est écrite : dans le journal de collecte si la source a échoué ; dans `notes` (« non collecté ») si la donnée demande une licence qui n'est pas prise.
- Une donnée absente est montrée comme absente. Elle n'est jamais remplacée.

## 2. Magasin brut

**Rangement.** Dossier `raw/` hors git :
- nom du fichier : `raw/<2 premiers caractères de l'empreinte>/<empreinte>.<extension>` ;
- un fichier de métadonnées JSON par document : URL, statut HTTP, type de contenu, en-têtes utiles, heure de consultation, collecteur, taille.

**Règles.**
- Ajout seul : un contenu identique n'est écrit qu'une fois.
- Taille maximale par document fixée en configuration.
- Conservation : 13 mois par défaut, configurable. Les documents liés à une anticipation non résolue sont gardés jusqu'à sa résolution.
- Les documents de presse ou sous licence servent à l'audit interne seulement. Ils ne sont jamais publiés, ni versionnés, ni joints au rapport.

## 3. Bundle de collecte (version 1)

Sortie de l'étape ① et entrée de l'étape ②. Un fichier JSON par exécution, à côté du snapshot de l'édition. Dans l'exemple, la source `UST-YIELD` fournit deux documents : la courbe nominale et la courbe réelle.

```json
{
  "bundle_version": "1",
  "bundle_id": "2026-12-03_0800_9f2c1a7b",
  "edition": {"date": "2026-12-03", "asof": "2026-12-03T08:00:00+01:00", "timezone": "Europe/Paris"},
  "run": {"started_at": "2026-12-03T08:00:04+01:00", "ended_at": "2026-12-03T08:06:30+01:00",
          "code_version": "...", "config_hash": "sha256:..."},
  "collectors": [
    {"id": "ust_par_yield", "version": "1", "status": "ok", "documents": 2, "observations": 3, "errors": []}
  ],
  "documents": [
    {"sha256": "3e7a91c4…", "url": "https://…", "source_id": "UST-YIELD",
     "title": "U.S. Department of the Treasury - Courbe nominale quotidienne",
     "publisher": "U.S. Department of the Treasury", "origin": "U.S. Department of the Treasury", "kind": "official",
     "published_at": "2026-12-02", "published_precision": "date",
     "retrieved_at": "2026-12-03T08:01:12+01:00", "http_status": 200, "content_type": "application/xml",
     "collector": "ust_par_yield"},
    {"sha256": "b52d07e8…", "url": "https://…", "source_id": "UST-YIELD",
     "title": "U.S. Department of the Treasury - Courbe réelle quotidienne", "collector": "ust_par_yield"}
  ],
  "observations": [
    {"instrument": "UST 10Y", "value": 4.12, "unit": "%", "data_type": "yield_curve",
     "contract": null, "observed_at": "2026-12-02T15:30:00-05:00", "asof_precision": "convention",
     "vintage": "2026-12-02", "document": "3e7a91c4…", "extract": "<extrait exact du document>",
     "collector": "ust_par_yield"}
  ],
  "log": [
    {"url": "https://…", "at": "2026-12-03T08:01:12+01:00",
     "status": "ok|failed|paywall|not_found|stale|summary_only|blocked",
     "collector": "ust_par_yield", "note": null}
  ],
  "checks": [
    {"name": "cross_source", "instrument": "UST 10Y", "source_id": "…", "document": "<sha256>",
     "value": 4.12, "asof": "…", "agrees": true, "note": null}
  ]
}
```

**Contrôles du bundle (bloquants).**
- Chaque `document` d'une observation ou d'un recoupement existe dans le magasin brut avec cette empreinte.
- L'`extract` figure tel quel dans le texte du document. La valeur figure dans l'extrait, aux conventions de format près, que le code connaît.
- `retrieved_at` est compris dans la fenêtre `run`. Cette fenêtre commence à l'heure d'arrêt ou après (§1).
- Une observation datée après `edition.asof` reste dans le bundle. Elle est marquée et ne sera pas utilisée.
- Le `data_type` appartient à la liste du schéma 0.3 (`provenance.DATA_TYPES`).
- Les statuts du journal appartiennent à la liste existante du schéma 0.3 (`provenance.LOG_STATUSES`).
- Un instrument absent de la configuration est refusé : le collecteur ne peut pas élargir l'univers seul.
- Un recoupement (`checks[]`) porte sa valeur (`value`), sa source (`source_id`) et son document. Sans valeur, il serait écarté par les règles 0.3 (« sans valeur, non retenu comme preuve ») : il est donc refusé.
- Un recoupement porte sur le même instrument, le même `data_type` et la même date d'observation que l'observation recoupée. Sinon, ce n'est pas un recoupement.
- `agrees` est calculé par le code (`provenance.agrees`, tolérances de la section `[verification]`), jamais déclaré.

## 4. Du bundle au snapshot

La normalisation (②) est du code nouveau (`normalize.py`, phase 2). Elle remplit les champs de données du snapshot 0.3. Elle calcule aussi des champs que l'assistant déclarait jusqu'ici ; ces lignes sont marquées **calculé**. Le code actuel ne fait que **vérifier** ces champs quand ils sont déclarés (`engine`, `schema_v2`, `provenance`) ; il ne les calcule pas.

| Bundle ou origine | Snapshot 0.3 | Règle |
|---|---|---|
| `edition` | `edition.date`, `asof`, `timezone` | recopiés |
| `run.started_at`, `run.ended_at` | `edition.collection.started_at`, `ended_at` | fenêtre réelle, après l'heure d'arrêt (§1) |
| `log` | `edition.collection.log` | même format |
| nombre de documents lus | `edition.collection.pages_opened` | `budget_pages` vient de la configuration |
| `documents[]` | `sources[]` | un élément par document qui fonde une valeur, un recoupement ou un fait. `id` = `<source_id>-<8 premiers caractères de l'empreinte>` (§1) ; `url`, `title` (« Organisme - titre »), `kind`, `origin`, `published_at`, `published_precision`, `retrieved_at` ; `read_mode = "verbatim"` (le code lit le document lui-même) |
| `observations[]` d'un instrument du tableau | `markets[]` | `instrument`, `id` (configuration), `value`, `unit`, `data_type`, `contract`, `asof` = `observed_at`, `asof_precision`, `extract` ; `source_id` = `id` de la source de son document (ligne précédente) |
| `data_type` de l'observation | `markets[].status` | **calculé**, table fixe : `yield_curve`, `bond_yield` et `reference_rate` donnent `reference` ; `fixing` donne `fixing` ; `close` et `settlement` donnent `close`. Les autres types (`spot`, `intraday`, `future_last`, `estimate`) viennent de sources sous licence ou estimées : leur règle sera fixée avec la source. D'ici là, erreur de contrat |
| historique local (`history/`) | `change_value`, `change_unit`, `change_origin`, `comparison_basis` | **calculé** : variation depuis l'observation précédente du même instrument et du même `data_type` dans l'historique local, datée avant l'observation. Unité : `change_unit` de l'instrument (% pour un prix, pb pour un taux). `change_origin = "computed"`. `comparison_basis` donne la date de l'observation précédente. Sans observation précédente : `change_value = null`, et `comparison_basis` le dit (la règle 0.2 exige cette explication). L'historique ne garde que des valeurs `confirmed` ou `single_source` |
| historique local | `changes.1w`, `changes.1m` | **calculé** de la même façon, depuis la dernière observation de même type datée d'au moins 7 jours (`1w`) ou d'un mois civil (`1m`) avant l'observation. `unit` = `change_unit`, `origin = "computed"`, sans `source_id`. `null` si l'historique ne remonte pas assez loin |
| `checks[]` (`cross_source`) | `markets[].verification.checks` | `source_id` (`id` par document), `value`, `asof`, `agrees`, `note` |
| source principale et recoupements | `markets[].verification.status` | **calculé** avec les règles 0.3 : `contradicted` si un recoupement est hors tolérance, avec `discrepancy` (source, valeur, note) ; sinon `confirmed` si la source principale est officielle ou si deux origines indépendantes concordent (`provenance.evidence_origins`) ; sinon `single_source`. Aujourd'hui, `provenance` refuse un statut absent et vérifie un statut déclaré ; il ne le calcule pas |
| instrument du tableau sans observation | `markets[]` | `value = null`, `status = "unavailable"`, `change_value = null`, `notes` : « non collecté » (licence non prise) ou cause de l'échec. Les 12 instruments du tableau restent présents (règle 0.1) |
| observations d'un instrument étendu | `markets_ext[]` | même correspondance, mêmes calculs |
| observations d'une API statistique (②, par exemple Eurostat ou BLS) | `releases[]` | `actual`, `previous`, `revised_previous` (quand le millésime antérieur diffère), `period`, `unit`, `decimals`, `released_at`, `source_id` lus dans la réponse structurée ; `status = "published"` ; `id`, `indicator`, `zone` et `importance` fixés par la configuration. Aucun appel d'IA. `consensus` reste vide : aucune source autorisée ([DATA_SOURCES.md](DATA_SOURCES.md) §5) |
| statistiques extraites par l'IA (③) d'un communiqué archivé | `releases[]` | mêmes champs ; chaque valeur est prouvée par son extrait (contrôle de preuve). Le schéma 0.3 n'a pas de champ d'extrait dans `releases` : l'extrait reste dans la réponse archivée de l'appel d'IA, à laquelle `extraction` renvoie en 0.5. `consensus` seulement s'il vient d'une source autorisée et datée |
| faits extraits par l'IA (③) | dossier de rédaction | chacun avec son extrait prouvé. Ils fondent les éléments `kind = "fact"` de `summary` et `macro`, rédigés à ⑥. Une interprétation n'est retenue qu'attribuée à sa source ; sinon, c'est une `hypothesis` |
| événements extraits par l'IA (③) | `events`, `agenda` | date, titre, sources ; heure marquée vérifiée seulement si la source la donne |
| aucune | `schema_version`, `synthetic = false`, `portfolio` | `portfolio` = `{"status": "inaccessible"}` : la chaîne ne se connecte jamais à IBKR ([SECURITY.md](SECURITY.md)) |

**Blocs écrits exigés.** La validation 0.2 et 0.3 refuse un snapshot sans ces blocs. Chacun est confié à une tâche d'extraction (③) ou de rédaction (⑥). Pour les autres blocs écrits (`morning`, `watchlist`, `cross_signal`, lectures de `cross_asset`, `sectors`, `opportunities`), voir le tableau des tâches de [AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §1. Le bloc `resolutions` n'a pas de tâche : il reste absent des éditions automatiques.

| Bloc exigé | Règle actuelle | Étape | Tâche (nom indicatif) |
|---|---|---|---|
| `events` | trois événements datés | ③ | `extract_events` |
| `summary`, `macro` | éléments `fact` ou `interpretation` sourcés, ou `hypothesis` | ⑥, sur les faits prouvés à ③ | `extract_facts`, puis `write_summary` |
| `diagnostic`, `key_event` | diagnostic sourcé ; `key_event` désigne l'un des trois `events` | ⑥ | `write_diagnostic` |
| `risks` | trois risques avec déclencheur et invalidation | ⑥ | `write_risks` |

**Ce que calcule chaque étape.**
- ② Normalisation : statut de marché, variations depuis l'historique local, statut de vérification (tableau ci-dessus). Rien d'autre.
- ⑤ Analyse des données, par les modules existants : provenance et confiance (`provenance`), surprises macro (`macro`), écarts dérivés, régime et co-mouvements (`crossasset`), indicateurs techniques (`technicals`). Une règle de régime ou un co-mouvement qui demande un instrument non collecté **devra** donner « indéterminé ». Ce n'est pas le comportement actuel : `crossasset` ne répond « indéterminé » que si moins de deux signes sont connus, et « partiel » sinon. L'évolution est prévue en phase 2 ([ARCHITECTURE.md](ARCHITECTURE.md) §4).
- ⑦ Contrôle final : contrôles et analyses des blocs rédigés, c'est-à-dire scénarios, secteurs et hypothèses de marché (`opportunities`), liens entre portefeuille et scénarios (`scenario_links`).
- Aujourd'hui, `engine.build_report` valide tout le snapshot puis calcule tout en une fois. Il devra être scindé entre ⑤ et ⑦ (travail futur).

## 5. Schémas 0.4 à 0.6 : ajouts prévus

Chaque version est un **sur-ensemble** de la précédente. Les snapshots des versions antérieures continuent d'être validés et rendus, avec des tests de non-régression à chaque version. Tous les ajouts sont facultatifs pour une édition de la voie actuelle (assistant).

| Version | Phase | Ajout | Contenu |
|---|---|---|---|
| 0.4 | 2 | `edition.production` : `mode`, `pipeline`, `bundle_id`, `stages`, `missing` | issue de l'édition et trace de la chaîne (ci-dessous) |
| 0.4 | 2 | `sources[].document` | empreinte complète du document brut |
| 0.4 | 2 | `markets[].collector`, `markets_ext[].collector` | collecteur ayant produit la valeur |
| 0.4 | 2 | règle du mode dégradé | ci-dessous |
| 0.5 | 3 | `edition.production.ai` | appels, coût, modèles et budget journalier de l'édition |
| 0.5 | 3 | `*.extraction` sur les éléments extraits par l'IA | `{call_id, task, task_version}` |
| 0.6 | 4 | `curves` | pentes et écarts de courbes. UST et Bund : sources de classe A ; autres pays : selon la source à confirmer ([DATA_SOURCES.md](DATA_SOURCES.md)) |
| 0.6 | 4 | `sector_indices`, `constituents` | rotation sectorielle et largeur de marché. Données sous licence (classe D) : blocs absents sans licence |

Exemple d'édition automatique, avec les ordres de grandeur de la combinaison A de [COST_CONTROL.md](COST_CONTROL.md) §3. Les valeurs sont illustratives. Le bloc `ai` n'existe qu'à partir de 0.5.

```json
"production": {
  "mode": "degraded",
  "pipeline": "automated",
  "bundle_id": "2026-12-03_0800_9f2c1a7b",
  "stages": [
    {"name": "collect", "status": "ok", "started_at": "2026-12-03T08:00:04+01:00",
     "ended_at": "2026-12-03T08:06:30+01:00", "note": null},
    {"name": "normalize", "status": "ok", "started_at": "…", "ended_at": "…", "note": null}
  ],
  "missing": [
    {"block": "markets", "items": ["S&P 500", "Nasdaq 100", "CAC 40", "Euro Stoxx 50", "Gold", "Brent", "WTI"],
     "reason": "not_licensed"},
    {"block": "key_event", "reason": "grounding_rejected"}
  ],
  "ai": {"calls": 46, "cost_usd": 0.82, "models": ["claude-haiku-5-5", "claude-sonnet-5-5"], "budget_day_usd": 2.5}
}
```

**Champs.**
- `mode` : `complete` si `missing` est vide ; `degraded` s'il contient au moins une entrée ; `failed` si le contrat ou la validation des données (④) échoue, ou si aucune valeur de marché n'a été collectée ; seul le diagnostic d'échec est alors rendu.
- `pipeline` : `automated`, ou `assistant` pour la voie actuelle.
- `stages[].name` : `collect`, `normalize`, `extract`, `validate_data`, `analyse`, `write`, `final_check` (étapes ① à ⑦). `stages[].status` : `ok`, `partial`, `failed` ou `skipped`.
- Le rendu (⑧) et l'enregistrement (⑨) ont lieu après l'écriture du snapshot. Ils sont suivis dans le fichier d'état de l'exécution ([OPERATIONS.md](OPERATIONS.md) §2). Une édition n'est terminée qu'après le succès de ⑨.
- `missing[]` : `block` (nom du bloc du snapshot), `items` (facultatif : éléments absents du bloc, par exemple les instruments non collectés), `reason`.

Valeurs de `missing[].reason` :
- `not_licensed` : donnée sous licence, licence non prise ; affichée « non collecté » ;
- `source_unavailable` : source critique indisponible (liste `[collect] critical_sources` de la configuration, phase 2) ;
- `ai_disabled` : IA désactivée (`--no-ai`) ou aucun fournisseur actif ;
- `budget_exceeded` : budget atteint ;
- `provider_unavailable` : fournisseurs indisponibles ;
- `invalid_output` : sortie invalide après réparation ;
- `grounding_rejected` : chiffre non prouvé ;
- `advice_rejected` : garde anti-recommandation ;
- `input_missing` : bloc dont la tâche dépend absent (par exemple `key_event` sans `events`).

**Règle du mode dégradé (0.4).**
- Quand `edition.production.mode = "degraded"`, les blocs écrits deviennent facultatifs : `diagnostic`, `summary`, `macro`, `risks`, `events`, `key_event`, `morning`, `watchlist` et les autres blocs écrits des schémas 0.2 et 0.3.
- Chaque bloc absent figure dans `missing[]`. Un bloc absent sans entrée dans `missing[]` reste une erreur bloquante.
- Les blocs de données (édition, sources, journal, marchés, publications) gardent toutes leurs règles.
- Sans cette règle, le validateur actuel refuserait toute édition sans textes.

**Validation par étape.**
- ④ : un mode de validation limité aux données, à écrire (par exemple `validate(data, stage="data")`). Il applique les règles de l'édition, des sources, du journal de collecte, de `markets`, `markets_ext`, des valeurs de `releases` et du point-in-time. Il ignore les blocs écrits. L'actuel `engine.validate` ne convient pas tel quel : il exige le diagnostic, trois risques, trois événements et `key_event`.
- ⑦ : validation complète (règles 0.1 à 0.3 et règle du mode dégradé), contrôle des chiffres cités, garde anti-recommandation.

**Rendu (phase 3).** Une édition `degraded` affiche :
- le bandeau « ÉDITION DÉGRADÉE » en page 1 ;
- sous le bandeau, une ligne qui nomme les blocs absents ;
- la liste complète, avec les causes, en tête du bloc « Limites des données » de la partie 6 (« Agenda, sources et limites »).

## 6. Évolution du contrat

- Toute modification du snapshot passe par :
  - une version de schéma ;
  - des tests de non-régression sur les exemples de toutes les versions antérieures (0.1, 0.2 et 0.3 aujourd'hui) ;
  - une note dans [CHANGELOG.md](../CHANGELOG.md).
- Une rupture de compatibilité exige un outil de migration testé qui convertit les anciens snapshots. Elle n'est jamais silencieuse.
- Le bundle a sa propre version (`bundle_version`). Un bundle d'une version inconnue est refusé.
