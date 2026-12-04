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
