# Méthodologie d'analyse financière

Ce document décrit comment le Market Intelligence Agent transforme l'information en compréhension, la compréhension en scénarios, puis les scénarios en éléments d'aide à la décision.

Il complète la méthode éditoriale ([METHODE_WEB_DU_VENDREDI.md](METHODE_WEB_DU_VENDREDI.md)), qu'il ne remplace pas. Il vaut pour les deux voies : l'édition quotidienne, où la session Claude écrit à partir d'un dossier calculé ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md)), et l'édition manuelle.

Les règles marquées **(code)** sont appliquées automatiquement. Les autres relèvent de la discipline de l'analyste, rappelée dans les consignes et la checklist.

## 1. Principes

1. **La donnée avant l'interprétation.** Un chiffre mal daté, mal sourcé ou mal typé invalide l'analyse qui s'appuie dessus. La fiabilité passe avant la richesse.
2. **Point-in-time.** Une édition ne contient que ce qui était connu au cutoff (8h00, heure de Paris). Une source publiée après le cutoff n'entre pas dans les faits **(code)**.
3. **Quatre natures d'énoncé, jamais confondues :**
   - **fait sourcé** ;
   - **lecture attribuée** (« selon … ») ;
   - **corrélation observée** (calcul sur des données) ;
   - **hypothèse** (au conditionnel, avec ses explications alternatives).

   Une causalité n'est affirmée que si une source la démontre, et elle reste alors attribuée. Dans l'édition quotidienne, le code décide en plus la catégorie d'un fait : établi, attribué ou non réalisé ; une rumeur n'est jamais publiée ([ARCHITECTURE.md](ARCHITECTURE.md) §6) **(code)**.
4. **Rien d'inventé :** aucun chiffre, consensus, probabilité ou catalyseur. Une donnée indisponible est dite indisponible.
5. **Un chiffre, une place.** Le niveau et la variation d'un marché vivent dans le tableau. Le texte les interprète **(code)**.
6. **Recherche, pas conseil.** Le rapport décrit des sensibilités et des hypothèses. Il ne recommande ni achat ni vente et ne passe aucun ordre **(code : garde anti-recommandation sur tous les textes)**.

## 2. Hiérarchie des sources et indépendance

| Niveau | Nature | Exemples | Rôle |
|---|---|---|---|
| Officielle | Producteur de la donnée ou administrateur de l'indice | Fed, BCE, Eurostat, U.S. Treasury, BLS, EIA, OPEP, Bundesbank, Cboe, CME, ICE, S&P DJI, Nasdaq, Euronext, STOXX, communiqués des sociétés | Référence pour la valeur |
| Agence | Production journalistique d'origine | Reuters, Bloomberg, AFP, Dow Jones, Associated Press, Financial Times | Contexte, réaction, recoupement |
| Agrégateur | Republication de cotations | Yahoo Finance, pages de cours | Édition quotidienne : Yahoo Finance donne les cours des marchés, affichés comme « agrégateur » ; les taux souverains viennent des sources officielles. Édition manuelle : recoupement, jamais seul pour une valeur clé |
| Estimée | Calcul ou estimation | Variation calculée, consensus implicite | Toujours étiquetée |

Les sites de STOXX, du Nasdaq, d'Euronext et de CME ne sont jamais ouverts, par aucune des deux voies ([DATA_SOURCES.md](DATA_SOURCES.md) §5).

**L'origine compte, pas le relais.** Une dépêche Reuters lue sur Yahoo Finance puis sur Business Recorder reste **une seule origine**. Deux sources ne sont indépendantes que si leurs origines diffèrent **(code : `provenance.origin_of`, `independent_origins`)**.

Une donnée est **confirmée** si elle vient d'une source officielle, ou si deux origines indépendantes concordent dans la tolérance de la configuration. Sinon, elle est « source unique », « non vérifiée » ou « estimée ». Une donnée non vérifiée présentée comme confirmée est refusée **(code)**.

**Contradiction.** Les deux valeurs et l'écart sont documentés. On n'en choisit aucune arbitrairement et on n'en fait pas la moyenne. La valeur de la source primaire est affichée, avec la mention « écart documenté » **(code)**.

**Lecture.** Un chiffre lu dans un résumé produit par un outil n'est pas publiable tant qu'il n'a pas été relu dans le texte brut **(code : `read_mode`)**. On conserve un extrait court, mot pour mot, contenant le chiffre **(code : contrôle de l'extrait)**.

## 3. Temps : observation, publication, collecte

Chaque donnée porte trois horodatages distincts, chacun avec son fuseau :
- l'**observation** (le moment que décrit la donnée) ;
- la **publication** (le moment où la source l'a rendue publique) ;
- la **collecte** (le moment où l'agent l'a lue).

La **précision** de l'heure est déclarée :
- `exact` : heure publiée ;
- `convention` : heure de règlement usuelle ;
- `date` : jour seul ;
- `estimated` : heure déduite.

Une heure déduite n'est jamais présentée comme exacte.

**L'édition affiche son vrai calendrier :** données arrêtées à 8h00, fenêtre de collecte réelle, heure de génération du rapport. On n'annonce pas « 8h00 » pour un travail terminé à 8h25 **(code)**.

**Simultanéité.** Une clôture de New York (22h00 à Paris), un fixing BCE (14h15) et un rendement allemand de mi-séance ne sont pas simultanés. Toute comparaison entre eux signale l'écart d'heures (tolérance de 6 h par défaut) **(code : `time_alignment`)**.

**Type de donnée et contrat.** Une clôture, un settlement, un fixing, un rendement de courbe, un spot et un dernier cours de future sont des objets différents. Pour un future, le mois d'échéance est obligatoire. Un changement de contrat (roll) est une rupture de série : aucune variation n'est chaînée à travers une rupture **(code)**.

## 4. Niveau de confiance

Il est calculé, jamais saisi **(code : `provenance.confidence`)**, et ses raisons sont affichées.

| Niveau | Conditions |
|---|---|
| Élevée | Source officielle à l'heure exacte ou conventionnelle, ou deux origines indépendantes concordantes |
| Moyenne | Source unique non officielle, ou source officielle à l'heure estimée |
| Faible | Donnée estimée, non vérifiée, contradictoire ou lue en résumé ; agrégateur seul avec heure incertaine |

## 5. Statistiques macroéconomiques : mesurer la surprise

Pour chaque publication importante, on renseigne :

| Champ | Contenu |
|---|---|
| Consensus | Attente du marché, sourcée et datée **avant** la publication, avec sa fourchette si elle est connue |
| Précédent | Dernière valeur publiée |
| Révisé | Précédent corrigé lors de la publication |
| Réalisé | Valeur officielle |
| Surprise | Réalisé − consensus **(code, « calculé »)** |
| Variation | Réalisé − précédent ou révisé **(code, « calculé »)** |
| Lecture | Conséquence macroéconomique, attribuée |
| Réaction | Réaction effective des marchés, dans une fenêtre horaire précisée |

**Une amélioration statistique n'est pas une surprise positive.** Un chiffre meilleur que le mois précédent mais inférieur au consensus est une déception pour le marché. Seul l'écart à ce qui était anticipé fait bouger les prix. Une révision du précédent peut compter autant que la surprise elle-même.

Pour chaque statistique majeure, on explique :
- pourquoi elle compte : son mandat et ce qu'elle mesure ;
- quels actifs y sont les plus sensibles ;
- ce qui peut changer l'interprétation : composantes, révisions, saisonnalité ;
- ce que le marché a déjà intégré : probabilités implicites, positionnement cité par une source.

## 6. Lecture cross-asset

**Grille de lecture :**
- **Taux** : niveau, pente (2-10 ans, 10-30 ans), écarts US-Allemagne. Un aplatissement par le haut (les taux courts montent) signale une anticipation de politique monétaire plus restrictive. Une pentification par le bas signale une détente attendue. Une hausse des primes de terme se lit sur la partie longue.
- **Dollar** : DXY, EUR/USD, USD/JPY. Le dollar réagit aux écarts de taux, au risque et aux flux.
- **Actions** : grandes capitalisations (S&P 500) contre technologie (Nasdaq 100), petites capitalisations (Russell 2000), Europe (DAX, CAC 40, Euro Stoxx 50), Asie. La largeur du marché dit si la hausse est générale ou concentrée.
- **Matières premières** : pétrole (offre ou demande, géopolitique, OPEP), or (taux réels, dollar, demande de couverture), métaux industriels (cycle, Chine).
- **Volatilité et crédit** : VIX, écarts IG et HY. Ce sont les conditions financières.

Les **écarts** (pentes, différentiels) sont calculés par le code à partir des valeurs observées, et l'écart d'heures entre les deux observations est affiché **(code)**.

**Co-mouvements.** Une configuration (par exemple : 2 ans en hausse, dollar plus fort, or en baisse) suggère une révision des anticipations monétaires. Avant de l'avancer, on vérifie trois choses **(code : `comovements`)** :
1. que les mouvements sont réellement **observés** et dépassent leur seuil ;
2. qu'ils sont **concomitants**, c'est-à-dire observés dans une même fenêtre horaire ;
3. qu'ils sont **cohérents statistiquement**, ce qui exige une corrélation sur un historique suffisant. Sinon, le rapport dit « historique insuffisant ».

La lecture reste une **hypothèse** : elle s'accompagne d'explications alternatives (flux de fin de mois, géopolitique, facteur propre à une zone) et n'est jamais présentée comme une causalité.

**Régime de marché.** C'est une règle descriptive et transparente, appliquée aux variations affichées : appétit pour le risque, aversion au risque, mixte ou indéterminé. Ses entrées sont affichées. Elle ne prédit rien.

**Instrument non collecté (schéma 0.4 et suivants).** Une règle de régime ou un co-mouvement qui demande un instrument non collecté, ou sans variation, ne peut pas être lu : il est « indéterminé », et le rapport nomme ce qui manque **(code)**. Pour le régime, une règle plus haute dans la liste, vérifiée sur des instruments tous collectés, l'emporte. Les éditions 0.3 gardent l'ancienne lecture : un signe inconnu n'y contredit rien.

**Substitut déclaré (schéma 0.4 et suivantes).** Quand un instrument attendu n'est pas collecté mais que son substitut l'est, la configuration dit lequel, avec quel signe et sous quel nom : par défaut, l'écart de crédit américain à haut rendement est lu sur l'ETF HYG, en sens inverse. Le rapport écrit toujours : « Écart de crédit HY (via HYG) tient lieu de « Crédit HY US (écart) », non collecté. » **(code)**. Un substitut ne remplace jamais un instrument collecté ; sans instrument ni substitut, la lecture reste indéterminée.

**Blocs calculés (schéma 0.6).** Horizons, courbes, rotation, styles, largeur, variations, volatilité, corrélations et indicateurs techniques sont calculés à partir des séries archivées ([METHODE_QUANT.md](METHODE_QUANT.md)). Ils décrivent ; ils ne prédisent rien. Le quadrant d'un secteur est une règle fixe sur deux horizons : en tête (devant l'indice sur un et trois mois), s'améliore (sur un mois seulement), faiblit (sur trois mois seulement), en retard (sur aucun). Une corrélation est observée, jamais une causalité. Une raison de variation d'un titre n'est écrite qu'avec sa source **(code)**.

## 7. Risques et scénarios

Chaque risque majeur reçoit trois trajectoires mutuellement exclusives : **central**, **favorable** et **défavorable**. Une façon de les rendre exclusives : deux mesures et un seuil pour chacune. Favorable quand les deux seuils sont franchis d'un côté, défavorable quand ils le sont de l'autre, central quand les signaux se contredisent. Chacune contient :
- l'hypothèse macroéconomique ;
- les catalyseurs ;
- des déclencheurs **mesurables**, par exemple « emploi > consensus », « 2 ans au-dessus de 4,8 % » ;
- un horizon daté ;
- les actifs concernés et les impacts potentiels ;
- les indicateurs de confirmation ;
- une condition d'invalidation mesurable.

**Probabilités.** On ne les donne que si une base raisonnable existe :
- probabilités implicites de marché citées (par exemple CME FedWatch) ;
- fréquences historiques comparables ;
- raisonnement explicite à partir de déclencheurs observables.

Elles sont alors entières, justifiées une par une, et somment à 100 % **(code)**. Dans l'édition quotidienne, le code n'accepte que les probabilités qu'un fait cité donne, pour les trois trajectoires **(code)**. Sans base, elles restent vides et le rapport l'écrit. On évite la fausse précision : des multiples de 5 suffisent.

Chaque scénario est enregistré dans le registre des anticipations, avec les niveaux de marché de référence, puis résolu à échéance sur la base de faits sourcés (§11).

## 8. Secteurs et opportunités

Pour chaque secteur qui présente un intérêt (technologie, semi-conducteurs, IA, banques, énergie, industrie, défense, santé, consommation, télécommunications), on renseigne :
- les catalyseurs et les risques ;
- la performance relative ;
- les flux et volumes, s'ils sont publiés ;
- les sociétés les plus exposées.

On qualifie ensuite le mouvement : **structurel** (révision des résultats, cycle d'investissement, changement réglementaire durable) ou **conjoncturel** (rotation, flux de fin de mois, réaction à une seule nouvelle). La justification est toujours écrite.

**Pas d'opportunité artificielle.** Si aucune configuration ne présente un rapport rendement/risque intéressant, le rapport le dit explicitement **(code : `opportunities.status = "none"`)**. Une opportunité éventuelle est une **hypothèse de marché**. Elle porte un mouvement attendu, un niveau de référence, des conditions, des risques, une invalidation et un horizon. Ce n'est jamais une recommandation.

## 9. Analyse technique

Elle complète l'analyse fondamentale et macroéconomique, sans jamais la remplacer.

**Indicateurs** (fonctions pures, `technicals.py`) :
- moyennes mobiles 20, 50, 100 et 200 jours ;
- RSI 14 (Wilder) ;
- MACD 12/26/9 ;
- ATR 14 (il exige le plus haut et le plus bas) ;
- volatilité historique 20 jours ;
- momentum ;
- force relative ;
- supports et résistances sur les séances passées (sans regarder le futur) ;
- drawdown.

**Règles :**
- Un indicateur n'est affiché que si l'historique suffit (200 points pour la MM200…). Sinon : « historique insuffisant (n = …) ».
- Les indicateurs ne traversent jamais une rupture de série (changement de contrat ou de source).
- Pour les taux, on travaille en différences (pb), jamais en rendements logarithmiques.
- Pas de signal isolé : un RSI extrême n'est mentionné qu'avec son contexte (tendance, volatilité, catalyseur).

**L'historique** provient des séries archivées par la collecte, des observations de chaque édition et de fichiers CSV fournis par l'utilisateur. Son origine est conservée ligne par ligne.

## 10. Portefeuille

Le rapport distingue toujours quatre registres :
- **analyse de marché** ;
- **analyse de portefeuille** ;
- **hypothèse de marché** ;
- **recommandation : aucune**.

L'analyse de portefeuille n'utilise qu'un relevé daté fourni et validé par l'utilisateur. Aucune connexion IBKR n'est faite.

Elle comprend :
- les expositions par devise, secteur et classe d'actifs, après conversion par des taux sourcés. Sans taux, pas de poids **(code)** ;
- la concentration : 5 premières lignes et indice HHI ;
- la sensibilité aux taux, si les durations sont fournies ;
- les positions concernées par chaque scénario.

## 11. Mesure de la qualité des anticipations

Un système ne s'améliore que s'il se mesure.

1. **Enregistrement.** Chaque édition réelle écrit ses scénarios dans `ledger/forecasts.jsonl` (hors git) : probabilités, déclencheurs, invalidations, horizons, niveaux de marché de référence.
2. **Résolution.** À l'échéance, l'analyste établit l'issue observée (central, favorable, défavorable ou invalidé) à partir de faits sourcés, dans un snapshot manuel : l'édition automatique ne le fait pas encore. Le code ne devine jamais une issue **(code : `resolutions`)**.
3. **Scores** **(code : `learning.score`)** :
   - score de Brier multi-classes ;
   - log-loss ;
   - taux de réalisation du scénario le plus probable ;
   - calibration par tranche de probabilité.
4. **Hypothèses de marché.** Pour chacune, on calcule le rendement hypothétique à l'horizon, coûts de transaction déduits (`cost_bps`), avec le taux de réussite, la volatilité et le drawdown maximal **(code : `learning.evaluate_hypotheses`)**.
5. **Heure d'arrêt.** Le suivi affiché dans une édition ne lit que ce qui était connu à son heure d'arrêt : anticipations et issues enregistrées avant, clôtures publiées et collectées avant. Une édition régénérée plus tard ne montre donc rien de postérieur **(code : `learning.block`)**.
6. **Seuil d'échantillon.** Sous 20 résolutions (une par risque suivi), le rapport écrit « échantillon insuffisant : aucune conclusion », et aucun score ne figure dans le rapport, JSON compris. Il faut aussi garder à l'esprit :
   - les horizons qui se chevauchent : les observations ne sont alors pas indépendantes ;
   - les tests multiples ;
   - la dépendance au régime de marché.

**On ne prétend jamais qu'un système « apprend » sans une mesure objective qui le démontre.**

## 12. Ce que le système ne fait pas

- Il n'utilise ni API FRED, SEC ou Reuters, ni clé, ni compte. Il ne contourne aucun paywall et n'ouvre ni stoxx.com, ni nasdaq.com, ni live.euronext.com, ni cmegroup.com.
- Il ne se connecte pas au compte IBKR, ne passe aucun ordre et ne transforme pas automatiquement un signal en ordre.
- Il ne recommande ni achat ni vente.
- Il n'invente ni probabilité, ni consensus, ni chiffre.
- Il ne publie aucune édition réelle, historique de prix ou registre des anticipations dans le dépôt public.
