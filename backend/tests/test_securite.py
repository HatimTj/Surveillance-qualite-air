"""Tests de securite : authentification, roles, cles capteur, quotas."""
from __future__ import annotations

from backend.app.config import settings
from backend.app.rate_limit import reset_rate_limits
from backend.app.security import hash_password, verify_password
from backend.tests.utils import instant, mesure_nominale, poster_mesure


# --- Hachage ------------------------------------------------------------- #
def test_mot_de_passe_jamais_stocke_en_clair():
    empreinte = hash_password("MotDePasse#2026")
    assert "MotDePasse#2026" not in empreinte
    assert empreinte.startswith("pbkdf2_sha256$")
    assert verify_password("MotDePasse#2026", empreinte)
    assert not verify_password("mauvais", empreinte)


def test_deux_empreintes_du_meme_mot_de_passe_sont_distinctes():
    assert hash_password("identique") != hash_password("identique")


# --- Authentification ---------------------------------------------------- #
def test_connexion_valide_retourne_un_jeton(client):
    reponse = client.post(
        "/api/v1/auth/login",
        json={"username": "operateur_test", "password": "OperateurTest#2026"},
    )
    assert reponse.status_code == 200
    donnees = reponse.json()["data"]
    assert donnees["role"] == "operateur"
    assert donnees["token_type"] == "bearer"
    assert donnees["expires_in"] > 0


def test_mauvais_mot_de_passe_retourne_401(client):
    reponse = client.post(
        "/api/v1/auth/login",
        json={"username": "operateur_test", "password": "MauvaisMotDePasse#1"},
    )
    assert reponse.status_code == 401
    assert reponse.json()["error"]["code"] == "IDENTIFIANTS_INVALIDES"


def test_compte_inexistant_retourne_le_meme_message(client):
    reponse = client.post(
        "/api/v1/auth/login", json={"username": "inconnu_xyz", "password": "quelconque"}
    )
    assert reponse.status_code == 401
    # Message non discriminant : on ne revele pas l'existence du compte.
    assert reponse.json()["error"]["code"] == "IDENTIFIANTS_INVALIDES"


def test_acces_refuse_sans_jeton(client):
    reponse = client.get("/api/v1/stations")
    assert reponse.status_code == 401
    assert reponse.json()["error"]["code"] == "UNAUTHORIZED"


def test_acces_refuse_avec_jeton_invalide(client):
    reponse = client.get("/api/v1/stations", headers={"Authorization": "Bearer jeton.bidon.xxx"})
    assert reponse.status_code == 401


def test_jeton_expire_refuse(client):
    from backend.app.security import create_access_token

    jeton, _ = create_access_token("operateur_test", "operateur", expires_minutes=-1)
    reponse = client.get("/api/v1/stations", headers={"Authorization": f"Bearer {jeton}"})
    assert reponse.status_code == 401


# --- Roles --------------------------------------------------------------- #
def test_operateur_ne_peut_pas_creer_de_station(client, entetes_operateur):
    reponse = client.post(
        "/api/v1/stations",
        headers=entetes_operateur,
        json={"code": "TST-ROLE-01", "nom": "Interdite", "zone": "Zone"},
    )
    assert reponse.status_code == 403
    assert reponse.json()["error"]["code"] == "FORBIDDEN"


def test_operateur_ne_peut_pas_consulter_le_journal(client, entetes_operateur):
    assert client.get("/api/v1/journal", headers=entetes_operateur).status_code == 403


def test_administrateur_peut_consulter_le_journal(client, entetes_admin):
    reponse = client.get("/api/v1/journal", headers=entetes_admin)
    assert reponse.status_code == 200
    assert isinstance(reponse.json()["data"], list)


def test_journal_ne_contient_aucun_secret(client, entetes_admin, station):
    client.post(
        f"/api/v1/stations/{station['code']}/cles",
        headers=entetes_admin,
        json={"libelle": "Capteur journalise"},
    )
    entrees = client.get("/api/v1/journal", headers=entetes_admin).json()["data"]
    texte = " ".join(f"{e['action']} {e['ressource']} {e['detail']}" for e in entrees)
    # Aucun fragment de cle en clair : le journal ne cite que l'identifiant
    # public derive du hachage.
    assert "aqs_" not in texte
    assert "OperateurTest#2026" not in texte
    assert "AdminTest#2026" not in texte


# --- Cles capteur -------------------------------------------------------- #
def test_mesure_refusee_sans_cle(client):
    reponse = client.post("/api/v1/mesures", json=mesure_nominale())
    assert reponse.status_code == 401
    assert reponse.json()["error"]["code"] == "API_KEY_MANQUANTE"


def test_cle_capteur_inconnue_refusee(client):
    reponse = client.post(
        "/api/v1/mesures", headers={"X-API-Key": "aqs_inconnue_000"}, json=mesure_nominale()
    )
    assert reponse.status_code == 401
    assert reponse.json()["error"]["code"] == "API_KEY_INVALIDE"


def test_jeton_utilisateur_ne_vaut_pas_cle_capteur(client, entetes_operateur):
    reponse = client.post("/api/v1/mesures", headers=entetes_operateur, json=mesure_nominale())
    assert reponse.status_code == 401


def test_cle_revoquee_refusee(client, entetes_admin, station, cle_capteur):
    cles = client.get(f"/api/v1/stations/{station['code']}/cles", headers=entetes_admin).json()["data"]
    identifiant = cles[0]["id"]
    assert (
        client.delete(
            f"/api/v1/stations/{station['code']}/cles/{identifiant}", headers=entetes_admin
        ).status_code
        == 200
    )
    reponse = client.post("/api/v1/mesures", headers={"X-API-Key": cle_capteur}, json=mesure_nominale())
    assert reponse.status_code == 403
    assert reponse.json()["error"]["code"] == "API_KEY_REVOQUEE"


def test_cle_ne_peut_pas_ecrire_sur_une_autre_station(client, entetes_capteur):
    reponse = client.post(
        "/api/v1/mesures",
        headers=entetes_capteur,
        json=mesure_nominale(station_code="STA-AUTRE-99"),
    )
    assert reponse.status_code == 403
    assert reponse.json()["error"]["code"] == "STATION_NON_AUTORISEE"


def test_cle_capteur_stockee_hachee(db, client, entetes_admin, station, cle_capteur):
    from backend.repositories import stations as repo_stations

    cles = repo_stations.lister_cles(db, repo_stations.get_by_code(db, station["code"]))
    assert cles, "la cle doit exister en base"
    assert all(cle_capteur not in c.cle_hash for c in cles)
    assert all(len(c.cle_hash) == 64 for c in cles)  # SHA-256 hexadecimal


# --- Quotas -------------------------------------------------------------- #
def test_quota_capteur_depasse_retourne_429(client, entetes_capteur, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_sensor", 3)
    monkeypatch.setattr(settings, "rate_limit_sensor_window", 60)
    reset_rate_limits()

    codes = [
        poster_mesure(client, entetes_capteur, horodatage=instant(1 + i)).status_code
        for i in range(5)
    ]
    assert 429 in codes, f"aucun refus de quota : {codes}"
    refus = client.post("/api/v1/mesures", headers=entetes_capteur, json=mesure_nominale())
    assert refus.status_code == 429
    corps = refus.json()
    assert corps["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert corps["error"]["details"][0]["retry_after_secondes"] >= 1


def test_quota_connexion_depasse_retourne_429(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login", 3)
    monkeypatch.setattr(settings, "rate_limit_login_window", 60)
    reset_rate_limits()

    codes = []
    for _ in range(6):
        codes.append(
            client.post(
                "/api/v1/auth/login", json={"username": "operateur_test", "password": "faux"}
            ).status_code
        )
    assert 429 in codes, f"la protection anti-force-brute n'a pas declenche : {codes}"
