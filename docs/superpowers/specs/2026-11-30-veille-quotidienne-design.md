# Veille quotidienne Market Intelligence — design court

> **Document historique** (conception d'une étape passée). État actuel : [ARCHITECTURE.md](../../ARCHITECTURE.md).

- Date : 30 novembre 2026
- Statut : approuvé par l'utilisateur (« Oui, vas-y »)
- Étape 2 sur 3. Précédente : fusion. Suivante : analyse d'action réutilisable.

## Intention

Chaque matin ouvré, l'utilisateur reçoit l'édition Market Intelligence dans son Google Drive, en PDF et en texte. Elle est produite selon la méthode web du vendredi, inchangée.

## Approches considérées

| Option | Description | Décision |
|---|---|---|
| Tâche planifiée locale (application Claude) | Une session neuve chaque matin sur le poste de l'utilisateur, avec livraison dans le dossier Google Drive synchronisé | **Retenue** |
| Routine dans le cloud | Tournerait même poste éteint | Écartée pour l'instant : accès au Drive non vérifié |
| Dossier local seul | PDF laissé dans `reports/` | Écartée : l'utilisateur veut lire la veille sur son Drive |

## Décisions

- **Déclenchement :** du lundi au vendredi à 8h05, heure de Paris, avec un cutoff à 08:00 comme le prévoit la méthode.
  - Application fermée : la tâche s'exécute à l'ouverture suivante.
  - Week-end : aucune édition.
- **Déroulé :**
  1. `tools/new_research_workspace.py` crée l'espace du jour ;
  2. recherche web selon `docs/METHODE_WEB_DU_VENDREDI.md` et `prompts/market_intelligence_fr.md` ;
  3. snapshot vérifié, tests, génération par le CLI ;
  4. relecture du PDF et rédaction de la version texte.
- **Livraison :** le PDF, la version texte et le journal de recherche sont copiés dans un dossier « Market Intelligence » du Google Drive de l'utilisateur, puis une notification de fin est envoyée.
- **Confidentialité :** aucune édition n'est commitée ni poussée sur GitHub, le dépôt étant public. Le dossier `research/` est exclu localement via `.git/info/exclude`.
- **Environnement :** un environnement Python propre au dépôt (`.venv`, ignoré par git) contient la seule dépendance, `reportlab`. Le code est lancé avec `PYTHONPATH=src`.
- **Pas de doublon :** aucune seconde édition si le PDF du jour est déjà dans le Drive.
- **Les règles de la méthode priment :**
  - une valeur non vérifiée est marquée indisponible ;
  - si le PDF est impossible, le rapport est livré en texte, avec un avertissement ;
  - aucune API, aucune clé, aucun accès IBKR, aucun ordre.

## Préparation

- **Branche `feat/fusion-equity-research` :** regrouper ses deux commits de documentation, ce qui retire un chemin local de son historique, puis la fusionner dans `main` par une pull request.
- **Premier essai réel le jour même**, avant le premier matin automatique.

## Hors périmètre

- **Améliorations de la feuille de route** (contrôle de cohérence snapshot↔PDF, historique daté des éditions) : plus tard, sans changer de méthode.
- **Analyse d'action réutilisable** : étape 3.
