# Extraits de documents officiels (tests des collecteurs)

Extraits courts de documents officiels librement réutilisables, lus le 2 décembre 2026 sans compte ni clé. Ils servent seulement aux tests de `market_intelligence.collect`. Rien n'y est inventé : des lignes ont été retirées, aucune valeur n'a été modifiée. Les coordonnées de contact et les identifiants d'événement ont été retirés.

| Fichier | Document d'origine | Conditions |
|---|---|---|
| `ust_par_yield_2026.xml` | U.S. Department of the Treasury, courbe nominale 2026 (`home.treasury.gov/…/par-yield-curve-rates-2026.xml`), 4 entrées | CC0 selon les métadonnées du producteur (catalog.data.gov, jeu 015-DO-020) |
| `ecb_eurofxref_90d.xml` | BCE, taux de change de référence (`www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml`), 3 jours | usage libre, source : Banque centrale européenne |
| `bundesbank_bund_2y.xml`, `bundesbank_bund_10y.xml` | Deutsche Bundesbank, API SDMX, flux `BBSSY`, quelques jours | statistiques du SEBC, réutilisation libre ; Source: Deutsche Bundesbank |
| `mof_jgbcme.csv`, `mof_jgbcme_all.csv` | ministère des Finances du Japon (`www.mof.go.jp/english/policy/jgbs/reference/interest_rate/`), quelques lignes | Public Data License 1.0 ; source : site du ministère des Finances du Japon |
| `fed_press_all.xml` | Federal Reserve Board, flux RSS des communiqués, 4 titres | domaine public ; source : Board of Governors of the Federal Reserve System |
| `ecb_press.xml` | BCE, flux RSS des communiqués, 4 titres | usage libre, source : Banque centrale européenne |
| `eurostat_calendar.ics` | Eurostat, calendrier des euro-indicateurs, quelques événements | CC BY 4.0, source : Eurostat |
| `eurostat_hicp.csv`, `eurostat_unemployment.csv`, `eurostat_gdp.csv`, `eurostat_indprod.csv` | Eurostat, base de données, jeux `prc_hicp_minr`, `une_rt_m`, `namq_10_gdp`, `sts_inpr_m`, quelques périodes | réutilisation permise, source : Eurostat |

Les fichiers de la Bank of England ne sont pas librement réutilisables : leurs tests utilisent un classeur fictif fabriqué par le code.
