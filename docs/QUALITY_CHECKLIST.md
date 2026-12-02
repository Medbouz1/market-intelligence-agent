# Checklist de relecture d'une édition

Deux voies, deux listes. La partie A suffit pour l'édition quotidienne : le code a déjà contrôlé les données et les textes ([ARCHITECTURE.md](ARCHITECTURE.md)). La partie B est celle de l'ancienne voie, où un assistant remplit le snapshot.

Une édition qui contient des données Yahoo se lit pour soi : elle ne se rediffuse pas ([YAHOO_FINANCE.md](YAHOO_FINANCE.md)).

## A. Édition quotidienne (`market-intelligence-run`)

### Issue

- [ ] Code de sortie 0. Avec le code 1, il n'y a pas de rapport : lire `ECHEC.md` ([OPERATIONS.md](OPERATIONS.md) §7)
- [ ] Pas de bandeau « ÉDITION DÉGRADÉE », ou ses causes sont comprises (page 1, puis « Limites des données » en partie 6)
- [ ] Bon jour, données arrêtées à 8 h. Une collecte commencée plus de deux heures après porte la ligne « Édition reconstituée » en page 1

### Données

- [ ] Les 12 instruments sont là, datés. Un instrument sans valeur est affiché absent, avec sa cause
- [ ] Un cours du matin (change, matières premières) est accompagné de la dernière séance achevée, quand elle est connue
- [ ] Contrat et échéance des matières premières lisibles. Le Brent est le contrat BZ du NYMEX
- [ ] Aucune valeur ancienne présentée comme celle du jour

### Textes

- [ ] Les faits portent une pastille (Établi, Attribué, Non réalisé, Données) et leurs sources ; une lecture dit son auteur
- [ ] Les hypothèses sont au conditionnel, avec une explication de rechange
- [ ] Trois risques, trois trajectoires qui s'excluent, déclencheurs mesurables
- [ ] Aucun conseil, aucune rumeur, aucune cause affirmée sans auteur
- [ ] Les textes ne contredisent pas les tableaux : sens des mouvements, dates, « ce matin » et « hier »

### Document

- [ ] PDF relu en entier : six parties, ni texte coupé, ni page presque vide
- [ ] Version texte cohérente avec le PDF
- [ ] Partie 6 : sources consultées, journal des pages, production de l'édition (appels d'IA, modèle, coût), contrôles automatiques
- [ ] Portefeuille non accessible
- [ ] Aucun fichier produit modifié à la main : une erreur se signale, puis se corrige dans la source ou le code

## B. Édition manuelle (ancienne voie)

- [ ] Date et cutoff en Europe/Paris, dates de séance et changements d'heure vérifiés
- [ ] Période depuis le rapport précédent correctement définie (week-end inclus le lundi)
- [ ] Source HTTPS exacte et horodatage pour chaque valeur publiée
- [ ] Indices : clôture officielle vs future/prémarché différenciés
- [ ] Taux : points de base, observation, méthodologie et date
- [ ] EUR/USD : fixing vs spot clairement distingué
- [ ] Or / Brent / WTI : unité, contrat/spot, échéance et statut explicités
- [ ] Faits, interprétations attribuées et hypothèses séparés
- [ ] Les interprétations causales sont attribuées ; aucune causalité inventée
- [ ] Exactement trois risques/scénarios et trois événements prioritaires
- [ ] Horaires des événements vérifiés sur les calendriers officiels ; fuseaux explicites
- [ ] Aucun accès IBKR : mention « Portefeuille IBKR non accessible pour cette édition » sauf nouvel instantané daté transmis par l'utilisateur
- [ ] Aucune position historique présentée comme actuelle
- [ ] Si un instantané récent est fourni : poids calculés sur NAV seulement si devises et périmètre rapprochables
- [ ] Aucun identifiant, clé, cookie ou donnée personnelle dans une sortie publique
- [ ] PDF et version structurée cohérents, tableaux non coupés, pagination vérifiée
- [ ] Données fictives bloquées en édition réelle
- [ ] Aucune action de trading
- [ ] Ni API, ni clé, ni compte, ni connecteur supplémentaire. Aucune page ouverte sur stoxx.com, nasdaq.com, live.euronext.com ou cmegroup.com
- [ ] Page 1 cohérente avec le tableau des marchés (valeurs, variations, statuts, météo, diagnostic)
- [ ] Un chiffre, une seule place : niveaux et variations des 12 marchés seulement dans les tuiles et le tableau ; valeurs à suivre et bande du matin non reprises dans l'analyse
- [ ] Aucune recommandation (valeurs à suivre et rendez-vous clé : points de vigilance seulement)
- [ ] Flèche et signe présents partout où il y a une couleur

### Contrôles du schéma 0.3

Les points marqués **(code)** sont aussi vérifiés par le validateur : une erreur bloque la génération, un avertissement s'affiche dans « Contrôles automatiques ». Les autres relèvent de la relecture.

#### En-tête et collecte

- [ ] `schema_version` vaut `"0.3"` et `synthetic` vaut `false` pour une édition réelle
- [ ] En-tête honnête : `edition.asof` est le cutoff des données ; `collection.started_at`, `ended_at` et `edition.produced_at` sont les heures réelles, dans cet ordre **(code)**
- [ ] Aucun texte n'annonce « édition de 8h00 » pour un travail terminé plus tard ; l'avertissement « recherche terminée après le cutoff » est normal et reste affiché
- [ ] Journal de collecte (`collection.log`) complet, échecs compris : pages en paywall, introuvables, bloquées, périmées ou lues en résumé seulement **(code : URL, heure et statut)**
- [ ] Budget de pages respecté, ou dépassement assumé **(code : avertissement)**
- [ ] `generated_at` et `code_version` absents du snapshot : la CLI les pose

#### Provenance des sources

- [ ] Chaque source a `kind`, `retrieved_at` et `read_mode` **(code)**
- [ ] `published_at` relevé tel qu'affiché, avec `published_precision` ; `unknown` quand la page n'affiche rien, jamais une heure devinée **(code : consultation avant publication refusée)**
- [ ] Aucune source publiée après le cutoff ne fonde un marché, un fait, une analyse ou une valeur réalisée **(code)**
- [ ] Origine renseignée (`origin`) ou titre « Organisme - titre » ; une dépêche reprise par un relais garde l'origine de l'agence **(code)**
- [ ] Aucun chiffre publié sur la foi d'un résumé (`read_mode: "summary"`) **(code pour les valeurs de marché, les valeurs réalisées et les variations sur une semaine ou un mois)**

#### Observations de marché (`markets` et `markets_ext`)

- [ ] `data_type`, `asof_precision` et `verification.status` renseignés pour chaque valeur **(code)**
- [ ] `contract.month` présent pour chaque settlement ou dernier cours de future **(code)** ; changement de contrat signalé comme rupture de série dans l'historique
- [ ] Une heure conventionnelle ou estimée n'est pas présentée comme exacte
- [ ] `confirmed` seulement avec une source officielle ou deux origines indépendantes concordantes **(code)**
- [ ] `contradicted` avec un écart documenté ; aucune moyenne, aucun choix arbitraire **(code)**
- [ ] Extrait (`extract`) mot pour mot contenant le chiffre **(code : avertissement)**
- [ ] Variation calculée (`change_origin: "computed"`) accompagnée de sa base de comparaison **(code : avertissement)**
- [ ] Instruments de `markets_ext` pris dans la configuration, hors des 12, sans doublon ; non trouvés : absents ou `unavailable`, jamais inventés **(code)**
- [ ] Niveau de confiance et classe de donnée non saisis : calculés par le code

#### Publications macroéconomiques (`releases`)

- [ ] Valeur réalisée tirée du communiqué officiel, publiée avant le cutoff **(code ; source non officielle signalée)**
- [ ] Consensus sourcé et daté avant la publication **(code : source obligatoire, date contrôlée par avertissement)** ; sans consensus consulté, champ vide
- [ ] Précédent et précédent révisé relevés **(code : précédent absent signalé)**
- [ ] Surprise et variation sur la période lues séparément ; une amélioration sur le mois n'est pas présentée comme une surprise
- [ ] Publications à venir : ni valeur réalisée, ni réaction, lecture au conditionnel seulement **(code)**

#### Cross-asset

- [ ] Écarts de taux, régime et co-mouvements laissés au code ; aucun chiffre de corrélation écrit à la main **(code pour les lectures calculées)**
- [ ] Lectures : corrélation sans causalité, attribution sourcée, hypothèse au conditionnel avec explications alternatives **(code)**
- [ ] Régime de marché présenté comme règle descriptive, non prédictive
- [ ] Simultanéité : un écart d'heures au-delà de la tolérance est visible dans le rapport

#### Risques, scénarios et anticipations

- [ ] Trois trajectoires par risque (central, favorable, défavorable), chacune avec déclencheur mesurable, horizon daté et invalidation **(code dès qu'un risque porte un bloc `scenarios`)**
- [ ] Probabilités : toutes ou aucune, entières, somme égale à 100, chacune justifiée par une base citée **(code)** ; sans base, aucune probabilité et la mention du rapport
- [ ] Anticipations échues revues ; chaque résolution a une issue, une date avant le cutoff, une preuve et des sources (sauf `unresolved`) **(code)**
- [ ] Aucune issue devinée : sans preuve, `unresolved`

#### Secteurs, opportunités et portefeuille

- [ ] Secteurs nommés comme dans la configuration, nature justifiée, performance et flux sourcés **(code)**
- [ ] `opportunities` explicite : `none` avec un constat écrit, ou des hypothèses de marché complètes **(code dès que le bloc est présent)**
- [ ] Niveau de référence d'une hypothèse égal à la valeur observée de son instrument **(code : avertissement)**
- [ ] Libellé « Hypothèse de marché, pas une recommandation » et quatre registres présents dans la version texte
- [ ] Relevé de portefeuille fourni : daté, assez récent, devises converties par des taux sourcés **(code)** ; sinon « IBKR non accessible »

#### Rendu

- [ ] Version texte en six parties relue : blocs indisponibles signalés en une ligne, sans titre vide
- [ ] Un chiffre, une seule place : 12 marchés seulement dans les tuiles de la partie 1, `markets_ext` seulement dans le tableau étendu de la partie 3 ; le tableau de provenance de la partie 6 ne répète aucun niveau
- [ ] Aucune recommandation dans les textes rédigés **(code)** ; relire quand même, une liste de mots n'est jamais complète
- [ ] PDF en six parties cohérent avec la version texte : bandeau horodaté (données arrêtées, collecte, génération), partie 1 sur la page 1 (sinon avertissement de la CLI), barres sans chiffres, blocs 0.3 présents
