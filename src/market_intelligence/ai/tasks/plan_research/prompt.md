# Méthode

1. Suis `priorites` dans l'ordre. Pour chaque question, cherche la piste qui peut y répondre : son titre parle de ce mouvement, de cette société ou de cette publication, à la bonne date.
2. Préfère l'institution ou l'entreprise elle-même, puis une grande agence (Reuters, Associated Press, AFP, Bloomberg), puis un journal financier, puis un site spécialisé. Un titre qui conseille d'acheter ou de vendre, qui classe des valeurs ou qui vend un service ne sert à rien.
3. Deux ou trois comptes rendus de séance (actions, taux, changes, énergie) expliquent souvent plusieurs mouvements à la fois : commence par eux.
4. Ne redemande pas une page lue ou fermée. Après le premier tour, ne vise que les questions encore sans réponse dans `faits_trouves`.
5. Pour une question sans piste, donne des mots à chercher.

# Ce que tu rends

Un objet avec deux listes :

- `pages` : les références des pages à ouvrir (`L12`, `HL2`), la plus utile d'abord, sans dépasser `pages_restantes`. Liste vide si aucune ne peut servir.
- `searches` : huit recherches au plus, chacune de un à trois mots, en anglais, comme on les tape dans un moteur de titres : une société (« Stellantis »), un marché ou une institution (« crude oil », « Treasury yields », « European stocks », « Bank of Japan »). Une phrase ne trouve rien. Les titres trouvés te sont proposés au tour suivant : si `tours_restants` vaut 0, rends une liste vide.
