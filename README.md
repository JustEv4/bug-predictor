# Bug Predictor

**Bug Predictor** est un prototype d’aide à la revue de code Python. Son objectif est de classer les fichiers selon les motifs associés à des défauts historiques, afin d’aider une personne à décider quels fichiers relire en priorité.

Un score élevé ne prouve pas qu’un fichier contient un bug, et un score faible ne prouve pas le contraire. Le modèle vise une association statistique au niveau du fichier — pas la détection certaine d’un défaut actuel ou futur, ni sa localisation dans le code.

## Comment le projet est conçu pour fonctionner

1. **Données historiques.** L’expérimentation utilise le dataset [Defectors v2 — Zenodo 7708984](https://zenodo.org/records/7708984). Dans les partitions temporelles auditées, la cible fichier `file_defective` est dérivée des annotations de lignes : `lines` non vide signifie une association historique positive. Les labels peuvent être bruités et ne décrivent pas nécessairement un bug présent dans la version soumise.
2. **Préparation et apprentissage hors ligne.** Les notebooks Colab préparent et auditent les données, puis expérimentent des représentations du code et des modèles. Le choix d’un modèle ou d’un seuil doit reposer sur l’entraînement et la validation; le jeu `test` doit rester réservé à l’évaluation indépendante après gel du protocole.
3. **Analyse envisagée.** L’interface propose de coller un fichier Python ou de fournir l’URL d’un dépôt GitHub public. Le backend doit valider l’entrée, l’envoyer à un worker, appliquer le pipeline entraîné et retourner un classement de fichiers.
4. **Lecture humaine.** Le classement est un signal de tri expérimental. Il ne remplace ni la revue du code ni les tests du projet.

Les archives de données et les poids du modèle ne sont pas versionnés dans Git. Les détails de provenance, du schéma observé et des limites du label sont dans le [contrat de données](docs/architecture/data_contract.md).

## Ce qui fonctionne réellement aujourd’hui

Le dépôt contient une interface React/Vite, une API Flask, la validation de code source inerte, les contrats de requête/résultat et un gateway SQLite opt-in. L’interface présente les modes code Python et dépôt GitHub public; le code soumis n’est pas exécuté.

**Le parcours ne produit pas encore de prédiction de bout en bout.** Par défaut, l’API démarre sans gateway d’analyse : la santé répond, mais le statut du modèle et la soumission d’analyse répondent `503`. Si une application de développement injecte le gateway SQLite, un fichier Python peut être enregistré et placé en `queued`; aucun worker n’est démarré par `backend/run.py`, donc aucun score n’est calculé. Le gateway SQLite ne prend pas en charge GitHub (`501 GITHUB_SOURCE_UNSUPPORTED`). L’import ZIP existe dans des utilitaires, mais n’est pas raccordé au formulaire/API.

Des artefacts et rapports expérimentaux sont conservés hors du dépôt. Le manifeste consulté les marque comme références non approuvées pour la production; les résultats rapportés restent provisoires et ne constituent pas une performance indépendante approuvée. Aucun modèle ou seuil de production n’est chargé par l’application.

## Démarrer l’interface et l’API en local

Prérequis : Python 3.11 ou plus récent, et Node.js `^20.19.0` ou `>=22.12.0`.

Dans un premier terminal, lancer l’API :

```bash
cd backend
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python run.py
```

Dans un second terminal, à la racine du dépôt, lancer l’interface :

```bash
cd frontend
npm ci
npm run dev
```

Ouvrez l’adresse affichée par Vite (par défaut `http://127.0.0.1:5173`). Vite relaie `/api` et `/health` vers Flask sur `http://127.0.0.1:5000`. Vérifiez la disponibilité de l’API avec :

```bash
curl http://127.0.0.1:5000/health
```

Ces commandes démarrent l’interface et l’API de développement seulement : **elles ne démarrent ni worker ni modèle**. En configuration standard, une soumission n’aboutit donc pas à un classement; l’indisponibilité est signalée explicitement plutôt que remplacée par un score fictif.

## Lancer les vérifications

Depuis la racine du dépôt :

```bash
python -m pip install -e './backend[test]'
python -m pytest -q backend/tests
python -m ruff check backend
npm ci --prefix frontend
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Les tests utilisent des données factices et des répertoires temporaires; ils vérifient notamment les contrats d’API, la validation, la persistance de soumissions en attente et l’interface. Ils ne démontrent pas qu’un modèle réel est servi ni qu’une prédiction complète fonctionne.

## Limites et interprétation

- Le MVP cible des fichiers Python individuels ou un snapshot public de la branche par défaut; il n’analyse pas l’historique Git et ne prend pas en charge les dépôts privés.
- Les annotations de Defectors sont des labels historiques dérivés au niveau fichier, potentiellement bruités. Le modèle ne repère pas la ligne fautive.
- Les partitions et les recouvrements rapportés doivent faire l’objet de la revue prévue. N’utilisez pas `test` pour entraîner, régler, sélectionner un modèle ou choisir un seuil.
- Une intégration runtime exige un artefact de confiance dont le SHA-256 est approuvé depuis une source distincte, un worker, une évaluation indépendante et des tests de bout en bout. Ne chargez jamais un fichier `joblib`/pickle dont la provenance et l’empreinte ne sont pas vérifiées.
- Le dépôt configure de l’intégration continue (CI) avec GitHub Actions; il ne configure ni déploiement, ni hébergement, ni livraison continue (CD).

Voir aussi le [guide de livraison et de démonstration](docs/BUG-36-release-demo.md), l’[architecture vérifiée](docs/architecture/architecture.md) et le [contrat OpenAPI](docs/api/openapi.yaml).

## Déploiement du frontend sur Vercel

L’interface React/Vite peut être déployée comme projet Vercel séparé. Dans les
paramètres Vercel, choisissez `frontend` comme répertoire racine et conservez
la détection Vite. La commande de build est `npm run build` et le répertoire de
sortie est `dist`. Le fichier `frontend/vercel.json` conserve les routes
profondes de React Router après un rafraîchissement.

En local, Vite relaie `/api` et `/health` vers Flask sur
`127.0.0.1:5000`. Pour Vercel, configurez la variable d’environnement
`VITE_API_BASE_URL` avec l’URL publique Heroku de l’API Flask, sans slash final.
Cette valeur est une adresse publique et non un secret. Le déploiement Heroku
devra autoriser l’origine Vercel via CORS et fournir la persistance durable et
le worker décrits dans les prérequis de déploiement.
