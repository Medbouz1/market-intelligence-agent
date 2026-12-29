# Maîtrise des coûts

**Décision du propriétaire.** Par défaut, rien n'est payé en API : la couche 3 est une session de l'abonnement, par fichiers. Depuis le 29 décembre 2026, un modèle d'API peut la remplacer, par une commande ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §4). Les plafonds ci-dessous s'appliquent alors.

> **Statut.** Implémenté (`src/market_intelligence/ai/`) : plafonds, réserve des tâches critiques, estimation avant appel, coût mesuré après, alertes au journal, prix pris dans un catalogue public au branchement. Les volumes de la partie 3 sont **mesurés** sur des éditions d'essai ; aucune clé payante n'a encore servi. À faire : commande de synthèse des dépenses, envoi des alertes à l'exploitant.

## 1. Principes

1. **Deux plafonds.** Un plafond interne, journalier et mensuel, appliqué avant chaque appel. Seul l'essai du branchement y échappe : une à six petites questions, hors plafond et hors journal. Un plafond chez le fournisseur, quand il le permet.
2. **Estimer, puis mesurer.** Avant l'appel : estimation par excès. Après : coût réel, d'après les jetons rendus. Un jeton est l'unité de texte facturée.
3. **Le critique d'abord.** Une part du budget du jour est gardée aux tâches `critical`.
4. **Un budget atteint ne bloque pas l'édition.** Elle sort dégradée, avec la cause `budget_exceeded`.
5. **Un abonnement n'est pas une API.** La session passe par des fichiers. Un fournisseur payant passe par son API officielle, avec sa propre clé.
6. **Chaque essai payant est approuvé** par le propriétaire, avec un plafond annoncé.

## 2. Tarifs de référence

Tarifs publics de l'API Anthropic, en dollars par million de jetons, lus dans la documentation officielle le 2 décembre 2026. Ceux des autres modèles sont lus au branchement dans un catalogue public, ou donnés par `--prix`. Un modèle payant sans prix est refusé.

| Modèle | Entrée | Sortie | Lecture de cache | Remarque |
|---|---|---|---|---|
| Claude Haiku 5.5 | 0,10 | 0,50 | 0,01 | jusqu'à 100 000 jetons par requête ; 0,50 / 2,50 et 0,05 au-delà |
| Claude Sonnet 5.5 | 2,00 | 10,00 | 0,10 | |
| Claude Opus 5.5 | 4,00 | 20,00 | 0,20 | |

- L'écriture en cache (réemploi d'un début de requête) coûte 1,25 fois l'entrée.
- Le raisonnement du modèle est facturé comme de la sortie. Le niveau d'effort est donc un levier de coût.
- Le dossier n'est pas relu en cache d'une tâche à l'autre : changer de schéma de sortie invalide le cache.

## 3. Ce que coûte une édition

Mesuré le 29 décembre 2026 sur une édition d'essai complète : vraie collecte, 32 pages lues, Claude Sonnet 5.6 derrière un serveur d'essai compatible OpenAI, prix publics appliqués aux jetons.

| Étape | Appels | Entrée | Sortie | Durée |
|---|---|---|---|---|
| choix des pages | 2 | 65 000 | 1 000 | 21 s |
| lecture des pages | 6 | 211 000 | 30 000 | 3 min 11 |
| rédaction | 1, puis 1 réparation | 107 000 | 19 000 | 1 min 44 |
| **total** | 10 | **383 000** | **50 000** | 5 min 16, et 7 min 12 avec la collecte et le PDF |

Un prix de 2 $ en entrée et 10 $ en sortie donne 1,26 $ par édition. Avec ces volumes, arrondis à 400 000 et 50 000 jetons :

| Prix du modèle (entrée / sortie, par million) | Par édition | Par mois (21 éditions) |
|---|---|---|
| 0,10 / 0,50 | 0,07 $ | 1 $ |
| 0,70 / 2,10 | 0,39 $ | 8 $ |
| 2 / 10 | 1,30 $ | 27 $ |
| 4 / 20 | 2,60 $ | 55 $ |
| session Claude, ou modèle local | 0 $ d'API | 0 $ d'API |

Un petit modèle peut réfléchir davantage : le même jour, Claude Haiku 5.5 a pris 459 000 et 159 000 jetons, soit 0,13 $ à 0,10 / 0,50 au lieu de 0,07 $, et 13 minutes en tout. L'édition est complète.

Une étude avec le premier modèle : de 0,49 $ (Schneider Electric, 134 000 et 23 000 jetons, 2 min 51) à 1,27 $ (Micron, 304 000 et 66 000 jetons, 7 min 30, trois documents de la SEC lus). Le même jour qu'une édition, sa recherche s'arrête quand la réserve critique est atteinte, et l'étude le dit : à 2 / 10, prévoir `--plafond 5`. La commande de branchement donne le montant utile.

Un modèle branché en secours ne coûte que les jours où la session Claude ne répond pas : le tableau du mois vaut pour un modèle qui fait tout.

Un abonnement Claude Max comprend 100 $ de crédits d'API par mois (Ultra : 200 $ ; Pro : aucun), à relier une fois à une organisation de la Console, sans moyen de paiement ([documentation](https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers), lue le 29 décembre 2026). Un modèle d'Anthropic branché en secours ne coûte alors rien de plus. Ces crédits s'arrêtent avec l'abonnement.

- La lecture des pages pèse la moitié : le dossier est renvoyé à chaque groupe de pages. Un fournisseur qui garde le début des requêtes en mémoire coûte moins cher que ce tableau.
- Le prix ne dit rien de la qualité. Les tableaux et les calculs ne changent pas d'un modèle à l'autre ; les causes trouvées et les textes, si.

## 4. Plafonds

Section `[ai.budget]` de la configuration. Ils comptent ensemble la newsletter, les études et les questions :

| Plafond | Clé | Valeur | Effet |
|---|---|---|---|
| Journalier | `day_usd` | 2,50 $ | au-delà, plus aucun appel payant ce jour |
| Réserve critique | `critical_reserve` | 40 % | au-delà de 60 % consommés, seules les tâches `critical` passent |
| Mensuel | `month_usd` | 40 $ | au-delà, plus aucun appel payant jusqu'au mois suivant |
| Alerte de mois | `month_alert` | 90 % du plafond mensuel | ligne d'alerte dans le journal des appels |
| Alerte de prévision | `expected_edition_usd`, `edition_alert_ratio` | coût estimé au branchement, 120 % | ligne d'alerte au-dessus de la prévision au prorata |
| Par appel | `max_output_tokens` de la tâche | selon la tâche | coupe une réponse trop longue |

- Un prix inconnu bloque l'appel. Un appel interrompu, ou dont le service ne dit pas l'usage, compte à son estimation : une panne ne cache pas une dépense.
- Les plafonds se règlent au branchement : `--plafond DOLLARS` fixe celui du jour, et porte celui du mois à 21 fois ce montant, sans jamais le baisser sous 40 $. La commande les affiche, et avertit quand une édition par jour ouvré ne tiendrait pas dedans, ou quand ce qui est déjà dépensé dans la journée n'en laisse plus la place (deux modèles comparés le même jour).
- Les alertes sont écrites dans le journal. La commande d'édition ne les imprime pas et ne les envoie pas.

## 5. Comptabilité

- Chaque appel est dans le journal des appels ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §9) : jetons, coût, tâche, modèle, statut. Une réponse de session y figure avec un coût nul.
- `edition.production.ai` donne dans le rapport le nombre d'appels, le coût (estimé pour un appel sans usage déclaré) et les modèles.

## 6. Leviers, si l'API est allumée

1. Dossier plus court : fait, chaque appel de la recherche ne reçoit que ce qui lui sert (un tiers de jetons en moins par appel).
2. Effort adapté à chaque tâche.
3. Petit modèle pour l'extraction, si sa précision mesurée tient le seuil.
4. Modèle local pour les tâches qu'il réussit.
5. Traitement par lots pour ce qui ne sert pas à l'édition du matin.

## 7. Autres coûts

- **Données.** Sources officielles gratuites et yfinance, sans coût. Une licence de données de marché est à acheter avant toute publication commerciale ; offres et prix à vérifier ([DATA_SOURCES.md](DATA_SOURCES.md)).
- **Abonnement.** La session Claude utilise l'abonnement du propriétaire et ses limites d'usage. Son coût n'est pas imputé à l'édition.
- **Infrastructure.** Aujourd'hui, le poste du propriétaire. Serveur : plus tard.
