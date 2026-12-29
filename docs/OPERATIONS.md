# Exploitation

Page de l'exploitant : produire l'édition du jour en mode CLOUD, la relancer, et savoir quoi faire quand quelque chose échoue.

- Ce que fait chaque étape : [ARCHITECTURE.md](ARCHITECTURE.md).
- La consigne de la session Claude et les fichiers du serveur : [deploy/README.md](../deploy/README.md).

**Décision du propriétaire (2 décembre 2026).** Un seul produit quotidien, une seule commande : `market-intelligence-run --config deploy/cloud.toml`. L'ancienne procédure de 8 h (un assistant remplit un snapshot à la main) devient l'ancienne voie (§9).

## 1. Prérequis

| Élément | Détail |
|---|---|
| Python | 3.11 ou plus récent, paquet installé par `python -m pip install -e ".[market]"` (yfinance compris) |
| Polices | Segoe UI (Windows) ou DejaVu Sans (Linux) ; sinon Helvetica, avec moins de caractères |
| Réseau | les sources officielles de `[collect.collectors]` et Yahoo Finance ; aucune clé n'est nécessaire à ce jour |
| IA | une tâche planifiée de l'application Claude, avec l'abonnement du propriétaire ([modèle de consigne](../deploy/tache_claude.md)). En secours, ou à sa place, un modèle d'API branché par une commande ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §4) : `python -m pip install -e ".[ai]"`, puis la clé dans la variable que la commande indique |
| Dossier | lancer la commande depuis la racine du dépôt, ou donner `--root` et le chemin complet de `--config` |

Variables d'environnement, toutes facultatives :

| Variable | Effet |
|---|---|
| `MI_DELIVER_DIR` | dossier qui reçoit aussi le PDF et le texte. La tâche planifiée le donne sur sa ligne ; le service local, qui lance l'IA de secours, le lit dans `control/local.json` (`{"env": {"MI_DELIVER_DIR": "G:/…"}}`, avec des `/`) : y mettre le même |
| `MI_CONFIG` | configuration lue quand `--config` n'est pas donné |
| `MI_PING_URL` | adresse appelée quand l'édition du jour est sortie, pour une surveillance extérieure (§7) |
| `MIA_ANTHROPIC_API_KEY`, `MISTRAL_API_KEY`… | clé du service branché, sous le nom que donne `ai.connect`. Pour Anthropic, ne pas créer `ANTHROPIC_API_KEY` : Claude Code la dépenserait au lieu de l'abonnement ; le service local la cache aux sessions qu'il lance. À mettre dans les variables du compte Windows, jamais dans un fichier du dépôt : elle est lue dès l'exécution suivante, sans redémarrer |
| `PYTHONUTF8=1` | recommandé dans une console Windows |

## 2. La journée

Toutes les heures sont celles de Paris. L'heure d'arrêt des données est 8 h : rien de publié ou d'observé après ne fonde l'édition.

| Moment | Qui | Quoi |
|---|---|---|
| un peu après 8 h, jours ouvrés | tâche planifiée | lance la commande ; avant 8 h, elle refuse (code 2) |
| étapes 1 et 2 | Python | collecte, puis calcule. Mesuré le 2 décembre 2026 : 83 secondes de collecte, 126 documents |
| code 10 | Python | écrit l'ordre `research_press` et s'arrête |
| recherche | session Claude | 40 pages au plus, environ 15 minutes ; écrit sa réponse ; relance la commande |
| étapes 4 et 5 | Python | contrôle les données et l'analyse, en quelques secondes |
| code 10 | Python | écrit l'ordre `write_edition` et s'arrête |
| rédaction | session Claude | écrit tous les textes à partir du dossier, sans ouvrir de page ; relance la commande |
| code 10, si besoin | Python | écrit une réparation qui ne porte que sur les blocs refusés |
| code 0 | Python | contrôle final, PDF, texte, JSON, livraison, historique et registre |

La consigne donne dix minutes à chaque lancement et huit relances au plus ; au-delà, la session relance une dernière fois avec `--no-wait`.

**Quand la session ne répond pas.** Si un modèle d'API est branché en secours, le service local lui fait écrire l'édition : 10 minutes après l'heure, ou après le réveil du PC, si rien n'a commencé ; après 20 minutes sans mouvement si la session travaillait. En décembre 2026, elle a commencé moins de 2 minutes après le réveil et répondu en moins de 12 minutes, sur 19 éditions. Il garde les étapes que la session a finies, écrit dans `control/newsletter.log`, et une fenêtre dit que le secours a servi. Sans secours, ou s'il ne rend rien, l'édition attend la session ; une fenêtre le dit.

Avec un modèle d'API, il n'y a pas de code 10 : la même commande va de la collecte au PDF sans s'arrêter. Quand il est seul (`--principal`), le service local la lance à l'heure, sans tâche planifiée.

La commande ne connaît ni les jours fériés ni les week-ends. Elle peut tourner n'importe quel jour : la dernière clôture connue est affichée avec sa date. Au-delà de 3 jours ouvrés (réglage `[instruments.staleness]`), une valeur est périmée et n'est plus affichée. La période couverte commence à l'heure d'arrêt de la dernière édition sortie (complète ou dégradée). Pour la première, c'est 8 h, le jour ouvré d'avant.

## 3. La commande

```bash
market-intelligence-run --config deploy/cloud.toml [options]
```

`python -m market_intelligence.run` est équivalent.

| Option | Effet |
|---|---|
| `--date AAAA-MM-JJ` | édition d'un autre jour (défaut : aujourd'hui) |
| `--cutoff HH:MM` | autre heure d'arrêt (défaut : 08:00) ; c'est alors une autre édition |
| `--force` | nouvelle exécution, depuis la collecte ; l'ancienne est conservée |
| `--backup` | le modèle branché en secours répond à la place de la session, et finit ce qu'elle a commencé ; s'il ne rend rien, l'édition reste en attente (code 10) |
| `--no-wait` | n'attend plus la session : les textes sans réponse manquent à l'édition |
| `--no-ai` | aucun appel d'IA : édition dégradée, données et calculs seulement |
| `--root DOSSIER` | dossier des données (défaut : dossier courant) |

## 4. Codes de sortie

| Code | Sens | Suite |
|---|---|---|
| 0 | édition terminée : complète ou dégradée. Aussi : « déjà terminée, rien à refaire » | relire le PDF |
| 1 | échec, ou enregistrement non terminé | lire le message et `ECHEC.md` (§7) |
| 2 | arguments ou configuration invalides, ou heure d'arrêt pas encore passée | lire la ligne « ERREUR », corriger, ou relancer plus tard |
| 3 | une autre exécution utilise le même dossier de données | attendre, puis relancer |
| 10 | réponse attendue de la session | suivre `INDEX.md`, puis relancer avec les mêmes options |

## 5. Dossiers et fichiers

Tout est créé sous `--root`. Tout est dans `.gitignore`.

| Dossier | Contenu | Supprimé par le code |
|---|---|---|
| `raw/` | documents bruts, nommés par leur empreinte SHA-256, jamais réécrits | jamais |
| `runs/<édition>/run-NN/` | une exécution : son état, ses fichiers, ses échanges avec la session | jamais |
| `reports/AAAA-MM-JJ/` | `market_intelligence.pdf`, `.md`, `.json` | jamais |
| `history/` | historique local des prix, un CSV par série | jamais |
| `ledger/` | registre des anticipations (trois fichiers JSONL) | jamais |
| `ai_calls/` | journal des échanges avec l'IA, réponses brutes | jamais |
| dossier de `MI_DELIVER_DIR` | `AAAA-MM-JJ_market_intelligence.pdf` et `.md` | jamais |

Une édition s'appelle `AAAA-MM-JJ_HHMM` (jour et heure d'arrêt). Son dossier d'exécution contient :

| Fichier | Étape |
|---|---|
| `state.json` | état de chaque étape : statut, heures, note, empreinte des fichiers produits, issue |
| `bundle.json` | 1. collecte |
| `snapshot.data.json` | 2. normalisation et calculs |
| `snapshot.extracted.json`, `facts.json` | 3. recherche |
| `report.data.json` | 5. analyse des données |
| `snapshot.written.json` | 6. rédaction |
| `snapshot.json`, `report.json` | 7. contrôle final |
| `report/` | 8. rendu |
| `record.json` | 9. enregistrement |
| `ai/orders/`, `ai/answers/` | ordres du code, réponses de la session |
| `ECHEC.md` | diagnostic d'une édition en échec |

Les dossiers se changent dans une configuration : `[run] runs_dir`, `raw_dir`, `reports_dir`, `ai_calls_dir`, `deliver_dir`, et `[history] dir`, `[ledger] dir`. La section `[run]` n'est pas dans la configuration livrée : ses valeurs par défaut sont dans le code.

Ne modifier aucun fichier produit. Tant que l'édition n'est pas terminée, un fichier changé à la main fait refaire son étape et toutes les suivantes.

## 6. Reprise et relances

| Situation | Ce que fait la commande |
|---|---|
| édition interrompue (arrêt, coupure, attente) | reprend à la première étape non terminée, dans le même dossier d'exécution ; rien n'est retéléchargé |
| édition terminée | s'arrête : « déjà terminée, rien à refaire » |
| édition en échec, ou `state.json` illisible | ouvre un nouveau dossier (`run-02`…) et recommence depuis la collecte ; l'ancien est gardé |
| enregistrement en échec (étape 9) | l'édition n'est pas terminée ; la relance reprend à cette étape |
| `--force` | ouvre un nouveau dossier, recollecte, redemande les textes |
| deux lancements simultanés | le second s'arrête (code 3), même pour un autre jour : une seule édition à la fois par dossier de données. Le système tient le verrou (`runs/edition.lock`) : un arrêt brutal n'en laisse aucun |

- **Fichiers déjà livrés.** Un fichier différent du même nom n'est pas écrasé : l'ancien devient `….v1`, `….v2`. Si l'ancien est ouvert dans un autre programme, c'est le nouveau qui prend ce nom, avec un avertissement.
- **Registre et historique.** Une relance n'ajoute rien deux fois. Les scénarios enregistrés par la première exécution du jour sont conservés, même si `--force` en produit d'autres.
- **Édition sans la session.** Relancer une édition en attente avec `--no-wait` garde les réponses déjà données ; avec `--no-ai`, elle sort sans aucun texte.
- **Date passée.** `--date` fonctionne, mais le résultat peut différer de celui du jour : les sources ne montrent que leur état présent. Deux exemples : le fichier de la Bank of England ne contient que le mois en cours, et les ajustements de cours de Yahoo sont ceux du moment. Un élément connu après l'heure d'arrêt est marqué et n'est pas utilisé. Une collecte commencée plus de deux heures après l'arrêt est dite en page 1 (« Édition reconstituée »).

## 7. Quand quelque chose échoue

| Constat | Ce qu'a fait le code | Que faire |
|---|---|---|
| code 1 et `ECHEC.md` | aucun rapport, rien d'enregistré. `ECHEC.md` (étape, cause) reste dans le dossier d'exécution : il n'est pas livré | corriger la cause, relancer |
| « aucune valeur de marché collectée » | toutes les sources de marché ont échoué | vérifier le réseau, relancer |
| « ÉDITION NON TERMINÉE : enregistrement en échec » | les rapports sont déjà livrés | corriger (disque plein, registre corrompu), relancer |
| « ERREUR : … » (code 2) | rien n'a commencé | corriger les arguments, le chemin ou le fichier TOML |
| « … illisible, laissé de côté » | le bundle d'une édition passée, un historique ou le registre est abîmé : il est ignoré pour le calcul, et nommé | réparer ou retirer le fichier nommé ; un registre abîmé bloque quand même l'enregistrement (ligne plus haut) |
| échec à l'étape `normalize`, « Historique … » | la collecte du jour doit compléter un fichier d'historique abîmé : l'édition échoue | réparer ou retirer ce fichier, relancer |
| Yahoo limite ou refuse ses réponses | reprises espacées, puis abandon au bout de 420 secondes ; l'édition continue avec les sources officielles, dégradée | accepter, ou relancer plus tard avec `--force` |
| « bibliothèque yfinance absente » | le collecteur Yahoo échoue, l'édition continue | `python -m pip install -e ".[market]"`, puis `--force` |
| une source officielle échoue | notée dans le journal de collecte ; une source critique (Trésor américain, BCE, Bundesbank) rend l'édition dégradée | rien, ou `--force` plus tard |
| la session ne répond pas | l'ordre reste écrit, code 10 | rien si une IA est branchée en secours (§2) ; sinon relancer la session, ou `--no-wait` |
| « la session Claude a échoué (code 1) », étude ou question du service | l'IA de secours écrit les textes ; sans elle, ils manquent | la connexion de Claude Code a peut-être pris fin : `claude auth status --text` donne sa date de fin, `claude auth login` en ouvre une nouvelle |
| une réponse est refusée | un ordre `.repair1`, puis `.repair2`, avec les erreurs ; ensuite le bloc manque, avec sa cause | laisser faire ; les refus sont dans `ai_calls/` |
| « recherche abandonnée », « rédaction abandonnée » | une réponse a fait échouer l'étape : elle est refaite sans IA, l'édition ou l'étude sort dégradée, avec ses chiffres | lire la note de l'étape (partie 6, `state.json`), puis `--force` |
| « recherche incomplète : N demandes à l'IA sans réponse » | la cause est entre parenthèses (budget atteint, IA indisponible, sortie invalide) ; ce qui est prouvé est gardé | budget atteint : relever le plafond en rebranchant le modèle avec `--plafond` ([COST_CONTROL.md](COST_CONTROL.md) §4), puis `--force` |
| « blocs rédigés refusés » | le contrôle final a refusé l'édition : les textes sont retirés, l'édition sort dégradée | lire la note de l'étape `final_check` (partie 6, `state.json`) |
| « PDF non produit » | le texte et le JSON sont livrés | corriger la cause, puis refaire le rendu seul : `market-intelligence --input runs/<édition>/run-NN/snapshot.json --out <dossier> --no-record` |
| « livraison impossible de … » | la copie a échoué ; l'édition est terminée, ses fichiers sont dans `runs/<édition>/run-NN/report/` | copier à la main : relancer ne recopie pas une édition terminée |
| code 3 | une autre exécution tient le verrou, l'IA de secours par exemple | attendre sa fin, une dizaine de minutes : le verrou disparaît avec elle |

**Alertes.** Le service local ([ALPHA_LAB_INTEGRATION.md](ALPHA_LAB_INTEGRATION.md), `mi-control-1`) regarde chaque minute et montre chaque chose une fois, dans une fenêtre de Windows :

| Alerte | Quand |
|---|---|
| « Aucune newsletter du … » | jour ouvré, newsletter automatique allumée, rien à 8 h 30 (`[control] newsletter_due`), PC allumé depuis 10 minutes. La suite dit quoi vérifier : l'application Claude, la clé de l'IA branchée, ou Internet |
| « La session Claude n'a pas écrit la newsletter : … a pris le relais… » | l'IA de secours vient de finir l'édition (§2) : vérifier l'application Claude ou l'abonnement |
| « La newsletter n'est pas sortie : ni la session Claude ni … n'ont répondu » | l'IA de secours n'a rien rendu : clé, crédit, plafond ou service. L'édition attend toujours la session. Une fois la cause corrigée, redémarrer le PC donne un nouvel essai |
| « La newsletter est sortie sans tous ses textes » | l'IA branchée n'a pas écrit le résumé du jour, pour les mêmes causes ; les chiffres y sont. La refaire : `--force` |
| « La newsletter n'a pas pu être écrite : … » | la commande a échoué, ou n'a pas démarré (`control/local.json` mal écrit). Cause dans `control/newsletter.log` |
| « Le PC est sur batterie… » | à partir de 20 h 50, la veille d'une édition : branché, le PC ne s'endort pas ; sur batterie, il se vide ou s'endort et l'édition sort en retard |

Une série dont la dernière valeur a une semaine ou plus est nommée dans les avertissements de la commande, dans `reports/newsletter.json` et dans `/v1/status`, sans fenêtre : elle n'est pas urgente. Une source en panne complète n'y est pas : elle est dans les limites des données de chaque édition.

Un PC éteint ne peut rien afficher. Pour ce cas, donner à `MI_PING_URL` l'adresse d'un service de surveillance (un compte gratuit, créé par le propriétaire) : il est appelé à la sortie de chaque édition du jour, et prévient quand l'appel n'arrive pas. L'adresse ne contient aucune donnée de l'édition. Un appel manqué donne un avertissement et n'arrête rien.

## 8. Relire une édition

1. Page 1 : bandeau « ÉDITION DÉGRADÉE » ou non, heures, valeurs datées.
2. Partie 6 : « Limites des données » (instruments absents et causes), journal de collecte, ligne « IA » (appels, modèle, coût), avertissements.
3. Cohérence du PDF et du texte. Liste complète : [QUALITY_CHECKLIST.md](QUALITY_CHECKLIST.md).

Causes d'absence affichées :

| Cause (JSON) | Sens |
|---|---|
| `not_licensed` | donnée sous licence, licence non prise |
| `source_unavailable` | source en échec, donnée périmée ou publiée trop tard |
| `input_missing` | le bloc dont le texte dépend est absent |
| `ai_disabled` | IA éteinte (`--no-ai` ou configuration) |
| `provider_unavailable` | aucune réponse de la session (`--no-wait`) ou fournisseur indisponible |
| `budget_exceeded` | plafond de dépense atteint (fournisseurs payants seulement) |
| `invalid_output` | réponse hors format après réparation, ou refusée par le contrôle final |
| `grounding_rejected` | chiffre ou affirmation sans preuve |
| `advice_rejected` | formulation de conseil |

**Anticipations échues.** `market-intelligence-eval --date AAAA-MM-JJ` les liste. L'édition automatique les donne à la recherche : la session propose une issue prouvée, le code la contrôle et l'écrit (bloc `resolutions`). Sans preuve, elles restent en attente ; un snapshot manuel peut aussi les résoudre. Voir [LEARNING_METHODOLOGY.md](LEARNING_METHODOLOGY.md).

## 9. L'ancienne voie : éditions manuelles

Elle reste utilisable pour une édition manuelle, une démonstration ou un ancien snapshot :

```bash
python tools/new_research_workspace.py --date AAAA-MM-JJ
market-intelligence --input research/AAAA-MM-JJ/snapshot.json --out reports/AAAA-MM-JJ
```

Un assistant remplit le snapshot 0.3 selon la [méthode éditoriale](METHODE_WEB_DU_VENDREDI.md) et le [prompt](../prompts/market_intelligence_fr.md). Le code valide, calcule et rend. Il ne collecte rien dans cette voie. Une édition manuelle réelle alimente le même historique et le même registre (option `--no-record` pour l'éviter).

## 10. Conservation et sauvegarde

Aucun code ne supprime quoi que ce soit. La règle de conservation (13 mois pour `raw/`, [DATA_CONTRACT.md](DATA_CONTRACT.md) §2) s'applique donc à la main.

| Dossier | À garder | Taille mesurée (2 décembre 2026, première édition) |
|---|---|---|
| `ledger/`, `history/` | toujours : ils ne se reconstruisent pas à l'identique | moins de 2 Mo |
| `reports/` | toujours | moins de 1 Mo |
| `runs/` | au moins les dix dernières éditions : la commande les relit (consensus archivé, révisions, période couverte) | environ 5 Mo |
| `raw/` | 13 mois ; plus longtemps pour un document lié à une anticipation non résolue | environ 11 Mo |
| `ai_calls/` | 13 mois : le journal est la seule trace des dépenses | moins de 1 Mo |

Ces dossiers contiennent des données sous conditions (Yahoo, presse) : les sauvegarder en privé, ne jamais les publier. Aucun code de sauvegarde n'existe.

## 11. Pas encore fait

- Série d'éditions consécutives sans intervention : à mesurer ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), phase 5).
- Serveur, minuterie, sauvegardes : plus tard (phase 6). Avec un modèle d'API, l'édition n'a plus besoin de l'application Claude : elle pourra tourner sur une machine toujours allumée.
- Modèle local (Ollama…) : la commande le branche, mais aucun essai réel n'a été fait.
