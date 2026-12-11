# Plateforme intelligente de surveillance de la qualité de l'air

**Mini-projet 13** — Développement d'applications intelligentes
EMSI Rabat · 5IIR IADATA1 · Année universitaire 2026–2027 · Pr. Yassine Rhazali

**Groupe 5** — Hatim Tajimi · Saad Belekbira · Houssam El Moutaqui

---

## 1. Le problème

Une collectivité veut suivre des mesures environnementales issues de capteurs
et **détecter rapidement** deux choses différentes, qu'il ne faut jamais
confondre :

| Notion | Nature | Exemple |
|---|---|---|
| **Plage plausible** | validité physique de la donnée | humidité de 150 % → la mesure est fausse, elle est **refusée** (`422`) |
| **Seuil métier** | fait réglementaire, calculé par règle | PM2.5 à 82 µg/m³ → dépassement **certain** du seuil critique (75 µg/m³) |
| **Anomalie statistique** | estimation d'un modèle | PM2.5 à 28 µg/m³ sous aucun seuil, mais inhabituel pour cette station → **à vérifier** |

Cette distinction structure toute l'application : le code, les statuts de
mesure, les alertes et l'interface.

## 2. Architecture

```
Capteurs simulés ──X-API-Key──┐
                              ▼
Interface Streamlit ──JWT──► API REST FastAPI ──► Service métier ──► SQLite
  (7 pages)                   (20 endpoints)          │
                                                      ├─► backend/ai/thresholds.py  (règles : plages, seuils, indice)
                                                      └─► backend/ai/anomaly.py     (modèle : IsolationForest + score z robuste)
                                                          backend/ai/forecast.py    (prévision : ridge sur variables de retard)
```

L'interface ne parle **jamais** directement à la base : tout passe par l'API,
comme le ferait un client tiers.

### Arborescence

```
projet/
├── backend/
│   ├── app/
│   │   ├── main.py            # application FastAPI, CORS, documentation
│   │   ├── config.py          # configuration par variables d'environnement
│   │   ├── database.py        # moteur et sessions SQLAlchemy
│   │   ├── models.py          # modèle de données
│   │   ├── security.py        # hachage, JWT, clés capteur
│   │   ├── rate_limit.py      # limitation de débit
│   │   ├── errors.py          # enveloppe JSON et gestion des erreurs
│   │   ├── deps.py            # authentification, rôles, quotas
│   │   ├── routers/           # contrat d'API par ressource
│   │   └── services/          # logique métier (ingestion, agrégats, amorçage)
│   ├── ai/                    # composant intelligent
│   ├── schemas/               # validation des entrées/sorties (Pydantic)
│   ├── repositories/          # accès aux données
│   └── tests/                 # 112 tests automatisés
├── frontend/
│   ├── app.py                 # tableau de bord
│   ├── pages/                 # stations, mesures, alertes, prévisions, capteur, administration
│   └── lib/                   # client API, charte graphique, graphiques
├── data/
│   ├── simulator.py           # générateur de mesures simulées
│   └── mesures_simulees.csv   # jeu de démonstration exporté
├── scripts/
│   ├── seed_demo.py           # initialisation de la base de démonstration
│   ├── simulate_sensors.py    # capteurs simulés transmettant par HTTP
│   ├── evaluer_modele.py      # évaluation du modèle contre la vérité terrain
│   ├── generer_postman.py     # régénère docs/openapi.json et la collection Postman
│   ├── verifier_interface.py  # vérifie les pages Streamlit sans navigateur
│   ├── generer_figures.py     # les 7 figures du rapport, depuis les données réelles
│   ├── generer_rapport.py     # livrables/rapport-technique.pdf
│   ├── generer_demonstration.py # livrables/guide-demonstration.pdf
│   └── animer_diaporama.py    # animations du diaporama de soutenance
├── docs/                      # architecture, contrat d'API, rapports
├── .env.example               # noms des variables, sans secret
├── requirements.txt
└── pytest.ini
```

### Documentation

| Fichier | Contenu |
|---|---|
| [`docs/guide-installation.md`](docs/guide-installation.md) | installation détaillée, vérification, dépannage, changement de base |
| [`docs/architecture.md`](docs/architecture.md) | acteurs, cas d'utilisation, couches, modèle de données, choix techniques |
| [`docs/contrat-api.md`](docs/contrat-api.md) | les 20 endpoints, codes HTTP et applicatifs, exemples de charges |
| [`docs/definition-seuils.md`](docs/definition-seuils.md) | dictionnaire des indicateurs, plages, seuils, sources, indice |
| [`docs/rapport-modele.md`](docs/rapport-modele.md) | protocole et résultats d'évaluation du composant intelligent |
| [`docs/rapport-tests.md`](docs/rapport-tests.md) | couverture, performances mesurées, défauts trouvés et corrigés |
| [`docs/securite.md`](docs/securite.md) | authentification, secrets, autorisations, quotas, journalisation |
| [`docs/scenario-demo.md`](docs/scenario-demo.md) | déroulé de la soutenance, minute par minute |
| [`docs/openapi.json`](docs/openapi.json) | schéma OpenAPI exporté |
| [`docs/postman_collection.json`](docs/postman_collection.json) | collection Postman (le jeton est enregistré automatiquement) |

## 3. Installation

Prérequis : **Python 3.12 ou plus récent** (validé sur 3.14).

```bash
cd projet

# 1. Environnement isolé
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate

# 2. Dépendances
pip install -r requirements.txt

# 3. Configuration (aucun secret n'est codé en dur)
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # coller dans JWT_SECRET_KEY

# 4. Base de démonstration : stations, comptes, clés capteur, 14 jours d'historique
python -m scripts.seed_demo --jours 14 --reinitialiser
```

L'étape 4 affiche un récapitulatif et écrit les clés capteur dans
`data/cles_capteurs.json` (fichier **non versionné** : c'est le seul endroit où
elles apparaissent en clair).

## 4. Lancement

Deux terminaux, l'environnement virtuel activé dans chacun.

```bash
# Terminal 1 — API
uvicorn backend.app.main:app --reload
#   API            http://127.0.0.1:8000
#   Documentation  http://127.0.0.1:8000/docs
#   Sonde de santé http://127.0.0.1:8000/api/v1/sante

# Terminal 2 — Interface
streamlit run frontend/Tableau_de_bord.py
#   Interface      http://localhost:8501
```

Comptes de démonstration (modifiables dans `.env`) :

| Identifiant | Mot de passe | Rôle |
|---|---|---|
| `operateur` | `Operateur#2026` | surveille les stations, traite les alertes |
| `admin` | `Admin#2026` | gère stations, clés, comptes, modèle, journal |

Pour voir arriver des mesures en direct, dans un troisième terminal :

```bash
python -m scripts.simulate_sensors --iterations 30 --intervalle 2 --anomalies 0.2
```

## 5. Contrat d'API

Toutes les réponses suivent la même enveloppe (Annexe A.2 du cahier des charges).

Succès :
```json
{ "success": true, "data": { "...": "..." }, "message": "Mesure enregistree et analysee" }
```

Erreur :
```json
{ "success": false,
  "error": { "code": "VALEUR_HORS_PLAGE", "message": "...", "details": [] } }
```

| Méthode | Endpoint | Rôle requis | Comportement |
|---|---|---|---|
| `POST` | `/api/v1/auth/login` | — | Obtenir un jeton JWT |
| `GET` | `/api/v1/auth/me` | authentifié | Profil du compte connecté |
| `POST` | `/api/v1/auth/utilisateurs` | administrateur | Créer un compte |
| `GET` | `/api/v1/auth/utilisateurs` | administrateur | Lister les comptes |
| `GET` | `/api/v1/stations` | opérateur | Lister les stations (filtres état, zone) |
| `GET` | `/api/v1/stations/{code}` | opérateur | Consulter une station |
| `POST` | `/api/v1/stations` | administrateur | Créer une station |
| `PATCH` | `/api/v1/stations/{code}` | administrateur | Modifier une station |
| `POST` | `/api/v1/stations/{code}/cles` | administrateur | Émettre une clé capteur |
| `GET` | `/api/v1/stations/{code}/cles` | administrateur | Lister les clés (sans la valeur) |
| `DELETE` | `/api/v1/stations/{code}/cles/{id}` | administrateur | Révoquer une clé |
| `POST` | `/api/v1/mesures` | **clé capteur** | Recevoir une mesure et déclencher l'analyse |
| `POST` | `/api/v1/mesures/lot` | **clé capteur** | Recevoir un lot (traitement ligne à ligne) |
| `GET` | `/api/v1/mesures` | opérateur | Rechercher par station/période/état, paginé |
| `GET` | `/api/v1/mesures/{id}` | opérateur | Fiche de mesure et analyse |
| `GET` | `/api/v1/alertes` | opérateur | Lister les alertes (filtres) |
| `GET` | `/api/v1/alertes/{id}` | opérateur | Consulter une alerte |
| `PATCH` | `/api/v1/alertes/{id}` | opérateur | Acquitter ou clôturer |
| `POST` | `/api/v1/previsions` | opérateur | Prévoir un indicateur à court terme |
| `GET` | `/api/v1/indicateurs` | opérateur | Agrégats du tableau de bord |
| `GET` | `/api/v1/seuils` | — | Référentiel des plages, seuils et unités |
| `GET` | `/api/v1/modele` | opérateur | État du composant intelligent |
| `POST` | `/api/v1/modele/reentrainer` | administrateur | Réentraîner le détecteur |
| `GET` | `/api/v1/journal` | administrateur | Journal des opérations sensibles |
| `GET` | `/api/v1/sante` | — | Sonde de disponibilité |

Codes HTTP utilisés : `200`, `201`, `401`, `403`, `404`, `409`, `422`, `429`, `500`.
Détail complet et exemples : [`docs/contrat-api.md`](docs/contrat-api.md).
Collection Postman prête à l'emploi : [`docs/postman_collection.json`](docs/postman_collection.json)
(regénérable par `python -m scripts.generer_postman`).

### Exemple : envoyer une mesure

```bash
CLE=$(python -c "import json;print(json.load(open('data/cles_capteurs.json'))['STA-RBT-01'])")

curl -X POST http://127.0.0.1:8000/api/v1/mesures \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $CLE" \
  -d '{"horodatage":"2026-12-10T08:00:00Z","temperature":18.4,"humidite":62,
       "pm25":21.5,"pm10":38,"no2":27.3,"o3":54.1,"co":0.6}'
```

## 6. Composant intelligent

### Détection d'anomalies

Deux méthodes complémentaires, toutes deux auditables :

1. **`IsolationForest`** (scikit-learn, 200 arbres, contamination 2 %) entraîné
   sur les 7 indicateurs normalisés. Il repère les **combinaisons** inhabituelles
   — par exemple 1 °C avec 99 % d'humidité et un ozone quasi nul — même quand
   chaque valeur prise isolément reste plausible.
2. **Score z robuste** (médiane / MAD) par station et par indicateur, seuil 3,5.
   Interprétable, disponible dès quelques dizaines de mesures, et utilisé comme
   **repli** quand le modèle multivarié n'est pas encore fiable.

Chaque réponse expose la méthode, le score, un niveau de confiance
(`élevée` / `moyenne` / `faible` / `indéterminée`) et ses **limites**. Le service
ne dit jamais qu'une anomalie est une certitude : voir
[`docs/rapport-modele.md`](docs/rapport-modele.md).

### Prévision à court terme

Régression ridge sur variables de retard (1, 2, 3 et 24 h), moyenne glissante et
encodage cyclique de l'heure. L'évaluation utilise une **séparation
chronologique** — les 20 % les plus récents forment le jeu de test — jamais un
tirage aléatoire, qui ferait fuir le futur dans l'apprentissage. Résultats
mesurés sur le jeu de démonstration : MAE ≈ 3,8 µg/m³ et RMSE ≈ 4,6 µg/m³ sur
PM2.5 à 1 h d'horizon.

## 7. Sécurité

| Exigence | Mise en œuvre |
|---|---|
| Aucun secret dans le code | `pydantic-settings` + `.env` non versionné ; `.env.example` sans valeur secrète |
| Mots de passe jamais en clair | PBKDF2-HMAC-SHA256, 240 000 itérations, sel aléatoire par compte |
| Comptes humains | JWT signé (HS256), expiration configurable, rôles `operateur` / `administrateur` |
| Capteurs | Clé d'API dédiée (`X-API-Key`), **distincte** des comptes humains ; une clé n'écrit que sur sa station |
| Clés jamais stockées | Seule l'empreinte SHA-256 est en base ; l'identifiant public est dérivé de cette empreinte, pas de la clé |
| Permissions vérifiées côté serveur | Dépendance de rôle sur chaque endpoint protégé |
| Validation des entrées | Types, plages physiques, horodatage, taille des textes et des lots |
| Limitation de débit | Fenêtre glissante par capteur, par client d'API et par IP sur la connexion (`429` + `retry_after`) |
| Journalisation sans secret | Les champs susceptibles de contenir un secret sont masqués avant écriture |
| Données de démonstration | Mesures entièrement simulées, coordonnées fictives ou publiques, aucune donnée personnelle |

Détail : [`docs/securite.md`](docs/securite.md).

## 8. Tests

```bash
pytest                                  # 112 tests
pytest backend/tests/test_ia.py -v      # composant intelligent seul
pytest backend/tests/test_performance.py -s   # temps de réponse détaillés
```

Les tests utilisent une base SQLite temporaire : **la base de démonstration
n'est jamais touchée**.

| Fichier | Couverture |
|---|---|
| `test_contrat_api.py` | enveloppe de réponse, documentation OpenAPI, codes HTTP, référentiel de seuils |
| `test_securite.py` | hachage, JWT, jeton absent/invalide/expiré, rôles, clés capteur, révocation, quotas, journal sans secret |
| `test_mesures.py` | mesure valide, hors plage, horodatage invalide, fuseaux, doublon, station inactive, lots, pagination |
| `test_ia.py` | seuils vs plages vs anomalies, indice, détection sur données préparées, repli, prévision |
| `test_alertes.py` | déclenchement, regroupement, acquittement, clôture, transitions interdites, historique |
| `test_indicateurs.py` | agrégats exacts sur jeu connu, périodes vides, prévision, état du modèle |
| `test_stations.py` | création, doublons, validation, filtres, clés, comptes |
| `test_performance.py` | moyenne et percentile 95 des temps de réponse |

L'interface a besoin d'une API en fonctionnement, donc elle est vérifiée par un
script séparé plutôt que par `pytest` :

```bash
python -m scripts.verifier_interface    # 9 pages/profils + 7 actions, sortie 0 ou 1
```

Il s'appuie sur `streamlit.testing.v1.AppTest`, rend chaque page sans
navigateur, déclenche les actions derrière chaque bouton, et ne laisse pas la
base de démonstration modifiée. Détail dans
[`docs/rapport-tests.md`](docs/rapport-tests.md) (§5), avec le résultat de
l'analyse statique en §6.

Résultats mesurés : voir [`docs/rapport-tests.md`](docs/rapport-tests.md).

### Évaluation du composant intelligent

```bash
python -m scripts.evaluer_modele --jours 7
```

Le générateur injecte des événements dont la nature est connue : cette colonne
sert de vérité terrain. Résultat principal — la règle de seuil ne se trompe
jamais quand elle alerte (précision 1,000) mais son rappel tombe à **0,000**
sur les pannes de capteur, que le modèle détecte à **1,000**. Les deux mécanismes sont complémentaires, et c'est
pourquoi ils restent séparés dans l'application. Détail et matrices de confusion :
[`docs/rapport-modele.md`](docs/rapport-modele.md).

## 9. Démonstration

Scénario pas à pas pour la soutenance : [`docs/scenario-demo.md`](docs/scenario-demo.md).

## 10. Limites connues

- Les données sont **simulées** : les performances du modèle ne sont pas
  transposables à un déploiement réel.
- L'indice de qualité de l'air est une version **simplifiée** de l'EAQI, calculée
  sur une mesure instantanée alors que l'indice officiel s'appuie sur des
  moyennes horaires ou journalières.
- La limitation de débit est en mémoire : correcte pour un prototype
  mono-processus, à remplacer par Redis pour un déploiement multi-instances.
- Les agrégats horaires utilisent `strftime`, propre à SQLite ; une bascule vers
  PostgreSQL demanderait d'adapter cette requête.
- La prévision est récursive : l'erreur s'accumule avec l'horizon, et aucune
  variable exogène (météo prévue, trafic) n'est utilisée.
