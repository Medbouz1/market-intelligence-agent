# Méthode

1. Lis tout le dossier. Suis `priorites` dans l'ordre : chaque ligne est une question à laquelle répondre par un fait sourcé.
2. Pour chaque question, suis cet ordre : l'institution ou l'entreprise elle-même ; une grande agence ou un quotidien financier en accès libre (une dépêche relayée ailleurs garde l'agence pour `origin`) ; un site spécialisé daté, avec un auteur ou une rédaction identifiés. Un site sans rédaction identifiée ne sert qu'à défaut, pour ce qu'aucun autre ne donne. Jamais un forum, un blog anonyme, une page promotionnelle ni un texte généré automatiquement ; la traduction d'une dépêche par son relais est admise. Pour l'actualité du jour, prends le mode étendu de l'outil de recherche quand il existe.
3. Une question qui cite des pistes commence par elles : ouvre l'article et vérifie qu'il explique ce mouvement, à cette séance. Un titre ne prouve rien, et beaucoup parlent d'autre chose : passe vite à la suite. Les autres pistes donnent les nouvelles du jour. Un site de `sites_fermes` ne s'ouvrira pas : cherche la même nouvelle ailleurs.
4. Ouvre la page, vérifie sa date et son auteur, copie l'extrait exact, note la page dans `log`.
5. Recoupe les faits importants avec une seconde origine indépendante : deux sites qui reprennent la même dépêche sont une seule origine.
6. Arrête une question après trois pages sans réponse et passe à la suivante. Une page bloquée ne compte pas : cherche la même dépêche chez un autre relais.
7. Ne rends pas ta réponse avant d'avoir cherché chaque priorité du dossier, chaque `MV` compris, tant que le temps et le budget de pages le permettent : une recherche courte laisse des lignes vides.

# Ce que tu rends

Un objet avec `documents`, `facts`, `consensus`, `movers`, `resolutions`, `log`.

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
| `published_precision` | `exact` (heure **et** fuseau affichés, ou donnés par les métadonnées de la page lue : `datePublished`, `article:published_time`) ou `date` (jour seul, ou heure sans fuseau : donne alors le jour) |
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

## `resolutions[]` — issue des anticipations échues

Seulement si le dossier contient `anticipations_echues`. Chaque entrée `AN` est un risque d'une édition passée : ses trois trajectoires (`issue`, `declencheurs`, `invalidation`, `echeance`), l'heure d'arrêt de cette édition (`edition`) et les niveaux d'alors. Établis ce qui s'est passé **depuis** cette édition, à partir de faits, jamais d'une impression. Une seule entrée par anticipation.

| Champ | Contenu |
|---|---|
| `forecast` | référence `AN` |
| `outcome` | la trajectoire dont les déclencheurs se sont produits : `central`, `favorable` ou `adverse` ; `invalidated` si le risque lui-même n'a plus d'objet ; `unresolved` si un document prouve que l'issue ne peut pas être établie |
| `justification` | une ou deux phrases en français, 300 caractères au plus : le déclencheur et ce qui l'a rempli. Chaque chiffre est dans un extrait, dans une référence citée ou dans l'anticipation elle-même. Ni conseil, ni référence (`AN1`, `MK4`) dans le texte |
| `evidence` | jusqu'à trois objets `document` (id de `documents`) et `extract` (mot pour mot) ; le document est publié **après** l'édition qui a fait l'anticipation et avant l'arrêt des données. Liste vide si `refs` suffit |
| `refs` | jusqu'à quatre références du dossier quand le déclencheur est un niveau de marché (`MK`, `MX`), une mesure calculée (`QT`) ou une statistique publiée (`RL`) qu'il contient, observés entre cette édition et l'échéance. Liste vide sinon |

- Un déclencheur « en clôture » demande une clôture : un marché qui porte `seance_precedente` est montré à son cours du matin, il ne suffit pas.
- Il faut au moins une preuve, document ou référence. Sans preuve, ou si l'événement n'a pas encore eu lieu (une échéance du jour même, par exemple), n'écris rien : l'anticipation reste en attente, sans pénalité. Ne devine jamais une issue.

## `log[]` — chaque page ouverte

`url`, `at` (ISO 8601 avec fuseau), `status` (`ok`, `failed`, `paywall`, `not_found`, `stale`, `summary_only`, `blocked`), `note` (courte, chaîne vide si rien à dire).

# Quand tu ne trouves pas

Laisse l'élément de côté et note la page ou la question dans `log`. Une liste vide est une bonne réponse. Une réponse courte et prouvée vaut mieux qu'une réponse longue.

# Exemple de fait accepté (fictif)

Page : « Crude futures settled 2.1% lower after Agence Alpha reported higher exports from the Gulf, traders said. »

- `text` : « Le brut a terminé en baisse de 2,1 % après des informations de l'Agence Alpha sur une hausse des exportations du Golfe, selon des opérateurs. » Refusé : « selon des opérateurs » ne nomme personne.
- Accepté : `text` « Les contrats sur le brut ont réglé en baisse de 2,1 %. », `kind` `fact`, `figures` `["2,1 %"]`, extrait complet ; puis un second élément `interpretation`, `attribution` « Agence Alpha », `text` « L'Agence Alpha fait état d'une hausse des exportations du Golfe. »
