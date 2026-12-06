# Bug Predictor — architecture vérifiée

Dernière vérification : 5 décembre 2026. Ce document décrit ce qui existe dans `main`; il ne présente pas la cible projetée comme une capacité livrée.

## Objectif

Bug Predictor vise à classer des fichiers Python selon leur association historique avec des défauts observés dans Defectors. Un score éventuel est un signal de tri pour une revue humaine, non une preuve qu’un bug se trouve dans le fichier. L’historique Git n’est pas analysé par le MVP décrit ici.

## Système actuellement livré

Le frontend React/Vite présente le formulaire et la page de suivi. Le backend Flask expose le contrat HTTP et les réponses d’erreur. La validation traite le code comme du texte inerte et contrôle taille, encodage, chemin et archives selon les modules concernés. `SqliteAnalysisGateway` permet une persistance opt-in lorsque l’application de déploiement lui injecte une instance. Par défaut, `create_app` ne construit aucun gateway, ne charge aucun modèle et ne démarre aucun worker.

Avec le gateway SQLite injecté, une soumission de code Python est validée et stockée puis reste en état `queued`. Les routes de suivi exposent cet état et retournent encore une liste vide. L’implémentation du gateway ne télécharge pas GitHub : la soumission d’une URL retourne `501 GITHUB_SOURCE_UNSUPPORTED`. La lecture et l’analyse d’un snapshot GitHub ne sont donc pas un parcours opérationnel.

L’adaptateur `backend/src/bug_predictor_inference.py` et son garde-fou de hash ne sont pas branchés sur les routes Flask. Aucun `.joblib` n’est livré; le manifeste `backend/models/model_manifest.json` est explicitement de référence uniquement. `/api/v1/model` retourne `503` avec la configuration par défaut. Il n’y a ni prédiction active, ni seuil de production, ni déploiement ou CD.

Le diagramme de séquence de cette implémentation est [`current_state.mmd`](current_state.mmd).

## Contrat des données

La source retenue est [Defectors, Zenodo record 7708984](https://zenodo.org/records/7708984), DOI `10.5281/zenodo.7708984`. L’audit local porte sur la famille temporelle `line_bug_prediction_splits/time`. Dans le schéma Parquet observé, la liste de lignes associées au défaut s’appelle `lines`; l’article la décrit sous `induce_bug`. La cible fichier dérivée pour train/validation est `1` lorsque `lines` est non vide et `0` lorsque la liste est vide, après exclusion de contenus nuls. Cette cible est historique et susceptible de bruit SZZ; elle n’est pas une étiquette de bug présent/futur.

Le split `test` est réservé à une évaluation indépendante ultérieure. Il n’est pas permis de l’utiliser pour ajuster le prétraitement, entraîner, sélectionner le modèle ou fixer le seuil. L’audit BUG-19 signale 98 hashes de contenus exacts et 5 379 paires `(repo, filepath)` partagés entre partitions. Les informations agrégées ne suffisent pas à conclure à une fuite ni à innocenter le split. Voir le [rapport BUG-19](../../notebooks/colab-sprint-2/BUG-19_rapport_audit.md) et le [contrat de données](data_contract.md).

## Parcours actuellement possible

1. L’utilisateur saisit du code Python dans l’interface React; la page limite les octets UTF-8.
2. Le client envoie JSON à `POST /api/v1/analyses`. Les règles d’import Python et ZIP sont testées dans les utilitaires, mais les imports fichier/ZIP ne sont pas reliés à ce formulaire.
3. Sans gateway explicitement injecté, le backend répond `503`.
4. Avec le gateway SQLite injecté, le code validé est sauvegardé comme texte inerte et la réponse est `queued`.
5. Faute de worker, aucun traitement ne suit. La page de résultats indique l’attente; aucun score n’est produit.

Le contrat et les limites par route figurent dans [`../api/openapi.yaml`](../api/openapi.yaml) et [`../../backend/README.md`](../../backend/README.md).

## Sécurité et périmètre

Le code importé ne doit jamais être exécuté. Les validations d’archive rejettent les chemins dangereux, entrées spéciales et tailles excessives sans extraire de fichiers sur le disque. Les URL GitHub subissent des contrôles réseau dans le module d’inférence, mais ces capacités ne signifient pas que le gateway API les prend en charge. Les sources et bases temporaires, les secrets et les poids du modèle ne doivent pas être ajoutés à Git.

## Architecture cible non livrée

Une future version opérationnelle nécessitera une source de données approuvée et une décision de revue BUG-25/BUG-26, une évaluation indépendante une fois le protocole gelé, un modèle avec approvisionnement et SHA-256 approuvés, un worker qui traite les jobs avec leases, l’intégration API–inférence–résultats–UI, puis un environnement d’hébergement avec persistance durable, contrôle d’accès et rollback. Ces étapes restent des tâches distinctes; leur existence n’est pas implicite dans le diagramme de l’état actuel.
