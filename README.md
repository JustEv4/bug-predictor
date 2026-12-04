# bug-predictor
Machine Learning application for software bug prediction using Git history and code metrics.


## BugPredictor — application en développement

Ce dépôt contient désormais une application modulaire de revue Python : Flask + SQLite côté API/worker, React + TypeScript + Vite côté interface. Le pipeline Defectors existant est appelé via son script d’inférence préservé; aucune source importée n’est exécutée. L’artefact du modèle demeure un fichier local provisionné depuis le dossier Drive, ignoré par Git; son empreinte SHA‑256 est vérifiée contre `backend/models/model_manifest.json` avant chargement.

### Pré-requis et lancement local

- Python 3.11 ou 3.12 et Node.js 22.
- pnpm `11.25.0` (déclaré dans `package.json`).
- Provisionner `backend/models/bug_predictor_pipeline.joblib` depuis la copie de travail approuvée et vérifier le SHA‑256 du manifeste avant tout usage.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e 'backend[test]'
(cd backend && ../.venv/bin/python run.py)
```

Dans deux autres terminaux à la racine du dépôt :

```bash
(cd backend && ../.venv/bin/python -m app.worker)
pnpm install --frozen-lockfile
pnpm dev
```

Vite sert l’interface sur son port local et relaie `/api` et `/health` vers Flask sur `127.0.0.1:5000`. Le worker est un processus distinct qui consomme les tâches SQLite et charge le modèle une fois par processus. Les analyses ne sont pas effectuées dans le thread de la requête HTTP.

Pour une démonstration isolée qui ne réutilise pas la base par défaut, démarrer Flask et le worker dans deux terminaux avec les mêmes variables, puis Vite dans un troisième :

```bash
# Terminal 1 : API
export BUGPREDICTOR_DATA_DIR=/tmp/bugpredictor-demo-data
export BUGPREDICTOR_DATABASE=/tmp/bugpredictor-demo-data/bugpredictor.sqlite3
(cd backend && ../.venv/bin/python run.py)

# Terminal 2 : répéter les deux exports ci-dessus, puis lancer le worker
(cd backend && ../.venv/bin/python -m app.worker)

# Terminal 3, à la racine du dépôt
pnpm dev
```

Pour un aperçu accessible via un tunnel de développement, démarrer Vite avec `BUGPREDICTOR_VITE_ALLOWED_HOSTS=<nom-d’hôte-exact>` et `--host 0.0.0.0`; seuls les hôtes explicitement listés sont admis. Ne pas employer `allowedHosts: true` sur un serveur accessible à d’autres réseaux.

### Utilisation, données et limites

Les entrées prises en charge sont les fichiers `.py`, le code Python collé, une archive ZIP de sources Python et un snapshot ZIP public GitHub sur URL HTTPS autorisée. Les imports ont des limites de 2 000 000 octets par source, 50 000 000 octets par archive, 500 fichiers Python, 5 000 entrées ZIP au total et 100 000 000 octets cumulés après décompression, avec un plafond de ratio; les limites serveur sont exposées dans Paramètres. Les archives invalides, liens symboliques, traversées de chemins, encodages incorrects et méthodes de compression non supportées sont refusés sans extraire de fichiers. Le contenu est traité comme texte et supprimé du répertoire temporaire après traitement. SQLite conserve les résultats et métadonnées, sans conserver le code source.

Un ZIP contenant un fichier `.py` vide est actuellement refusé entièrement avec `EMPTY_SOURCE`. Lors du test réel de `https://github.com/JustEv4/bug-predictor`, le snapshot a bien été téléchargé puis refusé parce que `app/main.py` est vide; sélectionner un sous-dossier GitHub n’est pas encore pris en charge.

Le modèle est Logistic Regression + TF‑IDF, version `0.1.0`. Son score est un signal continu non calibré d’association historique au niveau fichier; ce n’est ni une probabilité fiable ni un verdict de bug actuel/futur et aucune ligne n’est localisée. Les résultats publiés sont provisoires : BUG‑25 (`HOLD_REVIEW_REQUIRED`) contredit BUG‑26 (revue déclarée approuvée) et les recouvrements signalés de 98 contenus exacts et 5 379 couples `(repo, filepath)` doivent être réconciliés. La page Évaluation expose ces réserves.

La provenance du dataset est documentée par le DOI `10.5281/zenodo.7708984`. Les fichiers historiques et notebooks du dépôt restent inchangés; le script d’inférence Drive est copié octet pour octet sous `backend/src/bug_predictor_inference.py`.

### Tests et livraison

```bash
(cd backend && ../.venv/bin/python -m pytest -q)
(cd backend && ../.venv/bin/python -m ruff check app tests)
pnpm typecheck
pnpm build
```

Le workflow `.github/workflows/ci.yml` configure les tests et Ruff côté backend, puis le typecheck et le build frontend sur push hors `main`, pull request vers `main` et lancement manuel. Son exécution distante n’a pas été déclenchée depuis ce sandbox; l’artefact du modèle étant ignoré par Git, les smoke tests ML sont sautés sur le runner GitHub tant qu’un approvisionnement sécurisé n’est pas défini. Les quatre modes ont été testés localement avec l’artefact vérifié. Aucun push, PR ou déploiement n’a été déclenché. Les règles de protection/review et la cible CD restent à configurer avant toute livraison distante.
