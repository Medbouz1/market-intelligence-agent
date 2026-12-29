# Méthode éditoriale Market Intelligence (référence du 27 novembre)

Cette méthode dit comment une édition se prépare : pages ouvertes, heures vérifiées, causes attribuées, hypothèses séparées des faits. Elle reste la référence des deux voies.

- **Édition quotidienne** (`market-intelligence-run`) : le premier chapitre dit comment la chaîne applique chaque règle.
- **Édition manuelle** (ancienne voie) : la procédure étape par étape, plus bas, est celle de l'assistant qui remplit le snapshot.

## Comment la chaîne automatique garde cette méthode

| Règle | Dans l'édition quotidienne | Qui la garantit |
|---|---|---|
| Pages réellement ouvertes, adresses exactes | Les collecteurs archivent chaque document lu. La session rend, pour chaque fait, l'adresse, l'auteur et un extrait mot pour mot. Le journal liste les appels des collecteurs et les pages que la session déclare, échecs compris | le code cherche l'extrait dans le document archivé ; pour une page de la session, il ne détient que l'extrait |
| Ordre des sources | L'institution ou l'entreprise d'abord, puis une grande agence ou un quotidien en accès libre, puis un site spécialisé identifié. Jamais un forum ni un texte généré | consigne de recherche ; le code n'admet comme « officielle » qu'une liste d'hôtes |
| Heure d'arrêt et période | La commande ne part pas avant 8 h. Rien d'observé ou de publié après ne fonde une valeur ou un fait. La période commence à l'arrêt de l'édition précédente | code |
| Heures vérifiées | Observation, publication, lecture et arrêt sont écrits séparément. Une page sans date de publication ne fonde rien | code |
| Clôture, fixing, référence, cours du matin distingués | Type de donnée, échéance et retard sur chaque valeur. Un cours du matin est accompagné de la dernière séance achevée, quand elle est connue | code |
| Variation entre observations comparables | Même type, même échéance, sinon la variation est vide et la raison est écrite | code |
| Aucun trou comblé | Une valeur absente est affichée absente, avec sa cause. Une valeur trop ancienne n'est plus affichée | code |
| Origines indépendantes | Deux sites qui reprennent la même dépêche comptent pour une origine | code |
| Pas de chiffre tiré d'un résumé | Un document lu en résumé ne prouve rien | code |
| Faits, lectures attribuées, hypothèses séparés | Catégorie décidée par le code et affichée. Hypothèse au conditionnel, avec une explication de rechange | code |
| Aucune causalité sans source | Une cause a un auteur nommé, ou elle est au conditionnel. Un co-mouvement calculé n'est jamais une cause | code pour les formes connues, consigne pour le reste |
| Consensus, probabilités et heures jamais inventés | Consensus archivé avant la publication, ou lu sur une page datée avant elle. Probabilités seulement si un fait cité les donne | code |
| Trois risques, trois trajectoires, déclencheurs mesurables | Bloc refusé sinon, puis redemandé | code |
| Un chiffre, une seule place | Les niveaux et variations du jour sont réservés aux tableaux. Un chiffre cité dans un texte n'est repris dans aucun autre | code |
| Aucun conseil, aucun courtier, aucun ordre | Garde sur tous les textes ; portefeuille toujours « non accessible » | code |

**Ce qui change.**
- **Les prix.** Ils viennent de sources officielles (taux) et de Yahoo Finance (le reste), lus par des collecteurs, et non de pages d'administrateurs. Une valeur Yahoo porte la classe « agrégateur » et le statut « source unique ». Elle n'est pas recoupée avec une seconde page.
- **La session ne cherche aucun prix.** Elle cherche des causes, des déclarations et du contexte : 40 pages au plus.
- **Le calendrier** vient d'Eurostat et de Yahoo. L'heure d'un rendez-vous n'est « vérifiée » que si la source la donne.
- **Accès aux sources.** Seul un paiement exclut une source (décision du propriétaire, 2 décembre 2026). Il n'y a plus de liste de sites jamais ouverts.
- **La revue des anticipations échues** (§1 bis) fait partie de la recherche : la session propose une issue prouvée, le code la contrôle.

## Objet et périmètre de l'édition manuelle

L'agent travaille avec la recherche web et la navigation ordinaires de sa session. Il ne dépend d'aucune API de données payante, clé FRED, connecteur Reuters, compte tiers ou abonnement supplémentaire.

Dans cette voie, le code Python intervient **après la recherche** : il valide le snapshot, contrôle la provenance et les heures, calcule les expositions seulement si un relevé autorisé existe, puis génère le PDF A4, le texte et le JSON. Il ne remplace pas le navigateur.

**Compléments du schéma 0.3 (décembre 2026).** La méthode est complétée, aucune règle n'est retirée. Les étapes marquées « bis » ou « ter » sont nouvelles :
- provenance complète de chaque donnée (§2 bis) ;
- revue des anticipations échues (§1 bis) ;
- univers cross-asset étendu (§5 bis) ;
- consensus et surprises des statistiques (§6 bis) ;
- trois trajectoires par risque et probabilités disciplinées (§8 bis) ;
- secteurs et hypothèses de marché (§8 ter) ;
- rangement des sept sections dans les six parties du rapport (§10).

La méthode d'analyse est dans [METHODOLOGIE_ANALYSE.md](METHODOLOGIE_ANALYSE.md), et ce que le code contrôle, champ par champ, dans [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) §4.

## Règles non négociables

- Cutoff : 08:00, fuseau IANA Europe/Paris, ou heure explicitement demandée.
- Période : depuis le rapport précédent ; le lundi couvre le week-end.
- Ne jamais présenter une valeur différée comme temps réel.
- Distinguer clôture, fixing, référence, intraday, différé et indisponible.
- Pour chaque chiffre : instrument/série, valeur, unité/devise, variation et base de comparaison, observation, publication si connue, collecte, fuseau, statut et URL exacte.
- Priorité à la source primaire pour le chiffre qu'elle produit ; presse financière attribuée pour le contexte et les explications.
- Aucun paywall, captcha ni blocage contourné : lire une autre page publique, ou laisser la valeur indisponible.
- Deux sources ne sont comparables que si elles décrivent le même instrument, la même échéance, la même devise, la même unité et le même instant.
- Ne jamais combler un trou par le dernier chiffre connu sans l'indiquer.
- Séparer strictement fait observé, explication attribuée à une source et hypothèse conditionnelle.
- Ne jamais déduire une causalité d'une simple concomitance.
- Aucune connexion IBKR : ne pas ouvrir de session, appeler d'API ou utiliser un connecteur. Sans nouveau relevé manuel fourni pour l'édition, écrire « Portefeuille IBKR non accessible pour cette édition ».
- Aucun ordre, aucune instruction de trading.
- Deux sources de même origine ne sont pas indépendantes : une dépêche reprise par plusieurs sites reste une seule origine.
- Un chiffre lu dans un résumé produit par un outil n'est pas publiable tant qu'il n'a pas été relu dans le texte brut.
- Aucun consensus, aucune probabilité, aucune issue d'anticipation inventés : sans source ou sans base, le champ reste vide et le rapport le dit.
- Aucune recommandation d'achat ou de vente, sous aucune forme ; une opportunité est une hypothèse de marché étiquetée comme telle.
- Un chiffre, une seule place : chaque niveau et chaque variation de marché ne sont imprimés qu'une fois par support (tuiles de la partie 1 pour les 12 marchés, tableau étendu de la partie 3 pour l'univers étendu).

## Procédure de recherche, étape par étape

### 1. Fixer le cutoff et la fenêtre d'analyse

1. Relever la date et l'heure locale Europe/Paris.
2. Définir le cutoff du rapport et le début de période (date/heure du rapport précédent).
3. Pour chaque place, déterminer si la séance est fermée, ouverte ou pas encore commencée au cutoff.
4. Le lundi, intégrer les nouvelles publiées depuis la clôture du vendredi, y compris samedi et dimanche.
5. Ne pas comparer des marchés fermés à des marchés encore en séance comme s'ils étaient synchronisés.
6. Noter l'heure réelle de début de collecte (`edition.collection.started_at`) et le budget de pages (`budget_pages`, 60 par défaut).

### 1 bis. Revoir les anticipations échues

1. Lister les anticipations dont l'horizon est échu et non résolues : `market-intelligence-eval --date AAAA-MM-JJ` (registre local, sans réseau), ou à défaut la rubrique « Suivi des anticipations » du dernier rapport.
2. Pour chacune, rechercher les faits qui établissent l'issue, publiés avant le cutoff.
3. Écrire une entrée `resolutions` : `forecast_id` (`AAAA-MM-JJ:r<risque>:<scénario>`), `outcome` (`central`, `favorable`, `adverse`, `invalidated` ou `unresolved`), `resolved_at`, `evidence` et `source_ids`.
4. Sans preuve, l'issue est `unresolved`. Le code ne devine jamais une issue et refuse deux issues différentes pour le même risque d'une même édition.

### 1 ter. Partir des titres datés

Dans l'édition automatique, le code réunit avant la recherche des titres de presse datés : cinq fils ouverts, et une recherche par nom pour chaque valeur qui bouge ou qui entre dans les trading ideas. Ils arrivent dans le dossier (`pistes`), avec les communiqués officiels. Un titre est une piste, jamais une preuve : ouvrir la page, puis citer l'extrait. Les sites listés dans `sites_fermes` ont refusé toutes les dernières lectures : ne pas y perdre de temps.

### 2. Constituer le journal de recherche

Créer un journal daté. Chaque recherche et page réellement consultée doit y figurer avec :
- identifiant de source ;
- organisme, média ou fournisseur ;
- titre de page/article ;
- URL exacte consultée ;
- type : primaire, presse attribuée, agrégateur ou calendrier ;
- date/heure de publication ou mise à jour telle qu'affichée ;
- heure de consultation et fuseau ;
- faits extraits et instruments concernés ;
- limites : paywall, délai, page inaccessible, donnée indicative ou champ non horodaté.

Ne jamais ajouter une source qui n'a pas été ouverte ou réellement consultée.

Le gabarit `research_log.md` créé par `tools/new_research_workspace.py` suit ces colonnes et celles du schéma 0.3 (origine, précision de publication, mode de lecture, extrait, statut de collecte).

**Journal de collecte.** Les pages qui comptent, **échecs compris**, vont aussi dans `edition.collection.log` : URL, heure, statut (`ok`, `failed`, `paywall`, `not_found`, `stale`, `summary_only` ou `blocked`) et note. Un paywall est noté, jamais contourné. À la fin de la recherche, renseigner `ended_at`, `pages_opened` et `edition.produced_at` avec les heures réelles.

### 2 bis. Enregistrer la provenance de chaque donnée

Pour chaque source :
- `kind` : `official`, `press`, `aggregator`, `calendar` ou `estimate` ;
- `origin` : producteur du contenu (une dépêche Reuters lue sur un site relais a pour origine Reuters), ou un titre au format « Organisme - titre » ;
- `published_at` et `published_precision` (`exact`, `date` ou `unknown`) tels qu'affichés, jamais devinés ;
- `retrieved_at` : heure réelle de consultation ;
- `read_mode` : `verbatim`, `browser` ou `summary`.

Pour chaque observation de marché :
- `data_type` : clôture, settlement, fixing, taux de référence, rendement de courbe, rendement d'une obligation, spot, dernier cours d'un future, intraday ou estimation ;
- `contract.month` (AAAA-MM) pour un settlement ou un dernier cours de future ;
- `asof` et `asof_precision` (`exact`, `convention`, `date` ou `estimated`) : une heure déduite n'est jamais présentée comme exacte ;
- `collected_at`, `change_origin` (`published` ou `computed`), `changes` sur une semaine et un mois si une source les publie ;
- `verification` : statut, recoupements (`checks`) et écart documenté (`discrepancy`) ;
- `extract` : extrait court, mot pour mot, contenant le chiffre.

**Règle d'indépendance des origines.** Une donnée est `confirmed` si la source primaire est officielle, ou si au moins deux origines indépendantes concordent dans la tolérance de la configuration. Les sources lues en résumé et les estimations ne comptent pas comme preuves. En cas de contradiction, la valeur primaire est affichée avec l'écart documenté ; aucune moyenne, aucun choix arbitraire.

Le niveau de confiance (élevée, moyenne, faible), la classe de donnée et la simultanéité des observations sont calculés par le code.

### 3. Rechercher les marchés et indices

Relever au minimum :
- S&P 500 ;
- Nasdaq 100 ;
- CAC 40 ;
- EURO STOXX 50.

Méthode :
1. Rechercher la dernière clôture officielle ou le dernier niveau disponible sur le site de l'administrateur ou de la place.
2. Recouper avec une page de marché accessible (par exemple Yahoo Finance, Investing.com ou Boursorama) et/ou un article Reuters si celui-ci cite explicitement le mouvement.
3. Contrôler ticker exact, devise, variante de l'indice, date de séance, heure, statut clôture/intraday et éventuel retard.
4. Calculer la variation uniquement à partir de deux observations comparables et vérifiées. Sinon reprendre la variation publiée avec attribution ou indiquer « non vérifiée ».
5. À 08:00 Paris, ne pas inventer une clôture américaine qui n'a pas encore eu lieu depuis le dernier rapport.

Requêtes web utiles (adapter la date et ne pas recopier les valeurs sans ouvrir les pages) :
- « S&P 500 latest close [date] »
- « Nasdaq 100 index latest close [date] »
- « CAC 40 clôture [date] »
- « EURO STOXX 50 close [date] »

### 4. Rechercher les taux souverains

Relever :
- Treasury américain 2 ans et 10 ans ;
- Bund allemand 2 ans et 10 ans.

Méthode :
1. Utiliser le Trésor américain pour sa courbe publiée et la Bundesbank / source officielle allemande pour les taux allemands.
2. Recouper avec Reuters ou une source financière accessible qui explique les mouvements.
3. Distinguer rendement de courbe quotidienne, rendement secondaire intraday et rendement d'une obligation précise.
4. Afficher les variations en points de base, avec date de comparaison.
5. Ne pas attribuer un mouvement à une décision de banque centrale sans publication ou commentaire source à l'appui.

### 5. Rechercher EUR/USD, or et pétrole

- EUR/USD : distinguer fixing de référence BCE et cours spot/intraday provenant d'une page de marché ; ne pas appeler le fixing « temps réel ».
- Or : préciser USD/once troy et distinguer fixing LBMA, spot indicatif et future.
- Brent et WTI : préciser USD/baril, spot ou future, contrat/échéance si future, et settlement vs dernier cours.

Recouper chaque valeur auprès d'une source publique pertinente et d'une seconde source accessible. En cas de divergence, afficher les deux statuts/horaires et ne pas faire de moyenne.

### 5 bis. Rechercher l'univers étendu (cross-asset)

Dans la limite du budget de pages, relever les instruments facultatifs de la configuration (`markets_ext`) :
- actions : Dow Jones, Russell 2000, DAX, Nikkei 225, Hang Seng, CSI 300, Kospi ;
- taux : Treasury 30 ans ;
- devises : DXY, USD/JPY, GBP/USD ;
- matières premières : argent, gaz naturel Henry Hub, cuivre ;
- volatilité : VIX ;
- crédit : écarts IG et HY US.

Mêmes règles de provenance que pour les 12 marchés. Chercher d'abord l'administrateur ou la place (registre des sources, §1 à §3). Un instrument non trouvé reste absent ou `unavailable` : le rapport l'indique « non collecté ». Les écarts de taux (pentes 2-10 ans et 10-30 ans, écarts US-Allemagne), le régime de marché et les co-mouvements sont calculés par le code à partir des valeurs relevées : ne pas les saisir.

### 6. Rechercher les nouvelles macroéconomiques et financières

Rechercher les publications intervenues depuis le précédent rapport :
- banques centrales (Fed, BCE, BoE, BoJ) ;
- statistiques officielles (BLS, BEA, Eurostat, INSEE, ONS, instituts nationaux) ;
- annonces budgétaires, politiques économiques, géopolitiques et commerciales ayant un impact démontrable ;
- publications et résultats des entreprises majeures, surtout celles qui influencent les indices et les thèmes du portefeuille lorsqu'un portefeuille récent est fourni.

Ordre de vérification :
1. calendrier officiel pour confirmer qu'une publication était prévue ;
2. communiqué/statistique original pour le chiffre publié ;
3. presse financière (Reuters en priorité lorsqu'une page accessible est disponible, puis autres médias financiers réputés) pour le contexte, les citations et les réactions ;
4. page investisseur ou dépôt réglementaire de l'entreprise pour les résultats.

Pour chaque statistique, distinguer période mesurée, date/heure de publication, valeur, consensus uniquement s'il est explicitement sourcé, révision et comparaison. Ne jamais fabriquer le consensus.

### 6 bis. Consensus et surprises

Chaque statistique importante entre dans le bloc `releases` :
1. Relever le consensus **avant** de lire le chiffre publié, sur une source datée antérieure à la publication : calendrier économique de presse ou sondage d'agence cité (voir le registre des sources, « Sources de consensus »). Noter sa valeur, sa source, sa date et sa fourchette si elle est publiée.
2. Relever le chiffre réalisé sur le communiqué officiel, la valeur précédente et la valeur précédente révisée.
3. Le code calcule séparément la surprise (réalisé − consensus) et la variation sur la période (réalisé − précédent révisé, sinon précédent). Une amélioration par rapport au mois précédent n'est pas une surprise : seul compte l'écart à ce que le marché attendait.
4. Décrire, avec leurs sources : pourquoi la statistique compte, ce qu'une valeur plus haute signifie, ce que le marché intégrait, la réaction observée dans une fenêtre horaire précise, et la lecture (attribuée ou hypothèse).
5. Pour les publications à venir : date et heure publiées, consensus s'il existe, aucune valeur réalisée, aucune réaction ; une lecture seulement au conditionnel.

Sans consensus publié et consulté, le champ reste vide : pas de surprise calculée.

### 7. Expliquer les mouvements sans inventer de causalité

Pour chaque mouvement important :
1. énoncer le fait quantifié ;
2. identifier la nouvelle ou le facteur cité par une source ;
3. attribuer explicitement l'explication (« Reuters rapporte que… », « la banque centrale indique que… ») ;
4. expliquer le mécanisme économique seulement s'il est cohérent et étayé ;
5. isoler les hypothèses dans une phrase conditionnelle ;
6. signaler les autres facteurs possibles et les limites de l'explication.

Ne pas écrire « le marché baisse à cause de X » si la source ne l'établit pas. Préférer « le mouvement intervient après X ; Reuters cite également Y ; le lien causal n'est pas établi ».

Les lectures cross-asset (`cross_asset.readings`) suivent trois natures :
- **corrélation** : constat de mouvements observés ensemble, sourcé ou calculé par le code (co-mouvement de la configuration), sans formulation causale ;
- **attribution** : explication d'une source citée ;
- **hypothèse** : au conditionnel, avec des explications alternatives obligatoires (flux de fin de mois, géopolitique, facteur propre à une zone…).

### 8. Établir les risques et les événements à surveiller

Choisir exactement trois risques majeurs, classés par importance. Pour chacun :
- déclencheur observable ;
- scénario central ;
- scénario favorable ;
- scénario défavorable ;
- actifs/secteurs potentiellement sensibles ;
- condition qui invaliderait le scénario.

Lister exactement trois événements prioritaires à venir. Vérifier date, heure locale de l'événement, fuseau d'origine, organisme et lien du calendrier officiel. Si l'heure n'est pas publiée, l'écrire explicitement ; ne pas l'inférer.

### 8 bis. Trois trajectoires et probabilités

Chaque risque reçoit un bloc `scenarios` à trois trajectoires mutuellement exclusives : `central`, `favorable` et `adverse`. Chacune contient l'hypothèse, les catalyseurs, au moins un déclencheur mesurable (indicateur et condition), un horizon daté (`horizon_end`, pas avant le jour de l'édition), les actifs concernés, les impacts, les indicateurs de confirmation et une invalidation mesurable.

Probabilités :
1. seulement sur une base raisonnable et citée : probabilités implicites de marché, fréquences historiques relevées par une source, raisonnement explicite à partir de déclencheurs observables ;
2. toutes ou aucune, entières, de somme exactement 100, multiples de 5 de préférence, chacune justifiée par au moins 20 caractères qui nomment la base ;
3. sans base, aucune probabilité : le rapport l'écrit.

Chaque scénario d'une édition réelle est enregistré dans le registre local (`ledger/`, hors git), puis résolu à échéance (§1 bis).

### 8 ter. Secteurs et hypothèses de marché

Pour chaque secteur d'intérêt de la configuration (technologie, semi-conducteurs, intelligence artificielle, banques et services financiers, énergie, industrie, défense, santé, consommation, télécommunications) qui a une actualité sourcée :
- catalyseurs et risques ;
- performance relative et flux, s'ils sont publiés et sourcés ;
- sociétés les plus exposées ;
- nature du mouvement : structurel, conjoncturel ou indéterminé, avec sa justification.

Puis, au choix explicite :
- « aucune » configuration intéressante, avec un constat écrit (`opportunities.status = "none"`) ;
- ou des hypothèses de marché : actif, instrument, thèse, mouvement attendu (hausse ou baisse), niveau de référence (la valeur observée de l'instrument), conditions, risques, invalidation, horizon et sources.

Pas d'opportunité artificielle. Une hypothèse de marché n'est jamais une recommandation.

### 9. Traiter le portefeuille

Par défaut, le compte IBKR n'est pas accessible. Ne pas essayer de s'y connecter. Écrire exactement :
« Portefeuille IBKR non accessible pour cette édition ».

Ne pas réutiliser des captures ou positions anciennes comme si elles étaient actuelles. Si l'utilisateur fournit volontairement un nouvel instantané daté, analyser uniquement ce document :
- positions, quantités, valeur de marché et devise ;
- NAV et cash ;
- poids sur NAV si les devises sont rapprochées ;
- P&L uniquement si les prix de revient et conventions sont fournis ;
- risques de concentration, devises, taux, actions, secteurs et matières premières ;
- cohérence NAV = positions + cash + autres actifs/passifs identifiés.

Si les informations sont insuffisantes, décrire les sensibilités théoriques et signaler les limites. Ne jamais inventer des pondérations ou des performances.

En 0.3, un relevé plus ancien que `[portfolio] max_age_days` (5 jours par défaut) est refusé. Les montants en devises différentes ne sont convertis qu'avec des taux sourcés et datés (`fx_rates`) ; sans taux, aucun poids n'est calculé.

### 10. Rédiger le rapport en sept sections

1. Synthèse exécutive : 3 à 6 points, les mouvements et le message dominant.
2. Tableau des marchés : les 12 instruments du schéma JSON, valeur, variation, statut, date/heure/fuseau et source.
3. Analyse macroéconomique et financière : faits, explications attribuées, hypothèses séparées.
4. Trois risques et scénarios conditionnels.
5. Trois événements prioritaires à venir, horaires vérifiés.
6. Sources consultées : liens exacts et heures de consultation.
7. Impact portefeuille IBKR : état inaccessible ou analyse d'un instantané récent explicitement fourni.

**Correspondance avec les six parties du rapport.** Chaque section est conservée et rangée dans une partie :

| Section de la méthode | Partie du rapport 0.3 |
|---|---|
| §1 Synthèse exécutive : diagnostic | 1. Tableau de bord |
| §1 Synthèse exécutive : faits du jour | 3. Analyse cross-asset (« Mouvements du jour ») |
| §2 Tableau des marchés : tuiles | 1. Tableau de bord |
| §2 Tableau des marchés : détail (type, heures, source, vérification, confiance, notes) | 6. Agenda, sources et limites (« Provenance des marchés ») |
| §3 Analyse macroéconomique et financière | 2. Intelligence macroéconomique |
| §4 Risques et scénarios | 4. Risques et scénarios |
| §5 Événements prioritaires | 1. Tableau de bord (rendez-vous clé) et 6. Agenda, sources et limites |
| §6 Sources consultées | 6. Agenda, sources et limites |
| §7 Portefeuille IBKR | 5. Secteurs, valeurs et portefeuille |

Les blocs nouveaux du schéma 0.3 se rangent ainsi : publications (`releases`) en partie 2 ; marchés étendus, écarts, simultanéité, co-mouvements, lectures et indicateurs techniques en partie 3 ; suivi des anticipations en partie 4 ; secteurs, hypothèses de marché et quatre registres en partie 5 ; journal de collecte et limites en partie 6.

La version texte (`market_intelligence.md`) et le PDF sont rendus en six parties, à partir du même modèle de présentation, quelle que soit la version du snapshot ; un bloc absent est omis.

### 11. Contrôler, produire et vérifier les livrables

1. Renseigner le snapshot JSON à partir des seules observations vérifiées.
2. Marquer chaque instrument non disponible avec status « unavailable », value null et change null.
3. Exécuter les contrôles du moteur :
   ```bash
   python -m unittest discover -s tests -v
   python -m market_intelligence.cli --input chemin/vers/snapshot.json --out reports
   ```
4. Ouvrir le PDF généré et vérifier toutes les pages : six parties (qui reprennent les sept sections), tableaux, dates, sources, pagination, absence de texte coupé ou de données fictives.
5. Comparer le PDF au JSON et au rapport rédigé : mêmes chiffres, mêmes statuts et mêmes avertissements.
6. Si un contrôle échoue, corriger le snapshot et régénérer. Ne jamais forcer une publication en supprimant un avertissement.
7. Si le PDF ne peut pas être produit ou vérifié, fournir le rapport en texte et dire clairement que le PDF n'a pas été généré.
8. Relire la version texte `market_intelligence.md` : six parties, en-tête horodaté (données arrêtées, fenêtre de collecte, heure de génération), blocs indisponibles signalés en une ligne, chaque chiffre à une seule place.
9. Pour une édition réelle au schéma 0.3, la CLI ajoute ensuite les valeurs vérifiées à l'historique local (`history/`) et les scénarios, hypothèses de marché et résolutions au registre (`ledger/`), deux dossiers hors git. Une nouvelle exécution n'ajoute rien de plus. `--no-record` désactive cet enregistrement ; une édition fictive n'est jamais enregistrée.

## Sources de référence

Le registre détaillé est dans [SOURCES_REGISTRY.md]. Utiliser notamment :
- indices : S&P Dow Jones Indices, Nasdaq, Euronext, STOXX ;
- taux : U.S. Treasury, Federal Reserve, Bundesbank, BCE ;
- change : BCE et pages de marché clairement horodatées ;
- or : LBMA et pages de marché ;
- pétrole : ICE pour Brent, CME/NYMEX pour WTI, EIA pour stocks ;
- macro : BLS, BEA, Eurostat, INSEE, instituts statistiques officiels ;
- entreprises : relations investisseurs et dépôts réglementaires ;
- actualité : Reuters accessible et autres médias financiers attribués ;
- recoupement : Yahoo Finance, Investing.com et Boursorama, sans leur attribuer une autorité primaire ;
- univers étendu : ICE pour le DXY, Cboe pour le VIX, U.S. Treasury pour le 30 ans, CME/NYMEX et EIA pour le gaz Henry Hub, CME/COMEX et LBMA pour l'argent, CME/COMEX et LME pour le cuivre, administrateurs des indices Dow Jones, Russell 2000, DAX, Nikkei 225, Hang Seng, CSI 300 et Kospi ;
- consensus : calendriers économiques de presse et sondages d'agences cités, datés avant la publication, jamais traités comme une source primaire du chiffre.

[SOURCES_REGISTRY.md]: ../SOURCES_REGISTRY.md

## Limites explicites

La disponibilité des pages, les paywalls, les délais et les licences varient. Une valeur absente reste absente. Le rapport indique toujours le niveau de preuve réellement obtenu. Aucun code du dépôt ne contourne un paywall, n'extrait un site qui l'interdit, ni ne revendique un accès temps réel non démontré. Une exception, décidée par le propriétaire pour un usage personnel : Yahoo Finance par yfinance ([YAHOO_FINANCE.md](YAHOO_FINANCE.md)).
