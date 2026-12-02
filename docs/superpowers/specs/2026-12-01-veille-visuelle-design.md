# Veille Market Intelligence plus claire et plus visuelle — conception

> **Document historique** (conception d'une étape passée). État actuel : [ARCHITECTURE.md](../../ARCHITECTURE.md).

- Date : 1er décembre 2026
- Statut : brouillon, à approuver par l'utilisateur
- Référence visuelle validée par l'utilisateur : la maquette du 1er décembre (4 pages, données réelles de l'édition du jour), produite hors dépôt.
- Inspirations données par l'utilisateur : l'édition ChatGPT du 1er décembre (rédaction par thème, page de garde) et le rapport NVIDIA de `equity_research/` (couleurs, encadrés, graphiques).

## Intention

L'utilisateur lit la veille chaque matin. Il veut comprendre la situation en quelques secondes, puis pouvoir approfondir :

- des **couleurs** qui distinguent hausses et baisses ;
- des **repères visuels rapides** (tuiles, pastilles, barres, frise) ;
- le **rendez-vous important du jour** et les **valeurs à suivre** dans la journée ;
- un texte **rédigé par thème**, plus clair que les lignes « FACT : … [codes] » actuelles.

La méthode de recherche ne change pas. Seules changent la présentation et les champs qui la nourrissent.

## Objectifs

1. Générer le PDF selon la maquette validée :
   - une page 1 « L'essentiel » ;
   - puis les sept sections de la méthode, dans le même ordre.
2. Appliquer la règle de données choisie par l'utilisateur (option 1). Pour chaque instrument, on retient la **dernière observation datée avant le cutoff** :
   - la valeur du matin (séance asiatique, par exemple) quand une source datée la donne ;
   - sinon, la clôture ou la référence officielle.

   Le statut est toujours écrit en clair.
3. Produire la **version texte** (`market_intelligence.md`) par le code, à partir des mêmes données que le PDF. Elle n'est plus rédigée à la main.
4. Mettre à jour le prompt du dépôt, le gabarit d'espace de recherche, l'exemple de démonstration et la tâche planifiée, pour que l'édition de chaque matin remplisse les nouveaux champs.

## Non-objectifs

- Pas de mini-courbes d'historique : elles demanderaient de relever et de vérifier une soixantaine de chiffres de plus chaque matin.
- Pas de section « sensibilités du portefeuille » construite à partir d'anciennes captures IBKR.
- Pas de changement de `docs/METHODE_WEB_DU_VENDREDI.md`, du registre des sources ni des interdictions :
  - aucune API, clé, compte ou connecteur ;
  - aucun accès IBKR ;
  - aucun ordre.
- Pas de nouvelle dépendance Python.

## Anti-objectifs (échec même si « ça marche »)

- Un chiffre ou une heure inventés pour remplir une tuile ou la frise.
- Une couleur qui porte seule le sens : chaque hausse ou baisse a aussi une flèche et un signe.
- Une heure non vérifiée présentée comme vérifiée.
- Une « valeur à suivre » formulée comme une recommandation d'achat ou de vente.
- Un PDF qui ne se génère plus sur la CI Linux faute de police.

## Approches considérées

| Option | Description | Décision |
|---|---|---|
| A | Garder reportlab et dessiner les visuels en vectoriel (tuiles, pastilles, barres, frise) | **Retenue** : aucune dépendance nouvelle, rendu net à l'impression, maquette déjà faite ainsi |
| B | Graphiques matplotlib insérés en images, comme le rapport NVIDIA | Écartée : dépendance lourde pour des visuels simples ; utile seulement avec un historique |
| C | Page HTML/CSS convertie en PDF par un navigateur | Écartée : la plus libre en design, mais fragile pour une tâche qui tourne seule à 8h et sur la CI |

L'utilisateur a laissé le choix technique à Claude.

## Contenu du PDF (référence : la maquette)

### Bandeau et pied de page

- **Page 1** :
  - bandeau bleu nuit avec « MARKET INTELLIGENCE » ;
  - date en toutes lettres (« Mardi 1er décembre 2026 · édition de 8h00, heure de Paris ») ;
  - période couverte, calculée depuis `edition.period_start` ;
  - mention « Recherche web publique · aucune connexion IBKR · aucun ordre ».
- **Pages suivantes** : rappel « MARKET INTELLIGENCE · date · 8h00 Paris » en haut ; avertissement et numéro de page en bas.
- **Édition `synthetic=true`** : une étiquette rouge « DONNÉES FICTIVES » remplace l'étiquette « MAQUETTE ».

### Page 1 « L'essentiel »

1. **Diagnostic du matin** : 3 à 5 phrases, sur fond clair avec liseré bleu. Il ne contient que des faits ou des explications attribuées présents dans les sections 1 et 3, et aucune hypothèse.
2. **Météo des marchés** : 7 pastilles calculées par le code à partir du tableau (voir « Règles de calcul »).
3. **Les 12 marchés suivis** : une tuile par instrument, sur une grille de 4 × 3. Chaque tuile montre :
   - le nom ;
   - la valeur en grand ;
   - la variation colorée avec sa flèche ;
   - la variation absolue, si elle est fournie ;
   - le libellé de statut (« Clôture 30/11 », « Asie 01/12 07:45 », « Fixing BCE 30/11 »…) ;
   - un liseré de couleur selon le sens.
4. **Ce matin avant 8h** (facultatif) : jusqu'à 6 pastilles (indices asiatiques, contrats à terme…), chacune sourcée et datée.
5. **Le rendez-vous clé du jour** : encadré ambre avec trois rubriques :
   - **quand** : heure de Paris, ou « à vérifier » ;
   - **pourquoi** ;
   - **à regarder**, marqué comme hypothèse.
6. **Valeurs à suivre aujourd'hui** : de 0 à 6 lignes, chacune avec la société, la variation ou le fait et la raison. Mention fixe : « Points de vigilance, pas des recommandations. »

### Pages suivantes : les sept sections

1. **Synthèse exécutive** :
   - les faits sont regroupés par thème, avec un intitulé en gras (« Actions. », « Taux et dollar. »…) ;
   - les explications attribuées sont précédées de l'étiquette « LECTURE ATTRIBUÉE » ;
   - les hypothèses sont en italique, avec l'étiquette « HYPOTHÈSE » ;
   - chaque paragraphe se termine par des liens nommés vers ses sources, une seule fois par organisme.
2. **Tableau des marchés** :
   - deux graphiques en barres divergentes : variations en %, et taux en points de base, chacun sur son propre axe ;
   - le tableau à en-tête bleu nuit (instrument, niveau, variation colorée, statut, source cliquable) ;
   - une légende sur la non-simultanéité des observations et la signification du gris ;
   - un encadré « À savoir sur ces chiffres » construit à partir des `notes` des instruments.
3. **Analyse macroéconomique et financière** : des sous-parties titrées (champ `section`), avec les mêmes étiquettes et liens que la section 1.
4. **Trois risques** : une carte par risque, avec :
   - le numéro et le titre ;
   - les déclencheurs ;
   - le scénario défavorable (fond rouge pâle, ▼) et le scénario de détente (fond vert pâle, ▲) ;
   - « Ce qui changerait la lecture ».

   La section se termine éventuellement par le « signal transversal à surveiller », présenté comme une hypothèse.
5. **Agenda** :
   - une frise sur 9 jours à partir de la date d'édition, avec week-ends grisés et le rendez-vous clé en ambre ;
   - les 3 événements prioritaires, avec une pastille « Heure vérifiée » en vert ou « Heure à vérifier » en ambre.
6. **Sources consultées** : regroupées par type (officielles, presse et agences, agrégateurs, calendriers, autres) ; chaque entrée donne l'organisme en gras et un titre cliquable.
7. **Portefeuille IBKR** : encadré avec la phrase obligatoire « Portefeuille IBKR non accessible pour cette édition ». L'affichage d'un portefeuille `verified` reste celui d'aujourd'hui, mis au nouveau style.

## Données : snapshot version 0.2

Le snapshot gagne un champ `schema_version: "0.2"`. Un snapshot sans ce champ est traité comme 0.1 :

- il reste valide ;
- le PDF omet alors les blocs qui lui manquent (diagnostic, rendez-vous clé, valeurs à suivre, bande du matin) ;
- les éditions déjà produites restent donc régénérables.

En version 0.2, les blocs marqués « obligatoire » ci-dessous sont exigés par le validateur.

| Champ | Contenu | Règle de validation |
|---|---|---|
| `diagnostic` (obligatoire) | `{text, source_ids}` ; `**gras**` autorisé | texte non vide ; au moins une source connue |
| `markets[].change_value` | variation principale, nombre ou `null` | nombre si la valeur existe et qu'une base comparable existe ; sinon `null`, avec `comparison_basis` qui explique pourquoi |
| `markets[].change_unit` | `"%"` ou `"pb"` | obligatoire si `change_value` est renseigné ; `"pb"` pour les quatre taux |
| `markets[].change_abs`, `change_abs_unit` | variation absolue facultative (`"pts"`, `"USD"`, `""`) | nombre si présent |
| `markets[].status_label` | libellé court en clair | facultatif ; sinon dérivé de `status` et `asof` |
| `morning[]` | `{label, value_text, change_value, change_unit, note, asof, source_ids}` | au plus 6 éléments ; source connue et `asof` avant le cutoff ; aucun des 12 instruments du tableau (voir « Règle de l'option 1 ») |
| `key_event` (obligatoire) | `{event_index, why, watch}` : désigne l'un des 3 `events` | `event_index` vaut 0, 1 ou 2 ; `why` et `watch` non vides. Titre, date, heure, statut de vérification et sources viennent de l'événement désigné |
| `watchlist[]` | `{name, move_text, direction, reason, source_ids}` | au plus 6 ; source connue ; `direction` vaut -1, 0 ou 1 ; aucun mot de recommandation (voir plus bas) |
| `summary[].theme` | intitulé de thème pour les faits | facultatif |
| `macro[].section` | titre de sous-partie | facultatif ; sinon « Autres faits » |
| `risks[].trigger`, `risks[].invalidation` | déclencheurs, et ce qui changerait la lecture | obligatoires en 0.2 |
| `cross_signal` | hypothèse transversale | facultatif |
| `events[].date` | date `YYYY-MM-DD` de chaque événement | obligatoire en 0.2 ; il y a toujours exactement 3 événements |
| `agenda[]` | autres rendez-vous pour la frise `{date, title, when, time_verified, source_ids}` | au plus 5 ; mêmes règles que les événements |
| `sources[].kind` | `official`, `press`, `aggregator`, `calendar` | facultatif ; sinon classé dans « Autres » |
| `edition.produced_at` | heure réelle de fin de recherche | facultatif ; affichée si présente |

Les champs actuels restent inchangés :

- `markets[].change` (texte libre) reste accepté et sert de repli quand `change_value` est absent ;
- les règles actuelles (cutoff, HTTPS, sources, 12 instruments, 3 risques, 3 événements, IBKR) continuent de s'appliquer.

**Garde-fou « pas de recommandation »** (choix de Claude) :

- **Champs contrôlés** : `watchlist[].reason`, `key_event.why` et `key_event.watch`.
- **Expressions rejetées** : recherche par mots entiers, sans tenir compte de la casse ni des accents :
  - acheter, achetez, achète, vendre, vendez, vends ;
  - « à l'achat », « à la vente » ;
  - renforcer, alléger ;
  - buy, sell (mais pas « sell-off ») ;
  - recommand….
- **Expressions courantes acceptées**, chacune vérifiée par un test : « pouvoir d'achat », « indice des directeurs d'achat », « rachat d'actions », « sell-off », « ventes ».

**Rendez-vous clé** (choix de Claude) :

- Il désigne toujours l'un des trois événements prioritaires, dessiné une seule fois, en ambre, sur la frise.
- Son titre dépend de la date :
  - « Le rendez-vous clé du jour » si l'événement tombe le jour de l'édition ;
  - « Le prochain rendez-vous clé » sinon. Une journée calme ou un jour férié ne bloque donc pas l'édition.

## Règle de l'option 1 (choix de Claude, conforme à la méthode)

- **Valeur affichée** : la dernière observation datée avant le cutoff. C'est la valeur du matin quand une source datée la donne **avec sa variation**, et cette variation doit se rapporter à la clôture précédente de la même série.
- **Variation** (`change_value`) : on reprend celle que publie la source, avec attribution, comme le prévoit déjà la méthode (« reprendre la variation publiée avec attribution »).
- **Repli** : si la source du matin ne donne pas de variation comparable, la tuile garde la clôture ou la référence officielle avec sa variation. La valeur du matin va alors dans les `notes` de l'instrument. Ainsi, la page 1 reste colorée et une baisse de la veille ne disparaît pas.
- **Bande « Ce matin avant 8h »** : elle ne reprend aucun des 12 instruments du tableau. Elle sert aux autres marchés : indices asiatiques, contrats à terme sur indices, etc.
- **Seuil des éléments de cette bande** : il est déduit de l'unité, soit 0,25 % pour `%` et 2 pb pour `pb`.

## Règles de calcul (déterministes, dans le code)

### Sens d'une variation

- **Hausse** si la variation est supérieure ou égale au seuil, **baisse** si elle est inférieure ou égale à son opposé, **stable** strictement entre les deux, comme dans la maquette.
- Seuils :
  - actions : 0,25 % ;
  - taux : 2 pb ;
  - EUR/USD : 0,20 % ;
  - or et pétrole : 0,30 %.
- La légende du tableau rappelle que le gris signifie « variation inférieure au seuil ».

### Couleurs

| Sens | Texte | Barres, liserés, flèches | Fond |
|---|---|---|---|
| Hausse (▲) | `#15803d` | `#16a34a` | `#e9f7ee` |
| Baisse (▼) | `#b91c1c` | `#dc2626` | `#fdeeee` |
| Stable (►) | `#6b6a66` | `#9b9a95` | `#f2f2f0` |

- **Structure** : bleu nuit `#13243C` et bleu `#1757ac`.
- **Rendez-vous clé** : ambre `#f59e0b`, texte `#b45309`.
- **Étiquettes** : sarcelle `#0f766e` pour les lectures attribuées, violet `#6d28d9` pour les hypothèses.

### Météo des marchés

Chaque pastille prend la moyenne des variations disponibles de son groupe. Dans la maquette, la pastille des taux américains ne reprenait que le 2 ans ; on retient ici la moyenne du 2 ans et du 10 ans, qui affiche les deux variations. Le 1er décembre, cela donne +2 pb, donc une hausse, comme dans la maquette.

| Pastille | Instruments |
|---|---|
| Actions US | S&P 500, Nasdaq 100 |
| Actions Europe | CAC 40, Euro Stoxx 50 |
| Taux US | 2 et 10 ans |
| Taux allemands | 2 et 10 ans |
| Euro/dollar | EUR/USD |
| Or | or |
| Pétrole | Brent, WTI |

La pastille affiche le sens et les variations qui la composent. Si aucun instrument du groupe n'a de variation, elle indique « Indisponible ».

### Format français

- espace insécable U+00A0 entre milliers et devant `%`, `pb`, `$` ;
- virgule décimale ;
- signe moins typographique « − » ;
- dates en toutes lettres, sans dépendre de la langue du système.

reportlab coupe les lignes sur l'espace fine U+202F : il ne faut pas l'utiliser dans les paragraphes.

## Polices

On essaie les polices dans cet ordre :

1. Segoe UI (Windows, le poste de l'utilisateur) ;
2. DejaVu Sans (Linux, CI) ;
3. Helvetica en dernier recours.

Avec Helvetica, les flèches ▲▼► sont dessinées en formes vectorielles dans les éléments dessinés, et remplacées par « + », « − » ou « = » dans le texte. Le PDF doit se générer dans tous les cas. La CI installe `fonts-dejavu-core` pour couvrir le cas Linux.

## Version texte

La CLI écrit `reports/D/market_intelligence.md` à côté du PDF et du JSON, à partir des mêmes données de présentation :

- elle commence par `MARKET INTELLIGENCE — D — HH:MM Europe/Paris`, comme l'exige le prompt ;
- elle contient le diagnostic, la météo, la bande du matin, le rendez-vous clé, les valeurs à suivre et les sept sections ;
- les flèches et les signes y figurent, mais pas les couleurs.

## Prompt, gabarit et tâche planifiée

- **`prompts/market_intelligence_fr.md`** :
  - règle de données de l'option 1 ;
  - nouveaux blocs à remplir ;
  - consignes de rédaction : thèmes, phrases courtes, explications attribuées, aucune recommandation ;
  - liste des contrôles de la page 1.
- **`tools/new_research_workspace.py`** : génère un snapshot 0.2 vierge, toujours `synthetic=true` et sans aucune valeur.
- **`examples/demo_snapshot.json`** : passe en 0.2, avec des données fictives et `synthetic=true`.
- **`docs/QUALITY_CHECKLIST.md`** : trois contrôles en plus :
  - la page 1 est cohérente avec le tableau ;
  - aucune recommandation ;
  - flèche et signe sont présents partout où il y a une couleur.
- **README et README_FR** : une phrase sur la nouvelle mise en page et sur la version texte générée.
- **Tâche planifiée** (hors dépôt) :
  - l'étape 4 remplit le snapshot 0.2 ;
  - l'étape 7 copie le `.md` généré au lieu de le rédiger ;
  - l'étape 6 vérifie en priorité la page 1.

## Bascule de la tâche de 8h (choix de Claude)

- La tâche planifiée fait `git switch main && git pull --ff-only` chaque matin. **La fusion sur `main` et la mise à jour de son `SKILL.md` (hors dépôt) doivent donc se faire ensemble**, dans la même session et avant le passage suivant (vers 8h14).
- Ce chantier inclut la modification du `SKILL.md`. Une copie de l'ancienne version est gardée hors dépôt.
- **La fusion se fait uniquement avec l'accord explicite de l'utilisateur.**
- Avant la fusion, on fait un essai à blanc : le snapshot réel du 1er décembre, converti à la main en version 0.2, doit produire un PDF et un `.md` corrects.
- **Retour arrière** : annuler le commit de fusion (`git revert -m 1`) et remettre l'ancien `SKILL.md`.
- La première édition au nouveau format est vérifiée après son passage : fichiers dans le Drive et PDF relu.

## Contraintes

- Python 3.11 minimum (CI en 3.11, poste en 3.13) ; seule dépendance : `reportlab>=4.2,<5`.
- Aucun chemin local de l'utilisateur dans le dépôt public.
- Aucune édition réelle commitée.
- Les commits utilisent l'adresse noreply GitHub du compte.
- Le travail se fait sur la branche `feat/veille-visuelle`, dans un worktree séparé. La copie utilisée par la tâche de 8h reste sur `main` tant que la pull request n'est pas fusionnée.

## Laissé au développeur

- Le découpage en modules. Une piste : un module de formatage, un modèle de présentation commun au PDF et au texte, le rendu PDF et le rendu texte.
- Les dimensions exactes, à condition de rester fidèle à la maquette.
- Le comportement quand un texte est trop long pour sa tuile ou son encadré : il est réduit ou tronqué avec « … », jamais superposé.
- Les tests, à condition de couvrir au minimum :
  - les nouvelles règles de validation ;
  - le formatage français et les seuils ;
  - la météo ;
  - la génération PDF et texte à partir d'un snapshot 0.2 et d'un snapshot 0.1 ;
  - le repli de police.

## Vérification

- Tests unitaires verts en local et sur la CI (Linux).
- Snapshot de démonstration 0.2 : PDF et `.md` générés, puis PDF relu page par page.
- Snapshot réel du 1er décembre (0.1) : il se régénère sans erreur.
- Comparaison visuelle avec la maquette validée : page 1 et une page de chaque section.
