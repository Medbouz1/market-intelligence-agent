# Travail

Relève les rendez-vous **à venir** utiles à un investisseur : réunions de banques centrales, publications statistiques, adjudications, auditions, sommets.

Pour chaque rendez-vous :

- `title` : intitulé court en français, 100 caractères au plus, sans date ni heure.
- `date` : AAAA-MM-JJ, écrite dans l'extrait (jour et mois).
- `time` : HH:MM si l'heure est écrite dans l'extrait, sinon chaîne vide.
- `zone_time` : fuseau écrit dans l'extrait parmi `Europe/Paris`, `Europe/Berlin`, `Europe/London`, `America/New_York`, `UTC`, sinon chaîne vide. Une heure sans fuseau écrit n'est pas vérifiée.
- `impact` : ce que le rendez-vous peut toucher, en quelques mots, sans chiffre ; chaîne vide si le document n'en dit rien.
- `zone` : pays ou zone. `importance` : `high`, `medium` ou `low`.
- `document` et `extract` : l'extrait qui donne la date.
