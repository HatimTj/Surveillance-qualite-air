"""Alertes : declenchement, cycle de vie, transitions interdites, historique."""
from __future__ import annotations

from backend.tests.utils import instant, poster_mesure


def _ouvrir_alerte_de_seuil(client, entetes_capteur, decalage: float = 50.0) -> dict:
    """Mesure provoquant un depassement critique de PM2.5 (seuil 75 ug/m3)."""
    reponse = poster_mesure(
        client, entetes_capteur, horodatage=instant(decalage), pm25=120.0, pm10=180.0
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["data"]


def test_depassement_de_seuil_ouvre_une_alerte(client, entetes_capteur, entetes_operateur, station):
    donnees = _ouvrir_alerte_de_seuil(client, entetes_capteur, 50)
    assert donnees["mesure"]["statut"] == "depassement"
    assert donnees["alertes_creees"], "un depassement critique doit ouvrir une alerte"
    severites = [d["severite"] for d in donnees["depassements"]]
    assert "critique" in severites

    identifiant = donnees["alertes_creees"][0]
    alerte = client.get(f"/api/v1/alertes/{identifiant}", headers=entetes_operateur).json()["data"]
    assert alerte["type"] == "seuil"
    assert alerte["statut"] == "ouverte"
    assert alerte["station_code"] == station["code"]
    assert alerte["unite"] == "ug/m3"
    assert alerte["seuil"] == 75.0


def test_mesure_conforme_n_ouvre_pas_d_alerte_de_seuil(client, entetes_capteur):
    donnees = poster_mesure(client, entetes_capteur, horodatage=instant(51)).json()["data"]
    assert donnees["depassements"] == []
    assert donnees["mesure"]["statut"] in {"ok", "anomalie"}


def test_alertes_en_rafale_sont_regroupees(client, entetes_capteur, entetes_operateur, station):
    premiere = _ouvrir_alerte_de_seuil(client, entetes_capteur, 60)
    identifiant = premiere["alertes_creees"][0]
    # Seconde mesure degradee dans la meme heure : pas de nouvelle alerte.
    seconde = poster_mesure(
        client, entetes_capteur, horodatage=instant(59.5), pm25=130.0
    ).json()["data"]
    assert seconde["alertes_creees"] == []

    alerte = client.get(f"/api/v1/alertes/{identifiant}", headers=entetes_operateur).json()["data"]
    assert alerte["occurrences"] >= 2


def test_acquittement_puis_cloture(client, entetes_capteur, entetes_operateur):
    identifiant = _ouvrir_alerte_de_seuil(client, entetes_capteur, 70)["alertes_creees"][0]

    acquittement = client.patch(
        f"/api/v1/alertes/{identifiant}",
        headers=entetes_operateur,
        json={"action": "acquitter", "commentaire": "Verification capteur planifiee"},
    )
    assert acquittement.status_code == 200
    alerte = acquittement.json()["data"]
    assert alerte["statut"] == "acquittee"
    assert alerte["acquittee_par"] == "operateur_test"
    assert alerte["acquittee_le"] is not None
    assert alerte["commentaire"] == "Verification capteur planifiee"

    cloture = client.patch(
        f"/api/v1/alertes/{identifiant}", headers=entetes_operateur, json={"action": "cloturer"}
    )
    assert cloture.status_code == 200
    assert cloture.json()["data"]["statut"] == "cloturee"
    assert cloture.json()["data"]["cloturee_par"] == "operateur_test"


def test_cloture_directe_renseigne_l_acquittement(client, entetes_capteur, entetes_operateur):
    identifiant = _ouvrir_alerte_de_seuil(client, entetes_capteur, 75)["alertes_creees"][0]
    alerte = client.patch(
        f"/api/v1/alertes/{identifiant}", headers=entetes_operateur, json={"action": "cloturer"}
    ).json()["data"]
    assert alerte["statut"] == "cloturee"
    assert alerte["acquittee_le"] is not None


def test_transition_interdite_sur_alerte_cloturee(client, entetes_capteur, entetes_operateur):
    identifiant = _ouvrir_alerte_de_seuil(client, entetes_capteur, 80)["alertes_creees"][0]
    client.patch(
        f"/api/v1/alertes/{identifiant}", headers=entetes_operateur, json={"action": "cloturer"}
    )
    refus = client.patch(
        f"/api/v1/alertes/{identifiant}", headers=entetes_operateur, json={"action": "acquitter"}
    )
    assert refus.status_code == 409
    corps = refus.json()
    assert corps["error"]["code"] == "TRANSITION_INTERDITE"
    assert corps["error"]["details"][0]["statut_actuel"] == "cloturee"


def test_double_acquittement_refuse(client, entetes_capteur, entetes_operateur):
    identifiant = _ouvrir_alerte_de_seuil(client, entetes_capteur, 85)["alertes_creees"][0]
    client.patch(
        f"/api/v1/alertes/{identifiant}", headers=entetes_operateur, json={"action": "acquitter"}
    )
    refus = client.patch(
        f"/api/v1/alertes/{identifiant}", headers=entetes_operateur, json={"action": "acquitter"}
    )
    assert refus.status_code == 409


def test_action_inconnue_refusee(client, entetes_capteur, entetes_operateur):
    identifiant = _ouvrir_alerte_de_seuil(client, entetes_capteur, 90)["alertes_creees"][0]
    refus = client.patch(
        f"/api/v1/alertes/{identifiant}", headers=entetes_operateur, json={"action": "supprimer"}
    )
    assert refus.status_code == 422


def test_alerte_inexistante_retourne_404(client, entetes_operateur):
    assert client.get("/api/v1/alertes/999999", headers=entetes_operateur).status_code == 404
    refus = client.patch(
        "/api/v1/alertes/999999", headers=entetes_operateur, json={"action": "acquitter"}
    )
    assert refus.status_code == 404


def test_filtres_et_historique_des_alertes(client, entetes_capteur, entetes_operateur, station):
    _ouvrir_alerte_de_seuil(client, entetes_capteur, 95)

    reponse = client.get(
        "/api/v1/alertes",
        headers=entetes_operateur,
        params={"station_code": station["code"], "type": "seuil", "statut": "ouverte"},
    )
    assert reponse.status_code == 200
    donnees = reponse.json()["data"]
    assert donnees["pagination"]["total"] >= 1
    assert all(a["type"] == "seuil" and a["statut"] == "ouverte" for a in donnees["alertes"])

    # L'historique conserve les alertes cloturees.
    client.patch(
        f"/api/v1/alertes/{donnees['alertes'][0]['id']}",
        headers=entetes_operateur,
        json={"action": "cloturer"},
    )
    cloturees = client.get(
        "/api/v1/alertes",
        headers=entetes_operateur,
        params={"station_code": station["code"], "statut": "cloturee"},
    ).json()["data"]
    assert cloturees["pagination"]["total"] >= 1


def test_acces_aux_alertes_refuse_sans_jeton(client):
    assert client.get("/api/v1/alertes").status_code == 401
