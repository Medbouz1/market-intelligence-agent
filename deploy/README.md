# Déploiement

Aucun secret dans ce dossier. L'exploitation quotidienne est décrite dans [docs/OPERATIONS.md](../docs/OPERATIONS.md).

| Fichier | Rôle | Statut |
|---|---|---|
| `cloud.toml` | configuration du mode CLOUD : la couche 3 est une session Claude, Yahoo est activé | à passer à `--config` |
| `tache_claude.md` | modèle de consigne pour la tâche planifiée de l'application Claude | modèle à copier |
| `Dockerfile` | image du moteur, avec les extras `ai` et `market` | écrit, jamais exécuté |
| `systemd/mia-edition.service`, `systemd/mia-edition.timer` | édition de 8 h sur un serveur Linux, jours ouvrés | écrits, jamais exécutés |

## Aujourd'hui : le mode CLOUD, sur le poste

1. Installer le paquet ([README_FR](../README_FR.md)).
2. Créer une tâche planifiée dans l'application Claude, les jours ouvrés, peu après 8 h (heure de Paris).
3. Y copier la consigne de `tache_claude.md`. Remplacer les deux emplacements entre chevrons par les chemins du poste. Ne jamais publier ces chemins.

La session lance la commande, lit les ordres, écrit ses réponses et relance. Elle n'écrit que dans le dossier `answers` de l'exécution.

Pour qu'un modèle d'API prenne le relais de la session, ou la remplace : [docs/AI_PROVIDER_INTERFACE.md](../docs/AI_PROVIDER_INTERFACE.md) §4. Il faut le service local, lancé avec Windows (`tools/mi_service.pyw`), et le dossier de livraison dans `control/local.json`.

## Plus tard : un serveur

Décision du propriétaire (2 décembre 2026) : le serveur vient après. Les fichiers ci-dessous n'ont été exécutés ni construits nulle part. Le serveur n'a pas été audité.

```bash
docker build -t market-intelligence-agent:latest -f deploy/Dockerfile .
sudo mkdir -p /srv/mia/data /etc/mia && sudo chown 10001 /srv/mia/data
sudo install -m 600 /dev/null /etc/mia/env          # vide : aucune clé n'est nécessaire
docker run --rm -v /srv/mia/data:/data market-intelligence-agent:latest --no-ai   # essai sans IA
sudo cp deploy/systemd/mia-edition.* /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now mia-edition.timer
```

À savoir avant de s'en servir :
- L'image n'emporte pas `cloud.toml` : l'IA y est éteinte, l'édition sort dégradée. Le mode CLOUD a besoin d'une session Claude, qu'un conteneur n'a pas. Un modèle d'API n'en a pas besoin : le brancher (choix dans `control/ai.json` du dossier de données, clé dans `/etc/mia/env`) et donner `cloud.toml` à `--config`. Jamais essayé sur un serveur.
- Les données (`raw/`, `runs/`, `reports/`, `history/`, `ledger/`, `ai_calls/`) vivent dans `/srv/mia/data` : à sauvegarder.
- `Restart=on-failure` relance une édition en échec toutes les cinq minutes, sans limite écrite. À régler avant la mise en service.
- Les droits sur les données ne changent pas sur un serveur ([docs/DATA_SOURCES.md](../docs/DATA_SOURCES.md)).
- Retour arrière : `sudo systemctl disable --now mia-edition.timer` ; les données ne sont pas touchées.
