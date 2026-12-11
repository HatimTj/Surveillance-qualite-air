"""Collecte des mesures : cas nominal, validation, horodatage, doublons, lots."""
from __future__ import annotations

from datetime import timedelta

import pytest

from backend.tests.utils import instant, mesure_nominale, poster_mesure


def test_mesure_valide_est_enregistree_et_analysee(client, entetes_capteur, station):
    reponse = poster_mesure(client, entetes_capteur, horodatage=instant(2))
    assert reponse.status_code == 201, reponse.text
    donnees = reponse.json()["data"]
    mesure = donnees["mesure"]
    assert mesure["station_code"] == station["code"]
    assert mesure["aqi"] is not None
    assert mesure["aqi_classe"] in {
        "bon", "moyen", "degrade", "mauvais", "tres mauvais", "extremement mauvais"
    }
    assert mesure["statut"] in {"ok", "anomalie", "depassement"}
    # Le resultat du modele est toujours accompagne de ses limites.
    assert donnees["anomalie"]["limites"]
    assert "confiance" in donnees["anomalie"]


def test_mesure_sans_indicateur_de_pollution_refusee(client, entetes_capteur):
    reponse = client.post(
        "/api/v1/mesures",
        headers=entetes_capteur,
        json={"horodatage": instant(1).isoformat() + "Z", "temperature": 18.0, "humidite": 60.0},
    )
    assert reponse.status_code == 422
    assert reponse.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "champ,valeur",
    [
        ("humidite", 142.0),      # au-dela de 100 %
        ("humidite", -5.0),
        ("temperature", 95.0),    # au-dela de la plage capteur
        ("pm25", -3.0),           # concentration negative
        ("pm10", 9999.0),
        ("co", 250.0),
    ],
)
def test_valeur_hors_plage_plausible_refusee(client, entetes_capteur, champ, valeur):
    reponse = client.post(
        "/api/v1/mesures",
        headers=entetes_capteur,
        json=mesure_nominale(instant(3), **{champ: valeur}),
    )
    assert reponse.status_code == 422, reponse.text
    corps = reponse.json()
    assert corps["success"] is False
    assert champ in str(corps["error"]["details"])


def test_type_de_donnee_incorrect_refuse(client, entetes_capteur):
    reponse = client.post(
        "/api/v1/mesures", headers=entetes_capteur, json=mesure_nominale(instant(3), pm25="beaucoup")
    )
    assert reponse.status_code == 422


def test_champ_inconnu_refuse(client, entetes_capteur):
    charge = mesure_nominale(instant(3))
    charge["champ_imprevu"] = 1
    reponse = client.post("/api/v1/mesures", headers=entetes_capteur, json=charge)
    assert reponse.status_code == 422


def test_horodatage_dans_le_futur_refuse(client, entetes_capteur):
    reponse = client.post(
        "/api/v1/mesures", headers=entetes_capteur, json=mesure_nominale(instant(-48))
    )
    assert reponse.status_code == 422
    assert "futur" in str(reponse.json()["error"]["details"]).lower()


def test_horodatage_trop_ancien_refuse(client, entetes_capteur):
    reponse = client.post(
        "/api/v1/mesures", headers=entetes_capteur, json=mesure_nominale(instant(24 * 400))
    )
    assert reponse.status_code == 422
    assert "ancien" in str(reponse.json()["error"]["details"]).lower()


def test_horodatage_mal_forme_refuse(client, entetes_capteur):
    charge = mesure_nominale()
    charge["horodatage"] = "32/13/2026 99:99"
    reponse = client.post("/api/v1/mesures", headers=entetes_capteur, json=charge)
    assert reponse.status_code == 422


def test_horodatage_avec_fuseau_est_normalise_en_utc(client, entetes_capteur):
    horodatage = instant(5)
    premiere = client.post(
        "/api/v1/mesures", headers=entetes_capteur, json=mesure_nominale(horodatage)
    )
    assert premiere.status_code == 201
    # Le meme instant exprime en UTC+02:00 doit etre reconnu comme un doublon.
    decale = (horodatage + timedelta(hours=2)).isoformat() + "+02:00"
    charge = mesure_nominale()
    charge["horodatage"] = decale
    seconde = client.post("/api/v1/mesures", headers=entetes_capteur, json=charge)
    assert seconde.status_code == 409
    assert seconde.json()["error"]["code"] == "MESURE_DUPLIQUEE"


def test_doublon_station_horodatage_refuse(client, entetes_capteur):
    horodatage = instant(6)
    assert poster_mesure(client, entetes_capteur, horodatage=horodatage).status_code == 201
    doublon = poster_mesure(client, entetes_capteur, horodatage=horodatage, pm25=12.0)
    assert doublon.status_code == 409
    assert doublon.json()["error"]["code"] == "MESURE_DUPLIQUEE"


def test_station_inactive_refuse_les_mesures(client, entetes_admin, station, entetes_capteur):
    assert (
        client.patch(
            f"/api/v1/stations/{station['code']}", headers=entetes_admin, json={"etat": "inactive"}
        ).status_code
        == 200
    )
    reponse = poster_mesure(client, entetes_capteur, horodatage=instant(7))
    assert reponse.status_code == 403
    assert reponse.json()["error"]["code"] == "STATION_INACTIVE"


def test_station_en_maintenance_accepte_les_mesures(client, entetes_admin, station, entetes_capteur):
    client.patch(
        f"/api/v1/stations/{station['code']}", headers=entetes_admin, json={"etat": "maintenance"}
    )
    assert poster_mesure(client, entetes_capteur, horodatage=instant(8)).status_code == 201


# --- Traitement en lot --------------------------------------------------- #
def test_lot_mixte_accepte_les_lignes_valides_et_rapporte_les_erreurs(client, entetes_capteur):
    lot = {
        "mesures": [
            mesure_nominale(instant(20)),
            mesure_nominale(instant(21)),
            mesure_nominale(instant(20)),            # doublon de la premiere
            mesure_nominale(instant(22), pm25=11.0),
        ]
    }
    reponse = client.post("/api/v1/mesures/lot", headers=entetes_capteur, json=lot)
    assert reponse.status_code == 200, reponse.text
    donnees = reponse.json()["data"]
    assert donnees["soumises"] == 4
    assert donnees["acceptees"] == 3
    assert donnees["rejetees"] == 1
    assert donnees["erreurs"][0]["code"] == "MESURE_DUPLIQUEE"
    # Les lignes valides ne sont pas perdues a cause de la ligne en erreur.
    assert len(donnees["ids_mesures"]) == 3


def test_lot_vide_refuse(client, entetes_capteur):
    reponse = client.post("/api/v1/mesures/lot", headers=entetes_capteur, json={"mesures": []})
    assert reponse.status_code == 422


def test_lot_trop_volumineux_refuse(client, entetes_capteur):
    lot = {"mesures": [mesure_nominale(instant(100 + i)) for i in range(600)]}
    reponse = client.post("/api/v1/mesures/lot", headers=entetes_capteur, json=lot)
    assert reponse.status_code == 422  # borne max_length du schema


# --- Consultation -------------------------------------------------------- #
def test_recherche_par_station_et_periode(client, entetes_operateur, entetes_capteur, station):
    for decalage in (30, 31, 32):
        poster_mesure(client, entetes_capteur, horodatage=instant(decalage))

    reponse = client.get(
        "/api/v1/mesures",
        headers=entetes_operateur,
        params={
            "station_code": station["code"],
            "debut": instant(33).isoformat(),
            "fin": instant(29).isoformat(),
            "taille_page": 10,
        },
    )
    assert reponse.status_code == 200
    donnees = reponse.json()["data"]
    assert donnees["pagination"]["total"] >= 3
    assert all(m["station_code"] == station["code"] for m in donnees["mesures"])


def test_pagination_coherente(client, entetes_operateur, entetes_capteur):
    for decalage in range(40, 46):
        poster_mesure(client, entetes_capteur, horodatage=instant(decalage))
    page1 = client.get(
        "/api/v1/mesures", headers=entetes_operateur, params={"page": 1, "taille_page": 2}
    ).json()["data"]
    page2 = client.get(
        "/api/v1/mesures", headers=entetes_operateur, params={"page": 2, "taille_page": 2}
    ).json()["data"]
    assert len(page1["mesures"]) == 2
    assert page1["pagination"]["taille_page"] == 2
    ids1 = {m["id"] for m in page1["mesures"]}
    ids2 = {m["id"] for m in page2["mesures"]}
    assert not ids1 & ids2, "les pages ne doivent pas se chevaucher"


def test_periode_incoherente_refusee(client, entetes_operateur):
    reponse = client.get(
        "/api/v1/mesures",
        headers=entetes_operateur,
        params={"debut": instant(1).isoformat(), "fin": instant(10).isoformat()},
    )
    assert reponse.status_code == 422
    assert reponse.json()["error"]["code"] == "PERIODE_INVALIDE"


def test_station_inconnue_dans_la_recherche_retourne_404(client, entetes_operateur):
    reponse = client.get(
        "/api/v1/mesures", headers=entetes_operateur, params={"station_code": "INEXISTANTE"}
    )
    assert reponse.status_code == 404
    assert reponse.json()["error"]["code"] == "STATION_INCONNUE"


def test_mesure_inexistante_retourne_404(client, entetes_operateur):
    reponse = client.get("/api/v1/mesures/999999", headers=entetes_operateur)
    assert reponse.status_code == 404
    assert reponse.json()["error"]["code"] == "MESURE_INCONNUE"
