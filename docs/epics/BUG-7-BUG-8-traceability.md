# BUG-7 / BUG-8 — traçabilité des livrables Data et Machine Learning

Ce document clôture la traçabilité technique des deux Epics Jira historiques :

- **BUG-7 — Data Preprocessing** : *Data cleaning and feature preparation* ;
- **BUG-8 — Machine Learning** : *Model training and evaluation*.

Les Epics sont larges et ne définissent pas de nouvelle interface ou de nouveau seuil de
production. Leur réalisation est répartie dans les labs Sprint 2, les tickets de validation
BUG-19/BUG-24 et le livrable ML BUG-27/BUG-29.

## BUG-7 — préparation des données

La chaîne reproductible est documentée dans [`notebooks/colab-sprint-2/README.md`](../../notebooks/colab-sprint-2/README.md)
avec les notebooks exécutables suivants :

1. `01_telecharger_defectors_v2.ipynb` inventorie la source Defectors v2 (DOI
   `10.5281/zenodo.7708984`) ;
2. `02_auditer_partitions_time.ipynb` contrôle le schéma, les labels et les partitions
   temporelles `train`, `val` et `test` ;
3. `03_preparer_train_validation.ipynb` exporte les jeux préparés d’entraînement et de
   validation ;
4. `04_chargeur_tests_bug24.ipynb` construit et valide le chargeur sans ouvrir le split
   `test`.

Les copies exécutées et les contrôles associés sont versionnés sous
`notebooks/colab-sprint-2/executed/`, notamment `BUG-24_bug_predictor_data.py`,
`BUG-24_test_bug_predictor_data.py` et `bug24_loader_validation.json`.

Le protocole conserve `source` comme seule caractéristique du modèle. Les métadonnées
`repo`, `filepath`, `datetime`, `commit` et `row_id` restent disponibles pour l’audit et
ne sont pas injectées dans le modèle. Les partitions et les recouvrements sont décrits dans
le rapport BUG-19 ; le split `test` reste réservé à l’évaluation finale.

## BUG-8 — entraînement et évaluation

Le pipeline et l’évaluation exploratoire sont documentés dans
[`notebooks/colab-sprint-3/10_experimenter_robustesse_modele.ipynb`](../../notebooks/colab-sprint-3/10_experimenter_robustesse_modele.ipynb).
Le notebook :

- contrôle le schéma et la cible binaire `file_defective` ;
- compare le pipeline de référence et un candidat mots + caractères ;
- rapporte Average Precision, ROC-AUC et les métriques top-k ;
- bloque l’entraînement tant que la revue de protocole BUG-25 n’est pas explicitement
  approuvée ;
- ne lit ni n’utilise le split `test` pour sélectionner un modèle ou un seuil ;
- n’installe aucun candidat expérimental en production.

Le contrat de l’artefact de référence est décrit dans
[`backend/models/model_manifest.json`](../../backend/models/model_manifest.json). Il indique
le dataset, la colonne de caractéristique, la cible, la sémantique des scores et le statut
`reference_only_not_approved_for_production`. L’adaptateur de chargement vérifié dans
[`backend/src/bug_predictor_inference.py`](../../backend/src/bug_predictor_inference.py)
exige une empreinte SHA-256 externe avant toute désérialisation.

L’empreinte de référence documentée est :

```text
5b716291ce0abbc6f2566d6f8ad4d350997bb8e522139285d0d834ec13035f64
```

Elle ne constitue pas une approbation de production. Les scores sont des scores continus
non calibrés d’association historique au niveau fichier, et non des probabilités fiables ni
une preuve de bug actuel ou futur. La compatibilité de l’artefact doit utiliser
scikit-learn 1.6.1.

## Vérifications exécutées

La PR associée à ce document doit passer le workflow CI du dépôt, qui exécute notamment :

```bash
python -m pytest -q backend/tests
python -m ruff check backend
python -m compileall -q app backend core data models pipeline tests
npm ci --prefix frontend
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Les validations précédentes de BUG-27/BUG-29 et BUG-35 restent la preuve fonctionnelle ; ce
commit ajoute uniquement la traçabilité manquante entre ces livrables et les deux Epics.

## Décision de clôture

BUG-7 et BUG-8 peuvent être passés à l’état terminé sur Jira après fusion de la PR de
traçabilité, car leurs livrables techniques sont déjà présents dans `main`. Aucun nouveau
modèle, seuil, jeu de données ou claim de performance n’est introduit par cette PR.
