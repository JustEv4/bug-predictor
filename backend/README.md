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

L’API écoute par défaut sur `127.0.0.1:5000`. Les variables `BUGPREDICTOR_HOST` et `BUGPREDICTOR_PORT` peuvent modifier cette adresse pour le développement. Par défaut, les routes d’analyse restent indisponibles (`503`). Pour une démonstration locale avec persistance, activez explicitement le gateway SQLite et démarrez un second processus worker depuis `backend/` :

```bash
export BUGPREDICTOR_ENABLE_SQLITE_GATEWAY=1
export BUGPREDICTOR_DATABASE="$PWD/instance/bugpredictor.sqlite3"
export BUGPREDICTOR_JOBS_DIR="$PWD/instance/jobs"
python run.py
```

Dans un second terminal, depuis le même dossier `backend/`, exportez les mêmes variables puis lancez `python -m app.worker`. Le worker échoue explicitement tant qu’un modèle approuvé et vérifié n’est pas fourni; cette configuration ne constitue pas un déploiement de production. Aucun serveur de production ou CD n’est configuré ici.

## Routes

- `GET /health` — état de l’API et en-tête/corps `request_id`.
- `GET /api/v1/model` — état du modèle; `503` tant qu’aucun fournisseur d’état n’est branché.
- `GET /api/v1/evaluation` — résultats BUG-28 issus du rapport fourni, au statut `provisional_review_required`; les réserves BUG-25/BUG-26 et les recouvrements sont exposés.
- `POST /api/v1/analyses` — contrat JSON `{ "filename": "x.py", "source": "..." }` ou `{ "github_url": "https://..." }`; délégation au gateway, indisponible hors injection explicite.
- `GET /api/v1/analyses`, `GET /api/v1/analyses/{id}`, `GET /api/v1/analyses/{id}/results`, `DELETE /api/v1/analyses/{id}` — contrat d’état/historique, délégué au gateway.

Chaque réponse JSON porte un identifiant de requête dans le corps et dans `X-Request-ID`. Les erreurs ont la forme `{ "request_id": "…", "error": { "code": "…", "message": "…" } }`. Le code source est traité comme du texte et ne doit jamais être exécuté.

Le contrat complet se trouve dans [`../docs/api/openapi.yaml`](../docs/api/openapi.yaml). Les tests se lancent avec `pytest` depuis le dossier `backend/`.

## Gateway SQLite et worker asynchrone

`SqliteAnalysisGateway(database_path, jobs_dir)` est un adaptateur explicite : il n’est pas construit ou démarré par `create_app` par défaut. Pour le développement local, `BUGPREDICTOR_ENABLE_SQLITE_GATEWAY=1` active l’injection via `backend/run.py`; autrement l’application de déploiement doit fournir une instance via `create_app({"ANALYSIS_GATEWAY": gateway})`. L’API et le worker sont deux processus séparés : `python -m app.worker` lance le worker depuis `backend/`. Il ne démarre pas automatiquement avec Flask; les deux processus doivent utiliser les mêmes chemins de DB et de jobs.

Pour une soumission `source`/`filename`, le gateway valide le chemin et le texte UTF-8. Pour `github_url`, il appelle l’importeur public existant : URL canonique HTTPS `github.com/owner/repo`, téléchargement borné avec pinning TLS et validation de chaque redirection, puis extraction en mémoire des seuls fichiers Python admissibles; aucun token n’est requis. Dans les deux cas, il écrit les sources normalisées dans un document JSON versionné sous `JOBS_DIR/<analysis_id>/sources.json` par répertoire temporaire privé et renommage atomique; le texte reste inerte et n’est ni journalisé ni exécuté. `file_count` correspond au nombre de sources Python validées stockées. L’appelant doit fournir un `jobs_dir` persistant et protégé contre l’accès non autorisé.

Le worker réclame un seul job à la fois avec `claim_next_analysis`, renouvelle son lease et publie progression/résultats uniquement avec le jeton fencing courant. Lease par défaut : 600 s. Les sources sont relues comme JSON et revalidées; elles sont uniquement traitées comme texte, jamais exécutées. Les résultats ne sont publiés qu’après le scoring complet. Les erreurs renvoyées restent génériques et ne contiennent pas les détails internes. La récupération remet en file uniquement les jobs `processing` dont le lease explicite est expiré; les lignes historiques sans lease ne sont pas réenfilées automatiquement. À l’initialisation du gateway, les répertoires de jobs sans ligne SQLite sont supprimés après un délai de grâce d’une heure.

Le worker appelle l’adaptateur d’inférence qui exige `BUGPREDICTOR_MODEL_SHA256`, un manifeste concordant et un artefact externe approuvé. Aucun modèle n’est inclus dans le dépôt; si le modèle n’est pas disponible ou vérifiable, le job échoue explicitement (`MODEL_UNAVAILABLE`) et aucun score n’est publié. Les tests du worker injectent un scorer déterministe et ne chargent ni modèle réel ni code soumis. Définissez `BUGPREDICTOR_DATABASE` et `BUGPREDICTOR_JOBS_DIR` pour faire correspondre les chemins du processus API et du worker; `BUGPREDICTOR_WORKER_POLL_SECONDS` règle l’intervalle de veille.

La migration idempotente vers le schéma version 1 ajoute `lease_token`/`lease_expires_at` aux bases non versionnées et enregistre la version dans `schema_migrations`. Elle s’exécute à la construction explicite de `SqliteAnalysisGateway` ou au démarrage du worker; aucune ouverture implicite de DB ne se produit au démarrage Flask.

## BUG-27 : comparaison exploratoire et statut du modèle

`notebooks/colab-sprint-3/10_experimenter_robustesse_modele.ipynb` est une expérience exploratoire, non exécutée et sans revendication de gain. Elle utilise uniquement `train` et `validation`; le split `test` reste réservé à une évaluation indépendante unique après gel du protocole, du modèle et de tout éventuel seuil. `REVIEW_APPROVED` reste `False` par défaut et l’entraînement ainsi que le chargement du pipeline courant restent bloqués tant qu’une décision BUG-25 datée et justifiée n’a pas été consignée. Le chargement exige en outre `BUGPREDICTOR_MODEL_SHA256` depuis une source approuvée distincte du manifeste et de l’artefact; le hash et la désérialisation utilisent les mêmes octets. Le suivi disponible comporte une contradiction entre `HOLD_REVIEW_REQUIRED` (BUG-25) et une revue déclarée approuvée (BUG-26), ainsi que 98 contenus identiques et 5 379 couples `(repo, filepath)` à réconcilier. Ces recouvrements ne prouvent à eux seuls ni une fuite ni la validité du split. Le protocole reste en attente et aucune métrique finale n’est publiée. Le manifeste du modèle ne publie aucun seuil ou classe de risque de production.

Le chemin du notebook est dérivé de `BUGPREDICTOR_DATA_ROOT`. Dans Colab, il utilise par défaut le dossier Drive historique; en environnement local, définissez cette variable sur le dossier de données approuvé. Aucun jeu de données ou artefact binaire n’est inclus par ce ticket.

Le fichier `backend/models/model_manifest.json` contient des métadonnées de référence et un hash descriptif, mais **n’est pas** une ancre de confiance. Aucun fichier `.joblib` n’est suivi dans Git. L’adaptateur `backend/src/bug_predictor_inference.py` n’est pas branché à l’API Flask; son chargement reste désactivé tant que les opérateurs n’ont pas fourni `BUGPREDICTOR_MODEL_SHA256` depuis une source d’approvisionnement distincte et approuvée. L’intégration runtime et l’approvisionnement approuvé restent un suivi distinct (BUG-38). `BUGPREDICTOR_MODEL_PATH` et `BUGPREDICTOR_MODEL_MANIFEST` permettent de configurer les chemins runtime. Le SHA-256 calculé sur le fichier doit correspondre à la fois à l’ancre externe et au manifeste avant l’appel à `joblib.load`; ne chargez jamais un artefact non vérifié, car joblib/pickle peut exécuter du code.

Les imports ZIP sont bornés à 50 Mo compressés, 100 Mo cumulés décompressés, 5 000 entrées, 500 fichiers Python et 2 Mo par source; les chemins dangereux, liens symboliques et ratios excessifs sont rejetés sans extraction, et le modèle n’est chargé qu’une fois par archive. Les snapshots GitHub n’acceptent que HTTPS sur `github.com` ou `codeload.github.com`; chaque redirection est validée avant la requête suivante, et la connexion TLS épingle une adresse IP publiquement routable vérifiée tout en conservant le nom d’hôte pour SNI/certificat. Les lectures locales `.py` sont plafonnées avant allocation.

Les tests du module d’inférence se lancent avec `python -m pytest tests/test_bug27_inference.py` depuis `backend/`. Ils couvrent l’ordre des contrôles SHA-256 avant désérialisation, l’absence de seuil de production, les limites ZIP, le chargement unique du modèle, les lectures bornées, le pinning DNS/TLS, la validation des redirections et les garde-fous du notebook. Ils utilisent un modèle factice et aucune donnée de production ou requête réseau réelle. Les tests du worker : `python -m pytest tests/test_worker.py`.

Cette documentation ne configure ni approvisionnement réel du modèle, ni déploiement, ni staging, ni CD. Le passage en production demeure un travail distinct avec revue d’artefact, approbation indépendante, choix d’hébergement et stratégie de rollback.

## Déploiement Heroku du web dyno

Le dépôt contient un `Procfile` à la racine et un `requirements.txt` de production pour
Heroku. Le processus web lance `gunicorn` depuis `backend/` et expose `run:app` sur le
port fourni par `$PORT`. Configurez au minimum :

```text
BUGPREDICTOR_CORS_ORIGINS=https://<frontend-vercel>.vercel.app
```

La variable accepte une liste d’origines séparées par des virgules; aucune origine n’est
autorisée par défaut. Le frontend Vercel doit utiliser la même URL publique Heroku dans
`VITE_API_BASE_URL`.

Le déploiement web est volontairement sans état : le dyno Heroku ne doit pas être utilisé
pour conserver SQLite, les fichiers de jobs ou un artefact `.joblib`. Sans injection
explicite d’un gateway, les routes d’analyse répondent honnêtement `503`; sans worker et
modèle approvisionné séparément, aucune prédiction n’est produite. Pour une analyse
persistante, prévoir une base PostgreSQL, un stockage durable des jobs, un worker séparé et
un artefact ML vérifié avant d’activer ces composants.

### Limites et sécurité des imports (BUG-31 / BUG-35)

Les entrées sont traitées comme du texte inerte : aucun code Python importé n’est exécuté et les sources ne doivent jamais être écrites dans les journaux. Les limites par défaut de `ImportLimits` sont : 2 000 000 octets par fichier `.py`, 100 000 000 octets cumulés pour les fichiers Python, 500 fichiers Python par soumission, chemins relatifs de 240 caractères au maximum, et 50 000 000 octets pour l’archive ZIP compressée. Une archive est aussi limitée à 5 000 entrées, 100 000 000 octets décompressés au total, 2 000 000 octets par source et un ratio de compression maximal de 200. L’API Flask limite le corps HTTP à 51 000 000 octets; une soumission JSON individuelle de code est limitée à 2 000 000 octets. Les ZIP sont inspectés en mémoire, sans extraction sur le système de fichiers; les chemins de traversal/absolus, doublons ambigus, liens symboliques, fichiers spéciaux, archives chiffrées, fichiers hors limites et archives invalides sont rejetés.

L’import GitHub n’accepte que des URL canoniques HTTPS de dépôts publics `github.com/owner/repo`; aucun jeton n’est demandé. Chaque destination et redirection est revérifiée contre les hôtes autorisés (`api.github.com`, `codeload.github.com` et `codeload.githubusercontent.com`) et les adresses DNS non publiques sont refusées. La connexion TLS utilise une adresse publique épinglée tout en vérifiant le nom d’hôte/certificat. Les redirections sont limitées à 3, les métadonnées à 1 000 000 octets et l’archive téléchargée à 50 000 000 octets. Le délai de connexion est de 5 secondes et le délai d’attente de lecture réseau est de 20 secondes par lecture. Les erreurs d’entrée sont rendues sous forme de réponses contrôlées; une exception inattendue renvoie uniquement `INTERNAL_ERROR` et un message générique au client, tandis que les détails techniques restent côté serveur. Les réponses d’erreur d’import n’incluent pas le contenu source.

Les tests de validation/API couvrent les entrées vides, UTF-8 invalide, plafonds de taille, ZIP malformés et limites anti-bombe, chemins dangereux, liens symboliques/fichiers spéciaux, chiffrement, SSRF/DNS/réseaux privés, pinning TLS, hôtes et redirections GitHub non autorisés, taille des réponses distantes, erreurs contrôlées et non-divulgation d’exceptions internes. Depuis `backend/`, lancer `python -m pytest tests/test_validation.py tests/test_api_contract.py`. Les tests réseau utilisent des doubles : ils ne contactent pas GitHub et n’utilisent ni secrets ni données de production.
