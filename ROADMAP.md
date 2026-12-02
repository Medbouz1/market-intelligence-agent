# Feuille de route

Vue courte. Le détail par phase, les décisions ouvertes et les blocages sont dans [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md). L'historique des versions est dans [CHANGELOG.md](CHANGELOG.md).

## Fait

- [x] 0.1 : méthode de recherche, registre des sources, snapshot validé, PDF et JSON
- [x] 0.2 : page 1 visuelle, version texte, « un chiffre, une seule place »
- [x] 0.3 : provenance, surprises, lecture entre classes d'actifs, trois trajectoires par risque, historique local, registre des anticipations
- [x] Collecte : sources officielles et Yahoo Finance, documents archivés, extraits contrôlés
- [x] 0.4 et 0.5 : édition automatique, édition dégradée, catégories décidées par le code
- [x] 0.6 : moteur quantitatif (courbes, rotation, largeur, volatilité, corrélations) et mise en page finale
- [x] Couche IA : session Claude par fichiers, contrôle de preuve, sans clé ni coût d'API
- [x] Une seule commande en neuf étapes, reprenable
- [x] Une première édition complète en mode CLOUD (2 décembre 2026)

## Ensuite

- [ ] Dix éditions consécutives sans intervention
- [x] Résolution des anticipations échues dans l'édition automatique
- [x] Hypothèses de marché évaluées sur les cours en séance
- [ ] Alertes et notification d'échec
- [ ] Intégration continue : démonstrations 0.3 à 0.6, commandes d'historique et d'évaluation, contrôle de la documentation
- [ ] Configuration `[run]`, version du code, commande de conservation

## Plus tard

- [ ] Mode HYBRIDE (modèles locaux pour l'extraction)
- [ ] Serveur : image, minuterie, sauvegardes, base de données
- [ ] QUORUM / AlphaLab
- [ ] Licence de données de marché, avant toute publication commerciale
- [ ] Données sans source autorisée aujourd'hui : écarts de crédit, OAT et BTP, VSTOXX, MOVE, CDS

## Hors périmètre

- Sources payantes : abonnement, clé ou palier payant, licence à acheter (seule dépense acceptée : IBKR, dont l'accès reste interdit sans nouvelle autorisation)
- Contournement de paywall ; extraction automatique de sites qui l'interdisent (stoxx.com, nasdaq.com, live.euronext.com, cmegroup.com)
- Connexion à IBKR ou à un autre courtier ; passage d'ordres
- Recommandation d'achat ou de vente dans la newsletter
- Publication, dans ce dépôt, d'éditions réelles, de données de marché, d'historique de prix ou du registre des anticipations

La méthode éditoriale reste celle de [docs/METHODE_WEB_DU_VENDREDI.md](docs/METHODE_WEB_DU_VENDREDI.md). L'analyse d'actions (`equity_research/`) suit sa propre méthode écrite.
