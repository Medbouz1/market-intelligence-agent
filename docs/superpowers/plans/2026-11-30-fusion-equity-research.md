# Fusion equity-research-method → market-intelligence-agent — plan d'exécution

> **Document historique** (plan d'exécution d'une étape passée). État actuel : [ARCHITECTURE.md](../../ARCHITECTURE.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Réunir la méthode d'analyse d'action dans le dépôt de veille, passé en privé, sans modifier aucun fichier de la méthode.

**Architecture:** Fusion git de type subtree sous `equity_research/`, documentation MIA ajustée, aucun code nouveau.

**Tech Stack:** git (subtree), GitHub CLI, Python 3.11+ (tests MIA, bibliothèque standard).

**Spec:** [docs/superpowers/specs/2026-11-30-fusion-equity-research-design.md](../specs/2026-11-30-fusion-equity-research-design.md)

**Exécution :** en natif dans la session, l'utilisateur ayant demandé de lancer directement.

## Global Constraints

- Le dépôt doit être `PRIVATE` avant tout `git push` contenant `equity_research/`.
- Arbre `equity_research/` == arbre de `86b0c2d` (`445ddcfd3edc9bb4a1a1e974356f82c1aa72d000`).
- `docs/METHODE_WEB_DU_VENDREDI.md`, `prompts/market_intelligence_fr.md` et `SOURCES_REGISTRY.md` restent inchangés.
- L'ancien dépôt `equity-research-method` n'est ni modifié, ni archivé, ni supprimé.
- Commits sur `feat/fusion-equity-research`, identité adresse noreply du compte GitHub.

## Review Focus

- Envoi avant le passage en privé : relire `visibility` juste avant `git push`.
- Fins de ligne Windows (`core.autocrlf`) : `git status` doit rester vide après la fusion.
- `.gitignore` racine (`*.pdf`) : `git ls-files` doit lister le PDF NVDA.
- Cache Python écrit dans `equity_research/` pendant les contrôles : utiliser `python -B`.
- CI GitHub Actions : la suite MIA ne doit pas dépendre du nouveau dossier.

---

### Task 1: Passer le dépôt en privé

- [x] `gh repo edit Medbouz1/market-intelligence-agent --visibility private --accept-visibility-change-consequences`
- [x] Vérifier : `gh repo view Medbouz1/market-intelligence-agent --json visibility` → `PRIVATE`

### Task 2: Fusionner la méthode sous `equity_research/`

- [x] `git switch -c feat/fusion-equity-research`
- [x] `git -c user.name=… -c user.email=… subtree add --prefix=equity_research <chemin du dépôt equity-research-method> main -m "<message>"`
- [x] Vérifier :
  - arbres identiques ;
  - `git ls-tree -r --name-only HEAD equity_research | wc -l` → 151 ;
  - `git merge-base --is-ancestor 86b0c2d HEAD` → vrai ;
  - `git status --porcelain` vide ;
  - `paths.REPO` → `…\equity_research`.

### Task 3: Documentation

- Modify: `README.md`, `README_FR.md`, `docs/SECURITY.md`, `docs/ALPHA_LAB_INTEGRATION.md`
- Create: ce plan et la spec
- [ ] Vérifier : `grep -rn "PUBLIC REPOSITORY\|This public project\|This is a public" README.md docs` → aucune ligne
- [ ] Commit `docs: …`

### Task 4: Tests et envoi

- [ ] `PYTHONPATH=src python -B -m unittest discover -s tests -v` → `OK`
- [ ] Relire `PRIVATE`, puis `git push -u origin feat/fusion-equity-research`
- [ ] Vérifier :
  - SHA distant de la branche == SHA local ;
  - 151 fichiers sous `equity_research/` côté GitHub ;
  - exécution GitHub Actions de la branche.
