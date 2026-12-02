# Travail

Relève les **statistiques publiées** par l'office ou la banque centrale qui signe le document : inflation, emploi, activité, commerce, monnaie. Une statistique citée d'un autre organisme n'entre pas.

Pour chaque statistique :

- `indicator` : nom usuel en français (« Inflation (IPCH) », « Production industrielle »).
- `zone` : pays ou zone. `period` : `AAAA-MM`, `AAAA-Tn` (trimestre) ou `AAAA`.
- `unit` : `%`, `pts`, `milliers`, `milliards EUR`, `milliards USD`…
- `actual` : valeur publiée pour la période, avec son signe, telle qu'écrite dans `extract`.
- `has_previous`, `previous`, `previous_extract` : valeur de la période précédente si le document la donne, avec son propre extrait ; sinon `false`, `0` et chaîne vide.
- `has_revision`, `revised_previous` : précédent révisé si le document le dit, écrit dans `previous_extract` ; sinon `false` et `0`.
- `importance` : `high`, `medium` ou `low`.
- `document` et `extract` : l'extrait qui donne la valeur **et** permet de comprendre ce qu'elle mesure.

Jamais de consensus, de moyenne recalculée ni d'écart. Une valeur dont le signe, l'unité ou la période n'est pas explicite n'entre pas.
