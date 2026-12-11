"""Tests unitaires du composant intelligent (seuils, anomalies, prevision)."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

import pytest

from backend.ai import thresholds
from backend.ai.anomaly import DetecteurAnomalies
from backend.ai.forecast import prevoir


# --- Seuils metier et plages plausibles ---------------------------------- #
def test_plage_plausible_distincte_du_seuil_metier():
    """Une valeur peut etre plausible tout en depassant un seuil sanitaire."""
    valeurs = {"pm25": 60.0}
    assert thresholds.valider_plages(valeurs) == []       # donnee physiquement valide
    depassements = thresholds.evaluer_seuils(valeurs)     # mais seuil depasse
    assert depassements[0]["indicateur"] == "pm25"
    assert depassements[0]["severite"] == "alerte"


def test_valeur_impossible_detectee_comme_hors_plage():
    erreurs = thresholds.valider_plages({"humidite": 150.0})
    assert len(erreurs) == 1
    assert erreurs[0]["champ"] == "humidite"


def test_hierarchie_des_severites():
    assert thresholds.evaluer_seuils({"pm25": 16.0})[0]["severite"] == "information"
    assert thresholds.evaluer_seuils({"pm25": 40.0})[0]["severite"] == "alerte"
    assert thresholds.evaluer_seuils({"pm25": 120.0})[0]["severite"] == "critique"


def test_aucun_depassement_sur_air_propre():
    assert thresholds.evaluer_seuils({"pm25": 5.0, "pm10": 9.0, "no2": 8.0, "o3": 30.0, "co": 0.2}) == []


def test_depassements_tries_du_plus_grave_au_moins_grave():
    depassements = thresholds.evaluer_seuils({"pm25": 16.0, "pm10": 200.0, "no2": 110.0})
    assert [d["severite"] for d in depassements] == ["critique", "alerte", "information"]


# --- Indice de qualite de l'air ------------------------------------------ #
def test_aqi_bon_sur_air_propre():
    aqi, classe, detail = thresholds.calculer_aqi(
        {"pm25": 4.0, "pm10": 10.0, "no2": 15.0, "o3": 30.0, "co": 0.2}
    )
    assert classe == "bon"
    assert aqi == 25
    assert detail["polluant_dominant"] in thresholds.POLLUANTS


def test_aqi_retient_le_polluant_le_plus_degrade():
    _, classe, detail = thresholds.calculer_aqi({"pm25": 4.0, "pm10": 10.0, "no2": 500.0})
    assert detail["polluant_dominant"] == "no2"
    assert classe in {"tres mauvais", "extremement mauvais"}


def test_aqi_absent_sans_polluant():
    assert thresholds.calculer_aqi({"temperature": 20.0}) == (None, None, {})


# --- Detection d'anomalies ----------------------------------------------- #
def _historique_normal(n: int = 400, graine: int = 7) -> list[dict]:
    alea = random.Random(graine)
    return [
        {
            "temperature": alea.gauss(19, 1.2),
            "humidite": alea.gauss(62, 4.0),
            "pm25": max(0.5, alea.gauss(12, 2.0)),
            "pm10": max(1.0, alea.gauss(22, 3.0)),
            "no2": max(0.5, alea.gauss(18, 3.0)),
            "o3": max(1.0, alea.gauss(50, 5.0)),
            "co": max(0.02, alea.gauss(0.5, 0.07)),
        }
        for _ in range(n)
    ]


@pytest.fixture(scope="module")
def detecteur_entraine() -> DetecteurAnomalies:
    detecteur = DetecteurAnomalies(contamination=0.02, seuil_z=3.5)
    info = detecteur.entrainer(_historique_normal())
    assert info["entraine"] is True
    return detecteur


def test_mesure_normale_non_signalee(detecteur_entraine):
    historique = _historique_normal()
    resultat = detecteur_entraine.evaluer(historique[0], historique)
    assert resultat.est_anomalie is False
    assert resultat.methode.startswith("isolation_forest")


def test_valeur_extreme_signalee(detecteur_entraine):
    historique = _historique_normal()
    aberrante = dict(historique[0], pm25=180.0, pm10=320.0)
    resultat = detecteur_entraine.evaluer(aberrante, historique)
    assert resultat.est_anomalie is True
    assert resultat.score > 0
    assert "pm25" in [s["indicateur"] for s in resultat.indicateurs_suspects]


def test_profil_multivarie_incoherent_signale(detecteur_entraine):
    """Valeurs prises une a une plausibles, mais combinaison jamais observee."""
    historique = _historique_normal()
    incoherente = dict(historique[0], temperature=1.0, humidite=99.0, o3=2.0)
    resultat = detecteur_entraine.evaluer(incoherente, historique)
    assert resultat.est_anomalie is True


def test_resultat_toujours_accompagne_de_ses_limites(detecteur_entraine):
    historique = _historique_normal()
    resultat = detecteur_entraine.evaluer(historique[5], historique)
    assert resultat.limites, "le modele doit exposer ses limites"
    assert resultat.confiance in {"elevee", "moyenne", "faible", "indeterminee"}


def test_repli_sans_entrainement_reste_fonctionnel():
    """Service degrade, pas en erreur : on retombe sur le score z robuste."""
    detecteur = DetecteurAnomalies()
    assert detecteur.entrainer(_historique_normal(n=5))["entraine"] is False
    historique = _historique_normal(n=60)
    resultat = detecteur.evaluer(dict(historique[0], pm25=200.0), historique)
    assert resultat.methode == "score_z_robuste_mad"
    assert resultat.est_anomalie is True
    assert any("repli" in limite.lower() for limite in resultat.limites)


def test_entree_non_exploitable_ne_leve_pas_d_exception(detecteur_entraine):
    resultat = detecteur_entraine.evaluer({}, [])
    assert resultat.est_anomalie in {True, False}
    assert resultat.limites


def test_historique_court_mentionne_comme_limite(detecteur_entraine):
    resultat = detecteur_entraine.evaluer({"pm25": 12.0}, _historique_normal(n=4))
    assert any("historique" in limite.lower() for limite in resultat.limites)


# --- Prevision ------------------------------------------------------------ #
def _serie_horaire(n: int, base: float = 20.0) -> list[tuple[datetime, float]]:
    depart = datetime(2026, 1, 1, 0, 0)
    alea = random.Random(3)
    return [
        (
            depart + timedelta(hours=i),
            base + 6 * __import__("math").sin(2 * __import__("math").pi * (i % 24) / 24) + alea.gauss(0, 0.6),
        )
        for i in range(n)
    ]


def test_prevision_apprise_sur_historique_suffisant():
    resultat = prevoir(_serie_horaire(400), horizon=12, borne_min=0.0, borne_max=1000.0)
    assert resultat["methode"].startswith("ridge")
    assert len(resultat["previsions"]) == 12
    assert resultat["metriques"]["separation"].startswith("chronologique")
    assert resultat["metriques"]["mae"] >= 0


def test_prevision_respecte_les_bornes_physiques():
    resultat = prevoir(_serie_horaire(400, base=2.0), horizon=24, borne_min=0.0, borne_max=50.0)
    assert all(0.0 <= p["valeur_prevue"] <= 50.0 for p in resultat["previsions"])


def test_prevision_repli_sur_historique_court():
    resultat = prevoir(_serie_horaire(20), horizon=6, borne_min=0.0, borne_max=100.0)
    assert resultat["methode"] == "repli_tendance_lineaire_profil_horaire"
    assert resultat["fiabilite"] == "faible"
    assert len(resultat["previsions"]) == 6


def test_prevision_impossible_sur_historique_vide():
    resultat = prevoir([], horizon=6)
    assert resultat["previsions"] == []
    assert resultat["fiabilite"] == "nulle"


def test_prevision_expose_toujours_ses_limites():
    for n in (10, 400):
        assert prevoir(_serie_horaire(n), horizon=6, borne_min=0.0, borne_max=100.0)["limites"]
