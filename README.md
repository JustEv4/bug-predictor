# Bug Predictor

Prototype d’analyse de code Python visant à classer des fichiers selon un score expérimental d’association historique aux défauts. Ce score n’est ni une probabilité calibrée ni la preuve d’un bug actuel. Le MVP porte sur des fichiers/snapshots; il n’analyse pas l’historique des commits. L’application complète n’est pas encore opérationnelle de bout en bout : l’API Flask existe, mais le gateway SQLite est opt-in et aucun worker n’est démarré par défaut.

## Développement backend

Prérequis : Python 3.11 ou plus récent. Les commandes suivantes installent le backend et ses outils de test dans un environnement virtuel, puis démarrent l’API de développement :

```bash
cd backend
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
pip install -e '.[test]'
python -m pytest
python run.py
```

L’API écoute par défaut sur `127.0.0.1:5000`. Les routes d’analyse renvoient `503` tant qu’un gateway n’est pas explicitement injecté. `backend/README.md` et `docs/api/openapi.yaml` documentent les routes et les limites actuelles. Aucun artefact de modèle n’est fourni; son chargement est bloqué sans checksum de confiance approvisionné séparément.

## Vérifications du dépôt

Les pull requests vers `main` et les pushes de branches déclenchent `.github/workflows/ci.yml`. Les checks configurés sont des garde-fous de syntaxe, tests, lint, typecheck et build lorsque les composants sont présents; leur réussite ne certifie pas l’achèvement fonctionnel de l’application.

Les conventions de revue et la protection de `main` sont décrites dans `docs/development/review-process.md`. Les livrables CI ne constituent pas un déploiement : aucun environnement staging, service de worker, stockage durable de production ou CD n’est provisionné.

## État du modèle et déploiement

Le modèle reste expérimental et son approvisionnement runtime nécessite une version et une empreinte SHA-256 fournies depuis une source approuvée distincte. Aucun binaire, jeu de données, secret ou fichier `.env` ne doit être ajouté au dépôt. Avant tout CD, l’équipe doit choisir un hébergeur compatible avec le backend et un futur worker, définir la persistance, puis valider le flux staging, les smoke tests et le rollback.
