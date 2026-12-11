# Contrat d'API

Version 1.0.0 · Base : `http://127.0.0.1:8000` · Documentation interactive : `/docs`

## 1. Conventions

### Enveloppe de réponse

Toutes les réponses, succès comme erreur, utilisent le même format.

**Succès**
```json
{
  "success": true,
  "data": { "...": "..." },
  "message": "Mesure enregistree et analysee"
}
```

**Erreur**
```json
{
  "success": false,
  "error": {
    "code": "VALEUR_HORS_PLAGE",
    "message": "Une ou plusieurs valeurs sont hors de la plage physiquement plausible.",
    "details": [
      { "champ": "humidite",
        "message": "Humidite relative hors plage plausible [0.0, 100.0] %",
        "valeur": 150.0,
        "type": "value_error.out_of_range" }
    ]
  }
}
```

### Authentification

| Client | En-tête | Obtention |
|---|---|---|
| Opérateur / administrateur | `Authorization: Bearer <jeton>` | `POST /api/v1/auth/login` |
| Capteur | `X-API-Key: aqs_<station>_<secret>` | `POST /api/v1/stations/{code}/cles` (administrateur) |

Un jeton d'utilisateur **ne permet pas** d'écrire une mesure, et une clé
capteur **ne permet pas** de lire les mesures : les deux moyens
d'authentification sont volontairement disjoints.

### Codes HTTP

| Code | Signification dans cette API |
|---|---|
| `200` | requête exécutée |
| `201` | ressource créée (mesure, station, clé, compte) |
| `401` | authentification absente, invalide ou expirée |
| `403` | authentifié mais non autorisé (rôle, clé révoquée, mauvaise station, station inactive) |
| `404` | ressource inexistante |
| `409` | conflit : doublon, code déjà pris, transition d'alerte interdite, historique vide |
| `422` | données syntaxiquement valides mais non conformes aux règles (plage, horodatage, période) |
| `429` | quota ou limite de débit dépassé ; `details[0].retry_after_secondes` indique le délai |
| `500` | erreur interne (aucun détail technique n'est exposé) |
| `503` | service intelligent indisponible |

### Codes applicatifs

| `error.code` | HTTP | Déclencheur |
|---|---|---|
| `VALIDATION_ERROR` | 422 | échec de validation Pydantic (type, plage, horodatage, champ inconnu) |
| `VALEUR_HORS_PLAGE` | 422 | valeur hors plage plausible, détectée par le service métier |
| `PERIODE_INVALIDE` | 422 | `debut` postérieur à `fin` |
| `AUCUNE_MODIFICATION` | 422 | `PATCH` sans aucun champ modifiable |
| `INDICATEUR_INCONNU` | 422 | indicateur non pris en charge par la prévision |
| `IDENTIFIANTS_INVALIDES` | 401 | identifiant ou mot de passe incorrect |
| `UNAUTHORIZED` | 401 | jeton absent, invalide ou expiré |
| `API_KEY_MANQUANTE` | 401 | en-tête `X-API-Key` absent |
| `API_KEY_INVALIDE` | 401 | clé inconnue |
| `API_KEY_REVOQUEE` | 403 | clé désactivée |
| `FORBIDDEN` | 403 | rôle insuffisant |
| `STATION_NON_AUTORISEE` | 403 | la clé n'autorise pas l'écriture sur cette station |
| `STATION_INACTIVE` | 403 / 409 | station inactive |
| `COMPTE_DESACTIVE` | 403 | compte désactivé |
| `STATION_INCONNUE` | 404 | code de station inexistant |
| `MESURE_INCONNUE` | 404 | identifiant de mesure inexistant |
| `ALERTE_INCONNUE` | 404 | identifiant d'alerte inexistant |
| `CLE_INCONNUE` | 404 | clé inexistante pour cette station |
| `MESURE_DUPLIQUEE` | 409 | mesure déjà présente pour (station, horodatage) |
| `STATION_EXISTANTE` | 409 | code de station déjà pris |
| `UTILISATEUR_EXISTANT` | 409 | identifiant déjà pris |
| `CLE_DEJA_REVOQUEE` | 409 | clé déjà désactivée |
| `TRANSITION_INTERDITE` | 409 | action impossible depuis le statut courant de l'alerte |
| `HISTORIQUE_VIDE` | 409 | aucune mesure pour prévoir |
| `PREVISION_IMPOSSIBLE` | 409 | historique insuffisant |
| `RATE_LIMIT_EXCEEDED` | 429 | quota dépassé |
| `INTERNAL_ERROR` | 500 | erreur non prévue |

## 2. Authentification

### `POST /api/v1/auth/login`

Quota : 10 tentatives par minute et par adresse IP.

```json
{ "username": "operateur", "password": "Operateur#2026" }
```

```json
{ "success": true,
  "data": { "access_token": "eyJ...", "token_type": "bearer",
            "expires_in": 3600, "role": "operateur", "username": "operateur" },
  "message": "Authentification reussie" }
```

Un mot de passe incorrect et un compte inexistant renvoient **le même**
message : l'API ne révèle pas l'existence d'un compte.

### `GET /api/v1/auth/me`
Profil du compte connecté.

### `POST /api/v1/auth/utilisateurs` · administrateur
```json
{ "username": "agent01", "password": "MotDePasse#2026", "role": "operateur" }
```
Mot de passe : 8 caractères minimum. `role` ∈ `operateur` | `administrateur`.

### `GET /api/v1/auth/utilisateurs` · administrateur
Liste des comptes (jamais les empreintes de mots de passe).

## 3. Stations

### `GET /api/v1/stations` · opérateur
Paramètres : `etat` (`active` | `maintenance` | `inactive`), `zone` (recherche partielle).

### `GET /api/v1/stations/{code}` · opérateur

### `POST /api/v1/stations` · administrateur
```json
{ "code": "STA-RBT-01", "nom": "Agdal - Avenue de France",
  "zone": "Rabat / Agdal", "latitude": 33.9935, "longitude": -6.8498,
  "etat": "active" }
```
`code` : 3 à 32 caractères, motif `^[A-Za-z0-9_-]+$`.

### `PATCH /api/v1/stations/{code}` · administrateur
Modification partielle. Au moins un champ parmi `nom`, `zone`, `latitude`,
`longitude`, `etat`.

### `POST /api/v1/stations/{code}/cles` · administrateur
```json
{ "libelle": "Capteur principal STA-RBT-01" }
```
```json
{ "success": true,
  "data": { "id": 1, "station_code": "STA-RBT-01",
            "libelle": "Capteur principal STA-RBT-01",
            "prefixe": "a3f91c2d4e5b",
            "cle": "aqs_sta-rbt-01_XXXXXXXXXXXXXXXXXXXXXXXX" },
  "message": "Cle creee. Conservez-la : seule son empreinte SHA-256 est stockee." }
```
La valeur en clair n'est retournée **qu'ici**. `prefixe` est dérivé de
l'empreinte, non de la clé : il ne contient aucun fragment du secret.

### `GET /api/v1/stations/{code}/cles` · administrateur
Liste sans la valeur en clair.

### `DELETE /api/v1/stations/{code}/cles/{id}` · administrateur
Révocation. Les envois suivants reçoivent `403 API_KEY_REVOQUEE`.

## 4. Mesures

### `POST /api/v1/mesures` · clé capteur

Quota : 120 mesures par minute et par clé.

```json
{ "horodatage": "2026-12-10T08:00:00Z",
  "temperature": 18.4, "humidite": 62.0,
  "pm25": 21.5, "pm10": 38.0, "no2": 27.3, "o3": 54.1, "co": 0.6 }
```

| Champ | Unité | Plage plausible | Obligatoire |
|---|---|---|---|
| `horodatage` | ISO 8601 | pas plus de 5 min dans le futur, pas plus de 365 jours dans le passé | oui |
| `station_code` | — | doit correspondre à la station de la clé | non |
| `temperature` | °C | −40 à 60 | non |
| `humidite` | % | 0 à 100 | non |
| `pm25` | µg/m³ | 0 à 1000 | au moins un polluant |
| `pm10` | µg/m³ | 0 à 2000 | au moins un polluant |
| `no2` | µg/m³ | 0 à 1000 | au moins un polluant |
| `o3` | µg/m³ | 0 à 800 | au moins un polluant |
| `co` | mg/m³ | 0 à 100 | au moins un polluant |

Tout champ non listé est refusé (`extra="forbid"`). Un fuseau horaire est
accepté et normalisé en UTC.

Réponse `201` :
```json
{ "success": true,
  "data": {
    "mesure": { "id": 1345, "station_code": "STA-RBT-01",
                "horodatage": "2026-12-10T08:00:00",
                "pm25": 21.5, "aqi": 75, "aqi_classe": "degrade",
                "statut": "ok", "score_anomalie": -0.0412,
                "methode_anomalie": "isolation_forest+score_z_robuste",
                "details": { "aqi": {...}, "depassements": [], "anomalie": {...} } },
    "depassements": [
      { "indicateur": "pm25", "libelle": "Particules fines PM2.5",
        "valeur": 21.5, "seuil": 15.0, "unite": "ug/m3",
        "severite": "information", "source": "OMS 2021 (moyenne 24 h : 15 ug/m3)" }
    ],
    "anomalie": { "est_anomalie": false, "score": -0.0412,
                  "methode": "isolation_forest+score_z_robuste",
                  "confiance": "indeterminee",
                  "indicateurs_suspects": [],
                  "limites": ["...", "..."] },
    "alertes_creees": []
  },
  "message": "Mesure enregistree et analysee" }
```

`statut` : `ok` · `anomalie` · `depassement`. Un dépassement de niveau
*information* est consigné dans `depassements` mais ne déclasse pas la mesure
et n'ouvre pas d'alerte.

### `POST /api/v1/mesures/lot` · clé capteur

```json
{ "mesures": [ { "horodatage": "...", "pm25": 12.0 }, { "...": "..." } ] }
```

Traitement **ligne à ligne** avec un point de sauvegarde par ligne : une ligne
en erreur n'annule pas les lignes déjà acceptées. Limite : 500 mesures.

```json
{ "success": true,
  "data": { "soumises": 4, "acceptees": 3, "rejetees": 1,
            "ids_mesures": [1346, 1347, 1348],
            "alertes_creees": [32],
            "erreurs": [ { "index": 2, "horodatage": "2026-12-10T06:00:00",
                           "code": "MESURE_DUPLIQUEE", "message": "..." } ] },
  "message": "Lot traite" }
```

### `GET /api/v1/mesures` · opérateur

| Paramètre | Défaut | Description |
|---|---|---|
| `station_code` | — | code de station ; inconnu → `404` |
| `debut`, `fin` | — | bornes ISO 8601 sur l'horodatage ; `debut > fin` → `422` |
| `statut` | — | `ok` \| `anomalie` \| `depassement` |
| `page` | 1 | ≥ 1 |
| `taille_page` | 50 | 1 à 500 |

Réponse : `{ "mesures": [...], "pagination": { "page", "taille_page", "total", "total_pages" } }`

### `GET /api/v1/mesures/{id}` · opérateur
Fiche complète, avec l'analyse telle qu'elle était à l'ingestion.

## 5. Alertes

### `GET /api/v1/alertes` · opérateur
Paramètres : `station_code`, `statut` (`ouverte` | `acquittee` | `cloturee`),
`severite` (`information` | `alerte` | `critique`), `type` (`seuil` | `anomalie`),
`debut`, `fin`, `page`, `taille_page`.

### `GET /api/v1/alertes/{id}` · opérateur

### `PATCH /api/v1/alertes/{id}` · opérateur
```json
{ "action": "acquitter", "commentaire": "Verification capteur planifiee" }
```
`action` ∈ `acquitter` | `cloturer`. Transitions autorisées :

| Statut courant | Actions possibles |
|---|---|
| `ouverte` | `acquitter`, `cloturer` |
| `acquittee` | `cloturer` |
| `cloturee` | aucune |

Sinon `409 TRANSITION_INTERDITE`, avec `details[0]` contenant le statut courant
et les actions encore possibles.

## 6. Prévisions

### `POST /api/v1/previsions` · opérateur
```json
{ "station_code": "STA-RBT-01", "indicateur": "pm25", "horizon_heures": 12 }
```
`horizon_heures` : 1 à 72.

```json
{ "success": true,
  "data": { "station_code": "STA-RBT-01", "indicateur": "pm25",
            "unite": "ug/m3", "horizon_heures": 12,
            "methode": "ridge_lags_1_2_3_24_moyenne_glissante_heure_cyclique",
            "fiabilite": "moyenne",
            "previsions": [ { "horodatage": "2026-12-10T20:00:00",
                              "valeur_prevue": 38.001 } ],
            "metriques": { "mae": 3.7724, "rmse": 4.5693,
                           "mape_pourcent": 18.59, "n_test": 63,
                           "separation": "chronologique (20 % les plus recents)" },
            "limites": [ "...", "...", "..." ] },
  "message": "Prevision calculee. Les valeurs sont des estimations, non des garanties." }
```

## 7. Indicateurs et référentiels

### `GET /api/v1/indicateurs` · opérateur
Paramètres : `station_code`, `debut`, `fin`.

Structure retournée : `periode`, `synthese` (nombre de stations et de mesures,
indice moyen du réseau, station la plus dégradée, répartition par statut, taux
d'anomalie), `alertes` (par statut et par sévérité), `par_station` (moyennes et
maximums par indicateur), `serie_horaire` (moyennes horaires pour les courbes),
`unites`.

### `GET /api/v1/seuils` · public
Plages plausibles, seuils métier, unités et source de chaque indicateur, plus
les classes de l'indice. C'est la source unique utilisée par l'interface pour
afficher les seuils et les unités.

### `GET /api/v1/modele` · opérateur
Méthode, état d'entraînement, nombre d'échantillons, hyperparamètres.

### `POST /api/v1/modele/reentrainer` · administrateur
Réentraîne le détecteur sur l'historique disponible.

### `GET /api/v1/journal` · administrateur
Paramètre `limite` (1 à 1000). Opérations sensibles, sans aucun secret.

### `GET /api/v1/sante` · public
Disponibilité de la base et du service intelligent.
