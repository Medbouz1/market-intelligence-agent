# Veille quotidienne Market Intelligence — plan d'exécution

> **Document historique** (plan d'exécution d'une étape passée). État actuel : [ARCHITECTURE.md](../../ARCHITECTURE.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produire chaque matin ouvré l'édition Market Intelligence selon la méthode du vendredi, et la livrer dans le Google Drive de l'utilisateur.

**Architecture:** Une tâche planifiée de l'application Claude lance une session neuve à 8h05 (Europe/Paris). Cette session suit le prompt du dépôt, utilise le CLI existant, puis copie les livrables dans le dossier Drive synchronisé. Aucun code nouveau dans le dépôt.

**Tech Stack:** Application Claude (tâches planifiées), Python 3.13 et `.venv` avec `reportlab`, Google Drive pour ordinateur.

**Spec:** [docs/superpowers/specs/2026-11-30-veille-quotidienne-design.md](../specs/2026-11-30-veille-quotidienne-design.md)

**Exécution :** en natif dans la session, l'utilisateur ayant demandé de lancer directement.

## Global Constraints

- La méthode (`docs/METHODE_WEB_DU_VENDREDI.md`, `prompts/market_intelligence_fr.md`) prime :
  - aucune API, clé, compte, abonnement ou connecteur ajouté ;
  - aucun accès IBKR, aucun ordre.
- Aucune édition commitée ni poussée sur GitHub.
- Cutoff 08:00 Europe/Paris ; éditions du lundi au vendredi seulement.
- Aucun chemin local de l'utilisateur dans les fichiers du dépôt public.

## Review Focus

- **Application fermée à 8h05**, puis ouverture le week-end : aucune édition ne doit être produite le samedi ou le dimanche.
- **Double exécution le même jour** : ne pas écraser l'édition déjà livrée.
- **Échec de génération du PDF** : livrer la version texte avec un avertissement, jamais un PDF vide.
- **Valeur introuvable** : `status="unavailable"`, `value=null`, jamais de chiffre de remplissage.
- **Écriture dans le Drive impossible** : signaler l'échec dans la notification.

---

### Task 1: Nettoyer la branche et la fusionner dans `main`

- [ ] `git reset --soft 286ba12`, puis un seul commit de documentation. Vérifier : l'arbre de ce commit est égal à celui de `a602412`.
- [ ] Ajouter les documents de l'étape 2 dans un commit séparé.
- [ ] `git push --force-with-lease=feat/fusion-equity-research:<ancien SHA> origin feat/fusion-equity-research`
- [ ] Ouvrir la pull request vers `main`, la fusionner avec un commit de fusion (l'historique de `86b0c2d` est conservé), puis `git switch main && git pull --ff-only`.

### Task 2: Environnement Python

- [ ] `python -m venv .venv`, puis `.venv/Scripts/python -m pip install "reportlab>=4.2,<5"`
- [ ] Vérifier :
  - les tests unitaires passent ;
  - `PYTHONPATH=src .venv/Scripts/python -B -m market_intelligence.cli --input examples/demo_snapshot.json --out <dossier temporaire> --allow-synthetic` produit un PDF.

### Task 3: Drive et exclusion locale

- [ ] Créer le dossier « Market Intelligence » dans le Drive.
- [ ] Ajouter `research/` à `.git/info/exclude`.
- [ ] Vérifier : `git status --porcelain` reste vide après la création d'un espace de recherche.

### Task 4: Tâche planifiée et essai réel

- [ ] Créer la tâche, cron `5 8 * * 1-5` en heure locale (fuseau Europe/Paris vérifié), avec un prompt autonome reprenant les règles ci-dessus.
- [ ] Lancer un essai immédiat.
- [ ] Vérifier dans le Drive :
  - le PDF et la version texte du jour ;
  - le PDF relu : sept sections et des sources ;
  - aucun commit ajouté dans le dépôt.
