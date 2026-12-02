# Déploiement

Trois fichiers, aucun secret : `Dockerfile`, `systemd/mia-edition.service`, `systemd/mia-edition.timer`. Statut : **écrits, non exécutés** (aucun Docker sur le poste de développement, serveur non audité).

```bash
docker build -t market-intelligence-agent:latest -f deploy/Dockerfile .
sudo mkdir -p /srv/mia/data /etc/mia && sudo chown 10001 /srv/mia/data
sudo install -m 600 /dev/null /etc/mia/env          # y écrire la clé d'API, si l'IA est activée
docker run --rm -v /srv/mia/data:/data market-intelligence-agent:latest --no-ai   # essai sans IA
sudo cp deploy/systemd/mia-edition.* /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now mia-edition.timer
```

- Une édition déjà terminée n'est pas refaite ; une édition interrompue reprend ; une édition en échec est retentée.
- Les données (`raw/`, `runs/`, `reports/`, `history/`, `ledger/`, `ai_calls/`) vivent dans `/srv/mia/data` : à sauvegarder.
- Retour arrière : `sudo systemctl disable --now mia-edition.timer` ; les données ne sont pas touchées.
