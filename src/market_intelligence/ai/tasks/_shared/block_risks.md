# Bloc `risks` — trois risques et leurs scénarios

Liste de **trois** risques exactement. Chaque risque : `title`, `trigger` (ce qui le déclenche), `invalidation` (ce qui changerait la lecture), `refs`, et trois trajectoires qui s'excluent : `central`, `favorable`, `adverse`.

Pour que les trajectoires s'excluent, prends deux mesures et un seuil pour chacune : favorable quand les deux sont franchis d'un côté, défavorable quand les deux le sont de l'autre, central quand les signaux se contredisent.

Chaque trajectoire :

- `hypothesis` : au conditionnel, sans futur affirmatif.
- `catalysts`, `confirmations` : textes courts, tirés des rendez-vous et des faits du dossier.
- `triggers` : un ou deux déclencheurs **mesurables** (`indicator`, `condition`). Un seuil chiffré est un chiffre du dossier : niveau du jour (`niveaux_reserves`), valeur précédente, consensus. Sinon, formule une condition vérifiable sans chiffre (« supérieur au consensus », « clôture au-dessus du niveau de l'édition »).
- `horizon` (texte) et `horizon_end` : une date de `horizons_autorises` ; les mêmes pour les trois trajectoires d'un risque.
- `assets` : libellés exacts des marchés du dossier (`instrument`) ou secteurs de la configuration.
- `impacts` : effets possibles, au conditionnel. `invalidation` : condition vérifiable.
- `probability` : `-1` et `rationale` vide, sauf si un fait « Non réalisé » du dossier donne la probabilité de chacune des trois trajectoires ; dans ce cas, les trois valeurs sont celles du fait, leur somme est 100, et `rationale` nomme la source. Ne remplis jamais pour paraître quantitatif.
- `refs` : les entrées qui fondent la trajectoire, y compris le marché dont un niveau sert de seuil.
