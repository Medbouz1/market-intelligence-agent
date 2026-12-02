# Méthodologie d'apprentissage : registre, résolutions, mesures

Ce document décrit ce que fait réellement le registre des anticipations (`src/market_intelligence/learning.py`) et les règles qui l'entourent. Il se limite au code existant. Les règles d'analyse (scénarios, probabilités) sont dans [METHODOLOGIE_ANALYSE.md](METHODOLOGIE_ANALYSE.md), §7 et §11. Les formats exacts et les contrôles sont dans [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md), §4.10, §4.12, §6.3 et §7.2.

Les règles marquées **(code)** sont appliquées par le code. Les règles marquées **(règle)** relèvent de la discipline de l'agent et de la revue humaine : aucun code ne les vérifie.

## 1. Objet et périmètre

Le registre sert à une seule chose : mesurer, après coup, si les scénarios et les hypothèses de marché publiés étaient bons. Il ne modifie ni le prompt, ni les règles, ni les probabilités. Il ne produit aucun signal et aucun ordre.

Il couvre deux objets :
- les **scénarios** de chaque risque (central, favorable, défavorable), avec leurs probabilités quand elles existent ;
- les **hypothèses de marché** (`opportunities.status = "some"`), avec leur mouvement attendu et leur niveau de référence.

Deux points d'entrée :
- `market-intelligence` enregistre une édition et affiche le bloc « Suivi des anticipations » dans la partie 4 du rapport ;
- `market-intelligence-eval` imprime les anticipations échues, les scores et le rendement hypothétique, sans réseau.

**On ne prétend jamais qu'un système « apprend » sans une mesure objective qui le démontre.** Aujourd'hui, le registre mesure. Il n'apprend pas.

## 2. Ce qui est enregistré

### Quand

- Seulement pour une **édition réelle au schéma 0.3**, validée, sans `--no-record` **(code : `cli._skip_reason`)**.
- Une édition fictive (`synthetic: true`) n'est jamais enregistrée. `learning.record` la refuse aussi. Le paramètre `allow_synthetic` de `learning.record` et de `learning.record_resolutions` n'existe que pour les tests ; la CLI ne le passe jamais. L'option `--allow-synthetic` de la CLI est distincte : elle autorise seulement le rendu d'une édition fictive, jamais son enregistrement **(code)**.
- Les éditions 0.1 et 0.2 ne sont pas enregistrées **(code)**.
- Ordre d'une exécution : rapports écrits, puis historique, puis anticipations et hypothèses, puis résolutions. Si l'enregistrement échoue, la CLI sort en statut 1 alors que les rapports existent déjà.

### Où

- Dossier `[ledger] dir` (défaut `ledger/`, relatif au dossier courant), ou `--ledger-dir`. Trois fichiers JSONL en UTF-8 : `forecasts.jsonl`, `hypotheses.jsonl`, `resolutions.jsonl`.
- `ledger/` est dans le `.gitignore` : le registre n'est jamais publié dans le dépôt.

### Champs écrits

| Fichier | Champs | Clé |
|---|---|---|
| `forecasts.jsonl` (un enregistrement par scénario) | `forecast_id` (`AAAA-MM-JJ:r<risque>:<scénario>`), `edition_date`, `edition_asof` (cutoff), `risk_index`, `risk_title`, `scenario`, `probability` (entier ou `null`), `horizon_end`, `triggers`, `invalidation`, `reference_levels` (`{instrument: valeur}` des entrées valorisées de `markets` et `markets_ext`), `created_at` (`generated_at`, sinon `edition.produced_at`) | `forecast_id` |
| `hypotheses.jsonl` (une ligne par hypothèse de marché) | `hypothesis_id` (`AAAA-MM-JJ:o<n>`), `edition_date`, `asset`, `instrument`, `expected_move`, `reference_level`, `reference_asof`, `reference_data_type`, `reference_contract`, `horizon_end`, `created_at` | `hypothesis_id` |
| `resolutions.jsonl` | `forecast_id`, `group` (`AAAA-MM-JJ:r<risque>`), `outcome`, `resolved_at`, `evidence`, `source_ids`, `recorded_edition` | une issue par groupe |

Les champs `reference_asof`, `reference_data_type` et `reference_contract` ne sont remplis que si `reference_level` est égal à la valeur observée de l'instrument dans l'édition.

Ne sont **pas** enregistrés : le texte de l'hypothèse du scénario, ses catalyseurs, sa justification (`rationale`), ses actifs et ses sources ; la thèse, les conditions et l'invalidation d'une hypothèse de marché ; le détail des sources d'une résolution (seuls leurs identifiants le sont) ; `code_version` ; aucune version de prompt ni aucun modèle.

### Écriture en ajout seul

- Les fichiers sont ouverts en ajout. Le code ne modifie ni ne supprime jamais une ligne **(code)**.
- L'écriture est idempotente par identifiant : une nouvelle exécution de la même édition n'ajoute rien **(code)**.
- Conséquence : si une édition est régénérée avec des scénarios modifiés, l'enregistrement initial est conservé et le nouveau est ignoré (compté « déjà enregistré »).
- Une ligne illisible lève « Registre corrompu » et bloque **(code)**. Une dernière ligne sans saut de ligne est réparée avant l'ajout.
- Le code ne protège pas les fichiers contre une modification manuelle : ni empreinte, ni signature.

## 3. Résolution

### Qui résout, avec quoi

- L'issue est établie par l'**agent qui rédige le snapshot** d'une édition ultérieure, dans le bloc `resolutions`, à partir de faits sourcés. Le code ne devine jamais une issue **(code)**.
- `learning.due` liste les groupes dont le plus lointain `horizon_end` est passé et qui n'ont pas d'issue définitive. Ils sont affichés par `market-intelligence-eval` et dans la partie 4 du rapport.
- Issues possibles : `central`, `favorable`, `adverse` (trajectoire réalisée), `invalidated` (le risque lui-même est invalidé), `unresolved` (issue impossible à établir). Sans preuve : `unresolved` **(règle)**.
- `evidence` (texte) et `source_ids` (sources du snapshot) sont obligatoires sauf pour `unresolved`. La garde anti-recommandation s'applique à `evidence` **(code)**.
- Une seule issue par groupe. Deux issues différentes, dans le snapshot ou face au registre, sont refusées. Un `unresolved` peut être suivi d'une issue définitive ; la ligne `unresolved` reste dans le fichier **(code)**.

### Protection contre le regard vers l'avenir

Ce que le code impose :
- l'anticipation résolue est datée **strictement avant** le jour de l'édition qui la résout (heure de Paris) ;
- `resolved_at` est obligatoire, au plus tard au cutoff de l'édition qui résout, et pas avant le jour de l'anticipation ;
- à l'enregistrement, l'anticipation doit exister dans le registre et `resolved_at` doit suivre **strictement** son émission (`edition_asof`, sinon `created_at`, sinon un jour postérieur à `edition_date`) ;
- une source citée par une résolution et publiée après le cutoff bloque l'édition (`provenance.check_point_in_time`) ;
- aucune résolution de l'édition n'est écrite si une seule est refusée.

Ce que le code n'impose pas :
- il ne vérifie pas que l'issue est juste, ni qu'elle concorde avec les déclencheurs, l'invalidation ou les niveaux de référence enregistrés ;
- il ne vérifie pas que les sources ont été publiées avant `resolved_at` : seulement avant le cutoff. Une source sans date de publication ne produit qu'un avertissement ;
- il accepte une résolution avant `horizon_end` ;
- le bloc « Suivi des anticipations » est calculé sur l'état du registre et de l'historique **au moment de la génération**, pas au cutoff. Une édition ancienne régénérée plus tard inclut donc des résolutions enregistrées après elle ;
- pour les hypothèses de marché, ce bloc utilise l'historique jusqu'au jour de l'édition **inclus** : une clôture datée de ce jour, si elle figure déjà dans l'historique, peut servir de clôture de sortie.

## 4. Mesures calculées

### Scénarios (`learning.score`)

Échantillon noté : les groupes résolus en `central`, `favorable` ou `adverse` dont les trois probabilités sont des entiers de 0 à 100 de somme 100. Les groupes `invalidated` (`n_invalidated`) et ceux résolus sans probabilités (`n_unscored`) sont comptés à part. Les groupes non résolus ou `unresolved` ne sont pas notés.

Notations : `N` groupes notés ; `p_k` la probabilité en % du scénario `k` ∈ {central, favorable, adverse} ; `o_k` = 1 si `k` s'est réalisé, 0 sinon.

| Mesure | Formule | Lecture |
|---|---|---|
| Score de Brier multi-classes | `(1/N) × Σ_groupes Σ_k (p_k/100 − o_k)²` | 0 = parfait ; 2 = certitude fausse. Repère arithmétique, non calculé par le code : environ 0,67 pour une répartition proche de 1/3 par scénario |
| Log-loss | `(1/N) × Σ_groupes −ln(max(p_réalisé/100, 10⁻⁶))` | plancher `MIN_PROBABILITY` = 10⁻⁶ pour un scénario donné à 0 % qui s'est réalisé |
| Taux de réalisation | part des groupes dont le scénario le plus probable s'est réalisé | groupes à égalité au sommet exclus ; `None` s'il n'y a que des égalités |
| Calibration | par tranche de 10 points (0-10 … 90-100, 100 % dans 90-100) : nombre de points, probabilité moyenne, fréquence observée en % | chaque scénario de chaque groupe noté est un point |

### Hypothèses de marché (`learning.evaluate_hypotheses`)

- Clôture de sortie : première ligne de l'historique local avec une clôture renseignée, datée au plus tôt à `horizon_end`, **strictement après** le jour de l'édition et au plus tard au jour d'évaluation. Sans elle, l'hypothèse est « en attente ».
- Niveau de référence : `reference_level` de l'édition. Les ruptures de série sont cherchées à partir du jour de l'observation enregistrée (`reference_asof`), sinon de la dernière clôture strictement avant le jour de l'édition.
- **Prix** : `r = 100 × (s × (C_sortie / L_réf − 1) − 2 × cost_bps / 10 000)`, avec `s` = +1 pour `hausse`, −1 pour `baisse`. Défaut `cost_bps` = 5, soit 0,10 % aller-retour. Réussite si `r > 0`.
- Agrégats des prix : rendement moyen, taux de réussite, volatilité (écart-type d'échantillon, à partir de 2 valeurs), drawdown maximal (plus forte baisse de la **somme cumulée** des rendements, dans l'ordre des dates de sortie, depuis son plus haut, qui part de 0 ; somme simple, non composée).
- **Taux et écarts** : `Δ = s × (C_sortie − L_réf)` en points de base (× 100 si l'unité est `%`), **sans coût**, rapportés à part : variation moyenne et taux de réussite.
- Exclusions, avec leur raison : instrument absent ou inconnu de la configuration, niveau absent ou non numérique, nature non évaluée (volatilité), niveau de prix non positif, unité non convertible en pb, mouvement attendu inconnu, `horizon_end` antérieur à l'édition, rupture de série (changement de contrat ou de type de donnée entre la référence et la sortie).

### Seuil d'échantillon

- `[ledger] min_resolved` = 20 par défaut. Il s'applique séparément aux groupes notés, aux hypothèses de prix et aux hypothèses de taux et d'écarts.
- Les mesures sont toujours calculées. Sous le seuil, `sufficient` vaut faux et le message dit « Échantillon insuffisant (n = … < 20) : aucune conclusion sur … » **(code)**.
- Ce qui est affiché :
  - PDF et Markdown : le message seul sous le seuil ; au-dessus, Brier, log-loss et taux de réalisation. La calibration n'y figure pas. Pour les hypothèses de marché, seul le message des hypothèses de prix est affiché, jamais les rendements ni les variations de taux ;
  - `market-intelligence-eval` : au-dessus du seuil, toutes les mesures, calibration comprise, puis « Mesures descriptives du passé, sans valeur prédictive. » ;
  - le JSON du rapport (`analytics.learning`) contient les valeurs calculées même sous le seuil, avec `sufficient: false` et le message. Elles ne doivent pas être citées comme résultat.
- Limites à garder en tête (voir [METHODOLOGIE_ANALYSE.md](METHODOLOGIE_ANALYSE.md) §11) : horizons qui se chevauchent, tests multiples, dépendance au régime de marché.

## 5. Probabilités

Ce que le code impose **(code : `scenarios.check_scenarios`, `learning.forecasts_from_report`)** :
- toutes ou aucune pour les trois scénarios d'un risque ;
- entiers de 0 à 100, de somme **exactement** 100 ;
- une justification (`rationale`) d'au moins 20 caractères pour chacune ;
- aucune probabilité n'est calculée ni complétée par le code. Sans probabilités, le rapport écrit « Probabilités non estimées : base insuffisante pour les chiffrer. »

Ce qui relève de la règle **(règle)** :
- une probabilité n'est donnée que sur une base quantitative ou une donnée externe datée et citée. Le code ne vérifie que la longueur de la justification ; `source_ids` reste facultatif sur un scénario ;
- **une probabilité implicite de marché n'est pas une probabilité objective.** Une probabilité tirée des contrats à terme sur taux directeur, par exemple, est déduite de prix : elle intègre des primes de risque et le positionnement. C'est une mesure neutre au risque, pas une estimation de fréquence ;
- quand une telle probabilité sert de base, la justification le dit explicitement (« probabilité implicite de marché »), avec la source, la date et l'heure du relevé. Elle n'est jamais présentée comme l'estimation propre du système.

Comment le code et le rapport l'étiquettent : **ils ne la distinguent pas.** Aucun champ ne décrit la nature de la base. Le PDF et le Markdown affichent la probabilité, puis la justification sous « Justification de la probabilité ». La justification est donc la seule étiquette. Le registre n'enregistre pas la justification : les scores mélangent les probabilités implicites de marché et les probabilités de jugement.

## 6. Règles de changement de méthode

Aucun code ne modifie le prompt, la configuration ou les règles. Ces règles encadrent les changements faits par les humains et par l'agent **(règle)** :

1. **Pas de changement après un seul échec.** Une anticipation manquée est une observation, pas une preuve. On ne modifie ni le prompt ni une règle pour corriger un cas isolé.
2. **Testable.** Un changement de règle de validation s'accompagne d'un test. Un changement de prompt décrit le comportement attendu et la manière de le vérifier.
3. **Documenté.** Le changement figure dans la documentation concernée et dans le [CHANGELOG](../CHANGELOG.md), avec sa raison.
4. **Versionné.** Chaque version du prompt porte un identifiant. Aujourd'hui, ni le prompt ni le registre ne portent de version, et `code_version` reste à 0.1.0 (voir [ROADMAP.md](../ROADMAP.md)) : cette règle ne peut pas encore être appliquée par le code.
5. **Évalué sur des anticipations résolues seulement**, avec un échantillon d'au moins `min_resolved` groupes de chaque côté. Une anticipation non échue ou `unresolved` ne compte pas. Tant que le registre n'enregistre pas la version qui a produit chaque anticipation, une comparaison avant/après n'est pas mesurable.

## 7. Ce qui n'existe pas encore

Demandé par la mission ou utile, mais absent du code :

- **Faux positifs** : aucun suivi dédié des risques ou hypothèses annoncés qui ne se sont pas matérialisés, au-delà du taux de réussite.
- **Taxonomie des erreurs d'interprétation** : aucune catégorie d'erreur ; `evidence` est un texte libre.
- **Drawdown** : calculé seulement pour les hypothèses de prix, en somme simple, et affiché seulement par `market-intelligence-eval` (la valeur figure aussi dans le JSON). Rien pour les taux et écarts, rien dans le PDF.
- **Version de prompt, modèle et fournisseur** : non enregistrés. Aucune comparaison de qualité par fournisseur ou par version de prompt n'est possible, donc rien pour alimenter un futur routeur IA.
- **Étiquette de la base d'une probabilité** : aucun champ ne distingue probabilité implicite de marché, fréquence historique et jugement.
- **Contrôle de l'issue** : aucune confrontation automatique de l'issue avec les déclencheurs, l'invalidation, les niveaux de référence ou l'historique.
- **Point-in-time du bloc de suivi** : pas de coupe du registre et de l'historique au cutoff de l'édition affichée.
- **Statistiques d'inférence** : ni intervalle de confiance, ni score de référence (Brier d'une distribution uniforme), ni correction pour horizons chevauchants ou tests multiples.
- **Découpage des scores** : rien par horizon, par type de risque ou par régime de marché.
- **Intégrité du registre** : ni empreinte, ni signature, ni détection d'une modification manuelle.
- **Stockage** : fichiers JSONL locaux uniquement ; pas de base PostgreSQL ni d'autre base de données.
