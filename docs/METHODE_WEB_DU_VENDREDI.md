# Méthode opérationnelle Market Intelligence — référence du 27 novembre

## Objet et périmètre

Ce document décrit le processus de recherche web manuelle utilisé pour préparer l'édition quotidienne Market Intelligence. L'agent travaille avec la recherche web et la navigation ordinaires disponibles dans sa session. Il ne dépend d'aucune API de données payante, clé FRED, connecteur Reuters, compte tiers ou abonnement supplémentaire.

Le code Python du dépôt intervient **après la recherche** : il valide le snapshot structuré, contrôle la provenance et les horodatages, calcule les expositions uniquement si un relevé autorisé existe, puis génère le PDF A4 et le JSON. Le code ne remplace pas le navigateur et ne prétend pas collecter automatiquement les cotations.

## Règles non négociables

- Cutoff : 08:00, fuseau IANA Europe/Paris, ou heure explicitement demandée.
- Période : depuis le rapport précédent ; le lundi couvre le week-end.
- Ne jamais présenter une valeur différée comme temps réel.
- Distinguer clôture, fixing, référence, intraday, différé et indisponible.
- Pour chaque chiffre : instrument/série, valeur, unité/devise, variation et base de comparaison, observation, publication si connue, collecte, fuseau, statut et URL exacte.
- Priorité à la source primaire pour le chiffre qu'elle produit ; presse financière attribuée pour le contexte et les explications.
- Deux sources ne sont comparables que si elles décrivent le même instrument, la même échéance, la même devise, la même unité et le même instant.
- Ne jamais combler un trou par le dernier chiffre connu sans l'indiquer.
- Séparer strictement fait observé, explication attribuée à une source et hypothèse conditionnelle.
- Ne jamais déduire une causalité d'une simple concomitance.
- Aucune connexion IBKR : ne pas ouvrir de session, appeler d'API ou utiliser un connecteur. Sans nouveau relevé manuel fourni pour l'édition, écrire « Portefeuille IBKR non accessible pour cette édition ».
- Aucun ordre, aucune instruction de trading.

## Procédure de recherche, étape par étape

### 1. Fixer le cutoff et la fenêtre d'analyse

1. Relever la date et l'heure locale Europe/Paris.
2. Définir le cutoff du rapport et le début de période (date/heure du rapport précédent).
3. Pour chaque place, déterminer si la séance est fermée, ouverte ou pas encore commencée au cutoff.
4. Le lundi, intégrer les nouvelles publiées depuis la clôture du vendredi, y compris samedi et dimanche.
5. Ne pas comparer des marchés fermés à des marchés encore en séance comme s'ils étaient synchronisés.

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

### 3. Rechercher les marchés et indices

Relever au minimum :
- S&P 500 ;
- Nasdaq 100 ;
- CAC 40 ;
- EURO STOXX 50.

Méthode :
1. Rechercher la dernière clôture officielle ou le dernier niveau disponible sur le site de l'administrateur/de la place.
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

### 7. Expliquer les mouvements sans inventer de causalité

Pour chaque mouvement important :
1. énoncer le fait quantifié ;
2. identifier la nouvelle ou le facteur cité par une source ;
3. attribuer explicitement l'explication (« Reuters rapporte que… », « la banque centrale indique que… ») ;
4. expliquer le mécanisme économique seulement s'il est cohérent et étayé ;
5. isoler les hypothèses dans une phrase conditionnelle ;
6. signaler les autres facteurs possibles et les limites de l'explication.

Ne pas écrire « le marché baisse à cause de X » si la source ne l'établit pas. Préférer « le mouvement intervient après X ; Reuters cite également Y ; le lien causal n'est pas établi ».

### 8. Établir les risques et les événements à surveiller

Choisir exactement trois risques majeurs, classés par importance. Pour chacun :
- déclencheur observable ;
- scénario central ;
- scénario favorable ;
- scénario défavorable ;
- actifs/secteurs potentiellement sensibles ;
- condition qui invaliderait le scénario.

Lister exactement trois événements prioritaires à venir. Vérifier date, heure locale de l'événement, fuseau d'origine, organisme et lien du calendrier officiel. Si l'heure n'est pas publiée, l'écrire explicitement ; ne pas l'inférer.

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

### 10. Rédiger le rapport en sept sections

1. Synthèse exécutive : 3 à 6 points, les mouvements et le message dominant.
2. Tableau des marchés : les 12 instruments du schéma JSON, valeur, variation, statut, date/heure/fuseau et source.
3. Analyse macroéconomique et financière : faits, explications attribuées, hypothèses séparées.
4. Trois risques et scénarios conditionnels.
5. Trois événements prioritaires à venir, horaires vérifiés.
6. Sources consultées : liens exacts et heures de consultation.
7. Impact portefeuille IBKR : état inaccessible ou analyse d'un instantané récent explicitement fourni.

### 11. Contrôler, produire et vérifier les livrables

1. Renseigner le snapshot JSON à partir des seules observations vérifiées.
2. Marquer chaque instrument non disponible avec status « unavailable », value null et change null.
3. Exécuter les contrôles du moteur :
   ```bash
   python -m unittest discover -s tests -v
   python -m market_intelligence.cli --input chemin/vers/snapshot.json --out reports
   ```
4. Ouvrir le PDF généré et vérifier toutes les pages : sept sections, tableaux, dates, sources, pagination, absence de texte coupé ou de données fictives.
5. Comparer le PDF au JSON et au rapport rédigé : mêmes chiffres, mêmes statuts et mêmes avertissements.
6. Si un contrôle échoue, corriger le snapshot et régénérer. Ne jamais forcer une publication en supprimant un avertissement.
7. Si le PDF ne peut pas être produit ou vérifié, fournir le rapport en texte et dire clairement que le PDF n'a pas été généré.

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
- recoupement : Yahoo Finance, Investing.com et Boursorama, sans leur attribuer une autorité primaire.

## Limites explicites

Cette méthode est un processus de recherche web assisté par IA, pas un collecteur automatique de cotations. La disponibilité des pages, les paywalls, les délais et les licences varient. Une valeur absente reste absente. Le rapport doit toujours indiquer le niveau de preuve réellement obtenu. Aucun code du dépôt ne doit contourner un paywall, scraper un site en violation de ses conditions, ni revendiquer un accès temps réel non démontré.
