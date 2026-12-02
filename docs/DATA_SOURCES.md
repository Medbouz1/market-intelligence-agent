# Sources de données pour la collecte automatisée

**Révision : 2 décembre 2026, mise à jour le même jour après la levée des préalables (partie 7).** Ce document évalue, source par source, ce qui peut alimenter les collecteurs Python de la phase 2. Le rapport visé est le rapport quotidien d'avant-ouverture, arrêté à 8 h 00, heure de Paris.

## 1. Objet et mode de lecture

- **Ce fichier complète le registre, il ne le remplace pas.** La politique des sources reste dans [SOURCES_REGISTRY.md](../SOURCES_REGISTRY.md) : niveaux P1, P2 et P3, indépendance des origines, règles point-in-time. Ici, on répond à une autre question : cette source peut-elle être collectée par un programme, archivée et lue par un modèle d'IA ?
- **Pipeline visé.** Voir [ARCHITECTURE.md](ARCHITECTURE.md). Les collecteurs ne lisent que des sources autorisées. Chaque document brut est archivé sous son empreinte SHA-256. Le modèle d'IA ne lit que des documents archivés.
- **Conditions d'entrée dans un collecteur.** Les quatre doivent être réunies :
  1. classe d'accès A ou B (section 2) ;
  2. conditions d'utilisation compatibles avec la collecte automatique, l'archivage et la transmission à un modèle d'IA ;
  3. source inscrite au registre avec son niveau P1, P2 ou P3 ;
  4. statut « vérifié », pas « à vérifier ».

  La section 6 donne, pour chaque collecteur proposé, les préalables encore à lever. Tant qu'il en reste un, le collecteur n'est pas écrit.
- **Statut.** « vérifié le 2026-12-02 » : lu ce jour sur la documentation ou les conditions du fournisseur lui-même. « à vérifier » : non confirmé. On ne code rien sur un point « à vérifier ».
- **Couverture.** Sans licence de données de marché, une édition automatique ne couvre qu'une partie du tableau de marché (section 5).
- **Heures.** Elles sont données en heure de Paris quand elles sont connues. L'écart New York-Paris est de 6 h. Il tombe à 5 h quelques semaines par an, car les changements d'heure européens et américains ne tombent pas le même jour. L'écart Tokyo-Paris est de 8 h en hiver et de 7 h en été.
- **Heure de collecte.** Dans le pipeline visé, la collecte démarre à 8 h 00, heure d'arrêt des données. Collecter après cette heure est normal. Le point-in-time repose sur l'heure de publication (`published_at`) et la date d'observation (`asof`), pas sur l'heure de collecte : une donnée publiée après 8 h 00 est marquée et n'est pas utilisée.
- **Portée.** Ce document résume des conditions publiées. Il ne constitue pas un avis juridique. Il ne cite ni prix ni quota qui n'ait été lu chez le fournisseur.
- **Écart avec le registre.** Le registre exclut aujourd'hui toute clé, tout compte et l'API FRED. Les sources de classe B supposent donc une décision de l'utilisateur qui modifie cette règle. Pour FRED, cette décision ne suffit pas : les conditions de l'API interdisent l'archivage que le pipeline impose (3.8).

## 2. Classes d'accès

| Classe | Définition | Conséquence pour la phase 2 |
|---|---|---|
| **A** | Source officielle, gratuite, sans clé : API, fichier structuré ou flux. | Collecteur possible dès que les conditions sont vérifiées. |
| **B** | Source officielle ou reconnue, gratuite avec une clé ou un compte gratuit. | Collecteur possible si l'utilisateur crée le compte. C'est une décision de l'utilisateur. |
| **C** | Page web publique seulement. | Collecte automatique seulement si les conditions l'autorisent. Sinon, lecture à l'écran seulement (voie actuelle ou mode manuel), si les conditions la permettent. |
| **D** | Donnée sous licence ou payante. | Hors périmètre sans licence. Le rapport écrit « non collecté ». |

Une source peut changer de classe selon l'usage. Exemple : un fichier ouvert dont les conditions interdisent le stockage en base est classé C.

« Voie actuelle » : la production d'aujourd'hui, faite par un assistant conversationnel qui lit des pages publiques. Elle reste la voie de production jusqu'à la bascule (critère dans [OPERATIONS.md](OPERATIONS.md) §4), puis devient la voie de secours.

## 3. Évaluation par domaine

Colonnes communes : Source | Données | Priorité | Classe | API / format | Fréquence et heure | Licence et conditions | Limites | Coût | Statut.

### 3.1 Taux souverains et courbes

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| U.S. Treasury : fichiers XML des taux quotidiens | Courbe par nominale (dont 2, 10 et 30 ans), courbe réelle, bills, taux longs | P1 | A | XML (OData), un fichier par année : `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rate-archives/par-yield-curve-rates-AAAA.xml` ; aussi `par-real-yield-curve-rates-AAAA.xml` et, pour le mois en cours, `…/interest-rates/current-month/par-yield-curve/xml/current-month.xml`. L'ancienne URL `…/pages/xml?data=…` renvoie une erreur 404 (testé le 2026-12-02, après la refonte du site) | Jours ouvrés US. Cotations de la courbe nominale relevées par la Fed de New York vers 15 h 30 ET (21 h 30). Mise en ligne d'ordinaire avant 18 h 00 ET (minuit) selon la page de méthode ; chaque entrée porte son heure de mise à jour (`updated`) : 15 h 45 ET pour la courbe du 1er décembre 2026 | CC0 1.0 selon les métadonnées du producteur (Office of Debt Management, catalogue data.gov, jeu 015-DO-020). robots.txt : tout autorisé | Une entrée ancienne peut être remise à jour en bloc (24 novembre 2026) : son heure `updated` ne date plus sa première publication | Gratuit | vérifié le 2026-12-02 ; **collecteur `ust_par_yield`** |
| Federal Reserve : H.15 | Taux Treasury à maturité constante, taux monétaires | P1 (recoupement du Trésor) | A | Page, flux RSS `https://www.federalreserve.gov/feeds/h15.xml` ; Data Download Program | Jours ouvrés, 16 h 15 ET (22 h 15) | Domaine public sauf mention contraire, Conseil cité comme source | Format du Data Download Program à vérifier | Gratuit | vérifié le 2026-12-02 (heure, flux, conditions) ; pas de collecteur |
| Deutsche Bundesbank : API SDMX | Bund : rendement quotidien du titre fédéral courant à 2, 10 et 30 ans (flux `BBSSY`) ; structure par terme estimée par maturité (flux `BBSIS`) | P1 | A | REST `https://api.statistiken.bundesbank.de/rest/data/{flux}/{clé}` ; SDMX-ML, SDMX-JSON, CSV. Clés : `BBSSY/D.REN.EUR.A610.000000WT0202.A` (2 ans), `BBSSY/D.REN.EUR.A630.000000WT1010.A` (10 ans), `BBSSY/D.REN.EUR.A640.000000WT3030.A` (30 ans). Courbe de Svensson, non retenue : `BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A` | Quotidien. Prix de référence fixés vers midi à Francfort ; série mise à jour le jour même (12 h 42 le 1er décembre 2026, champ `validFromDate`) | Statistiques SEBC réutilisables gratuitement, même pour un usage commercial, source citée, sans modification. Données de tiers exclues | Rendement d'un titre à la mi-journée (`bond_yield`) : ni une clôture, ni un point de courbe. SDMX-CSV : 200 séries par requête au plus | Gratuit | vérifié le 2026-12-02 (clés, définition, conditions) ; **collecteur `bundesbank`** |
| BCE : courbes de la zone euro (jeu `YC`) | Courbes AAA et toutes administrations centrales : zéro-coupon, forward, par | P1 pour l'agrégat (pas un taux par pays) | A | `https://data-api.ecb.europa.eu/service/data/YC/...` (HTTPS uniquement) ; `format=csvdata` ou `jsondata` (aussi `structurespecificdata` ; `genericdata` par défaut) | Chaque jour ouvré TARGET à 12 h 00 ; mise à jour parfois retardée dans la journée ou reportée au jour TARGET suivant ; rien les jours de fermeture. Date d'observation à confirmer | Conditions générales de la BCE : usage libre, BCE citée, modifications signalées. Obligations et prix : MTS Markets. Avertissement propre aux courbes : information du public seulement ; ne pas s'en servir pour calculer des cotations de prix ou de rendement, repérer des opportunités de trading ou conseiller sur la valorisation ou l'investissement | La documentation ne mentionne ni clé ni authentification : accès anonyme probable, non garanti. Aucune limite de débit publiée. Le robots.txt du portail de données exclut nommément les robots d'IA et les agents génériques (lu le 2026-12-02) | Gratuit | vérifié le 2026-12-02 |
| BCE : jeu `FM` | Données de marché financier : taux monétaires, rendements de référence, indices boursiers (ex. rendement 10 ans de la zone euro, mensuel). Aucune série 10 ans par pays repérée | — | D | API SDMX | Surtout mensuel | Données collectées dans le système MDP, soumises à des licences qui en fixent l'usage et, par exemple, interdisent leur diffusion hors de la BCE et du SEBC. Plusieurs séries viennent de Refinitiv ou de DataStream | — | — | vérifié le 2026-12-02 : ne pas utiliser |
| Bank of England : base statistique | Rendements des gilts (10 ans nominal : code `IUDMNZC` à confirmer ; 2 et 30 ans non identifiés) | P1 | A | CSV `https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&…` ; aussi XML | Quotidien ; heure de mise à jour à vérifier | Open Government Licence v3.0 pour la base (copyright de la Banque, sauf mention contraire). Exclusions : certaines séries de change, reprises sous licence de tiers ; le change au comptant appartient à LSEG | **Le robots.txt du site exclut la page d'export** (`/boeapps/database/_iadb-FromShowColumns.asp`), alors que l'aide de la base décrit un téléchargement CSV automatique à la même adresse. Jusqu'à 300 codes de séries par requête en CSV, HTML et XML (250 en Excel) | Gratuit | vérifié le 2026-12-02 (format, licence, robots) ; **pas de collecteur** : décision de l'utilisateur (section 6) |
| Bank of England : courbes estimées | Courbes nominales, réelles, inflation, OIS | P1 | A (fichier) | ZIP de tableurs `https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/latest-yield-curve-data.zip` (mois en cours) ; pas d'API | Au plus tard à midi (13 h) le jour ouvré suivant. À 8 h, la dernière courbe date souvent de J−2 | Fichiers hors de la base statistique : conditions générales du site, usage personnel ou interne à une organisation, non commercial ; la FAQ des courbes admet le stockage électronique dans ce cadre. L'Open Government Licence ne vise que la base. **Rediffusion ou usage commercial : autorisation à demander** | Sources déclarées : Bloomberg, Tradeweb et calculs de la Banque. Taux zéro-coupon à composition continue : pas comparables au point de base près aux rendements au pair des autres pays. Archive complète : 39 Mo, non lue | Gratuit | vérifié le 2026-12-02 ; **collecteur `boe_gilts`** (2, 10 et 30 ans), pour un usage personnel et non commercial |
| Banque de France : indices CNO-TEC | TEC 1 à 30 ans (OAT, maturité constante) | P1 pour la publication | C | Une page HTML par jour | Quotidien ; heure à vérifier | Indices calculés et administrés par Euronext Paris ; données MTS. Droits de réutilisation à vérifier | — | — | à vérifier |
| Banque de France : Webstat (API) | Séries de taux dont rendements d'État | P1 ou P2 selon la série | B | API Opendatasoft Explore v2.1 (requêtes pseudo-SQL ; JSON, CSV, XLSX). Codes de séries au format SDMX, mais pas d'API SDMX. Clé API créée dans l'espace personnel, envoyée dans l'en-tête `Authorization: Apikey …` | Mises à jour à 9 h, 13 h et 21 h. Série quotidienne des OAT à identifier | Réutilisation, y compris commerciale, des données dont la seule source est la Banque de France : données non altérées ; Banque de France et date de dernière mise à jour citées ; portail Webstat mentionné en cas d'usage commercial. Autre source (ex. TEC) : conditions de cette source. Lire la métadonnée « Source » de chaque série | 10 000 requêtes par jour et par compte | Gratuit, avec inscription | vérifié le 2026-12-02 ; série des OAT à identifier |
| Banca d'Italia : base statistique (BDS) | BTP de référence : rendements bruts quotidiens (tableau `BMK0200`) | P1 | C | Pas d'API par série. Service REST « A2A » d'export par tableau (CSV dans un ZIP), sans authentification : `https://a2a.bancaditalia.it/infostat/dataservices/export/EN/CSV/DATA/CUBE/BANKITALIA/DIFF/{CODE_TABLEAU}` (ou `IT`) | Quotidien ; heure à vérifier | Copyright du site : usage personnel, sans but lucratif. Modification et reproduction dans un autre système d'information interdites sans autorisation écrite préalable. Les données ouvertes de dati.gov.it (CC BY 4.0) ne semblent pas inclure les rendements des BTP | Autorisation écrite à demander à la Banca d'Italia | Gratuit | vérifié le 2026-12-02 |
| Banco de España : API statistique | Taux du marché secondaire de la dette, séries quotidiennes | P1 | A | API JSON officielle, sans clé : `https://app.bde.es/bierest/resources/srdatosapp/favoritas` (dernière valeur) ; `.../srdatosapp/listaSeries` (série complète ; plages 3M, 12M ou 36M pour les séries quotidiennes) | Quotidien ; heure à vérifier | Réutilisation libre et gratuite : citer « Source : site web du Banco de España (www.bde.es) », indiquer la date de dernière mise à jour, ne pas altérer les données. Données de tiers exclues | Code de la série 10 ans à trouver | Gratuit | vérifié le 2026-12-02 ; code de série à trouver |
| Ministère des Finances japonais : taux JGB | Taux à maturité constante (1 à 10, 15, 20, 25, 30 et 40 ans) | P1 | A | CSV `https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv` (mois en cours) ; historique jusqu'au mois précédent `historical/jgbcme_all.csv` | Jour ouvré suivant à 9 h 30 JST (1 h 30 en hiver, 2 h 30 en été), donc avant 8 h ; fichier du 2 décembre 2026 mis en ligne à 8 h 30 JST. Taux calculés sur les prix de clôture de 15 h JST (prix de référence de la JSDA) | Public Data License 1.0 (compatible CC BY 4.0), sauf mention contraire : usage commercial permis, source citée (« Source : site du ministère des Finances du Japon (URL de la page), PDL1.0 »), modifications signalées. Selon la PDL, les données chiffrées ne sont pas protégées par le droit d'auteur. La mention « All Rights Reserved » du pied de page n'annule pas cette licence | — | Gratuit | vérifié le 2026-12-02 ; **collecteur `mof_jgb`** |
| Agence France Trésor, MEF italien, Tesoro Público | Adjudications, encours | P1 | C | Pages et communiqués | Selon calendrier | à vérifier | — | — | à vérifier |

### 3.2 Taux de change de référence

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| BCE : taux de référence de l'euro | EUR contre une trentaine de devises, dont USD, GBP, JPY, CHF | P1 | A | XML `https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml` (90 jours) ; jour seul `eurofxref-daily.xml` ; historique `eurofxref-hist.zip` ; API `EXR/D.USD.EUR.SP00.A` ; RSS par devise | Jours ouvrés, vers 16 h 00 ; concertation vers 14 h 10. Rien les jours de fermeture TARGET | Réutilisation libre, BCE citée. Publiés « à titre d'information » ; usage transactionnel déconseillé. robots.txt : délai de 5 secondes entre deux requêtes, respecté par le collecteur | Taux de la veille (`reference_rate`), pas un spot à 8 h | Gratuit | vérifié le 2026-12-02 ; **collecteur `ecb_fx`** |
| Federal Reserve : H.10 | Taux de midi à New York contre dollar | P1 | A probable | Page ; Data Download Program | Publication hebdomadaire de séries quotidiennes | à vérifier | Retard jusqu'à une semaine | Gratuit | à vérifier |
| ICE : Dollar index (DXY) | Indice et futures | P1 | D | Flux licencié | Quasi continu | Produit ICE | — | Payant | à vérifier |
| Spot FX horodaté à 8 h | EUR/USD, USD/JPY, GBP/USD | — | D | — | — | Aucune source officielle gratuite trouvée pour un spot à 8 h | — | Payant | à vérifier |

### 3.3 Indices actions et secteurs

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| STOXX (groupe Deutsche Börse) | Euro Stoxx 50, Stoxx 600, super-secteurs ICB, DAX | P1 | D | — | Selon indice | Conditions d'utilisation de stoxx.com, et conditions DAX distinctes à la même numérotation (mises à jour le 7 juillet 2026). Sauf licence : consultation à l'écran seulement, pour information et référence internes, sans usage commercial, données publiques comprises. Téléchargement, enregistrement, impression, copie et redistribution interdits. Robots, scrapers, bots et navigateurs headless interdits sans autorisation écrite, quel que soit le but (clause 3.5). Toute utilisation des données avec un système d'IA interdite, y compris leur saisie dans un chatbot ou un outil d'IA générative (clause 3.6). Portée : données obtenues sur le site STOXX ou par son intermédiaire. Un niveau lu sur un site tiers relève des conditions de ce tiers (et de sa licence STOXX, à vérifier) | — | Licence | vérifié le 2026-12-02 |
| S&P Dow Jones Indices | S&P 500, Dow Jones, 11 secteurs GICS | P1 | D | Licence ; temps réel via CME Group | — | Conditions du site non lues (accès refusé au robot) | — | Licence | à vérifier |
| FRED : `SP500`, `DJIA` | Clôtures quotidiennes S&P 500 et Dow Jones | P2 (republication) | B | API FRED (clé) | Heure de mise à jour à vérifier | Accord FRED-S&P DJI : 10 ans d'historique quotidien seulement. Reproduction interdite sans accord écrit de S&P DJI. Catégorie FRED « Pre-Approval Required » | Conditions de l'API FRED : voir 3.8 (archivage interdit). Limite de débit FRED non publiée sur les pages lues | Gratuit avec clé | vérifié le 2026-12-02 (notes de séries) |
| Nasdaq | Nasdaq 100 | P1 | D | — | — | Site nasdaq.com (conditions mises à jour le 11 mai 2026) : licence personnelle et non commerciale (clause 6). Toute capture de données ou de contenu interdite, automatique ou manuelle (clause 2). Usage du contenu pour entraîner ou développer un système d'IA interdit sans autorisation écrite (clause 7) | — | Licence | vérifié le 2026-12-02 |
| Euronext | CAC 40, SBF 120 | P1 | D | — | — | Données d'indices fournies à titre informatif. Tout usage commercial (redistribution, reproduction, intégration dans un produit ou un service) exige une licence Euronext. Conditions du site (mises à jour le 29 avril 2021, applicables à live.euronext.com) : licence personnelle et non commerciale ; pas de transmission du contenu à d'autres personnes de l'organisation. Robots, spiders, agents et autres outils automatisés strictement interdits sans autorisation écrite préalable. Extraction systématique pour constituer une base de données interdite sans autorisation | — | Licence | vérifié le 2026-12-02 |
| FTSE Russell (LSEG) | Russell 2000, FTSE 100, FTSE MIB | P1 | D probable | — | — | à vérifier | — | — | à vérifier |
| Nikkei Inc. | Nikkei 225 | P1 | D | — | — | Au-delà de l'usage personnel ou de la citation : licence. Usage par une machine : licence | — | Licence | vérifié le 2026-12-02 |
| Hang Seng Indexes | Hang Seng | P1 | D | — | — | Site de HSIL : reproduction, stockage dans un système de recherche, diffusion ou réutilisation à des fins commerciales ou publiques interdits sans accord écrit préalable. Données reçues via HKEX : usage interne seulement pour les distributeurs et utilisateurs finaux sous licence HKEX ; toute rediffusion exige une licence de HSIL (note d'orientation HKEX, version 2023-04) | — | Licence | vérifié le 2026-12-02 |
| CSI, KRX, SIX, BME | CSI 300, Kospi, SMI, IBEX 35 | P1 | à vérifier | — | — | à vérifier | — | — | à vérifier |
| Alpha Vantage | Cours, FX, indicateurs | P3 | B | API (clé gratuite) | — | Droits sur les données d'indices à vérifier | 25 requêtes par jour en gratuit | Gratuit ; offres payantes | vérifié le 2026-12-02 (quota) |
| Twelve Data (offre Basic) | Actions US, FX, crypto | P3 | D pour notre usage | API (clé) | — | Offre gratuite non licenciée pour un usage commercial ; « usage interne sans affichage ». Un rapport affiche les données | 8 crédits par minute, 800 par jour | Gratuit | vérifié le 2026-12-02 |
| Stooq | Historiques multi-actifs | P3 | à vérifier | CSV non documenté | — | Conditions non lisibles par le robot | Limite journalière signalée par des tiers | Gratuit | à vérifier |

### 3.4 Volatilité

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| Cboe : historique du VIX | Clôtures quotidiennes depuis 1990 | P1 | C | CSV `https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv` | Mis à jour chaque jour ; heure à vérifier | Avertissements Cboe : reproduction, diffusion et stockage en base interdits sans accord écrit préalable | Colonnes à vérifier | Gratuit | vérifié le 2026-12-02 |
| FRED : `VIXCLS` | Clôture du VIX | P2 | B | API FRED (clé) | à vérifier | Note de la série : « Copyright, 2016, Chicago Board Options Exchange, Inc. Reprinted with permission ». Catégorie FRED « Copyrighted: Citation Required » : selon les conditions générales de FRED (section IV), usage commercial interne et rapports à des clients permis, avec citation de Cboe et de FRED. Les conditions de l'API exigent toutefois l'accord du propriétaire au-delà de l'usage personnel, et interdisent de stocker ou d'archiver le contenu FRED | Droits de reprise automatisée à confirmer avec Cboe | Gratuit avec clé | vérifié le 2026-12-02 ; reprise automatisée à confirmer |
| STOXX : VSTOXX (V2X) | Indice de volatilité Euro Stoxx 50 | P1 | D | — | Diffusion de 9 h 15 à 17 h 30 | Mêmes conditions STOXX qu'en 3.3 | — | Licence | vérifié le 2026-12-02 |
| ICE : MOVE | Volatilité implicite des Treasuries | P1 | D | — | — | Indice détenu par ICE ; conditions propres au MOVE à vérifier | — | Licence | à vérifier |

### 3.5 Crédit

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| FRED : ICE BofA US IG et HY OAS | Écarts de crédit (séries `BAMLC0A0CM` et `BAMLH0A0HYM2` ; codes `US IG OAS` et `US HY OAS` de la configuration) | P2 (origine ICE) | B | API FRED (clé) ; page web | Quotidien, J−1 au mieux | Copyright ICE Data Indices : reproduction interdite sans accord écrit. Valeurs fournies « pour usage interne », sans diffusion à des tiers. Catégorie FRED « Pre-Approval Required ». Depuis avril 2026, ces séries ne gardent que 3 ans d'historique | Conditions de l'API FRED : voir 3.8 (archivage interdit) | Gratuit avec clé | vérifié le 2026-12-02 (notes de séries) |
| FRED : ICE BofA Euro HY OAS | Écart de crédit HY euro (série `BAMLHE00EHYIOAS`, clôture quotidienne, en %) | P2 | B | API FRED (clé) | Quotidien, J−1 au mieux | Mêmes conditions ICE ; 3 ans d'historique depuis avril 2026 | Conditions de l'API FRED : voir 3.8 | Gratuit avec clé | vérifié le 2026-12-02 |
| S&P Global : iTraxx, CDX | Indices de CDS | P1 | D | — | — | Indices propriétaires | — | Licence | à vérifier |
| DTCC : diffusion publique des swaps | Transactions déclarées sur indices CDS | P2 | à vérifier | à vérifier | — | Conditions de collecte automatique à vérifier. Une « médiane » est un calcul de tiers | — | Gratuit | à vérifier |

### 3.6 Matières premières

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| CME Group (NYMEX, COMEX, CBOT) | WTI, Henry Hub, or, argent, cuivre, blé : settlements | P1 | C (manuel) ; D pour la collecte | — | — | Données du site : usage personnel et non commercial, dans la forme présentée. Copie en masse et récupération automatisée interdites ; blocages techniques depuis janvier 2024. Tout usage par IA ou apprentissage automatique interdit | — | Licence | vérifié le 2026-12-02 |
| ICE Futures Europe | Brent : settlement | P1 | D | ICE Report Center : rapports de fin de journée (settlements, volumes, positions ouvertes) consultables sur le web après un accord click-through ; fichiers CSV sur abonnement | Fenêtre de settlement de 19 h 28, heure de Londres (registre) | Accord du Report Center : usage limité aux activités propres de l'utilisateur ; aucune communication à un tiers sans accord écrit d'ICE Data Services ; prix qualifiés de non officiels. Conditions du site ICE : robots et extraction systématique interdits | Aucun accès gratuit utilisable par un collecteur ni diffusable dans le rapport | Web gratuit ; CSV : abonnement annuel payant | vérifié le 2026-12-02 |
| ICE Endex | TTF (€/MWh) : settlement | P1 | D | ICE Report Center, comme ICE Futures Europe | Settlement vers 17 h 15 ; séance de 8 h à 18 h | Mêmes conditions qu'ICE Futures Europe | Idem | Idem | vérifié le 2026-12-02 |
| LME | Cuivre, aluminium : prix officiels | P1 | D | Rapports gratuits (jeu limité, différé au lendemain) après inscription sur LME.com | — | Distribution, interne ou externe, ou affichage sur un site public : licence de distribution. Distribution différée au lendemain : frais uniques de 4 000 $, sans frais par abonné. Flux XML J+1 : 2 740 $ par an (barème LME du 27 octobre 2026 et page du flux ; la FAQ LME indique encore 2 490 $) | — | Payant | vérifié le 2026-12-02 |
| LBMA et IBA | Or, argent : prix de référence | P1 | D | — | Site LBMA : prix publiés avec un différé jusqu'à minuit (heure de Londres) le jour de l'enchère | Licence IBA exigée pour obtenir, utiliser ou redistribuer les prix, en temps réel ou historiques, notamment pour la valorisation et la fixation de prix. Tableaux historiques transférés vers le portail MyLBMA à partir de la semaine du 24 novembre 2025 ; accès réservé aux titulaires d'une licence IBA ou à un usage non commercial ou pédagogique déclaré | — | Licence | vérifié le 2026-12-02 |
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
| INSEE | Prix, activité, emploi | P1 | à vérifier | API à vérifier | Selon calendrier | à vérifier | — | — | à vérifier |
| ISM, S&P Global (PMI) | Titres des enquêtes | P1 pour le titre | C | Communiqués | Selon calendrier | Détail des PMI payant ; conditions de reprise à vérifier | — | — | à vérifier |

### 3.9 Banques centrales et publications officielles

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| Federal Reserve : flux RSS | Communiqués (tous, politique monétaire), discours, H.15 | P1 | A | `https://www.federalreserve.gov/feeds/press_all.xml`, `press_monetary.xml`, `speeches.xml` | Au fil des publications | Domaine public sauf mention contraire, copie et diffusion sans autorisation, Conseil cité comme source | — | Gratuit | vérifié le 2026-12-02 ; **collecteurs `fed_press` et `fed_monetary`** (titres, heures, liens) |
| BCE : flux RSS | Communiqués, discours, communiqués statistiques, taux de référence par devise | P1 | A | `https://www.ecb.europa.eu/rss/press.html`, `/rss/statpress.html`, `/rss/fxref-usd.html` | Au fil des publications ; un titre peut porter une heure légèrement postérieure à celle du flux | Réutilisation libre, BCE citée. Exception : reproduction des documents signés par leurs auteurs | Pas de flux dédié aux décisions : elles passent par le flux des communiqués | Gratuit | vérifié le 2026-12-02 ; **collecteur `ecb_press`** (titres, heures, liens) |
| Bank of England, Bank of Japan | Communiqués, décisions | P1 | à vérifier | Flux à vérifier | — | à vérifier | — | Gratuit | à vérifier |
| CFTC : Commitments of Traders | Positions au mardi | P1 | A | Fichiers texte délimités ; environnement PRE (CSV, XML) | Vendredi 15 h 30 ET (21 h 30) | à vérifier | Jetons d'API non délivrés à ce jour ; valeur faible pour un rapport quotidien | Gratuit | vérifié le 2026-12-02 (heure, format) ; conditions à vérifier |

### 3.10 Actualité et dépôts des sociétés

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| SEC EDGAR | 8-K, 10-Q, 10-K, données XBRL | P1 | A | JSON sur `data.sec.gov` (dépôts, XBRL) ; archives EDGAR | Au fil des dépôts ; heure d'acceptation dans le dépôt | Accès équitable : en-tête User-Agent avec le nom de l'organisation et un contact. Robots qui parcourent le site interdits | 10 requêtes par seconde au plus | Gratuit | vérifié le 2026-12-02 |
| Sites de relations investisseurs | Communiqués de résultats, annonces | P1 | C | Pages ; flux RSS selon l'émetteur | Selon l'émetteur | Conditions propres à chaque émetteur | — | Gratuit | à vérifier par émetteur |
| Presse (Reuters, AP, FT, Bloomberg) | Articles datés | P2 | C ou D | — | Continu | Abonnements et conditions des éditeurs | — | Variable | à vérifier |

### 3.11 Consensus et probabilités implicites

| Source | Données | Priorité | Classe | API / format | Fréquence et heure (Paris) | Licence et conditions | Limites | Coût | Statut |
|---|---|---|---|---|---|---|---|---|---|
| CME FedWatch (page) | Probabilités implicites FOMC | P2/P3 | C (manuel seulement) | Page web | Continu | Conditions CME : usage personnel et non commercial ; récupération automatisée interdite ; usage par IA ou apprentissage automatique interdit | — | Gratuit | vérifié le 2026-12-02 |
| CME FedWatch API | Mêmes probabilités | P2 | D | API (identifiant OAuth habilité par CME) | Fin de journée ou temps réel | Licence CME | — | À partir de 25 $ par mois (palier fin de journée) | vérifié le 2026-12-02 |
| Article de presse daté (sondage d'agence) | Consensus d'une statistique | P2 | C (manuel) | — | Avant la publication | Droits de l'éditeur | Règle du registre §4 bis | Variable | à vérifier par article |
| Calendriers d'agrégateurs (Investing.com, Trading Economics, Forex Factory) | Consensus affichés | P3 | C ou D | — | — | Investing.com : usage, stockage et reproduction interdits sans accord écrit. Trading Economics : API payante (à vérifier). Forex Factory : à vérifier | — | — | partiellement vérifié |
| Courbes OIS (BCE, BoE, BoJ) | Probabilités implicites | — | D | Terminal | — | Données de marché sous licence | — | Payant | à vérifier |

## 4. Sources citées par la newsletter de référence

Règle : une source n'entre jamais au registre ni dans un collecteur parce que la newsletter de référence la cite. Elle y entre si elle passe les conditions de la section 1.

« Seulement en mode manuel » : lecture à l'écran par la voie actuelle, si les conditions du site la permettent ; aucun collecteur.

| Source citée | Verdict | Raison |
|---|---|---|
| Yahoo Finance | Seulement en mode manuel | Les conditions générales de Yahoo interdisent la collecte de données par des moyens automatisés (robots, scrapers…), quelle qu'en soit la finalité, sans autorisation expresse préalable. Elles interdisent aussi l'usage commercial, sauf mention contraire. Les conditions de l'API développeur Yahoo ne contiennent pas cette clause. La bibliothèque yfinance n'est pas officielle : Yahoo ne l'a ni produite ni approuvée. Recoupement P3 à l'écran, au mieux. |
| TradingView | Ne pas intégrer | Données et contenus licenciés pour l'affichage seulement, à des fins personnelles ou internes ; tout usage « non-display » (traitement automatisé) est interdit. Collecte automatisée (robots, scrapers, points d'accès internes ou non documentés) interdite sans accord écrit préalable de TradingView. Seules exceptions : les moteurs de recherche publics et les API officielles de TradingView. Seule source de la newsletter pour les taux : à remplacer par les émetteurs (3.1). |
| Investing.com | Ne pas intégrer | Usage, stockage et reproduction interdits sans accord écrit. Les données sont déclarées ni forcément en temps réel ni exactes. Le registre devra être revu sur ce point. |
| irates.today | Ne pas intégrer | Provenance et méthode inconnues ; conditions non vérifiées. |
| DTCC (diffusion publique) | Seulement en mode manuel | Données publiques, mais conditions de collecte à vérifier. La médiane est un calcul de tiers. |
| ICE BofA via FRED | Ne pas intégrer sans accord écrit | Classe B. Séries « Pre-Approval Required » : usage personnel ou éducatif non commercial, sauf accord écrit d'ICE. L'API FRED interdit l'archivage, que le pipeline impose (3.8). |
| FRED (taux réels, points morts) | Ne pas intégrer pour ces séries | Le producteur est accessible en classe A : courbe réelle du Trésor (3.1). |
| Trading Economics | Ne pas intégrer | Le consensus peut être une prévision maison. API payante (à vérifier). |
| Forex Factory | Ne pas intégrer | Origine du consensus inconnue. |
| Reuters, Bloomberg (presse) | Seulement en mode manuel | Article daté et attribué ; collecte selon abonnement et conditions. |
| Bloomberg (fonction de terminal) | Ne pas intégrer | Terminal payant, non reproductible. |
| Semafor et presse gratuite | Seulement en mode manuel | Article daté, origine déclarée. |
| Circana | Ne pas intégrer | Panel privé payant. Citable seulement à travers un article daté. |
| WSTS | Seulement en mode manuel | Communiqué gratuit, P1 pour sa propre prévision ; publication rare. |
| Fitch Ratings | Seulement en mode manuel | Communiqué citable ; recherche payante. |
| SEC EDGAR | Intégrer | Classe A, conditions claires (3.10). |
| Recherche de courtiers et de banques | Ne pas intégrer | Recherche réservée aux clients. Les changements de recommandation sont exclus par la garde anti-recommandation. |
| Banque de Corée | Seulement en mode manuel | Source officielle gratuite ; format et conditions à vérifier. |
| Marchés de paris | Ne pas intégrer | Plateformes hors marchés financiers régulés. |

## 5. Points durs

Règle commune : une donnée absente reste vide. Le rapport ne la remplace jamais par une valeur antérieure, une estimation ou une autre série. La ligne reste visible avec la mention « non collecté » et un motif court.

**Couverture sans licence de données de marché.** Avec les seules sources autorisées et gratuites, une édition automatique couvre, dans le tableau de marché (le noyau de douze instruments) :
- UST 2 ans et 10 ans (flux XML du Trésor US) ;
- Bund 2 ans et 10 ans (API de la Bundesbank) ;
- EUR/USD, au taux de référence BCE de la veille (`data_type` `reference_rate`), pas un spot à 8 h.

Ces trois collecteurs sont écrits (partie 7). S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI sont « non collecté » tant que l'utilisateur n'a pas pris de licence de données de marché, avec droits de stockage, d'affichage et d'usage par une IA. Conséquences :
- la décision sur cette licence est une porte explicite avant la phase 5 ;
- sans licence, toute édition automatique est dégradée par construction ;
- les règles de régime et les co-mouvements qui ont besoin de ces instruments sont « indéterminé » ;
- critère de réussite : la production continue avec les données des sources autorisées ; une donnée manquante est affichée comme manquante, jamais remplacée.

1. **Niveaux d'indices actions sans flux payant.**
   - Constat : aucun administrateur ne fournit gratuitement une clôture réutilisable par un programme. STOXX interdit, pour les données obtenues sur son site, les robots et tout usage avec un système d'IA. Euronext interdit les outils automatisés. Nasdaq interdit toute capture, même manuelle. Nikkei et Hang Seng limitent l'usage au cadre personnel ou interne. Les agrégateurs l'interdisent aussi.
   - Options : (a) licence d'un fournisseur de données de fin de journée, avec droits de stockage, d'affichage et d'usage par une IA (offres et prix à vérifier) ; (b) FRED pour le S&P 500 et le Dow Jones seulement, avec l'accord écrit de S&P DJI et de la Fed de Saint-Louis (séries « Pre-Approval Required », archivage interdit par l'API) ; (c) accès courtier, interdit aujourd'hui par le registre sans nouvelle autorisation explicite.
   - Rapport : « Indice non collecté : données sous licence ». Aucune variation, aucun YTD, aucun écart au plus haut.
   - Alerte sur la voie actuelle : la clause 3.6 des conditions STOXX vise la voie actuelle si l'assistant, qui est un système d'IA, lit les pages de stoxx.com (Euro Stoxx 50, DAX). Pour un niveau lu sur un site tiers, les conditions STOXX ne s'appliquent pas directement : ce sont celles du tiers qui comptent. De même, nasdaq.com interdit toute capture de données, même manuelle, et live.euronext.com interdit les robots et agents automatisés sans autorisation écrite. La voie actuelle est concernée si l'assistant lit ces sites. L'utilisateur doit revoir cette pratique.
2. **Secteurs Stoxx 600 et GICS du S&P 500.**
   - Constat : classe D chez STOXX et chez S&P DJI. Les cours d'ETF sectoriels sont aussi des données de place sous licence.
   - Option : licence. Sinon, la partie rotation n'est pas calculée.
   - Rapport : « Rotation sectorielle non mesurée : indices sectoriels sous licence ». Le texte ne décrit aucun classement.
3. **iTraxx et CDX.**
   - Constat : indices propriétaires. Les données publiques de la DTCC sont brutes et leurs conditions restent à vérifier.
   - Options : ICE BofA OAS via FRED, en signal de crédit cash daté J−1 : lecture à l'écran seulement (usage personnel non commercial) ; collecte seulement avec l'accord écrit d'ICE et de la Fed de Saint-Louis. DTCC en mode manuel, avec la date d'observation.
   - Rapport : « CDS indiciels non suivis ». Si l'OAS est affiché, sa date d'observation figure à côté de la valeur.
4. **MOVE et VSTOXX.**
   - Constat : indices ICE et STOXX sous licence.
   - Option : une volatilité réalisée calculée sur les rendements du Trésor est possible, mais c'est une autre mesure. Elle porte le libellé « volatilité réalisée calculée », jamais « MOVE ».
   - Rapport : « MOVE non disponible : indice ICE sous licence » ; idem pour le VSTOXX.
5. **VIX.**
   - Constat : le fichier Cboe est ouvert, mais Cboe interdit son stockage en base sans accord écrit.
   - Options : accord écrit de Cboe ; série `VIXCLS` de FRED (« Citation Required »), mais l'API FRED interdit l'archivage et exige l'accord du propriétaire au-delà de l'usage personnel ; sinon mode manuel.
   - Rapport : « non collecté » tant qu'aucune de ces options n'est retenue.
6. **Asie en séance à 8 h, heure de Paris.**
   - Constat : selon la place et la saison, la séance du jour peut être close ou encore ouverte (voir le registre). Aucune source gratuite et réutilisable n'existe pour l'intraday, ni pour la clôture.
   - Option : licence.
   - Rapport : « Asie non collectée ». Avec une licence : statut « clôture » ou « intraday », heure du relevé et date de séance locale.
7. **Matières premières et change au comptant.**
   - Constat : Brent, WTI et or font partie du noyau, mais CME, ICE et LBMA sont sous licence. Le Report Center d'ICE n'offre aucun accès gratuit utilisable par un collecteur. Le seul change officiel gratuit est le taux de référence BCE de la veille.
   - Options : licence pour les settlements et pour un spot à 8 h. EUR/USD affiché comme « taux de référence BCE du jj/mm, vers 16 h » (`reference_rate`). Les spots EIA sont une autre série (prix spot publié avec retard, origine à vérifier) : ils ne remplacent jamais le Brent ni le WTI du tableau.
   - Rapport : « non collecté » pour un prix sans source autorisée.
   - Alerte sur la voie actuelle : les conditions de CME interdisent tout usage des données par une IA. La voie actuelle est concernée si l'assistant lit cmegroup.com.
8. **Consensus.**
   - Constat : aucune source gratuite n'autorise la collecte automatique.
   - Options : article de presse daté, en mode manuel (registre §4 bis) ; licence d'un fournisseur de consensus (à vérifier).
   - Rapport : champ `consensus` vide, aucune surprise calculée, mention « consensus non collecté ».
9. **Probabilités implicites des banques centrales.**
   - Constat : la page FedWatch ne se lit qu'à la main. L'API est payante. Les courbes OIS sont en classe D.
   - Rapport : « probabilités implicites non collectées ». Le code ne les recalcule jamais sans données de futures sous licence.
10. **Taux français, italiens et espagnols.**
    - Constat : Banco de España : API sans clé et réutilisation libre vérifiées ; code de la série 10 ans à trouver. Banca d'Italia : export sans authentification, mais reproduction dans un autre système d'information interdite sans autorisation écrite. Banque de France : API Webstat avec clé ; une série dont la source n'est pas la seule Banque de France suit les conditions de sa source. Les TEC sont administrés par Euronext Paris.
    - Rapport : « non collecté » jusqu'à confirmation d'une source P1 utilisable pour chaque pays. Les écarts OAT-Bund et BTP-Bund ne sont pas calculés.

## 6. Recommandation pour la phase 2

**Premiers collecteurs, classe A.** Les trois premiers couvrent la part du tableau de marché accessible sans licence (section 5). Les suivants sont classés par rapport valeur/effort. Un collecteur n'est écrit qu'une fois ses préalables levés, c'est-à-dire quand les quatre conditions de la section 1 sont réunies. Les enrichissements de la phase 4 sont classés dans une liste numérotée unique : [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), phase 4.

| Ordre | Collecteur | Apport | Préalable |
|---|---|---|---|
| 1 | Trésor US : fichiers XML, courbe nominale (courbe réelle : aucun instrument configuré) | UST 2 et 10 ans (noyau) ; 30 ans ; pentes | Levé le 2026-12-02 : `ust_par_yield` |
| 2 | BCE : taux de référence (XML, 90 jours) | EUR/USD (noyau), taux de la veille (`reference_rate`). EUR/GBP, EUR/JPY et EUR/CHF : une ligne de configuration, quand l'univers les connaît | Aucun : `ecb_fx` |
| 3 | Bundesbank : API SDMX | Bund 2 et 10 ans (noyau) ; 30 ans ; pente allemande | Levé le 2026-12-02 : `bundesbank` |
| 4 | Bank of England : courbes estimées (ZIP), la base statistique restant hors collecte | Gilts 2, 10 et 30 ans, zéro-coupon | Levé le 2026-12-02 pour un usage personnel non commercial : `boe_gilts` |
| 5 | Ministère des Finances japonais : CSV JGB | JGB 2, 10 et 30 ans, disponibles avant 8 h | Levé le 2026-12-02 : `mof_jgb` |
| 6 | Flux officiels : Fed et BCE (RSS) ; calendrier Eurostat (iCalendar) | Communiqués datés ; agenda des euro-indicateurs (dates) | Levé le 2026-12-02 : `fed_press`, `fed_monetary`, `ecb_press`, `eurostat_calendar` |
| 7 | Eurostat (API) et BLS (API v1) | Réalisés de l'IPCH, du chômage, du PIB, de la production et des ventes de la zone euro | Eurostat levé le 2026-12-02 : `eurostat`. BLS : pas de collecteur (robots.txt, date de publication inconnue) |
| 8 | SEC EDGAR (`data.sec.gov`) | Dépôts 8-K des sociétés suivies | User-Agent qui identifie le projet, avec le contact lu dans une variable d'environnement ; 10 requêtes par seconde au plus |
| 9 | BCE : courbes `YC` | Courbe AAA de la zone euro, en contexte | Vérifier que l'avertissement propre aux courbes (information du public, ni cotation ni conseil) et le robots.txt du portail de données (robots d'IA et agents génériques exclus) sont compatibles avec l'usage du rapport ; confirmer la date d'observation |
| 10 | CFTC COT | Positionnement hebdomadaire | Inscrire la source au registre ; vérifier les conditions de réutilisation |

**Classe B, si l'utilisateur crée les comptes.**
- FRED : OAS ICE BofA, S&P 500 et Dow Jones. Pas de collecteur sans accord écrit : l'API interdit l'archivage, que le magasin brut impose (3.8), et ces séries sont « Pre-Approval Required » (ICE, S&P DJI).
- EIA : stocks hebdomadaires de pétrole et de gaz.
- BLS v2, BEA, Census : tableau macro complet.
- Webstat (Banque de France) : OAT, si une série quotidienne P1, dont la seule source est la Banque de France, est confirmée.

**Règles pour chaque collecteur.**
- Il archive le document brut sous son empreinte SHA-256.
- Il enregistre la date d'observation, l'heure de publication si elle est connue, et l'heure de collecte.
- Il respecte les limites publiées.
- Il s'identifie par un User-Agent stable qui identifie le projet. Le contact demandé par la SEC vient d'une variable d'environnement, jamais de git.
- Il ne lit aucune page dont les conditions interdisent la collecte automatique.
- Les sources critiques, dont l'échec rend l'édition dégradée, seront déclarées dans la configuration (`[collect] critical_sources`, phase 2).

**Décisions de l'utilisateur.**
- Décider s'il faut une licence de données de marché (indices, secteurs, matières premières, change au comptant), avec droits de stockage, d'affichage et d'usage par une IA. C'est une porte explicite avant la phase 5 (section 5).
- FRED : décider s'il faut demander l'accord écrit de la Fed de Saint-Louis (archivage) et des détenteurs des séries « Pre-Approval Required » (ICE, S&P DJI). Sans ces accords, un compte FRED ne sert pas à la collecte.
- Créer une clé EIA.
- Créer une clé BLS v2, ou s'en tenir à la v1 sans clé.
- Créer un identifiant BEA.
- Créer une clé Census.
- Créer un compte Webstat et une clé API pour les OAT.
- Demander à la Banca d'Italia une autorisation écrite pour les BTP, ou renoncer à cette source.
- Choisir le contact déclaré dans le User-Agent SEC ; il sera stocké en variable d'environnement, hors git.
- Pour le VIX, choisir entre un accord écrit de Cboe et le mode manuel. FRED (`VIXCLS`) ne lève pas l'interdiction d'archiver.
- Bank of England, base statistique : le robots.txt exclut la page d'export que l'aide de la base propose pour un téléchargement automatique. Décider s'il faut demander confirmation à la Banque ; d'ici là, pas de collecteur.
- Bank of England, courbes estimées : usage personnel et non commercial seulement. Demander l'autorisation de la Banque avant toute rediffusion du rapport, ou désactiver `boe_gilts`.
- BLS : le robots.txt de `api.bls.gov` exclut tout, alors que les conditions de l'API permettent l'accès programmé. Décider s'il faut demander confirmation au BLS ; il manquera encore la date de publication, absente de l'API.
- Décider si la FedWatch API (à partir de 25 $ par mois) vaut son coût ; ses droits d'affichage et d'usage par une IA sont à vérifier.
- Revoir la voie actuelle pour les sites dont les conditions visent l'IA ou toute capture : stoxx.com (Euro Stoxx 50, DAX), nasdaq.com, live.euronext.com, cmegroup.com, et les sites limités à la consultation personnelle.
- SOURCES_REGISTRY.md : mis à jour le 2 décembre 2026 (verdicts de la section 4 ; inscription du ministère des Finances japonais, de la CFTC, des flux RSS de la Fed et de la BCE, et des fichiers lus par les collecteurs).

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
