"""Contrat d'API : enveloppe de reponse, documentation, codes HTTP, sante."""
from __future__ import annotations


def test_racine_retourne_enveloppe_standard(client):
    reponse = client.get("/")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["success"] is True
    assert set(corps) == {"success", "data", "message"}


def test_sonde_de_sante(client):
    reponse = client.get("/api/v1/sante")
    assert reponse.status_code == 200
    donnees = reponse.json()["data"]
    assert donnees["base_de_donnees"] == "disponible"
    assert "service_ia" in donnees


def test_documentation_openapi_disponible(client):
    reponse = client.get("/openapi.json")
    assert reponse.status_code == 200
    schema = reponse.json()
    chemins = schema["paths"]
    for attendu in (
        "/api/v1/mesures",
        "/api/v1/stations",
        "/api/v1/alertes",
        "/api/v1/alertes/{alerte_id}",
        "/api/v1/indicateurs",
    ):
        assert attendu in chemins, f"endpoint absent du contrat : {attendu}"
    assert "post" in chemins["/api/v1/mesures"]
    assert "patch" in chemins["/api/v1/alertes/{alerte_id}"]


def test_route_inexistante_retourne_404_structure(client):
    reponse = client.get("/api/v1/inexistant")
    assert reponse.status_code == 404
    corps = reponse.json()
    assert corps["success"] is False
    assert corps["error"]["code"] == "NOT_FOUND"
    assert set(corps["error"]) == {"code", "message", "details"}


def test_referentiel_des_seuils_expose_les_unites(client):
    reponse = client.get("/api/v1/seuils")
    assert reponse.status_code == 200
    indicateurs = {i["indicateur"]: i for i in reponse.json()["data"]["indicateurs"]}
    assert indicateurs["pm25"]["unite"] == "ug/m3"
    assert indicateurs["pm25"]["seuils_metier"]["alerte"] == 35.0
    assert indicateurs["humidite"]["plage_plausible"] == {"min": 0.0, "max": 100.0}
