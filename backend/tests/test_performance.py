"""Mesure du temps de reponse : moyenne et percentile 95 (Annexe A.5)."""
from __future__ import annotations

import statistics
import time

import pytest

from backend.tests.utils import instant, poster_mesure

# Budgets volontairement larges : ils detectent une regression franche,
# pas une variation de quelques millisecondes liee a la machine de test.
BUDGET_LECTURE_MS = 400.0
BUDGET_INGESTION_MS = 900.0
BUDGET_INDICATEURS_MS = 1500.0


def _percentile_95(valeurs: list[float]) -> float:
    donnees = sorted(valeurs)
    index = max(0, min(len(donnees) - 1, int(round(0.95 * (len(donnees) - 1)))))
    return donnees[index]


def _mesurer(appel, repetitions: int) -> dict[str, float]:
    durees = []
    for index in range(repetitions):
        depart = time.perf_counter()
        reponse = appel(index)
        durees.append((time.perf_counter() - depart) * 1000)
        assert reponse.status_code in {200, 201}, reponse.text
    return {
        "moyenne_ms": round(statistics.mean(durees), 2),
        "mediane_ms": round(statistics.median(durees), 2),
        "p95_ms": round(_percentile_95(durees), 2),
        "max_ms": round(max(durees), 2),
        "n": repetitions,
    }


@pytest.fixture
def station_alimentee(client, entetes_capteur, station):
    for index in range(40):
        poster_mesure(client, entetes_capteur, horodatage=instant(500 + index), pm25=10.0 + index % 7)
    return station


def test_temps_de_reponse_lecture_des_mesures(client, entetes_operateur, station_alimentee):
    stats = _mesurer(
        lambda _: client.get(
            "/api/v1/mesures",
            headers=entetes_operateur,
            params={"station_code": station_alimentee["code"], "taille_page": 50},
        ),
        repetitions=30,
    )
    print(f"\nGET /api/v1/mesures -> {stats}")
    assert stats["moyenne_ms"] < BUDGET_LECTURE_MS
    assert stats["p95_ms"] < BUDGET_LECTURE_MS * 2


def test_temps_de_reponse_ingestion(client, entetes_capteur, station):
    stats = _mesurer(
        lambda index: poster_mesure(client, entetes_capteur, horodatage=instant(600 + index)),
        repetitions=25,
    )
    print(f"\nPOST /api/v1/mesures -> {stats}")
    assert stats["moyenne_ms"] < BUDGET_INGESTION_MS
    assert stats["p95_ms"] < BUDGET_INGESTION_MS * 2


def test_temps_de_reponse_indicateurs(client, entetes_operateur, station_alimentee):
    stats = _mesurer(
        lambda _: client.get(
            "/api/v1/indicateurs",
            headers=entetes_operateur,
            params={"station_code": station_alimentee["code"]},
        ),
        repetitions=15,
    )
    print(f"\nGET /api/v1/indicateurs -> {stats}")
    assert stats["moyenne_ms"] < BUDGET_INDICATEURS_MS


def test_ingestion_d_un_lot_de_100_mesures(client, entetes_capteur):
    from backend.tests.utils import mesure_nominale

    lot = {"mesures": [mesure_nominale(instant(700 + index)) for index in range(100)]}
    depart = time.perf_counter()
    reponse = client.post("/api/v1/mesures/lot", headers=entetes_capteur, json=lot)
    duree_ms = (time.perf_counter() - depart) * 1000
    assert reponse.status_code == 200
    donnees = reponse.json()["data"]
    assert donnees["acceptees"] == 100
    print(f"\nPOST /api/v1/mesures/lot (100 lignes) -> {duree_ms:.0f} ms "
          f"({duree_ms / 100:.1f} ms/mesure)")
    assert duree_ms < 30_000
