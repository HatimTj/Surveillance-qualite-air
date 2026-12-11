# Architecture et conception

Mini-projet 13 · Groupe 5 — Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui

## 1. Périmètre fonctionnel

### Acteurs

| Acteur | Moyen d'authentification | Ce qu'il peut faire |
|---|---|---|
| **Capteur simulé** | clé d'API propre à sa station (`X-API-Key`) | transmettre une mesure ou un lot, et rien d'autre |
| **Opérateur** | compte + jeton JWT | consulter stations, mesures, agrégats et prévisions ; acquitter et clôturer les alertes |
| **Administrateur** | compte + jeton JWT | tout ce qui précède, plus la gestion des stations, des clés, des comptes, le réentraînement du modèle et le journal |

### Cas d'utilisation

```
Capteur simulé
  └─ Transmettre une mesure ────────┐
                                    ├─► Valider la mesure
                                    ├─► Calculer l'indice de qualité de l'air
                                    ├─► Évaluer les seuils métier
                                    ├─► Détecter une anomalie statistique
                                    └─► Créer ou regrouper une alerte

Opérateur
  ├─ Consulter le tableau de bord
  ├─ Consulter les séries par station et période
  ├─ Consulter la fiche d'une mesure et son analyse
  ├─ Acquitter une alerte
  ├─ Clôturer une alerte
  └─ Demander une prévision

Administrateur  (hérite de l'opérateur)
  ├─ Créer / modifier une station
  ├─ Émettre / révoquer une clé capteur
  ├─ Créer un compte
  ├─ Réentraîner le détecteur d'anomalies
  └─ Consulter le journal des opérations sensibles
```

## 2. Architecture en couches

```
┌─────────────────────────────────────────────────────────────┐
│  Présentation — frontend/ (Streamlit)                       │
│  7 pages. Ne connaît que l'API REST, jamais la base.        │
└───────────────────────────┬─────────────────────────────────┘
                            │ HTTP + JSON (JWT ou X-API-Key)
┌───────────────────────────▼─────────────────────────────────┐
│  Exposition — backend/app/routers/                          │
│  Contrat REST, codes HTTP, enveloppe de réponse.            │
├─────────────────────────────────────────────────────────────┤
│  Transverse — deps.py (authentification, rôles, quotas),    │
│  errors.py (enveloppe et erreurs), security.py, rate_limit  │
├─────────────────────────────────────────────────────────────┤
│  Validation — backend/schemas/ (Pydantic)                   │
│  Types, plages physiques, horodatage, taille des lots.      │
├─────────────────────────────────────────────────────────────┤
│  Métier — backend/app/services/                             │
│  ingestion.py : chaîne complète de traitement d'une mesure  │
│  indicateurs.py : agrégats du tableau de bord               │
│  bootstrap.py : amorçage idempotent                         │
├─────────────────────────────────────────────────────────────┤
│  Intelligence — backend/ai/                                 │
│  thresholds.py : règles (plages, seuils, indice)            │
│  anomaly.py    : modèle de détection                        │
│  forecast.py   : prévision                                  │
├─────────────────────────────────────────────────────────────┤
│  Données — backend/repositories/ + models.py                │
│  Requêtes SQLAlchemy isolées des routes.                    │
└───────────────────────────┬─────────────────────────────────┘
                            │
                      SQLite (prototype)
```

**Règle de dépendance** : chaque couche ne connaît que celle du dessous. Un
routeur n'écrit jamais de SQL ; un dépôt ne lève jamais d'erreur HTTP.

## 3. Modèle de données

```
┌──────────────┐        ┌─────────────────┐
│    users     │        │    stations     │
├──────────────┤        ├─────────────────┤
│ id           │        │ id              │
│ username  UQ │        │ code         UQ │
│ password_hash│        │ nom             │
│ role         │        │ zone            │
│ actif        │        │ latitude        │
│ created_at   │        │ longitude       │
└──────────────┘        │ etat            │
                        │ created_at      │
                        └────┬───────┬────┘
                             │ 1..n  │ 1..n
              ┌──────────────▼─┐   ┌─▼─────────────────┐
              │  sensor_keys   │   │     mesures       │
              ├────────────────┤   ├───────────────────┤
              │ id             │   │ id                │
              │ station_id  FK │   │ station_id     FK │
              │ libelle        │   │ horodatage        │
              │ prefixe        │   │ temperature       │
              │ cle_hash    UQ │   │ humidite          │
              │ actif          │   │ pm25 pm10 no2 o3 co│
              │ created_at     │   │ aqi, aqi_classe   │
              │ derniere_utili.│   │ statut            │
              └────────────────┘   │ score_anomalie    │
                                   │ methode_anomalie  │
                                   │ details (JSON)    │
                                   │ created_at        │
                                   │ UQ(station_id,    │
                                   │    horodatage)    │
                                   └─────────┬─────────┘
                                             │ 0..n
                                   ┌─────────▼─────────┐     ┌──────────────────┐
                                   │     alertes       │     │  journal_acces   │
                                   ├───────────────────┤     ├──────────────────┤
                                   │ id                │     │ id               │
                                   │ station_id     FK │     │ horodatage       │
                                   │ mesure_id      FK │     │ acteur           │
                                   │ type              │     │ action           │
                                   │ severite          │     │ ressource        │
                                   │ indicateur        │     │ resultat         │
                                   │ valeur, seuil     │     │ detail (assaini) │
                                   │ unite, message    │     └──────────────────┘
                                   │ statut            │
                                   │ occurrences       │
                                   │ created_at        │
                                   │ derniere_occur.   │
                                   │ acquittee_par/le  │
                                   │ cloturee_par/le   │
                                   │ commentaire       │
                                   └───────────────────┘
```

### Contraintes et choix

| Élément | Choix | Raison |
|---|---|---|
| `UNIQUE(station_id, horodatage)` | contrainte en base | un doublon est refusé même en cas de course entre deux requêtes ; c'est la base qui tranche, pas le code |
| Horodatages | UTC **naïf** en base | SQLite ne gère pas les fuseaux ; la normalisation est faite à l'entrée, une seule fois |
| `details` | JSON sérialisé | conserve l'analyse telle qu'elle était au moment de l'ingestion : une mesure reste explicable même après réentraînement du modèle |
| `occurrences` | compteur sur l'alerte | un épisode de pollution d'une heure donne **une** alerte à 12 occurrences, pas 12 alertes |
| `created_at` d'une alerte | horodatage de la **mesure** | rejouer un historique produit la même chronologie qu'une collecte en direct |
| Suppression d'une station | `CASCADE` sur mesures et clés | pas de mesure orpheline ; les alertes gardent `mesure_id` à `NULL` (`SET NULL`) pour préserver l'historique |

## 4. Chaîne de traitement d'une mesure

```
POST /api/v1/mesures  +  X-API-Key
   │
   ├─ 1. Clé résolue par hachage SHA-256 ........ inconnue → 401 · révoquée → 403
   ├─ 2. Quota du capteur ....................... dépassé → 429 (+ retry_after)
   ├─ 3. Station de la clé ...................... inactive → 403
   ├─ 4. Validation Pydantic .................... type, plage, horodatage → 422
   │      station_code forcé ≠ station de la clé → 403
   ├─ 5. Station exploitable .................... inactive → 409
   ├─ 6. Second contrôle des plages ............. hors plage → 422
   ├─ 7. Doublon (station, horodatage) .......... existe → 409
   ├─ 8. Indice de qualité de l'air (règle)
   ├─ 9. Seuils métier (règle) .................. fait certain
   ├─ 10. Anomalie statistique (modèle) ......... estimation + score + confiance + limites
   ├─ 11. Statut : depassement > anomalie > ok
   ├─ 12. Alertes : création ou regroupement (fenêtre d'une heure)
   └─ 13. Journalisation sans secret            → 201 Created
```

Les étapes 4 et 6 font le même contrôle de plage à deux endroits. Ce n'est pas
une redondance accidentelle : l'étape 4 protège le contrat d'API, l'étape 6
protège le service métier, qui est aussi appelé par le script d'amorçage sans
passer par HTTP.

## 5. Cycle de vie d'une alerte

```
            ┌──────────┐  acquitter   ┌───────────┐  cloturer   ┌───────────┐
  création ─►  ouverte  ├─────────────►  acquittee ├────────────►  cloturee  │
            └────┬─────┘              └───────────┘             └───────────┘
                 │  cloturer                                          ▲
                 └──────────────────────────────────────────────────────┘
```

Toute autre transition est refusée avec `409 TRANSITION_INTERDITE`, et la
réponse indique le statut courant et les actions encore possibles. Une clôture
directe renseigne automatiquement l'acquittement, pour que l'historique reste
complet. Rien n'est jamais supprimé.

## 6. Choix technologiques

| Brique | Retenu | Pourquoi ce choix |
|---|---|---|
| API | **FastAPI** | validation Pydantic native (la validation des mesures est le cœur du sujet), documentation OpenAPI générée, et un typage qui sert de contrat exécutable |
| Interface | **Streamlit** | demandé par le sujet ; permet des pages riches sans code front séparé, et le même langage que le backend |
| Base | **SQLite** + SQLAlchemy | zéro installation pour un prototype ; `DATABASE_URL` permet de basculer vers PostgreSQL ou MySQL sans toucher au code |
| Détection | **scikit-learn** `IsolationForest` | non supervisé, donc utilisable sans données étiquetées, ce qui correspond au cas réel ; combiné à un score z robuste pour rester interprétable |
| Prévision | **Ridge** sur variables de retard | simple, rapide, explicable, et suffisant pour un horizon court ; évite une dépendance lourde pour un gain marginal |
| Graphiques | **Plotly** | survol et exploration intégrés, palette maîtrisée |
| Tests | **pytest** | fixtures lisibles, paramétrage des cas limites |

## 7. Ce que nous ferions différemment à plus grande échelle

- **Quotas** : la fenêtre glissante en mémoire ne survit pas à plusieurs
  instances. Redis ou une passerelle d'API.
- **Ingestion** : à fort volume, l'analyse d'anomalie devrait être asynchrone
  (file de messages) pour que le capteur reçoive son `201` immédiatement.
- **Agrégats** : les moyennes horaires sont recalculées à chaque appel. Une
  table d'agrégats pré-calculés serait nécessaire au-delà de quelques
  centaines de milliers de mesures.
- **Modèle** : un modèle par station, et un suivi de la dérive des données,
  plutôt qu'un modèle global réentraîné à la main.
