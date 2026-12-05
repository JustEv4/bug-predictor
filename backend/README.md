# Bug Predictor API — BUG-30

Cette tranche fournit le contrat Flask, les enveloppes d’erreur, les identifiants de requête, le document OpenAPI et un adaptateur `AnalysisGateway` injectable. La persistance SQLite de BUG-30 est désormais disponible comme adaptateur opt-in; aucun worker n’est démarré par l’application. En l’absence d’injection explicite du gateway, les routes d’analyse restent en `503`.

## Lancer localement

Depuis `backend/`, créer un environnement puis installer les dépendances de développement et démarrer l’API :

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[test]'
python run.py
```

L’API écoute par défaut sur `127.0.0.1:5000`. Les variables `BUGPREDICTOR_HOST` et `BUGPREDICTOR_PORT` peuvent modifier cette adresse pour le développement. Aucun serveur de production ou CD n’est configuré ici.

## Routes

- `GET /health` — état de l’API et en-tête/corps `request_id`.
- `GET /api/v1/model` — état du modèle; `503` tant qu’aucun fournisseur d’état n’est branché.
- `GET /api/v1/evaluation` — résultats BUG-28 issus du rapport fourni, au statut `provisional_review_required`; les réserves BUG-25/BUG-26 et les recouvrements sont exposés.
- `POST /api/v1/analyses` — contrat JSON `{ "filename": "x.py", "source": "..." }` ou `{ "github_url": "https://..." }`; délégation au gateway, indisponible hors injection explicite.
- `GET /api/v1/analyses`, `GET /api/v1/analyses/{id}`, `GET /api/v1/analyses/{id}/results`, `DELETE /api/v1/analyses/{id}` — contrat d’état/historique, délégué au gateway.

Chaque réponse JSON porte un identifiant de requête dans le corps et dans `X-Request-ID`. Les erreurs ont la forme `{ "request_id": "…", "error": { "code": "…", "message": "…" } }`. Le code source est traité comme du texte et ne doit jamais être exécuté.

Le contrat complet se trouve dans [`../docs/api/openapi.yaml`](../docs/api/openapi.yaml). Les tests se lancent avec `pytest` depuis le dossier `backend/`.

## Gateway SQLite BUG-30 (opt-in, sans worker)

`SqliteAnalysisGateway(database_path, jobs_dir)` est un adaptateur explicite : il n’est pas construit ni démarré par `create_app`. Pour le brancher, l’application de déploiement doit fournir une instance via `create_app({"ANALYSIS_GATEWAY": gateway})`; sans injection, les routes restent en `503`. `backend/run.py` ne démarre aucun worker. Les tests d’intégration vérifient les routes avec et sans injection.

Pour une soumission `source`/`filename`, le gateway valide le chemin et le texte UTF-8, puis écrit un document JSON versionné contenant les sources sous `JOBS_DIR/<analysis_id>/sources.json` par répertoire temporaire privé et renommage atomique; le texte reste inerte et n’est ni journalisé ni exécuté. `file_count` correspond au nombre de sources validées effectivement stockées (ici un fichier par soumission). L’appelant doit fournir un `jobs_dir` persistant et protégé contre l’accès non autorisé.

Le gateway n’implémente pas le téléchargement GitHub : une soumission GitHub reçoit `501 GITHUB_SOURCE_UNSUPPORTED` avant création d’un job. Il n’existe pas de worker/intégration d’inférence livré ici; les jobs restent donc queued tant qu’un worker séparé n’est pas construit et branché. Le worker futur doit réclamer le job via `claim_next_analysis` (jeton fencing retourné), renouveler périodiquement son lease via `heartbeat_analysis`, et ne publier progression/résultat qu’avec le jeton courant. Lease par défaut : 600 s. La récupération ne remet en file que les jobs `processing` dont le lease explicite est expiré; les lignes `processing` historiques sans lease ne sont volontairement pas réenfilées automatiquement afin d’éviter de dupliquer un traitement potentiellement vivant. À l’initialisation du gateway, les répertoires de jobs sans ligne SQLite sont supprimés lorsqu’ils sont plus anciens que le délai de grâce d’une heure; cela récupère les fichiers laissés par un arrêt brutal après le renommage atomique, tout en laissant le temps à une soumission concurrente de finaliser sa transaction.

La migration idempotente vers le schéma version 1 ajoute `lease_token`/`lease_expires_at` aux bases non versionnées et enregistre la version dans `schema_migrations`. Elle s’exécute uniquement lors de la construction explicite de `SqliteAnalysisGateway`; aucune ouverture implicite de DB ne se produit au démarrage Flask.

## BUG-27 : comparaison exploratoire et statut du modèle

`notebooks/colab-sprint-3/10_experimenter_robustesse_modele.ipynb` est une expérience exploratoire, non exécutée et sans revendication de gain. Elle utilise uniquement `train` et `validation`; le split `test` reste réservé à une évaluation indépendante unique après gel du protocole, du modèle et de tout éventuel seuil. `REVIEW_APPROVED` reste `False` par défaut et l’entraînement ainsi que le chargement du pipeline courant restent bloqués tant qu’une décision BUG-25 datée et justifiée n’a pas été consignée. Le chargement exige en outre `BUGPREDICTOR_MODEL_SHA256` depuis une source approuvée distincte du manifeste et de l’artefact; le hash et la désérialisation utilisent les mêmes octets. Le suivi disponible comporte une contradiction entre `HOLD_REVIEW_REQUIRED` (BUG-25) et une revue déclarée approuvée (BUG-26), ainsi que 98 contenus identiques et 5 379 couples `(repo, filepath)` à réconcilier. Ces recouvrements ne prouvent à eux seuls ni une fuite ni la validité du split. Le protocole reste en attente et aucune métrique finale n’est publiée. Le manifeste du modèle ne publie aucun seuil ou classe de risque de production.

Le chemin du notebook est dérivé de `BUGPREDICTOR_DATA_ROOT`. Dans Colab, il utilise par défaut le dossier Drive historique; en environnement local, définissez cette variable sur le dossier de données approuvé. Aucun jeu de données ou artefact binaire n’est inclus par ce ticket.

Le fichier `backend/models/model_manifest.json` contient des métadonnées de référence et un hash descriptif, mais **n’est pas** une ancre de confiance. Aucun fichier `.joblib` n’est suivi dans Git. L’adaptateur `backend/src/bug_predictor_inference.py` n’est pas branché à l’API Flask; son chargement reste désactivé tant que les opérateurs n’ont pas fourni `BUGPREDICTOR_MODEL_SHA256` depuis une source d’approvisionnement distincte et approuvée. L’intégration runtime et l’approvisionnement approuvé restent un suivi distinct (BUG-38). `BUGPREDICTOR_MODEL_PATH` et `BUGPREDICTOR_MODEL_MANIFEST` permettent de configurer les chemins runtime. Le SHA-256 calculé sur le fichier doit correspondre à la fois à l’ancre externe et au manifeste avant l’appel à `joblib.load`; ne chargez jamais un artefact non vérifié, car joblib/pickle peut exécuter du code.

Les imports ZIP sont bornés à 50 Mo compressés, 100 Mo cumulés décompressés, 5 000 entrées, 500 fichiers Python et 2 Mo par source; les chemins dangereux, liens symboliques et ratios excessifs sont rejetés sans extraction, et le modèle n’est chargé qu’une fois par archive. Les snapshots GitHub n’acceptent que HTTPS sur `github.com` ou `codeload.github.com`; chaque redirection est validée avant la requête suivante, et la connexion TLS épingle une adresse IP publiquement routable vérifiée tout en conservant le nom d’hôte pour SNI/certificat. Les lectures locales `.py` sont plafonnées avant allocation.

Les tests du module d’inférence se lancent avec `python -m pytest tests/test_bug27_inference.py` depuis `backend/`. Ils couvrent l’ordre des contrôles SHA-256 avant désérialisation, l’absence de seuil de production, les limites ZIP, le chargement unique du modèle, les lectures bornées, le pinning DNS/TLS, la validation des redirections et les garde-fous du notebook. Ils utilisent un modèle factice et aucune donnée de production ou requête réseau réelle.

Cette documentation ne configure ni approvisionnement réel du modèle, ni déploiement, ni staging, ni CD. Le passage en production demeure un travail distinct avec revue d’artefact, approbation indépendante, choix d’hébergement et stratégie de rollback.
