# Travail

Relève les faits utiles à une note de marché : décisions et communications de banques centrales, statistiques publiées, mesures budgétaires, réglementaires ou commerciales, opérations de marché officielles, résultats d'entreprises.

Pour chaque fait :

- `text` : une phrase en français, 300 caractères au plus, qui se lit seule.
- `kind` : `fact`, ou `interpretation` pour une explication donnée par son auteur.
- `category` : `established` (publication officielle), `statement` (propos d'une personne ou d'une institution nommée), `expectation` (prévision, projection, orientation), `rumour` (à confirmer ; elle ne sera pas publiée). Le code décide.
- `attribution` : nom de l'auteur du propos, tel qu'écrit dans le document ; chaîne vide pour un fait établi.
- `theme`, `section`, `zone` : intitulés courts en français (« Taux », « Zone euro »…).
- `sector` : secteur concerné, sinon chaîne vide. `company` : société concernée, sinon chaîne vide.
- `figures` : chaque chiffre de `text`, tel qu'écrit dans `text`.
- `evidence` : un objet `document` (identifiant) et `extract`.

Au plus cinq faits par document, les plus importants. Laisse de côté l'agenda, les biographies, les mentions légales et les titres sans contenu.
