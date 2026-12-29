# Méthode du moteur quantitatif

Le paquet `market_intelligence.quant` calcule le bloc `quant` du snapshot 0.6. Code seul : ni réseau, ni IA, ni numpy. Les seuils et les listes sont dans la section `[quant]` de la configuration.

Les chiffres décrivent des mesures passées. Ils ne prévoient rien et ne recommandent rien.

## 1. Règles communes

**Données.** Séries archivées du bundle (`series`), observations du bundle, historique local, marchés du snapshot. Chaque chiffre cite ses documents (`source_ids`).

**Point-in-time.** Une séance compte si sa clôture (date et `close_time` dans son fuseau) ne dépasse pas `edition.asof`, quel que soit le lecteur de séries. Sans heure de clôture : jusqu'à la veille, à Paris. Un document publié après l'arrêt, une observation tardive, estimée ou contredite ne sert pas.

**Séries homogènes.** Un seul type de donnée, une seule unité, une seule échéance. Une série de contrats successifs (sans échéance) est refusée. Dernière séance trop ancienne (`[instruments.staleness]`) : refusée.

**Échantillon.** Sous le minimum, la valeur est vide et `reason` dit pourquoi. Aucune valeur partielle.

**Arrondi.** Aucun dans le bloc, sauf pentes et écarts de courbes (`curves.py`, points de base entiers). Le rendu arrondit une fois.

**Sauts suspects** (`[quant.jumps]`). Variation d'une séance d'au moins 60 %, ou prix divisé par deux à 3 % près : fractionnement non ajusté ou erreur probable. Un titre est écarté et nommé ; un fonds voit sa série reprise après le saut. Une vraie chute de 50 % serait écartée aussi : la note la signale.

**Indépendance.** Un sous-bloc en échec est absent ; les autres sont calculés. `meta[<sous-bloc>]` donne toujours `source_ids` et `note`.

**Sources.** `quant.build` ajoute à `snapshot["sources"]` les documents cités, et rien d'autre. `quant.compute` ne modifie rien et les renvoie. Un document de série sans date de publication prend le jour (Paris) de la dernière séance utilisée, précision `date`.

**Contrôle.** `python -m market_intelligence.quant --bundle b.json --snapshot s.json --raw raw/ [--history-dir h] [--only volatility]` imprime le bloc.

## 2. Horizons (`horizons`)

- **Définition.** Variation de l'observation affichée depuis une clôture de référence de **sa** série. Prix en %, taux et écarts en points de base, volatilité en points.
- **Formules.** Prix : `100 × (dernier / référence − 1)`. Taux : `100 × (dernier − référence)`.
  - `1d` : clôture précédente. `5d` : cinq séances plus tôt.
  - `mtd`, `ytd` : dernière clôture avant le mois, l'année.
  - `1y` : dernière clôture au plus tard un an plus tôt.
  - `dist_high_52w`, `dist_low_52w` : écart au plus haut et au plus bas des clôtures de 52 semaines.
  - `streak` : nombre signé de séances **achevées** de même sens ; minorant si l'historique est tronqué (note).
- **Références.** `horizons.py` (tolérance de 7 jours, séries quotidiennes). `refs` donne chaque date.
- **Dernière séance (`session`).** Quand l'observation affichée est un cours du matin (au comptant, contrat à terme), la ligne donne aussi la dernière séance achevée de sa série : date, clôture, variation depuis la séance d'avant, dans l'unité de l'instrument, et date de référence. Vide pour une clôture, un fixing ou un taux, et avec moins de deux clôtures.
- **Données.** Série de même type et même échéance, sinon historique local et observations du bundle. Sans rien de son type : la ligne est celle de la série seule, et la note le dit.
- **Limites.** Clôtures, pas extrêmes de séance. Dividendes exclus. Un future est suivi sur **son** contrat : sa performance n'est pas celle d'un investissement reconduit. Contrôle d'unité : observation à plus de 25 %, 100 pb ou 40 points de la dernière clôture, refusée.
- **Ce que cela ne dit pas.** Ni tendance future, ni performance en euros.

## 3. Courbes miniatures (`sparklines`)

- **Définition.** Les 60 dernières clôtures achevées, dans l'ordre, pour les 12 marchés et les codes de la rotation.
- **Limites.** Au moins 20 clôtures ; moins de 60 est dit dans `meta`. Reprise après un trou de plus de 7 jours. La dernière clôture n'est pas le cours de 8 h.
- **Ce que cela ne dit pas.** Les échelles diffèrent d'une courbe à l'autre.

## 4. Courbes de taux (`curves`)

- **Définition.** Rendement par pays (US, DE, UK, JP) et échéance, observation précédente (`prev_1d`, 7 jours au plus), et environ un mois avant (`prev_1m`, même jour du mois précédent ou dernière date connue avant).
- **Pentes et écarts.** `curves.py` : deux rendements **du même jour**, sinon non calculé avec les deux dates.
- **Données.** Sources officielles seulement.
- **Limites.** Types différents selon le pays : courbe au pair (US), titre courant (DE), courbe estimée (UK), maturité constante (JP). Heures différentes. Aucune interpolation. Un rendement non collecté n'est pas un point ; la note le nomme.
- **Ce que cela ne dit pas.** Une pente n'est ni une probabilité de récession, ni une anticipation.

## 5. Rotation sectorielle (`rotation`)

- **Définition.** Fonds sectoriels contre une référence : 11 SPDR contre SPY ; iShares STOXX Europe 600 contre ^STOXX (à défaut EXSA.DE).
- **Formules.** Performance `100 × (C_fin / C_réf − 1)`. Relative : différence des deux performances, en **points**, sur les mêmes dates. Tout est mesuré à la dernière séance de la référence.
  - `1d`, `5d` : séances de la référence. `1m`, `3m`, `ytd` : dernière clôture **commune** à la date calendaire ou avant.
  - `rank_1m` : 1 = meilleure performance sur un mois ; les égalités partagent leur rang.
- **Quadrant.** Signe de la performance relative à 3 mois, puis à 1 mois :

| | 1 mois > 0 | 1 mois < 0 |
|---|---|---|
| **3 mois > 0** | `leader` | `weakening` |
| **3 mois < 0** | `improving` | `lagging` |

  Écart nul : pas de quadrant.
- **Limites.** Dividendes exclus : un détachement abaisse la performance du fonds, donc le signe d'un écart faible n'est pas fiable. ^STOXX est un indice de prix, les fonds ont des frais. Séance manquante chez la référence : `1d` et `5d` vides.
- **Ce que cela ne dit pas.** Un quadrant est un constat, pas une étape d'un cycle ni un signal.

## 6. Styles (`styles`)

- **Définition.** Différence de performance (points) entre deux fonds, mêmes règles : RSP/SPY, IWM/SPY, IWF/IWD.
- **Ce que cela ne dit pas.** Un écart entre deux fonds n'isole pas un facteur : composition et secteurs diffèrent.

## 7. Largeur de marché (`breadth`)

- **Définition.** Par indice, sur les membres : hausses, baisses, inchangés, part au-dessus des moyennes 50 et 200 séances, nouveaux plus hauts et plus bas de 52 semaines, moyenne équipondérée et médiane des variations du jour.
- **Séances.** Lues dans le panneau, place par place (suffixe des titres) : une date compte si au moins 50 % des titres de la place ont une clôture. La variation part de la séance précédente **de sa place**. Sans ces deux clôtures, le titre n'est pas compté.
- **Formules.** Moyenne : `n` dernières clôtures, 10 % de séances manquantes au plus, sans saut. Nouveau plus haut : clôture **strictement** supérieure à toutes celles des 52 semaines précédentes.
- **Échantillon.** 80 % des membres pour le jour ; 80 % des titres comptés pour chaque moyenne et pour les extrêmes. `covered`, `eligible_ma50`, `eligible_ma200`, `eligible_52w` donnent les effectifs.
- **Limites.** Composition actuelle de l'indice (liste datée), appliquée au passé. Clôtures, pas extrêmes de séance : les comptes diffèrent de ceux des bourses.
- **Ce que cela ne dit pas.** Chaque titre pèse autant : la largeur ne donne pas la contribution à l'indice.

## 8. Plus fortes variations (`movers`)

- **Définition.** Cinq hausses et cinq baisses par indice, `change_1d` en %, `volume_ratio` = volume du jour / moyenne des 20 séances précédentes (15 au moins).
- **Liquidité.** Prix ≥ 1, volume du jour non nul, volume moyen ≥ 10 000 titres, montant moyen ≥ 5 millions (devise de cotation). Sans volumes : aucune liste. Égalités : ordre des codes.
- **Limites.** Devises non converties. Couverture de 80 % au moins, donc un mouvement d'un titre non couvert peut manquer. Saut suspect : écarté et nommé.
- **Ce que cela ne dit pas.** La cause. Elle est cherchée ailleurs, avec ses sources.

## 8 bis. Trading ideas (`ideas`)

- **Définition.** Membres d'un univers (États-Unis, Europe) qui ont perdu 10 % ou plus en 5 séances, pour la première fois et le même jour que deux autres sociétés au moins ; les cinq au volume relatif le plus faible.
- **Suivi.** De la clôture qui suit le signal à 20 séances, contre la moyenne des membres. Recalculé à chaque édition sur tout le panneau : une correction des cours ou de la liste des membres modifie aussi le passé.
- **Échantillon.** 80 % des membres, une place fermée ne comptant pas comme un manque.
- **Mesure, limites, règles rejetées.** [TRADING_IDEAS.md](TRADING_IDEAS.md).
- **Ce que cela ne dit pas.** Ce que fera une valeur donnée : à peine plus d'un cas sur deux gagne.

## 9. Volatilité (`volatility`)

- **Définition.** VIX, clôture précédente, VIX 3 mois. `term_ratio` = VIX / VIX3M, **même séance** (> 1 : structure inversée).
- **Centile sur un an.** Part des clôtures des 52 semaines précédentes inférieures à la dernière, égalités pour moitié ; 200 clôtures au moins.
- **Réalisée.** `technicals.hist_vol` : écart-type des variations quotidiennes logarithmiques sur 20 et 60 séances, × √252, en %. Les taux, possibles par configuration, seraient en points de base (`unit`).
- **Limites.** Une volatilité sur 20 points est très imprécise.
- **Ce que cela ne dit pas.** Implicite et réalisée ne portent pas sur la même période : leur écart n'est pas une prime mesurée.

## 10. Corrélations (`correlations`)

- **Définition.** Coefficient de Pearson des variations sur 60 intervalles, et sur les 60 **précédents** (`value_prev`, sans chevauchement).
- **Synchronisation.** Chaque variation va d'une date commune à la suivante **pour les deux séries** ; intervalles de plus de 7 jours écartés. Prix : rendement simple ; taux et volatilité : différence.
- **Échantillon.** Fenêtre entière (`[history.min_points] correlation`, 60) ; `n` donne l'effectif. `ci95` : intervalle à 95 % (Fisher), qui suppose des points indépendants et normaux.
- **Limites.** Clôtures à des heures différentes (`gap_hours`) : la corrélation est atténuée. Avec 60 points, |r| < 0,25 ne se distingue pas de zéro. Une matrice de 28 couples contient par hasard quelques valeurs élevées.
- **Ce que cela ne dit pas.** Corrélation observée, pas une causalité ; elle change avec le régime de marché.

## 11. Indicateurs techniques (`technicals`)

- **Définition.** `technicals.technical_summary` sur les séances achevées : position par rapport aux moyennes 20, 50 et 200, RSI 14, MACD et signal, ATR 14, volatilité 20 séances (`hv20`), momentum 20, plus bas et plus haut des 20 clôtures précédentes.
- **Limites.** Reprise après un trou de plus de 7 jours. ATR seulement avec plus haut et plus bas cohérents avec la clôture.
- **Ce que cela ne dit pas.** Aucun signal.

## 12. Résultats à venir (`earnings`)

- **Définition.** Entrées de l'agenda du bundle (code, date, moment, estimation, capitalisation), du jour de l'édition à 10 jours, les plus grandes sociétés d'abord. Aucun calcul.
- **Limites.** Dates et estimations d'un agrégateur, modifiables.
- **Ce que cela ne dit pas.** Une estimation est une attente, pas un fait.
