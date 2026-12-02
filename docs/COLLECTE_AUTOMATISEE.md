# Collecte : comment les données entrent

Ce document explique la couche 1 : ce que lit le code, comment il le prouve, ce qu'il refuse. Les droits et l'état de chaque source sont dans [DATA_SOURCES.md](DATA_SOURCES.md). Les formats sont dans [DATA_CONTRACT.md](DATA_CONTRACT.md).

> **Changement du 2 décembre 2026.** Jusque-là, aucun collecteur n'existait : un assistant lisait des pages et remplissait le snapshot. Le propriétaire a décidé que la newsletter quotidienne passe par des collecteurs. La lecture de pages à la main reste la règle de l'ancienne voie ([méthode](METHODE_WEB_DU_VENDREDI.md), [prompt](../prompts/market_intelligence_fr.md)).

## 1. Deux façons d'entrer

| Entrée | Qui lit | Ce qui entre |
|---|---|---|
| collecteurs | Python (`collect/`, `yahoo/`) | valeurs, séries, statistiques, calendriers, titres de communiqués |
| recherche | la session Claude, sur des pages publiques | des faits, des consensus datés, des raisons : jamais une valeur de marché |

## 2. Collecteurs

| Identifiant | Source | Contenu |
|---|---|---|
| `ust_par_yield` | Trésor américain | courbe nominale : UST 2, 10, 30 ans |
| `ecb_fx` | BCE | taux de référence EUR/USD |
| `bundesbank` | Bundesbank | Bund 2, 10, 30 ans |
| `boe_gilts` | Bank of England | gilts 2, 10, 30 ans, courbe estimée |
| `mof_jgb` | ministère des Finances du Japon | JGB 2, 10, 30 ans |
| `fed_press`, `fed_monetary` | Réserve fédérale | titres, heures et liens des communiqués |
| `ecb_press` | BCE | titres, heures et liens des communiqués et discours |
| `eurostat_calendar` | Eurostat | dates des publications |
| `eurostat` | Eurostat | sept statistiques de la zone euro |
| `yahoo` | Yahoo Finance par yfinance | voir [YAHOO_FINANCE.md](YAHOO_FINANCE.md) |

Un collecteur officiel se règle ou s'éteint dans `[collect.collectors.<identifiant>]` (`enabled`). Les instruments qu'il donne y sont écrits : il n'en ajoute jamais.

## 3. Règles

- **Réseau.** Une seule fonction (`collect/fetch.py`) pour les sources officielles : HTTPS, hôtes déclarés, taille et durée bornées, sans cookie, sans identifiant. Les redirections hors des hôtes déclarés sont refusées. Yahoo passe par yfinance seule.
- **Archive.** Chaque document reçu est rangé dans le magasin brut sous son empreinte, avant d'être lu. Les tableaux de yfinance y sont écrits en CSV.
- **Preuve.** Chaque élément porte un extrait mot pour mot de son document ; une série renvoie au document qui contient ses lignes.
- **Heure d'arrêt.** Un élément observé, publié ou révisé après l'arrêt est marqué et n'est pas utilisé.
- **Isolement.** Un collecteur en échec n'arrête jamais les autres. Chaque appel, réussi ou non, figure dans le journal de collecte.
- **Univers.** Un instrument absent de la configuration est ignoré, avec une note.

## 4. Ce qui n'est jamais fait

- Source payante : abonnement, clé ou palier payant, licence à acheter. Les clés gratuites sont admises, lues dans l'environnement.
- Contournement de paywall, de captcha ou de robots.txt.
- Lecture automatique de sites dont les conditions l'interdisent : stoxx.com, nasdaq.com, live.euronext.com, cmegroup.com.
- Connexion à IBKR ou à un autre courtier.

## 5. Lancer la collecte seule

```bash
market-intelligence-collect [--date AAAA-MM-JJ] [--cutoff HH:MM] [--config FICHIER] [--raw-dir DOSSIER] [--out FICHIER]
```

- Collecteurs officiels seulement : Yahoo n'est appelé que par la commande d'édition.
- Par défaut, elle écrit dans `research/raw` et `research/bundle.json`, pas dans le magasin `raw/` de l'édition.
- Code 0 si au moins une observation a été collectée, 1 sinon.

## 6. Limites

- Une source peut changer d'adresse ou de format sans prévenir : le collecteur échoue alors et le dit.
- Un document public n'est ni un droit de redistribution, ni du temps réel.
- Un fichier qui ne garde que le mois en cours (Bank of England) limite le rejeu d'une date passée.
