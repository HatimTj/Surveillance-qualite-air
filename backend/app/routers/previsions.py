"""Prevision a court terme (fonctionnalite optionnelle du cahier des charges)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.ai import thresholds
from backend.ai.forecast import prevoir
from backend.app.deps import exiger_operateur, get_db, quota_api
from backend.app.errors import ApiError, ok
from backend.app.models import User
from backend.repositories import mesures as repo_mesures
from backend.repositories import stations as repo_stations
from backend.schemas.common import Enveloppe
from backend.schemas.previsions import DemandePrevision, ReponsePrevision

router = APIRouter(prefix="/api/v1/previsions", tags=["Prévisions"], dependencies=[Depends(quota_api)])


@router.post(
    "",
    summary="Prévoir l'évolution d'un indicateur",
    response_model=Enveloppe[ReponsePrevision],
)
def calculer(
    demande: DemandePrevision,
    db: Session = Depends(get_db),
    _: User = Depends(exiger_operateur),
) -> dict:
    if demande.indicateur not in thresholds.INDICATEURS:
        raise ApiError(
            422,
            "INDICATEUR_INCONNU",
            f"Indicateur non pris en charge : {demande.indicateur}.",
            [{"indicateurs_autorises": list(thresholds.INDICATEURS)}],
        )

    station = repo_stations.get_by_code(db, demande.station_code)
    if station is None:
        raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {demande.station_code}.")

    serie = repo_mesures.serie_indicateur(db, station.id, demande.indicateur)
    if not serie:
        raise ApiError(
            409,
            "HISTORIQUE_VIDE",
            f"Aucune mesure de {demande.indicateur} disponible pour la station {station.code}.",
        )

    definition = thresholds.CATALOGUE[demande.indicateur]
    resultat = prevoir(
        serie,
        demande.horizon_heures,
        borne_min=definition.min_plausible,
        borne_max=definition.max_plausible,
    )
    if not resultat["previsions"]:
        raise ApiError(
            409,
            "PREVISION_IMPOSSIBLE",
            "Historique insuffisant pour produire une prévision.",
            resultat["limites"],
        )

    return ok(
        {
            "station_code": station.code,
            "indicateur": demande.indicateur,
            "unite": definition.unite,
            "horizon_heures": demande.horizon_heures,
            **resultat,
        },
        "Prévision calculée. Les valeurs sont des estimations, non des garanties.",
    )
