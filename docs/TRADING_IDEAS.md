# Trading ideas : règle, mesure et limites

La partie 5 de la newsletter s'ouvre sur des valeurs repérées par une règle fixe. Le code applique la règle et tient le bilan (`market_intelligence.quant.ideas`, réglages `[quant.ideas]`). La recherche du matin ajoute la cause de la baisse, seulement quand une source ouverte la donne.

Une idée est une hypothèse tirée des cours. Ce n'est ni un conseil ni un ordre, et rien n'est envoyé à un courtier.

## 1. La règle

| Élément | Réglage | Valeur |
|---|---|---|
| Baisse | `fall_pct` en `fall_sessions` séances | 10 % ou plus en 5 séances, **pour la première fois** (la veille, le seuil n'était pas franchi) |
| Baisse partagée | `min_names` | 3 valeurs de l'univers au moins franchissent le seuil le même jour ; sinon, aucune idée |
| Choix | `top` | les 5 valeurs au volume relatif le plus faible (volume du jour / moyenne des 20 séances précédentes) |
| Hypothèse | `horizon` | la valeur fait mieux que la moyenne des membres pendant 20 séances, à partir de la clôture **qui suit** le signal |
| Invalidation | `invalid_pct` | une clôture 10 % sous le dernier cours affiché |

Deux univers : États-Unis (S&P 500) et Europe (Euro Stoxx 50 et CAC 40 réunis). Deux catégories d'actions d'une même société (Fox A et B) comptent pour une valeur. Un titre dont la variation du jour ressemble à un fractionnement non ajusté est écarté ; si elle survient pendant le suivi, l'idée reste affichée, « non mesurée ». Une Bourse fermée ce jour-là ne donne pas de nouvelle idée, mais ses idées en cours restent suivies.

La lecture est simple : quand plusieurs valeurs chutent ensemble, la baisse vient souvent du marché ou d'un secteur, et une partie s'efface dans le mois. Quand une valeur chute seule, la cause lui est propre et la mesure ne montre aucun rebond.

## 2. Ce que la règle a donné

Mesure du 29/12/2026 sur dix ans (29/12/2016 – 29/12/2026) : entrée à la clôture suivante, 20 séances, écart avec la moyenne des membres, en points. Sans frais ni dividendes.

| Règle | Cas | Écart moyen | Médiane | Au-dessus de la moyenne | Un cas sur vingt fait pire que |
|---|---|---|---|---|---|
| **États-Unis, règle affichée** | 3 351 | **+1,3** (t = 3,7) | +0,4 | 52 % | −17 |
| États-Unis, toutes les baisses partagées | 8 959 | +1,2 (t = 4,0) | +0,6 | 53 % | −16 |
| États-Unis, baisse isolée (1 ou 2 valeurs) | – | −0,3 (t = −1,0) | – | 46 % | – |
| **Europe, règle affichée** | 421 | **+1,8** (t = 3,3) | +1,3 | 56 % | −12 |
| Europe, toutes les baisses partagées | 679 | +0,9 | +0,4 | 53 % | −13 |

Le t compte les jours de signal, pas les valeurs : celles d'un même jour bougent ensemble.

- **Deux moitiés de la période** (États-Unis) : +1,2 et +1,2.
- **Autres horizons** (États-Unis, toutes) : +0,6 à 10 séances, +1,5 à 40 séances.
- **Autres seuils** (États-Unis, toutes) : +0,6 à −7 %, +0,7 à −8 %, +1,2 à −12 %, +1,3 à −15 %, +2,2 à −20 %.
- **Sortie au niveau d'invalidation** : le gain moyen baisse à +0,9 aux États-Unis et +1,4 en Europe, contre des pertes extrêmes un peu plus faibles (−14 et −11 au lieu de −17 et −12). Le niveau limite la perte ; il n'améliore pas la moyenne.

## 3. Essayé et rejeté

| Idée | Résultat (États-Unis, 20 séances) |
|---|---|
| Nouveau plus haut d'un an avec volume | −0,2 |
| Hausse de 5 % en une séance avec un volume double | −0,1 |
| Momentum seul | +0,3 (t = 0,9) |
| Baisse de 5 % d'une valeur parmi les plus fortes sur un an | +0,9 (t = 2,0), mais +0,2 puis +1,4 selon la moitié de la période |
| Toute règle à la baisse | aucun avantage |

## 4. Limites

- **Avantage mince.** À peine plus d'un cas sur deux fait mieux que la moyenne, ce qui n'est pas la même chose que monter : quand le marché baisse, une idée « au-dessus » peut perdre de l'argent. Quelques forts rebonds font la moyenne ; une série de pertes est normale.
- **Réglages choisis après coup.** Le choix des cinq volumes les plus faibles a été retenu sur les mêmes données : le vrai gain est sans doute plus faible.
- **Biais de survie.** Mesure sur dix ans aux États-Unis : composition de l'indice à chaque date, mais 109 des 200 valeurs sorties n'ont plus de cours. Mesure sur dix ans en Europe et bilan de l'année des deux univers : composition d'aujourd'hui, donc un biais plus fort.
- **Frais, impôts et dividendes** absents.
- **Cas groupés.** Les idées arrivent par vagues, dans les marchés agités, et tombent souvent sur les mêmes secteurs.
- **Résultats.** Une publication pendant l'horizon peut tout changer : sa date est affichée quand le calendrier la donne.

## 5. Suivi et bilan affichés

À chaque édition, la règle est appliquée de nouveau à toutes les séances du panneau (400 jours environ).

- **En cours** : les trois derniers jours d'idées, l'évolution de chaque valeur depuis l'entrée, celles passées sous leur niveau d'invalidation, et l'écart moyen avec les autres membres. Les jours plus anciens sont résumés : leur écart moyen et le nombre d'idées invalidées.
- **Bilan**, toujours en écart avec la moyenne des valeurs : les idées arrivées à terme sur la période du panneau, avec le pire cas et le nombre d'idées non mesurées, puis la mesure sur dix ans (`record`, une constante de la configuration). Une idée invalidée reste comptée jusqu'à son terme, comme dans la mesure sur dix ans.

Il n'y a pas de registre : un cours corrigé par la source ou un changement de la liste des membres modifie donc aussi le passé.

`record` ne vaut que pour les réglages ci-dessus. Changer un seuil demande de refaire la mesure.

## 6. Champs

`quant.ideas[]` du snapshot : `universe`, `date`, `asof`, `currency`, `crossed` (valeurs qui franchissent le seuil), `new[]` (`ticker`, `name`, `sector`, `change_1d`, `fall`, `volume_ratio`, `reference`, `before`, `invalid`, puis `reason` et `source_ids` quand la recherche a trouvé la cause), `open[]` (`date`, `sessions`, `rows[]` avec `change` et `relative`, nuls quand l'idée n'est pas mesurée, et `invalidated`), `closed` (`since`, `n`, `unmeasured`, `mean`, `worst`, `won_pct`), `record`, `rule`, `source_ids`.

`reports/newsletter.json` publie les mêmes idées dans `ideas` : voir [ALPHA_LAB_INTEGRATION.md](ALPHA_LAB_INTEGRATION.md).
