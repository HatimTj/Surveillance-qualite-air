"""Agregats du tableau de bord."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from backend.ai import thresholds
from backend.app.models import StatutAlerte
from backend.repositories import alertes as repo_alertes
from backend.repositories import mesures as repo_mesures


def construire_indicateurs(
    db: Session,
    station_id: int | None = None,
    debut: datetime | None = None,
    fin: datetime | None = None,
) -> dict[str, Any]:
    par_station = repo_mesures.agregats_par_station(db, debut, fin)
    if station_id is not None:
        par_station = [s for s in par_station if s["station_id"] == station_id]

    statuts = repo_mesures.repartition_statuts(db, station_id, debut, fin)
    serie = repo_mesures.serie_horaire_globale(db, station_id, debut, fin)

    total_mesures = sum(s["nb_mesures"] for s in par_station)
    stations_avec_donnees = [s for s in par_station if s["nb_mesures"] > 0]
    aqi_values = [s["aqi_moyen"] for s in stations_avec_donnees if s["aqi_moyen"] is not None]
    pire = max(
        (s for s in stations_avec_donnees if s["aqi_max"] is not None),
        key=lambda s: s["aqi_max"],
        default=None,
    )

    return {
        "periode": {
            "debut": debut.isoformat() if debut else None,
            "fin": fin.isoformat() if fin else None,
        },
        "synthese": {
            "nb_stations": len(par_station),
            "nb_stations_actives": sum(1 for s in par_station if s["etat"] == "active"),
            "nb_mesures": total_mesures,
            "aqi_moyen_reseau": round(sum(aqi_values) / len(aqi_values), 2) if aqi_values else None,
            "station_la_plus_degradee": (
                {"station_code": pire["station_code"], "aqi_max": pire["aqi_max"]} if pire else None
            ),
            "mesures_par_statut": {
                "ok": statuts.get("ok", 0),
                "anomalie": statuts.get("anomalie", 0),
                "depassement": statuts.get("depassement", 0),
            },
            "taux_anomalie_pourcent": (
                round(100 * statuts.get("anomalie", 0) / total_mesures, 2) if total_mesures else 0.0
            ),
        },
        "alertes": {
            "par_statut": repo_alertes.compter_par_statut(db),
            "par_severite_ouvertes": repo_alertes.compter_par_severite(
                db, StatutAlerte.OUVERTE.value
            ),
        },
        "par_station": par_station,
        "serie_horaire": serie,
        "unites": {cle: definition.unite for cle, definition in thresholds.CATALOGUE.items()},
    }
