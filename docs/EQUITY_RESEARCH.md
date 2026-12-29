# Étude d'une société (`market-intelligence-equity`)

Une commande étudie une société cotée que Yahoo couvre, donne une note BUY, HOLD ou SELL par une règle écrite, et produit un
rapport (PDF, Markdown, JSON). La note est le résultat d'une méthode : ni conseil personnalisé, ni ordre, ni taille de
position. L'auteur n'est pas conseiller en investissement agréé. Les données de Yahoo servent à un usage personnel et ne sont
jamais redistribuées ni versées dans git. L'étude historique de `equity_research/` n'est pas modifiée.

## Usage

```
pip install -e ".[equity]"
market-intelligence-equity --ticker NVDA --config deploy/cloud.toml      # avec la session Claude
market-intelligence-equity --ticker SU.PA --no-ai                        # sans aucun texte
market-intelligence-equity --data equity_research/examples/NVDA_2026-11/data --no-ai
market-intelligence-equity --score                                       # résultats des notes déjà au registre
```

| Option | Effet |
|---|---|
| `--peers AMD,AVGO` | pairs imposés (sinon `[equity.peers]`, sinon l'industrie de Yahoo) |
| `--asof AAAA-MM-JJ` | étude à une date passée : estimations non datées écartées, comptes comptés après un délai supposé, jamais au registre |
| `--no-ai`, `--no-wait` | aucun texte ; ou fin sans attendre la session, les textes manquants sont listés |
| `--backup` | le modèle d'API branché en secours répond à la place de la session ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §4) |
| `--force` | nouvelle exécution, l'ancienne est gardée |
| `--root`, `--config` | dossier des données, configuration ajoutée à celle par défaut |

Sortie : `equity/<TITRE>/<date>/` (un `.gitignore` y est écrit), et une copie du PDF et du texte dans `MI_EQUITY_DELIVER_DIR` s'il est fixé (`Equity_Research_<TITRE>_<date>`) ; `equity/studies.json` liste les études pour une autre application
([ALPHA_LAB_INTEGRATION.md](ALPHA_LAB_INTEGRATION.md)). Codes de sortie : 0 terminée (complète ou dégradée), 1 échec,
2 arguments, 3 autre exécution en cours, 10 réponse de la session attendue. La commande relancée reprend où elle s'est arrêtée.

Étapes : collecte, analyse, recherche, rédaction, rendu, registre. La note est calculée à l'étape « analyse », avant tout
texte ; aucun texte ne peut la changer. Chaque document lu est archivé sous son empreinte dans le magasin brut ; le JSON porte
les entrées et les résultats intermédiaires.

## Données

- **Yahoo par yfinance** : cours (10 ans), quatre exercices, trimestres, fiche, consensus, dates de résultats, pairs. Une séance
  ouverte n'est jamais une clôture.
- **Taux sans risque** : historique de la newsletter, sinon collecteur officiel (Trésor américain, Bundesbank, Banque
  d'Angleterre, ministère japonais), sinon `^TNX` pour le dollar, signalé.
- **Détection** : exercice, devise, place, indice, fonds sectoriel et type de société viennent des données et de `[equity]`.
- **Contrôles** imprimés : capitalisation, devises (comptes convertis au taux archivé : ADR), cohérence des tableaux et de la
  fiche, base et épaisseur du consensus, âge des comptes, sauts de cours. Un contrôle bloquant donne « NR » (pas de note).

## Compte de résultat en flux (diagramme de Sankey)

Section « Les comptes » : du chiffre d'affaires au résultat net, largeur des bandes proportionnelle au montant. Sous chaque nom : le
montant, sa part du chiffre d'affaires (du total dépensé pour une société en perte) et sa variation sur un an.
Période : dernier trimestre publié si Yahoo a des trimestres, sinon dernier exercice. Calcul : `equity/flows.py`.

| Type de société | Ce qui est dessiné |
|---|---|
| Entreprise | coût des ventes, marge brute, charges opérationnelles (R&D, frais commerciaux et généraux), résultat opérationnel, intérêts, impôt, résultat net |
| Foncière cotée | même schéma : revenus, charges des immeubles, revenus nets |
| Banque, société financière à bilan | marge d'intérêts et commissions, frais de fonctionnement, coût du risque, résultat avant impôt, impôt, résultat net |
| Assureur | prestations et sinistres, frais, résultat avant impôt, impôt, résultat net |
| Société en perte | ce qui est entré (chiffre d'affaires, perte à combler) et ce qui a été dépensé |

- Une ligne « (solde) » est la différence de deux lignes publiées. Une ligne absente chez Yahoo raccourcit le schéma, elle n'est jamais
  devinée. Les montants sous 0,2 % du chiffre d'affaires ne sont pas dessinés.
- La répartition par activité vient de la publication de la société, lue par la session avec preuve. Elle n'est montrée que si sa
  somme fait 90 à 102 % du chiffre d'affaires de la période ; le reste est « Autres (solde) ». Sinon, seul le total est dessiné.

## Valeur

1. **Coût du capital.** Prime de risque = rendement attendu du marché à long terme (8,5 % dollar, 8,0 % euro, hypothèses) −
   taux à dix ans du jour, plancher 3 %. Bêta = moyenne du bêta de Blume du titre et du bêta de son fonds sectoriel.
2. **Trois scénarios par règle** (25/50/25 %). Croissance du consensus, puis retour vers le long terme, plus rapide quand la
   croissance est haute ; marge : moitié du chemin vers la médiane du titre ; Bear et Bull : bornes du consensus, dispersion
   passée de la croissance et de la marge, choc d'un écart-type pour Bear.
3. **Valeur intrinsèque** : flux après rémunération en actions, actualisés au CMPC. Banque, assureur, société à bilan : résultat
   résiduel (fonds propres + profits excédentaires), ni flux ni valeur d'entreprise. Flux négatifs un exercice sur deux :
   résultat résiduel à la place, poids réduit, dit dans le rapport. Société en perte ou foncière : méthode écartée, avec la
   raison ; pour une société en perte, la marge que le cours exige.
4. **Valeur relative** : PER prévisionnel et VE/EBITDA contre la médiane des pairs, PER du titre contre sa propre médiane ; la
   moitié de l'écart est tenue pour une anomalie. Société en perte : VE/chiffre d'affaires.
5. **Fourchette** : moyenne 50/50 des deux méthodes par scénario, milieux Bear-Base et Base-Bull ; valeur intrinsèque ramenée
   entre 0,5 et 2 fois le cours, borne imprimée. DCF inverse : croissance, marge et rendement que le cours suppose.

## Scores

Six scores de 0 à 10 (qualité, croissance, valorisation, bilan, tendance, risque). Chaque critère est linéaire entre deux
bornes de `[equity.scores]` ; formule, valeur, bornes, note et poids sont imprimés. Une donnée absente baisse la confiance,
pas le score.

## Règle de notation (`[equity.rating]`)

1. Rendement attendu à douze mois = (1 + Ke) × (1 + 0,5 × (juste valeur / cours − 1)) − 1 : la moitié de l'écart se referme en
   un an (hypothèse).
2. BUY demande deux lignes : rendement attendu supérieur au coût des fonds propres d'au moins 5 points, et cours sous la borne
   basse de la fourchette.
3. SELL demande l'inverse : 5 points en dessous, et cours au-dessus de la borne haute. Sinon HOLD.
4. Porte qualité (BUY seulement) : qualité ≥ 4, bilan ≥ 3, données suffisantes, société bénéficiaire.
5. Porte dégradation (BUY seulement) : moins de trois signes (ventes, marge, encaissement, créances, stocks, dette, actions,
   consensus ; ROE et solvabilité pour une banque).
6. Porte risque (BUY seulement) : score de risque ≥ 2, pas de volatilité à la fois ≥ 60 % et ≥ 1,6 fois sa médiane de trois
   ans, dette nette ≤ 5 fois l'EBITDA, intérêts couverts 1,5 fois.
7. Un SELL de prix doit être confirmé : qualité < 5, ou deux signes de dégradation, ou tendance < 4 ; sinon HOLD.
8. Quatre signes de dégradation et un cours qui n'est pas sous la juste valeur : SELL.
9. Hystérésis : une note de moins d'un an est gardée avec 3 points de rendement et 5 % de cours de marge ; une porte fermée
   l'emporte.
10. Confiance : points de doute comptés par règle (élevée jusqu'à 1, moyenne jusqu'à 3, faible au-delà). Données bloquantes ou
    aucune méthode : pas de note.

Le rapport imprime les lignes qui ont décidé, les cours où la note changerait, les conditions qui invalideraient les
scénarios, l'horizon et le prochain catalyseur.

Calibrage : les paramètres ont été fixés sur des principes, puis contrôlés une fois sur 40 grandes sociétés (33 HOLD, 4 SELL,
3 BUY ; médianes rapportées au cours : intrinsèque 0,82, relative 1,00, fourchette 0,90). Aucun n'a été ajusté sur un
rendement passé ; la règle n'a pas d'historique vérifié.

## Registre et newsletter

`ledger/equity_ratings.jsonl` : ajout seul, chaque ligne porte l'empreinte de la précédente ; un passé réécrit arrête tout.
Seule une étude réelle (pas `--data`, pas `--asof`) y entre, une fois par clôture. `--score` mesure chaque note échue à 1, 3, 6
et 12 mois contre l'indice et le fonds sectoriel, avec des cours postérieurs à la note.

Bloc « Equity Research » de la partie 5 de la newsletter : `ledger.coverage(ledger.load(dossier), jour)` rend une ligne par
société (nom, note, confiance, cours, fourchette, date, changement depuis la note précédente). Le rendu dans la newsletter
reste à brancher.

## Textes par l'IA

Avec un modèle d'API ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §3 ter et §4), aucun fichier n'est échangé : le modèle choisit dans une
liste de titres (dépôts à la SEC pour une société américaine, presse et communiqués des cent derniers jours), le code ouvre
les pages, le modèle les lit, puis rédige. Pour une société européenne, il n'a pas les documents officiels : la session
Claude, qui parcourt le web, reste meilleure.

Avec la session, même échange de fichiers que la newsletter. Deux ordres : `research_press` (questions sur la société, pages lues, extraits
courts) puis `write_equity` (thèse, moteurs, changements, catalyseurs, risques, ce qui changerait la lecture). Un texte ne cite
que les chiffres de ses références : faits prouvés (`F…`) ou phrases imprimées par le code (`QT…`). Les mots BUY, HOLD et SELL,
un chiffre sans preuve ou une formulation de conseil font refuser l'élément. Sans IA, le rapport sort avec la liste des
textes absents.

## NVDA : différences avec l'étude historique (clôture du 27/11/2026, 150,49 $)

| | Étude historique | Méthode générale | Pourquoi |
|---|---|---|---|
| Note | HOLD, écrite dans le code | HOLD, confiance moyenne | raisons différentes (ci-dessous) |
| Juste valeur | 151 $ (DCF 130, multiples 171) | 161 à 290 $, centre 226 $ (intrinsèque 240, relative 211) | lignes suivantes |
| Coût des fonds propres | 12,7 % (prime 4,5 %) | 11,1 % (prime 3,6 % = 8,5 % − 4,94 %) | prime liée au taux du jour |
| CMPC | 12,6 %, ± 1 point selon le scénario | 11,0 %, le même partout | le risque est dans les flux, pas compté deux fois |
| Chiffre d'affaires Base | −15 % saisi après l'exercice 2028 | 726 Md$ en 01/2028 (consensus), puis 927 et 1 057 | retour par règle, sans saisie |
| Flux Base | marge de flux saisie, 42 % puis 32 % | marge 61 % × conversion 78 à 83 % | médianes du titre |
| Croissance à long terme | 3,0 % | 3,5 % (taux à dix ans − 1 point, plafonné) | règle commune |
| Bear | 46 $ | 71 $ | consensus bas, puis choc de −30 points |
| Multiples | PER saisis 9 / 12,5 / 16 | pairs et histoire, rapports bornés à 2, moitié gardée | rien n'est saisi |
| Scores | qualité 9,0, croissance 8,0, gouvernance 3,0 : saisis | qualité 6,3, croissance 10,0, valorisation 9,1, bilan 9,8, tendance 3,3, risque 2,8 | chaque critère a sa formule |
| Seuils | 115-125, 190-205, 110 saisis | BUY jusqu'à 167 $, SELL au-dessus de 380 $ | calculés |
| ROIC | 67,7 / 100,6 / 87,3 % | 65,8 / 98,6 / 85,9 % | dette de Yahoo, locations comprises |

Identiques : cours, taux, comptes annuels, trimestre déduit (115,85 Md$), RSI, MACD, ATR, volatilité, flux de volume, PER sur
douze mois (17,9 contre une médiane de 51,9). **Pourquoi la note reste HOLD** : les deux lignes de prix donnent BUY (+38,8 % attendu
contre 11,1 % exigé), mais la porte risque est fermée, la volatilité sur 60 séances (77 %) valant 1,9 fois sa médiane de trois
ans. L'ancienne étude tenait HOLD parce que son DCF était sous le cours. Le rapport historique décrit le départ du directeur
général ; il a été rétabli le 23/11/2026, ce que la hausse de 31,5 % de cette séance traduit.

## Limites

- Yahoo : quatre exercices, retraités ; consensus non daté ; tableaux trimestriels parfois absents (Europe) ou incohérents
  (banques) ; ratio réglementaire des banques absent.
- La valeur intrinsèque dépend du rendement attendu du marché, de la croissance et de la marge de long terme : des hypothèses.
  Sur l'échantillon elle penche sous le cours, d'où l'exigence d'une confirmation avant SELL.
- La valeur relative part du cours et ne dit rien du niveau général du marché.
- Minoritaires estimés ; participations, retraites et financement captif non séparés ; foncières sans valeur intrinsèque.
- Pairs pris dans l'industrie de Yahoo, qui peut mêler des métiers ; `--peers` ou `[equity.peers]` les impose.
- Aucune prévision propre : le consensus fait les deux premières années.
