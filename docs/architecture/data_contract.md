# Bug Predictor — contrat des données vérifié

Dernière vérification documentaire : 5 décembre 2026. Ce document distingue les champs décrits dans l’article de ceux observés dans les fichiers Parquet effectivement audités.

## Source et périmètre examiné

**Dataset :** Defectors, [Zenodo record 7708984](https://zenodo.org/records/7708984), DOI `10.5281/zenodo.7708984`.

La fiche Zenodo consultée donne la date de publication 2023-01-26, indique `CC BY 4.0` pour le record et publie le MD5 `7d6bab4dd3f12ecd76b8d8a8bc785b13` pour `defectors.zip` (2 223 303 371 octets). Le record contient également les archives et YAML de commits induisant des bugs et les liens de dépôts. Vérifier les licences amont des projets avant redistribution de code source; la licence du record ne tranche pas automatiquement les licences des dépôts d’origine.

Le rapport BUG-19 examine uniquement `line_bug_prediction_splits/time/{train,val,test}.parquet.gzip`. Il n’a pas audité toutes les familles ni toutes les archives du record. Les sorties viennent des notebooks Colab remis le 25 novembre 2026; l’extraction exhaustive et la chaîne de labellisation n’ont pas été rejouées dans ce dépôt.

## Schéma observé dans la famille temporelle

| Champ | Type observé | Usage dans l’audit |
|---|---|---|
| `datetime` | timestamp UTC, microsecondes | Métadonnée temporelle |
| `commit` | chaîne | Traçage / regroupement, pas caractéristique |
| `repo` | chaîne | Traçage / regroupement, pas caractéristique |
| `filepath` | chaîne | Identifiant de fichier, pas caractéristique |
| `content` | binaire | Contenu décodé en UTF-8 avec remplacement des octets invalides |
| `methods` | liste de chaînes | Méthodes associées à l’observation |
| `lines` | liste d’entiers `int64` | Lignes annotées comme associées au défaut dans les Parquet audités |
| `__index_level_0__` | entier `int64` | Index sérialisé |

L’article Defectors appelle la liste de numéros de lignes `induce_bug`; le schéma observé des trois Parquet la nomme `lines`. Ne pas supposer qu’un champ littéral `induce_bug` est présent dans ces fichiers.

## Cible dérivée employée pour les exports train/validation

Dans le notebook 03 fourni, pour les observations dont `content` est disponible, `file_defective = 1` si `lines` n’est pas vide et `0` si `lines` est vide. Les contenus nuls sont écartés. Cette cible binaire est dérivée d’annotations historiques de lignes; les auteurs de Defectors utilisent une chaîne d’identification de commits induisant des bugs (notamment de type SZZ) avec filtres. L’audit BUG-19 n’a pas rejoué cette chaîne pour chaque commit. Les labels peuvent donc être bruités et ne signifient pas qu’un bug est actuellement présent dans le fichier.

Les exports consignés sont train préparé : 182 680 contenus non nuls; validation préparée : 9 768 contenus non nuls. Le notebook 03 n’a pas exporté le split test. Ces comptes sont des sorties du rapport d’audit fourni, et non une nouvelle exécution du notebook dans ce dépôt.

## Règles d’évaluation et limites observées

Les métadonnées `repo`, `commit`, `filepath` et `datetime` sont conservées pour traçage et découpage, non comme caractéristiques utilisées par la préparation rapportée. Le prétraitement ou le modèle ne doit pas être choisi avec le test. Le test demeure verrouillé jusqu’à ce que le protocole, le modèle et un éventuel seuil soient gelés et qu’une évaluation indépendante soit organisée.

Le rapport BUG-19 observe 98 hashes de contenu exacts partagés entre partitions et 5 379 paires uniques `(repo, filepath)` présentes dans plusieurs partitions. Les couples dépôt-chemin peuvent correspondre à des versions successives dans un split temporel. Le rapport agrégé ne fournit pas les labels/commits/dates nécessaires pour conclure si les recouvrements exacts affectent l’évaluation. BUG-25/BUG-26 contiennent par ailleurs des états de revue incompatibles, qui doivent être réconciliés avant les revendications de performance.

En conséquence, il n’existe pas encore de performance finale approuvée. Ne publiez aucun chiffre comme mesure indépendante et ne qualifiez pas le split de propre ou contaminé sur la seule base des agrégats disponibles.

## Entrées de prédiction prévues et capacité effective

L’interface et le contrat API visent des sources Python. La route d’analyse accepte un objet JSON `{ "filename": "x.py", "source": "..." }`; le contrat initial définit aussi une forme `github_url`, mais le gateway SQLite retourne actuellement `501 GITHUB_SOURCE_UNSUPPORTED`. Aucun upload ZIP via l’API n’est livré. Quel que soit le format, le code est du texte inerte et ne doit pas être exécuté.

L’adaptateur d’inférence n’est pas connecté à Flask et aucun artefact `.joblib` approuvé n’est livré. La sortie au niveau fichier (score expérimental) reste une cible de conception; le score ne doit pas être appelé probabilité calibrée. Il ne faut pas exposer classe/threshold de production avant validation indépendante.

## Références du projet

- [Rapport BUG-19 — qualité et recouvrements](../../notebooks/colab-sprint-2/BUG-19_rapport_audit.md)
- [Article Defectors — schéma, construction et limites](https://arxiv.org/html/2303.04738v4)
- [Zenodo — fichiers, licence déclarée et checksums](https://zenodo.org/records/7708984)
- [Guide d’état de livraison BUG-36](../BUG-36-release-demo.md)
