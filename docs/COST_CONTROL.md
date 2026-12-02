# Maîtrise des coûts

**Décision du propriétaire (2 décembre 2026).** Le mode CLOUD ne coûte rien en API : la couche 3 est une session de l'abonnement, par fichiers. Aucune clé n'est utilisée. Les fournisseurs payants sont dans le code et éteints. Les plafonds ci-dessous ne servent que s'ils sont un jour allumés.

> **Statut.** Implémenté (`src/market_intelligence/ai/`) : plafonds, réserve des tâches critiques, estimation avant appel, coût mesuré après, alertes au journal, prix dans la configuration. Aucun appel payant n'a été fait : les montants de la partie 3 sont des **estimations**. À faire : commande de synthèse des dépenses, envoi des alertes à l'exploitant.

## 1. Principes

1. **Deux plafonds.** Un plafond interne, journalier et mensuel, appliqué avant chaque appel. Un plafond chez le fournisseur, quand il le permet.
2. **Estimer, puis mesurer.** Avant l'appel : estimation par excès. Après : coût réel, d'après les jetons rendus. Un jeton est l'unité de texte facturée.
3. **Le critique d'abord.** Une part du budget du jour est gardée aux tâches `critical`.
4. **Un budget atteint ne bloque pas l'édition.** Elle sort dégradée, avec la cause `budget_exceeded`.
5. **Un abonnement n'est pas une API.** La session passe par des fichiers. Un fournisseur payant passe par son API officielle, avec sa propre clé.
6. **Chaque essai payant est approuvé** par le propriétaire, avec un plafond annoncé.

## 2. Tarifs de référence

Tarifs publics de l'API Anthropic, en dollars par million de jetons, lus dans la documentation officielle le 2 décembre 2026. Ils sont dans la configuration, jamais dans le code. Un modèle payant sans prix déclaré est refusé.

| Modèle | Entrée | Sortie | Lecture de cache | Remarque |
|---|---|---|---|---|
| Claude Haiku 5.5 | 0,10 | 0,50 | 0,01 | jusqu'à 100 000 jetons par requête ; 0,50 / 2,50 et 0,05 au-delà |
| Claude Sonnet 5.5 | 2,00 | 10,00 | 0,10 | |
| Claude Opus 5.5 | 4,00 | 20,00 | 0,20 | |

- L'écriture en cache (réemploi d'un début de requête) coûte 1,25 fois l'entrée.
- Le raisonnement du modèle est facturé comme de la sortie. Le niveau d'effort est donc un levier de coût.
- Le dossier n'est pas relu en cache d'une tâche à l'autre : changer de schéma de sortie invalide le cache.

## 3. Estimation par édition (fournisseurs payants)

Hypothèses à mesurer, une édition par jour ouvré :

| Tâche | Volume | Entrée | Sortie (texte et raisonnement) |
|---|---|---|---|
| extraction | 40 documents de 4 000 jetons | 160 000 | 40 000 |
| rédaction | 6 tâches sur un dossier de 20 000 jetons | 132 000 | 51 000 |

| Combinaison | Extraction | Rédaction | Total, marge de 30 % comprise | Par mois (21 éditions) |
|---|---|---|---|---|
| S. Session Claude (en place) | 0 $ | 0 $ | 0 $ d'API | 0 $ d'API |
| A. Haiku 5.5 extrait, Sonnet 5.5 rédige | 0,04 $ | 0,77 $ | 1,05 $ | environ 22 $ |
| B. Haiku 5.5 extrait, Opus 5.5 rédige | 0,04 $ | 1,55 $ | 2,06 $ | environ 43 $ |
| C. Sonnet 5.5 pour tout | 0,72 $ | 0,77 $ | 1,94 $ | environ 41 $ |
| D. Modèle local (HYBRIDE, plus tard) | 0 $ | 0 $ | 0 $ d'API | 0 $ d'API |

Calcul : extraction Haiku 0,16 × 0,10 + 0,04 × 0,50 = 0,036 $ ; extraction Sonnet 0,16 × 2 + 0,04 × 10 = 0,72 $ ; rédaction Sonnet 0,132 × 2 + 0,051 × 10 = 0,774 $ ; rédaction Opus 0,132 × 4 + 0,051 × 20 = 1,548 $ ; total = (extraction + rédaction) × 1,3.

La rédaction pèse l'essentiel. Le choix d'une combinaison se ferait sur la qualité mesurée, pas sur le prix seul.

## 4. Plafonds

Section `[ai.budget]` de la configuration. Valeurs livrées, jamais utilisées à ce jour :

| Plafond | Clé | Valeur | Effet |
|---|---|---|---|
| Journalier | `day_usd` | 2,50 $ | au-delà, plus aucun appel payant ce jour |
| Réserve critique | `critical_reserve` | 40 % | au-delà de 60 % consommés, seules les tâches `critical` passent |
| Mensuel | `month_usd` | 40 $ | au-delà, plus aucun appel payant jusqu'au mois suivant |
| Alerte de mois | `month_alert` | 90 % du plafond mensuel | ligne d'alerte dans le journal des appels |
| Alerte de prévision | `expected_edition_usd`, `edition_alert_ratio` | 1,05 $ par édition, 120 % | ligne d'alerte au-dessus de la prévision au prorata |
| Par appel | `max_output_tokens` de la tâche | selon la tâche | coupe une réponse trop longue |

- Un prix inconnu bloque l'appel. Un appel interrompu garde son estimation : une panne ne cache pas une dépense.
- Avec B ou C, le coût prévu dépasse le seuil de réserve et le plafond mensuel : les plafonds seraient à recalculer.
- Les alertes sont écrites dans le journal. La commande d'édition ne les imprime pas et ne les envoie pas.

## 5. Comptabilité

- Chaque appel est dans le journal des appels ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §9) : jetons, coût, tâche, modèle, statut. Une réponse de session y figure avec un coût nul.
- `edition.production.ai` donne dans le rapport le nombre d'appels, le coût et les modèles.

## 6. Leviers, si l'API est allumée

1. Dossier plus court : n'envoyer que les blocs utiles à chaque tâche.
2. Effort adapté à chaque tâche.
3. Petit modèle pour l'extraction, si sa précision mesurée tient le seuil.
4. Modèle local pour les tâches qu'il réussit (HYBRIDE).
5. Traitement par lots pour ce qui ne sert pas à l'édition du matin.

## 7. Autres coûts

- **Données.** Sources officielles gratuites et yfinance, sans coût. Une licence de données de marché est à acheter avant toute publication commerciale ; offres et prix à vérifier ([DATA_SOURCES.md](DATA_SOURCES.md)).
- **Abonnement.** La session Claude utilise l'abonnement du propriétaire et ses limites d'usage. Son coût n'est pas imputé à l'édition.
- **Infrastructure.** Aujourd'hui, le poste du propriétaire. Serveur : plus tard.
