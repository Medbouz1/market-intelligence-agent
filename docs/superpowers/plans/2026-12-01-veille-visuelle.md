# Veille Market Intelligence plus claire et plus visuelle — plan d'exécution

> **Document historique** (plan d'exécution d'une étape passée). État actuel : [ARCHITECTURE.md](../../ARCHITECTURE.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Générer chaque matin un PDF fidèle à la maquette validée (page 1 « L'essentiel » puis les sept sections) et une version texte produite par le code, à partir d'un snapshot 0.2 rétrocompatible avec 0.1.

**Architecture:** Le moteur valide le snapshot (0.1 ou 0.2) et produit le rapport JSON. Un modèle de présentation commun (`view.py`) transforme ce rapport en blocs prêts à afficher. Deux rendus le consomment : `pdf.py` (reportlab, visuels vectoriels de `pdf_widgets.py`) et `markdown.py`. Le formatage français et les seuils vivent dans `fmt.py`, les polices dans `fonts.py`.

**Tech Stack:** Python ≥ 3.11 (bibliothèque standard, `zoneinfo`), reportlab 4.x, unittest.

**Spec:** [docs/superpowers/specs/2026-12-01-veille-visuelle-design.md](../specs/2026-12-01-veille-visuelle-design.md)

**Référence visuelle :** la maquette validée du 1er décembre (script et PDF hors dépôt ; l'exécutant reçoit leur emplacement au lancement). Les dimensions, tailles de police et la disposition de la page 1 et des sections reprennent celles de la maquette.

## Global Constraints

- Python 3.11 minimum : la CI tourne en 3.11, le poste en 3.13. **Aucune f-string qui réutilise ses propres guillemets à l'intérieur** (syntaxe 3.12) ni autre syntaxe postérieure à 3.11.
- Seule dépendance : `reportlab>=4.2,<5` ; `pyproject.toml` ne change pas.
- Inchangés : `docs/METHODE_WEB_DU_VENDREDI.md`, `SOURCES_REGISTRY.md`, `docs/SOURCES.md`.
- Aucune API, clé, compte, connecteur ; aucun accès IBKR ; aucun ordre.
- Aucun chemin local de l'utilisateur, aucune édition réelle (`research/`, `reports/`) dans le dépôt.
- Commits sur `feat/veille-visuelle` dans le worktree, identité passée commande par commande : `git -c user.name=Medbouz1 -c user.email=<adresse noreply du compte> commit …`, message terminé par `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Espace insécable U+00A0 (jamais U+202F) ; signe moins U+2212 ; virgule décimale.
- Couleurs exactes :
  - hausse `#15803d` / `#16a34a` / `#e9f7ee` ;
  - baisse `#b91c1c` / `#dc2626` / `#fdeeee` ;
  - stable `#6b6a66` / `#9b9a95` / `#f2f2f0` ;
  - structure `#13243C`, `#1757ac` ;
  - ambre `#f59e0b` (texte `#b45309`, fond `#fff6e3`) ;
  - sarcelle `#0f766e`, violet `#6d28d9`.
- Seuils (hausse si ≥ seuil, baisse si ≤ −seuil, stable entre les deux) : actions 0,25 % ; taux 2 pb ; EUR/USD 0,20 % ; or et pétrole 0,30 % ; bande du matin 0,25 % pour `%` et 2 pb pour `pb`.
- Une couleur ne porte jamais seule le sens : flèche (▲ ▼ ►) et signe partout où il y a une couleur.
- Le code ne calcule jamais une variation de marché à partir de deux valeurs ; il n'affiche que `change_value` fourni (la moyenne de la météo est le seul agrégat calculé).
- Textes fixes, à reprendre tels quels :
  - « Portefeuille IBKR non accessible pour cette édition » ;
  - « Points de vigilance, pas des recommandations. » ;
  - « DONNÉES FICTIVES » ;
  - « Le rendez-vous clé du jour » / « Le prochain rendez-vous clé » ;
  - « Recherche web publique · aucune connexion IBKR · aucun ordre ».
- Tests : `PYTHONPATH=src python -B -m unittest discover -s tests -v`, où `python` est un interpréteur disposant de reportlab et de `tzdata` (l'environnement virtuel de la copie principale du dépôt). `-B` évite d'écrire des caches dans le dépôt.

## Review Focus

1. **Syntaxe postérieure à 3.11** qui passe en local (3.13) et casse la CI : vérifiée par l'exécution CI de la tâche 9, avant toute fusion.
2. **Texte du snapshot contenant `<`, `>` ou `&`** (titres de sources, « S&P 500 », URL avec `&`) : le PDF doit se générer et afficher le texte littéral. Test en tâche 6.
3. **Texte trop long** (nom de marché, libellé de statut, titre d'événement sur la frise, ligne de la bande du matin) : réduit puis tronqué avec « … », jamais superposé ni débordant. Tests en tâches 5 et 6.
4. **Heures dans d'autres fuseaux** (clôture à New York en −05:00, séance asiatique en +09:00) : affichage et « jour de l'édition » toujours calculés en heure de Paris. Tests en tâches 1 et 4.
5. **Confusion d'unité** (0,65 % saisi 65, ou des pb saisis en %) : l'unité est contrôlée par instrument et une variation inhabituelle déclenche un avertissement. Test en tâche 2.

---

### Task 1: Formatage français, instruments et seuils

**Files:**
- Create: `src/market_intelligence/fmt.py`
- Test: `tests/test_fmt.py`

**Interfaces:**
- Consumes: `engine.MARKETS`.
- Produces :
  - constantes `NB = "\u00a0"`, `MINUS = "\u2212"`, `PARIS = ZoneInfo("Europe/Paris")` ;
  - `Instrument(NamedTuple)` : `label: str, decimals: int, unit: str, change_unit: str, threshold: float, abs_decimals: int, group: str` ;
  - `INSTRUMENTS: dict[str, Instrument]`, clés = codes de `MARKETS` ;
  - `WEATHER_GROUPS: tuple[str, ...]` ;
  - `number(x: float, decimals: int, sign: bool = False) -> str` ;
  - `change_text(value: float, unit: str) -> str` (2 décimales pour `%`, 0 pour `pb`) ;
  - `abs_text(value: float, unit: str, decimals: int) -> str` (`"pts"` → « pts », `"USD"` → « $ », `""` → rien) ;
  - `direction(value: float | None, threshold: float) -> int | None` ;
  - `morning_threshold(unit: str) -> float` ;
  - `typo(text: str) -> str` (texte brut, sans échappement) ;
  - `to_paris(iso: str) -> datetime`, `edition_day(asof: str) -> date` ;
  - `date_long(d: date) -> str`, `date_words(d: date) -> str`, `day_label(d: date) -> str`, `month_abbr(d: date) -> str`, `hour_text(dt: datetime) -> str` ;
  - `status_text(status: str, asof: str | None) -> str`.

Valeurs de `INSTRUMENTS` (libellé, décimales, unité affichée, unité de variation, seuil, décimales absolues, groupe) :

| Code | Valeurs |
|---|---|
| S&P 500, Nasdaq 100 | même libellé, 2, `""`, `%`, 0.25, 2, « Actions US » |
| CAC 40, Euro Stoxx 50 | même libellé, 2, `""`, `%`, 0.25, 2, « Actions Europe » |
| UST 2Y / UST 10Y | « Treasury 2 ans » / « Treasury 10 ans », 2, `%`, `pb`, 2, 0, « Taux US » |
| Bund 2Y / Bund 10Y | « Bund 2 ans » / « Bund 10 ans », 2, `%`, `pb`, 2, 0, « Taux allemands » |
| EUR/USD | « EUR/USD », 4, `""`, `%`, 0.20, 4, « Euro/dollar » |
| Gold | « Or », 2, `$/oz`, `%`, 0.30, 2, « Or » |
| Brent, WTI | même libellé, 2, `$/b`, `%`, 0.30, 2, « Pétrole » |

`WEATHER_GROUPS = ("Actions US", "Actions Europe", "Taux US", "Taux allemands", "Euro/dollar", "Or", "Pétrole")`.

- [ ] **Step 1: Write the failing tests** in `tests/test_fmt.py`

```python
NB, M = "\u00a0", "\u2212"

def test_number(self):
    self.assertEqual(number(7344.73, 2), "7" + NB + "344,73")
    self.assertEqual(number(0.65, 2, sign=True), "+0,65")
    self.assertEqual(number(-0.0063, 4, sign=True), M + "0,0063")
    self.assertEqual(number(0, 0, sign=True), "0")

def test_change_and_abs_text(self):
    self.assertEqual(change_text(5, "pb"), "+5" + NB + "pb")
    self.assertEqual(change_text(-0.58, "%"), M + "0,58" + NB + "%")
    self.assertEqual(abs_text(47.24, "pts", 2), "+47,24" + NB + "pts")
    self.assertEqual(abs_text(-0.68, "USD", 2), M + "0,68" + NB + "$")
    self.assertEqual(abs_text(-0.0063, "", 4), M + "0,0063")

def test_direction_thresholds(self):
    self.assertEqual(direction(0.25, 0.25), 1)
    self.assertEqual(direction(-0.25, 0.25), -1)
    self.assertEqual(direction(0.249, 0.25), 0)
    self.assertEqual(direction(-0.07, 0.25), 0)
    self.assertEqual(direction(2, 2), 1)
    self.assertEqual(direction(0.1 + 0.15, 0.25), 1)   # tolérance flottante
    self.assertIsNone(direction(None, 0.25))

def test_typo(self):
    self.assertEqual(typo("S&P 500 à 7 344,73, +0,65 %"), "S&P 500 à 7" + NB + "344,73, +0,65" + NB + "%")
    self.assertEqual(typo("1 000 000 $ et +5 pb."), "1" + NB + "000" + NB + "000" + NB + "$ et +5" + NB + "pb.")

def test_dates(self):
    self.assertEqual(date_long(date(2026, 12, 1)), "Mardi 1er décembre 2026")
    self.assertEqual(date_long(date(2026, 11, 30)), "Lundi 30 novembre 2026")
    self.assertEqual(date_words(date(2026, 11, 30)), "lundi 30 novembre")
    self.assertEqual(day_label(date(2026, 12, 5)), "sam. 5")
    self.assertEqual(month_abbr(date(2026, 12, 4)), "DÉC.")
    self.assertEqual(hour_text(datetime(2026, 12, 4, 14, 30)), "14h30")

def test_paris_time(self):
    self.assertEqual(edition_day("2026-12-01T08:00:00+01:00"), date(2026, 12, 1))
    self.assertEqual(status_text("close", "2026-11-30T16:00:00-05:00"), "Clôture 30/11")
    self.assertEqual(status_text("intraday", "2026-12-01T15:45:00+09:00"), "Séance 01/12 07:45")
    self.assertEqual(status_text("unavailable", None), "Non vérifié")

def test_instruments_cover_markets(self):
    self.assertEqual(set(INSTRUMENTS), set(MARKETS))
    self.assertTrue(all(i.group in WEATHER_GROUPS for i in INSTRUMENTS.values()))
```

- [ ] **Step 2: Run to verify it fails** — `PYTHONPATH=src python -B -m unittest tests.test_fmt -v` → `ModuleNotFoundError: market_intelligence.fmt`.

- [ ] **Step 3: Implement `fmt.py`.** Choix imposés :
  - `direction` compare `round(value, 6)` au seuil ;
  - `typo` utilise `re.sub(r"(?<=\d) (?=\d{3}\b)", NB, t)` puis `re.sub(r" (?=(%|pb|\$|pts)(\W|$))", NB, t)` ;
  - jours et mois français codés en dur (aucune dépendance à la locale) ; « 1er » pour le premier du mois ;
  - `status_text` : préfixes `close` « Clôture », `fixing` « Fixing », `reference` « Référence », `intraday` « Séance », `delayed` « Différé », `unavailable` « Non vérifié » ; date `jj/mm` en heure de Paris, plus `HH:MM` pour `intraday` et `delayed`.

- [ ] **Step 4: Run to verify it passes** — même commande → `OK`.

- [ ] **Step 5: Commit** — `git add src/market_intelligence/fmt.py tests/test_fmt.py` ; message `feat: French formatting, instrument table and thresholds`.

---

### Task 2: Snapshot 0.2 — validation, garde-fou et exemple de démonstration

**Files:**
- Create: `src/market_intelligence/schema_v2.py`
- Modify: `src/market_intelligence/engine.py` (`validate`, `build_report`)
- Modify: `examples/demo_snapshot.json` (réécrit en 0.2)
- Create: `tests/helpers.py` : `DEMO` (snapshot de démonstration chargé) et `strip_v02(snapshot) -> dict`, qui renvoie une copie 0.1. La copie est sans :
  - `schema_version`, `diagnostic`, `morning`, `key_event`, `watchlist`, `cross_signal`, `agenda` ;
  - `markets[].change_value`, `change_unit`, `change_abs`, `change_abs_unit` et `status_label` ;
  - `events[].date`, `risks[].trigger` et `invalidation`, `sources[].kind`.
- Test: `tests/test_schema_v2.py` ; `tests/test_engine.py` reste vert sans modification

**Interfaces:**
- Consumes: `fmt.INSTRUMENTS`, `fmt.edition_day`, `engine.parse_time`.
- Produces :
  - `schema_v2.find_advice(text: str) -> str | None` : renvoie l'expression interdite trouvée ;
  - `schema_v2.validate_v2(data: dict, sources: dict[str, dict], cutoff: datetime) -> list[str]` : lève `ValueError`, renvoie des avertissements ;
  - `engine.validate(data)` : lit `schema_version` (absent → `"0.1"`) ; toute autre valeur que `"0.1"` ou `"0.2"` → `ValueError("schema_version inconnu …")` ; en 0.2, ajoute `validate_v2(...)` ;
  - `engine.build_report(data)` renvoie en plus `schema_version` (celle du snapshot) et `diagnostic`, `morning`, `key_event`, `watchlist`, `cross_signal`, `agenda`. Valeurs par défaut : `None` pour `diagnostic`, `key_event`, `cross_signal` ; `[]` sinon.

**Règles de `validate_v2`** (messages commençant par les mots indiqués, en français) :

| Bloc | Règle | Message |
|---|---|---|
| `diagnostic` | `text` non vide ; `source_ids` non vide et connus ; chaque id cité aussi par un fait ou une lecture attribuée de `summary` ou `macro` | « Diagnostic … » |
| `markets[]` | clé `change_value` présente | « Variation … » |
| `markets[]` | si `value` est null, `change_value` est null | « Variation … » |
| `markets[]` | si `value` est renseignée et `change_value` null, `comparison_basis` non vide | « Variation absente sans explication : X » |
| `markets[]` | `change_value` numérique (pas un booléen) ; `change_unit` égal à `INSTRUMENTS[X].change_unit` | « Unité de variation invalide : X » |
| `markets[]` | `change_abs` numérique si présent ; `change_abs_unit` dans `{"pts", "USD", ""}` | « Variation absolue invalide : X » |
| `markets[]` | variation au-delà de 15 % ou de 75 pb | avertissement « X : variation inhabituelle, vérifier l'unité » |
| `morning[]` | au plus 6 | « Bande du matin : 6 éléments maximum » |
| `morning[]` | `label` non vide ; `source_ids` non vide et connus ; `asof` valide et pas après le cutoff ; `change_unit` dans `{"%", "pb"}` si `change_value` est un nombre | « Bande du matin … » |
| `morning[]` | le libellé normalisé (minuscules, sans accents) ne commence pas, en mot entier, par un des 12 instruments : codes, libellés de `INSTRUMENTS`, « or », « gold », « treasury », « ust », « bund », « euro/dollar », « nasdaq », « s&p » | « Bande du matin : instrument du tableau interdit (label) » |
| `key_event` | présent ; `event_index` entier dans {0, 1, 2} ; `why` et `watch` non vides | « Rendez-vous clé … » |
| `watchlist[]` | au plus 6 ; `name`, `move_text`, `reason` non vides ; `direction` dans {-1, 0, 1} ; `source_ids` non vide et connus | « Valeurs à suivre … » |
| `watchlist[].reason`, `key_event.why`, `key_event.watch` | `find_advice` doit renvoyer `None` | « Recommandation interdite dans champ : mot » |
| `events[]` | `date` au format `YYYY-MM-DD` | « Date d'événement invalide » |
| `events[]` | date antérieure au jour de l'édition | avertissement |
| `agenda[]` | au plus 5 ; `date` valide ; `title` non vide ; `source_ids` connus ; si `time_verified`, `when` et `source_ids` non vides | « Agenda … » |
| `risks[]` | `trigger` et `invalidation` non vides | « Risque incomplet … » |
| `sources[].kind` | si présent, dans `{"official", "press", "aggregator", "calendar"}` | « Type de source inconnu : id » |
| `diagnostic.text` | plus de 650 caractères | avertissement « page 1 : diagnostic long » |
| `key_event` | `why` + `watch` au-delà de 400 caractères | avertissement « page 1 : rendez-vous clé long » |

**`find_advice`** :
- normalisation : NFKD sans accents, minuscules, `’` remplacé par `'` ;
- motifs :
  - `\b(acheter|achetez|achete|vendre|vendez|vends)\b` ;
  - `\ba l'achat\b`, `\ba la vente\b` ;
  - `\b(renforcer|alleger)\b` ;
  - `\bbuy\b` ;
  - `\bsell\b(?![- ]?off)` ;
  - `\brecommand\w*`.

**Snapshot de démonstration 0.2.** Toutes les données sont fictives (« EXEMPLE FICTIF » dans les textes, URL `https://example.org/...`). Les valeurs ci-dessous servent aux tests suivants.

- **En-tête** :
  - `schema_version "0.2"`, `synthetic true` ;
  - `edition` : `date 2026-11-16`, `asof 2026-11-16T08:00:00+01:00`, `period_start 2026-11-13T08:00:00+01:00`, `produced_at 2026-11-16T08:20:00+01:00`.
- **Sources** : `DEMO-OFF` (official), `DEMO-PRESS` (press), `DEMO-AGG` (aggregator), `DEMO-CAL` (calendar), `DEMO` (sans `kind`). Titres au format « Organisme - titre ». Un titre contient « S&P ».
- **Marchés**, tous avec `asof 2026-11-13T16:00:00-05:00` sauf mention :

| Code | value | change_value / unité | change_abs | status |
|---|---|---|---|---|
| S&P 500 | 1000 | 0.65 % | 6.46 pts | close |
| Nasdaq 100 | 1005 | 1.27 % | 12.6 pts | close |
| CAC 40 | 1010 | −0.07 % | −0.71 pts | close (`asof` 17:35 +01:00) |
| Euro Stoxx 50 | 1015 | 0.05 % | — | close |
| UST 2Y | 3.00 | 5 pb | — | reference |
| UST 10Y | 3.20 | −1 pb | — | reference |
| Bund 2Y | 2.00 | −1 pb | — | reference |
| Bund 10Y | 2.20 | −3 pb | — | reference |
| EUR/USD | 1.1 | −0.58 % | −0.0064 `""` | fixing, `status_label "Fixing BCE 13/11"` |
| Gold | 2000 | null, `comparison_basis` renseignée | — | close |
| Brent | 80 | −0.44 % | −0.35 USD | close |
| WTI | null | null | — | unavailable |

Chaque marché garde aussi son champ 0.1 `change` en texte libre (« +0,65 % », « +5 pb »…), null pour WTI. Le repli 0.1 reste ainsi testable.

- **Blocs de la page 1** :
  - `diagnostic` : 2 phrases, un passage en `**gras**`, sources `DEMO-OFF` et `DEMO-PRESS`.
  - `morning` : « Nikkei 225 » +1,5 %, « Kospi » −0,2 %, « Future S&P 500 » −0,6 %, `asof 2026-11-16T07:30:00+01:00`.
  - `key_event` : `event_index 0`.
  - `watchlist` : 3 lignes de sens 1, −1 et 0.
- **Sections** :
  - `summary` : deux faits de thème « Actions », un fait de thème « Taux », une lecture attribuée, une hypothèse ;
  - `macro` : sections « États-Unis » et « Zone euro », plus un fait sans section ;
  - `risks` : 3 complets ;
  - `cross_signal` renseigné.
- **Agenda** :
  - `events` : 0 le 2026-11-16, non vérifié ; 1 le 2026-11-18, vérifié avec `asof 2026-11-18T14:30:00+01:00` ; 2 le 2026-11-20 ;
  - `agenda` : un rendez-vous le 2026-11-17 et un autre le 2026-12-01, hors de la frise.
- **Portefeuille** : inaccessible.

- [ ] **Step 1: Write the failing tests** in `tests/test_schema_v2.py`. Chaque test part d'une copie de `DEMO` :

```python
def test_demo_is_valid_v02(self):
    validate(DEMO); self.assertEqual(build_report(DEMO)["schema_version"], "0.2")

def test_v01_snapshot_still_valid(self):
    old = strip_v02(DEMO)   # tests/helpers.py
    validate(old)
    self.assertEqual(build_report(old)["schema_version"], "0.1")

def test_unknown_schema_version(self):            # "0.3" → "schema_version inconnu"
def test_diagnostic_required(self):               # del diagnostic → "Diagnostic"
def test_diagnostic_sources_must_appear_in_sections(self):   # source_ids ["DEMO-CAL"] → "Diagnostic"
def test_key_event_index_out_of_range(self):      # 3 → "Rendez-vous clé"
def test_key_event_why_required(self):            # "" → "Rendez-vous clé"
def test_rate_change_unit_must_be_pb(self):       # UST 2Y change_unit "%" → "Unité de variation invalide : UST 2Y"
def test_null_change_needs_basis(self):           # Gold comparison_basis None → "Variation absente sans explication : Gold"
def test_change_value_must_be_numeric(self):      # S&P 500 change_value True → "Unité de variation invalide : S&P 500"
def test_morning_rejects_tracked_instruments(self):
    for label in ("Or (spot)", "Brent", "EUR/USD", "Treasury 10 ans", "S&P 500"):
        ...assertRaisesRegex(ValueError, "instrument du tableau interdit")
def test_morning_accepts_other_markets(self):     # "Oracle", "Future S&P 500", "Orange" → valide
def test_morning_after_cutoff(self):              # asof 08:30 → "Bande du matin"
def test_morning_max_six(self):
def test_watchlist_limits(self):                  # 7 lignes → "Valeurs à suivre" ; direction 2 → "Valeurs à suivre"
def test_advice_words_rejected(self):
    for t in ("Achetez sur repli", "positions à l'achat", "Il faut vendre", "renforcer la ligne",
              "Buy the dip", "SELL", "Nous recommandons", "on achète", "à la vente"):
        self.assertIsNotNone(find_advice(t), t)
def test_common_words_accepted(self):
    for t in ("pouvoir d'achat", "indice des directeurs d'achat", "rachat d'actions", "sell-off",
              "sell off", "ventes au détail", "la renforcerait", "allégerait la pression", "vente"):
        self.assertIsNone(find_advice(t), t)
def test_advice_in_watchlist_rejected(self):      # reason "à l'achat" → "Recommandation interdite dans watchlist"
def test_advice_in_key_event_rejected(self):      # watch "Vendre si…" → "Recommandation interdite dans key_event"
def test_event_date_required(self):               # date "16/11/2026" → "Date d'événement invalide"
def test_risk_needs_trigger_and_invalidation(self):
def test_agenda_rules(self):                      # 6 éléments ; time_verified sans when
def test_unknown_source_kind(self):               # kind "blog" → "Type de source inconnu : DEMO"
def test_unusual_change_warns(self):              # S&P 500 change_value 65 → avertissement contenant "variation inhabituelle"
def test_build_report_carries_v02_blocks(self):
    r = build_report(DEMO)
    self.assertEqual(r["key_event"]["event_index"], 0); self.assertEqual(len(r["morning"]), 3)
```

- [ ] **Step 2: Run to verify it fails** — `PYTHONPATH=src python -B -m unittest tests.test_schema_v2 -v` → erreurs d'import (`schema_v2`) et échecs.

- [ ] **Step 3: Implement** `schema_v2.py` et les deux modifications d'`engine.py`, puis réécrire `examples/demo_snapshot.json` comme décrit ci-dessus.

- [ ] **Step 4: Run all tests** — `PYTHONPATH=src python -B -m unittest discover -s tests -v` → `OK`. Les tests existants de `test_engine.py` doivent passer sans modification.

- [ ] **Step 5: Commit** — fichiers ci-dessus ; message `feat: snapshot 0.2 validation with no-recommendation guard`.

---

### Task 3: Polices et repli

**Files:**
- Create: `src/market_intelligence/fonts.py`
- Test: `tests/test_fonts.py`

**Interfaces:**
- Produces :
  - `FontSet` (dataclass figée) : `family: str, regular: str, bold: str, semibold: str, italic: str, unicode: bool` ;
  - `register_fonts(candidates: list[tuple[str, dict[str, Path]]] | None = None) -> FontSet` ;
  - `safe_text(text: str, fonts: FontSet) -> str`.

**Fonctionnement de `register_fonts`** :
- Candidats par défaut, dans l'ordre :
  1. Segoe UI, dans `Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"` : `segoeui.ttf`, `segoeuib.ttf`, `seguisb.ttf`, `segoeuii.ttf` ;
  2. DejaVu Sans, dans `/usr/share/fonts/truetype/dejavu` puis `/usr/share/fonts/dejavu` : `DejaVuSans.ttf`, `DejaVuSans-Bold.ttf` (sert aussi de demi-gras), `DejaVuSans-Oblique.ttf`.
- Le premier candidat dont les quatre fichiers existent et s'enregistrent sans erreur est retenu, sous les noms `MI-<family>-R/B/SB/I`. `registerFontFamily` est appelé (gras-italique = gras) et l'enregistrement est idempotent.
- À défaut, Helvetica, Helvetica-Bold, Helvetica-Bold et Helvetica-Oblique, avec `unicode=False`.

**`safe_text`** renvoie le texte inchangé si `unicode`. Sinon, il remplace :

| Caractère | Remplacement |
|---|---|
| ▲ | `+` |
| ▼ et − (U+2212) | `-` |
| ► | `=` |
| ● | • |
| ≈ | `~` |
| U+2002, U+2003, U+2009 | espace |

- [ ] **Step 1: Write the failing tests**

```python
def test_fallback_to_helvetica(self):
    f = register_fonts(candidates=[("Missing", {"regular": Path("nope.ttf"), "bold": Path("nope.ttf"),
                                                "semibold": Path("nope.ttf"), "italic": Path("nope.ttf")})])
    self.assertEqual(f.family, "Helvetica"); self.assertFalse(f.unicode)

def test_safe_text_for_helvetica(self):
    f = register_fonts(candidates=[])
    self.assertEqual(safe_text("▲ +0,65 % · \u22121 pb ●", f), "+ +0,65 % · -1 pb •")

def test_safe_text_identity_for_unicode(self):
    f = FontSet("X", "a", "b", "c", "d", True); self.assertEqual(safe_text("▲ ►", f), "▲ ►")

@unittest.skipUnless(_any_default_font_exists(), "aucune police Unicode installée")
def test_default_finds_unicode_font(self):
    self.assertTrue(register_fonts().unicode)
```

- [ ] **Step 2: Run to verify it fails** — `PYTHONPATH=src python -B -m unittest tests.test_fonts -v` → import error.
- [ ] **Step 3: Implement `fonts.py`.**
- [ ] **Step 4: Run to verify it passes** — `OK`.
- [ ] **Step 5: Commit** — message `feat: font discovery with Segoe UI, DejaVu and Helvetica fallback`.

---

### Task 4: Modèle de présentation commun

**Files:**
- Create: `src/market_intelligence/view.py`
- Test: `tests/test_view.py`

**Interfaces:**
- Consumes: `build_report`, tout `fmt`.
- Produces : `build_view(report: dict) -> dict`.
  - Tous les textes sont en clair (non échappés) et passés par `typo`.
  - `Link = {"org": str, "url": str}`, où `org = title.partition(" - ")[0].strip() or id`.
  - Les liens sont dédupliqués par organisme, dans l'ordre d'apparition.

Clés produites par `build_view` :

| Clé | Contenu |
|---|---|
| `version` | `"0.1"` ou `"0.2"` |
| `synthetic` | bool |
| `date_iso`, `time_hm` | « 2026-11-16 », « 08:00 » (Paris) |
| `title_date`, `edition_hour` | `date_long`, `hour_text` |
| `period_text` | « Période couverte : depuis l'édition du lundi 13 novembre (8h00) » ou `None` |
| `produced_text` | « Recherche terminée à 8h20 » ou `None` |
| `diagnostic` | `{"text", "links"}` ou `None` |
| `weather` | 7 × `{"name", "direction", "main", "detail"}` (`main` = le mot du sens) ; `[]` si aucun groupe n'a de variation |
| `tiles` | 12 × `{"code", "label", "value_text", "unit", "direction", "change_text", "abs_text", "status_text", "source", "notes"}`, dans l'ordre de `MARKETS` |
| `morning` | `{"name", "direction", "main", "detail"}` ; `morning_links` |
| `key_event` | `{"heading", "title", "when", "why", "watch", "links"}` ou `None` |
| `watchlist` | `{"name", "direction", "move", "reason"}` ; `watch_links` |
| `summary` | blocs `{"kind", "theme", "text", "links"}` |
| `macro` | `{"title", "blocks"}` |
| `bars_pct`, `bars_pb` | listes de `(label, value, direction)` |
| `notes` | `(label, text)` |
| `risks` | `{"title", "trigger", "downside", "upside", "invalidation"}` |
| `cross_signal` | texte ou `None` |
| `timeline` | `{"days": [{"date", "label", "weekend", "today"}] × 9, "items": [{"day", "title", "sub", "key"}], "outside": [str]}` ou `None` ; chaque entrée de `outside` est déjà mise en forme « titre (jj/mm) » |
| `events` | `{"day", "month", "title", "when", "impact", "verified", "links"}` |
| `sources` | `[{"group", "items": [{"org", "title", "url"}]}]` |
| `portfolio`, `warnings` | repris du rapport |

**Règles de calcul** :

- **Tuile disponible** :
  - `value_text = number(value, decimals)` ;
  - `direction` et `change_text` viennent de `change_value` et du seuil de l'instrument ;
  - sans `change_value`, `direction = None` et `change_text` reprend `change`, le texte libre de 0.1 (vide si absent) ;
  - `abs_text` vient de `abs_text()` si `change_abs` est présent ;
  - `status_text` vaut `status_label`, sinon `status_text(status, asof)`.
- **Tuile indisponible** : `value_text "Indisponible"`, `direction None`, `status_text "Non vérifié"`.
- **Météo** : moyenne des `change_value` du groupe, seuil de l'instrument. `main` vaut « Hausse », « Baisse », « Stable », ou « Indisponible » si le groupe n'a aucune variation (`direction None`). `detail` joint les `change_text` par « · ».
- **Bande du matin** :
  - avec `change_value` : `main = change_text`, `detail = value_text · note`, direction selon `morning_threshold` ;
  - sans `change_value` : `main = value_text`, `detail = note`.
- **Rendez-vous clé** : il pointe vers `events[event_index]`.
  - `heading` vaut « Le rendez-vous clé du jour » si `date == edition_day`, sinon « Le prochain rendez-vous clé ».
  - `when` : « aujourd'hui », « demain » ou `date_words`, suivi de « · 14h30 (heure de Paris) » si l'événement est `verified` avec un `asof`, sinon de « · heure à vérifier ».
- **Synthèse** :
  - des faits consécutifs de même `theme` forment un bloc, avec liens fusionnés ;
  - chaque lecture attribuée ou hypothèse forme son propre bloc ;
  - l'ordre d'origine est conservé.
- **Analyse** : sous-parties dans l'ordre de première apparition de `section` ; les éléments sans section vont dans « Autres faits », en dernier.
- **Barres** :
  - `bars_pct` : instruments en `%` avec `change_value`, triés par valeur décroissante ;
  - `bars_pb` : les taux disponibles, dans l'ordre de `MARKETS` ;
  - direction selon les seuils, comme les tuiles.
- **Frise** :
  - 9 jours à partir de `edition_day`, week-ends marqués ;
  - éléments : les 3 événements datés et `agenda`, avec `sub` = heure vérifiée ou « heure à vérifier » ;
  - l'événement du rendez-vous clé porte `key=True` ;
  - les titres d'éléments hors fenêtre vont dans `outside` ;
  - `timeline` vaut `None` si aucun événement n'est daté.
- **Sources** : groupes dans l'ordre « Sources officielles », « Presse et agences », « Agrégateurs, pour recoupement », « Calendriers », « Autres sources » ; les groupes vides sont omis.

- [ ] **Step 1: Write the failing tests** (`R = build_report(DEMO)`, `OLD = build_report(strip_v02(DEMO))`, avec `DEMO` et `strip_v02` importés de `tests/helpers.py`)

```python
def test_weather_states(self):
    w = {x["name"]: x for x in build_view(R)["weather"]}
    self.assertEqual(w["Taux US"]["direction"], 1)            # moyenne (+5, −1) = +2 pb
    self.assertIn("+5" + NB + "pb", w["Taux US"]["detail"]); self.assertIn(M + "1" + NB + "pb", w["Taux US"]["detail"])
    self.assertEqual(w["Actions Europe"]["main"], "Stable")
    self.assertEqual(w["Taux allemands"]["main"], "Baisse")
    self.assertEqual(w["Or"]["main"], "Indisponible"); self.assertIsNone(w["Or"]["direction"])
    self.assertEqual(w["Pétrole"]["main"], "Baisse")          # WTI indisponible, Brent seul

def test_weather_empty_for_v01(self):            self.assertEqual(build_view(OLD)["weather"], [])
def test_v01_tile_uses_free_text_change(self):    # direction None, change_text == markets[i]["change"]
def test_unavailable_tile(self):                  # WTI : "Indisponible", "Non vérifié", direction None
def test_tile_status_label_and_derived(self):     # EUR/USD "Fixing BCE 13/11" ; S&P 500 "Clôture 13/11"
def test_key_event_today_and_next(self):
    self.assertEqual(build_view(R)["key_event"]["heading"], "Le rendez-vous clé du jour")
    self.assertIn("heure à vérifier", build_view(R)["key_event"]["when"])
    # event_index 1 → "Le prochain rendez-vous clé", when contient "mercredi 18 novembre" et "14h30"
def test_summary_groups_by_theme(self):           # 1er bloc : theme "Actions", 2 textes fusionnés ; kinds ordonnés
def test_macro_sections_order(self):              # titres ["États-Unis", "Zone euro", "Autres faits"]
def test_links_dedup_by_org(self):
def test_bars(self):                              # bars_pct triées décroissant, sans Gold ni WTI ; bars_pb = 4 taux
def test_timeline(self):                          # 9 jours, days[0]["today"], days[5]["weekend"] (samedi 21/11)
                                                  # item key=True le jour 0 ; "outside" contient le rendez-vous du 01/12
def test_sources_groups(self):                    # ordre des groupes, DEMO dans "Autres sources"
def test_period_and_produced_text(self):          # "lundi 13 novembre", "8h20"
def test_text_is_not_escaped(self):               # un titre de source contenant "S&P" reste "S&P"
```

- [ ] **Step 2: Run to verify it fails** — `PYTHONPATH=src python -B -m unittest tests.test_view -v`.
- [ ] **Step 3: Implement `view.py`.**
- [ ] **Step 4: Run all tests** → `OK`.
- [ ] **Step 5: Commit** — message `feat: shared presentation model for PDF and text`.

---

### Task 5: Éléments dessinés du PDF

**Files:**
- Create: `src/market_intelligence/pdf_widgets.py`
- Test: `tests/test_pdf_widgets.py`

**Interfaces:**
- Consumes: `FontSet`, éléments de `build_view`.
- Produces :
  - palette `NAVY, INK, INK2, MUTED, ACCENT, LINE, CARD, AMB, AMB_T, AMB_BG, TEAL, VIOLET` ;
  - `TONES: dict[int | None, tuple[Color, Color, Color]]` (texte, trait, fond) ; `None` → (`INK2`, `LINE`, blanc) ;
  - `fit_text(text: str, font: str, size: float, max_width: float, min_ratio: float = 0.82) -> tuple[str, float]` ;
  - `draw_arrow(canv, x: float, y: float, size: float, direction: int | None) -> float` : dessine un triangle vectoriel (▲, ▼ ou ►) et renvoie la largeur occupée (0 si `None`) ;
  - `Chips(items: list[dict], width: float, fonts: FontSet, height: float = 15.5*mm)` : éléments `{name, direction, main, detail}` ;
  - `Tiles(tiles: list[dict], width: float, fonts: FontSet, cols: int = 4)` ;
  - `Bars(title: str, items: list[tuple[str, float, int]], width: float, unit: str, decimals: int, fonts: FontSet, label_w: float = 26*mm)` ;
  - `assign_lanes(centers: list[float], widths: list[float], lanes: int = 4, gap: float = 1*mm) -> list[int | None]` ;
  - `Timeline(days: list[dict], items: list[dict], width: float, fonts: FontSet, outside: list[str] = ())`.

**Règles de dessin** :
- Mise en page et tailles reprises de la maquette (`Chips`, `Tiles`, `Bars`, `Week`).
- Les flèches des éléments dessinés sont **toujours** vectorielles (`draw_arrow`), quelle que soit la police.
- Tout texte dessiné passe par `safe_text` puis par `fit_text`, avec la largeur disponible de sa case.
- **`fit_text`** :
  - réduit la taille jusqu'à `min_ratio × size` ;
  - puis tronque en ajoutant « … » jusqu'à respecter `max_width` ;
  - renvoie le texte et la taille retenus.
- **`Bars`** : même axe pour toutes les barres d'un graphique, zéro au centre, couleur de trait selon `direction`, valeur signée en bout de barre. Pas de barre pour une valeur nulle (repère de 0,7 mm comme la maquette).
- **`Timeline`** :
  - les jours de week-end sont grisés ; le premier jour est libellé « Aujourd'hui » ;
  - la largeur maximale d'un libellé est de 2 jours moins 2 mm ; titre sur la ligne 1 (demi-gras 7,2), `sub` sur la ligne 2 (6,6) ;
  - priorité de placement : le rendez-vous clé d'abord, puis l'ordre chronologique ;
  - voies : 0 au-dessus et 2 en dessous, au plus près de l'axe ; 1 au-dessus et 3 en dessous, plus loin. `assign_lanes` essaie les voies dans l'ordre 0, 2, 1, 3, pour alterner haut et bas comme la maquette, et retient la première où le libellé ne chevauche pas le précédent de cette voie (écart d'au moins `gap`) ;
  - les éléments sans voie, plus ceux de `outside`, sont résumés en bas : « Autres : titre (jj/mm) · … », tronqué ;
  - le point et le trait du rendez-vous clé sont en ambre, les autres en bleu nuit.

- [ ] **Step 1: Write the failing tests**

```python
def test_fit_text_shrinks_then_truncates(self):
    t, s = fit_text("Nasdaq 100", F.semibold, 7.4, 100*mm); self.assertEqual((t, s), ("Nasdaq 100", 7.4))
    t, s = fit_text("x" * 200, F.semibold, 7.4, 30*mm)
    self.assertTrue(t.endswith("…")); self.assertLessEqual(stringWidth(t, F.semibold, s), 30*mm)
    self.assertAlmostEqual(s, 7.4 * 0.82, places=2)

def test_assign_lanes(self):
    self.assertEqual(assign_lanes([50, 50], [30, 30]), [0, 2])
    self.assertEqual(assign_lanes([50] * 5, [30] * 5), [0, 2, 1, 3, None])
    self.assertEqual(assign_lanes([10, 100], [30, 30]), [0, 0])

def test_tiles_height_three_rows(self):
    w, h = Tiles(build_view(R)["tiles"], 182*mm, F).wrap(182*mm, 500*mm)
    self.assertAlmostEqual(h, 3 * 20.5*mm + 2 * 2.6*mm, places=1)
```

(`F = register_fonts()`, `R = build_report(DEMO)`.)

- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement `pdf_widgets.py`.**
- [ ] **Step 4: Run all tests** → `OK`.
- [ ] **Step 5: Commit** — message `feat: vector tiles, chips, diverging bars and timeline`.

---

### Task 6: Nouveau rendu PDF

**Files:**
- Modify (réécriture complète) : `src/market_intelligence/pdf.py`
- Test: `tests/test_pdf.py`

**Interfaces:**
- Consumes: `build_view`, `pdf_widgets`, `fonts`.
- Produces : `render_pdf(report: dict, output: str | Path, fonts: FontSet | None = None) -> None`. La signature existante reste compatible ; `fonts=None` appelle `register_fonts()`.

**Contenu attendu** :
- Le contenu suit la spec (« Contenu du PDF ») et la disposition de la maquette.
- **Bandeau** :
  - marges 14 mm ; bandeau de 36 mm en page 1 ;
  - en page 1 : date, heure d'édition, `period_text` et `produced_text` quand ils existent, et la mention « Recherche web publique · aucune connexion IBKR · aucun ordre » ;
  - étiquette rouge « DONNÉES FICTIVES » si `synthetic` (l'étiquette « MAQUETTE » disparaît), et « · DONNÉES FICTIVES » en rouge dans l'en-tête des pages suivantes.
- **Titres de section** :
  1. « Synthèse exécutive » ;
  2. « Tableau des marchés » ;
  3. « Analyse macroéconomique et financière » ;
  4. « Trois risques majeurs et scénarios » ;
  5. « Agenda : les rendez-vous qui comptent » ;
  6. « Sources consultées » ;
  7. « Impact sur le portefeuille IBKR ».
- **Légende du tableau des marchés** : « Les observations ne sont pas simultanées : chaque statut indique la nature et la date de la donnée. Gris : variation inférieure au seuil (actions 0,25 %, taux 2 pb, EUR/USD 0,20 %, or et pétrole 0,30 %). »
- **Blocs absents** (snapshot 0.1, liste vide, aucune barre…) : ils sont omis sans laisser de titre orphelin. La page 1 se termine par un saut de page.
- **Contrôles automatiques** : les avertissements sont listés en fin de document, sous ce titre.

**Règles d'échappement** :
- Chaque texte issu de la vue est échappé avec `html.escape(…, quote=False)` avant tout balisage, puis passé par `safe_text`.
- Les URL sont échappées avec `quote=True`.
- `**x**` (diagnostic) devient `<b>x</b>` après échappement.

- [ ] **Step 1: Write the failing tests**

```python
def _pages(path): return len(re.findall(rb"/Type\s*/Page[^s]", Path(path).read_bytes()))

def test_pdf_from_demo_v02(self):        # fichier commençant par b"%PDF", _pages >= 4
def test_pdf_from_v01(self):              # build_report(strip_v02(DEMO)) → PDF valide
def test_pdf_all_markets_unavailable(self):   # 12 marchés value/change/change_value None, status unavailable,
                                              # comparison_basis None → PDF valide (pas de barres, pas de météo)
def test_pdf_with_helvetica(self):        # render_pdf(R, out, fonts=register_fonts(candidates=[])) → PDF valide
def test_pdf_escapes_markup(self):        # summary text "a <b> & c > d", source title "S&P <x>", url avec "&" → PDF valide
def test_pdf_long_texts(self):            # watchlist name de 200 caractères, status_label de 120, titre d'événement
                                          # de 200, label morning de 120 → PDF valide
def test_pdf_verified_portfolio(self):    # portfolio verified (nav, cash, positions) → PDF valide
```

- [ ] **Step 2: Run to verify it fails** — le PDF actuel échoue au moins sur les blocs 0.2 et sur l'échappement.
- [ ] **Step 3: Implement le nouveau `pdf.py`.**
- [ ] **Step 4: Run all tests** → `OK`. Générer le PDF de démonstration, puis le relire page par page à l'écran, à côté de la maquette :

```
PYTHONPATH=src python -B -m market_intelligence.cli --input examples/demo_snapshot.json --out <dossier temporaire hors dépôt> --allow-synthetic
```

Vérifier : aucun texte superposé, page 1 tenue sur une page, flèches et signes présents.

- [ ] **Step 5: Commit** — message `feat: visual PDF layout following the validated mockup`.

---

### Task 7: Version texte générée et CLI

**Files:**
- Create: `src/market_intelligence/markdown.py`
- Modify: `src/market_intelligence/cli.py`
- Test: `tests/test_markdown.py`

**Interfaces:**
- Consumes: `build_view`.
- Produces : `render_markdown(report: dict) -> str`. La CLI écrit `market_intelligence.md` à côté du JSON et du PDF, puis l'annonce dans sa sortie.

**Squelette exact** (blocs absents omis ; `|` échappé en `\|` dans les cellules) :

```
MARKET INTELLIGENCE — 2026-11-16 — 08:00 Europe/Paris

Lundi 16 novembre 2026 · édition de 8h00, heure de Paris
Période couverte : …                      (si connue)
> DONNÉES FICTIVES — démonstration          (si synthetic)

## L'essentiel
### Diagnostic du matin
<texte> (Sources : [Org](url), …)
### Météo des marchés
- Actions US : ▲ Hausse (+0,65 % · +1,27 %)
### Les 12 marchés suivis
| Marché | Niveau | Variation | Statut | Source |
### Ce matin avant 8h
- Nikkei 225 : ▲ +1,50 % — <détail>
### Le rendez-vous clé du jour             (ou « Le prochain rendez-vous clé »)
**<titre>**
- Quand : …
- Pourquoi : …
- À regarder (hypothèse) : …
### Valeurs à suivre aujourd'hui
- **Nom** ▼ −3,1 % — raison
_Points de vigilance, pas des recommandations._
## 1. Synthèse exécutive
**Actions.** … (Sources : …)
LECTURE ATTRIBUÉE — … (Sources : …)
HYPOTHÈSE — _…_
## 2. Tableau des marchés
(tableau avec la colonne Source, légende, puis « À savoir sur ces chiffres »)
## 3. Analyse macroéconomique et financière
### 3.1 États-Unis
## 4. Trois risques majeurs et scénarios
### 1. <titre>
- Déclencheurs : …
- ▼ Scénario défavorable : …
- ▲ Scénario de détente : …
- Ce qui changerait la lecture : …
Signal transversal à surveiller (hypothèse) : …
## 5. Agenda
- **16 nov.** <titre> — heure à vérifier — <impact> (Sources : …)
Autres rendez-vous : …
## 6. Sources consultées
### Sources officielles
- **Org** — [titre](url)
## 7. Impact sur le portefeuille IBKR
Portefeuille IBKR non accessible pour cette édition. …
## Contrôles automatiques                    (si avertissements)
```

Une direction `None` s'écrit « – », sans flèche.

- [ ] **Step 1: Write the failing tests**

```python
def test_first_line(self):
    self.assertEqual(render_markdown(R).splitlines()[0], "MARKET INTELLIGENCE — 2026-11-16 — 08:00 Europe/Paris")
def test_sections_in_order(self):         # indices croissants de "## 1." … "## 7."
def test_arrows_and_signs(self):          # "▲ Hausse" et "+0,65" + NB + "%" présents ; "▼" présent
def test_fixed_sentences(self):           # "Points de vigilance, pas des recommandations." et la phrase IBKR
def test_v01_markdown(self):              # strip_v02 → pas de "## L'essentiel" vide, "## 1." présent
def test_pipe_escaped(self):              # status_label "A | B" → "A \\| B" dans le tableau
def test_cli_writes_three_files(self):    # patch sys.argv vers un dossier temporaire → .json, .pdf, .md non vides
```

- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement `markdown.py` et la modification de `cli.py`.**
- [ ] **Step 4: Run all tests** → `OK`.
- [ ] **Step 5: Commit** — message `feat: generate the text edition from the same data as the PDF`.

---

### Task 8: Gabarit, prompt, documentation et CI

**Files:**
- Modify: `tools/new_research_workspace.py`, `tests/test_research_workspace.py`
- Modify: `prompts/market_intelligence_fr.md`, `docs/QUALITY_CHECKLIST.md`, `README.md`, `README_FR.md`
- Modify: `.github/workflows/tests.yml`

**Gabarit (`build_snapshot`)** :
- `schema_version "0.2"`, toujours `synthetic: true`, aucune valeur ;
- chaque marché reçoit en plus `change_value None`, `change_unit` (`"pb"` pour les taux, `"%"` sinon), `change_abs None`, `change_abs_unit None`, `status_label None` ;
- blocs ajoutés :
  - `diagnostic {"text": "", "source_ids": []}` ;
  - `morning []`, `watchlist []`, `agenda []` ;
  - `key_event {"event_index": 0, "why": "", "watch": ""}` ;
  - `cross_signal None` ;
- `risks[]` gagnent `trigger` et `invalidation` vides ; `events[]` gagnent `date None`.

**Journal (`build_log`)** : ajouter une section « Page 1 » listant :
- le diagnostic ;
- la bande du matin (hors des 12 instruments) ;
- le rendez-vous clé ;
- les valeurs à suivre (« points de vigilance, pas de recommandation »).

**Prompt** : ajouter, sans retirer aucune interdiction :
- la règle de l'option 1 (spec, section « Règle de l'option 1 ») ;
- les nouveaux champs à remplir et leurs règles ;
- les consignes de rédaction : thèmes, phrases courtes, explications attribuées, aucune recommandation ;
- les contrôles de la page 1 ;
- le fait que le `.md` est généré par la CLI.

**Checklist** : trois cases.
- La page 1 est cohérente avec le tableau.
- Aucune recommandation.
- Flèche et signe partout où il y a une couleur.

**READMEs** : une phrase chacun sur la mise en page visuelle et sur la version texte générée.

**CI** :
- une étape `sudo apt-get update && sudo apt-get install -y fonts-dejavu-core` avant l'installation ;
- l'étape finale vérifie aussi `test -s reports/market_intelligence.md`.

- [ ] **Step 1: Write the failing tests** in `tests/test_research_workspace.py`

```python
def test_snapshot_is_v02_template(self):
    s = MODULE.build_snapshot("2026-11-30")
    self.assertEqual(s["schema_version"], "0.2")
    self.assertEqual({m["change_unit"] for m in s["markets"] if m["instrument"].startswith(("UST", "Bund"))}, {"pb"})
    self.assertTrue(all(m["change_value"] is None for m in s["markets"]))
    self.assertEqual(s["key_event"]["event_index"], 0)
    self.assertTrue(all("date" in e for e in s["events"]))
def test_log_mentions_page_one(self):
    self.assertIn("pas de recommandation", MODULE.build_log("2026-11-30"))
```

- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement** le gabarit et le journal, puis les modifications de documentation et de CI.
- [ ] **Step 4: Run all tests** → `OK`. Vérifier : `git diff --stat main -- docs/METHODE_WEB_DU_VENDREDI.md SOURCES_REGISTRY.md docs/SOURCES.md` → aucune ligne.
- [ ] **Step 5: Commit** — message `docs: v0.2 template, prompt, checklist and CI fonts`.

---

### Task 9: Essai à blanc, revue et pull request

**Files:** aucun fichier du dépôt ; les essais se font hors dépôt.

- [ ] **Step 1: Snapshot réel 0.1 du 1er décembre** (copie de la copie principale, hors dépôt). Le régénérer avec la CLI du worktree, sans `--allow-synthetic`. Attendu : PDF, JSON et `.md` produits sans erreur ; blocs 0.2 absents.
- [ ] **Step 2: Le convertir à la main en 0.2**, dans un dossier temporaire hors dépôt. Les chiffres et sources ne changent pas ; on ajoute :
  - les variations numériques ;
  - le diagnostic ;
  - la bande du matin (indices asiatiques seulement) ;
  - le rendez-vous clé (événement Eurostat) ;
  - les valeurs à suivre ;
  - les thèmes, sections, déclencheurs et types de sources.

  Générer, puis comparer à la maquette page par page : page 1 et une page de chaque section. Noter et corriger les écarts dans les tâches concernées.
- [ ] **Step 3: Vérifications de sécurité.**
  - `git diff main...HEAD | grep -niE "users[/\\\\]"` → aucune ligne (aucun chemin local ajouté) ;
  - `git status --porcelain` vide ;
  - aucun fichier `research/` ou `reports/` suivi.
- [ ] **Step 4: Revue de la branche entière** par un relecteur neuf (le plus capable disponible), sur `git diff main...feat/veille-visuelle`. Traiter les remarques justifiées.
- [ ] **Step 5: Envoi.**
  - `git push -u origin feat/veille-visuelle` ;
  - ouvrir la pull request (description en français, terminée par la ligne d'attribution Claude Code) ;
  - la lier avec les outils `ccd_pr` ;
  - attendre la CI : les tests en Python 3.11 et le PDF Linux avec DejaVu doivent passer.
- [ ] **Step 6: Envoyer à l'utilisateur** le PDF de l'essai 0.2 et le `.md`, puis lui demander l'accord de fusion. **Ne pas fusionner sans son accord explicite.**

---

### Task 10: Bascule de la tâche de 8h (uniquement après accord explicite)

Cette tâche se fait dans la même session que la fusion, avant le passage suivant (vers 8h14).

- [ ] **Step 1:** Copier le `SKILL.md` de la tâche planifiée `veille-market-intelligence` (hors dépôt) en `SKILL.md.bak-2026-12-01`, dans le même dossier.
- [ ] **Step 2:** Fusionner la pull request, puis mettre à jour la copie principale : `git switch main && git pull --ff-only` ; tests verts.
- [ ] **Step 3:** Modifier le `SKILL.md` :
  - **étape 4** : remplir le snapshot 0.2 selon le prompt du dépôt ;
  - **étape 6** : relire la page 1 en premier (cohérence avec le tableau, aucune recommandation, flèches et signes) ;
  - **étape 7** : copier le `.md` généré au lieu de le rédiger.

  Le reste de la tâche ne change pas.
- [ ] **Step 4:** Vérifier le `SKILL.md` relu en entier et l'heure du prochain passage avec `list_scheduled_tasks`.
- [ ] **Step 5:** Après le premier passage au nouveau format :
  - vérifier que le PDF, le `.md` et le journal sont dans le dossier Drive ;
  - relire le PDF ;
  - rendre compte à l'utilisateur.
- **Retour arrière** si besoin :
  - `git revert -m 1 <commit de fusion>` sur `main`, puis push ;
  - restaurer `SKILL.md.bak-2026-12-01`.
