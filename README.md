# Bug Predictor

Bug Predictor vise à classer les fichiers Python selon leur association historique avec des défauts. Le résultat attendu est une aide au tri et à la revue humaine, pas la preuve qu’un fichier contient déjà un bug.

## État actuel

Le dépôt contient une interface React/Vite, un contrat d’API Flask, la validation sécurisée de sources inertes, un gateway SQLite opt-in et un adaptateur d’inférence non raccordé. Aucun worker ne traite les analyses; sans gateway injecté l’API d’analyse répond `503`, et avec le gateway SQLite les jobs restent `queued`. GitHub via le gateway retourne `501 GITHUB_SOURCE_UNSUPPORTED`. Aucun modèle approuvé, seuil de production, déploiement ou CD n’est livré.

Consultez le [guide de livraison et de démonstration BUG-36](docs/BUG-36-release-demo.md) pour les instructions exactes, la provenance de Defectors, le parcours montrable et les limites. Le [diagramme de séquence de l’architecture actuelle](docs/architecture/current_state.mmd) sépare les composants livrés de ceux qui manquent. Les [documents d’architecture](docs/architecture/architecture.md) et le [contrat de données](docs/architecture/data_contract.md) ont été alignés sur les observations du dépôt et du rapport BUG-19.

## Vérifications locales

Prérequis : Python 3.11+ pour le backend et Node.js `^20.19.0` ou `>=22.12.0` pour le frontend.

Backend, depuis `backend/` :

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python run.py
```

Frontend, dans un second terminal, depuis `frontend/` :

```bash
npm ci
npm run dev
```

Vite relaie les routes `/api` et `/health` vers `127.0.0.1:5000`. La commande démarre l’interface et l’API, pas un worker ni une analyse fonctionnelle. Avec la configuration par défaut, `/health` répond `200`; `/api/v1/model` et la soumission d’analyse indiquent que le service n’est pas configuré.

Tests backend et qualité, depuis la racine :

```bash
python -m pip install -e './backend[test]'
python -m pytest -q backend/tests
python -m ruff check backend
```

Tests frontend et build :

```bash
npm ci --prefix frontend
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

## Données et résultats

Le dataset est [Defectors, Zenodo record 7708984](https://zenodo.org/records/7708984), DOI `10.5281/zenodo.7708984`. Le rapport BUG-19 porte seulement sur la famille temporelle auditée; il décrit le schéma `lines`, les limites du label dérivé et des recouvrements restant à examiner. Le split test demeure réservé et aucune performance indépendante finale n’est approuvée. L’endpoint `/api/v1/evaluation` expose des résultats rapportés provisoires, il ne recalcule pas de métriques.

## CI et déploiement

`.github/workflows/ci.yml` exécute les tests backend, Ruff, la compilation Python, les tests/typecheck/build frontend sur push de branches et PR vers `main`. Il s’agit de CI uniquement : aucun déploiement, staging ou CD n’est configuré. La protection de `main` exige revue indépendante, checks réussis et conversations résolues.

Un déploiement fonctionnel nécessitera encore la réconciliation des revues BUG-25/BUG-26, l’approbation de l’artefact modèle, l’intégration du worker et de l’inférence, une évaluation indépendante après gel du protocole, puis des décisions d’hébergement, de stockage durable, de sécurité et de rollback. Ne commitez jamais de datasets volumineux, modèles binaires, bases locales, secrets ou fichiers `.env`.
