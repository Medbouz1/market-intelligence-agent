# Audit du Market Intelligence Agent : 1er décembre 2026

> **Document historique** (audit du 1er décembre 2026). Le code a changé depuis. État actuel : [ARCHITECTURE.md](ARCHITECTURE.md).

Cet audit précède l'évolution « veille financière → intelligence de marché ». Il couvre :

- le code de la branche `feat/veille-visuelle` (PR #3, non fusionnée) et celui de `main` (code de production) ;
- la documentation, le prompt et la tâche planifiée de 8h (hors dépôt) ;
- les deux éditions réelles du 30 novembre et du 1er décembre 2026 (hors dépôt) ;
- le dossier `equity_research/`.

## Méthode de l'audit

Sept relecteurs indépendants ont couvert sept zones : modèle de données, rendu, méthode et documentation, outillage et tests, édition du 1er décembre, pipeline de production, code réutilisable. Chaque constat critique ou de gravité élevée a ensuite été relu par un vérificateur chargé de le réfuter.

Résultat : 156 constats retenus, dont environ 40 de gravité élevée ou critique. Aucun n'a été réfuté. Plusieurs ont été confirmés en partie, avec une gravité corrigée. Le détail figure dans [AUDIT_CONSTATS.md](AUDIT_CONSTATS.md).

## 1. Architecture actuelle

```
Tâche planifiée Claude (lun-ven, départ réel ~08:14)
  └─ recherche web publique (recherche, lecture de pages, navigateur), journal research/D/research_log.md
  └─ snapshot JSON rempli à la main : research/D/snapshot.json (schéma 0.1 en production)
        │
        ▼
engine.validate (règles 0.1) ── schema_v2.validate_v2 (règles 0.2, si schema_version = "0.2")
        │   erreurs bloquantes (ValueError) / avertissements de qualité (non bloquants)
        ▼
engine.build_report ── view.build_view (modèle de présentation commun)
        ├─ pdf.render_pdf (reportlab, widgets vectoriels)
        └─ markdown.render_markdown
        ▼
cli : reports/D/market_intelligence.{json,md,pdf}, puis copie dans Google Drive
```

| Module | Lignes | Rôle |
|---|---|---|
| `engine.py` | 180 | Règles 0.1, routage de version, exposition du portefeuille, assemblage du rapport |
| `schema_v2.py` | 338 | Règles 0.2 (page 1, variations numériques, garde anti-recommandation, « un chiffre, une place ») |
| `fmt.py` | 169 | Formatage français, registre des 12 instruments, seuils de couleur |
| `view.py` | 305 | Modèle de présentation partagé par le PDF et le texte |
| `pdf.py`, `pdf_widgets.py` | 496 + 311 | Mise en page A4, tuiles, pastilles, barres, frise |
| `markdown.py` | 232 | Version texte générée |
| `cli.py`, `fonts.py` | 38 + 77 | Ligne de commande, polices |
| `tools/new_research_workspace.py` | 164 | Gabarit de snapshot et de journal de recherche |

Le paquet n'a **aucun code réseau** et aucune API, ce qui respecte les contraintes. Toute la collecte est faite par l'IA, en recherche web. Il n'existe ni historique des éditions, ni historique des anticipations, ni configuration externe : seuils et instruments sont écrits dans le code.

`equity_research/` est une analyse NVDA indépendante (pandas, collecte yfinance), sans tests et hors CI. Elle contient des indicateurs techniques, un moteur de backtest et des statistiques de risque réutilisables comme calculs purs, mais aussi une couche de décision BUY/HOLD/SELL.

## 2. Méthode et sources

- **Méthode** : `docs/METHODE_WEB_DU_VENDREDI.md`. Recherche ciblée, ouverture des pages, recoupement, horodatage, faits / lectures attribuées / hypothèses, sept sections.
- **Bibliothèque de sources** : `SOURCES_REGISTRY.md`, avec des niveaux P1/P2/P3 (administrateurs et bourses, presse, agrégateurs).
- **En pratique** :
  - indices pris sur Yahoo Finance seulement, l'administrateur n'est jamais consulté ;
  - taux pris sur U.S. Treasury et Bundesbank ;
  - EUR/USD : fixing BCE ;
  - matières premières : dépêches Reuters reprises par des sites relais ;
  - statistiques : presse ;
  - aucune source de consensus.
- **Limites observées** :
  - paywalls ;
  - pages lues à travers un résumé généré par l'outil de lecture, parfois faux ;
  - republications d'une même dépêche comptées comme des sources distinctes ;
  - heures d'observation déduites ou conventionnelles.

## 3. Ce qui marche et doit être gardé

- Les gardes du moteur :
  - fuseau obligatoire dans chaque horodatage, observation antérieure au cutoff ;
  - refus des données fictives en édition réelle ;
  - trois risques et trois événements ;
  - garde anti-recommandation ;
  - règle « un chiffre, une place ».
- Le modèle de présentation unique (`view.py`) partagé par le PDF et le texte, et les widgets vectoriels.
- La séparation fait / lecture attribuée / hypothèse.
- Le journal de recherche, qui contient déjà les colonnes « Publié », « Consulté à » et « Limites ».
- Les règles de provenance déjà écrites dans `SOURCES_REGISTRY.md`, mais jamais appliquées par le code.
- Les fonctions de calcul pur de `equity_research/src/indicators.py` et `quant.py`. Elles servent de référence, à réécrire sans pandas et sans les biais relevés.

## 4. Problèmes, par priorité

### P0 : fiabilité et traçabilité des données

1. **Pas d'heure de publication ni de collecte.** Une source publiée après le cutoff de 8h00 passe sans alerte. Les heures de consultation n'existent qu'en texte libre, dans le titre de la source. (DV-01, MD-06, TRC-01)
2. **Ni statut de vérification ni niveau de confiance.** Une donnée non recoupée paraît confirmée. Les recoupements sont du texte libre. L'indépendance des sources n'est pas modélisée : la même dépêche Reuters, reprise par Yahoo Finance et par Business Recorder, compte pour plusieurs sources. (DV-02, DV-03, MD-02, F08, F09)
3. **Type de donnée, contrat et échéance absents.** Le champ `status` mélange la nature et la fraîcheur de la donnée, et les settlements sont étiquetés « clôture ». Entre deux éditions, l'or et le Brent changent de contrat sans que la variation affichée le signale. (DV-04, F01, F02)
4. **Heures d'observation déduites, conventionnelles ou fictives, enregistrées comme réelles.** Aucun champ n'indique la précision de l'heure. (MD-01, PIPE-03, F04)
5. **Chiffres lus dans un résumé de page généré par l'outil.** Ces résumés se sont révélés faux plusieurs fois, et aucun extrait de la page n'est conservé comme preuve. (PIPE-04, F10)
6. **Horodatage de l'édition.**
   - L'en-tête annonce « 8h00 » alors que la production a lieu entre 08:21 et 08:24.
   - Trois heures de fin de collecte contradictoires figurent dans la même édition.
   - La tâche démarre vers 08:14 pour une édition dite de 8h00.

   (F05, R-01, PIPE-15)
7. **Réserves absentes du PDF livré.**
   - Les notes et la base de comparaison sont absentes en production.
   - Les heures d'observation ne sont pas affichées pour les clôtures.
   - Les liens sont dédoublonnés par organisme, si bien qu'une page citée disparaît.

   (F03, R-02, R-03, R-04)
8. **Production en schéma 0.1 sur `main`.** Les contrôles 0.2 ne s'appliquent pas aux éditions réelles. (DV-09, PIPE-06, PIPE-09)

### P1 : lacunes d'analyse

9. **Statistiques non structurées.** Ni consensus, ni valeur précédente, ni révision, ni surprise. Un consensus noté dans le journal se perd avant le rapport. (DV-07, F12, F13)
10. **Cross-asset limité à 12 instruments.**
    - Il manque DXY, VIX, le crédit, le Treasury 30 ans, USD/JPY, l'argent et le gaz.
    - Il n'y a ni pente de courbe ni écart US-Allemagne : la règle « le code ne calcule rien » bloque ces grandeurs dérivées.

    (MD-11, F15, F16)
11. **Scénarios incomplets.** Pas de scénario central, de probabilité, d'horizon ni de seuil mesurable. Pourtant, la méthode exige un scénario central. (DV-17, MD-05, F17)
12. **Pas d'analyse sectorielle ni technique, et pas d'historique de prix.** (F18, ER-05)
13. **Pas de mémoire des anticipations ni de mesure de leur qualité.** Les scénarios de la veille ne sont jamais revus. (PIPE-08, F19)

### P2 : ingénierie et sécurité

14. **`research/` (éditions réelles) n'est exclu de git que localement.** Le `.gitignore` versionné ne le couvre pas alors que le dépôt est public. Corrigé dans cette branche. (SEC-01)
15. **Tests manquants.** La plupart des règles bloquantes 0.1 et le verrou anti-données fictives ne sont pas testés. Aucune fixture n'a la forme d'une édition réelle. (TST-01, TST-02, TST-04)
16. **`tzdata` non déclaré**, alors qu'il est nécessaire sous Windows. Corrigé dans cette branche. (ARC-01)
17. **Le gabarit de recherche écrase sans prévenir** un snapshot déjà rempli. (FIA-01, PIPE-07)
18. **Garde anti-recommandation limitée à trois champs.** (DV-14, MD-10)
19. **Portefeuille** : des valeurs de devises différentes sont additionnées sans conversion, et l'ancienneté de l'instantané n'est pas contrôlée. (DV-15, MD-18)

## 5. Principaux écarts entre la documentation et le code

| Documentation | Réalité du code |
|---|---|
| La méthode exige un scénario central, un favorable, un défavorable et les actifs sensibles (METHODE §8) | Seuls « détente » et « défavorable » existent |
| La méthode exige consensus, valeur publiée et révision pour chaque statistique (METHODE §7) | Aucun champ structuré |
| Le registre demande de séparer observation, publication et collecte (SOURCES_REGISTRY) | Un seul horodatage (`asof`) |
| Le registre prévoit une fraîcheur définie par instrument | Seuil universel de 72 h |
| Le pipeline annoncé « recoupe et horodate » (ARCHITECTURE, README) | Seule l'existence de l'identifiant de source est contrôlée |
| La tâche de 8h écrit le `.md` à la main et remplit le schéma 0.1 | La branche génère le `.md` depuis le snapshot 0.2 |
| Plusieurs documents disent « PDF + JSON » | La CLI produit aussi le `.md` |
| Le README annonce une conclusion BUY/HOLD/SELL dans `equity_research/` | Contraire à la règle « aucune recommandation » de la veille |

## 6. Conflits entre la mission et les contraintes permanentes, et décisions prises

| Demande de la mission | Contrainte permanente | Décision |
|---|---|---|
| « Prévoir les limites API et les quotas » | Pas d'API FRED, SEC ou Reuters, ni de collecteur ajouté ; ni clé, ni compte | Le paquet reste sans réseau et la collecte reste une recherche web. Les quotas deviennent un budget de recherche (pages, durée) suivi dans un journal de collecte, avec les échecs. |
| Analyse technique (MM200, RSI, MACD…) | Pas de collecteur ni de scraping | Historique local, hors git, alimenté de trois façons : par les observations de chaque édition, par des fichiers CSV fournis par l'utilisateur, et par des pages officielles lues par l'agent. Indicateurs affichés seulement si l'historique suffit, sinon « historique insuffisant (n jours) ». |
| Actifs « favorisés » ou « pénalisés », opportunités | Aucune recommandation, aucun ordre | Sensibilités conditionnelles par scénario et hypothèses de marché, étiquetées comme telles. La garde anti-recommandation est étendue à tous les champs rédigés. La rubrique « Recommandation » indique toujours « aucune ». |
| Portefeuille IBKR | Aucune connexion IBKR | Inchangé : seul un relevé daté fourni par l'utilisateur est analysé. |
| Rapport en 6 parties | Préserver la méthode (7 sections) | Chaque section est conservée et rangée dans une partie (table dans ARCHITECTURE_CIBLE.md). La méthode est complétée, aucune règle n'est retirée. |
| — | `equity_research/` : décision BUY/HOLD/SELL, collecte yfinance, données brutes Yahoo dans un dépôt public | Non modifié : décision à prendre par l'utilisateur. Seuls des calculs purs, réécrits, sont repris. |

## 7. Corrections immédiates apportées dans cette branche

- `research/`, `history/` et `ledger/` ajoutés au `.gitignore` versionné.
- `tzdata` déclaré comme dépendance sous Windows.

## 8. Audit du 2 décembre : stabilisation (phase 0)

**État des branches.**

| Branche | État | Décision proposée |
|---|---|---|
| `main` | moteur 0.1 | inchangé |
| `feat/veille-visuelle` (PR #3) | 0.2, CI verte | fusionner en premier |
| `feat/intelligence-marche` (PR #4, base #3) | 0.3, CI rouge (3 échecs de rendu), puis verte après correction (1812c7a) | fusionner après #3 |
| `feat/fusion-equity-research` | absorbée par `main` (PR #2) | supprimable, sur accord |
| `codex/sources-registry` | contenu fusionné (PR #1), branche divergente | supprimable, sur accord |

**Cause des trois échecs de la CI.**
- La CI rend le PDF avec DejaVu Sans, plus large que Segoe UI sous Windows. Les tests passaient en local et échouaient sous Linux.
- Le fond du problème : trois mises en page dimensionnées pour une police précise.

| Échec | Correction |
|---|---|
| bannière d'horodatage tronquée (« rapport généré à… ») | l'horodatage occupe sa propre ligne et n'est jamais abrégé ; la mention de sécurité passe sur la ligne de la période |
| texte des valeurs à suivre trop large (« ► Assemblée ») | la colonne de variation s'élargit à son plus long mot insécable |
| troncature des tuiles étroites (cinq par ligne) | trois lignes de quatre tuiles : Actions ; Taux ; Change et matières premières |

**Prévention.** Les tests de mise en page tournent désormais aussi avec Vera Sans. Elle est fournie avec ReportLab et a les mêmes chasses latines que DejaVu Sans. Un dépassement propre à Linux échoue donc sur toute machine. Suite complète vérifiée avec Segoe UI, DejaVu Sans et Vera Sans : 1 058 tests OK.

**Incohérence entre configuration et rendu.**
- La CLI ne transmettait pas la configuration de `--config` aux rendus texte et PDF : `[report] part_break_min_space_mm` et les tolérances affichées venaient de la configuration par défaut.
- Corrigé, avec un test.

**Autres écarts trouvés en rédigeant la méthodologie d'apprentissage.** Ils sont listés dans [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), phase 7. Le plus important : le suivi des anticipations lit le registre au moment de la génération et non à l'heure d'arrêt de l'édition, d'où un risque de biais d'anticipation à la régénération d'une ancienne édition.
