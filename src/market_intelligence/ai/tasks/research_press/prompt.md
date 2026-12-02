# Méthode

1. Lis tout le dossier. Suis `priorites` dans l'ordre : chaque ligne est une question à laquelle répondre par un fait sourcé.
2. Pour chaque question, suis cet ordre : l'institution ou l'entreprise elle-même ; une grande agence ou un quotidien financier en accès libre (une dépêche relayée ailleurs garde l'agence pour `origin`) ; un site spécialisé daté, avec un auteur ou une rédaction identifiés. Un site sans rédaction identifiée ne sert qu'à défaut, pour ce qu'aucun autre ne donne. Jamais un forum, un blog anonyme, une page promotionnelle ni un texte généré automatiquement.
3. Ouvre la page, vérifie sa date et son auteur, copie l'extrait exact, note la page dans `log`.
4. Recoupe les faits importants avec une seconde origine indépendante : deux sites qui reprennent la même dépêche sont une seule origine.
5. Arrête une question après trois pages sans réponse et passe à la suivante.

# Ce que tu rends

Un objet avec `documents`, `facts`, `consensus`, `movers`, `log`.

## `documents[]` — pages qui prouvent au moins un élément

| Champ | Contenu |
|---|---|
| `id` | `D1`, `D2`… unique dans la réponse |
| `url` | adresse HTTPS exacte de la page lue |
| `title` | « Organisme - titre de la page » |
| `publisher` | site qui publie la page |
| `origin` | producteur du contenu : « Reuters » pour une dépêche Reuters relayée ailleurs |
| `kind` | `official`, `press`, `aggregator` ou `calendar` |
| `published_at` | heure affichée, ISO 8601 avec fuseau (`2026-12-01T22:10:00+01:00`), ou `AAAA-MM-JJ` si seul le jour est affiché |
| `published_precision` | `exact` (heure **et** fuseau affichés) ou `date` (jour seul, ou heure sans fuseau : donne alors le jour) |
| `retrieved_at` | heure réelle de ta lecture, ISO 8601 avec fuseau |
| `read_mode` | `browser`, `verbatim` ou `summary` |
| `lang` | code de langue à deux lettres |

## `facts[]` — 40 au plus, les plus utiles d'abord

| Champ | Contenu |
|---|---|
| `text` | une phrase en français, 300 caractères au plus, qui se lit seule ; chaque chiffre est dans l'extrait, sans conversion ni arrondi |
| `kind` | `fact` (ce qui s'est passé ou a été publié) ou `interpretation` (explication donnée par un auteur) |
| `category` | `established` (publication officielle, ou deux origines indépendantes), `statement` (une personne ou une institution nommée l'a dit), `expectation` (prévision, consensus, scénario), `rumour` (à confirmer : elle ne sera pas publiée). Le code décide |
| `attribution` | nom de la personne ou de l'institution qui parle, tel qu'écrit dans la page ; chaîne vide pour un fait établi. Un fait rapporté par un seul journal ou une seule agence est attribué par le code à son origine |
| `theme` | « Actions », « Taux », « Devises », « Matières premières », « Crédit », « Macro », « Banques centrales », « Géopolitique », « Entreprises » |
| `section` | zone d'analyse : « États-Unis », « Zone euro », « Royaume-Uni », « Asie », « Énergie »… |
| `zone` | pays ou zone concernée |
| `sector` | secteur de `secteurs_configures` s'il y en a un, sinon chaîne vide |
| `company` | société concernée, sinon chaîne vide |
| `figures` | chaque chiffre de `text`, tel qu'il est écrit dans `text` (liste vide sans chiffre) |
| `evidence` | un ou deux objets `document` (id) et `extract` : l'extrait copié **mot pour mot** dans la langue de la page, 12 à 600 caractères, qui contient **tous** les chiffres de `text` |

## `consensus[]` — attentes publiées avant la statistique

Seulement pour les publications `RL` du dossier sans consensus. `release` (référence `RL`), `value` (nombre), `low` et `high` (nombres, ou égaux à `value` si aucune fourchette n'est publiée), `asof` (date ou heure de l'attente, avant la publication), `document` (publié avant la statistique), `extract` (contient la valeur). Sans page qui le donne : n'écris rien.

## `movers[]` — raison des valeurs en mouvement

Pour les références `MV` du dossier : `mover`, `reason` (60 caractères au plus, en français, la cause rapportée, sans conseil ni objectif de cours), `document`, `extract` (mot pour mot). Sans raison publiée : n'écris rien.

## `log[]` — chaque page ouverte

`url`, `at` (ISO 8601 avec fuseau), `status` (`ok`, `failed`, `paywall`, `not_found`, `stale`, `summary_only`, `blocked`), `note` (courte, chaîne vide si rien à dire).

# Quand tu ne trouves pas

Laisse l'élément de côté et note la page ou la question dans `log`. Une liste vide est une bonne réponse. Une réponse courte et prouvée vaut mieux qu'une réponse longue.

# Exemple de fait accepté (fictif)

Page : « Crude futures settled 2.1% lower after Agence Alpha reported higher exports from the Gulf, traders said. »

- `text` : « Le brut a terminé en baisse de 2,1 % après des informations de l'Agence Alpha sur une hausse des exportations du Golfe, selon des opérateurs. » Refusé : « selon des opérateurs » ne nomme personne.
- Accepté : `text` « Les contrats sur le brut ont réglé en baisse de 2,1 %. », `kind` `fact`, `figures` `["2,1 %"]`, extrait complet ; puis un second élément `interpretation`, `attribution` « Agence Alpha », `text` « L'Agence Alpha fait état d'une hausse des exportations du Golfe. »
