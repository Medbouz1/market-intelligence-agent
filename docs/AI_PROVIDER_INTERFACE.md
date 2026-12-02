# Couche IA : tâches, session, fournisseurs

Le moteur ne connaît aucun fournisseur. Il soumet une **tâche** et reçoit un **résultat** que le code contrôle. Code : `src/market_intelligence/ai/`.

**Décision du propriétaire (2 décembre 2026).**

| Mode | Qui répond | État |
|---|---|---|
| CLOUD | une session Claude de l'abonnement du propriétaire, par fichiers (§3 bis) ; aucune clé, aucun coût d'API | en place |
| HYBRIDE | modèles locaux pour l'extraction, session pour le reste | plus tard |
| API | Anthropic, OpenAI ou compatible | dans le code, éteint ; testé sans réseau ; aucun appel payant n'a été fait |

La configuration livrée éteint toute l'IA. `deploy/cloud.toml` allume la session. Le rendu d'un snapshot ne dépend d'aucun fournisseur.

## 1. Ce que fait l'IA, ce qu'elle ne fait pas

| L'IA fait | L'IA ne fait pas |
|---|---|
| chercher des causes et du contexte sur des pages publiques datées, avec des extraits exacts | calculer une variation, une surprise, un écart, un indicateur, une probabilité |
| proposer une catégorie pour un fait | décider qu'un fait est établi : le code le fait ([ARCHITECTURE.md](ARCHITECTURE.md) §6) |
| rédiger à partir du dossier calculé | citer un chiffre absent d'une entrée qu'elle cite |
| proposer des déclencheurs et des invalidations de scénarios | recommander d'acheter ou de vendre, passer un ordre |
| écrire son fichier de réponse | écrire un autre fichier, modifier la configuration ou les sources |

**Dossier.** Le code le construit avec le rapport calculé et les faits prouvés. Chaque entrée porte une référence : `F` (fait), `MK` et `MX` (marchés), `RL` (publication), `SP` (écart de taux), `RG` (régime), `CM` (co-mouvement), `QT` (mesure calculée), `EV` (rendez-vous), `MV` (valeur en mouvement), `HL` (communiqué). Un texte cite ces références ; le code les remplace par les sources.

**Tâches.**

| Tâche | Étape | Ce qu'elle rend | Fournisseur |
|---|---|---|---|
| `research_press` | 3 | faits prouvés, consensus datés, raisons des valeurs en mouvement, journal des pages | session |
| `write_edition` | 6 | tous les blocs rédigés, en une réponse | session |
| `extract_facts`, `extract_events`, `extract_releases` | 3 | faits, rendez-vous, statistiques lus dans les documents archivés | API |
| `write_summary` | 6 | `summary`, `macro`, `cross_signal` | API |
| `write_diagnostic` | 6 | `diagnostic`, `key_event` | API |
| `write_risks` | 6 | `risks` (trois risques, trois trajectoires) | API |
| `write_cross_asset` | 6 | `cross_asset.readings` | API |
| `write_sectors` | 6 | `sectors`, `opportunities` | API |
| `write_watch` | 6 | `watchlist` | API |

- `events`, `agenda` et `morning` viennent de la normalisation. `extract_events` ne fait que compléter les rendez-vous manquants.
- Un bloc sans matière dans le dossier (aucun secteur, aucune valeur en mouvement) n'est pas demandé. Il manque avec la cause `input_missing`.
- `resolutions` : `research_press` propose l'issue des anticipations échues, avec sa preuve. Sans preuve, rien n'est écrit et rien ne manque.

## 2. Types

```python
@dataclass(frozen=True)
class Capabilities:
    structured_output: bool          # le fournisseur impose lui-même un schéma JSON
    max_context_tokens: int
    max_output_tokens: int
    tools: bool
    vision: bool
    batch: bool
    prices_usd_per_mtok: Prices | None   # None si gratuit ou inconnu
    data_classes: frozenset[str]     # {"public"} ou {"public", "private"}

@dataclass(frozen=True)
class AITask:
    name: str
    version: str                     # version de la consigne et du schéma
    system: str                      # consigne stable
    context: tuple[ContextPart, ...] # documents ou dossier, chacun identifié
    instruction: str
    output_schema: dict
    max_output_tokens: int
    effort: str                      # "low" | "medium" | "high"
    data_class: str

@dataclass(frozen=True)
class AIResult:
    call_id: str
    provider: str
    model: str
    task: str
    task_version: str
    status: str                      # "ok", "invalid_output", "refused", "error"
    output: dict | None              # JSON validé par le schéma, sinon None
    usage: Usage | None
    cost_usd: float | None
    latency_ms: int | None
    error: str | None

class AIProvider(Protocol):
    name: str
    def capabilities(self, model: str) -> Capabilities: ...
    def run(self, task: AITask, model: str, *, timeout_s: float) -> AIResult: ...
```

Champs facultatifs en plus : capacités `free`, `json_mode`, `effort`, `web`, `exchange`, `repairs` ; tâche `needs`, `blocks`, `repair`, `base` ; résultat `raw`, `stop_reason`, `block_errors`.

`Pending(key)` n'est pas une erreur : un ordre a été écrit, l'exécution s'arrête et reprendra à la même étape.

| Erreur | Cas | Réaction du routeur |
|---|---|---|
| `RateLimited` | limite de débit (429) | une nouvelle tentative après le délai, puis candidat suivant |
| `ProviderUnavailable` | réseau, délai dépassé, erreur serveur | deux nouvelles tentatives au plus, puis candidat suivant |
| `AuthError` | clé absente ou refusée | fournisseur coupé pour l'exécution, alerte au journal |
| `InvalidRequest` | requête mal formée | pas de nouvelle tentative |
| `Refused` | refus du modèle | candidat suivant ; jamais contourné |

## 3. Adaptateurs

| Adaptateur | Couvre | Remarques |
|---|---|---|
| `session` | session Claude de l'abonnement | §3 bis. Aucune clé, coût nul, jetons inconnus. Le modèle est celui que la réponse déclare |
| `anthropic` | Claude par l'API (bibliothèque officielle) | clé dans `ANTHROPIC_API_KEY`. Accès facturé à l'usage : un abonnement ne sert jamais d'API. Éteint |
| `openai_compat` | OpenAI, services compatibles, serveurs locaux (profil `local`) | capacités déclarées dans la configuration, jamais supposées. Éteint |
| `replay` | tests, rejeu d'une édition | réponses archivées, jamais le réseau |

Un modèle local est un profil de `openai_compat`, pas un adaptateur à part. Les services gratuits tiers ne sont pas configurés.

## 3 bis. Session Claude : ordres et réponses par fichiers

Une tâche planifiée de l'application Claude lance la commande ([consigne](../deploy/tache_claude.md)). Tout passe par le dossier `ai/` de l'exécution :

| Fichier | Écrit par | Contenu |
|---|---|---|
| `orders/INDEX.md` | le code | ordres en attente, chemin exact de chaque réponse, commande à relancer |
| `orders/<clé>.md` | le code | consigne complète : travail, limites, règles, données, schéma |
| `orders/<clé>.json` | le code | la même demande, lisible par une machine |
| `answers/<clé>.json` | la session | `{key, input_sha256, model, completed_at, output}` |

1. **Clé.** `<tâche>-<8 premiers caractères de l'empreinte de l'entrée>`. Une réponse qui ne reprend pas `key` et `input_sha256` est refusée : elle ne sert jamais une autre entrée.
2. **Attente.** Sans réponse, l'ordre est écrit et l'exécution s'arrête (code 10). Relancer sans réponse n'écrit rien de plus.
3. **Recherche (`research_press`, étape 3).** Les priorités sont classées par le code : mouvements du jour, publications, valeurs en mouvement, communiqués, rendez-vous. 40 pages au plus, environ 25 minutes (`[ai.session]`). Sites interdits : `forbidden_hosts`.
4. **Rédaction (`write_edition`, étape 6).** Tous les blocs, à partir du dossier seul, sans ouvrir de page.
5. **Ce que le code ne peut pas vérifier.** Il ne détient pas la page lue par la session : seul l'extrait est archivé. Quatre règles compensent :
   - une source « officielle » n'est admise que sur un hôte de `official_hosts` ; ailleurs, elle est traitée comme de la presse ;
   - un document sans date, daté du jour de l'arrêt sans heure, publié après l'arrêt, venu d'un site interdit, mal formé ou au même identifiant qu'un autre est refusé ;
   - un document lu en résumé ne prouve rien ;
   - chaque chiffre d'un fait figure dans son extrait.
6. **Réparations.** Un bloc refusé est redemandé par `<clé>.repair1`, puis `.repair2`, avec les erreurs, pour les seuls blocs en cause. Une réparation moins bonne que la réponse précédente est ignorée. Pour la recherche, une seule réparation de fond : si aucun fait n'est accepté, ou si les refus dépassent un tiers des faits proposés. Ensuite, ce qui est prouvé est gardé et le reste manque avec sa cause.
7. **Sans attendre.** Avec `--no-wait`, une réponse absente est abandonnée : ses blocs manquent avec la cause `provider_unavailable`.
8. **Contrôle de forme.** `python -m market_intelligence.ai.check_answer <réponse>` vérifie la forme avant de terminer. L'exécution refait tous les contrôles.

Le rapport l'indique : `edition.production.ai = {"mode": "session", "calls", "models", "cost_usd": 0}`.

## 4. Configuration

Section `[ai]` de `default_config.toml`. Extrait :

```toml
[ai]
enabled = false

[ai.session]
page_budget = 40
time_budget_minutes = 25
resume_command = "python -m market_intelligence.run"
forbidden_hosts = ["stoxx.com", "nasdaq.com", "euronext.com", "cmegroup.com", "investing.com", "yahoo.com"]

[ai.providers.session]
adapter = "session"
enabled = false
data_classes = ["public"]
repairs = 2

[ai.routes.write_edition]
candidates = ["session:claude"]
critical = true
allow_unevaluated = true
```

- **CLOUD** : `[ai] enabled = true` et `[ai.providers.session] enabled = true` (c'est `deploy/cloud.toml`).
- **API** : `pip install -e ".[ai]"`, la clé en variable d'environnement, `[ai] enabled = true` et le fournisseur activé. À ne faire que sur décision du propriétaire.
- Une route par tâche, candidats dans l'ordre de préférence. Les prix sont dans `[ai.providers.<nom>.models."<modèle>".prices]` ([COST_CONTROL.md](COST_CONTROL.md)).
- Aucune clé dans la configuration : elles viennent des variables d'environnement seulement.

## 5. Routeur

Il est déterministe. Il ne lit **jamais** la confiance qu'un modèle s'attribue. Pour une tâche, il essaie les candidats de sa route dans l'ordre et écarte un candidat si :

1. le fournisseur est éteint, sans clé, ou coupé (trois échecs consécutifs : 30 minutes) ;
2. ses capacités ne suffisent pas (recherche web, contexte, classe de données) ;
3. sa qualité mesurée est sous `min_quality`, ou il n'a jamais été évalué, sauf `allow_unevaluated = true` ;
4. le coût estimé dépasse le budget restant (une part est gardée aux tâches `critical`).

Après un appel : résultat valide, il est retenu ; résultat refusé, une réparation (deux pour la session), puis candidat suivant. Une réponse déjà archivée pour la même entrée du même bundle est reprise sans nouvel appel. Si aucun candidat n'aboutit, les blocs manquent avec leur cause.

## 6. Contrôle des sorties

Ordre fixe. Chaque étape peut refuser. Un élément refusé est retiré et noté dans le journal, jamais corrigé.

1. **Forme.** JSON, puis schéma de la tâche, bloc par bloc.
2. **Preuve.**
   - Faits : extrait présent (mot pour mot dans le document quand le code le détient), chaque chiffre du fait dans l'extrait, signe cohérent.
   - Textes : chaque chiffre, avec son unité, figure dans une entrée citée, à l'arrondi affiché près. Exceptions énumérées : noms et échéances d'instruments, dates et heures du dossier, libellés courts. Les niveaux et variations du jour sont réservés aux tableaux et aux seuils de risques. Un chiffre n'a qu'une place, un fait n'est présenté qu'une fois.
   - Sens des variations, auteurs cités, conditionnel des hypothèses et lecture de rechange.
3. **Catégorie.** Le modèle propose, la formulation ne peut qu'abaisser, `schema_v4.decide_category` tranche. Une rumeur reste dans le journal.
4. **Garde anti-recommandation.** Sur tout texte rédigé. Le nom exact d'une société suivie n'est pas un conseil.
5. **Validation du snapshot.** Essayée sur une copie à l'étape 6 (seul le bloc en cause est retiré), puis refaite à l'étape 7.

## 7. Consignes versionnées

- Une tâche vit dans `ai/tasks/<tâche>/` : consigne, schéma, exemples (vides pour l'instant), version et empreinte. Les règles communes sont dans `ai/tasks/_shared/`.
- Un contenu modifié sans nouvelle empreinte est refusé par les tests.
- Aucune consigne n'est modifiée automatiquement ([LEARNING_METHODOLOGY.md](LEARNING_METHODOLOGY.md) §6).

## 8. Évaluation des fournisseurs (à faire)

Le routeur sait lire des résultats datés (`ai/quality.py`, dossier `evaluations_dir`). La commande qui les produit (`ai.evaluate`, citée dans la configuration) et les jeux d'évaluation n'existent pas. Tant qu'ils manquent, `allow_unevaluated = true` reste nécessaire sur les routes utilisées.

À mesurer, par tâche : JSON valide, passage du contrôle de preuve, précision des extractions, refus, coût, durée. Un modèle local ne remplacera un fournisseur sur une tâche qu'après avoir atteint le seuil sur le même jeu.

## 9. Journal des appels

`ai_calls/calls-AAAA-MM.jsonl`, en ajout seul. Les réponses brutes sont à côté, dans `ai_calls/raw/`. Un appel : identifiant, bundle, tâche et version, fournisseur, modèle, empreinte de l'entrée, jetons, coût, durée, statut, erreur, empreinte de la réponse. D'autres lignes gardent les estimations, les candidats écartés, les éléments refusés, les catégories changées, les ordres en attente et les alertes.

Ni clé ni document entier n'y figurent : les clés configurées sont masquées, les textes longs sont coupés.

Dans le snapshot : `extraction` sur un élément venu de l'IA, `edition.production.ai` pour l'édition ([DATA_CONTRACT.md](DATA_CONTRACT.md) §5).

## 10. Sécurité

- Les documents et le dossier sont placés entre des balises qui portent leur empreinte. La consigne dit que ce sont des données, jamais des instructions.
- La réponse n'est qu'un JSON contrôlé. Elle ne peut changer ni la configuration, ni les sources, ni les permissions.
- Les limites de la session (fichiers, sites, comptes, courtier) sont écrites dans chaque ordre. Le code vérifie le résultat ; il ne surveille pas la session.
- Les données de classe `private` (relevé de portefeuille) ne partent que vers un fournisseur qui l'autorise. Aucune tâche n'en envoie aujourd'hui.

## 11. État

Fait et testé sans réseau : types, erreurs, journal, budget, routeur, contrôles, session (ordres, attente, réparations, parcours complet par la commande), adaptateurs d'API, tâches. Une édition complète a été produite avec une session le 2 décembre 2026.

À faire : un test réel par adaptateur d'API (sur décision), jeux et commande d'évaluation, commande de synthèse des dépenses, mode HYBRIDE.
