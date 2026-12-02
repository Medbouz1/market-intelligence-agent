# Interface des fournisseurs d'IA

Le code métier ne connaît aucun fournisseur. Il soumet une **tâche** et reçoit un **résultat** contrôlé. Les fournisseurs sont des prestataires interchangeables :
- Anthropic, OpenAI, services compatibles, modèles locaux ;
- chacun est activé ou coupé dans la configuration.

> **Statut.** Implémenté dans `src/market_intelligence/ai/`, désactivé par défaut : types, routeur, budget, journal, contrôles, adaptateurs `session`, `replay`, `anthropic` et `openai_compat`, tâches de recherche, d'extraction et de rédaction. La voie par défaut est la **session Claude** (§3 bis). Les adaptateurs d'API sont testés sans réseau ; aucun appel payant n'a été fait. **Cible** : le jeu d'évaluation et sa commande (§8), la commande de synthèse des dépenses, les données de classe `private`. Le rendu d'un snapshot ne dépend d'aucun fournisseur.
>
> Vocabulaire de la mission : l'**étape A** (Python et API d'IA en nuage) correspond à la phase 3 ; l'**étape B** (routeur et API interchangeables), aux phases 3 à 5 ; l'**étape C** (modèles locaux et API), à la phase 6 et au-delà, quand le serveur héberge des modèles. La production actuelle, par l'assistant conversationnel, est « la voie actuelle » : elle reste la voie de production jusqu'à la bascule ([OPERATIONS.md](OPERATIONS.md) §4), puis devient la voie de secours.

## 1. Ce que fait l'IA, ce qu'elle ne fait pas

| L'IA fait | L'IA ne fait pas |
|---|---|
| extraire d'un document archivé des faits, des statistiques publiées, des événements, chacun avec son extrait exact | calculer une variation, une surprise, un écart, un indicateur, une probabilité |
| classer un événement (type, zone, importance proposée) | décider qu'une donnée est confirmée : la normalisation calcule ce statut avec les règles 0.3 |
| rédiger le diagnostic, la synthèse, les lectures macro et cross-asset, les scénarios et les secteurs, à partir du dossier calculé | citer un chiffre absent du dossier ou de l'extrait |
| proposer des déclencheurs et des invalidations de scénarios | recommander d'acheter ou de vendre, passer un ordre |
| | naviguer, écrire des fichiers, appeler un outil en production ; seule la session Claude (§3 bis) ouvre des pages, pour chercher des causes et du contexte, et n'écrit que son fichier de réponse |

**Dossier de rédaction.** C'est la sortie de l'étape ⑤ ([ARCHITECTURE.md](ARCHITECTURE.md) §3), complétée par les extractions de ③ qui ont passé le contrôle de preuve :
- données validées à l'étape ④ (marchés, sources, publications) et leurs calculs : provenance et confiance, surprises macro, écarts dérivés, régime, co-mouvements, indicateurs techniques ;
- faits et événements extraits, chacun avec son extrait et son `call_id`.

Seules les publications (`releases`) extraites passent par ④. Les faits et les événements passent le contrôle de preuve en ③, puis la validation de schéma en ⑦. Les contrôles et analyses des blocs rédigés (scénarios, secteurs et hypothèses de marché, liens avec le portefeuille) viennent après la rédaction, à l'étape ⑦ (`engine.data_report` avant, `engine.build_report` après).

**Tâches.** Chaque bloc exigé du snapshot 0.2 ou 0.3 qui n'est pas une donnée collectée est confié à une tâche d'extraction (③) ou de rédaction (⑥).

| Tâche | Étape | Blocs du snapshot | Fournisseur |
|---|---|---|---|
| `research_press` | ③ recherche | faits prouvés, consensus datés, raisons des valeurs en mouvement, journal des pages | session |
| `write_edition` | ⑥ rédaction | tous les blocs rédigés, en un seul ordre | session |
| `extract_releases` | ③ extraction | `releases[]` : réalisé, consensus daté, précédent, révisé | API |
| `extract_events` | ③ extraction | `events[]` (exigé : trois événements), `agenda[]`, seulement ce que le calendrier du code ne donne pas | API |
| `extract_facts` | ③ extraction | aucun bloc direct : faits avec extrait, versés au dossier. Ils fondent les éléments `kind = "fact"` de `summary[]` et `macro[]` | API |
| `write_summary` | ⑥ rédaction | `summary[]` et `macro[]` (exigés), `cross_signal` | API |
| `write_diagnostic` | ⑥ rédaction | `diagnostic` et `key_event` (exigés) | API |
| `write_risks` | ⑥ rédaction | `risks[]` (exigé : trois risques, avec déclencheur et invalidation ; en 0.3, les trois scénarios) | API |
| `write_cross_asset` | ⑥ rédaction | `cross_asset.readings` | API |
| `write_sectors` | ⑥ rédaction | `sectors[]`, `opportunities` | API |
| `write_watch` | ⑥ rédaction | `watchlist[]` | API |

- « Exigé » : la validation actuelle (`engine.validate`, règles 0.2 et 0.3) refuse le snapshot sans ce bloc.
- Ordre imposé : `write_summary` passe avant `write_diagnostic`. Une règle 0.2 existante exige que chaque source du diagnostic figure dans la synthèse ou les lectures macro.
- `write_watch` ne choisit que des valeurs présentes dans le dossier : le nom, le mouvement et le sens viennent du calcul, la raison d'une source. Sans donnée collectée pour ce bloc, la tâche n'est pas appelée.
- `morning[]` vient de la normalisation : aucune tâche ne le rédige. Absent, il est listé avec la cause `input_missing`.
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

Le code ajoute à ces types des champs facultatifs (`ai/types.py`) : capacités `free`, `json_mode`, `effort`, `web`, `exchange` et `repairs` ; pour une tâche, `needs`, `blocks` (clés contrôlées une par une), `repair` et `base` ; pour un résultat, `raw`, `stop_reason` et `block_errors`. `Pending(key)` n'est pas une erreur : un ordre a été écrit, l'exécution s'arrête et reprendra à la même étape.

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
| `session` | session Claude de l'abonnement, par fichiers | aucune | Voie par défaut (§3 bis). Aucune clé, coût nul, jetons inconnus. Le modèle est celui que la réponse déclare. |
| `anthropic` | Claude | SDK officiel `anthropic` | Clé dans `ANTHROPIC_API_KEY`. Sortie structurée par schéma JSON côté API. Effort et mise en cache de la consigne ; celle du dossier ne sert pas entre deux tâches, car changer de schéma invalide le cache. Jetons lus dans `usage`, avec les lectures et écritures de cache. Refus détectés par la raison d'arrêt. Accès API facturé à l'usage : un abonnement conversationnel ne sert jamais d'API. |
| `openai_compat` | OpenAI et tout service compatible : DeepSeek, Mistral selon offre, FreeLLMAPI, serveurs locaux | SDK officiel `openai` avec `base_url` | Les capacités sont **déclarées dans la configuration**, jamais supposées : la compatibilité d'interface ne garantit ni le respect d'un schéma, ni la taille de contexte, ni l'appel d'outils. Sans sortie structurée native : JSON demandé dans la consigne, validation, une réparation au plus. |
| `openai_compat`, profil `local` | modèles du futur serveur (Ollama, vLLM, llama.cpp), étape C | SDK officiel `openai`, comme ci-dessus | Ce n'est pas un adaptateur distinct : le profil local de l'adaptateur compatible OpenAI, avec une `base_url` locale et des capacités déclarées. Coût marginal compté à zéro. Seul autorisé, avec les fournisseurs explicitement approuvés, pour les données de classe `private` (cible : aucune tâche n'en envoie). |
| `replay` | tests, rejeu d'une édition | aucune | Rend les réponses archivées, retrouvées par (tâche, version, empreinte de l'entrée). N'appelle jamais le réseau. |

**FreeLLMAPI** et les services gratuits sont évalués comme fournisseurs `openai_compat` **expérimentaux**. Ils restent :
- facultatifs et désactivables ;
- réservés aux tâches non critiques ;
- limités aux données publiques.

Une panne de leur part ne dégrade jamais une édition qui peut être servie autrement.

## 3 bis. Session Claude : ordres et réponses par fichiers

Une tâche planifiée de l'application Claude lance la commande de l'édition ([consigne](../deploy/tache_claude.md)). Python collecte, calcule, contrôle et rend ; la session cherche les causes et rédige. Tout passe par le dossier `ai/` de l'exécution :

| Fichier | Écrit par | Contenu |
|---|---|---|
| `orders/INDEX.md` | le code | ordres en attente, chemin exact de chaque réponse, commande à relancer |
| `orders/<clé>.md` | le code | consigne complète en français : ce qu'il faut produire, limites, règles, données, schéma |
| `orders/<clé>.json` | le code | la même demande, lisible par une machine |
| `answers/<clé>.json` | la session | `{key, input_sha256, model, completed_at, output}` |

1. La clé est `<tâche>-<8 premiers caractères de l'empreinte de l'entrée>`. Une réponse qui ne reprend pas `key` et `input_sha256` est refusée : elle ne sert jamais une autre entrée.
2. Sans réponse, l'ordre est écrit, l'exécution s'arrête (issue `waiting`, code 10) et reprend à la même étape quand elle est relancée. Relancer sans réponse n'écrit rien de plus.
3. **Deux ordres.** `research_press` à l'étape ③ : pages publiques lues dans le navigateur intégré ou en texte intégral, budget de pages et de temps, sites interdits, extraits mot pour mot, journal des pages. `write_edition` à l'étape ⑥ : tous les blocs rédigés, à partir du dossier seul, sans ouvrir de page.
4. Les extraits sont archivés dans le magasin brut (`capture: "session_extract"`) : le code ne détient pas la page, il ne peut donc pas en vérifier l'extrait. Trois garanties le compensent : une source « officielle » n'est admise que sur un hôte de `[ai.session] official_hosts` (ailleurs, elle est traitée comme de la presse) ; un document non daté, postérieur à l'arrêt ou d'un site interdit est refusé ; un document lu par un résumé ne prouve rien.
5. Un bloc refusé est redemandé, erreurs comprises, par `<clé>.repair1` puis `<clé>.repair2`, qui ne portent que sur les blocs en cause. Une réparation moins bonne que la réponse précédente est ignorée. Ensuite, le bloc manque, avec sa cause (`invalid_output`, `grounding_rejected` ou `advice_rejected`).
6. Avec `--no-wait`, une réponse absente est abandonnée : ses blocs manquent avec la cause `provider_unavailable`.
7. `python -m market_intelligence.ai.check_answer <réponse>` contrôle la forme avant de terminer. L'exécution refait tous les contrôles.

`edition.production.ai` vaut alors `{"mode": "session", "calls", "models", "cost_usd": 0}`.

## 4. Configuration

Section `[ai]`, désactivée par défaut. Extrait (tout est dans `default_config.toml`) :

```toml
[ai]
enabled = false
timeout_s = 180

[ai.session]
page_budget = 40
time_budget_minutes = 25
resume_command = "python -m market_intelligence.run"
forbidden_hosts = ["stoxx.com", "nasdaq.com", "…"]
official_hosts = ["federalreserve.gov", "europa.eu", "…"]

[ai.providers.session]
adapter = "session"
enabled = false
data_classes = ["public"]
repairs = 2

[ai.routes.write_edition]
candidates = ["session:claude"]
critical = true
allow_unevaluated = true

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

- **Mode nuage (session)** : `[ai] enabled = true` et `[ai.providers.session] enabled = true`. Aucune clé.
- **Mode API** : `pip install ".[ai]"`, la clé en variable d'environnement, `[ai] enabled = true` et `[ai.providers.anthropic] enabled = true`.
- Les identifiants de modèles et les prix sont des paramètres ([COST_CONTROL.md](COST_CONTROL.md)).
- `allow_unevaluated` vaut `false` par défaut. Il n'est mis à `true` que pendant la période d'amorçage d'une route (§8), puis retiré.

## 5. Routeur

Le routeur est déterministe. Il ne tient **jamais** compte de la confiance qu'un modèle s'attribue. Pour une tâche, il essaie les candidats de sa route, dans l'ordre. Il écarte un candidat si l'une des conditions suivantes est vraie :

1. Le fournisseur est désactivé, sans clé, ou son disjoncteur est ouvert (trois échecs consécutifs : coupé 30 minutes).
2. Les capacités ne suffisent pas : contexte estimé plus grand que `max_context_tokens`, ou classe de données non autorisée.
3. La qualité mesurée sur le jeu d'évaluation de la tâche (§8) est inférieure à `min_quality`. Un candidat jamais évalué n'est admis que si sa route porte `allow_unevaluated = true`, pendant la période d'amorçage seulement. Ses sorties passent les mêmes contrôles (§6).
4. Le coût estimé dépasse le budget restant. Une réserve est gardée pour les tâches `critical`, qui passent en premier.

Après un appel :
- sortie valide et contrôlée : le résultat est retenu ;
- `invalid_output` : une demande de réparation (deux pour la session), avec l'erreur de validation, puis le candidat suivant ;
- réponse déjà archivée du même bundle à la même entrée : reprise sans nouvel appel ;
- `Refused` ou panne après les nouvelles tentatives : candidat suivant.

Si aucun candidat n'aboutit, les blocs de la tâche (§1) sont absents. L'édition est alors dégradée : chaque bloc absent est inscrit dans `edition.production.missing[]`, avec son nom (`block`) et sa cause (`reason`).

## 6. Contrôle des sorties

Ordre fixe, chaque étape pouvant refuser :

1. Lecture JSON, puis validation par le schéma de la tâche (`jsonschema`).
2. **Contrôle de preuve.**
   - Extraction : l'extrait est présent mot pour mot dans le document archivé, et chaque nombre de la donnée figure dans l'extrait. Le contrôle peut réutiliser `provenance.value_in_extract` et `provenance._figures`, qui reconnaissent déjà les formats `0,62 %`, `0.62%`, `1 100,50` et `1,100.50` comme le même nombre.
   - Rédaction : chaque nombre du texte, avec son unité, figure dans une entrée du dossier **que le texte cite**, à l'arrondi affiché près. Exceptions énumérées : noms et échéances des instruments, années, dates et heures présentes dans le dossier, libellés courts. Les niveaux, variations du jour et valeurs de statistiques sont réservés aux tableaux et aux risques ; un chiffre n'a qu'une place ; un fait n'est présenté qu'une fois.
   - Catégorie d'un fait : le modèle propose, le vocabulaire ne peut que l'abaisser (rumeur, anticipation), `schema_v4.decide_category` tranche. Une rumeur reste dans le journal.
   - Hypothèses au conditionnel, avec leur lecture de rechange ; sens des variations, auteurs cités et références internes contrôlés.
3. Garde anti-recommandation (`find_advice`, formes de `sectors` et formes propres à la rédaction) sur tout texte rédigé. Le nom exact d'une société suivie (« Best Buy ») n'est pas un conseil.
4. **Validation du snapshot, en deux temps.**
   - Étape ④ : les données, dont les extractions, passent par `engine.validate(data, stage="data")`.
   - Étape ⑦ : le snapshot complet passe par `engine.validate`, avec la règle 0.4 du mode dégradé (blocs rédigés facultatifs, chaque absence inscrite dans `missing[]`), puis par les contrôles des blocs rédigés (scénarios, secteurs, hypothèses de marché, liens avec le portefeuille).

Un élément refusé est retiré et journalisé, avec sa cause. Il n'est jamais corrigé en silence.

## 7. Consignes versionnées

- Une tâche vit dans `ai/tasks/<tâche>/` : consigne, schéma de sortie, exemples (vides pour l'instant), numéro de version et empreinte de son contenu. Un contenu modifié sans nouvelle empreinte est refusé par les tests.
- Toute modification de consigne passe par une revue de code et une nouvelle version.
- Elle doit s'accompagner des résultats du jeu d'évaluation avant et après.
- Aucune consigne ni règle n'est modifiée automatiquement, ni après un échec isolé. Voir [LEARNING_METHODOLOGY.md](LEARNING_METHODOLOGY.md).

## 8. Évaluation des fournisseurs (cible)

Le routeur lit déjà les résultats datés (`ai/quality.py`, dossier `evaluations_dir`). La commande qui les produit et les jeux d'évaluation restent à écrire.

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

Un enregistrement par appel dans `ai_calls/calls-AAAA-MM.jsonl` (ajout seul ; PostgreSQL en phase 6, cible). D'autres lignes gardent les estimations engagées, les candidats écartés, les éléments refusés, les catégories changées, les ordres en attente et les alertes. Champs d'un appel :
- `call_id`, `bundle_id`, tâche et version ;
- fournisseur et modèle ;
- empreinte de l'entrée ;
- jetons d'entrée, de sortie et de cache ;
- coût calculé, latence ;
- statut, erreur ;
- empreinte de la réponse brute (la réponse elle-même est archivée à côté).

Ni clé, ni en-tête d'authentification, ni document entier n'y figurent.

Dans le snapshot, deux ajouts du schéma 0.5 renvoient à ce journal ([DATA_CONTRACT.md](DATA_CONTRACT.md) §5) :
- `*.extraction` sur chaque élément extrait par l'IA : `{call_id, task, task_version}` ;
- `edition.production.ai` : nombre d'appels, coût et modèles de l'édition.

## 10. Sécurité

- **Documents.** Ils sont placés dans le contexte entre délimiteurs. La consigne précise qu'ils sont des données à analyser et jamais des instructions. Une instruction trouvée dans un document n'a aucun effet : la sortie n'est qu'un JSON validé, qui ne peut modifier ni configuration, ni sources, ni permissions.
- **Classes de données.** Les données `private` (relevé de portefeuille fourni par l'utilisateur) ne partent que vers les fournisseurs qui l'autorisent explicitement, par défaut le modèle local seul.
- **Clés.** Une par fournisseur, en variable d'environnement, avec un plafond de dépense fixé chez le fournisseur quand il le permet. Sur le serveur, un secret systemd est envisagé ; systemd y est déclaré par l'utilisateur, à confirmer par l'audit de la phase 6.

## 11. État de la réalisation

Fait, testé sans réseau :
1. types, erreurs, adaptateur `replay`, journal des appels, budget ;
2. contrôle de preuve et validation par schéma ;
3. session : ordres, attente, réparations, recherche et rédaction, parcours complet par la commande de l'édition ;
4. routeur, disjoncteur et mode dégradé ;
5. adaptateurs `anthropic` et `openai_compat` (profil `local` compris) ;
6. tâches d'extraction et de rédaction ; `edition.production.ai` et `*.extraction`.

Cible :
1. un test d'intégration réel par adaptateur d'API, avec l'accord de l'utilisateur ;
2. jeux d'évaluation, commande d'évaluation, exemples des tâches ;
3. commande de synthèse des dépenses.
