"""Agregats du tableau de bord, prevision exposee par l'API, etat du modele."""
from __future__ import annotations

from backend.tests.utils import instant, poster_mesure


def test_agregation_par_station_et_periode(client, entetes_capteur, entetes_operateur, station):
    valeurs = [8.0, 12.0, 16.0]
    for index, pm25 in enumerate(valeurs):
        assert (
            poster_mesure(
                client, entetes_capteur, horodatage=instant(200 + index), pm25=pm25
            ).status_code
            == 201
        )

    reponse = client.get(
        "/api/v1/indicateurs",
        headers=entetes_operateur,
        params={
            "station_code": station["code"],
            "debut": instant(203).isoformat(),
            "fin": instant(199).isoformat(),
        },
    )
    assert reponse.status_code == 200
    donnees = reponse.json()["data"]

    ligne = next(s for s in donnees["par_station"] if s["station_code"] == station["code"])
    assert ligne["nb_mesures"] == len(valeurs)
    # Moyenne exacte sur un jeu connu : (8 + 12 + 16) / 3 = 12.0
    assert ligne["pm25_moyen"] == 12.0
    assert ligne["pm25_max"] == 16.0
    assert donnees["synthese"]["nb_mesures"] == len(valeurs)
    assert donnees["unites"]["pm25"] == "ug/m3"
    assert donnees["serie_horaire"], "la serie horaire alimente les courbes du tableau de bord"


def test_repartition_par_statut_coherente(client, entetes_capteur, entetes_operateur, station):
    poster_mesure(client, entetes_capteur, horodatage=instant(210))
    poster_mesure(client, entetes_capteur, horodatage=instant(211), pm25=140.0)

    donnees = client.get(
        "/api/v1/indicateurs", headers=entetes_operateur, params={"station_code": station["code"]}
    ).json()["data"]
    statuts = donnees["synthese"]["mesures_par_statut"]
    assert sum(statuts.values()) == donnees["synthese"]["nb_mesures"]
    assert statuts["depassement"] >= 1


def test_periode_sans_donnee_retourne_des_agregats_vides(client, entetes_operateur, station):
    donnees = client.get(
        "/api/v1/indicateurs",
        headers=entetes_operateur,
        params={
            "station_code": station["code"],
            "debut": instant(24 * 300).isoformat(),
            "fin": instant(24 * 299).isoformat(),
        },
    ).json()["data"]
    ligne = next(s for s in donnees["par_station"] if s["station_code"] == station["code"])
    assert ligne["nb_mesures"] == 0
    assert ligne["pm25_moyen"] is None


def test_indicateurs_refuses_sans_jeton(client):
    assert client.get("/api/v1/indicateurs").status_code == 401


def test_etat_du_modele_expose_sa_methode(client, entetes_operateur):
    donnees = client.get("/api/v1/modele", headers=entetes_operateur).json()["data"]
    assert "IsolationForest" in donnees["methode"]
    assert "features" in donnees


def test_reentrainement_reserve_a_l_administrateur(client, entetes_operateur, entetes_admin):
    assert client.post("/api/v1/modele/reentrainer", headers=entetes_operateur).status_code == 403
    reponse = client.post("/api/v1/modele/reentrainer", headers=entetes_admin)
    assert reponse.status_code == 200
    assert "n_echantillons" in reponse.json()["data"]


# --- Prevision via l'API -------------------------------------------------- #
def test_prevision_sur_historique_vide_retourne_409(client, entetes_operateur, station):
    reponse = client.post(
        "/api/v1/previsions",
        headers=entetes_operateur,
        json={"station_code": station["code"], "indicateur": "pm25", "horizon_heures": 6},
    )
    assert reponse.status_code == 409
    assert reponse.json()["error"]["code"] in {"HISTORIQUE_VIDE", "PREVISION_IMPOSSIBLE"}


def test_prevision_sur_historique_charge(client, entetes_capteur, entetes_operateur, station):
    for index in range(30):
        poster_mesure(
            client, entetes_capteur, horodatage=instant(300 + index), pm25=10.0 + (index % 5)
        )
    reponse = client.post(
        "/api/v1/previsions",
        headers=entetes_operateur,
        json={"station_code": station["code"], "indicateur": "pm25", "horizon_heures": 6},
    )
    assert reponse.status_code == 200, reponse.text
    donnees = reponse.json()["data"]
    assert len(donnees["previsions"]) == 6
    assert donnees["unite"] == "ug/m3"
    assert donnees["limites"]
    assert donnees["fiabilite"] in {"bonne", "moyenne", "faible", "indeterminee"}


def test_prevision_station_inconnue_retourne_404(client, entetes_operateur):
    reponse = client.post(
        "/api/v1/previsions",
        headers=entetes_operateur,
        json={"station_code": "INEXISTANTE", "indicateur": "pm25", "horizon_heures": 6},
    )
    assert reponse.status_code == 404


def test_prevision_indicateur_inconnu_refusee(client, entetes_operateur, station):
    reponse = client.post(
        "/api/v1/previsions",
        headers=entetes_operateur,
        json={"station_code": station["code"], "indicateur": "radon", "horizon_heures": 6},
    )
    assert reponse.status_code == 422


def test_prevision_horizon_hors_bornes_refusee(client, entetes_operateur, station):
    for horizon in (0, 500):
        reponse = client.post(
            "/api/v1/previsions",
            headers=entetes_operateur,
            json={"station_code": station["code"], "indicateur": "pm25", "horizon_heures": horizon},
        )
        assert reponse.status_code == 422
