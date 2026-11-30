# Roadmap — méthode web Market Intelligence

## v0.1 — socle de recherche reproductible
- [x] Registre des sources publiques et règles de provenance
- [x] Prompt opérationnel français
- [x] Méthode de recherche web étape par étape
- [x] Journal de recherche et snapshot vierges générés par Python standard library
- [x] Validation déterministe du snapshot
- [x] Génération PDF A4 et JSON
- [x] Tests automatiques

## Priorités suivantes — sans changer de méthode
- [ ] Renforcer les tests du snapshot réel et des cas de données indisponibles
- [ ] Améliorer la lisibilité du PDF et les notes de source sans changer le périmètre de recherche
- [ ] Ajouter un contrôle automatique de cohérence entre les valeurs du snapshot et les tableaux du PDF
- [ ] Conserver un historique daté des éditions publiées, sans données privées
- [ ] Vérifier les liens et les calendriers des sources publiques à intervalles réguliers

## Hors périmètre explicite
- Collecteurs API FRED, SEC, Reuters ou autres
- Clés API, nouveaux comptes, abonnements ou connecteurs
- Scraping ou contournement de paywalls
- Connexion IBKR ou à un autre courtier
- Passation d'ordres ou exécution automatique
- Remplacement de la recherche web directe par une nouvelle méthode de collecte

Toute évolution doit préserver la méthode décrite dans [docs/METHODE_WEB_DU_VENDREDI.md](docs/METHODE_WEB_DU_VENDREDI.md). Aucun nouveau service externe ou accès financier ne doit être ajouté implicitement.
