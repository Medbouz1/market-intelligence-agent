# Fusion de equity-research-method dans market-intelligence-agent — design court

> **Document historique** (conception d'une étape passée). État actuel : [ARCHITECTURE.md](../../ARCHITECTURE.md).

- Date : 30 novembre 2026
- Statut : approuvé par l'utilisateur (« Oui, lance-la »)
- Étape 1 sur 3. Suivantes : veille quotidienne planifiée, analyse d'action réutilisable.
- **Mise à jour du 30 novembre 2026 :** à la demande de l'utilisateur, `market-intelligence-agent` et `equity-research-method` sont repassés en public après un audit des informations sensibles portant sur tout l'historique. Les mentions « privé » ajoutées à la documentation ont été retirées.

## Intention

Un seul dépôt privé pour deux usages :
- chaque matin, la veille de marché, selon la méthode web du vendredi (inchangée) ;
- à la demande, l'analyse détaillée d'une action, comme l'exemple NVIDIA de novembre 2026.

## Approches considérées

| Option | Description | Décision |
|---|---|---|
| A | Tout dans `market-intelligence-agent`, passé en privé | **Retenue par l'utilisateur** |
| B | Dépôt public avec seulement le code de la méthode ; exemple NVDA et veilles rangés ailleurs | Écartée : rendrait la méthode publique |
| C | Nouveau dépôt privé réunissant les deux | Proposée par Claude, écartée au profit de A |

Contexte du choix :
- `market-intelligence-agent` était public (modèle GitHub, 0 étoile, 0 fork) ;
- `equity-research-method` était privé et contient 62 fichiers bruts Yahoo Finance, que le registre des sources déconseille de redistribuer.

## Décisions

- **Ordre :** passage en privé **avant** tout envoi du contenu de la méthode.
- **Emplacement :** méthode entière sous `equity_research/`, sans aucune modification (151 fichiers). Le code résout ses chemins depuis son propre dossier (`paths.py` : `REPO = parents[1]`).
- **Historique :** fusion git de type subtree ; le commit d'origine `86b0c2d` reste ancêtre de la branche.
- **Branche :** travail sur `feat/fusion-equity-research`, au choix de l'utilisateur ; `main` reste intacte.
- **Documentation :**
  - section « Analyse détaillée d'une action » dans les deux README ;
  - mentions « public » corrigées dans `README.md`, `docs/SECURITY.md` et `docs/ALPHA_LAB_INTEGRATION.md` ;
  - méthode du vendredi, prompt et registre des sources inchangés.
- **Identité des commits :** adresse noreply GitHub du compte, passée commande par commande. Aucune identité git n'est configurée sur la machine, et l'adresse personnelle n'est pas réutilisée.
- **Ancien dépôt :** `Medbouz1/equity-research-method` et sa copie locale restent intacts.
- **Copie de travail :** un clone local du dépôt sur le poste de l'utilisateur.

## Non-objectifs (étapes suivantes)

- Veille quotidienne planifiée : heure, jours et livraison.
- Analyse d'action paramétrable pour n'importe quel titre. Deux points à traiter :
  - archiver les PDF d'analyse malgré la règle `*.pdf` du `.gitignore` racine ;
  - fournir un environnement Python : `reportlab`, `pypdf` et `yfinance` sont absents des Python installés.

## Vérifications

- `gh repo view` renvoie `PRIVATE`.
- `git rev-parse HEAD:equity_research` est égal à l'arbre de `86b0c2d` (`445ddcf…`), avec 151 fichiers.
- Tests unitaires de MIA verts en local ; suite complète, dont le PDF de démonstration, sur GitHub Actions.
- Après envoi : SHA local de la branche égal au SHA distant.
