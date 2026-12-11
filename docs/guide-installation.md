# Guide d'installation

Mini-projet 13 · Groupe 5 — Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui

---

## 1. Prérequis

| Élément | Version | Vérification |
|---|---|---|
| Python | 3.12 ou plus (validé sur 3.14) | `python3 --version` |
| pip | récent | `python3 -m pip --version` |
| Navigateur | récent | — |

Aucune base de données à installer : SQLite est intégré à Python. Aucune clé
d'API externe n'est nécessaire — la plateforme n'appelle aucun service tiers.

Espace disque : environ 400 Mo, dont l'essentiel pour `scikit-learn`,
`pandas` et `streamlit`.

## 2. Installation

```bash
cd projet

# 1. Environnement virtuel isolé
python3 -m venv .venv
source .venv/bin/activate            # Windows : .venv\Scripts\activate

# 2. Dépendances (versions figées)
pip install --upgrade pip
pip install -r requirements.txt

# 3. Configuration
cp .env.example .env
```

Éditer `.env` et remplacer `JWT_SECRET_KEY` par une valeur générée :

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

> `.env` n'est pas versionné. `.env.example` ne contient que des noms de
> variables et des valeurs d'exemple non secrètes.

```bash
# 4. Base de démonstration : schéma, comptes, stations, clés, 14 jours d'historique
python -m scripts.seed_demo --jours 14 --reinitialiser
```

Cette étape prend environ 90 secondes (1344 mesures, chacune passant par la
chaîne complète de validation et d'analyse) et affiche :

```
1344 mesures simulees generees.
Entrainement initial du detecteur : {'entraine': True, 'n_echantillons': 1344, ...}
4 cle(s) capteur ecrite(s) dans .../data/cles_capteurs.json
Historique charge : 1344 inserees, 0 ignorees (doublons/invalides) en 84.6s
Jeu de donnees exporte -> .../data/mesures_simulees.csv
```

## 3. Lancement

Deux terminaux, environnement virtuel activé dans chacun.

```bash
# Terminal 1 — API
uvicorn backend.app.main:app --reload
```
```bash
# Terminal 2 — Interface
streamlit run frontend/Tableau_de_bord.py
```

| Adresse | Contenu |
|---|---|
| `http://127.0.0.1:8000` | racine de l'API |
| `http://127.0.0.1:8000/docs` | documentation interactive (Swagger) |
| `http://127.0.0.1:8000/redoc` | documentation alternative |
| `http://127.0.0.1:8000/api/v1/sante` | sonde de disponibilité |
| `http://localhost:8501` | interface Streamlit |

### Comptes de démonstration

| Identifiant | Mot de passe | Rôle |
|---|---|---|
| `operateur` | `Operateur#2026` | surveillance et traitement des alertes |
| `admin` | `Admin#2026` | administration complète |

Modifiables dans `.env` avant le premier démarrage (les comptes sont créés au
tout premier lancement et ne sont pas écrasés ensuite).

## 4. Vérification de l'installation

```bash
# 1. L'API répond
curl http://127.0.0.1:8000/api/v1/sante

# 2. La suite de tests passe
pytest
# attendu : 112 passed

# 3. Les capteurs simulés transmettent
python -m scripts.simulate_sensors --iterations 5 --intervalle 1

# 4. Le composant intelligent est évaluable
python -m scripts.evaluer_modele --jours 7
```

## 5. Commandes utiles

| Commande | Effet |
|---|---|
| `python -m scripts.seed_demo --jours 14 --reinitialiser` | remet la base à zéro et la remplit |
| `python -m scripts.seed_demo --jours 30` | ajoute de l'historique sans effacer |
| `python -m scripts.simulate_sensors --iterations 0 --intervalle 5` | capteurs en continu (Ctrl+C pour arrêter) |
| `python -m data.simulator --jours 30 --sortie data/jeu30j.csv` | exporte un jeu simulé en CSV, sans toucher à la base |
| `python -m scripts.evaluer_modele --json` | rapport d'évaluation du modèle au format JSON (fenêtre ancrée, donc reproductible ; `--fin maintenant` pour les 7 derniers jours) |
| `python -m scripts.generer_postman` | régénère `docs/openapi.json` et la collection Postman depuis l'API |
| `python -m scripts.verifier_interface` | vérifie les pages Streamlit sans navigateur (API nécessaire) |
| `python -m scripts.generer_figures` | les 7 figures du rapport, depuis la base et les tests (~3 min) |
| `python -m scripts.generer_rapport` | construit `livrables/rapport-technique.pdf` (Google Chrome requis) |
| `python -m scripts.generer_demonstration` | construit `livrables/guide-demonstration.pdf` |
| `python -m scripts.animer_diaporama` | ajoute transitions et animations au diaporama |
| `pytest backend/tests/test_performance.py -s` | temps de réponse détaillés |

## 6. Changer de base de données

Il suffit de modifier `DATABASE_URL` dans `.env` ; aucun code n'est à toucher.

```bash
# PostgreSQL
pip install "psycopg[binary]"
DATABASE_URL=postgresql+psycopg://utilisateur:motdepasse@localhost:5432/qualite_air

# MySQL
pip install pymysql
DATABASE_URL=mysql+pymysql://utilisateur:motdepasse@localhost:3306/qualite_air
```

Puis relancer `python -m scripts.seed_demo --reinitialiser`.

**Réserve** : les moyennes horaires du tableau de bord utilisent la fonction
`strftime`, propre à SQLite. Sur PostgreSQL il faudrait remplacer cet appel par
`date_trunc` dans `backend/repositories/mesures.py`
(`serie_horaire_globale`). C'est le seul point d'adhérence à SQLite du projet.

## 7. Problèmes courants

| Symptôme | Cause | Solution |
|---|---|---|
| `ModuleNotFoundError: backend` | lancement hors de la racine du projet | se placer dans `projet/` ; les commandes utilisent `python -m` |
| `ModuleNotFoundError: lib` | Streamlit lancé depuis `frontend/` | lancer `streamlit run frontend/Tableau_de_bord.py` depuis la racine |
| L'interface affiche « Impossible de joindre l'API » | API arrêtée, ou autre port | démarrer l'API ; sinon régler `API_BASE_URL` dans `.env` |
| `RuntimeError: JWT_SECRET_KEY doit etre defini` | `ENVIRONMENT=production` avec la clé d'exemple | générer une vraie clé (c'est le garde-fou voulu) |
| « Aucune station enregistrée » | base vide | `python -m scripts.seed_demo --reinitialiser` |
| « Aucune clé de démonstration trouvée » | `data/cles_capteurs.json` absent | `python -m scripts.seed_demo` |
| `429 RATE_LIMIT_EXCEEDED` | quota atteint | attendre 60 s, ou augmenter `RATE_LIMIT_*` dans `.env` |
| Port 8000 ou 8501 déjà utilisé | autre processus | `uvicorn ... --port 8001`, `streamlit run ... --server.port 8502` |

## 8. Désinstallation

```bash
deactivate
rm -rf .venv data/airquality.db data/cles_capteurs.json data/mesures_simulees.csv .env
```

Aucun fichier n'est écrit en dehors du dossier du projet, et aucun service
système n'est installé.
