"""Collecte et consultation des mesures."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.deps import cle_capteur_courante, exiger_operateur, get_db, quota_api
from backend.app.errors import ApiError, ok
from backend.app.models import SensorKey, User
from backend.app.services.ingestion import ingerer_mesure, mesure_publique
from backend.repositories import journal as repo_journal
from backend.repositories import mesures as repo_mesures
from backend.repositories import stations as repo_stations
from backend.schemas.common import Enveloppe
from backend.schemas.mesures import (
    LotMesures,
    MesureEntrante,
    MesurePublique,
    PageMesures,
    ResultatIngestion,
    ResultatLot,
)

router = APIRouter(prefix="/api/v1/mesures", tags=["Mesures"])


def _normaliser(valeur: datetime | None) -> datetime | None:
    if valeur is None:
        return None
    if valeur.tzinfo is not None:
        return valeur.astimezone(timezone.utc).replace(tzinfo=None)
    return valeur


def _verifier_coherence_station(charge: MesureEntrante, cle: SensorKey) -> None:
    if charge.station_code and charge.station_code != cle.station.code:
        raise ApiError(
            403,
            "STATION_NON_AUTORISEE",
            "La clé capteur fournie n'autorise pas l'écriture sur cette station.",
        )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Recevoir une mesure d'un capteur (clé X-API-Key)",
    response_model=Enveloppe[ResultatIngestion],
)
def recevoir_mesure(
    charge: MesureEntrante,
    db: Session = Depends(get_db),
    cle: SensorKey = Depends(cle_capteur_courante),
) -> dict:
    _verifier_coherence_station(charge, cle)
    resultat = ingerer_mesure(db, cle.station, charge.indicateurs(), charge.horodatage)
    repo_journal.tracer(
        db,
        acteur=f"capteur:{cle.prefixe}",
        action="ingestion_mesure",
        resultat="succes",
        ressource=f"station:{cle.station.code}",
        detail=f"statut={resultat['mesure']['statut']}",
    )
    db.commit()
    return ok(resultat, "Mesure enregistrée et analysee")


@router.post(
    "/lot",
    summary="Recevoir un lot de mesures (clé X-API-Key)",
    description=(
        "Traitement ligne à ligne : les mesures valides sont enregistrées, les lignes en erreur sont rapportees individuellement avec leur code."
    ),
    response_model=Enveloppe[ResultatLot],
)
def recevoir_lot(
    lot: LotMesures,
    db: Session = Depends(get_db),
    cle: SensorKey = Depends(cle_capteur_courante),
) -> dict:
    acceptees, rejetees, alertes = [], [], []
    for index, charge in enumerate(lot.mesures):
        # Un point de sauvegarde par ligne : une ligne invalide est annulee
        # seule, sans perdre les mesures deja acceptees dans le meme lot.
        try:
            with db.begin_nested():
                _verifier_coherence_station(charge, cle)
                resultat = ingerer_mesure(db, cle.station, charge.indicateurs(), charge.horodatage)
            acceptees.append(resultat["mesure"]["id"])
            alertes.extend(resultat["alertes_creees"])
        except ApiError as erreur:
            rejetees.append(
                {
                    "index": index,
                    "horodatage": charge.horodatage.isoformat(),
                    "code": erreur.code,
                    "message": erreur.message,
                }
            )
    repo_journal.tracer(
        db,
        acteur=f"capteur:{cle.prefixe}",
        action="ingestion_lot",
        resultat="succes" if acceptees else "partiel",
        ressource=f"station:{cle.station.code}",
        detail=f"acceptees={len(acceptees)},rejetees={len(rejetees)}",
    )
    db.commit()
    return ok(
        {
            "soumises": len(lot.mesures),
            "acceptees": len(acceptees),
            "rejetees": len(rejetees),
            "ids_mesures": acceptees,
            "alertes_creees": alertes,
            "erreurs": rejetees,
        },
        "Lot traité",
    )


@router.get(
    "",
    summary="Rechercher les mesures par station et période",
    response_model=Enveloppe[PageMesures],
    dependencies=[Depends(quota_api)],
)
def rechercher(
    station_code: str | None = Query(default=None, max_length=32),
    debut: datetime | None = Query(default=None, description="Borne inférieure sur l'horodatage (ISO 8601)"),
    fin: datetime | None = Query(default=None, description="Borne supérieure sur l'horodatage (ISO 8601)"),
    statut: str | None = Query(default=None, pattern="^(ok|anomalie|depassement)$"),
    page: int = Query(default=1, ge=1),
    taille_page: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(exiger_operateur),
) -> dict:
    station_id = None
    if station_code:
        station = repo_stations.get_by_code(db, station_code)
        if station is None:
            raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {station_code}.")
        station_id = station.id

    debut, fin = _normaliser(debut), _normaliser(fin)
    if debut and fin and debut > fin:
        raise ApiError(422, "PERIODE_INVALIDE", "La borne 'debut' est postérieure à la borne 'fin'.")

    lignes, total = repo_mesures.rechercher(db, station_id, debut, fin, statut, page, taille_page)
    return ok(
        {
            "mesures": [mesure_publique(m) for m in lignes],
            "pagination": {
                "page": page,
                "taille_page": taille_page,
                "total": total,
                "total_pages": (total + taille_page - 1) // taille_page if total else 0,
            },
        },
        f"{len(lignes)} mesure(s) sur {total}",
    )


@router.get(
    "/{mesure_id}",
    summary="Consulter une mesure",
    response_model=Enveloppe[MesurePublique],
    dependencies=[Depends(quota_api)],
)
def consulter(
    mesure_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(exiger_operateur),
) -> dict:
    mesure = repo_mesures.get_by_id(db, mesure_id)
    if mesure is None:
        raise ApiError(404, "MESURE_INCONNUE", f"Aucune mesure avec l'identifiant {mesure_id}.")
    return ok(mesure_publique(mesure), "Mesure récupérée")
