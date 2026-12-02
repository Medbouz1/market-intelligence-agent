# Exploitation

Ce document décrit :
- l'exploitation actuelle de l'édition quotidienne ;
- l'exploitation cible sur le serveur Ubuntu existant ;
- le critère de bascule de l'une à l'autre.

> **Statut.** La partie 1 décrit ce qui tourne aujourd'hui. Les parties 2 à 4 sont une **cible** (phases 5 et 6) : rien n'y est implémenté.

## 1. Aujourd'hui : la voie actuelle

| Élément | Fonctionnement |
|---|---|
| Déclenchement | tâche planifiée sur un poste Windows, les jours ouvrés, peu après 8h (heure de Paris) |
| Exécutant | une session d'assistant conversationnel : recherche web selon la [méthode](METHODE_WEB_DU_VENDREDI.md) et le [prompt](../prompts/market_intelligence_fr.md), puis remplissage du snapshot |
| Production | `market-intelligence --input … --out …` : validation, analyse, PDF, texte, JSON |
| Stockage | dossiers `research/`, `reports/`, `history/`, `ledger/` hors git |
| Diffusion | dépôt du PDF dans le dossier partagé de l'utilisateur |
| Échec | constaté par l'utilisateur ; relance manuelle |

Cette voie dépend d'une session d'assistant ouverte. Elle reste la voie de production jusqu'à la bascule (partie 4), puis devient la voie de secours.

## 2. Cible : une commande d'édition

Une seule commande produit une édition de bout en bout. C'est une nouvelle entrée, `market-intelligence-run`, déclarée dans `[project.scripts]` de `pyproject.toml` comme `market-intelligence-history` et `market-intelligence-eval`. La commande actuelle `market-intelligence --input …` ne change pas. Les options sont indicatives :

```
market-intelligence-run [--date AAAA-MM-JJ] [--cutoff 08:00] [--force] [--no-ai]
```

Sans `--date`, l'édition est celle du jour, en heure de Paris.

**Identité d'une édition.** La date et l'heure d'arrêt des données (heure de Paris). Chaque exécution a son propre dossier `runs/<édition>/<exécution>/` avec un fichier d'état. Ce fichier enregistre, pour chaque étape :
- le statut ;
- l'heure de début et l'heure de fin ;
- l'empreinte de chaque artefact produit (bundle, réponses d'IA, snapshot, rapport).

**Édition terminée.** Une édition est « terminée » seulement quand l'étape ⑨ (enregistrement) a réussi, qu'elle soit complète ou dégradée.

| Exigence | Règle |
|---|---|
| Idempotence | Si une exécution de l'édition est terminée, la commande s'arrête sans rien refaire. Sinon, elle reprend l'exécution interrompue (voir Reprise). `--force` crée une nouvelle exécution ; l'ancienne est conservée, jamais écrasée. |
| Verrou | Un fichier de verrou exclusif par édition : PID, machine, heure de début. Une seconde exécution simultanée s'arrête aussitôt. Un verrou plus vieux que la durée maximale (45 minutes) est déclaré périmé et journalisé. |
| Reprise | Une exécution interrompue reprend à la première étape non terminée, étape ⑨ comprise. Elle réutilise les artefacts archivés : aucun document n'est retéléchargé, aucun appel d'IA n'est repayé. |
| Heures | Tout instant est écrit en ISO 8601 avec son décalage et comparé en UTC ; l'heure d'arrêt est définie en heure de Paris. Les changements d'heure passent par la base de fuseaux (`zoneinfo`), jamais par un décalage fixe. |
| Jours de marché fermé | L'édition est produite. Les places fermées sont marquées « séance fermée » d'après un calendrier de jours fériés en configuration, jamais avec une valeur reprise de la veille comme si elle était du jour. |
| Sans IA | `--no-ai`, ou l'absence de tout fournisseur : édition dégradée, avec données, calculs et rendu. Les blocs rédigés sont absents ; chacun est listé dans `edition.production.missing[]` (règle du schéma 0.4). Les données passent par le mode de validation des données seules de l'étape ④, à écrire en phase 2 : `engine.validate` actuel refuse un snapshot sans diagnostic, risques ni rendez-vous clé. |

## 3. Cible : planification et surveillance

**Minuterie systemd** (exemple ; valeurs à arrêter avec l'audit du serveur) :

```ini
# mia-edition.timer
[Timer]
OnCalendar=Mon..Fri 08:00 Europe/Paris
Persistent=true

# mia-edition.service
[Service]
Type=oneshot
ExecStart=/usr/bin/docker run --rm --env-file /etc/mia/env … market-intelligence-run
TimeoutStartSec=45min
```

- La minuterie interprète l'heure dans le fuseau de Paris, changements d'heure compris.
- Elle démarre à 8h00, l'heure d'arrêt des données. Collecter après l'arrêt est normal dans le pipeline automatique : le point-in-time repose sur `published_at` et `asof`, pas sur l'heure de collecte. L'avertissement actuel « recherche terminée après le cutoff » (`provenance.check_edition`) sera adapté au pipeline `automated` (phase 2).
- `Persistent=true` rattrape une exécution manquée (serveur éteint à 8h) au démarrage suivant. Le rapport porte alors sa vraie heure de génération.
- Les clés d'API sont fournies par l'environnement du service (fichier protégé ou `LoadCredential=`), jamais par l'image ni par git.
- Les collecteurs s'identifient par un User-Agent stable, propre au projet. Le contact exigé par la SEC vient d'une variable d'environnement, jamais de git.

**Calendrier cible d'une édition** (à mesurer) :

| Heure (Paris) | Étape |
|---|---|
| 8h00 | arrêt des données et début de la collecte |
| 8h10 | fin de la collecte (délai maximal configurable) |
| 8h10 à 8h25 | extraction, validation, analyse, rédaction, contrôle final |
| 8h30 | rendu, enregistrement, diffusion |

**Erreurs et réactions.**

| Événement | Réaction |
|---|---|
| Une source en échec | journalisée ; donnée indisponible. Édition complète si la source n'est pas critique, dégradée sinon. Les sources critiques sont déclarées dans la configuration (`[collect] critical_sources`, phase 2). |
| Toutes les sources de marché en échec | diagnostic d'échec ; notification immédiate |
| Fournisseur d'IA en panne | candidat suivant ; sinon édition dégradée |
| Budget atteint | édition dégradée, cause affichée ([COST_CONTROL.md](COST_CONTROL.md)) |
| Rendu PDF en échec | texte et JSON conservés (comportement actuel) ; notification |
| Stockage en échec | édition non terminée ; rapport conservé dans le dossier d'exécution ; l'exécution suivante reprend à l'étape ⑨ |

**Notification.** Canal à choisir avec l'utilisateur. Contenu :
- issue (complète, dégradée, échec) ;
- coût de l'édition ;
- nombre d'avertissements ;
- sources en échec ;
- lien vers le rapport.

Alerte si aucune édition n'est terminée à 9h00. Alertes de coût ([COST_CONTROL.md](COST_CONTROL.md) §4) : dépense du mois au-delà de 120 % de la prévision de la combinaison choisie, au prorata ; 90 % du plafond mensuel atteint.

**Journaux.**
- Une ligne JSON par événement d'étape dans le dossier d'exécution, et dans journald.
- Aucune clé ni aucun document entier dans les journaux.

**Sauvegarde et conservation.**
- Les dossiers `research/`, `reports/`, `runs/`, `raw/`, `history/`, `ledger/` et `ai_calls/` sont à inclure dans les sauvegardes du serveur.
- Ces sauvegardes, comme Docker, PostgreSQL et systemd sur le serveur, sont déclarées par l'utilisateur, à confirmer par l'audit de la phase 6.
- Les durées de conservation sont celles de [DATA_CONTRACT.md](DATA_CONTRACT.md) §2.

**Tests de reprise** (à automatiser en phase 6) :
- interruption à chaque étape, ⑨ comprise, puis relance ;
- double déclenchement ;
- jour de changement d'heure ;
- jour férié d'une place ;
- fournisseur coupé ;
- budget à zéro ;
- toutes les sources en échec.

## 4. Bascule vers l'exécution autonome

La voie autonome remplace la voie actuelle quand deux conditions sont réunies :
- **10 éditions consécutives** produites sans intervention, chacune complète ou dégradée, sans erreur bloquante ;
- pour chacune : aucune donnée non prouvée, et une comparaison avec l'édition de l'assistant du même jour. Seules sont comparées les valeurs d'un même instrument, d'un même `data_type` et d'une même date d'observation, aux tolérances près. Tout autre écart est enregistré et expliqué ; il n'a pas à concorder.

Sans licence de données de marché, ces éditions sont dégradées par construction ([DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md), porte avant la phase 5) :
- elles couvrent seulement les UST 2 et 10 ans, les Bund 2 et 10 ans et l'EUR/USD en taux de référence BCE de la veille ;
- S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI sont « non collecté » ;
- les règles de régime et les co-mouvements qui demandent ces instruments donnent « indéterminé ».

La désactivation de la tâche de l'assistant se fait seulement avec l'accord de l'utilisateur. Sa consigne est sauvegardée avant toute modification. La voie actuelle reste alors disponible en secours.

Critère de réussite de l'ensemble : si l'abonnement conversationnel s'arrête, la production continue avec les données des sources autorisées :
- la collecte, les calculs, la validation et le rendu ne dépendent d'aucun modèle ;
- la rédaction passe par un accès API (étapes A et B) ou un modèle local (étape C) ;
- à défaut, l'édition sort dégradée, avec les données des sources autorisées seulement ;
- une donnée manquante est affichée comme manquante, jamais remplacée.
