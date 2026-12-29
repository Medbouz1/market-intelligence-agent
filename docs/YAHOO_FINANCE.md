# Collecteur Yahoo Finance (yfinance)

**Décision du propriétaire (2 décembre 2026).** La newsletter lit Yahoo Finance par la bibliothèque yfinance, et par elle seulement, pour un **usage personnel**. Les limites de cette décision :

| Limite | Application |
|---|---|
| aucune rediffusion | l'édition est lue par le propriétaire ; elle n'est ni vendue ni publiée |
| licence avant toute publication commerciale | à acheter d'abord, avec droits de stockage, d'affichage et d'usage par une IA |
| rien de Yahoo dans git | magasin brut, bundles, historique et éditions restent hors de git ; les jeux de test sont fictifs |
| conditions de Yahoo | elles interdisent la collecte automatisée sans autorisation ([DATA_SOURCES.md](DATA_SOURCES.md) §4). yfinance n'est ni produite ni approuvée par Yahoo. Le propriétaire accepte ce risque pour un usage personnel |
| aucun compte, aucune connexion, aucun ordre | yfinance est appelée sans identifiant |
| agrégateur, jamais « officiel » | une valeur Yahoo porte la classe « agrégateur » dans le rapport ; les taux souverains viennent des sources officielles |

Exception connue : l'exemple figé de `equity_research/examples/` contient des données Yahoo brutes, versionnées avant cette décision. Son sort reste à décider ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md)).

Installation : `python -m pip install -e ".[market]"`. Sans yfinance, le collecteur échoue avec un message clair et l'édition continue. Désactivation : `[yahoo] enabled = false` (activé par défaut).

## 1. Ce qui est collecté

`market_intelligence.yahoo.collect.collect_yahoo(ctx)` est un collecteur supplémentaire de `collect.run.collect` (`extra_collectors`). Il rend un bundle partiel : `collectors`, `documents`, `observations`, `series`, `calendar`, `headlines`, `log`.

| Étape | Contenu |
|---|---|
| Instruments | 32 instruments configurés, une observation chacun (31 le 29 décembre 2026, sans le CSI 300) : indices, VIX, MOVE, HYG et LQD (dernière clôture), changes, DXY et bitcoin (barres de 5 minutes), matières premières et futures sur indices (contrat exact, barres de 5 minutes). UST, Bund, Gilt, JGB : sources officielles seulement. |
| Séries | 2 ans de séances pour ces instruments, 11 secteurs américains, 19 secteurs européens, 16 fonds de style ou de référence, `^STOXX`, `^VIX3M`, `^SKEW`. |
| Panneaux | Clôtures et volumes (400 jours) des membres du S&P 500, du Nasdaq 100, du CAC 40 et de l'Euro Stoxx 50. |
| Agenda | 95 indicateurs économiques (7 zones) avec leurs valeurs ; résultats des grandes capitalisations cotées aux États-Unis, 5 prochaines séances. |
| Titres | Titres de presse, éditeur et heure : **pistes** de recherche (document `aggregator`), jamais des faits. |
| Recherche de titres | Par nom de société ou par quelques mots, au moment de la recherche (`yahoo/news.py`). Pour une valeur européenne, aussi dans l'édition de sa place (français, allemand, italien, espagnol, anglais du Royaume-Uni) : la presse locale la suit de plus près. |

## 2. Règles point-in-time

- Une séance compte quand sa clôture (fuseau de la place, `zoneinfo`), **retard de diffusion de Yahoo compris**, précède l'heure d'arrêt. La barre d'une séance ouverte n'est jamais une clôture. À 8 h à Paris : Tokyo et Séoul du jour en hiver, pas en été ; Hong Kong et Shanghai du jour jamais.
- Une barre de 5 minutes compte si elle est terminée **et publique** à l'arrêt : avec 10 minutes de retard (futures), l'édition de 8 h montre le cours de 7 h 50. Une exécution plus tardive donne la même valeur. Sans échange depuis la dernière clôture (contrat peu traité comme le gaz TTF, jour férié), c'est cette clôture qui est montrée.
- Demi-séances : comptées à partir de l'heure de clôture habituelle (plus tard que la vraie, jamais avant). Aucun jour férié n'est supposé : les dates sont celles des données.
- Chaque observation porte `published_at` (clôture ou fin de barre + retard, précision `exact`) ; son document aussi.
- Agenda : la valeur réalisée **et** la révision de la précédente sont retirées, avant archivage, si la publication est postérieure à l'arrêt ou datée du jour sans heure (Yahoo écrit 0 h UTC pour « heure inconnue »).
- Titres : publiés et modifiés avant l'arrêt ; les pages « en direct », dont le titre change après coup, sont écartées.

## 3. Conventions constatées sur les données (2 décembre 2026)

- **Change.** La « clôture » quotidienne de Yahoo pour une paire est le cours du *début* de journée (elle peut sortir de l'intervalle haut-bas). Les journées sont donc recalculées depuis les barres horaires, fin de journée à 17 h New York ; le document le dit et cite celui des barres horaires.
- **Futures.** La série continue (`CL=F`) mélange les échéances : elle n'est jamais utilisée. Le contrat exact a son propre historique ; sa clôture quotidienne est le règlement. Métaux, gaz, blé, futures sur indices : contrat suivi par Yahoo (`underlyingSymbol`). Le lundi matin, Yahoo ne le nomme pas (« GC.CMX ») : le plus échangé des six prochains mois est pris, et le document des contrats le dit. Brent et WTI (`roll`) : échéance la plus proche non échue, changée 2 jours ouvrés avant son expiration, lue sur Yahoo ; si une échéance plus proche est illisible (premier contrat trouvé à plus de 36 jours), rien n'est collecté plutôt que le mois suivant. **Brent = contrat NYMEX BZ (« Last Day Financial »), pas celui de l'ICE** ; `contract.name` et le nom de la série le disent.
- **Volumes.** Yahoo recopie le volume de la veille sur la dernière séance d'un future : écarté.
- **Prix.** Nombres en simple précision : arrondis une fois, à l'archivage, à 7 chiffres significatifs et 4 décimales au plus. Ajustés des divisions, pas des dividendes ; la colonne `adj_close` les réinvestit.
- **Euro Stoxx 50.** Yahoo suit le calendrier suisse : des séances manquent (24 et 31 décembre, Ascension…). Elles sont signalées par comparaison avec le CAC 40 (`peer`).
- **CSI 300.** Une seule séance quotidienne disponible, et le dernier cours horaire diffère de la clôture officielle : « non collecté ».
- **Agenda.** `Last` est la valeur précédente telle que publiée d'abord ; elle ne change pas à la publication. `Revised` est ce qu'elle est devenue (et non « révisé de ») : vérifié sur une même ligne avant et après sa publication, et par l'arithmétique d'une variation. D'où `previous` = `Last`, `revised` = `Revised`. Un zéro est une valeur pour une variation ou un solde, un trou pour un indice ou un niveau (yfinance, elle, efface tous les zéros : la table brute est lue).
- **Lacunes connues de l'agenda** : consensus (`Expected`) vide sur toutes les lignes ; JOLTS et PMI S&P Global absents ; résultats européens absents (seules les sociétés cotées aux États-Unis) ; fenêtre d'environ trois semaines.

## 4. Documents, séries et lecteur

Chaque résultat est un CSV (`;`, point décimal, lignes `# clé;valeur` : titre, devise, fuseau, heure de lecture, arrêt). `market_intelligence.series` relit les séries : `load_ohlcv(entry, store, until)` et `load_panel(entry, store, until)`, séances closes à `until` seulement. Un document « journal des appels » liste chaque appel (statut, lignes, durée) ; le journal du bundle regroupe les membres des indices en une ligne.

Clés ajoutées : observation `reference` (clôture précédente du même titre ou contrat, avec sa preuve), `delay_minutes`, `ticker`, `flags` ; série `flags`, `benchmark` ; panneau `coverage` ; agenda `kind` (`economic` ou `earnings`), `label`, `region`, `event_id` (indicateur, période, jour), `period`, `unit`, `decimals`, `actual`, `expected`, `previous`, `revised`, `date_end` ; résultats `ticker`, `name`, `timing` (`BMO`, `AMC` ou nul), `eps_estimate`, `marketcap_usd`.

## 5. Contrôles

| Contrôle | Effet |
|---|---|
| Nom court ou long, devise, fuseau inattendus (symbole réattribué) | titre rejeté. Devise que Yahoo ne donne pas (Euro Stoxx 50 autour d'un jour férié) : gardée si le nom et le fuseau sont justes, avec une note. Le nom attendu de `^MOVE` est celui, erroné, que Yahoo lui donne : s'il change sans contenir « MOVE », la valeur est écartée |
| Niveau hors de l'intervalle plausible (`range`), clôtures hors de l'intervalle du jour (plus de 10 %) | titre rejeté |
| Prix nul ou absent, date en double | ligne écartée, note |
| Variation quotidienne au-delà de `max_move` | gardée, signalée, recoupée avec `cross` |
| Séance absente alors que la place était ouverte, dernière séance de plus de 3 jours ouvrés | signalée (statut `stale` au journal) |
| Membres lus à moins de 95 % | largeur de l'indice marquée partielle, erreur |

## 6. Listes des membres

`src/market_intelligence/data/constituents_*.csv`, tirées de Wikipedia (**CC BY-SA 4.0** ; page, révision, date et modifications en tête de fichier), lues le 2 décembre 2026. Elles vieillissent : au-delà de 120 jours, une note le dit. Une liste lue après le jour de l'arrêt (édition d'une date passée) est gardée et dite (`coverage.list_note`, note de la largeur). Mise à jour : `python -m market_intelligence.yahoo.wikipedia --out <dossier>` (une requête par page à l'API de en.wikipedia.org ; un tableau inattendu est refusé et l'ancienne liste gardée), puis `[yahoo.panels] dir` ou remplacement des fichiers. `yahoo.constituents.members(cfg)` donne noms et secteurs en français.

## 7. Configuration (`[yahoo]`)

`enabled`, `max_workers`, `min_interval_s`, `timeout_s`, `retries`, `backoff_s`, `budget_s`, `cache_dir`, `history_period`, `min_sessions`, `stale_business_days`, `bar_minutes`, `grace_s`, `intraday_keep_hours`, `intraday_max_age_hours` ; tables `max_move`, `sessions`, `instruments`, `extra`, `sectors`, `styles`, `panels`, `calendar` (dont `indicators`), `news`, `sector_labels`. Les listes remplacent celles du paquet ; un instrument inconnu de `[instruments]` est ignoré avec une note.

## 8. Mesures et limites

- Exécution réelle du 2 décembre 2026 : environ 70 s, 706 appels, aucune limite de débit, 106 documents, 7,3 Mo par édition (environ 2 Go par an). La première exécution double les appels (fuseau de chaque titre, mis en cache par yfinance).
- Yahoo peut limiter ou changer ses données sans préavis : reprises espacées, budget de temps, puis valeur absente avec sa cause.
- Rejouer une date passée : le contrat suivi par Yahoo, les ajustements de divisions et les titres de presse sont ceux du moment de l'exécution.
- Clôtures conventionnelles (heure de la place) ; retards déclarés par Yahoo, non mesurés. La disponibilité de Tokyo et de Séoul à 8 h en direct reste à confirmer sur les premières éditions.
- Cas particuliers laissés visibles : jours de détachement des fonds (cours sans dividende), noms à vérifier parmi les membres, sessions électroniques du VIX les jours fériés américains.
- Si Yahoo refuse une requête, yfinance change elle-même de stratégie de cookies (formulaire de consentement de Yahoo compris) : comportement de la bibliothèque, non modifié ici.
