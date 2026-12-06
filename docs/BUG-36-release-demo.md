# BUG-36 — Guide d’installation, état de livraison et démonstration

Dernière vérification du dépôt : 5 décembre 2026.

## État réel de la livraison

Le dépôt contient un frontend React/Vite, une API Flask, une validation sécurisée des sources Python, un adaptateur SQLite opt-in et un adaptateur d’inférence qui reste désactivé tant qu’un artefact approuvé n’est pas fourni. L’application Flask ne démarre ni worker, ni modèle; le gateway n’est disponible que lorsqu’une instance lui est injectée. Sans cette injection, les routes d’analyse renvoient `503`. Avec SQLite, une entrée Python validée est stockée et passe à `queued`, mais aucun composant ne la traite. Les résultats restent donc en attente et aucune prédiction de bout en bout n’est livrée.

La page d’entrée accepte du code Python collé et une URL de dépôt GitHub public. Le chemin actuellement documenté dans OpenAPI est du JSON `filename` + `source` ou `github_url`, pas un import de fichier `.py` ou de ZIP via la route HTTP. La validation d’import ZIP existe dans les modules utilitaires; elle n’est pas reliée au formulaire/API principal. Le gateway SQLite renvoie `501 GITHUB_SOURCE_UNSUPPORTED`. Un dépôt privé et son historique Git ne font pas partie du MVP.

Le score expérimental visible dans le code n’est pas une probabilité calibrée et ne permet pas d’affirmer qu’un fichier contient un bug. Aucun modèle de production, seuil validé ou résultat d’évaluation indépendante n’est livré. Le statut `provisional_review_required` de `/api/v1/evaluation` décrit des valeurs rapportées ailleurs; l’API ne les recalcule pas et elles ne doivent pas être présentées comme une performance vérifiée. Le split `test` reste réservé : il ne doit servir ni à l’entraînement, ni au réglage, ni au choix du modèle ou du seuil.

## Prérequis et lancement local

Le backend demande Python 3.11 ou ultérieur; la CI est configurée avec Python 3.11. Le frontend déclare Node.js `^20.19.0` ou `>=22.12.0`. Les commandes suivantes démarrent les interfaces de développement et permettent un contrôle de santé. Elles ne configurent pas de worker ni de service d’analyse.

Dans un terminal :

```bash
cd backend
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python run.py
```

Dans un second terminal :

```bash
cd frontend
npm ci
npm run dev
```

Vite sert l’interface de développement et relaie `/api` et `/health` vers `http://127.0.0.1:5000`. L’API répond normalement à `GET http://127.0.0.1:5000/health`. En revanche, `GET /api/v1/model` renvoie `503` tant qu’aucun fournisseur de statut n’est injecté, et une soumission d’analyse renvoie `503` avec la configuration par défaut. Ce comportement signale une capacité non configurée; ne pas l’interpréter comme une prédiction échouée après traitement.

Pour exécuter les tests du dépôt :

```bash
# Depuis la racine
python -m pip install -e './backend[test]'
python -m pytest -q backend/tests
python -m ruff check backend
npm ci --prefix frontend
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Les tests emploient des fixtures et doubles déterministes. Les routes utilisent SQLite dans `tmp_path`; aucune donnée privée ni poids du modèle n’est nécessaire. Le test d’intégration API/UI vérifie l’état `queued` et s’arrête à cette limite, car le worker n’existe pas.

## Données et provenance

Le projet conserve la source demandée, [Defectors — Zenodo record 7708984](https://zenodo.org/records/7708984), DOI [10.5281/zenodo.7708984](https://doi.org/10.5281/zenodo.7708984). La fiche Zenodo consultée indique une date de publication du 26 janvier 2023, une licence de compilation `CC BY 4.0` et une archive `defectors.zip` de 2 223 303 371 octets avec le MD5 publié `7d6bab4dd3f12ecd76b8d8a8bc785b13`. Elle liste aussi `bug_inducing_commits.zip`, `filtered_bug_inducing_commits.yaml` et `repo_links.yaml`. Vérifier les conditions des dépôts d’origine avant de redistribuer du code source extrait; la licence Zenodo ne remplace pas automatiquement les licences de chaque projet.

L’audit BUG-19 porte uniquement sur les fichiers du split temporel `line_bug_prediction_splits/time/{train,val,test}.parquet.gzip` présents dans l’archive. Le schéma observé comprend `datetime`, `commit`, `repo`, `filepath`, `content`, `methods`, `lines` et l’index sérialisé `__index_level_0__`. L’article utilise le nom `induce_bug` pour la liste des numéros de lignes fautives, alors que les Parquet audités utilisent le nom `lines`. Pour les lignes dont `content` est disponible, la préparation train/validation a construit la cible fichier `file_defective = 1` lorsque `lines` n’est pas vide, sinon `0`. Cette annotation est un indicateur historique dérivé de commits et peut être bruitée; elle ne prouve pas qu’un bug est présent ou futur.

L’audit du 25 novembre 2026 rapporte 98 hashes de contenu exacts partagés entre partitions et 5 379 paires `(repo, filepath)` partagées. Ces agrégats ne prouvent ni une fuite ni l’absence de fuite. Les groupes et leur chronologie n’ont pas été réconciliés. Le test a été consulté uniquement pour cet audit, pas pour produire une métrique de modèle. Le rapport BUG-19 et ses limites sont dans [`notebooks/colab-sprint-2/BUG-19_rapport_audit.md`](../notebooks/colab-sprint-2/BUG-19_rapport_audit.md). L’archive complète et les modèles binaires ne sont pas committés.

## Parcours de démonstration honnête

Une démonstration reproductible à ce stade montre l’écran React, son contrôle de taille UTF-8, la soumission simulée par les tests, les erreurs d’API et l’état `queued` renvoyé par SQLite lorsqu’un gateway est injecté. On peut aussi montrer `GET /health`, puis constater les réponses `503`/`501` qui documentent les capacités absentes.

Ne pas montrer un classement comme sortie actuelle du service, ne pas inventer de capture d’écran ou de résultats et ne pas présenter l’exécution des tests comme une validation du worker. Une vraie démonstration de classement nécessitera d’abord une approbation des données et du modèle, l’approvisionnement vérifié de l’artefact, l’intégration du worker et un essai de bout en bout sur des fixtures.

## Travaux restant avant une livraison fonctionnelle

Le projet nécessite encore une décision documentée de revue/réconciliation BUG-25/BUG-26, puis un modèle approuvé sans utiliser le split test pour le choix du modèle ou du seuil. Il faut ensuite intégrer l’inférence au service, implémenter et exploiter le worker, faire passer des résultats jusqu’à l’interface, et mener l’évaluation indépendante selon un protocole gelé. Le choix d’hébergement, la persistance durable, le déploiement et le rollback restent aussi à décider; le workflow GitHub présent ne fait que la CI et ne déploie pas.

## Références

- [1] [Fiche officielle Defectors sur Zenodo](https://zenodo.org/records/7708984)
- [2] [Article Defectors, version HTML arXiv](https://arxiv.org/html/2303.04738v4)
- [3] [Rapport d’audit BUG-19 dans le dépôt](../notebooks/colab-sprint-2/BUG-19_rapport_audit.md)
- [4] [Guide backend et limites d’intégration](../backend/README.md)
- [5] [Contrat OpenAPI du dépôt](./api/openapi.yaml)
