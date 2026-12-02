# Maîtrise des coûts

Les appels d'IA payants sont plafonnés par le code, journalisés un par un et estimés avant d'être faits. Un budget atteint ne bloque pas l'édition : il la rend **dégradée**, avec la cause affichée. Le code ne continue jamais d'appeler un modèle payant au-delà d'un plafond.

> **Statut.** Implémenté (`src/market_intelligence/ai/`) : plafonds, réserve critique, estimation avant appel, coût mesuré après, alertes, journal, prix dans la configuration. La voie par défaut, la session Claude de l'abonnement ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §3 bis), ne coûte rien en API : les plafonds ne concernent que les fournisseurs payants. **Cible** : la commande de synthèse des dépenses, et les mesures qui remplaceront les **estimations** de la section 3 (aucun appel payant n'a été fait).

## 1. Principes

1. **Deux plafonds, deux protections.**
   - Plafond interne (journalier et mensuel) appliqué par le routeur **avant** chaque appel.
   - Plafond de dépense configuré chez chaque fournisseur, quand il le permet, en filet de sécurité.
2. **Estimer, puis mesurer.**
   - Avant l'appel : estimation par excès (jetons d'entrée comptés, plus le maximum de sortie autorisé).
   - Après l'appel : coût réel calculé à partir des jetons rendus par le fournisseur.
3. **Le critique d'abord.** Une réserve du budget journalier est gardée pour les tâches marquées `critical` (diagnostic, scénarios). Les tâches secondaires sont sautées en premier.
4. **Aucun abonnement conversationnel n'est une API.** La production utilise des accès API officiels, facturés à l'usage, avec leur propre clé et leur propre budget.
5. **Chaque essai payant est approuvé.** Pendant le développement, un appel réel (test d'intégration, constitution d'un jeu d'évaluation) se fait avec l'accord de l'utilisateur et un plafond annoncé.

## 2. Tarifs de référence

Tarifs publics de l'API Anthropic, en dollars par million de jetons, d'après la documentation officielle consultée le 2 décembre 2026. Ils sont gardés dans la configuration (`[ai.providers.anthropic.models]`), jamais dans le code. Un modèle payant sans prix déclaré est refusé.

| Modèle | Entrée | Sortie | Lecture de cache | Remarque |
|---|---|---|---|---|
| Claude Haiku 5.5 | 0,10 | 0,50 | 0,01 | requêtes jusqu'à 100 000 jetons ; 0,50 / 2,50, cache 0,05, au-delà |
| Claude Sonnet 5.5 | 2,00 | 10,00 | 0,10 | |
| Claude Opus 5.5 | 4,00 | 20,00 | 0,20 | |
| Claude Fable 5.2 | 8,00 | 40,00 | 0,20 | non prévu dans la chaîne quotidienne |

- L'écriture en cache (durée de vie par défaut de 5 minutes) coûte environ 1,25 fois l'entrée. La lecture d'un préfixe en cache suit la colonne du tableau : 0,05 fois l'entrée pour Sonnet 5.5 et Opus 5.5, 0,1 fois pour Haiku 5.5.
- Le traitement par lots est facturé moitié prix. Son délai de traitement n'est pas garanti, alors que l'édition du matin est produite dès l'heure d'arrêt de 8h ([OPERATIONS.md](OPERATIONS.md) §3). Il n'est donc pas utilisé pour l'édition. Il convient aux évaluations des fournisseurs (jeux d'évaluation).
- Le raisonnement du modèle est facturé comme de la sortie. Le niveau d'effort est donc un levier de coût direct.

Les autres fournisseurs sont ajoutés à ce tableau quand ils sont activés, avec la date de vérification. Un modèle local a un coût marginal compté à zéro ; le matériel et l'électricité ne sont pas imputés ici.

## 3. Estimation par édition

Hypothèses à mesurer (une édition, un jour ouvré) :

| Tâche | Volume | Entrée | Sortie (texte + raisonnement) |
|---|---|---|---|
| ③ Extraction | 40 documents de 4 000 jetons | 160 000 jetons | 40 × 1 000 = 40 000 jetons |
| ⑥ Rédaction | 6 tâches sur un dossier de 20 000 jetons | 132 000 jetons (6 × 22 000), au plein tarif | 6 × 8 500 = 51 000 jetons |

Le dossier n'est pas lu en cache d'une tâche à l'autre. Chaque tâche a son propre schéma de sortie, et changer de schéma (`output_config.format`) invalide le cache de la requête : la première version de cette estimation, qui comptait cinq lectures en cache, était trop basse. Le cache ne sert qu'à une réparation de la même tâche.

| Combinaison | Extraction | Rédaction | Total avec 30 % de marge (nouvelles tentatives, réparations) | Par mois (21 éditions) |
|---|---|---|---|---|
| S. Session Claude (voie par défaut) | 0 $ | 0 $ | 0 $ d'API | 0 $ d'API |
| A. Haiku 5.5 extrait, Sonnet 5.5 rédige | 0,04 $ | 0,77 $ | 1,05 $ | environ 22 $ |
| B. Haiku 5.5 extrait, Opus 5.5 rédige | 0,04 $ | 1,55 $ | 2,06 $ | environ 43 $ |
| C. Sonnet 5.5 pour tout | 0,72 $ | 0,77 $ | 1,94 $ | environ 41 $ |
| D. Modèle local pour tout (étape C) | 0 $ | 0 $ | 0 $ d'API | 0 $ d'API |

Calcul (volumes en millions de jetons, prix du tableau de la section 2) :
- extraction Haiku 5.5 : 0,16 × 0,10 + 0,04 × 0,50 = 0,036 $ ; Sonnet 5.5 : 0,16 × 2 + 0,04 × 10 = 0,72 $ ;
- rédaction Sonnet 5.5 : 0,132 × 2 + 0,051 × 10 = 0,774 $ ; Opus 5.5 : 0,132 × 4 + 0,051 × 20 = 1,548 $ ;
- total = (extraction + rédaction) × 1,3 ; mois = total × 21.

Lecture :
- La rédaction pèse l'essentiel du coût. Ce qui la fait varier, ce sont la taille du dossier, l'effort demandé et le nombre de tâches.
- L'extraction par un petit modèle coûte quelques centimes par jour. Il faut d'abord vérifier sa précision sur le jeu d'évaluation de l'extraction (phase 3).
- Le choix entre A et B se fera sur la qualité mesurée, pas sur le prix seul. Le jeu d'évaluation de la rédaction est livré en phase 5. Sa qualité est la part des textes qui passent le contrôle de preuve et la garde anti-recommandation, complétée par la note d'une grille de relecture humaine.
- Avant ce jeu, les routes de rédaction peuvent admettre un candidat non évalué (`allow_unevaluated = true`, pendant la période d'amorçage seulement). Le choix de la combinaison reste alors provisoire.

## 4. Plafonds proposés

À valider par l'utilisateur. Ils sont dans la section `[ai.budget]` de la configuration.

| Plafond | Valeur proposée | Effet |
|---|---|---|
| Journalier | 2,50 $ | au-delà, plus aucun appel payant ce jour |
| Réserve critique | 40 % du journalier | au-delà de 60 % consommés, seules les tâches `critical` passent |
| Mensuel | 40 $ | au-delà, plus aucun appel payant jusqu'au mois suivant : éditions dégradées |
| Alertes | dépense du mois en cours supérieure à 120 % de la prévision de la combinaison retenue, au prorata des éditions produites ; 90 % du plafond mensuel | notification à l'exploitant |
| Par appel | sortie maximale fixée par tâche | coupe une réponse anormalement longue |
| Phase 3 (essais) | annoncé et approuvé avant chaque série d'essais | aucun essai payant sans accord |

- Exemple d'alerte au prorata, combinaison A : après 10 éditions dans le mois, alerte au-delà de 10 × 1,05 $ × 1,2 = 12,60 $.
- Avec B ou C, le coût prévu avec marge (2,06 $ ou 1,94 $) dépasse le seuil de la réserve critique (60 % de 2,50 $, soit 1,50 $) et, sur le mois, le plafond de 40 $. Un jour de nouvelles tentatives, les dernières tâches non critiques seraient sautées. Les plafonds journalier et mensuel sont donc à recalculer quand la combinaison est choisie : au moins 1,2 fois le coût prévu, pour que l'alerte au prorata se déclenche avant le plafond.

## 5. Comptabilité

- Chaque appel est enregistré dans le journal des appels ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md), §9) : jetons, coût, tâche, modèle, statut.
- Une commande de synthèse (cible) affichera les dépenses par jour, par mois, par tâche et par fournisseur, et le coût par tâche réussie.
- Le bloc `edition.production.ai` du snapshot (schéma 0.5, [DATA_CONTRACT.md](DATA_CONTRACT.md)) donne le coût de l'édition dans le rapport lui-même.

## 6. Leviers, dans l'ordre

1. Une seule demande pour tous les blocs (ordre `write_edition`) : le dossier n'est lu qu'une fois. La mise en cache de la consigne reste demandée ; celle du dossier ne sert pas entre deux tâches (section 3).
2. Dossier plus court : n'envoyer que les blocs utiles à chaque tâche.
3. Effort adapté à chaque tâche : bas pour l'extraction et le classement, moyen pour la rédaction. Toute hausse doit être justifiée par une mesure.
4. Petit modèle pour l'extraction, si sa précision mesurée tient le seuil.
5. Modèle local pour les tâches qu'il réussit sur le jeu d'évaluation (étape C : modèles locaux et API, une fois que le serveur héberge des modèles, phase 6 et au-delà).
6. Traitement par lots pour tout ce qui ne sert pas à l'édition du matin (évaluations des fournisseurs).

## 7. Autres coûts

- **Données.** La phase 2 commence par des sources officielles gratuites (classe A de [DATA_SOURCES.md](DATA_SOURCES.md)). Une source qui demande un compte gratuit (classe B) est soumise à l'accord de l'utilisateur. Une source sous licence (classe D) n'entre qu'après une décision chiffrée.
- **Licence de données de marché.** C'est une porte de décision explicite avant la phase 5. La licence doit couvrir le stockage, l'affichage et l'usage par une IA. Sans elle, les éditions automatiques ne couvrent que les taux à 2 et 10 ans américains et allemands, et le taux de référence BCE EUR/USD de la veille. S&P 500, Nasdaq 100, CAC 40, Euro Stoxx 50, or, Brent et WTI sont marqués « non collecté », et chaque édition automatique est dégradée par construction. Les offres et leurs prix sont à vérifier ; ils ne sont pas comptés ici.
- **Infrastructure.** Le serveur, Docker et PostgreSQL sont déclarés par l'utilisateur, à confirmer par l'audit de la phase 6. Aucun service hébergé payant n'est prévu.
