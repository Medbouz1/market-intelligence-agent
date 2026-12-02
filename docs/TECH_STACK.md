# Choix technologiques

Ce que le moteur utilise, et pourquoi. Décisions du 2 décembre 2026. Une technologie n'entre que si elle apporte un avantage mesurable. Toute nouvelle technologie est d'abord proposée et justifiée ici.

## 1. Point de départ

Le travail quotidien est dominé par l'attente du réseau (collecte) et par le temps de la session Claude (plusieurs minutes). Le calcul local n'est pas un goulot : quelques centaines de séries et de panneaux, en Python pur.

## 2. Langages et infrastructure

| Technologie | Verdict | Raison |
|---|---|---|
| **Python 3.11 ou plus récent** | retenu | Moteur existant et testé ; bibliothèques financières matures ; `tomllib` et `zoneinfo` dans la bibliothèque standard |
| **Fichiers** (JSON, CSV, JSONL) | retenu | Lisibles, copiables, sans service à faire tourner. Formats : [DATA_CONTRACT.md](DATA_CONTRACT.md) |
| **Tâche planifiée de l'application Claude** | retenu (mode CLOUD) | Lance la commande et répond aux ordres, avec l'abonnement du propriétaire |
| **Docker** (`python:3.11-slim` et polices DejaVu) | écrit, jamais exécuté | Serveur : plus tard ([deploy/README.md](../deploy/README.md)) |
| **systemd** (minuterie) | écrit, jamais exécuté | Même raison ; gère l'heure de Paris et le rattrapage |
| **PostgreSQL** | plus tard | Aucune base de données aujourd'hui. À décider avec le serveur |
| TypeScript, Go, Rust, C++ | non | Aucune interface à servir, aucun goulot de calcul. À revoir avec une mesure |

## 3. Bibliothèques

Règle : bibliothèque standard d'abord. Une dépendance n'entre que si elle remplace du code fragile.

| Besoin | Choix | Installation |
|---|---|---|
| PDF | ReportLab | paquet de base |
| Fuseaux sous Windows | `tzdata` | paquet de base |
| Forme des réponses de la session | `jsonschema` | paquet de base |
| Configuration | `tomllib` | bibliothèque standard |
| Requêtes des collecteurs officiels | `urllib.request` | bibliothèque standard. Une seule fonction, `collect/fetch.py` : HTTPS, hôtes déclarés, délai, taille maximale. `User-Agent` générique |
| Lecture des fichiers officiels | `re`, `csv`, `zipfile` | bibliothèque standard |
| Yahoo Finance | `yfinance` (amène pandas et numpy) | extra `market` |
| Fournisseurs d'API | `anthropic`, `openai` | extra `ai`, éteints, inutiles au mode CLOUD |
| Calculs | aucune bibliothèque | le moteur n'importe ni numpy ni pandas |

Le rendu d'un snapshot existant ne dépend ni de yfinance, ni d'un fournisseur d'IA. Un test impose moins de cinq secondes pour tout le bloc calculé, avec 700 titres et 260 séances (`tests/test_quant_performance.py`).

## 4. Modèles locaux (HYBRIDE, plus tard)

Aucun choix avant de connaître le matériel. Trois serveurs candidats parlent le même langage qu'une API OpenAI. L'adaptateur `openai_compat` les couvre par configuration.

| Candidat | Quand il convient |
|---|---|
| Ollama | installation simple, un seul utilisateur, modèles allégés |
| vLLM | carte graphique récente, plusieurs requêtes à la fois |
| llama.cpp | processeur seul, ou petite mémoire graphique |

Une tâche passera sur un modèle local s'il atteint son seuil de qualité sur un jeu d'évaluation ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §8). Ces jeux n'existent pas encore.

## 5. Hors du moteur

`equity_research/` (yfinance, pandas, numpy, scipy) est un sous-ensemble séparé, avec sa méthode et ses dépendances. Il garde une conclusion ACHAT / CONSERVER / VENTE, que la newsletter ne contient jamais.

## 6. Révision

Un choix est revu si une mesure montre un goulot, si un deuxième agent partage un composant, ou si l'infrastructure impose un autre langage. La mesure est écrite ici.
