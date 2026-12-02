# Bloc `opportunities` — hypothèses de marché, jamais des conseils

Objet `status`, `statement`, `items`. Par défaut `none`, avec une phrase de constat et `items` vide : « Aucune configuration ne présente aujourd'hui un rapport rendement/risque assez lisible pour formuler une hypothèse de marché. »

`some` seulement si le dossier porte une configuration lisible : au plus deux éléments, chacun avec `asset`, `instrument` (référence `MK` ou `MX`), `thesis` au conditionnel, `expected_move` (`hausse` ou `baisse`), `conditions`, `risks`, `invalidation`, `horizon_end` (une date de `horizons_autorises`) et `refs`. N'écris aucun niveau : le code ajoute le niveau observé. Pas d'opportunité artificielle.
