# Bug Predictor API — BUG-30

Cette tranche fournit le contrat Flask, les enveloppes d’erreur, les identifiants de requête, le document OpenAPI et un adaptateur `AnalysisGateway` injectable. Elle ne contient ni traitement asynchrone, ni stockage, ni fichier modèle. En l’absence de ces futurs adaptateurs, les routes d’analyse et de modèle renvoient explicitement `503` plutôt que de prétendre qu’une analyse a été exécutée.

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
- `POST /api/v1/analyses` — contrat JSON `{ "filename": "x.py", "source": "..." }` ou `{ "github_url": "https://..." }`; délégation au gateway, actuellement indisponible hors tests.
- `GET /api/v1/analyses`, `GET /api/v1/analyses/{id}`, `GET /api/v1/analyses/{id}/results`, `DELETE /api/v1/analyses/{id}` — contrat d’état/historique, délégué au gateway des tickets d’intégration ultérieurs.

Chaque réponse JSON porte un identifiant de requête dans le corps et dans `X-Request-ID`. Les erreurs ont la forme `{ "request_id": "…", "error": { "code": "…", "message": "…" } }`. Le code source est traité comme du texte et ne doit jamais être exécuté.

Le contrat complet se trouve dans [`../docs/api/openapi.yaml`](../docs/api/openapi.yaml). Les tests se lancent avec `pytest` depuis le dossier `backend/`.

## Gateway SQLite BUG-30 (opt-in, sans worker)

`SqliteAnalysisGateway(database_path, jobs_dir)` est un adaptateur explicite: il n’est pas construit ni démarré par `create_app`. Pour le brancher, l’application de déploiement doit fournir une instance via `create_app({"ANALYSIS_GATEWAY": gateway})`; sans injection, les routes restent en `503`. `backend/run.py` ne démarre aucun worker. Les tests d’intégration vérifient les routes avec et sans injection.

Pour une soumission `source`/`filename`, le gateway valide le chemin et le texte UTF-8, puis écrit un document JSON versionné contenant les sources sous `JOBS_DIR/<analysis_id>/sources.json` par répertoire temporaire privé et renommage atomique; le texte reste inerte et n’est ni journalisé ni exécuté. `file_count` correspond au nombre de sources validées effectivement stockées (ici un fichier par soumission). L’appelant doit fournir un `jobs_dir` persistant et protégé contre l’accès non autorisé.

Le gateway n’implémente pas le téléchargement GitHub: une soumission GitHub reçoit `501 GITHUB_SOURCE_UNSUPPORTED` avant création d’un job. Il n’existe pas de worker/intégration d’inférence livré ici; les jobs restent donc queued tant qu’un worker séparé n’est pas construit et branché. Le worker futur doit réclamer le job via `claim_next_analysis` (jeton fencing retourné), renouveler périodiquement son lease via `heartbeat_analysis`, et ne publier progression/résultat qu’avec le jeton courant. Lease par défaut: 600 s. La récupération ne remet en file que les jobs `processing` dont le lease explicite est expiré; les lignes `processing` historiques sans lease ne sont volontairement pas réenfilées automatiquement, afin de ne pas dupliquer un traitement vivant.

La migration idempotente vers schéma version 1 ajoute `lease_token`/`lease_expires_at` aux bases non versionnées de la PR et enregistre la version dans `schema_migrations`. Elle est exécutée uniquement lors de la construction explicite de `SqliteAnalysisGateway`; aucune ouverture implicite de DB ne se produit au démarrage Flask.
