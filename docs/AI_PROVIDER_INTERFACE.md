# Couche IA : tâches, session, fournisseurs

Le moteur ne connaît aucun fournisseur. Il soumet une **tâche** et reçoit un **résultat** que le code contrôle. Code : `src/market_intelligence/ai/`.

**Décision du propriétaire (29 décembre 2026).** MIA est un agent hybride : le code fait tout ce qui s'automatise, une IA cherche et rédige. Cette IA est la session Claude de l'abonnement ; une API la remplace quand la session s'arrête, disparaît, ou que l'abonnement prend fin. Le même choix vaut pour la newsletter, les études et les questions.

| Mode | Qui répond | État |
|---|---|---|
| Session (défaut) | une session Claude de l'abonnement du propriétaire, par fichiers (§3 bis) ; aucune clé, aucun coût d'API | en place, chaque jour ouvré |
| Session, avec une API en secours | la session ; un modèle d'Anthropic, d'OpenAI ou de tout service compatible quand elle ne répond pas (§4) | essayé le 29 décembre 2026 sur des copies du projet, avec un serveur d'essai : session jamais venue, session arrêtée après sa recherche, étude et question sans Claude, service injoignable. Jamais avec la clé d'un vrai compte |
| API seule | le même modèle, pour tout, sans Claude (`--principal`) | essayé de bout en bout, sur des éditions d'essai |
| Local | un modèle de l'ordinateur (Ollama, vLLM, llama.cpp), par la même commande | même code que l'API ; jamais essayé avec un vrai modèle local |

La configuration livrée éteint toute l'IA. `deploy/cloud.toml` allume la session. Le rendu d'un snapshot ne dépend d'aucun fournisseur.

## 1. Ce que fait l'IA, ce qu'elle ne fait pas

| L'IA fait | L'IA ne fait pas |
|---|---|
| choisir les titres à ouvrir et les mots à chercher ; tirer des pages des causes et du contexte, avec des extraits exacts | calculer une variation, une surprise, un écart, un indicateur, une probabilité |
| proposer une catégorie pour un fait | décider qu'un fait est établi : le code le fait ([ARCHITECTURE.md](ARCHITECTURE.md) §6) |
| rédiger à partir du dossier calculé | citer un chiffre absent d'une entrée qu'elle cite |
| proposer des déclencheurs et des invalidations de scénarios | recommander d'acheter ou de vendre, passer un ordre |
| écrire son fichier de réponse | écrire un autre fichier, modifier la configuration ou les sources |

**Dossier.** Le code le construit avec le rapport calculé et les faits prouvés. Chaque entrée porte une référence : `F` (fait), `MK` et `MX` (marchés), `RL` (publication), `SP` (écart de taux), `RG` (régime), `CM` (co-mouvement), `QT` (mesure calculée), `EV` (rendez-vous), `MV` (valeur en mouvement), `HL` (communiqué). Un texte cite ces références ; le code les remplace par les sources.

**Tâches.**

| Tâche | Étape | Ce qu'elle rend | Fournisseur |
|---|---|---|---|
| `research_press` | 3 | faits prouvés, consensus datés, raisons des valeurs en mouvement, journal des pages | session |
| `plan_research`, `read_pages` | 3 | la même recherche, pour un modèle sans navigateur (§3 ter) | API |
| `write_edition` | 6 | tous les blocs rédigés, en une réponse | session, API |
| `extract_facts`, `extract_events`, `extract_releases` | 3 | faits, rendez-vous, statistiques lus dans les documents archivés | API |
| `write_summary` | 6 | `summary`, `macro`, `cross_signal` | API |
| `write_diagnostic` | 6 | `diagnostic`, `key_event` | API |
| `write_risks` | 6 | `risks` (trois risques, trois trajectoires) | API |
| `write_cross_asset` | 6 | `cross_asset.readings` | API |
| `write_sectors` | 6 | `sectors`, `opportunities` | API |
| `write_watch` | 6 | `watchlist` | API |

Avec un modèle d'API, `write_edition` écrit tout en une réponse. Les tâches `write_*` plus petites servent ensuite pour les seuls blocs qui manquent encore. Les études ont leurs propres tâches (`equity/tasks.py`), la question d'AlphaLab aussi (`ai/ask.py`).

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
| `anthropic` | Claude par l'API (bibliothèque officielle) | clé dans `MIA_ANTHROPIC_API_KEY`, un nom à part : `claude -p` dépense toute clé `ANTHROPIC_API_KEY` présente au lieu de l'abonnement ([documentation](https://code.claude.com/docs/en/authentication)). Accès facturé à l'usage : un abonnement ne sert jamais d'API. Éteint tant qu'il n'est pas branché (§4) |
| `openai_compat` | OpenAI, Gemini, Mistral, DeepSeek, xAI, Groq, OpenRouter, Ollama, tout service compatible | la forme des requêtes que le serveur accepte est trouvée au branchement ; seul le format JSON simple est supposé accepté quand un schéma l'est. Éteint tant qu'il n'est pas branché |
| `replay` | tests, rejeu d'une édition | réponses archivées, jamais le réseau |

Un modèle local passe par `openai_compat`, pas par un adaptateur à part.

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
3. **Recherche (`research_press`, étape 3).** Les priorités sont classées par le code : mouvements du jour, publications, valeurs en mouvement, communiqués, rendez-vous. 40 pages au plus, environ 25 minutes (`[ai.session]`). Sites exclus : `forbidden_hosts`, vide à ce jour.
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

**Pistes.** Avant l'ordre de recherche, le code réunit des titres de presse datés (`ai/leads.py`) : cinq fils ouverts, et une recherche Yahoo par nom pour chaque valeur qui bouge, dans la langue de sa place de cotation. La session les reçoit dans le dossier et n'a plus à les chercher. Un titre est une piste, jamais une preuve : la page doit être ouverte. Un site qui a refusé toutes les pages demandées (trois au moins) dans les 14 dernières éditions est nommé dans l'ordre et laissé de côté ; il revient quand ces refus sortent du journal.

## 3 ter. Recherche par un modèle sans navigateur

Un modèle d'API ne peut pas ouvrir de page. Le code le fait pour lui (`ai/agent.py`, `ai/pages.py`) :

1. **Le modèle choisit** (`plan_research`) : les titres à ouvrir, et jusqu'à huit recherches de quelques mots.
2. **Le code ouvre et cherche.** 40 pages au plus. Il respecte `robots.txt`, lu selon sa norme (RFC 9309) et demandé trois fois si le site est en panne. Il garde le texte de l'article seul, et laisse fermées les pages que l'éditeur déclare payantes, les captchas et les refus.
3. **Le modèle lit** (`read_pages`) par groupes de pages, et rend des faits avec leur extrait.
4. **Le code prouve.** Il détient la page : l'extrait doit s'y trouver mot pour mot. C'est plus sûr que la session, dont le code ne voit pas les pages (§3 bis, point 5).
5. **Un second tour** repart des priorités sans réponse, puis la recherche s'arrête.
6. **Ce qui manque est dit.** Une demande restée sans réponse (budget atteint, panne, sortie invalide) est comptée : « recherche incomplète : 3 demandes à l'IA sans réponse (budget atteint) », dans la newsletter comme dans l'étude.

Chaque appel ne reçoit que ce qui lui sert : les titres pour choisir, les priorités pour lire.

**Limites.** La recherche passe par les titres de Yahoo : le modèle ne parcourt pas tout le web, comme le fait la session. Pour une étude, les dépôts officiels ne sont lus que pour les sociétés qui déposent à la SEC ; pour une société européenne, il n'a que la presse et les communiqués relayés par Yahoo.

## 4. Configuration

Section `[ai]` de `default_config.toml`. Extrait :

```toml
[ai]
enabled = false

[ai.session]
page_budget = 40
time_budget_minutes = 25
resume_command = "python -m market_intelligence.run"
forbidden_hosts = []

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

- **Session** : `[ai] enabled = true` et `[ai.providers.session] enabled = true` (c'est `deploy/cloud.toml`).
- **API** : une commande, sans toucher à la configuration.

```bash
python -m pip install -e ".[ai]"                                        # une fois
python -m market_intelligence.ai.connect                                # services connus, clés présentes ou absentes
python -m market_intelligence.ai.connect mistral:mistral-large-latest   # brancher service:modèle en secours de la session Claude
python -m market_intelligence.ai.connect mistral:mistral-large-latest --principal    # lui confier tout, sans Claude
python -m market_intelligence.ai.connect session                        # débrancher : la session Claude seule
```

Quand le secours prend le relais, sans rien demander :

| Travail | Le secours commence |
|---|---|
| newsletter | quand la session ne l'a pas commencée 10 minutes après l'heure, ou n'a plus bougé depuis 20 minutes. Le service local le vérifie chaque minute, sous Windows ; il attend d'avoir Internet, et compte ces minutes depuis le réveil du PC. Un seul essai par jour ; redémarrer le PC en permet un autre |
| étude, question (service local) | dès que la session échoue, dépasse son délai, ou que Claude Code est absent |
| toute commande lancée à la main | avec `--backup` : `market_intelligence.run`, `market_intelligence.equity.run`, `market_intelligence.ai.ask` |

Les étapes que la session a finies sont gardées, sa recherche par exemple ; une rédaction restée en correction est refaite en entier. Si le modèle ne rend rien (clé refusée, crédit ou plafond épuisé, service en panne), l'édition reste en attente, avec tout ce que la session a écrit, et une fenêtre dit quoi vérifier. Deux éditions ne s'écrivent jamais en même temps (verrou, code 3), et une session qui revient trouve l'édition terminée. Tant que la session répond, le secours ne reçoit rien et ne coûte rien. Avec `--principal`, le service lance lui-même la newsletter à l'heure : la tâche planifiée de Claude ne sert plus.

Une clé expire, un crédit s'épuise : relancer la commande de branchement de temps en temps refait l'essai.

| Service | Variable de la clé |
|---|---|
| `anthropic` | `MIA_ANTHROPIC_API_KEY`, jamais `ANTHROPIC_API_KEY` (§3) |
| `openai` | `OPENAI_API_KEY` |
| `gemini` | `GEMINI_API_KEY` |
| `mistral` | `MISTRAL_API_KEY` |
| `deepseek` | `DEEPSEEK_API_KEY` |
| `xai` | `XAI_API_KEY` |
| `groq` | `GROQ_API_KEY` |
| `openrouter` | `OPENROUTER_API_KEY` |
| `ollama` | aucune |
| tout autre service compatible | `--adresse https://…/v1 --cle NOM_DE_LA_VARIABLE` |

Ce que fait la commande :

1. elle lit la clé dans l'environnement. Une clé ajoutée ou remplacée dans le compte Windows sert tout de suite, sans redémarrage, si le nom de sa variable finit par `KEY`. Elle ne l'écrit et ne l'affiche jamais ;
2. elle prend le contexte, la sortie maximale et les prix dans les options `--contexte`, `--sortie`, `--prix ENTRÉE SORTIE`, sinon dans la configuration, sinon dans un catalogue public. Un prix qui varie doit être donné ;
3. elle pose une petite question au modèle, avec un schéma imposé, puis un format JSON, puis une simple consigne, et garde la première forme qui donne une réponse conforme ;
4. elle affiche le coût estimé d'une édition. Elle avertit si un plafond ne suffit pas, pour l'édition ou pour une étude le même jour (`--plafond DOLLARS`), et si le modèle est trop petit ;
5. elle enregistre le choix dans `control/ai.json`, sur l'ordinateur, jamais dans git. En cas d'échec, le choix précédent reste.

Il faut environ 120 000 jetons de contexte, et 14 000 en sortie : la rédaction d'une édition en demande 24 000, mais elle se fait bloc par bloc quand le modèle ne peut pas tout rendre d'un coup. Un serveur Ollama accorde peu de contexte par défaut : le régler sur le serveur (`OLLAMA_CONTEXT_LENGTH`) et au branchement (`--contexte`).

Autres réglages :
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

Une étude et une édition peuvent tourner ensemble : chacune écrit à son tour. Ni clé ni document entier n'y figurent : les clés configurées sont masquées, les textes longs sont coupés.

Dans le snapshot : `extraction` sur un élément venu de l'IA, `edition.production.ai` pour l'édition ([DATA_CONTRACT.md](DATA_CONTRACT.md) §5).

## 10. Sécurité

- Les documents et le dossier sont placés entre des balises qui portent leur empreinte. La consigne dit que ce sont des données, jamais des instructions.
- La réponse n'est qu'un JSON contrôlé. Elle ne peut changer ni la configuration, ni les sources, ni les permissions.
- Les limites de la session (fichiers, sites, comptes, courtier) sont écrites dans chaque ordre. Le code vérifie le résultat ; il ne surveille pas la session.
- Les données de classe `private` (relevé de portefeuille) ne partent que vers un fournisseur qui l'autorise. Aucune tâche n'en envoie aujourd'hui.

## 11. État

Fait et testé sans réseau : types, erreurs, journal, budget, routeur, contrôles, session (ordres, attente, réparations, parcours complet par la commande), adaptateurs d'API, tâches. Les tests des adaptateurs demandent les bibliothèques des fournisseurs (`pip install -e ".[ai]"`) : sans elles, la plupart sont sautés. Une édition complète a été produite avec une session le 2 décembre 2026.

Le 29 décembre 2026, des éditions d'essai complètes ont été produites par l'adaptateur `openai_compat`, avec une vraie collecte et un vrai modèle derrière un serveur d'essai local ([COST_CONTROL.md](COST_CONTROL.md) §3).

À faire : un essai avec la vraie clé de chaque service, jeux et commande d'évaluation, commande de synthèse des dépenses.
