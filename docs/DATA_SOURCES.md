# Sources de données

**Révision : 2 décembre 2026.** Ce document dit, source par source, ce qu'un programme peut lire, archiver et montrer à une IA, et avec quels droits.

- Politique générale (niveaux P1, P2 et P3, indépendance des origines) : [SOURCES_REGISTRY.md](../SOURCES_REGISTRY.md).
- Fonctionnement des collecteurs : [COLLECTE_AUTOMATISEE.md](COLLECTE_AUTOMATISEE.md). Yahoo Finance : [YAHOO_FINANCE.md](YAHOO_FINANCE.md).

## 1. Décision du propriétaire et mode de lecture

**Décision du 2 décembre 2026.**
- La newsletter quotidienne lit des sources officielles gratuites par des collecteurs, plus Yahoo Finance par la bibliothèque yfinance.
- Yahoo : usage personnel, aucune rediffusion, rien dans git. Une licence de données de marché sera achetée avant toute publication commerciale.
- **Ce qui reste exclu : les sources qui exigent un paiement, uniquement et uniquement** (décision du soir, 2 décembre 2026) : abonnement payant, clé API payante, palier payant, licence achetée. L'ancienne phrase « ni API ni collecteur » ne vaut plus pour la newsletter quotidienne. Les clés et les comptes gratuits sont admis ; le propriétaire les crée lui-même. Les conditions d'un fournisseur gratuit (quota, citation, conservation) deviennent des consignes d'emploi, écrites ligne par ligne (3.12).
- Ne changent pas : aucun paywall, captcha ni blocage technique contourné ; aucune connexion à IBKR sans nouvelle autorisation, même si son abonnement est déjà payé.

**Conditions d'entrée d'un collecteur officiel.** Les trois doivent être réunies :
1. classe d'accès A ou B (partie 2) ;
2. source inscrite au registre avec son niveau P1, P2 ou P3 ;
3. statut « vérifié », pas « à vérifier ».

**Lecture des tableaux.**
- « vérifié le 2026-12-02 » : lu ce jour sur la documentation ou les conditions du fournisseur. « à vérifier » : non confirmé. On ne code rien sur un point « à vérifier ».
- « - » : sans objet.
- La colonne « Licence et conditions » rapporte ce que le fournisseur écrit. Elle informe le propriétaire du risque ; elle n'exclut plus une source. Usage personnel, aucune rediffusion.
- Les heures sont celles de Paris quand elles sont connues. L'écart New York-Paris est de 6 h, et de 5 h quelques semaines par an. L'écart Tokyo-Paris est de 8 h en hiver et de 7 h en été.
- Ce document résume des conditions publiées. Ce n'est pas un avis juridique. Il ne cite ni prix ni quota qui n'ait été lu chez le fournisseur.

## 2. Classes d'accès

| Classe | Définition | Conséquence |
|---|---|---|
| **A** | Source officielle, gratuite, sans clé API payante : API, fichier structuré ou flux. | Collecteur possible dès que les conditions sont vérifiées. |
| **B** | Source officielle ou reconnue, gratuite avec une clé ou un compte. | Collecteur possible. Le propriétaire crée la clé ; le programme la lit dans une variable d'environnement. |
| **C** | Page web publique seulement. | Lecture à l'écran, par une personne ou par la session Claude. Aucun collecteur à ce jour. |
| **D** | Donnée payante ou vendue sous licence. | Hors périmètre sans licence. Le rapport écrit « non collecté », sauf ce que Yahoo donne à titre personnel (partie 5). |

Une source peut changer de classe selon l'usage. Exemple : un fichier ouvert dont les conditions interdisent le stockage en base est classé C.

« Ancienne voie » : l'édition manuelle, remplie par un assistant qui lit des pages publiques.

## 3. Évaluation par domaine

Colonnes communes : Source | Données | Priorité | Classe | API / format | Fréquence et heure | Licence et conditions | Limites | Coût | Statut.

### 3.1 Taux souverains et courbes

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| U.S. Treasury : fichiers XML des taux quotidiens | Courbe par nominale (dont 2, 10 et 30 ans), courbe réelle, bills, taux longs | P1 | A | XML (OData), un fichier par année : `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rate-archives/par-yield-curve-rates-AAAA.xml` ; aussi `par-real-yield-curve-rates-AAAA.xml` et, pour le mois en cours, `…/interest-rates/current-month/par-yield-curve/xml/current-month.xml`. L'ancienne URL `…/pages/xml?data=…` renvoie une erreur 404 (testé le 2026-12-02, après la refonte du site) | Jours ouvrés US. Cotations de la courbe nominale relevées par la Fed de New York vers 15 h 30 ET (21 h 30). Mise en ligne d'ordinaire avant 18 h 00 ET (minuit) selon la page de méthode ; chaque entrée porte son heure de mise à jour (`updated`) : 15 h 45 ET pour la courbe du 1er décembre 2026 | CC0 1.0 selon les métadonnées du producteur (Office of Debt Management, catalogue data.gov, jeu 015-DO-020). robots.txt : tout autorisé | Une entrée ancienne peut être remise à jour en bloc (24 novembre 2026) : son heure `updated` ne date plus sa première publication | Gratuit | vérifié le 2026-12-02 ; **collecteur `ust_par_yield`** |
| Federal Reserve : H.15 | Taux Treasury à maturité constante, taux monétaires | P1 (recoupement du Trésor) | A | Page, flux RSS `https://www.federalreserve.gov/feeds/h15.xml` ; Data Download Program | Jours ouvrés, 16 h 15 ET (22 h 15) | Domaine public sauf mention contraire, Conseil cité comme source | Format du Data Download Program à vérifier | Gratuit | vérifié le 2026-12-02 (heure, flux, conditions) ; pas de collecteur |
| Deutsche Bundesbank : API SDMX | Bund : rendement quotidien du titre fédéral courant à 2, 10 et 30 ans (flux `BBSSY`) ; structure par terme estimée par maturité (flux `BBSIS`) | P1 | A | REST `https://api.statistiken.bundesbank.de/rest/data/{flux}/{clé}` ; SDMX-ML, SDMX-JSON, CSV. Clés : `BBSSY/D.REN.EUR.A610.000000WT0202.A` (2 ans), `BBSSY/D.REN.EUR.A630.000000WT1010.A` (10 ans), `BBSSY/D.REN.EUR.A640.000000WT3030.A` (30 ans). Courbe de Svensson, non retenue : `BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A` | Quotidien. Prix de référence fixés vers midi à Francfort ; série mise à jour le jour même (12 h 42 le 1er décembre 2026, champ `validFromDate`) | Statistiques SEBC réutilisables gratuitement, même pour un usage commercial, source citée, sans modification. Données de tiers exclues | Rendement d'un titre à la mi-journée (`bond_yield`) : ni une clôture, ni un point de courbe. SDMX-CSV : 200 séries par requête au plus | Gratuit | vérifié le 2026-12-02 (clés, définition, conditions) ; **collecteur `bundesbank`** |
| BCE : courbes de la zone euro (jeu `YC`) | Courbes AAA et toutes administrations centrales : zéro-coupon, forward, par | P1 pour l'agrégat (pas un taux par pays) | A | `https://data-api.ecb.europa.eu/service/data/YC/...` (HTTPS uniquement) ; `format=csvdata` ou `jsondata` (aussi `structurespecificdata` ; `genericdata` par défaut) | Chaque jour ouvré TARGET à 12 h 00 ; mise à jour parfois retardée dans la journée ou reportée au jour TARGET suivant ; rien les jours de fermeture. Date d'observation à confirmer | Conditions générales de la BCE : usage libre, BCE citée, modifications signalées. Obligations et prix : MTS Markets. Avertissement propre aux courbes : information du public seulement ; ne pas s'en servir pour calculer des cotations de prix ou de rendement, repérer des opportunités de trading ou conseiller sur la valorisation ou l'investissement | La documentation ne mentionne ni clé ni authentification : accès anonyme probable, non garanti. Aucune limite de débit publiée. Le robots.txt du portail de données exclut nommément les robots d'IA et les agents génériques (lu le 2026-12-02) | Gratuit | vérifié le 2026-12-02 |
| BCE : jeu `FM` | Données de marché financier : taux monétaires, rendements de référence, indices boursiers (ex. rendement 10 ans de la zone euro, mensuel). Aucune série 10 ans par pays repérée | - | D | API SDMX | Surtout mensuel | Données collectées dans le système MDP, soumises à des licences qui en fixent l'usage et, par exemple, interdisent leur diffusion hors de la BCE et du SEBC. Plusieurs séries viennent de Refinitiv ou de DataStream | - | - | vérifié le 2026-12-02 : ne pas utiliser |
| Bank of England : base statistique | Rendements des gilts (10 ans nominal : code `IUDMNZC` à confirmer ; 2 et 30 ans non identifiés) | P1 | A | CSV `https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&…` ; aussi XML | Quotidien ; heure de mise à jour à vérifier | Open Government Licence v3.0 pour la base (copyright de la Banque, sauf mention contraire). Exclusions : certaines séries de change, reprises sous licence de tiers ; le change au comptant appartient à LSEG | **Le robots.txt du site exclut la page d'export** (`/boeapps/database/_iadb-FromShowColumns.asp`), alors que l'aide de la base décrit un téléchargement CSV automatique à la même adresse. Jusqu'à 300 codes de séries par requête en CSV, HTML et XML (250 en Excel) | Gratuit | vérifié le 2026-12-02 (format, licence, robots) ; **pas de collecteur** : décision de l'utilisateur (section 6) |
| Bank of England : courbes estimées | Courbes nominales, réelles, inflation, OIS | P1 | A (fichier) | ZIP de tableurs `https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/latest-yield-curve-data.zip` (mois en cours) ; pas d'API | Au plus tard à midi (13 h) le jour ouvré suivant. À 8 h, la dernière courbe date souvent de J−2 | Fichiers hors de la base statistique : conditions générales du site, usage personnel ou interne à une organisation, non commercial ; la FAQ des courbes admet le stockage électronique dans ce cadre. L'Open Government Licence ne vise que la base. **Rediffusion ou usage commercial : autorisation à demander** | Sources déclarées : Bloomberg, Tradeweb et calculs de la Banque. Taux zéro-coupon à composition continue : pas comparables au point de base près aux rendements au pair des autres pays. Archive complète : 39 Mo, non lue. Le fichier ne garde que le mois en cours : le 2 décembre 2026 après-midi, il ne contenait plus que la courbe du 1er décembre, mise en ligne après 8 h. Une édition produite en retard n'a alors aucune courbe utilisable | Gratuit | vérifié le 2026-12-02 ; **collecteur `boe_gilts`** (2, 10 et 30 ans), pour un usage personnel et non commercial |
| Banque de France : indices CNO-TEC | TEC 1 à 30 ans (OAT, maturité constante) | P1 pour la publication | C | Une page HTML par jour | Quotidien ; heure à vérifier | Indices calculés et administrés par Euronext Paris ; données MTS. Droits de réutilisation à vérifier | - | - | à vérifier |
| Banque de France : Webstat (API) | Séries de taux dont rendements d'État | P1 ou P2 selon la série | B | API Opendatasoft Explore v2.1 (requêtes pseudo-SQL ; JSON, CSV, XLSX). Codes de séries au format SDMX, mais pas d'API SDMX. Clé API créée dans l'espace personnel, envoyée dans l'en-tête `Authorization: Apikey …` | Mises à jour à 9 h, 13 h et 21 h. Série quotidienne des OAT à identifier | Réutilisation, y compris commerciale, des données dont la seule source est la Banque de France : données non altérées ; Banque de France et date de dernière mise à jour citées ; portail Webstat mentionné en cas d'usage commercial. Autre source (ex. TEC) : conditions de cette source. Lire la métadonnée « Source » de chaque série | 10 000 requêtes par jour et par compte | Gratuit, avec inscription | vérifié le 2026-12-02 ; série des OAT à identifier |
| Banca d'Italia : base statistique (BDS) | BTP de référence : rendements bruts quotidiens (tableau `BMK0200`) | P1 | C | Pas d'API par série. Service REST « A2A » d'export par tableau (CSV dans un ZIP), sans authentification : `https://a2a.bancaditalia.it/infostat/dataservices/export/EN/CSV/DATA/CUBE/BANKITALIA/DIFF/{CODE_TABLEAU}` (ou `IT`) | Quotidien ; heure à vérifier | Copyright du site : usage personnel, sans but lucratif. Modification et reproduction dans un autre système d'information interdites sans autorisation écrite préalable. Les données ouvertes de dati.gov.it (CC BY 4.0) ne semblent pas inclure les rendements des BTP | Autorisation écrite à demander à la Banca d'Italia | Gratuit | vérifié le 2026-12-02 |
| Banco de España : API statistique | Taux du marché secondaire de la dette, séries quotidiennes | P1 | A | API JSON officielle, sans clé : `https://app.bde.es/bierest/resources/srdatosapp/favoritas` (dernière valeur) ; `.../srdatosapp/listaSeries` (série complète ; plages 3M, 12M ou 36M pour les séries quotidiennes) | Quotidien ; heure à vérifier | Réutilisation libre et gratuite : citer « Source : site web du Banco de España (www.bde.es) », indiquer la date de dernière mise à jour, ne pas altérer les données. Données de tiers exclues | Code de la série 10 ans à trouver | Gratuit | vérifié le 2026-12-02 ; code de série à trouver |
| Ministère des Finances japonais : taux JGB | Taux à maturité constante (1 à 10, 15, 20, 25, 30 et 40 ans) | P1 | A | CSV `https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv` (mois en cours) ; historique jusqu'au mois précédent `historical/jgbcme_all.csv` | Jour ouvré suivant à 9 h 30 JST (1 h 30 en hiver, 2 h 30 en été), donc avant 8 h ; fichier du 2 décembre 2026 mis en ligne à 8 h 30 JST. Taux calculés sur les prix de clôture de 15 h JST (prix de référence de la JSDA) | Public Data License 1.0 (compatible CC BY 4.0), sauf mention contraire : usage commercial permis, source citée (« Source : site du ministère des Finances du Japon (URL de la page), PDL1.0 »), modifications signalées. Selon la PDL, les données chiffrées ne sont pas protégées par le droit d'auteur. La mention « All Rights Reserved » du pied de page n'annule pas cette licence | - | Gratuit | vérifié le 2026-12-02 ; **collecteur `mof_jgb`** |
| Agence France Trésor, MEF italien, Tesoro Público | Adjudications, encours | P1 | C | Pages et communiqués | Selon calendrier | à vérifier | - | - | à vérifier |

### 3.2 Taux de change de référence

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| BCE : taux de référence de l'euro | EUR contre une trentaine de devises, dont USD, GBP, JPY, CHF | P1 | A | XML `https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml` (90 jours) ; jour seul `eurofxref-daily.xml` ; historique `eurofxref-hist.zip` ; API `EXR/D.USD.EUR.SP00.A` ; RSS par devise | Jours ouvrés, vers 16 h 00 ; concertation vers 14 h 10. Rien les jours de fermeture TARGET | Réutilisation libre, BCE citée. Publiés « à titre d'information » ; usage transactionnel déconseillé. robots.txt : délai de 5 secondes entre deux requêtes, respecté par le collecteur | Taux de la veille (`reference_rate`), pas un spot à 8 h | Gratuit | vérifié le 2026-12-02 ; **collecteur `ecb_fx`** |
| Federal Reserve : H.10 | Taux de midi à New York contre dollar | P1 | A probable | Page ; Data Download Program | Publication hebdomadaire de séries quotidiennes | à vérifier | Retard jusqu'à une semaine | Gratuit | à vérifier |
| ICE : Dollar index (DXY) | Indice et futures | P1 | D | Flux licencié | Quasi continu | Produit ICE | - | Payant | à vérifier |
| Spot FX horodaté à 8 h | EUR/USD, USD/JPY, GBP/USD | - | D | - | - | Aucune source officielle gratuite trouvée pour un spot à 8 h | - | Payant | à vérifier |

### 3.3 Indices actions et secteurs

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| STOXX (groupe Deutsche Börse) | Euro Stoxx 50, Stoxx 600, super-secteurs ICB, DAX | P1 | D | - | Selon indice | Conditions d'utilisation de stoxx.com, et conditions DAX distinctes à la même numérotation (mises à jour le 7 juillet 2026). Sauf licence : consultation à l'écran seulement, pour information et référence internes, sans usage commercial, données publiques comprises. Téléchargement, enregistrement, impression, copie et redistribution interdits. Robots, scrapers, bots et navigateurs headless interdits sans autorisation écrite, quel que soit le but (clause 3.5). Toute utilisation des données avec un système d'IA interdite, y compris leur saisie dans un chatbot ou un outil d'IA générative (clause 3.6). Portée : données obtenues sur le site STOXX ou par son intermédiaire. Un niveau lu sur un site tiers relève des conditions de ce tiers (et de sa licence STOXX, à vérifier) | - | Licence | vérifié le 2026-12-02 |
| S&P Dow Jones Indices | S&P 500, Dow Jones, 11 secteurs GICS | P1 | D | Licence ; temps réel via CME Group | - | Conditions du site non lues (accès refusé au robot) | - | Licence | à vérifier |
| FRED : `SP500`, `DJIA` | Clôtures quotidiennes S&P 500 et Dow Jones | P2 (republication) | B | API FRED (clé) | Heure de mise à jour à vérifier | Accord FRED-S&P DJI : 10 ans d'historique quotidien seulement. Reproduction interdite sans accord écrit de S&P DJI. Catégorie FRED « Pre-Approval Required » | Conditions de l'API FRED : voir 3.8 (archivage interdit). Limite de débit FRED non publiée sur les pages lues | Gratuit avec clé | vérifié le 2026-12-02 (notes de séries) |
| Nasdaq | Nasdaq 100 | P1 | D | - | - | Site nasdaq.com (conditions mises à jour le 11 mai 2026) : licence personnelle et non commerciale (clause 6). Toute capture de données ou de contenu interdite, automatique ou manuelle (clause 2). Usage du contenu pour entraîner ou développer un système d'IA interdit sans autorisation écrite (clause 7) | - | Licence | vérifié le 2026-12-02 |
| Euronext | CAC 40, SBF 120 | P1 | D | - | - | Données d'indices fournies à titre informatif. Tout usage commercial (redistribution, reproduction, intégration dans un produit ou un service) exige une licence Euronext. Conditions du site (mises à jour le 29 avril 2021, applicables à live.euronext.com) : licence personnelle et non commerciale ; pas de transmission du contenu à d'autres personnes de l'organisation. Robots, spiders, agents et autres outils automatisés strictement interdits sans autorisation écrite préalable. Extraction systématique pour constituer une base de données interdite sans autorisation | - | Licence | vérifié le 2026-12-02 |
| FTSE Russell (LSEG) | Russell 2000, FTSE 100, FTSE MIB | P1 | D probable | - | - | à vérifier | - | - | à vérifier |
| Nikkei Inc. | Nikkei 225 | P1 | D | - | - | Au-delà de l'usage personnel ou de la citation : licence. Usage par une machine : licence | - | Licence | vérifié le 2026-12-02 |
| Hang Seng Indexes | Hang Seng | P1 | D | - | - | Site de HSIL : reproduction, stockage dans un système de recherche, diffusion ou réutilisation à des fins commerciales ou publiques interdits sans accord écrit préalable. Données reçues via HKEX : usage interne seulement pour les distributeurs et utilisateurs finaux sous licence HKEX ; toute rediffusion exige une licence de HSIL (note d'orientation HKEX, version 2023-04) | - | Licence | vérifié le 2026-12-02 |
| CSI, KRX, SIX, BME | CSI 300, Kospi, SMI, IBEX 35 | P1 | à vérifier | - | - | à vérifier | - | - | à vérifier |
| Alpha Vantage | Cours, FX, indicateurs | P3 | B | API (clé gratuite) | - | Droits sur les données d'indices à vérifier | 25 requêtes par jour en gratuit | Gratuit ; offres payantes | vérifié le 2026-12-02 (quota) |
| Twelve Data (offre Basic) | Actions US, FX, crypto | P3 | D pour notre usage | API (clé) | - | Offre gratuite non licenciée pour un usage commercial ; « usage interne sans affichage ». Un rapport affiche les données | 8 crédits par minute, 800 par jour | Gratuit | vérifié le 2026-12-02 |
| Stooq | Historiques multi-actifs | P3 | à vérifier | CSV non documenté | - | Conditions non lisibles par le robot | Limite journalière signalée par des tiers | Gratuit | à vérifier |

### 3.4 Volatilité

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| Cboe : historique du VIX | Clôtures quotidiennes depuis 1990 | P1 | C | CSV `https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv` | Mis à jour chaque jour ; heure à vérifier | Avertissements Cboe : reproduction, diffusion et stockage en base interdits sans accord écrit préalable | Colonnes à vérifier | Gratuit | vérifié le 2026-12-02 |
| FRED : `VIXCLS` | Clôture du VIX | P2 | B | API FRED (clé) | à vérifier | Note de la série : « Copyright, 2016, Chicago Board Options Exchange, Inc. Reprinted with permission ». Catégorie FRED « Copyrighted: Citation Required » : selon les conditions générales de FRED (section IV), usage commercial interne et rapports à des clients permis, avec citation de Cboe et de FRED. Les conditions de l'API exigent toutefois l'accord du propriétaire au-delà de l'usage personnel, et interdisent de stocker ou d'archiver le contenu FRED | Droits de reprise automatisée à confirmer avec Cboe | Gratuit avec clé | vérifié le 2026-12-02 ; reprise automatisée à confirmer |
| STOXX : VSTOXX (V2X) | Indice de volatilité Euro Stoxx 50 | P1 | D | - | Diffusion de 9 h 15 à 17 h 30 | Mêmes conditions STOXX qu'en 3.3 | - | Licence | vérifié le 2026-12-02 |
| ICE : MOVE | Volatilité implicite des Treasuries | P1 | D | - | - | Indice détenu par ICE ; conditions propres au MOVE à vérifier | Lu chez Yahoo (`^MOVE`) depuis le 29/12/2026, usage personnel (partie 5) | Licence pour le flux de l'éditeur | à vérifier |

### 3.5 Crédit

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| FRED : ICE BofA US IG et HY OAS | Écarts de crédit (séries `BAMLC0A0CM` et `BAMLH0A0HYM2` ; codes `US IG OAS` et `US HY OAS` de la configuration) | P2 (origine ICE) | B | API FRED (clé) ; page web | Quotidien, J−1 au mieux | Copyright ICE Data Indices : reproduction interdite sans accord écrit. Valeurs fournies « pour usage interne », sans diffusion à des tiers. Catégorie FRED « Pre-Approval Required ». Depuis avril 2026, ces séries ne gardent que 3 ans d'historique | Conditions de l'API FRED : voir 3.8 (archivage interdit) | Gratuit avec clé | vérifié le 2026-12-02 (notes de séries) |
| FRED : ICE BofA Euro HY OAS | Écart de crédit HY euro (série `BAMLHE00EHYIOAS`, clôture quotidienne, en %) | P2 | B | API FRED (clé) | Quotidien, J−1 au mieux | Mêmes conditions ICE ; 3 ans d'historique depuis avril 2026 | Conditions de l'API FRED : voir 3.8 | Gratuit avec clé | vérifié le 2026-12-02 |
| S&P Global : iTraxx, CDX | Indices de CDS | P1 | D | - | - | Indices propriétaires | - | Licence | à vérifier |
| DTCC : diffusion publique des swaps | Transactions déclarées sur indices CDS | P2 | à vérifier | à vérifier | - | Conditions de collecte automatique à vérifier. Une « médiane » est un calcul de tiers | - | Gratuit | à vérifier |

### 3.6 Matières premières

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| CME Group (NYMEX, COMEX, CBOT) | WTI, Henry Hub, or, argent, cuivre, blé : settlements | P1 | C (manuel) ; D pour la collecte | - | - | Données du site : usage personnel et non commercial, dans la forme présentée. Copie en masse et récupération automatisée interdites ; blocages techniques depuis janvier 2024. Tout usage par IA ou apprentissage automatique interdit | - | Licence | vérifié le 2026-12-02 |
| ICE Futures Europe | Brent : settlement | P1 | D | ICE Report Center : rapports de fin de journée (settlements, volumes, positions ouvertes) consultables sur le web après un accord click-through ; fichiers CSV sur abonnement | Fenêtre de settlement de 19 h 28, heure de Londres (registre) | Accord du Report Center : usage limité aux activités propres de l'utilisateur ; aucune communication à un tiers sans accord écrit d'ICE Data Services ; prix qualifiés de non officiels. Conditions du site ICE : robots et extraction systématique interdits | Aucun accès gratuit utilisable par un collecteur ni diffusable dans le rapport | Web gratuit ; CSV : abonnement annuel payant | vérifié le 2026-12-02 |
| ICE Endex | TTF (€/MWh) : settlement | P1 | D | ICE Report Center, comme ICE Futures Europe | Settlement vers 17 h 15 ; séance de 8 h à 18 h | Mêmes conditions qu'ICE Futures Europe | Idem | Idem | vérifié le 2026-12-02 |
| LME | Cuivre, aluminium : prix officiels | P1 | D | Rapports gratuits (jeu limité, différé au lendemain) après inscription sur LME.com | - | Distribution, interne ou externe, ou affichage sur un site public : licence de distribution. Distribution différée au lendemain : frais uniques de 4 000 $, sans frais par abonné. Flux XML J+1 : 2 740 $ par an (barème LME du 27 octobre 2026 et page du flux ; la FAQ LME indique encore 2 490 $) | - | Payant | vérifié le 2026-12-02 |
| LBMA et IBA | Or, argent : prix de référence | P1 | D | - | Site LBMA : prix publiés avec un différé jusqu'à minuit (heure de Londres) le jour de l'enchère | Licence IBA exigée pour obtenir, utiliser ou redistribuer les prix, en temps réel ou historiques, notamment pour la valorisation et la fixation de prix. Tableaux historiques transférés vers le portail MyLBMA à partir de la semaine du 24 novembre 2025 ; accès réservé aux titulaires d'une licence IBA ou à un usage non commercial ou pédagogique déclaré | - | Licence | vérifié le 2026-12-02 |
| EIA : API v2 | Stocks hebdomadaires de pétrole et de gaz ; prix spot Brent, WTI, Henry Hub | P1 (stocks) ; spots : origine à vérifier | B | `https://api.eia.gov/v2/...?api_key=...` ; JSON | Stocks de pétrole : mercredi 10 h 30 ET (16 h 30) ; gaz : jeudi (registre). Calendrier des spots à vérifier | Données gratuites ; conditions de l'API et politique de réutilisation EIA | 5 000 lignes par réponse JSON ; clé suspendue un temps en cas d'excès | Gratuit avec clé | vérifié le 2026-12-02 (API) ; spots à vérifier |

### 3.7 Cryptoactifs

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| Coinbase Exchange : API publique | Bougies, transactions d'une seule plateforme | P2 | A | REST `https://api.exchange.coinbase.com/` sans authentification | Continu ; horodatage de la plateforme | Conditions d'usage des données à vérifier | 10 requêtes par seconde et par IP (pointes à 15) | Gratuit | vérifié le 2026-12-02 (API, limites) ; conditions à vérifier |
| Kraken : API publique | OHLC d'une seule plateforme | P2 | A | `https://api.kraken.com/0/public/OHLC` | Continu | Conditions d'usage des données à vérifier | Environ 1 requête par seconde | Gratuit | vérifié le 2026-12-02 (API, limites) ; conditions à vérifier |
| CoinGecko : offre Demo | Prix agrégés | P3 | B | API (clé Demo) ; API publique sans clé | Continu | Attribution obligatoire ; offre présentée comme un essai | 100 appels par minute ; 10 000 crédits par mois | Gratuit | vérifié le 2026-12-02 |

Le prix d'une plateforme n'est pas un prix de référence. Il se déclare comme tel.

### 3.8 Publications macroéconomiques et calendriers

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| Eurostat : API | IPCH, PIB, chômage, production | P1 | A | JSON-stat 2.0 `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/...` ; SDMX 2.1 et 3.0 (SDMX-ML, SDMX-CSV, TSV). Le collecteur lit le SDMX-CSV : chaque ligne porte le jeu, la clé, la période, la valeur et la dernière mise à jour. IPCH : jeu `prc_hicp_minr` (COICOP 2018) ; `prc_hicp_manr` est arrêté | Jeux mis à jour à 11 h et 23 h (heure de Bruxelles), seulement s'il y a de nouvelles données | Page « Copyright notice and free re-use of data » (`https://ec.europa.eu/eurostat/en/help/copyright-notice`). Usage commercial permis sans licence écrite (décision 2011/833/UE) : citer la source (DOI du jeu ou lien, avec la date d'accès), signaler les modifications. Exceptions, sans usage commercial : données de tiers ; données de pays hors UE, AELE et pays candidats (ex. États-Unis, Japon, Chine) | Aucune clé ; limites non publiées. La date de première publication n'est pas dans le fichier : elle vient du calendrier | Gratuit | vérifié le 2026-12-02 ; **collecteur `eurostat`** |
| Eurostat : calendrier iCalendar | Dates et état des euro-indicateurs | P1 | A | ICS `https://ec.europa.eu/eurostat/o/calendars/eventsIcal?theme=0&category=2` (euro-indicateurs ; `category=0` : tout le calendrier). L'ancienne URL `cache/RELEASE_CALENDAR/calendar_EN.ics` renvoie une erreur 404 (testé le 2026-12-02) | Mis à jour à chaque modification du calendrier ; aucun horaire fixe publié. Les événements de la catégorie 2 ne donnent **que la date**, sans heure (463 événements lus le 2026-12-02) | Mêmes conditions qu'Eurostat (API) | Le fichier est régénéré à chaque lecture : son empreinte change | Gratuit | vérifié le 2026-12-02 ; **collecteur `eurostat_calendar`** |
| BLS : API | CPI, PPI, emploi, JOLTS | P1 | A (v1) ; B (v2) | REST JSON | Heure par communiqué, selon le calendrier BLS | Conditions de l'API lues : accès programmé permis, date de consultation citée, mention de non-garantie du BLS. **robots.txt de `api.bls.gov` : `Disallow: /`** | v1 : 25 requêtes par jour, 25 séries, 10 ans. v2 : 500 par jour, 50 séries, 20 ans. Les deux : 50 requêtes par 10 secondes. La réponse ne donne pas l'heure de publication, et le calendrier ICS de `www.bls.gov` refuse un robot (403) | Gratuit | vérifié le 2026-12-02 (limites, conditions, robots) ; **pas de collecteur** : décision de l'utilisateur (section 6) |
| BEA : API | PIB, PCE, revenus | P1 | B | REST (identifiant UserID) | Souvent 8 h 30 ET, soit 14 h 30 (registre) | Conditions acceptées à l'inscription | Limites par minute à vérifier | Gratuit | vérifié le 2026-12-02 (inscription) ; limites à vérifier |
| Census : API EITS | Ventes au détail, construction | P1 | B | REST `https://api.census.gov/data/timeseries/eits/...` (paramètre `key`) | Selon calendrier | à vérifier | à vérifier | à vérifier | à vérifier |
| FRED et ALFRED | Séries de nombreux producteurs, millésimes | P2 (portail) | B | API FRED : clé obligatoire pour toute requête (compte gratuit) | Hérité de chaque série | Séries de tiers marquées « Copyright » : accord du propriétaire au-delà de l'usage personnel. Deux catégories : « Citation Required » (usage commercial interne et rapports à des clients permis, avec citation) ; « Pre-Approval Required » (usage personnel ou éducatif non commercial, sauf accord écrit du détenteur). Les conditions de l'API interdisent de stocker, mettre en cache ou archiver le contenu FRED, de l'intégrer à une base ou à une archive, et de développer ou d'entraîner un système d'IA avec ce contenu | Archivage interdit : incompatible avec le magasin brut sans accord écrit de la Fed de Saint-Louis. Limite de débit non publiée sur les pages lues | Gratuit avec clé | vérifié le 2026-12-02 |
| INSEE | Prix, activité, emploi | P1 | à vérifier | API à vérifier | Selon calendrier | à vérifier | - | - | à vérifier |
| ISM, S&P Global (PMI) | Titres des enquêtes | P1 pour le titre | C | Communiqués | Selon calendrier | Détail des PMI payant ; conditions de reprise à vérifier | - | - | à vérifier |

### 3.9 Banques centrales et publications officielles

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| Federal Reserve : flux RSS | Communiqués (tous, politique monétaire), discours, H.15 | P1 | A | `https://www.federalreserve.gov/feeds/press_all.xml`, `press_monetary.xml`, `speeches.xml` | Au fil des publications | Domaine public sauf mention contraire, copie et diffusion sans autorisation, Conseil cité comme source | - | Gratuit | vérifié le 2026-12-02 ; **collecteurs `fed_press` et `fed_monetary`** (titres, heures, liens) |
| BCE : flux RSS | Communiqués, discours, communiqués statistiques, taux de référence par devise | P1 | A | `https://www.ecb.europa.eu/rss/press.html`, `/rss/statpress.html`, `/rss/fxref-usd.html` | Au fil des publications ; un titre peut porter une heure légèrement postérieure à celle du flux | Réutilisation libre, BCE citée. Exception : reproduction des documents signés par leurs auteurs | Pas de flux dédié aux décisions : elles passent par le flux des communiqués | Gratuit | vérifié le 2026-12-02 ; **collecteur `ecb_press`** (titres, heures, liens) |
| Bank of England, Bank of Japan | Communiqués, décisions | P1 | à vérifier | Flux à vérifier | - | à vérifier | - | Gratuit | à vérifier |
| CFTC : Commitments of Traders | Positions au mardi | P1 | A | Fichiers texte délimités ; environnement PRE (CSV, XML) | Vendredi 15 h 30 ET (21 h 30) | à vérifier | Jetons d'API non délivrés à ce jour ; valeur faible pour un rapport quotidien | Gratuit | vérifié le 2026-12-02 (heure, format) ; conditions à vérifier |

### 3.10 Actualité et dépôts des sociétés

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| SEC EDGAR | 8-K, 10-Q, 10-K, données XBRL | P1 | A | JSON sur `data.sec.gov` (dépôts, XBRL) ; archives EDGAR | Au fil des dépôts ; heure d'acceptation dans le dépôt | Accès équitable : en-tête User-Agent avec le nom de l'organisation et un contact. Robots qui parcourent le site interdits | 10 requêtes par seconde au plus | Gratuit | vérifié le 2026-12-02 |
| Sites de relations investisseurs | Communiqués de résultats, annonces | P1 | C | Pages ; flux RSS selon l'émetteur | Selon l'émetteur | Conditions propres à chaque émetteur | - | Gratuit | à vérifier par émetteur |
| Presse (Reuters, AP, FT, Bloomberg) | Articles datés | P2 | C ou D | - | Continu | Abonnements et conditions des éditeurs | - | Variable | à vérifier |

### 3.11 Consensus et probabilités implicites

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| CME FedWatch (page) | Probabilités implicites FOMC | P2/P3 | C (manuel seulement) | Page web | Continu | Conditions CME : usage personnel et non commercial ; récupération automatisée interdite ; usage par IA ou apprentissage automatique interdit | - | Gratuit | vérifié le 2026-12-02 |
| CME FedWatch API | Mêmes probabilités | P2 | D | API (identifiant OAuth habilité par CME) | Fin de journée ou temps réel | Licence CME | - | À partir de 25 $ par mois (palier fin de journée) | vérifié le 2026-12-02 |
| Article de presse daté (sondage d'agence) | Consensus d'une statistique | P2 | C (manuel) | - | Avant la publication | Droits de l'éditeur | Règle du registre §4 bis | Variable | à vérifier par article |
| Calendriers d'agrégateurs (Investing.com, Trading Economics, Forex Factory) | Consensus affichés | P3 | C ou D | - | - | Investing.com : usage, stockage et reproduction interdits sans accord écrit. Trading Economics : API payante (à vérifier). Forex Factory : à vérifier | - | - | partiellement vérifié |
| Courbes OIS (BCE, BoE, BoJ) | Probabilités implicites | - | D | Terminal | - | Données de marché sous licence | - | Payant | à vérifier |

### 3.12 Sources gratuites admises par la décision du 2 décembre 2026 (soir)

Pages des fournisseurs lues le 2 décembre 2026. « Non lu » : la page ne s'ouvre pas ou ne le dit pas. Les clés sont lues dans la variable indiquée, jamais dans un fichier du dépôt.

| Source | Apport pour MIA | Accès | Quota lu | Consigne d'emploi | Variable |
|---|---|---|---|---|---|
| SEC EDGAR | comptes américains tels que publiés, dates de dépôt : Equity Research | sans clé ; nom et contact exigés dans l'en-tête | 10 requêtes par seconde | en-tête déclaré ; pas de parcours du site. Les dépôts sont lus depuis le 29/12/2026 avec un en-tête générique, sans contact | `MI_SEC_CONTACT` |
| FRED | écarts de crédit IG et HY, conditions financières, points morts | clé gratuite (compte) | non publié | usage personnel non commercial ; interdiction de stocker, de mettre en cache ou d'archiver, et d'entraîner une IA ; séries de tiers soumises à leur propriétaire ; mention « uses the FRED® API but is not endorsed » : lecture à chaque édition, aucun fichier gardé | `MI_FRED_KEY` |
| BLS v2 | CPI, PPI, emploi, JOLTS officiels | clé gratuite par courriel, à renouveler chaque année ; v1 sans clé, 25 requêtes par jour : répond (testé le 2026-12-02) | 500 requêtes par jour, 50 séries | date de consultation et mention du BLS ; contenu non modifié | `MI_BLS_KEY` |
| BEA | PIB, PCE, revenus | clé gratuite (nom, courriel) | non lu | ne pas laisser croire à une approbation | `MI_BEA_KEY` |
| Census | ventes au détail, construction | clé gratuite | non publié | mention « uses the Census Bureau Data API » | `MI_CENSUS_KEY` |
| EIA | stocks de pétrole et de gaz | clé gratuite | non lu | domaine public ; citer avec la date | `MI_EIA_KEY` |
| Banque de France, Webstat | séries françaises, OAT à identifier | clé gratuite (compte) | 10 000 requêtes par jour | source et date citées, données non modifiées | `MI_WEBSTAT_KEY` |
| INSEE, base BDM (SDMX `bdm.insee.fr`) | prix, activité, emploi en France | sans clé : répond (testé le 2026-12-02) | non lu | Licence ouverte 2.0 : « Source : Insee » et date | - |
| New York Fed | SOFR, taux effectif des fonds fédéraux | sans clé : `markets.newyorkfed.org/api` répond (testé le 2026-12-02) | non lu | stockage et lecture automatique permis, mention exigée | - |
| Treasury Fiscal Data | dette, trésorerie, adjudications | sans clé : répond (testé le 2026-12-02) | aucun lu | libre, usage commercial compris | - |
| CFTC, positions des opérateurs | positionnement hebdomadaire | sans clé ni jeton : répond (testé le 2026-12-02) | « ne pas abuser » | domaine public, citer la CFTC | - |
| GDELT | volume et ton de l'actualité | sans clé | non lu | citation et lien ; contexte seulement, jamais une preuve | - |
| DBnomics | reprise de séries officielles (OCDE, FMI…) | sans clé : répond (testé le 2026-12-02) | requêtes ciblées, cache conseillé | licence de la source d'origine | - |
| Alpha Vantage | recoupement de cours, quelques indicateurs | clé gratuite | 25 requêtes par jour | usage personnel non commercial ; conservation non précisée | `MI_ALPHAVANTAGE_KEY` |
| CoinGecko Demo | cryptoactifs | clé gratuite, sans carte | 100 appels par minute, 10 000 par mois | « Powered by CoinGecko » ; stockage déconseillé, 24 heures au plus | `MI_COINGECKO_KEY` |
| FinancialData.Net, offre Free | cours quotidiens américains, listes de titres ; comptes, indices et macro sont payants | clé gratuite | 300 requêtes par jour | copie et affichage limités par l'offre ; une clause interdit les scripts alors que l'offre vend une API | `MI_FINANCIALDATA_KEY` |
| Tiingo, offre Starter | recoupement de cours américains | compte gratuit | 50 par heure, 1 000 par jour, 500 titres par mois | usage personnel, aucun affichage à d'autres | `MI_TIINGO_KEY` |
| Twelve Data, offre Basic | recoupement | clé gratuite | 8 par minute, 800 par jour | usage interne sans affichage : recoupement seulement, jamais imprimé | `MI_TWELVEDATA_KEY` |
| Finnhub, Financial Modeling Prep | à vérifier (pages non lues) | - | - | Finnhub : usage personnel, données effacées à la fin de l'abonnement | - |

Restent exclues, parce que payantes pour notre usage : API CME FedWatch (25 $ par mois), Reuters et LSEG, Bloomberg, ICE (flux du Brent, du MOVE et du DXY), LBMA et IBA, LME, iTraxx et CDX, VSTOXX, licences d'indices (STOXX, Nasdaq, Euronext, S&P, Nikkei, Hang Seng), API Trading Economics. Ce sont les flux et les licences qui sont exclus : les pages publiques et gratuites de ces éditeurs peuvent être lues.

## 4. Sources citées par la newsletter de référence

Règle : une source n'entre jamais au registre ni dans un collecteur parce que la newsletter de référence la cite. Elle y entre si elle passe les conditions de la section 1.

« Seulement en mode manuel » : lecture à l'écran, par une personne ou par la session Claude dans son navigateur ; aucun collecteur.

| Source citée | Verdict | Raison |
|---|---|---|
| Yahoo Finance | Par yfinance, usage personnel (décision du propriétaire, 2 décembre 2026) | Les conditions générales de Yahoo interdisent la collecte de données par des moyens automatisés, quelle qu'en soit la finalité, sans autorisation expresse préalable, et l'usage commercial sauf mention contraire. yfinance n'est ni produite ni approuvée par Yahoo. Le propriétaire a choisi de s'en servir pour un usage personnel, sans rediffusion. Une licence sera achetée avant toute publication commerciale. Détail : [YAHOO_FINANCE.md](YAHOO_FINANCE.md). |
| TradingView | Seulement en mode manuel | Données et contenus licenciés pour l'affichage seulement, à des fins personnelles ou internes ; tout usage « non-display » (traitement automatisé) est interdit. Collecte automatisée (robots, scrapers, points d'accès internes ou non documentés) interdite sans accord écrit préalable de TradingView. Seules exceptions : les moteurs de recherche publics et les API officielles de TradingView. Seule source de la newsletter pour les taux : à remplacer par les émetteurs (3.1). |
| Investing.com | Seulement en mode manuel | Usage, stockage et reproduction interdits sans accord écrit. Les données sont déclarées ni forcément en temps réel ni exactes. |
| irates.today | Ne pas intégrer | Provenance et méthode inconnues ; conditions non vérifiées. |
| DTCC (diffusion publique) | Seulement en mode manuel | Données publiques, mais conditions de collecte à vérifier. La médiane est un calcul de tiers. |
| ICE BofA via FRED | Possible en usage personnel (décision du propriétaire) | Classe B, sans coût. Les conditions de FRED interdisent de stocker ses données et la série est « Pre-Approval Required » : lecture à chaque édition, aucun fichier gardé, mention exigée, aucune diffusion (3.12). |
| FRED (taux réels, points morts) | Ne pas intégrer pour ces séries | Le producteur est accessible en classe A : courbe réelle du Trésor (3.1). |
| Trading Economics | Ne pas intégrer | Le consensus peut être une prévision maison. API payante (à vérifier). |
| Forex Factory | Ne pas intégrer | Origine du consensus inconnue. |
| Reuters, Bloomberg (presse) | Seulement en mode manuel | Article daté et attribué ; collecte selon abonnement et conditions. |
| Bloomberg (fonction de terminal) | Ne pas intégrer | Terminal payant, non reproductible. |
| Presse gratuite | Titres datés, puis page ouverte par la recherche | Cinq fils (partie 5, point 9) et les titres de Yahoo. Un titre est une piste, jamais une preuve ; article daté, origine déclarée. |
| Circana | Ne pas intégrer | Panel privé payant. Citable seulement à travers un article daté. |
| WSTS | Seulement en mode manuel | Communiqué gratuit, P1 pour sa propre prévision ; publication rare. |
| Fitch Ratings | Seulement en mode manuel | Communiqué citable ; recherche payante. |
| SEC EDGAR | Lu pour les études | Classe A, conditions claires (3.10 et 3.12). Dépôts 8-K, 10-Q et 10-K d'une société américaine, quelques pages par étude, quand la recherche passe par un modèle d'API (`equity/filings.py`). La SEC demande un contact dans l'en-tête : il manque, et le propriétaire peut en choisir un. |
| Recherche de courtiers et de banques | Ne pas intégrer | Recherche réservée aux clients. Les changements de recommandation sont exclus par la garde anti-recommandation. |
| Banque de Corée | Seulement en mode manuel | Source officielle gratuite ; format et conditions à vérifier. |
| Marchés de paris | Ne pas intégrer | Plateformes hors marchés financiers régulés. |

## 5. Points durs

Règle commune : une donnée absente reste vide. Le rapport ne la remplace jamais par une valeur antérieure, une estimation ou une autre série. La ligne reste visible avec un motif court.

**Couverture de l'édition automatique.**

| Donnée | Source | Droits |
|---|---|---|
| UST 2, 10, 30 ans ; Bund 2, 10, 30 ans ; JGB 2, 10, 30 ans | Trésor américain, Bundesbank, ministère des Finances du Japon | réutilisation permise (partie 7) |
| Gilts 2, 10, 30 ans | Bank of England, courbe estimée | usage personnel, non commercial |
| EUR/USD de repli, communiqués Fed et BCE, statistiques et calendrier de la zone euro | BCE, Fed, Eurostat | réutilisation permise, source citée |
| indices, changes, matières premières (dont gaz TTF, aluminium et blé), VIX, MOVE, fonds cotés, futures, bitcoin, panneaux de membres, agenda chiffré, résultats à venir | Yahoo Finance par yfinance | usage personnel seulement |
| écarts de crédit (OAS), CSI 300, VSTOXX, CDS, OAT, BTP, probabilités implicites | aucune | « non collecté » |

Si Yahoo est éteint ou refuse de répondre, S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI sont « non collecté ». L'édition sort dégradée, avec les taux officiels et l'EUR/USD de la BCE. Les règles de régime et les co-mouvements qui ont besoin de ces instruments donnent « indéterminé ».

1. **Niveaux d'indices actions.**
   - Constat : aucun administrateur ne fournit gratuitement une clôture réutilisable par un programme. STOXX interdit, pour les données de son site, les robots et tout usage avec un système d'IA. Euronext interdit les outils automatisés. Nasdaq interdit toute capture, même manuelle. Nikkei et Hang Seng limitent l'usage au cadre personnel ou interne.
   - Aujourd'hui : dernière clôture donnée par Yahoo, usage personnel.
   - Avant une publication commerciale : licence avec droits de stockage, d'affichage et d'usage par une IA.
2. **Secteurs.** Les indices Stoxx 600 et GICS sont en classe D. Aujourd'hui : fonds cotés (11 SPDR américains, 19 iShares STOXX Europe 600) donnés par Yahoo. Ce sont des fonds, pas les indices : frais et dividendes diffèrent.
3. **iTraxx, CDX et écarts de crédit.** Indices de CDS : non suivis. OAS ICE BofA : non collectés (aucune clé FRED à ce jour). Le crédit est montré par les fonds HYG et LQD. Le régime de marché lit HYG en sens inverse, et le rapport écrit qu'il tient lieu de l'écart, non collecté.
4. **MOVE et VSTOXX.** Le MOVE vient de Yahoo (`^MOVE`). Yahoo l'étiquette au nom d'un autre indice, mais ses valeurs sont les bonnes : 82,73 le 24/12/2026, comme dans deux autres sources. VSTOXX : non disponible. Une volatilité réalisée calculée porte ce nom, jamais celui d'un indice.
5. **VIX.** Dernière clôture donnée par Yahoo. Le fichier du Cboe n'est pas lu : son stockage en base est interdit sans accord écrit.
6. **Asie à 8 h.** Selon les heures de clôture et les retards de la configuration, la clôture du jour de Tokyo et de Séoul est connue en hiver, pas en été ; pour Hong Kong, c'est toujours celle de la veille. CSI 300 : « non collecté » (une seule séance disponible chez Yahoo). À confirmer en direct sur les premières éditions.
7. **Matières premières et change.** Contrats à terme exacts et change au comptant donnés par Yahoo, dernier cours public à 8 h. Le « Brent » est le contrat BZ du NYMEX, pas celui de l'ICE, et le rapport le dit. Les conditions de CME interdisent tout usage de ses données par une IA. Le gaz européen est le contrat TTF, l'aluminium celui du COMEX (pas celui du LME), le blé celui de Chicago. Leur dernier cours peut manquer un jour férié : la ligne est alors absente, avec sa cause.
8. **Consensus.** Aucune source gratuite n'autorise sa collecte automatique. Le calendrier de Yahoo n'en contenait aucun le 2 décembre 2026. La recherche de la session peut en ajouter un, s'il est daté avant la publication et lu sur une page. Sinon, le champ reste vide et aucune surprise n'est calculée.
9. **Presse.** Cinq fils RSS ouverts, choisis après essai le 29/12/2026 : CNBC, InvestingLive, Le Figaro, GlobeNewswire (communiqués de sociétés) et The Guardian. Écartés : Les Echos (payant), Financial Times et MarketWatch (refus), BBC (trop peu de marchés). Le code respecte `robots.txt`, page par page. Un article payant ou une page qui refuse la lecture reste fermé.
9. **Probabilités implicites des banques centrales.** Jamais recalculées par le code. Elles ne peuvent entrer que comme fait daté et sourcé.
10. **Taux français, italiens et espagnols.** Non collectés. Banco de España : API sans clé et réutilisation libre vérifiées, code de la série à trouver. Banca d'Italia : reproduction interdite sans autorisation écrite. Banque de France : clé gratuite à créer ; les TEC sont administrés par Euronext Paris. Les écarts OAT-Bund et BTP-Bund ne sont pas calculés.

## 6. État des collecteurs et décisions

| Ordre | Collecteur | Apport | État |
|---|---|---|---|
| 1 | Trésor américain : fichiers XML, courbe nominale | UST 2, 10 et 30 ans | fait : `ust_par_yield` |
| 2 | BCE : taux de référence (XML, 90 jours) | EUR/USD de la veille (`reference_rate`) | fait : `ecb_fx` |
| 3 | Bundesbank : API SDMX | Bund 2, 10 et 30 ans | fait : `bundesbank` |
| 4 | Bank of England : courbes estimées (ZIP) | gilts 2, 10 et 30 ans, zéro-coupon | fait pour un usage personnel non commercial : `boe_gilts` |
| 5 | Ministère des Finances japonais : CSV | JGB 2, 10 et 30 ans, disponibles avant 8 h | fait : `mof_jgb` |
| 6 | Flux Fed et BCE (RSS), calendrier Eurostat (iCalendar) | communiqués datés ; agenda des euro-indicateurs (dates) | fait : `fed_press`, `fed_monetary`, `ecb_press`, `eurostat_calendar` |
| 7 | Eurostat (API) | sept statistiques de la zone euro | fait : `eurostat`. BLS : pas de collecteur (robots.txt, date de publication inconnue) |
| 8 | Yahoo Finance par yfinance | voir la partie 5 | fait : `yahoo` (décision du propriétaire) |
| 9 | SEC EDGAR | comptes tels que publiés, dépôts datés (Equity Research) | dépôts lus par la recherche d'une étude (`equity/filings.py`) ; comptes (XBRL) : non écrit |
| 11 | Fils de presse (RSS) | titres datés, pistes de la recherche | fait : `cnbc`, `investinglive`, `figaro`, `globenewswire`, `guardian` |
| 10 | BCE : courbes `YC` ; CFTC COT | courbe AAA ; positions hebdomadaires | non écrit : conditions à vérifier |

Les sources de classe B sont admises depuis le soir du 2 décembre 2026. Aucune clé n'existe encore : aucune n'est lue. Les stocks de pétrole de l'EIA n'apparaissent que si l'agenda de Yahoo les donne.

**Règles pour chaque collecteur.**
- Il archive le document brut sous son empreinte SHA-256, avec l'heure d'observation, l'heure de publication si elle est connue et l'heure de lecture.
- Il ne lit que ses hôtes déclarés (`allowed_hosts`), en HTTPS, et respecte les délais publiés (`[collect.host_delay_s]`).
- Son User-Agent (nom envoyé aux sites) est générique, sans nom, compte ni adresse (`collect/fetch.py`).
- Les sources critiques sont dans `[collect] critical_sources`.

| Décision | État |
|---|---|
| Collecteurs officiels et Yahoo par yfinance | prise le 2 décembre 2026 |
| Seul un paiement exclut une source ; plus de liste de sites jamais ouverts ; clés et comptes gratuits admis | prise le 2 décembre 2026 (soir) |
| Abonnement IBKR temps réel : dépense acceptée, accès toujours interdit sans nouvelle autorisation | prise le 2 décembre 2026 |
| Licence de données de marché (indices, secteurs, matières premières, change) | à prendre avant toute publication commerciale |
| Bank of England, courbes : autorisation avant toute rediffusion, ou désactivation de `boe_gilts` | ouverte |
| Bank of England, base statistique (robots.txt) : demander confirmation, ou s'abstenir | ouverte ; d'ici là, pas de collecteur |
| BLS : l'API est prévue pour des programmes (conditions lues), malgré le robots.txt de son hôte | admise ; collecteur à écrire |
| Banca d'Italia : demander une autorisation écrite pour les BTP | ouverte |
| FedWatch API (à partir de 25 $ par mois) | exclue : payante |

## 7. Préalables : preuves du 2 décembre 2026

Pages lues ce jour chez les fournisseurs eux-mêmes, sans compte, clé ni formulaire (les conditions de la Bank of England s'appliquent par le seul usage de ses fichiers). Citations de moins de 15 mots. Aucune des conditions lues n'interdit l'usage par une IA ; aucun des hôtes retenus ne publie de réserve de fouille de données (`tdmrep.json`, en-tête `tdm-reservation`). « Robots » : fichier `robots.txt` de l'hôte interrogé.

| Source | Page lue | Constat | Robots | Verdict |
|---|---|---|---|---|
| U.S. Treasury | `catalog.data.gov/harvest_record/4679af7c-3e50-4248-b88b-e0aa0fe50de5/raw` (métadonnées du producteur) ; `home.treasury.gov/…/treasury-yield-curve-methodology` | champ `license` : `creativecommons.org/publicdomain/zero/1.0/` ; « usually available at Treasury's interest rate website by 6:00 PM Eastern Time » | `Allow: /` | levé : `ust_par_yield` |
| BCE, taux de référence et flux RSS | `www.ecb.europa.eu/services/using-our-site/disclaimer/` ; `www.ecb.europa.eu/home/html/rss.en.html` ; page des taux de référence | « users of this website may make free use of the information » ; mise à jour vers 16 h 00, concertation vers 14 h 10 | pages lues autorisées, `Crawl-delay: 5` respecté | levé : `ecb_fx`, `ecb_press` |
| BCE, portail de données (jeu `YC`) | `robots.txt` de `data-api.ecb.europa.eu`, redirigé vers `data.ecb.europa.eu` | robots d'IA et agents génériques exclus nommément | exclusions nommées | pas de collecteur |
| Deutsche Bundesbank | `www.bundesbank.de/en/homepage/user-information/terms-of-use-642972` ; page « Daily yields of current Federal securities » (clés des séries) ; page allemande des cours et rendements (prix de référence vers midi) | « All publicly available ESCB statistics may be reused free of charge » | hôte de l'API : aucun fichier | levé : `bundesbank` |
| Bank of England, courbes estimées | `www.bankofengland.co.uk/legal` ; `www.bankofengland.co.uk/statistics/yield-curves` | « there would be no objection to electronic storage » (usage conforme aux conditions : personnel ou interne, non commercial) | `/-/media/` non exclu | levé pour cet usage seulement : `boe_gilts` |
| Bank of England, base statistique | aide de la base ; `robots.txt` | l'aide propose « An automatic CSV download of specific series » | page d'export exclue | pas de collecteur |
| Ministère des Finances du Japon | `www.mof.go.jp/english/about_mof/notice/index.html` ; page et questions-réponses des taux | Public Data License 1.0 : « applies unless any rights are indicated » | aucun fichier | levé : `mof_jgb` |
| Federal Reserve Board, flux RSS | `www.federalreserve.gov/disclaimer.htm` ; `www.federalreserve.gov/feeds/feeds.htm` | « is in the public domain and may be copied and distributed » | aucun fichier | levé : `fed_press`, `fed_monetary` |
| Eurostat, API et calendrier | `ec.europa.eu/eurostat/en/help/copyright-notice` | « commercial or non-commercial purposes is authorised provided the source is acknowledged » | pages lues non exclues | levé : `eurostat`, `eurostat_calendar` |
| BLS, API v1 | `www.bls.gov/developers/termsOfService.htm` ; `www.bls.gov/bls/pss.htm` | accès programmé permis, date de consultation à citer ; pas de date de publication dans la réponse | `api.bls.gov` : `Disallow: /` | pas de collecteur |
| BLS, calendrier ICS | `www.bls.gov/schedule/news_release/bls.ics` (403) | « bot activity that doesn't conform to BLS usage policy is prohibited » | `robots.txt` refusé (403) | pas de collecteur |

**Ce que les collecteurs écrivent.** Chaque observation, titre, date ou statistique porte un extrait recopié mot pour mot d'un document archivé (`market_intelligence.collect`). L'heure de publication vient du document (`updated` du Trésor, `validFromDate` de la Bundesbank, `LAST UPDATE` d'Eurostat), de l'en-tête `Last-Modified` du fichier (Japon, Bank of England), ou de l'horaire publié par la source, à la date seulement. La date de publication d'une statistique d'Eurostat vient de son calendrier ; l'heure de 11 h est une convention (première mise à jour quotidienne de la base) quand le jeu n'a pas été mis à jour à cette heure précise.

**Lecture réelle du 2 décembre 2026** (édition de 8 h 00) : UST 2, 10 et 30 ans du 1er décembre ; EUR/USD du 1er décembre ; Bund 2, 10 et 30 ans du 1er décembre ; gilts 2, 10 et 30 ans du 30 novembre ; JGB 2, 10 et 30 ans du 1er décembre ; 14 communiqués sur 7 jours, dont 2 postérieurs à l'heure d'arrêt ; 8 rendez-vous ; 7 statistiques, dont 3 d'un jeu mis à jour après l'heure d'arrêt. Bundle valide, aucune valeur dans le dépôt.
