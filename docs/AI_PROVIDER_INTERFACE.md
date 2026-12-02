# Interface des fournisseurs d'IA

Le code métier ne connaît aucun fournisseur. Il soumet une **tâche** et reçoit un **résultat** contrôlé. Les fournisseurs sont des prestataires interchangeables :
- Anthropic, OpenAI, services compatibles, modèles locaux ;
- chacun est activé ou coupé dans la configuration.

> **Statut.** Cible : rien n'est implémenté. Le paquet actuel ne fait aucun appel d'IA, et le rendu d'un snapshot existant ne dépendra jamais d'un fournisseur. L'interface, le routeur et les tâches d'extraction sont prévus en phase 3 ; les tâches de rédaction et leur jeu d'évaluation, en phase 5.
>
> Vocabulaire de la mission : l'**étape A** (Python et API d'IA en nuage) correspond à la phase 3 ; l'**étape B** (routeur et API interchangeables), aux phases 3 à 5 ; l'**étape C** (modèles locaux et API), à la phase 6 et au-delà, quand le serveur héberge des modèles. La production actuelle, par l'assistant conversationnel, est « la voie actuelle » : elle reste la voie de production jusqu'à la bascule ([OPERATIONS.md](OPERATIONS.md) §4), puis devient la voie de secours.

## 1. Ce que fait l'IA, ce qu'elle ne fait pas

| L'IA fait | L'IA ne fait pas |
|---|---|
| extraire d'un document archivé des faits, des statistiques publiées, des événements, chacun avec son extrait exact | calculer une variation, une surprise, un écart, un indicateur, une probabilité |
| classer un événement (type, zone, importance proposée) | décider qu'une donnée est confirmée : la normalisation calcule ce statut avec les règles 0.3 |
| rédiger le diagnostic, la synthèse, les lectures macro et cross-asset, les scénarios et les secteurs, à partir du dossier calculé | citer un chiffre absent du dossier ou de l'extrait |
| proposer des déclencheurs et des invalidations de scénarios | recommander d'acheter ou de vendre, passer un ordre |
| | naviguer, écrire des fichiers, appeler un outil en production |

**Dossier de rédaction.** C'est la sortie de l'étape ⑤ ([ARCHITECTURE.md](ARCHITECTURE.md) §3), complétée par les extractions de ③ qui ont passé le contrôle de preuve :
- données validées à l'étape ④ (marchés, sources, publications) et leurs calculs : provenance et confiance, surprises macro, écarts dérivés, régime, co-mouvements, indicateurs techniques ;
- faits et événements extraits, chacun avec son extrait et son `call_id`.

Seules les publications (`releases`) extraites passent par ④. Les faits et les événements passent le contrôle de preuve en ③, puis la validation de schéma en ⑦. Les contrôles et analyses des blocs rédigés (scénarios, secteurs et hypothèses de marché, liens avec le portefeuille) viennent après la rédaction, à l'étape ⑦. Aujourd'hui, `engine.build_report` enchaîne les deux après une validation complète : il faudra le scinder.

**Tâches prévues.** Chaque bloc exigé du snapshot 0.2 ou 0.3 qui n'est pas une donnée collectée est confié à une tâche d'extraction (③) ou de rédaction (⑥). Les noms sont indicatifs.

| Tâche | Étape | Blocs du snapshot | Phase |
|---|---|---|---|
| `extract_releases` | ③ extraction | `releases[]` : réalisé, consensus daté, précédent, révisé | 3 |
| `extract_events` | ③ extraction | `events[]` (exigé : trois événements), `agenda[]` | 3 |
| `extract_facts` | ③ extraction | aucun bloc direct : faits avec extrait, versés au dossier. Ils fondent les éléments `kind = "fact"` de `summary[]` et `macro[]` | 3 |
| `write_summary` | ⑥ rédaction | `summary[]` et `macro[]` (exigés), `cross_signal` | 5 |
| `write_diagnostic` | ⑥ rédaction | `diagnostic` et `key_event` (exigés) | 5 |
| `write_risks` | ⑥ rédaction | `risks[]` (exigé : trois risques, avec déclencheur et invalidation ; en 0.3, les trois scénarios) | 5 |
| `write_cross_asset` | ⑥ rédaction | `cross_asset.readings` | 5 |
| `write_sectors` | ⑥ rédaction | `sectors[]`, `opportunities` | 5 |
| `write_watch` | ⑥ rédaction | `morning[]`, `watchlist[]` | 5 |

- « Exigé » : la validation actuelle (`engine.validate`, règles 0.2 et 0.3) refuse le snapshot sans ce bloc.
- Ordre imposé : `write_summary` passe avant `write_diagnostic`. Une règle 0.2 existante exige que chaque source du diagnostic figure dans la synthèse ou les lectures macro.
- `write_watch` ne choisit que des valeurs présentes dans le dossier. Sans donnée collectée pour ces blocs, la tâche n'est pas appelée.
- Le bloc `resolutions` n'a pas de tâche. Il reste absent des éditions automatisées, ce que le schéma 0.3 permet ; les anticipations échues restent signalées par `learning.due`.
- En mode `degraded` (schéma 0.4), un bloc rédigé peut manquer. Chaque bloc absent figure alors dans `edition.production.missing[]`, avec sa cause ([DATA_CONTRACT.md](DATA_CONTRACT.md) §5).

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
    prices_usd_per_mtok: Prices | None   # entrée, sortie, lecture et écriture de cache ; None si gratuit ou inconnu
    data_classes: frozenset[str]     # {"public"} ou {"public", "private"} : données autorisées vers ce fournisseur

@dataclass(frozen=True)
class AITask:
    name: str                        # "extract_releases", "write_diagnostic", …
    version: str                     # version de la consigne et du schéma
    system: str                      # consigne stable (mise en cache possible)
    context: tuple[ContextPart, ...] # documents ou dossier, chacun identifié (empreinte, id)
    instruction: str
    output_schema: dict              # schéma JSON de la sortie
    max_output_tokens: int
    effort: str                      # "low" | "medium" | "high", traduit par chaque adaptateur
    data_class: str                  # "public" ou "private" (relevé de portefeuille)

@dataclass(frozen=True)
class AIResult:
    call_id: str
    provider: str
    model: str
    task: str
    task_version: str
    status: str                      # "ok", "invalid_output", "refused", "error"
    output: dict | None              # JSON validé par le schéma, sinon None
    usage: Usage                     # jetons d'entrée, de sortie, de cache
    cost_usd: float | None           # calculé à partir des prix déclarés
    latency_ms: int
    error: str | None

class AIProvider(Protocol):
    name: str
    def capabilities(self, model: str) -> Capabilities: ...
    def run(self, task: AITask, model: str, *, timeout_s: float) -> AIResult: ...
```

**Erreurs typées levées par un adaptateur** :

| Erreur | Cas | Réaction du routeur |
|---|---|---|
| `RateLimited(retry_after)` | limite de débit (429) | une nouvelle tentative après le délai, puis candidat suivant |
| `ProviderUnavailable` | réseau, délai dépassé, erreur serveur (5xx) | nouvelles tentatives avec attente exponentielle (2 au plus), puis candidat suivant |
| `AuthError` | clé absente ou refusée | fournisseur coupé pour l'exécution ; alerte |
| `InvalidRequest` | requête mal formée (400) | pas de nouvelle tentative : défaut de code, journalisé |
| `Refused` | refus du modèle | candidat suivant ; jamais contourné |

## 3. Adaptateurs

| Adaptateur | Couvre | Bibliothèque | Remarques |
|---|---|---|---|
| `anthropic` | Claude | SDK officiel `anthropic` | Clé dans `ANTHROPIC_API_KEY`. Sortie structurée par schéma JSON côté API. Effort et mise en cache de la consigne et du dossier. Jetons lus dans `usage`, avec les lectures et écritures de cache. Refus détectés par la raison d'arrêt. Accès API facturé à l'usage : un abonnement conversationnel ne sert jamais d'API. |
| `openai_compat` | OpenAI et tout service compatible : DeepSeek, Mistral selon offre, FreeLLMAPI, serveurs locaux | SDK officiel `openai` avec `base_url` | Les capacités sont **déclarées dans la configuration**, jamais supposées : la compatibilité d'interface ne garantit ni le respect d'un schéma, ni la taille de contexte, ni l'appel d'outils. Sans sortie structurée native : JSON demandé dans la consigne, validation, une réparation au plus. |
| `openai_compat`, profil `local` | modèles du futur serveur (Ollama, vLLM, llama.cpp), étape C | SDK officiel `openai`, comme ci-dessus | Ce n'est pas un adaptateur distinct : le profil local de l'adaptateur compatible OpenAI, avec une `base_url` locale et des capacités déclarées. Coût marginal compté à zéro. Seul autorisé, avec les fournisseurs explicitement approuvés, pour les données de classe `private`. |
| `replay` | tests, rejeu d'une édition | aucune | Rend les réponses archivées, retrouvées par (tâche, version, empreinte de l'entrée). N'appelle jamais le réseau. |

**FreeLLMAPI** et les services gratuits sont évalués comme fournisseurs `openai_compat` **expérimentaux**. Ils restent :
- facultatifs et désactivables ;
- réservés aux tâches non critiques ;
- limités aux données publiques.

Une panne de leur part ne dégrade jamais une édition qui peut être servie autrement.

## 4. Configuration

Section `[ai]`, désactivée par défaut.

```toml
[ai]
enabled = false
timeout_s = 120

[ai.providers.anthropic]
adapter = "anthropic"
enabled = false
api_key_env = "ANTHROPIC_API_KEY"
data_classes = ["public"]
models = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]

[ai.providers.openai]
adapter = "openai_compat"
enabled = false
base_url = "https://api.openai.com/v1"
api_key_env = "OPENAI_API_KEY"
data_classes = ["public"]

[ai.providers.local]                 # profil local de l'adaptateur compatible OpenAI
adapter = "openai_compat"
enabled = false
base_url = "http://127.0.0.1:8000/v1"
data_classes = ["public", "private"]
[ai.providers.local.capabilities]
structured_output = false
max_context_tokens = 32768

# Une route par tâche : candidats dans l'ordre de préférence.
[ai.routes.extract_releases]
candidates = ["anthropic:claude-haiku-5-5", "local:<modèle>", "openai:<modèle>"]
critical = false
min_quality = 0.95
allow_unevaluated = false

[ai.routes.write_diagnostic]
candidates = ["anthropic:claude-sonnet-5-5", "anthropic:claude-opus-5-5"]
critical = true
min_quality = 0.90
allow_unevaluated = true             # période d'amorçage seulement (§8)
```

- Les identifiants de modèles et les prix sont des paramètres, revus au début de la phase 3 ([COST_CONTROL.md](COST_CONTROL.md)).
- `allow_unevaluated` vaut `false` par défaut. Il n'est mis à `true` que pendant la période d'amorçage d'une route (§8), puis retiré.

## 5. Routeur

Le routeur est déterministe. Il ne tient **jamais** compte de la confiance qu'un modèle s'attribue. Pour une tâche, il essaie les candidats de sa route, dans l'ordre. Il écarte un candidat si l'une des conditions suivantes est vraie :

1. Le fournisseur est désactivé, sans clé, ou son disjoncteur est ouvert (trois échecs consécutifs : coupé 30 minutes).
2. Les capacités ne suffisent pas : contexte estimé plus grand que `max_context_tokens`, ou classe de données non autorisée.
3. La qualité mesurée sur le jeu d'évaluation de la tâche (§8) est inférieure à `min_quality`. Un candidat jamais évalué n'est admis que si sa route porte `allow_unevaluated = true`, pendant la période d'amorçage seulement. Ses sorties passent les mêmes contrôles (§6).
4. Le coût estimé dépasse le budget restant. Une réserve est gardée pour les tâches `critical`, qui passent en premier.

Après un appel :
- sortie valide et contrôlée : le résultat est retenu ;
- `invalid_output` : une demande de réparation, avec l'erreur de validation, puis le candidat suivant ;
- `Refused` ou panne après les nouvelles tentatives : candidat suivant.

Si aucun candidat n'aboutit, les blocs de la tâche (§1) sont absents. L'édition est alors dégradée : chaque bloc absent est inscrit dans `edition.production.missing[]`, avec son nom (`block`) et sa cause (`reason`).

## 6. Contrôle des sorties

Ordre fixe, chaque étape pouvant refuser :

1. Lecture JSON, puis validation par le schéma de la tâche (`jsonschema`).
2. **Contrôle de preuve.**
   - Extraction : l'extrait est présent mot pour mot dans le document archivé, et chaque nombre de la donnée figure dans l'extrait. Le contrôle peut réutiliser `provenance.value_in_extract` et `provenance._figures`, qui reconnaissent déjà les formats `0,62 %`, `0.62%`, `1 100,50` et `1,100.50` comme le même nombre.
   - Rédaction : chaque nombre du texte figure dans le dossier calculé, à l'arrondi affiché près. Exceptions énumérées : années, dates et heures présentes dans le dossier.
3. Garde anti-recommandation existante (`find_advice`) sur tout texte rédigé.
4. **Validation du snapshot, en deux temps.**
   - Étape ④ : les données, dont les extractions, passent par un mode de validation des données seules, à écrire (par exemple `validate(data, stage="data")`). L'`engine.validate` actuel ne convient pas tel quel : il exige le diagnostic, trois risques, trois événements et le rendez-vous clé.
   - Étape ⑦ : le snapshot complet passe par `engine.validate`, avec la règle 0.4 du mode dégradé (blocs rédigés facultatifs, chaque absence inscrite dans `missing[]`), puis par les contrôles des blocs rédigés (scénarios, secteurs, hypothèses de marché, liens avec le portefeuille).

Un élément refusé est retiré et journalisé, avec sa cause. Il n'est jamais corrigé en silence.

## 7. Consignes versionnées

- Une tâche vit dans `ai/tasks/<tâche>/` : consigne, schéma de sortie, exemples, numéro de version.
- Toute modification de consigne passe par une revue de code et une nouvelle version.
- Elle doit s'accompagner des résultats du jeu d'évaluation avant et après.
- Aucune consigne ni règle n'est modifiée automatiquement, ni après un échec isolé. Voir [LEARNING_METHODOLOGY.md](LEARNING_METHODOLOGY.md).

## 8. Évaluation des fournisseurs

**Jeux d'évaluation.** Un par tâche, construit à partir d'éditions passées :
- extraction, livrés en phase 3 : documents archivés et extractions attendues, vérifiées à la main ;
- rédaction, livré en phase 5 : dossiers calculés, règles de rédaction et grille de relecture humaine.

**Mesures.**
- taux de JSON valide ;
- taux de passage du contrôle de preuve ;
- précision et rappel des extractions ;
- refus ;
- coût et latence par tâche réussie.

**Qualité comparée à `min_quality`.**
- Rédaction : part des textes du jeu qui passent le contrôle de preuve et la garde anti-recommandation. Un score de grille de relecture humaine la complète ; il est daté et conservé avec elle.
- Extraction : la mesure retenue est fixée avec le jeu d'évaluation de chaque tâche, en phase 3.

**Période d'amorçage.** Tant que le jeu de la rédaction n'a pas noté les candidats d'une route, celle-ci peut porter `allow_unevaluated = true`. Le réglage est retiré dès que les résultats existent.

**Usage.** Les résultats, datés et liés à la version de consigne, alimentent le critère `min_quality` du routeur. Un modèle local ne remplace un fournisseur externe sur une tâche qu'après avoir atteint ce seuil sur le même jeu.

## 9. Journal des appels

Un enregistrement par appel dans `ai_calls/` (JSONL, ajout seul ; PostgreSQL en phase 6). Champs :
- `call_id`, `bundle_id`, tâche et version ;
- fournisseur et modèle ;
- empreinte de l'entrée ;
- jetons d'entrée, de sortie et de cache ;
- coût calculé, latence ;
- statut, erreur ;
- empreinte de la réponse brute (la réponse elle-même est archivée à côté).

Ni clé, ni en-tête d'authentification, ni document entier n'y figurent.

Dans le snapshot, deux ajouts du schéma 0.5 (phase 3) renvoient à ce journal ([DATA_CONTRACT.md](DATA_CONTRACT.md) §5) :
- `*.extraction` sur chaque élément extrait par l'IA : `{call_id, task, task_version}` ;
- `edition.production.ai` : nombre d'appels, coût et modèles de l'édition.

## 10. Sécurité

- **Documents.** Ils sont placés dans le contexte entre délimiteurs. La consigne précise qu'ils sont des données à analyser et jamais des instructions. Une instruction trouvée dans un document n'a aucun effet : la sortie n'est qu'un JSON validé, qui ne peut modifier ni configuration, ni sources, ni permissions.
- **Classes de données.** Les données `private` (relevé de portefeuille fourni par l'utilisateur) ne partent que vers les fournisseurs qui l'autorisent explicitement, par défaut le modèle local seul.
- **Clés.** Une par fournisseur, en variable d'environnement, avec un plafond de dépense fixé chez le fournisseur quand il le permet. Sur le serveur, un secret systemd est envisagé ; systemd y est déclaré par l'utilisateur, à confirmer par l'audit de la phase 6.

## 11. Ordre de réalisation (phase 3)

1. Types, erreurs, adaptateur `replay`, journal des appels, budget.
2. Contrôle de preuve et validation par schéma, testés sans réseau.
3. Adaptateur `anthropic`. Tests unitaires sur réponses archivées. Un test d'intégration réel, ignoré tant qu'aucune clé n'est fournie.
4. Routeur, disjoncteur et mode dégradé.
5. Adaptateur `openai_compat` et son profil `local`, avec capacités déclarées.
6. Tâches d'extraction (§1) et leurs jeux d'évaluation.
7. Schéma 0.5 : `edition.production.ai` et `*.extraction`. Les snapshots 0.1 à 0.4 restent validés, avec tests de non-régression.

Les tâches de rédaction et leur jeu d'évaluation suivent en phase 5.
