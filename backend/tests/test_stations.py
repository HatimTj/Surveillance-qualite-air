"""Gestion des stations et des cles capteur."""
from __future__ import annotations


def test_creation_et_consultation(client, entetes_admin, compteur):
    code = f"STA-NEW-{compteur}"
    creation = client.post(
        "/api/v1/stations",
        headers=entetes_admin,
        json={"code": code, "nom": "Nouvelle station", "zone": "Zone nord", "latitude": 34.1},
    )
    assert creation.status_code == 201
    assert creation.json()["data"]["etat"] == "active"

    lecture = client.get(f"/api/v1/stations/{code}", headers=entetes_admin)
    assert lecture.status_code == 200
    assert lecture.json()["data"]["nom"] == "Nouvelle station"


def test_code_duplique_refuse(client, entetes_admin, station):
    doublon = client.post(
        "/api/v1/stations",
        headers=entetes_admin,
        json={"code": station["code"], "nom": "Doublon", "zone": "Zone"},
    )
    assert doublon.status_code == 409
    assert doublon.json()["error"]["code"] == "STATION_EXISTANTE"


def test_code_mal_forme_refuse(client, entetes_admin):
    reponse = client.post(
        "/api/v1/stations",
        headers=entetes_admin,
        json={"code": "a b/c!", "nom": "Invalide", "zone": "Zone"},
    )
    assert reponse.status_code == 422


def test_coordonnees_hors_bornes_refusees(client, entetes_admin, compteur):
    reponse = client.post(
        "/api/v1/stations",
        headers=entetes_admin,
        json={
            "code": f"STA-GEO-{compteur}",
            "nom": "Hors monde",
            "zone": "Zone",
            "latitude": 120.0,
            "longitude": -400.0,
        },
    )
    assert reponse.status_code == 422


def test_modification_partielle(client, entetes_admin, station):
    reponse = client.patch(
        f"/api/v1/stations/{station['code']}",
        headers=entetes_admin,
        json={"etat": "maintenance"},
    )
    assert reponse.status_code == 200
    donnees = reponse.json()["data"]
    assert donnees["etat"] == "maintenance"
    assert donnees["nom"] == station["nom"]  # champs non fournis inchanges


def test_modification_vide_refusee(client, entetes_admin, station):
    reponse = client.patch(f"/api/v1/stations/{station['code']}", headers=entetes_admin, json={})
    assert reponse.status_code == 422
    assert reponse.json()["error"]["code"] == "AUCUNE_MODIFICATION"


def test_station_inconnue_retourne_404(client, entetes_admin):
    assert client.get("/api/v1/stations/INEXISTANTE", headers=entetes_admin).status_code == 404
    assert (
        client.patch(
            "/api/v1/stations/INEXISTANTE", headers=entetes_admin, json={"etat": "active"}
        ).status_code
        == 404
    )


def test_filtre_par_etat(client, entetes_admin, station):
    client.patch(
        f"/api/v1/stations/{station['code']}", headers=entetes_admin, json={"etat": "inactive"}
    )
    inactives = client.get(
        "/api/v1/stations", headers=entetes_admin, params={"etat": "inactive"}
    ).json()["data"]
    assert station["code"] in {s["code"] for s in inactives}
    actives = client.get(
        "/api/v1/stations", headers=entetes_admin, params={"etat": "active"}
    ).json()["data"]
    assert station["code"] not in {s["code"] for s in actives}


def test_filtre_etat_invalide_refuse(client, entetes_admin):
    assert (
        client.get("/api/v1/stations", headers=entetes_admin, params={"etat": "zzz"}).status_code
        == 422
    )


def test_cle_affichee_une_seule_fois(client, entetes_admin, station):
    creation = client.post(
        f"/api/v1/stations/{station['code']}/cles",
        headers=entetes_admin,
        json={"libelle": "Capteur A"},
    )
    assert creation.status_code == 201
    donnees = creation.json()["data"]
    assert donnees["cle"].startswith(f"aqs_{station['code'].lower()}_")
    # L'identifiant public est derive du hachage : il ne contient aucun
    # fragment de la cle en clair.
    assert donnees["prefixe"] not in donnees["cle"]
    assert len(donnees["prefixe"]) == 12

    listing = client.get(
        f"/api/v1/stations/{station['code']}/cles", headers=entetes_admin
    ).json()["data"]
    assert all("cle" not in entree for entree in listing), "la cle ne doit jamais etre relistee"
    assert listing[0]["prefixe"] == donnees["prefixe"]


def test_revocation_idempotente_refusee(client, entetes_admin, station, cle_capteur):
    cles = client.get(
        f"/api/v1/stations/{station['code']}/cles", headers=entetes_admin
    ).json()["data"]
    identifiant = cles[0]["id"]
    assert (
        client.delete(
            f"/api/v1/stations/{station['code']}/cles/{identifiant}", headers=entetes_admin
        ).status_code
        == 200
    )
    seconde = client.delete(
        f"/api/v1/stations/{station['code']}/cles/{identifiant}", headers=entetes_admin
    )
    assert seconde.status_code == 409
    assert seconde.json()["error"]["code"] == "CLE_DEJA_REVOQUEE"


def test_cle_inconnue_retourne_404(client, entetes_admin, station):
    assert (
        client.delete(
            f"/api/v1/stations/{station['code']}/cles/999999", headers=entetes_admin
        ).status_code
        == 404
    )


def test_creation_de_compte_par_administrateur(client, entetes_admin, compteur):
    nom = f"agent_{compteur}"
    creation = client.post(
        "/api/v1/auth/utilisateurs",
        headers=entetes_admin,
        json={"username": nom, "password": "MotDePasse#2026", "role": "operateur"},
    )
    assert creation.status_code == 201
    connexion = client.post(
        "/api/v1/auth/login", json={"username": nom, "password": "MotDePasse#2026"}
    )
    assert connexion.status_code == 200
    assert connexion.json()["data"]["role"] == "operateur"


def test_mot_de_passe_trop_court_refuse(client, entetes_admin, compteur):
    reponse = client.post(
        "/api/v1/auth/utilisateurs",
        headers=entetes_admin,
        json={"username": f"faible_{compteur}", "password": "123", "role": "operateur"},
    )
    assert reponse.status_code == 422


def test_role_inconnu_refuse(client, entetes_admin, compteur):
    reponse = client.post(
        "/api/v1/auth/utilisateurs",
        headers=entetes_admin,
        json={"username": f"role_{compteur}", "password": "MotDePasse#2026", "role": "superviseur"},
    )
    assert reponse.status_code == 422


def test_profil_du_compte_connecte(client, entetes_operateur):
    donnees = client.get("/api/v1/auth/me", headers=entetes_operateur).json()["data"]
    assert donnees["username"] == "operateur_test"
    assert donnees["role"] == "operateur"
